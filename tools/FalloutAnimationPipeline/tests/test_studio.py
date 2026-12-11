"""Safety and data tests for the studio workflow; never mutate the live game."""
from pathlib import Path
import json,math,struct,sys,tempfile,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import installation,publishing,test_session
from object_route import Route
from game_test.plugin_records import Record,packed,sub,zstr,records

class TransactionTests(unittest.TestCase):
    def test_complete_install_and_rollback_preserves_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);old=root/'old';new=root/'new';old.write_bytes(b'original\xff')
            result=installation.transact({old:b'changed',new:b'new'},root/'history')
            self.assertEqual(old.read_bytes(),b'changed');installation.rollback(result['receipt'])
            self.assertEqual(old.read_bytes(),b'original\xff');self.assertFalse(new.exists())
    def test_rollback_refuses_later_edits_before_changing_any_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=root/'a';b=root/'b';a.write_bytes(b'a');b.write_bytes(b'b')
            result=installation.transact({a:b'A',b:b'B'},root/'history');b.write_bytes(b'user edit')
            with self.assertRaises(ValueError):installation.rollback(result['receipt'])
            self.assertEqual(a.read_bytes(),b'A');self.assertEqual(b.read_bytes(),b'user edit')
    def test_failed_write_rolls_back_prior_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);a=root/'a';b=root/'b';a.write_bytes(b'a');b.write_bytes(b'b');original=installation.write
            def fail(path,data):
                if Path(path)==b and data==b'B':raise OSError('injected disk error')
                return original(path,data)
            with patch.object(installation,'write',side_effect=fail):
                with self.assertRaises(OSError):installation.transact({a:b'A',b:b'B'},root/'history')
            self.assertEqual(a.read_bytes(),b'a');self.assertEqual(b.read_bytes(),b'b')
    def test_inactive_master_is_not_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'Plugins.txt').write_text('Master.esp\n');(root/'loadorder.txt').write_text('Master.esp\n')
            with self.assertRaises(ValueError):installation.enabled_lists(root,'Child.esp',['Master.esp'])
    def test_dependent_is_enabled_once_after_its_master(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'Plugins.txt').write_text('*Child.esp\n*Master.esp\n');(root/'loadorder.txt').write_text('Child.esp\nMaster.esp\n')
            data=installation.enabled_lists(root,'Child.esp',['Master.esp'])
            self.assertEqual(data[root/'Plugins.txt'],b'*Master.esp\r\n*Child.esp\r\n')

