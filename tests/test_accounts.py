import unittest, tempfile
from pathlib import Path
from interview_agent.bootstrap import create_application
from interview_agent.config import Settings
from interview_agent.infrastructure.accounts import Accounts
from interview_agent.domain import UserError
class AccountTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.accounts=Accounts(create_application(Settings(Path(self.tmp.name))))
 def login(self,name):
  token,user=self.accounts.authenticate({'username':name,'password':'test-password-123'},True)
  return {'Cookie':'assistant_auth='+token},user
 def test_users_are_isolated_and_profile_persists(self):
  a,_=self.login('alice');b,_=self.login('bob')
  app,_=self.accounts.application(a);other,_=self.accounts.application(b)
  sid=app.sessions.store.create().id
  with self.assertRaises(FileNotFoundError):other.sessions.get(sid)
  app.chat.memory.save({'profile':{'goals':'后端面试'},'memories':[{'text':'偏好简洁','scope':'general'}]})
  self.assertIn('后端面试',app.chat.memory.context())
  self.assertNotIn('后端面试',other.chat.memory.context())
  self.assertEqual(self.accounts.authenticate({'username':'alice','password':'test-password-123'})[1]['username'],'alice')
 def test_guests_have_no_memory(self):
  app,user=self.accounts.application({'X-Guest-Token':'a'*32})
  self.assertIsNone(user);self.assertIsNone(app.chat.memory)
  sid=app.sessions.store.create().id
  other,_=self.accounts.application({'X-Guest-Token':'b'*32})
  with self.assertRaises(FileNotFoundError):other.sessions.get(sid)
 def test_candidates_confirmation_update_delete(self):
  a,_=self.login('alice');app,_=self.accounts.application(a);memory=app.chat.memory
  memory.remember(['目标后端岗位'],'session:1')
  self.assertIn('目标后端岗位',memory.context('interview-coach'))
  memory.save(memory.get())
  self.assertIn('目标后端岗位',memory.context('interview-coach'))
  self.assertIn('目标后端岗位',memory.context('research-assistant'))
  memory.save({'profile':{},'memories':[]});self.assertEqual(memory.get()['memories'],[])
 def test_bad_credentials(self):
  self.login('alice')
  with self.assertRaises(UserError):self.accounts.authenticate({'username':'alice','password':'wrong-pass'})
  with self.assertRaises(UserError):self.accounts.application({})

 def test_memory_toggle_preserves_candidates_and_profile(self):
  a,_=self.login('alice');app,_=self.accounts.application(a);memory=app.chat.memory
  memory.save({'profile':{'name':'alice'}})
  memory.remember(['用户是本科生'],'session:1')
  memory.save({'memory_enabled':False})
  self.assertEqual(memory.get()['memories'][0]['confirmed'],1)
  self.assertNotIn('alice',memory.context())
  memory.remember(['关闭后不提取'],'session:2')
  self.assertEqual(len(memory.get()['memories']),1)
  memory.save({'memory_enabled':True})
  self.assertIn('alice',memory.context())
  self.assertIn('用户是本科生',memory.context())
  memory.save({'memories':memory.get()['memories']})
  self.assertIn('用户是本科生',memory.context())
  self.assertEqual(memory.get()['profile']['name'],'alice')
  memory.save({'profile':{'name':'new'}})
  self.assertEqual(len(memory.get()['memories']),1)
  from interview_agent.infrastructure.accounts import MemoryStore
  self.assertTrue(MemoryStore(memory.path).enabled())
 def test_legacy_skill_memories_are_shared(self):
  a,_=self.login('alice');app,_=self.accounts.application(a);memory=app.chat.memory
  with memory.db() as db, db:
   db.execute("INSERT INTO memories VALUES('legacy','本科生','interview-coach',1,'session:1')")
  from interview_agent.infrastructure.accounts import MemoryStore
  migrated=MemoryStore(memory.path)
  self.assertIn('本科生',migrated.context())
  self.assertNotIn('scope',migrated.get()['memories'][0])

 def test_automatic_memory_correction_and_deduplication(self):
  a,_=self.login('alice');app,_=self.accounts.application(a);memory=app.chat.memory
  update=memory.remember(['用户21岁'],'session:1')
  self.assertEqual(len(update),1)
  self.assertEqual(memory.remember(['用户21岁'],'session:2'),[])
  memory.remember([{'id':update[0]['id'],'text':'用户22岁'}],'session:3')
  self.assertEqual(len(memory.get()['memories']),1)
  self.assertNotIn('21岁',memory.context())
  self.assertIn('22岁',memory.context())
