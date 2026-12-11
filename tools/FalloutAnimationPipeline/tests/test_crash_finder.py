import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import crash_finder,test_session
import test_route_plan as fixtures

class CrashTests(unittest.TestCase):
 def test_pair_across_plugin_and_dll_dimensions(self):
  result=crash_finder.ddmin(['P:a','P:b','P:c','D:x','D:y'],lambda v:'crash' if {'P:b','D:y'}<=set(v) else 'survived')
  self.assertEqual(set(result),{'P:b','D:y'})
 def test_startup_exit_is_not_a_reproduced_cell_crash(self):
  self.assertEqual(crash_finder.classify(84,False),'inconclusive')
  self.assertEqual(crash_finder.classify(0,False),'inconclusive')
  self.assertEqual(crash_finder.classify(0xc0000005,False),'crash')
  self.assertEqual(crash_finder.classify(84,False,True),'crash')
  self.assertEqual(crash_finder.classify(1,True),'survived')
 def test_empty_single_and_inconclusive(self):
  self.assertEqual(crash_finder.ddmin(['a'],lambda v:'crash'),[])
  self.assertEqual(crash_finder.ddmin(['a'],lambda v:'crash' if v else 'survived'),['a'])
  with self.assertRaisesRegex(RuntimeError,'Inconclusive'):crash_finder.ddmin(['a'],lambda v:'inconclusive')
 def test_trial_times_only_one_owned_running_game(self):
  with tempfile.TemporaryDirectory() as d:
   folder=Path(d);seen=[]
   def run(*args,on_tick,stop,**kwargs):
    for state,pid in [('waiting-for-game',None),('running',10),('running',10),('waiting-unattributed-game',None),('running',20),('running',20),('running',20)]:
     on_tick({'state':state,'pid':pid});seen.append(stop.is_set())
    return {'exit_code':1,'journal':'test','owned_processes':[]}
   with patch.object(test_session,'run',side_effect=run),patch.object(crash_finder.time,'monotonic',side_effect=[10,20,1200,1430,1441]):
    result=crash_finder.trial({'seconds':240,'cell':'FAPtraintest'},[],[],folder,folder)
   self.assertEqual(seen,[False]*6+[True]);self.assertEqual(result['outcome'],'survived')
 def test_trial_retains_exception_exit_before_process_handoff(self):
  with tempfile.TemporaryDirectory() as d,patch.object(test_session,'run',return_value={'exit_code':0,'journal':'test','owned_processes':[{'game':True,'exit_code':0xc0000005}]}):
   result=crash_finder.trial({'seconds':240,'cell':'FAPtraintest'},[],[],Path(d),Path(d))
   self.assertEqual(result['outcome'],'crash')
 def test_master_closure_and_resume(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);data=fixtures.fake_game(root);game=data.parent
   (game/'Fallout4.exe').write_bytes(b'game');(game/'f4se_loader.exe').write_bytes(b'f4se')
   directory=data/'F4SE/Plugins';directory.mkdir(parents=True);(directory/'bad.dll').write_bytes(b'bad');(directory/'good.dll').write_bytes(b'good')
   c=root/'config.json';c.write_text(json.dumps({'cell':'FAPtraintest','plugins':['FAPAnimationLab.esp'],'dlls':['bad.dll','good.dll'],'seconds':240,'retries':2}))
   calls=[]
   def trial(config,plugins,dlls,folder,game):
    calls.append((plugins,dlls));return {'outcome':'crash' if 'FAPAnimationLab.esp' in plugins and 'bad.dll' in dlls else 'survived'}
   with patch.object(test_session,'LOCK',root/'active.json'):
    result=crash_finder.run(c,root/'journal.json',game,trial,lambda _:None);count=len(calls)
    self.assertEqual(result['plugins'],['Fallout4.esm','FAPAnimationLab.esp']);self.assertEqual(result['dlls'],['bad.dll'])
    crash_finder.run(c,root/'journal.json',game,trial,lambda _:None);self.assertEqual(len(calls),count)
    (directory/'good.dll').write_bytes(b'edited')
    with self.assertRaisesRegex(ValueError,'changed'):crash_finder.run(c,root/'journal.json',game,trial,lambda _:None)
 def test_dll_recovery_after_owner_death_and_conflict(self):
  with tempfile.TemporaryDirectory() as d,patch.object(test_session,'running_games',return_value=[]):
   root=Path(d);data=fixtures.fake_game(root);dlls=data/'F4SE/Plugins';dlls.mkdir(parents=True)
   (dlls/'a.dll').write_bytes(b'A');(dlls/'b.dll').write_bytes(b'B')
   lock=root/'active.json'
   state=test_session.prepare('FAPtraintest',['FAPAnimationLab.esp'],root/'local',root/'settings',lock,root/'history',data.parent,dlls=['a.dll'])
   self.assertTrue((dlls/'a.dll').exists());self.assertFalse((dlls/'b.dll').exists())
   (dlls/'b.dll').write_bytes(b'user new version')
   with self.assertRaisesRegex(RuntimeError,'restore conflict'):test_session.restore(state['journal'],lock)
   self.assertEqual((dlls/'b.dll').read_bytes(),b'user new version')
   (dlls/'b.dll').unlink()
   info=json.loads(lock.read_text());info['owner_pid']=99999999;lock.write_text(json.dumps(info))
   with patch.object(test_session,'owner_alive',return_value=False):test_session.restore(state['journal'],lock)
   self.assertEqual((dlls/'b.dll').read_bytes(),b'B');self.assertFalse(lock.exists())
   test_session.restore(state['journal'],lock)
if __name__=='__main__':unittest.main()