class BindingTests(unittest.TestCase):
    def test_vmad_retains_unrelated_script_array_and_tail(self):
        unrelated=publishing.string('MyQuestScript')+b'\0'+struct.pack('<H',1)+publishing.string('Numbers')+b'\x0d\x01'+struct.pack('<Iii',2,3,4)
        old=publishing.string('FAPLabNPC')+b'\0\0\0';new=publishing.string('FAPPublishedAnimation')+b'\0\0\0'
        raw=struct.pack('<HHH',6,2,2)+unrelated+old+b'TAIL'
        result=publishing.replace_script(raw,new)
        self.assertIn(unrelated,result);self.assertNotIn(b'FAPLabNPC',result);self.assertTrue(result.endswith(new+b'TAIL'))
        self.assertEqual(struct.unpack_from('<H',result,4)[0],2)
    def test_vmad_refuses_unknown_type(self):
        script=publishing.string('Unknown')+b'\0\x01\0'+publishing.string('Struct')+b'\x06\x01'
        with self.assertRaises(ValueError):publishing.replace_script(struct.pack('<HHH',6,2,1)+script,b'')
    def test_real_lab_staging_keeps_source_and_all_non_script_npc_data(self):
        source=publishing.GAME/'Data/FAPAnimationLab.esp';before=installation.digest(source)
        plan=publishing.build(ROOT/'exports/HandWave.hkx',source,'01000801','StudioAutomatedTest',repeat=True,gap=0)
        self.assertEqual(installation.digest(source),before)
        original=next(r for r in records(source,{b'NPC_'}) if r.form_id==0x01000801)
        result=list(records(plan['plugin']));npc=next(r for r in result if r.signature==b'NPC_')
        self.assertEqual([(k,v) for k,v in original.subs() if k!=b'VMAD'],[(k,v) for k,v in npc.subs() if k!=b'VMAD'])
        self.assertEqual(len(result),3);self.assertGreater(plan['repeat_seconds'],plan['duration'])
        self.assertEqual((Path(plan['plugin']).parent/'FAPPublishedAnimation.pex').read_bytes()[:4],bytes.fromhex('dec057fa'))
    def test_publish_installs_into_fake_game_without_replacing_source_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(test_session,'running_games',return_value=[]):
            root=Path(tmp);game=root/'game';data=game/'Data';data.mkdir(parents=True);studio=root/'studio';out=studio/'published/Example';out.mkdir(parents=True)
            home=root/'home';local=home/'AppData/Local/Fallout4';local.mkdir(parents=True)
            (local/'Plugins.txt').write_bytes(b'*Parent.esp\r\n');(local/'loadorder.txt').write_bytes(b'Fallout4.esm\r\nParent.esp\r\n')
            parent=data/'Parent.esp';parent.write_bytes(b'User CK changes');animation=root/'clip.hkx';animation.write_bytes(b'clip')
            plugin=out/'FAP_Example.esp';plugin.write_bytes(b'Independent plugin');(out/'FAPPublishedAnimation.pex').write_bytes(b'compiled')
            script=studio/'FAPPublishedAnimation.psc';script.write_bytes(b'source')
            plan={'identifier':'Example','plugin':str(plugin),'plugin_sha256':installation.digest(plugin),'source_plugin':str(parent),
                'source_sha256':installation.digest(parent),'animation':str(animation),'animation_sha256':installation.digest(animation),
                'script_sha256':installation.digest(out/'FAPPublishedAnimation.pex'),'source_script_sha256':installation.digest(script),
                'animation_path':'Actors/Character/Animations/FAPPublished/Example.hkx','masters':['Fallout4.esm','Parent.esp'],'npc':'01000801'}
            with patch.object(publishing,'GAME',game),patch.object(publishing,'ROOT',studio),patch.object(installation,'ROOT',studio),patch.object(Path,'home',return_value=home):
                result=publishing.install(plan)
                self.assertEqual(parent.read_bytes(),b'User CK changes');self.assertEqual((data/plugin.name).read_bytes(),b'Independent plugin')
                self.assertIn(b'*FAP_Example.esp',(local/'Plugins.txt').read_bytes())
                installation.rollback(result['receipt'])
                self.assertFalse((data/plugin.name).exists());self.assertEqual(parent.read_bytes(),b'User CK changes')
                self.assertEqual((local/'Plugins.txt').read_bytes(),b'*Parent.esp\r\n')
    def test_clip_update_preserves_plugin_and_scripts(self):
        import deployment
        with tempfile.TemporaryDirectory() as tmp,patch.object(test_session,'running_games',return_value=[]):
            root=Path(tmp);data=root/'game/Data';data.mkdir(parents=True);plugin=data/'FAPAnimationLab.esp';plugin.write_bytes(b'CK changes')
            script=data/'Scripts/FAPLabNPC.pex';script.parent.mkdir();script.write_bytes(b'Existing timing')
            slot=r'Actors\Character\Animations\FAPLab\FAPDemo.hkx';target=data/'Meshes'/slot.replace('\\','/');target.parent.mkdir(parents=True);target.write_bytes(b'old')
            with patch.object(deployment,'GAME',data.parent),patch.object(deployment,'slots',return_value=[{'path':slot}]),patch.object(installation,'ROOT',root/'studio'):
                result=deployment.update(ROOT/'exports/HandWave.hkx',slot)
                self.assertEqual(plugin.read_bytes(),b'CK changes');self.assertEqual(script.read_bytes(),b'Existing timing')
                self.assertEqual(target.read_bytes(),(ROOT/'exports/HandWave.hkx').read_bytes())
                installation.rollback(result['transaction']['receipt']);self.assertEqual(target.read_bytes(),b'old')

