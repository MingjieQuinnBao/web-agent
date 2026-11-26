import json, unittest
from interview_agent.application.materials import MaterialsService
from interview_agent.application.models import ModelCatalog
from interview_agent.application.generation import GenerationRunner
from interview_agent.domain import Completion, GenerationOptions, UserError

class Model:
 name='test'
 def __init__(self, outputs): self.outputs=iter(outputs);self.calls=[]
 def stream(self,messages,options,on_delta,on_reasoning=lambda s:None):
  self.calls.append((messages,options))
  text,finish=next(self.outputs)
  return Completion(text,self.name,finish_reason=finish)

class CompactionTests(unittest.TestCase):
 def setup_runner(self,outputs):
  self.model=Model(outputs);self.events=[];self.record={'calls':[]}
  return GenerationRunner(ModelCatalog({'test':self.model},'test'),self.record,lambda kind,**data:self.events.append((kind,data)),lambda:None)
 def compact(self,runner,text,target=300):
  return MaterialsService(None,None,32000)._compact([text],target,GenerationOptions(),runner,lambda *a,**k:None,'paper.pdf')
 def test_oversized_output_fails_after_two_attempts_without_growing_budget(self):
  runner=self.setup_runner([(json.dumps({'summary':'x'*1000}),'stop')]*2)
  with self.assertRaises(UserError):self.compact(runner,'source '*2000)
  self.assertEqual(len(self.model.calls),2)
  self.assertEqual([o.max_tokens for _,o in self.model.calls],[500,500])
  self.assertFalse(any(d.get('code')=='extendOutput' for _,d in self.events))
 def test_truncated_output_is_not_expanded_and_corrective_attempt_can_succeed(self):
  runner=self.setup_runner([('{"summary":"cut','length'),(json.dumps({'summary':'facts and uncertainty'}),'stop')])
  self.assertEqual(self.compact(runner,'source '*2000),'facts and uncertainty')
  self.assertEqual(len(self.model.calls),2)
  self.assertTrue(all(o.json_output and not o.thinking for _,o in self.model.calls))
  self.assertFalse(any(d.get('code')=='extendOutput' for _,d in self.events))
 def test_parts_share_one_total_budget_and_cover_entire_input(self):
  text='source '*6000
  runner=self.setup_runner([(json.dumps({'summary':'a'*80}),'stop')]*3)
  result=self.compact(runner,text)
  self.assertLessEqual(len(result),300)
  self.assertEqual(''.join(m[-1]['content'] for m,_ in self.model.calls),text)
  self.assertEqual(len(self.model.calls),3)
 def test_malformed_output_is_bounded_and_no_progress_is_rejected(self):
  runner=self.setup_runner([('not json','stop')]*2)
  with self.assertRaises(UserError):self.compact(runner,'source '*2000)
  self.assertEqual(len(self.model.calls),2)
 def test_short_notes_need_no_model_call(self):
  runner=self.setup_runner([])
  self.assertEqual(self.compact(runner,'short notes'),'short notes')
  self.assertEqual(self.model.calls,[])

