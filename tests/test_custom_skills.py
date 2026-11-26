import base64,io,tempfile,unittest,zipfile,json
from pathlib import Path
from interview_agent.bootstrap import create_application
from interview_agent.config import Settings
from interview_agent.infrastructure.accounts import Accounts
from interview_agent.domain import UserError,Completion
from interview_agent.web.routes import route
class CustomSkillsTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.accounts=Accounts(create_application(Settings(Path(self.tmp.name))))
  def user(name):
   token,_=self.accounts.authenticate({'username':name,'password':'test-password-123'},True)
   return self.accounts.application({'Cookie':'assistant_auth='+token})[0]
  self.app=user('alice');self.other=user('bob')
  self.body={'title':'英语教练','description':'用于英语练习','instructions':'每次一个英语问题。','references':{'examples.md':'How are you?'},'enabled':True}
 def create(self):return route(self.app,'POST','/api/skills',self.body).body
 def test_isolation_and_guest(self):
  d=self.create()
  self.assertIn(d['id'],[x['id'] for x in route(self.app,'GET','/api/skills',{}).body['skills']])
  with self.assertRaises(UserError):route(self.other,'GET','/api/skills/'+d['id'],{})
  guest,_=self.accounts.application({'X-Guest-Token':'c'*32})
  with self.assertRaises(UserError):route(guest,'POST','/api/skills',self.body)
 def test_edit_snapshot_export_import(self):
  d=self.create();old=self.app.skills.snapshot()
  route(self.app,'PUT','/api/skills/'+d['id'],dict(self.body,instructions='先问目标。'))
  self.assertIn('每次一个',old.load(d['id'])[0]);self.assertIn('先问目标',self.app.skills.snapshot().load(d['id'])[0])
  bundle=route(self.app,'GET','/api/skills/'+d['id']+'/export',{}).body
  copy=route(self.other,'POST','/api/skills/import',bundle).body
  self.assertEqual(copy['title'],d['title']);self.assertEqual(copy['references'],d['references'])
 def test_disable_and_delete_clears_pin(self):
  d=self.create();sid=self.app.sessions.store.create().id;self.app.sessions.select_skill(sid,d['id'])
  route(self.app,'PUT','/api/skills/'+d['id'],dict(self.body,enabled=False))
  self.assertEqual(self.app.sessions.get(sid)['skill_mode'],'auto')
  self.assertNotIn(d['id'],[x['id'] for x in self.app.skills.snapshot().routing_catalog()])
  route(self.app,'DELETE','/api/skills/'+d['id'],{})
  with self.assertRaises(UserError):route(self.app,'GET','/api/skills/'+d['id'],{})
 def test_builtin_is_read_only_but_copyable(self):
  d=route(self.app,'GET','/api/skills/interview-coach',{}).body
  with self.assertRaises(UserError):route(self.app,'PUT','/api/skills/interview-coach',d)
  self.assertTrue(route(self.app,'POST','/api/skills',d).body['id'].startswith('custom-'))
 def test_import_rejects_paths_scripts_and_keeps_storage(self):
  for name in ['../SKILL.md','abc/scripts/run.py']:
   out=io.BytesIO()
   with zipfile.ZipFile(out,'w') as z:
    z.writestr('abc/SKILL.md','---\nname: abc\ndescription: test\n---\nDo work');z.writestr(name,'bad')
   with self.assertRaises(UserError):route(self.app,'POST','/api/skills/import',{'content_base64':base64.b64encode(out.getvalue()).decode()})
  self.assertEqual(self.app.skills.snapshot().custom,{})
 def test_automatic_routing_loads_personal_skill(self):
  identity=self.create()['id']
  class Model:
   name='deepseek-flash'
   def stream(self,messages,options,on_delta,on_reasoning=lambda text:None):
    if options.json_output:text=json.dumps({'skill_id':identity,'references':['references/examples.md'],'reason':'英语练习'})
    else:
     assert '每次一个英语问题' in messages[0]['content'];assert 'How are you?' in messages[0]['content'];text='How are you?'
    on_delta(text);return Completion(text,self.name)
  m=Model();self.app.models.clients[m.name]=m;self.app.models.default=m.name;self.app.chat.memory=None
  result=self.app.chat.send(self.app.sessions.store.create().id,'练习英语')
  self.assertEqual(result['turn']['skill']['id'],identity)