class QualityTests(unittest.TestCase):
    def test_clean_wave_has_matching_rotation_endpoints(self):
        from quality import analyze
        result=analyze(ROOT/'exports/HandWave.hkx',loop=True)
        self.assertLess(result['metrics']['loop_rotation_seam']['maximum_degrees'],.1)
        self.assertFalse(result['warnings'])
    def test_wrist_rotation_seam_is_detected_without_wrist_position_change(self):
        from quality import analyze
        from validate_hkx import load_reader
        from skeleton_pose import multiply
        module=load_reader();animation=module.load_fo4_animation(ROOT/'exports/HandWave.hkx')
        index=animation.bone_names.index('RArm_Hand');track=animation.tracks[index]
        track.rotations[-1]=multiply((0,0,math.sin(math.pi/4),math.cos(math.pi/4)),track.rotations[0])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'wrist.hkx';module.write_fo4_animation(str(path),animation);result=analyze(path,loop=True)
        self.assertLess(result['metrics']['loop_pose_seam_units']['RArm_Hand'],.01)
        self.assertGreater(result['metrics']['loop_rotation_seam']['maximum_degrees'],89)
        self.assertTrue(any('Loop rotations' in warning for warning in result['warnings']))

class RouteTests(unittest.TestCase):
    def test_station_spacing_acceleration_door_and_wheel_sync(self):
        route=Route({});self.assertEqual(len(route.stations),13);self.assertEqual(route.stations[-1],600)
        samples=[route.sample(i) for i in range(route.frames+1)]
        speeds=[(b['distance']-a['distance'])*route.fps for a,b in zip(samples,samples[1:])]
        self.assertLessEqual(max(speeds),route.speed+.001);self.assertGreater(max(speeds),7.8)
        for start in route.starts:
            self.assertTrue(all(samples[j]['distance']==samples[start]['distance'] for j in range(start,start+route.dwell_frames)))
            self.assertEqual(samples[start+route.dwell_frames]['door'],0)
            self.assertLess(speeds[start+route.dwell_frames],.01)
        self.assertTrue(all(s['door']==0 for s in samples if s['moving']))
        self.assertAlmostEqual(math.dist(samples[0]['point'],samples[-1]['point']),0,places=7)
        self.assertAlmostEqual(math.remainder(samples[-1]['wheel'],math.tau),0,places=7)
    def test_closed_path_arc_length_and_height(self):
        route=Route({'path_m':[[0,0,0],[3,0,0],[3,4,0]],'station_spacing_m':4})
        self.assertEqual(route.length,12);self.assertEqual(route.stations,[0,4,8]);self.assertEqual(route.point(3)[0],(3,0,0))
    def test_bad_timing_and_dimensions_rejected(self):
        for config in ({'radius_m':float('nan')},{'speed_m_s':0},{'door_s':10},{'path_m':[[0,0,0],[0,0,0],[2,2,0]]}):
            with self.subTest(config=config),self.assertRaises(ValueError):Route(config)

