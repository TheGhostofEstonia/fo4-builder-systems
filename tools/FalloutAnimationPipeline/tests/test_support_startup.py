"""Execute generated startup control flow; compile actual scripts and check measurement gates."""
from pathlib import Path
import copy,json,re,sys,tempfile,unittest
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import experiment_startup as startup
import carrying,passenger_probe,train_driving
from game_test.plugin_records import records
from train_runtime import decode_vmad
import test_train_runtime as fixtures


def timer(scope,body=None,variables=('placedAfterLoad','attempts')):
    # Run the generated nonlatent branch logic, rather than duplicate the algorithm.
    # This checks ordering, not Papyrus engine/physics behavior; compilation is separate.
    if body is None:body=startup.SOURCE.split('Event OnTimer(Int timerID)',1)[1].split('EndEvent',1)[0]
    lines=['def tick(timerID):','    global '+', '.join(variables)];indent=1
    for raw in body.splitlines():
        text=raw.strip()
        if not text:continue
        if text.startswith('Debug.Trace('):lines.append('    '*indent+'pass');continue
        if text in ('EndIf',):indent-=1;continue
        text=text.replace('&&',' and ').replace('||',' or ');text=re.sub(r'!(?!=)','not ',text)
        text=re.sub(r'\btrue\b','True',text);text=re.sub(r'\bfalse\b','False',text)
        if text.startswith(('ElseIf ','Else')):
            indent-=1;text=('elif '+text[7:]+':') if text.startswith('ElseIf ') else 'else:'
            lines.append('    '*indent+text);indent+=1;continue
        if text.startswith('If '):lines.append('    '*indent+'if '+text[3:]+':');indent+=1;continue
        text=re.sub(r'^(Actor|Bool|Int|Float) ','',text)
        if text=='Return':text='return'
        lines.append('    '*indent+text)
    exec('\n'.join(lines),scope);return scope['tick']


class StartupOrderTests(unittest.TestCase):
    def scope(self):
        calls=[];state={'loaded':False,'player_loaded':True,'running':True}
        player=SimpleNamespace(MoveTo=lambda target,x,y,z,match:calls.append(('move',x,y,z,match)),Is3DLoaded=lambda:state['player_loaded'])
        target=SimpleNamespace(Is3DLoaded=lambda:state['loaded'],GetPositionX=lambda:100,GetPositionY=lambda:200,GetPositionZ=lambda:10,
            Activate=lambda *a:calls.append(('activate',)) or True)
        # Quest.Stop() ends IsRunning(); a timer event still queued afterwards must do nothing.
        scope={'Target':target,'Game':SimpleNamespace(GetPlayer=lambda:player),'OffsetX':1,'OffsetY':2,'OffsetZ':82,
            'placed':False,'placedAfterLoad':False,'attempts':0,'ActivateTarget':True,'StartTimer':lambda *a:calls.append(('timer',*a)),
            'IsRunning':lambda:state['running'],'Stop':lambda:(calls.append(('stop',)),state.update(running=False))}
        return scope,state,calls
    def test_place_once_after_both_3d_load_then_activate_on_later_tick(self):
        scope,state,calls=self.scope();tick=timer(scope);tick(1);tick(1)
        self.assertEqual([c[0] for c in calls],['timer','timer'])
        state['loaded']=True;state['player_loaded']=False;tick(1);self.assertFalse(any(c[0]=='move' for c in calls))
        state['player_loaded']=True;tick(1)
        self.assertEqual(sum(c[0]=='move' for c in calls),1);self.assertEqual(calls[-2],('move',1,2,82,False));self.assertNotIn(('activate',),calls)
        tick(1);self.assertLess(calls.index(('move',1,2,82,False)),calls.index(('activate',)));self.assertEqual(calls[-1],('stop',))
        stopped=list(calls);tick(1);self.assertEqual(calls,stopped)
    def test_unload_after_placement_cancels_and_loading_timeout_is_bounded(self):
        scope,state,calls=self.scope();tick=timer(scope);tick(1);state['loaded']=True;tick(1)
        state['loaded']=False;tick(1);self.assertEqual(calls[-1],('stop',))
        self.assertEqual(sum(c[0]=='move' for c in calls),1);self.assertNotIn(('activate',),calls)
        scope,state,calls=self.scope();tick=timer(scope);tick(1)
        for _ in range(29):tick(1)
        self.assertEqual(scope['attempts'],30);self.assertEqual(calls[-1],('stop',));self.assertNotIn(('activate',),calls)
    def test_real_startup_script_compiles_and_invalid_offset_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'quest'
            with self.assertRaises(ValueError):startup.build('Bad',0x1000800,0x1000801,out,offset=(0,0,float('nan')))
            self.assertFalse(out.exists())
            _,result=startup.build('Startup13',0x1000800,0x1000801,out,offset=(0,0,82))
            self.assertEqual(Path(result['pex']).read_bytes()[:4],bytes.fromhex('dec057fa'))


