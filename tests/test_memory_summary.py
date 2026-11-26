import json
import tempfile
import unittest
from pathlib import Path
from interview_agent.infrastructure.accounts import MemoryStore
from interview_agent.application.memory import summarize, edit_summary
from interview_agent.domain import Completion, GenerationOptions, UserError
from interview_agent.bootstrap import create_application
from interview_agent.config import Settings

class Runner:
 def __init__(self): self.calls=0
 def generate(self,messages,options,**kwargs):
  self.calls+=1
  data=json.loads(messages[-1]['content'])
  value={'memories':[data]} if '完全替换' in messages[0]['content'] else {'summary':'用户21岁，偏好简洁回答。'}
  return Completion(json.dumps(value,ensure_ascii=False),'fake')

class MemoryTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.memory=MemoryStore(Path(self.tmp.name)/'memory.sqlite3');self.runner=Runner();self.options=GenerationOptions()
 def test_cache_edit_delete_and_invalidation(self):
  self.memory.remember(['用户21岁'],'s:1')
  first=summarize(self.memory,self.runner,self.options)
  self.assertEqual(summarize(self.memory,self.runner,self.options),first)
  self.assertEqual(self.runner.calls,1)
  edited=edit_summary(self.memory,'用户22岁',first['revision'],self.runner,self.options)
  self.assertEqual(edited['summary'],'用户22岁')
  self.assertIn('22岁',self.memory.context());self.assertNotIn('21岁',self.memory.context())
  self.assertEqual(summarize(self.memory,self.runner,self.options),edited)
  with self.assertRaises(UserError):edit_summary(self.memory,'旧内容',first['revision'],self.runner,self.options)
  cleared=edit_summary(self.memory,'',edited['revision'],self.runner,self.options)
  self.assertEqual(cleared['summary'],'');self.assertEqual(self.memory.get()['memories'],[])
 def test_changes_invalidate_cached_summary(self):
  self.memory.remember(['用户21岁'],'s:1');first=summarize(self.memory,self.runner,self.options)
  self.memory.remember(['喜欢科研'],'s:2');second=summarize(self.memory,self.runner,self.options)
  self.assertNotEqual(first['revision'],second['revision']);self.assertEqual(self.runner.calls,2)
 def test_chat_saves_before_answer_and_emits_real_update(self):
  class Model:
   name='deepseek-flash'
   def stream(model,messages,options,on_delta,on_reasoning=lambda text:None):
    prompt=messages[0]['content']
    if '从用户本轮明确陈述中提取' in prompt: text='{"memories":[{"text":"用户21岁"}]}'
    elif '记忆整理成' in prompt: text='{"summary":"用户21岁。"}'
    else:
     self.assertIn('用户21岁',prompt)
     self.assertIn('用户21岁',self.memory.context())
     text='已记住你的年龄。'
    on_delta(text);return Completion(text,model.name)
  app=create_application(Settings(Path(self.tmp.name)/'app'),model=Model());app.chat.memory=self.memory
  sid=app.sessions.store.create().id;app.sessions.select_skill(sid,'')
  events=[]
  result=app.chat.send(sid,'我21岁',emit=lambda kind,**payload:events.append((kind,payload)))
  self.assertTrue(result['turn']['memory_updated'])
  self.assertEqual(sum(kind=='memory_updated' for kind,_ in events),1)
  app.chat.send(sid,'我21岁',emit=lambda kind,**payload:events.append((kind,payload)))
  self.assertEqual(sum(kind=='memory_updated' for kind,_ in events),1)

 def test_invalid_summary_does_not_poison_cache(self):
  from interview_agent.domain import ModelError
  self.memory.remember(['用户21岁'],'s:1')
  class Invalid:
   def generate(self,*args,**kwargs):return Completion('{"summary":""}','fake')
  with self.assertRaises(ModelError):summarize(self.memory,Invalid(),self.options)
  self.assertIsNone(self.memory.cached_summary(self.memory.fingerprint(self.memory.get()['memories'])))
  self.assertTrue(summarize(self.memory,self.runner,self.options)['summary'])
 def test_failed_edit_preserves_original_facts(self):
  self.memory.remember(['用户21岁'],'s:1');first=summarize(self.memory,self.runner,self.options)
  class Invalid:
   def generate(self,*args,**kwargs):return Completion('{"memories":[]}','fake')
  from interview_agent.domain import ModelError
  with self.assertRaises(ModelError):edit_summary(self.memory,'用户22岁',first['revision'],Invalid(),self.options)
  self.assertIn('21岁',self.memory.context())
  self.assertEqual(summarize(self.memory,self.runner,self.options),first)