class TestProfileTests(unittest.TestCase):
    def fake_game(self,root):
        data=root/'game/Data';data.mkdir(parents=True)
        (data/'Fallout4.esm').write_bytes(packed(Record(b'TES4',0,0,sub('HEDR',struct.pack('<fII',1,0,0x800)))))
        (data/'Demo.esp').write_bytes(packed(Record(b'TES4',0,0,sub('MAST',zstr('Fallout4.esm'))+sub('DATA',b'\0'*8))))
        return data.parent
    def test_profile_is_retained_and_recoverable_with_all_settings(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(test_session,'running_games',return_value=[]):
            root=Path(tmp);local=root/'local';settings=root/'settings';local.mkdir();settings.mkdir();original={}
            for parent,names in ((local,['Plugins.txt','loadorder.txt']),(settings,['Fallout4.ini','Fallout4Prefs.ini'])):
                for name in names:
                    path=parent/name;path.write_bytes(b'[General]\r\nold=value\r\n');original[path]=path.read_bytes()
            lock=root/'lock.json';data=test_session.prepare('TestCell',['Demo.esp'],local,settings,lock,root/'history',self.fake_game(root))
            self.assertTrue(lock.exists());self.assertIn(b'coc TestCell',(settings/'Fallout4.ini').read_bytes())
            self.assertTrue((settings/'Fallout4Custom.ini').exists())
            (settings/'Fallout4Prefs.ini').write_bytes(b'game changed settings')
            with patch.object(test_session,'running_games',return_value=[99]):
                with self.assertRaises(RuntimeError):test_session.restore(data['journal'],lock)
            test_session.restore(data['journal'],lock)
            for path,raw in original.items():self.assertEqual(path.read_bytes(),raw)
            self.assertFalse((settings/'Fallout4Custom.ini').exists());self.assertFalse(lock.exists())
    def test_live_game_prevents_any_profile_mutation(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(test_session,'running_games',return_value=[99]):
            lock=Path(tmp)/'lock'
            with self.assertRaises(RuntimeError):test_session.prepare('TestCell',[],lock=lock)
            self.assertFalse(lock.exists())
    def test_utf16_ini_keeps_encoding_and_one_command(self):
        raw='[General]\nfoo=1\nsStartingConsoleCommand=old\n[Display]\nwidth=1'.encode('utf-16')
        text=test_session.ini_setting(raw,'General','sStartingConsoleCommand','coc NewCell').decode('utf-16')
        self.assertEqual(text.count('sStartingConsoleCommand='),1);self.assertIn('foo=1',text);self.assertIn('coc NewCell',text)
    def test_evidence_does_not_claim_visual_or_root_motion_verification(self):
        report=test_session.parse_evidence('stamp FAP_PLAY|Demo|True\nstamp FAP_MOTION|Demo|0|0|0|3|4|0')
        self.assertEqual(report['actor_displacements'][0]['distance_units'],5);self.assertFalse(report['visual_playback_verified'])
    def test_running_session_restores_only_after_process_exit(self):
        self.exercise_process(False)
    def test_interruption_terminates_owned_process_before_restoring(self):
        self.exercise_process(True)
    def exercise_process(self,interrupt):
        with tempfile.TemporaryDirectory() as tmp,patch.object(test_session,'running_games',return_value=[]):
            root=Path(tmp);local=root/'local';local.mkdir();original=b'*User.esp\r\n';(local/'Plugins.txt').write_bytes(original)
            settings=root/'settings';lock=root/'lock';game=self.fake_game(root);prepare=test_session.prepare
            process=type('Process',(),{})();process.pid=123;process.returncode=None;process.terminated=False;process.polls=0
            def poll():
                process.polls+=1
                if process.terminated or (not interrupt and process.polls>=3):process.returncode=0
                return process.returncode
            def terminate():process.terminated=True
            process.poll=poll;process.terminate=terminate;process.wait=lambda timeout:None
            class Stop:
                def wait(self,seconds):
                    self_assert=(local/'Plugins.txt').read_bytes()!=original
                    if not self_assert:raise AssertionError('Settings were restored while the process was still running')
                    if interrupt:raise KeyboardInterrupt()
                    return False
            def prepared(cell,plugins,**kwargs):return prepare(cell,plugins,local,settings,lock,root/'history',game)
            restore=test_session.restore
            def restored(journal):
                if process.poll() is None:raise AssertionError('Attempted restoration before process exit')
                return restore(journal,lock)
            with patch.object(test_session,'prepare',side_effect=prepared),patch.object(test_session,'restore',side_effect=restored),patch.object(test_session.subprocess,'Popen',return_value=process):
                if interrupt:
                    with self.assertRaises(KeyboardInterrupt):test_session.run('TestCell',['Demo.esp'],Stop(),lambda _:None)
                    self.assertTrue(process.terminated)
                else:test_session.run('TestCell',['Demo.esp'],Stop(),lambda _:None)
            self.assertEqual((local/'Plugins.txt').read_bytes(),original);self.assertFalse(lock.exists())

if __name__=='__main__':unittest.main()