class ControllerStateTests(unittest.TestCase):
    def scope(self,rider_z=20):
        calls=[]
        state=dict(running=False,starting=False,queued=False,ownsMotion=False,generation=0,loadAttempts=0,
            Baked=True,AutoStart=False,ParkedSequence='Parked',CaseName='Unit',OriginX=0,OriginY=0,OriginZ=0,StandHeight=20,
            target=1,epochDays=0,epochReal=0,Is3DLoaded=lambda:True,GetPositionX=lambda:0,GetPositionY=lambda:0,GetPositionZ=lambda:0,
            Game=SimpleNamespace(GetPlayer=lambda:SimpleNamespace(GetPositionZ=lambda:rider_z)),Math=SimpleNamespace(Abs=abs),
            Utility=SimpleNamespace(GetCurrentGameTime=lambda:1,GetCurrentRealTime=lambda:1),Debug=SimpleNamespace(Notification=lambda *a:None),
            Setup=lambda:calls.append('setup'),RecordSample=lambda:calls.append('sample'),Travel=lambda:calls.append('travel'),
            StartTimer=lambda *a:calls.append(('timer',*a)),CancelTimer=lambda *a:calls.append(('cancel',*a)),
            StopTranslation=lambda:calls.append('stop_translation'))
        variables=('running','starting','queued','ownsMotion','generation','loadAttempts','target','epochDays','epochReal')
        begin=timer(state,carrying.SCRIPT.split('Function BeginStudy()',1)[1].split('EndFunction',1)[0],variables)
        stop=timer(state,carrying.SCRIPT.split('Function StopStudy()',1)[1].split('EndFunction',1)[0],variables)
        state['StopStudy']=lambda:stop(0)
        return state,calls,begin,stop
    def test_reentrant_start_and_cancel_during_native_animation(self):
        for cancel in (False,True):
            with self.subTest(cancel=cancel):
                state,calls,begin,stop=self.scope()
                def animation(name,*args):
                    calls.append(name)
                    if name=='FAPObjectLoop':
                        if cancel:stop(0)
                        else:begin(0)
                    return True
                state['PlayGamebryoAnimation']=animation
                begin(0)
                self.assertEqual(calls.count('FAPObjectLoop'),1)
                self.assertEqual(calls.count('setup'),1)
                self.assertEqual(state['running'],not cancel);self.assertFalse(state['starting'])
                self.assertEqual('sample' in calls,not cancel)
                self.assertNotIn('stop_translation',calls)
    def test_failed_initial_support_never_touches_platform_motion(self):
        state,calls,begin,stop=self.scope(-100)
        state['PlayGamebryoAnimation']=lambda *a:calls.append('animation')
        begin(0)
        self.assertFalse(state['running']);self.assertFalse(state['ownsMotion']);self.assertFalse(state['starting'])
        self.assertNotIn('animation',calls);self.assertNotIn('stop_translation',calls);self.assertNotIn('setup',calls)


