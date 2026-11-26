import json,tempfile,threading,time,unittest,socket
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from interview_agent.bootstrap import create_application
from interview_agent.config import Settings
from interview_agent.domain import Completion,ModelError,ConflictError

class PausingModel:
 name='deepseek-flash'
 def __init__(self):self.started=threading.Event();self.calls=0;self.fail=False
 def stream(self,messages,options,on_delta,on_reasoning=lambda text:None):
  self.calls+=1
  if self.calls==1:
   on_delta('已经生成的内容。');self.started.set()
   if self.fail:raise ModelError('modelUnauthorized')
   while True:time.sleep(.01);on_reasoning('思考中')
  on_delta('继续的内容。');return Completion('继续的内容。',self.name)
class TaskTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.model=PausingModel()
  self.app=create_application(Settings(Path(self.tmp.name)),model=self.model);self.sid=self.app.sessions.store.create().id;self.app.sessions.select_skill(self.sid,'')
 def start(self,body=None):
  self.result={};self.error=[]
  def run():
   try:self.result.update(self.app.chat.tasks.run(self.sid,body or {'message':'长回答','request_id':'a'*32},'messages',lambda *a,**k:None))
   except Exception as e:self.error.append(e)
  thread=threading.Thread(target=run);thread.start();self.assertTrue(self.model.started.wait(2));return thread
 def test_stop_preserves_partial_then_continue(self):
  thread=self.start();self.app.chat.tasks.stop(self.sid,'a'*32);thread.join(2);self.assertFalse(thread.is_alive());self.assertFalse(self.error)
  task=self.app.chat.tasks.get(self.sid);self.assertEqual(task['state'],'stopped');self.assertEqual(self.model.calls,1)
  self.assertEqual(task['partial'],'已经生成的内容。');self.assertEqual(self.app.sessions.get(self.sid)['turns'],[])
  result=self.app.chat.tasks.run(self.sid,{'task_id':task['id'],'mode':'continue'},'recover',lambda *a,**k:None)
  self.assertEqual(result['task']['state'],'completed');self.assertEqual(result['turn']['answer'],'已经生成的内容。继续的内容。')
 def test_failure_retry_and_duplicate_guard(self):
  self.model.fail=True;thread=self.start();thread.join(2)
  task=self.app.chat.tasks.get(self.sid);self.assertEqual(task['state'],'failed');self.assertTrue(task['partial'])
  result=self.app.chat.tasks.run(self.sid,{'task_id':task['id'],'mode':'retry'},'recover',lambda *a,**k:None)
  self.assertEqual(result['turn']['answer'],'继续的内容。')
 def test_running_task_cannot_be_overwritten(self):
  thread=self.start()
  try:
   with self.assertRaises(ConflictError):self.app.chat.tasks.run(self.sid,{'message':'duplicate'},'messages',lambda *a,**k:None)
   with self.assertRaises(ConflictError):self.app.chat.tasks.stop(self.sid,'b'*32)
  finally:self.app.chat.tasks.stop(self.sid,'a'*32);thread.join(2)
 def test_session_read_remains_available_during_generation(self):
  thread=self.start();read=threading.Event()
  reader=threading.Thread(target=lambda:(self.app.sessions.get(self.sid),read.set()));reader.start()
  try:self.assertTrue(read.wait(1),'refresh must not wait for generation to finish')
  finally:self.app.chat.tasks.stop(self.sid,'a'*32);thread.join(2);reader.join(2)
 def test_interrupted_checkpoint_recovers_after_restart(self):
  from interview_agent.application.tasks import TaskManager
  manager=self.app.chat.tasks
  manager.persist({'id':'b'*32,'session_id':self.sid,'state':'running','started_at':'2026-11-26T00:00:00+00:00','seconds':1,'partial':'前文','request':{'message':'问题'},'phase':'generateResponse'})
  recovered=TaskManager(manager.root,self.app.chat).get(self.sid)
  self.assertEqual(recovered['state'],'failed');self.assertEqual(recovered['error'],'taskInterrupted');self.assertNotIn('request',recovered)
 def test_real_upstream_socket_is_closed_on_stop(self):
  ready=threading.Event();disconnected=threading.Event()
  class Handler(BaseHTTPRequestHandler):
   def do_POST(self):
    self.rfile.read(int(self.headers['Content-Length']));self.send_response(200);self.send_header('Content-Type','text/event-stream');self.end_headers()
    self.wfile.write(b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n');self.wfile.flush();ready.set()
    self.connection.settimeout(3)
    try:
     if self.connection.recv(1)==b'':disconnected.set()
    except OSError:pass
   def log_message(self,*args):pass
  server=ThreadingHTTPServer(('127.0.0.1',0),Handler);server.daemon_threads=True
  threading.Thread(target=server.serve_forever,daemon=True).start();self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
  from interview_agent.infrastructure.models import DeepSeekModel
  model=DeepSeekModel(Settings(Path(self.tmp.name),api_key='test',api_url=f'http://127.0.0.1:{server.server_port}/chat',timeout=10))
  self.app.models.clients[model.name]=model;self.app.models.default=model.name
  result={};thread=threading.Thread(target=lambda:result.update(self.app.chat.tasks.run(self.sid,{'message':'test','request_id':'c'*32},'messages',lambda *a,**k:None)));thread.start()
  self.assertTrue(ready.wait(2));self.app.chat.tasks.stop(self.sid,'c'*32);thread.join(2)
  self.assertFalse(thread.is_alive());self.assertTrue(disconnected.wait(2));self.assertEqual(result['task']['state'],'stopped')
