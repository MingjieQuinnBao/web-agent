import io
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from web_agent.bootstrap import create_application
from web_agent.config import Settings
from web_agent.domain import Completion, ModelError, UserError


class VisionModel:
    name='deepseek-flash'
    supports_images=True
    def __init__(self):self.calls=[];self.fail=False
    def stream(self,messages,options,on_delta,on_reasoning=lambda text:None):
        self.calls.append(messages)
        on_delta('image answer')
        if self.fail:raise ModelError('modelUnauthorized')
        return Completion('image answer',self.name)


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.model=VisionModel();self.app=create_application(Settings(Path(self.temp.name)),model=self.model)
        self.sid=self.app.sessions.store.create().id;self.app.sessions.select_skill(self.sid,'')
        output=io.BytesIO();Image.new('RGB',(40,20),'red').save(output,'PNG');self.data=output.getvalue()
    def attach(self,name='sample.png'):
        state=self.app.sessions.attach(self.sid,name,self.data,draft=True)
        return state['pending_documents'][-1]
    def test_validated_thumbnail_and_original_export(self):
        item=self.attach();self.assertEqual(item['metadata']['width'],40)
        self.assertTrue(item['metadata']['thumbnail'].startswith('data:image/jpeg;base64,'))
        self.assertIn('image_url',self.app.sessions.documents.read(item['id']))
        import base64
        self.assertEqual(base64.b64decode(self.app.sessions.documents.export(item['id'])['content_base64']),self.data)
        with self.assertRaises(UserError):self.app.sessions.attach(self.sid,'fake.png',b'not image',draft=True)
    def test_send_and_followup_contain_images_without_text_indexing(self):
        self.attach();self.app.chat.send(self.sid,'what is this?')
        parts=self.model.calls[-1][-1]['content'];self.assertEqual(parts[1]['type'],'image_url')
        self.app.chat.send(self.sid,'what color?')
        self.assertEqual(self.model.calls[-1][-1]['content'][1]['type'],'image_url')
        self.assertEqual(self.app.sessions.get(self.sid)['pending_document_ids'],[])
        for file in Path(self.temp.name).glob('runs/*.json'):
            self.assertNotIn('data:image/',file.read_text(encoding='utf-8'))
    def test_image_bundle_roundtrip(self):
        self.attach();self.app.chat.send(self.sid,'describe')
        bundle=self.app.sessions.export(self.sid)
        restored=self.app.sessions.import_bundle(bundle)
        self.app.chat.send(restored['id'],'look again')
        self.assertIsInstance(self.model.calls[-1][-1]['content'],list)
    def test_edit_does_not_include_future_images(self):
        self.attach('first.png');first=self.app.chat.send(self.sid,'first')['turn']
        self.attach('later.png');self.app.chat.send(self.sid,'second')
        self.app.chat.send(self.sid,'edited',edit_turn={key:first[key] for key in ('number','run_id','question')})
        self.assertEqual(len(self.model.calls[-1][-1]['content']),2)
    def test_failed_image_generation_can_continue_and_keeps_attachment(self):
        self.attach();self.model.fail=True
        failed=self.app.chat.tasks.run(self.sid,{'message':'describe'},'messages',lambda *a,**k:None)['task']
        self.assertEqual(failed['state'],'failed');self.model.fail=False
        recovered=self.app.chat.tasks.run(self.sid,{'task_id':failed['id'],'mode':'continue'},'recover',lambda *a,**k:None)
        self.assertEqual(recovered['task']['state'],'completed')
        self.assertTrue(any(isinstance(m['content'],list) for m in self.model.calls[-1]))
        self.assertEqual(len(recovered['turn']['document_ids']),1)
    def test_text_model_switches_to_vision_and_does_not_silently_drop_images(self):
        class TextModel(VisionModel):
            name='deepseek-v4-pro';supports_images=False
        text=TextModel();self.app.models.clients[text.name]=text
        self.attach();self.app.chat.send(self.sid,'describe',{'model':text.name})
        self.assertFalse(text.calls);self.assertTrue(self.model.calls)
        self.app.models.clients.pop(self.model.name)
        with self.assertRaises(UserError):self.app.chat.send(self.sid,'again',{'model':text.name})
    def test_account_media_is_not_visible_in_other_store(self):
        item=self.attach()
        other=create_application(Settings(Path(self.temp.name)/'other'),model=VisionModel())
        with self.assertRaises(FileNotFoundError):other.sessions.documents.read(item['id'])
    def test_duplicate_image_does_not_rename_sent_attachment(self):
        item=self.attach('original.png');self.app.chat.send(self.sid,'describe')
        duplicate=self.attach('clipboard.png')
        self.assertEqual(duplicate['id'],item['id'])
        self.assertEqual(duplicate['name'],'original.png')
    def test_stopped_image_task_preserves_images_for_continuation(self):
        import threading,time
        ready=threading.Event();self.attach()
        original=self.model.stream
        def slow(messages,options,on_delta,on_reasoning=lambda text:None):
            on_delta('partial');ready.set()
            while True:time.sleep(.01);on_delta('')
        self.model.stream=slow
        result={}
        worker=threading.Thread(target=lambda:result.update(self.app.chat.tasks.run(self.sid,{'message':'describe','request_id':'a'*32},'messages',lambda *a,**k:None)))
        worker.start()
        try:
            self.assertTrue(ready.wait(2));self.app.chat.tasks.stop(self.sid,'a'*32);worker.join(2)
            self.assertFalse(worker.is_alive());self.assertEqual(result['task']['state'],'stopped')
        finally:
            self.app.chat.tasks.stop(self.sid,'a'*32);worker.join(2)
        self.model.stream=original
        resumed=self.app.chat.tasks.run(self.sid,{'task_id':'a'*32,'mode':'continue'},'recover',lambda *a,**k:None)
        self.assertEqual(resumed['turn']['answer'],'partialimage answer')
        self.assertTrue(any(isinstance(m['content'],list) for m in self.model.calls[-1]))