class SupportEvidenceTests(unittest.TestCase):
    def test_legacy_physics_controller_is_rejected_before_install(self):
        import asset_package
        with tempfile.TemporaryDirectory() as tmp,patch.object(asset_package,'install') as install:
            root=Path(tmp);study=root/'study.json';study.write_text(json.dumps({'auto_case':'reference'}),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'predates the physics-control repair'):carrying.playtest(study,root/'output',physics_fix=False)
            install.assert_not_called();self.assertFalse((root/'output').exists())
    def test_auto_runtime_selects_only_physics_fix_and_vanilla_override_restores_assets(self):
        import asset_package,test_session,f4se_test
        from installation import digest
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=carrying.rig_config(root/'source.blend',root/'output');data,project,out,_=fixtures.StagingTests().fixture(root,**config)
            study=carrying.stage(project,data/'Parent.esp','FAPTestCell','RuntimeChoice',(0,0,0),data.parent,auto_case='reference')
            for name in ('f4se_loader.exe','f4se_1_11_240.dll','Data/F4SE/Plugins/HighFPSPhysicsFix.dll','Data/F4SE/Plugins/version-1-11-240-0.bin'):
                path=data.parent/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'fixture')
            before={str(p):digest(p) for p in data.rglob('*') if p.is_file()}
            def fake_run(*args,**kwargs):
                choices.append(kwargs);return {'state':'restored','journal':'fake-session'}
            choices=[]
            with patch.object(carrying,'game_directory',return_value=data.parent),patch.object(asset_package,'game_directory',return_value=data.parent),patch.object(test_session,'documents',return_value=root/'Documents'),patch.object(test_session,'LOCK',root/'active.json'),patch.object(test_session,'running_games',return_value=[]),patch.object(test_session,'file_version',return_value='1.11.240.0'),patch.object(test_session,'run',side_effect=fake_run):
                automatic=carrying.playtest(study['report'],root/'automatic',emit=lambda _:None)
                vanilla=carrying.playtest(study['report'],root/'vanilla',emit=lambda _:None,physics_fix=False)
            self.assertIs(choices[0]['process_factory'],f4se_test.Process)
            self.assertEqual(choices[0]['dlls'],['HighFPSPhysicsFix.dll'])
            self.assertNotIn('process_factory',choices[1]);self.assertNotIn('dlls',choices[1])
            self.assertEqual(automatic['requested_runtime'],'f4se_physics_fix_only');self.assertEqual(vanilla['requested_runtime'],'vanilla')
            self.assertEqual({str(p):digest(p) for p in data.rglob('*') if p.is_file()},before)
    def test_required_physics_runtime_fails_before_install_if_missing(self):
        import asset_package,test_session
        with tempfile.TemporaryDirectory() as tmp,patch.object(carrying,'game_directory',return_value=Path(tmp)),patch.object(test_session,'file_version',return_value='1.11.240.0'),patch.object(asset_package,'install') as install:
            with self.assertRaisesRegex(ValueError,'matching F4SE runtime'):carrying.playtest(Path(tmp)/'missing-study.json',Path(tmp)/'output',physics_fix=True)
            install.assert_not_called();self.assertFalse((Path(tmp)/'output').exists())
    def test_playtest_archives_failure_and_reverts_only_owned_package_files(self):
        import asset_package,test_session
        from installation import digest
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=carrying.rig_config(root/'source.blend',root/'output');data,project,out,_=fixtures.StagingTests().fixture(root,**config)
            study=carrying.stage(project,data/'Parent.esp','FAPTestCell','Runtime',(0,0,0),data.parent,auto_case='reference')
            before={str(p):digest(p) for p in data.rglob('*') if p.is_file()}
            docs=root/'Documents';log=docs/'My Games/Fallout4/Logs/Script/Papyrus.0.log';log.parent.mkdir(parents=True)
            def fake_run(*args,on_tick,stop,**kwargs):
                log.write_text('FAP_CARRY_UNSUPPORTED|RuntimeReference|rider below deck|riderZ=-100',encoding='utf-8')
                with patch('time.monotonic',side_effect=[100,104]):
                    on_tick({'state':'running','pid':11});on_tick({'state':'running','pid':11})
                self.assertTrue(stop.is_set());return {'state':'restored','journal':'fake-session'}
            with patch.object(carrying,'game_directory',return_value=data.parent),patch.object(asset_package,'game_directory',return_value=data.parent),patch.object(test_session,'documents',return_value=docs),patch.object(test_session,'LOCK',root/'active.json'),patch.object(test_session,'running_games',return_value=[]),patch.object(test_session,'run',side_effect=fake_run):
                result=carrying.playtest(study['report'],root/'result',emit=lambda _:None)
            self.assertTrue(result['cleanup']['assets_reverted']);self.assertTrue(result['planned_harness_stop'])
            self.assertEqual({str(p):digest(p) for p in data.rglob('*') if p.is_file()},before)
            report=json.loads((root/'result/analysis.json').read_text(encoding='utf-8'))
            self.assertEqual(report['status'],'unsupported_at_start');self.assertFalse(report['no_movement_input_attested'])
            self.assertEqual((root/'result/Papyrus.log').read_text(encoding='utf-8'),log.read_text(encoding='utf-8'))

    def test_explicit_initial_failure_is_a_negative_report_not_missing_samples_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);project=root/'project.json';project.write_text(json.dumps(carrying.rig_config(root/'source.blend',root/'build')),encoding='utf-8')
            log=root/'log.txt';log.write_text('FAP_CARRY_UNSUPPORTED|Case|rider below deck before start|riderZ=-100\nFAP_CARRY_END|Case',encoding='utf-8')
            report=passenger_probe.analyze_ride(log,project,'Case',no_movement_input=True)
            self.assertEqual(report['status'],'unsupported_at_start');self.assertEqual(report['samples'],0);self.assertFalse(report['candidate_consistent_motion'])
            with self.assertRaises(ValueError):train_driving.require_carrying(report)
    def test_motion_preserving_control_pass_cannot_unlock_keyframed_driver(self):
        report=dict(source='reference_positions',mode='reference',minimum_duration_met=True,continuous_sampling=True,candidate_consistent_motion=True,no_movement_input_attested=True,used_as_platform=True)
        train_driving.require_carrying(report)
        report['changes_motion_type']=False
        with self.assertRaises(ValueError):train_driving.require_carrying(report)
    def test_preserved_motion_only_applies_to_selected_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config=carrying.rig_config(root/'source.blend',root/'output');data,project,out,_=fixtures.StagingTests().fixture(root,**config)
            result=carrying.stage(project,data/'Parent.esp','FAPTestCell','Preserve',(0,0,0),data.parent,auto_case='reference',startup_quest=True,preserve_reference_motion=True)
            props={r.editor_id:dict((n,v) for n,k,v in decode_vmad(dict(r.subs())[b'VMAD'])[0][1]) for r in records(result['plugin']) if r.signature==b'ACTI'}
            self.assertNotIn('ChangeMotionType',props['PreserveBakedBase']);self.assertFalse(props['PreserveReferenceBase']['ChangeMotionType'])
            self.assertTrue(all(not c['changes_motion_type'] for c in result['cases']))
            self.assertTrue(result['cases'][1]['used_as_platform'])
            self.assertTrue(all(r.flags&0x800 for r in records(result['plugin']) if r.signature==b'ACTI'))


