"""Lifecycle acceptance: fake relaunchers, creation identities, held profiles and debugger handoffs. No games launch."""
import ctypes,json,os,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import owned_process as op,test_session,windows_debug

class Clock:
 def __init__(self):self.now=0
 def __call__(self):return self.now
 def advance(self,amount=.25):self.now+=amount
class State:
 def __init__(self,pid,parent,created,path):self.pid=pid;self.parent=parent;self.created=created;self.path=Path(path).resolve();self.alive=True;self.code=None;self.ended=0
 def end(self,code=0,ended=500):self.alive=False;self.code=code;self.ended=ended
class Handle:
 def __init__(self,state,backend,control=False):self.state=state;self.backend=backend;self.pid=state.pid;self.path=state.path;self.created=state.created;self.control=control;self._handle=state.pid*100+(1 if control else 2);self.closed=False
 def poll(self):return None if self.state.alive else self.state.code
 def exit_time(self):return self.state.ended
 def terminate(self):
  if not self.control:raise RuntimeError('Unowned process control')
  self.backend.terminated.append(self.pid);self.state.end(1)
 def close(self):self.closed=True
class Root:
 def __init__(self,state):self.state=state;self.pid=state.pid;self.args=[str(state.path)];self._handle=state.pid*100+1;self.terminated=False
 def poll(self):return None if self.state.alive else self.state.code
 def terminate(self):self.terminated=True;self.state.end(1)
class Backend:
 def __init__(self,states):self.states={s.pid:s for s in states};self.terminated=[]
 def wrap(self,root):return Handle(root.state,self,True)
 def open(self,pid,control=False):
  if pid not in self.states or not self.states[pid].alive:raise OSError('Process vanished')
  return Handle(self.states[pid],self,control)
 def snapshot(self):return [{'pid':s.pid,'parent':s.parent,'name':s.path.name} for s in self.states.values() if s.alive]

