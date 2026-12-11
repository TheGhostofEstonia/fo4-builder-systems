"""Saved-project workflow, cache invalidation and isolated runtime contracts."""
from pathlib import Path
import json,sys,tempfile,threading,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import behavior_cache as cache
import behavior_workflow as workflow
from installation import digest

class CacheTests(unittest.TestCase):
    def test_key_changes_when_clip_bytes_or_options_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            clip=Path(tmp)/'clip.fbx';clip.write_bytes(b'first')
            before=cache.key({'motion':'in_place'},[clip])
            self.assertEqual(before,cache.key({'motion':'in_place'},[clip]))
            self.assertNotEqual(before,cache.key({'motion':'planar'},[clip]))
            clip.write_bytes(b'second');self.assertNotEqual(before,cache.key({'motion':'in_place'},[clip]))

    def test_metadata_rejects_modified_missing_and_unsafe_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);file=root/'Data/Meshes/AnimTextData/test.txt';file.parent.mkdir(parents=True);file.write_bytes(b'checked')
            report={'cache_key':'key','exit_code':0,'plan_sha256':'plan','work':str(root),'outputs':{'Meshes/AnimTextData/test.txt':{'sha256':digest(file)}}}
            self.assertTrue(cache.checked_metadata(report,'key','plan'))
            self.assertFalse(cache.checked_metadata(report,'key','different-plan'))
            file.write_bytes(b'edited');self.assertFalse(cache.checked_metadata(report,'key'))
            file.unlink();self.assertFalse(cache.checked_metadata(report,'key'))
            report['outputs']={'../escape':{'sha256':'no'}};self.assertFalse(cache.checked_metadata(report,'key'))

    def test_reused_sandbox_rejects_changed_probe_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);data=root/'Data';(data/'Scripts').mkdir(parents=True)
            files=[data/'Test.esp',data/'Scripts/FAPBehaviorProbe.pex',root/'CreationKit.exe',root/'CreationKit.ini']
            for file in files:file.write_bytes(b'original')
            plan={'plugin':'Test.esp','plugin_sha256':digest(files[0]),'script_sha256':digest(files[1]),'masters':[]}
            report={'work':str(root),'executable_sha256':digest(files[2]),'runtime_dlls':{},'sandbox_ini_sha256':digest(files[3])}
            self.assertTrue(cache.checked_sandbox(report,plan,{'files':{}}))
            files[1].write_bytes(b'edited');self.assertFalse(cache.checked_sandbox(report,plan,{'files':{}}))

    def test_sandbox_excludes_audio_replacements_and_loaders(self):
        from behavior_ck import RUNTIME_DLLS
        self.assertIn('steam_api64.dll',RUNTIME_DLLS)
        for shim in ('x3daudio1_7.dll','winhttp.dll','dinput8.dll','f4se_1_10_163.dll'):
            self.assertNotIn(shim,RUNTIME_DLLS)

    def test_cross_volume_projects_put_sandbox_on_game_volume(self):
        import behavior_ck
        build={'id':'Demo','work':r'C:\Projects\Demo\builds\one'}
        with patch('pipeline.read_json',return_value={}),patch.object(behavior_ck,'GAME',Path(r'D:\Games\Fallout4')):
            target=behavior_ck.sandbox_root(build)
        self.assertEqual(target.drive.lower(),'d:');self.assertIn('Demo',target.parts)
        with patch('pipeline.read_json',return_value={}),patch.object(behavior_ck,'GAME',Path(r'D:\Games\Fallout4')):
            same_volume=behavior_ck.sandbox_root({'id':'Demo','work':r'D:\Very\Deep\Project\builds\one'})
        self.assertEqual(same_volume,Path(r'D:\Games\Fallout4\Tools\FAPBehaviorSandboxes\Demo'))
        with patch('pipeline.read_json',return_value={'behavior_sandbox_directory':r'D:\Tests'}):
            self.assertEqual(behavior_ck.sandbox_root(build),Path(r'D:\Tests\Demo'))

    def test_modified_valid_conversion_is_rebuilt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'clip.fbx';source.write_bytes(b'FBX')
            tools={name:str(root/(name+'.bin')) for name in ('hct','fbx_importer','fbx_converter','hko_template','pynifly_reader')}
            for path in tools.values():Path(path).write_bytes(b'tool')
            reference=root/'skeleton.hkx';reference.write_bytes(b'rig')
            config={'id':'Test','profile':'human_third','output':str(root/'out'),'states':[{'name':'Idle','animation':str(source)}]}
            profile={'bones':['Root'],'reference_path':str(reference)}
            def convert(source,target,*args,**kwargs):Path(target).write_bytes(b'converted')
            with patch.object(workflow,'read_project',side_effect=lambda p:(json.loads(json.dumps(config)),profile)),patch.object(workflow,'load_config',return_value=tools),patch.object(workflow,'convert',side_effect=convert) as conversion,patch('validate_hkx.validate',return_value={'valid':True}):
                _,first=workflow.materialize(root/'project.json',root,lambda m:None)
                target=Path(first[0]['hkx']);self.assertFalse(first[0]['reused'])
                _,second=workflow.materialize(root/'project.json',root,lambda m:None);self.assertTrue(second[0]['reused'])
                target.write_bytes(b'edited-but-still-valid')
                _,third=workflow.materialize(root/'project.json',root,lambda m:None);self.assertFalse(third[0]['reused'])
                self.assertEqual(conversion.call_count,2)