class ProfileIntegrityTests(unittest.TestCase):
    def test_comments_and_disabled_discovery_are_allowed_but_active_changes_are_not(self):
        import test_session
        with tempfile.TemporaryDirectory() as tmp,patch.object(test_session,'running_games',return_value=[]):
            root=Path(tmp);data,_,_,_=fixtures.StagingTests().fixture(root)
            state=test_session.prepare('FAPTestCell',['Parent.esp'],root/'local',root/'settings',root/'active.json',root/'sessions',data.parent)
            plugin=root/'local/Plugins.txt';order=root/'local/loadorder.txt'
            plugin.write_text('# engine header\n*parent.ESP\nDisabled.esp\n',encoding='utf-8');order.write_text('# manager\nDisabled.esp\nFallout4.esm\nParent.esp\n',encoding='utf-8')
            self.assertEqual(test_session.profile_changes(state),[])
            plugin.write_text('*Parent.esp\n*Other.esp\n',encoding='utf-8');self.assertEqual(len(test_session.profile_changes(state)),1)
            plugin.write_text('*Parent.esp\n',encoding='utf-8');order.write_text('Parent.esp\nFallout4.esm\n',encoding='utf-8')
            self.assertEqual(test_session.profile_changes(state)[0]['path'],str(order))
            test_session.restore(state['journal'],root/'active.json')
    def test_live_tamper_stops_only_injected_owned_process_and_restores(self):
        import test_session
        with tempfile.TemporaryDirectory() as tmp,patch.object(test_session,'running_games',return_value=[]):
            root=Path(tmp);data,_,_,_=fixtures.StagingTests().fixture(root);original=test_session.prepare;captured={}
            def prepare(*args,**kwargs):
                state=original('FAPTestCell',['Parent.esp'],root/'local',root/'settings',root/'active.json',root/'sessions',data.parent);captured.update(state);return state
            class Process:
                pid=12;returncode=None;terminated=False
                def poll(self):
                    if not self.terminated:(root/'local/Plugins.txt').write_text('*Other.esp\n',encoding='utf-8')
                    return self.returncode
                def terminate(self):self.terminated=True;self.returncode=1
                def wait(self,timeout=None):return self.returncode
            process=Process()
            restore=test_session.restore
            with patch.object(test_session,'prepare',side_effect=prepare),patch.object(test_session,'restore',side_effect=lambda journal:restore(journal,root/'active.json')):
                result=test_session.run('FAPTestCell',['Parent.esp'],game=data.parent,process_factory=lambda *a,**k:process,emit=lambda _:None)
            self.assertTrue(process.terminated);self.assertEqual(result['invalid_reason'],'test_profile_changed');self.assertEqual(result['state'],'restored')
            self.assertIn('Other.esp',(Path(result['journal']).parent/'profile-conflict-0.txt').read_text(encoding='utf-8'))
            self.assertFalse((root/'active.json').exists())
    def test_crash_finder_cannot_classify_contaminated_run_as_reproduction(self):
        import test_session,crash_finder
        with tempfile.TemporaryDirectory() as tmp,patch.object(test_session,'run',return_value={'invalid_reason':'test_profile_changed','exit_code':0xc0000005,'journal':'fake'}):
            result=crash_finder.trial({'cell':'FAPTestCell','seconds':240},[],[],Path(tmp),Path(tmp))
            self.assertEqual(result['outcome'],'inconclusive')

if __name__=='__main__':unittest.main()
