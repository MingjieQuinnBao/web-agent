import tempfile
import unittest
from pathlib import Path
from interview_agent.bootstrap import create_application
from interview_agent.config import Settings
from interview_agent.domain import Completion, ModelError, UserError

class Model:
 name='fake'
 def __init__(self):self.calls=[];self.fail=False
 def stream(self,messages,options,on_delta,on_reasoning=lambda text:None):
  self.calls.append(messages)
  if self.fail:raise ModelError('modelUnauthorized')
  text='answer '+str(len(self.calls));on_delta(text);return Completion(text,self.name)

class RegenerationTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.model=Model();self.app=create_application(Settings(Path(self.tmp.name)),model=self.model)
  self.sid=self.app.sessions.store.create().id;self.app.sessions.select_skill(self.sid,'')
 def test_replaces_last_answer_without_duplicating_question(self):
  first=self.app.chat.send(self.sid,'first')['turn']
  old=self.app.chat.send(self.sid,'second')['turn']
  new=self.app.chat.send(self.sid,'regenerate',regenerate_run=old['run_id'])['turn']
  turns=self.app.sessions.get(self.sid)['turns']
  self.assertEqual(len(turns),2);self.assertEqual(turns[0],first)
  self.assertEqual(new['question'],'second');self.assertEqual(new['number'],2)
  self.assertEqual(new['previous_answers'][0]['answer'],old['answer'])
  self.assertEqual([m['content'] for m in self.model.calls[-1] if m['role']=='user'],['first','second'])
 def test_failed_regeneration_retains_original_and_drafts(self):
  old=self.app.chat.send(self.sid,'question')['turn']
  self.app.sessions.attach(self.sid,'draft.txt',b'draft',draft=True)
  self.model.fail=True
  with self.assertRaises(ModelError):self.app.chat.send(self.sid,'regenerate',regenerate_run=old['run_id'])
  state=self.app.sessions.get(self.sid)
  self.assertEqual(state['turns'],[old]);self.assertEqual(len(state['pending_document_ids']),1)
 def test_regeneration_keeps_original_attachments(self):
  state=self.app.sessions.attach(self.sid,'source.txt',b'source',draft=True)
  old=self.app.chat.send(self.sid,'read')['turn']
  new=self.app.chat.send(self.sid,'regenerate',regenerate_run=old['run_id'])['turn']
  self.assertEqual(new['document_ids'],state['pending_document_ids'])
  with self.assertRaises(UserError):self.app.chat.send(self.sid,'regenerate',regenerate_run=old['run_id'])