class OwnershipTests(unittest.TestCase):
 def setup_tree(self,root_name='Fallout4.exe',grace=1):
  clock=Clock();state=State(1,999,100,ROOT/root_name);backend=Backend([state]);root=Root(state);tree=op.Process(root,ROOT/'Fallout4.exe',backend,clock,grace=grace,launch_timeout=2)
  return clock,state,backend,tree
 def test_direct_relaunch_handoff_has_no_false_exit(self):
  clock,state,b,tree=self.setup_tree();self.assertIsNone(tree.poll());self.assertEqual(tree.pid,1)
  child=State(2,1,150,ROOT/'Fallout4.exe');b.states[2]=child;state.end(84,200);clock.advance()
  self.assertIsNone(tree.poll());self.assertEqual(tree.pid,2);self.assertEqual(tree.lifecycle_info()['owned_processes'][1]['parent_pid'],1)
  child.end(0,300);clock.advance();self.assertIsNone(tree.poll());clock.advance(1);self.assertEqual(tree.poll(),0)
  self.assertIn(2,[r['pid'] for r in tree.history]);tree.close()
 def test_observed_intermediate_launch_and_f4se_root(self):
  clock,loader,b,tree=self.setup_tree('f4se_loader.exe');helper=State(2,1,120,ROOT/'helper.exe');b.states[2]=helper
  self.assertIsNone(tree.poll());self.assertIsNone(tree.pid)
  loader.end(0,140);helper.end(0,200);game=State(3,2,180,ROOT/'Fallout4.exe');b.states[3]=game;clock.advance()
  self.assertIsNone(tree.poll());self.assertEqual(tree.pid,3);self.assertEqual(tree.parents[3],2)
  tree.terminate();self.assertEqual(b.terminated,[3]);tree.close()
 def test_broker_or_manual_game_is_never_owned_or_killed(self):
  clock,state,b,tree=self.setup_tree();tree.poll();state.end(84,200);other=State(9,77,300,ROOT/'Fallout4.exe');b.states[9]=other;clock.advance()
  self.assertIsNone(tree.poll());self.assertEqual(tree.state,'waiting-unattributed-game');self.assertEqual(tree.unattributed_pids,[9]);self.assertIsNone(tree.pid)
  tree.terminate();self.assertTrue(other.alive);self.assertNotIn(9,b.terminated)
  other.end();clock.advance();tree.poll();clock.advance(1);self.assertEqual(tree.poll(),84);tree.close()
 def test_pid_reuse_parent_creation_check_and_other_executable(self):
  clock,state,b,tree=self.setup_tree();tree.poll();state.end(0,200)
  unrelated=State(9,1,300,ROOT/'Fallout4.exe');alternate=State(8,1,150,ROOT/'other/Fallout4.exe');b.states.update({9:unrelated,8:alternate});clock.advance()
  self.assertIsNone(tree.poll());self.assertEqual(set(tree.unattributed_pids),{8,9});tree.terminate()
  self.assertTrue(unrelated.alive and alternate.alive);self.assertEqual(b.terminated,[]);tree.close()
 def test_stop_closes_all_owned_games_and_keeps_foreign_game(self):
  clock,state,b,tree=self.setup_tree();child=State(2,1,150,ROOT/'Fallout4.exe');foreign=State(9,77,80,ROOT/'Fallout4.exe');b.states.update({2:child,9:foreign});tree.poll()
  self.assertEqual(tree.pid,2);tree.terminate();self.assertEqual(set(b.terminated),{1,2});self.assertTrue(foreign.alive);tree.close()
 def test_final_child_exit_code_is_not_replaced_by_live_bootstrap(self):
  clock,state,b,tree=self.setup_tree();child=State(2,1,150,ROOT/'Fallout4.exe');b.states[2]=child;tree.poll();self.assertEqual(tree.pid,2)
  child.end(0xc0000005,200);clock.advance();self.assertIsNone(tree.poll());self.assertIsNone(tree.pid);self.assertEqual(tree.state,'waiting-for-owned-exit')
  state.end(0,250);clock.advance();tree.poll();clock.advance(1);self.assertEqual(tree.poll(),0xc0000005);tree.close()
 def test_stop_also_closes_a_later_observed_proven_child(self):
  clock,state,b,tree=self.setup_tree();tree.poll();tree.terminate()
  child=State(2,1,150,ROOT/'Fallout4.exe');foreign=State(9,77,180,ROOT/'Fallout4.exe');b.states.update({2:child,9:foreign});clock.advance()
  self.assertIsNone(tree.poll());self.assertIn(2,b.terminated);self.assertFalse(child.alive);self.assertTrue(foreign.alive);self.assertEqual(tree.unattributed_pids,[9]);tree.close()