class WorkflowTests(unittest.TestCase):
    def test_manual_idle_request_is_not_counted_as_an_automatic_return(self):
        from behavior_probe import automatic_returns
        build={'id':'Test','states':[{'name':'Idle','event':'Idle','entered_event':'EnteredIdle'},
            {'name':'Wave','event':'Wave','entered_event':'EnteredWave','return_to':'Idle'}]}
        prefix='FAPBehaviorProbe[Test]: '
        manual=[prefix+v for v in ('REQUEST Wave','ENTERED EnteredWave','REQUEST Idle','ENTERED EnteredIdle')]
        self.assertFalse(automatic_returns(manual,build)['automatic_returns_verified'])
        automatic=[prefix+v for v in ('REQUEST Wave','ENTERED EnteredWave','ENTERED EnteredIdle')]
        self.assertEqual(automatic_returns(automatic,build)['completed_one_shots'],['Wave'])

    def test_one_action_carries_artifacts_and_resolves_relative_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'project.json';path.write_text('{}');build=root/'build';build.mkdir()
            config={'id':'Test','output':str(root/'out'),'source_plugin':'source.esp','test_cell':'TestCell'}
            with patch.object(workflow,'read_project',return_value=(config,{})),patch.object(workflow,'project_fingerprint',return_value='inputs'),patch.object(workflow,'materialize',return_value=(root/'resolved.json',[])),patch.object(workflow,'build_cached',return_value=({'work':str(build)},True)),patch.object(workflow,'stage_cached',return_value=({'plan':str(root/'plan.json')},True)) as stage,patch('behavior_ck.generate',return_value={'work':str(root/'ck'),'coverage':{'found_clips':['Idle']},'ck_verified':True,'cache_hit':True}):
                report=workflow.run_project(path,emit=lambda m:None)
            self.assertEqual(report['state'],'prepared');self.assertEqual(stage.call_args.args[1],root/'source.esp')
            self.assertEqual(stage.call_args.args[2],'TestCell');self.assertEqual(report['artifacts']['Test plan'],str(root/'plan.json'))
            self.assertTrue(Path(report['report']).with_suffix('.html').is_file())
            self.assertEqual(json.loads((root/'out/latest-run.json').read_text())['input_fingerprint'],'inputs')

    def test_cancellation_saves_report_without_starting_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'project.json';path.write_text('{}');stop=threading.Event();stop.set()
            config={'id':'Test','output':str(root/'out')}
            with patch.object(workflow,'read_project',return_value=(config,{})),patch.object(workflow,'project_fingerprint',return_value='inputs'),patch.object(workflow,'materialize') as materialize:
                with self.assertRaisesRegex(RuntimeError,'stopped'):workflow.run_project(path,stop=stop,emit=lambda m:None)
                materialize.assert_not_called()
            self.assertEqual(json.loads((root/'out/latest-run.json').read_text())['state'],'cancelled')

    def test_clip_edit_invalidates_latest_project_even_with_unchanged_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'project.json';path.write_text('{}')
            report={'project':str(path),'project_sha256':digest(path),'input_fingerprint':'before'}
            (root/'latest-run.json').write_text(json.dumps(report))
            with patch.object(workflow,'read_project',return_value=({'output':str(root)},{})),patch.object(workflow,'project_fingerprint',return_value='after'):
                with self.assertRaisesRegex(ValueError,'Source clips'):workflow.latest_project(path)
                self.assertEqual(workflow.latest_project(path,check_current=False),report)

if __name__=='__main__':unittest.main()