class SessionTests(unittest.TestCase):
 def exercise(self,stop_child=False):
  with tempfile.TemporaryDirectory() as d:
   folder=Path(d);clock=Clock();first=State(1,999,100,ROOT/'Fallout4.exe');backend=Backend([first]);tree=op.Process(Root(first),ROOT/'Fallout4.exe',backend,clock,grace=0)
   journal=folder/'session.json';profile=folder/'profile';profile.write_bytes(b'isolated');data={'state':'prepared','pid':None,'journal':str(journal),'settings':str(folder),'started':0,'plugins':[],'files':[],'preflight':{}};journal.write_text(json.dumps(data));seen=[];restores=[]
   def tick(state):
    self.assertEqual(profile.read_bytes(),b'isolated');seen.append(state['pid'])
    if state['pid']==1:
     first.end(84,200);backend.states[2]=State(2,1,150,ROOT/'Fallout4.exe')
    elif state['pid']==2:
     self.assertEqual(json.loads(journal.read_text())['pid'],2)
     if not stop_child:backend.states[2].end(0,300)
   class Stop:
    def wait(self,seconds):clock.advance();return stop_child and tree.pid==2
   def restore(path):
    self.assertFalse(any(s.alive for s in backend.states.values()));restores.append(True);profile.write_bytes(b'original');value=json.loads(journal.read_text());value['state']='restored';journal.write_text(json.dumps(value));return value
   with patch.object(test_session,'prepare',return_value=data),patch.object(test_session,'profile_changes',return_value=[]),patch.object(test_session,'restore',side_effect=restore),patch.object(test_session,'running_games',side_effect=lambda:[s.pid for s in backend.states.values() if s.alive]):
    result=test_session.run('TestCell',[],Stop(),lambda _:None,process_factory=lambda *a,**k:tree,on_tick=tick)
   self.assertEqual(result['state'],'restored');self.assertTrue(restores);self.assertEqual(profile.read_bytes(),b'original');self.assertIn(2,seen)
   self.assertEqual(2 in backend.terminated,stop_child)
 def test_no_premature_restore_and_journal_tracks_child(self):self.exercise()
 def test_stop_terminates_owned_child_before_restore(self):self.exercise(True)
 def test_recovery_guard_after_owner_death(self):
  with tempfile.TemporaryDirectory() as d:
   folder=Path(d);target=folder/'profile';before=folder/'before';target.write_bytes(b'isolated');before.write_bytes(b'original');journal=folder/'session.json';lock=folder/'active.json'
   from installation import digest
   journal.write_text(json.dumps({'state':'running','pid':2,'files':[{'path':str(target),'before':str(before),'before_sha256':digest(before)}]}));lock.write_text(json.dumps({'owner_pid':99999999,'journal':str(journal)}))
   with patch.object(test_session,'owner_alive',return_value=False),patch.object(test_session,'running_games',return_value=[2]):
    with self.assertRaisesRegex(RuntimeError,'Close Fallout'):test_session.restore(journal,lock)
   self.assertEqual(target.read_bytes(),b'isolated');self.assertTrue(lock.exists())
   with patch.object(test_session,'owner_alive',return_value=False),patch.object(test_session,'running_games',return_value=[]):test_session.restore(journal,lock)
   self.assertEqual(target.read_bytes(),b'original');self.assertFalse(lock.exists())

class DebuggerTests(unittest.TestCase):
 def test_debugger_detaches_old_and_attaches_only_tracker_pid(self):
  with tempfile.TemporaryDirectory() as d:
   calls=[]
   class API:
    def WaitForDebugEvent(self,*args):return False
    def DebugActiveProcessStop(self,pid):calls.append(('detach',pid));return True
    def DebugActiveProcess(self,pid):calls.append(('attach',pid));return True
    def DebugSetProcessKillOnExit(self,value):calls.append(('kill_on_exit',value));return True
    def CloseHandle(self,handle):calls.append(('close',handle))
   class Tracked:
    pid=1;_handle=101;returncode=None
    def poll(self):self.pid=2;self._handle=202;return None
    def lifecycle_info(self):return {'pid':self.pid,'owned_processes':[{'pid':2}]}
   process=object.__new__(windows_debug.Process);process.api=API();process.process=Tracked();process.pid=1;process.log=Path(d)/'debug.json';process.modules={0x1000:'old-game.exe'};process.module_sizes={0x1000:4096};process.process_modules={};process.events=[];process.handles=[];process.attach_at=0;process.attached=True;process.debug_handle=101;process.attach_failed=set()
   self.assertIsNone(process.poll());self.assertEqual(process.pid,2);self.assertIn(('detach',1),calls);self.assertIn(('attach',2),calls);self.assertIn(('kill_on_exit',False),calls)
   self.assertEqual(process.debug_handle,202);self.assertIn('1',process.process_modules);self.assertNotIn(('close',101),calls)

@unittest.skipUnless(os.name=='nt','Windows read-only identity check')
class WindowsIdentityTests(unittest.TestCase):
 def test_snapshot_and_own_python_identity_read_only(self):
  backend=op.Windows();self.assertTrue(any(row['pid']==os.getpid() for row in backend.snapshot()));handle=backend.open(os.getpid(),False)
  try:
   self.assertEqual(handle.pid,os.getpid());self.assertGreater(handle.created,0);self.assertIsNone(handle.poll())
   with self.assertRaises(RuntimeError):handle.terminate()
  finally:handle.close()

if __name__=='__main__':unittest.main()
