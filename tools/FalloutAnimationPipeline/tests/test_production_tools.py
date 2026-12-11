"""Production tooling tests: scratch output and real Papyrus compilation."""
from pathlib import Path
import json,os,shutil,subprocess,sys,tempfile,unittest
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import production_build as builds
import asset_package as packages
from production_authoring import build as author
from installation import rollback

class BuildTests(unittest.TestCase):
    def test_dependency_cycle_and_missing_dependency_rejected(self):
        for tasks in ([{'id':'a','depends':['a']}],[{'id':'a','depends':['missing']}]):
            with self.assertRaises(ValueError):builds.order(tasks)
    def test_cache_invalidates_source_outputs_and_dependents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'input';source.write_text('first')
            script=root/'copy.py';script.write_text('import pathlib,sys; pathlib.Path(sys.argv[2]).write_text(pathlib.Path(sys.argv[1]).read_text())')
            config={'tasks':[{'id':'first','kind':'command','argv':[sys.executable,str(script),'input','one'], 'inputs':['input','copy.py'],'outputs':['one']},
                             {'id':'second','kind':'command','depends':['first'],'argv':[sys.executable,str(script),'one','two'],'outputs':['two']}]}
            project=root/'build.json';project.write_text(json.dumps(config))
            self.assertFalse(builds.run(project,lambda _:None)['tasks']['first']['reused'])
            self.assertTrue(all(r['reused'] for r in builds.run(project,lambda _:None)['tasks'].values()))
            source.write_text('new');result=builds.run(project,lambda _:None)
            self.assertFalse(any(r['reused'] for r in result['tasks'].values()));self.assertEqual((root/'two').read_text(),'new')
            (root/'one').write_text('edited');self.assertFalse(builds.run(project,lambda _:None)['tasks']['first']['reused'])
    def test_concurrent_process_lock_rejected_and_released(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'lock'
            command=[sys.executable,'-c','from production_build import lock; import sys;\nwith lock(sys.argv[1]): pass',str(path)]
            with builds.lock(path):
                result=subprocess.run(command,cwd=ROOT,capture_output=True,text=True)
                self.assertNotEqual(result.returncode,0);self.assertIn('Another build',result.stderr)
            self.assertEqual(subprocess.run(command,cwd=ROOT,capture_output=True).returncode,0)

class PackageTests(unittest.TestCase):
    def test_dependency_gate_zip_install_and_edit_safe_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);data=root/'stage';data.mkdir();(data/'a.nif').write_bytes(b'Materials\\Missing.bgsm\0')
            spec=root/'spec.json';spec.write_text(json.dumps({'data_root':'stage','files':['a.nif']}))
            with self.assertRaisesRegex(ValueError,'Unresolved'):packages.stage(spec,root/'package')
            spec.write_text(json.dumps({'data_root':'stage','files':['a.nif'],'external_dependencies':['Materials/Missing.bgsm']}))
            report=packages.stage(spec,root/'package');game=root/'game'
            with patch('test_session.running_games',return_value=[]):installed=packages.install(report['report'],game)
            target=game/'Data/a.nif';self.assertEqual(target.read_bytes(),(data/'a.nif').read_bytes())
            target.write_bytes(b'edited')
            with self.assertRaises(ValueError):rollback(installed['receipt'])
            target.write_bytes((data/'a.nif').read_bytes());rollback(installed['receipt']);self.assertFalse(target.exists())
    def test_path_escape_rejected(self):
        for path in ('../a.nif','C:/a.nif','/a.nif','a.exe','x:stream.nif'):
            with self.assertRaises(ValueError):packages.relative(path)

class AuthoringTests(unittest.TestCase):
    def test_graph_editor_save_is_reversible_and_rejects_concurrent_edits(self):
        from graph_designer import save
        from installation import digest
        config=json.loads((ROOT/'examples/behavior-linked.json').read_text())
        for s in config['states']:s['animation']=str((ROOT/'examples'/s['animation']).resolve())
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'graph.json';path.write_text(json.dumps(config));before=path.read_bytes();sha=digest(path)
            config['transitions']=[{'from':'Idle','to':'Dance','event':'FAP_EditorTest'}]
            result=save(path,config,sha)
            with self.assertRaisesRegex(ValueError,'another editor'):save(path,config,sha)
            rollback(result['receipt']);self.assertEqual(path.read_bytes(),before)

    def test_explicit_graph_transitions_pack_and_reject_ambiguous_routes(self):
        from behavior_pipeline import read_project,tools_config
        from behavior_xml import Templates,build_graph,param,validate,save
        from behavior_pipeline import pack_verified
        config=json.loads((ROOT/'examples/behavior-linked.json').read_text())
        config['transitions']=[{'from':'Idle','to':'Wave','event':'FAP_Greet'},{'from':'Wave','to':'Dance','event':'FAP_Continue'}]
        for s in config['states']:s['animation']=str((ROOT/'examples'/s['animation']).resolve())
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'graph.json';path.write_text(json.dumps(config));project,_=read_project(path)
            for s in project['states']:s.update(filename='Animations\\'+s['name']+'.hkx',duration=1)
            tools=tools_config();templates=Templates(tools['resources'],tools['jar'])
            tree=build_graph(templates,'Explicit',project['states'],project['events'],project['variables']);validate(tree)
            xml=Path(tmp)/'Explicit.xml';save(tree,xml)
            packed=pack_verified(xml,{**tools,'schemas':templates.schemas},Path(tmp));self.assertTrue(packed['semantic_roundtrip'])
            self.assertIn('FAP_Greet',project['events'])
            entries=tree.findall('.//hkobject[@class="hkbStateMachineTransitionInfoArray"]')
            self.assertGreaterEqual(len(entries),3)
            config['transitions'].append({'from':'Idle','to':'Dance','event':'FAP_Greet'});path.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError,'more than one'):read_project(path)

    def test_actual_static_collision_and_editable_ragdoll_fit(self):
        from pipeline import load_config
        out=ROOT/'test-output/production/physics';out.mkdir(parents=True,exist_ok=True)
        result=subprocess.run([load_config()['blender'],'--background','--factory-startup','--python-exit-code','1',
                               '--python',str(ROOT/'tests/physics_fit_fixture.py'),'--',str(out)],capture_output=True,text=True,timeout=180)
        (out/'blender.log').write_text(result.stdout+'\n'+result.stderr)
        self.assertEqual(result.returncode,0,(result.stdout+result.stderr)[-4000:])
        self.assertTrue(json.loads((out/'verification.json').read_text())['source_preserved'])

    def test_source_mechanism_hinges_on_part_origin_and_keeps_outputs_on_failure(self):
        import math
        from tests.test_vehicles import blender_fixture,outward
        from pipeline import nifly_directory
        results=blender_fixture('mechanism',ROOT/'test-output/production/source-mechanism')
        self.assertEqual(results['failure'],'Mechanism source changed');self.assertTrue(results['unchanged']);self.assertEqual(results['staging_left'],[])
        sys.path.insert(0,str(nifly_directory()/'io_scene_nifly'))
        from pyn.pynifly import NifFile
        with NifFile(results['report']['model']) as nif:
            shapes={s.name:s for s in nif.shapes};hinge=shapes['Hinge_Export']
            # The hinge cube sits 1 m off the scene origin: local geometry stays centred on its own origin.
            self.assertEqual(list(hinge.transform.translation[:]),[70.0,0.0,0.0])
            self.assertEqual((min(v[0] for v in hinge.verts),max(v[0] for v in hinge.verts)),(-70.0,70.0))
            data={b.node_name:b.interpolator.data for b in nif.rootNode.controller.sequences['Opening'].controlled_blocks}['Hinge_Export']
            self.assertTrue(all(k.value==[70.0,0.0,0.0] for k in data.translations))
            self.assertAlmostEqual(data.zrotations[-1].value,math.pi/2,places=4)
            mirror=shapes['Mirror_Export'];self.assertTrue(outward(mirror.verts,mirror.tris))
        self.assertEqual(results['report']['extent_units'],math.ceil(210+70*math.sqrt(3)))

    def test_annotation_delivery_audit_detects_missing_event(self):
        from event_audit import audit
        report=audit(ROOT/'exports/HandWave.hkx',required=['FAP_MissingRequiredEvent'])
        self.assertFalse(report['valid']);self.assertIn('Missing required',report['errors'][0])

    def test_all_controller_examples_compile(self):
        for example in ('production-interaction.json','production-mechanism.json','production-locomotion.json'):
            with self.subTest(example=example):
                result=author(ROOT/'examples'/example)
                self.assertFalse(result['gameplay_verified']);self.assertTrue(Path(result['result']['compiled']).is_file())
    def test_passenger_probe_compiles(self):
        from passenger_probe import build
        result=build(ROOT/'test-output/production/passenger');self.assertTrue(Path(result['compiled']).is_file())
    def test_passenger_analysis_distinguishes_motion_and_drift(self):
        from passenger_probe import analyze
        from object_route import Route
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);config={'radius_m':8,'speed_m_s':5,'station_spacing_m':20,'units_per_meter':70}
            project=root/'route.json';project.write_text(json.dumps(config));route=Route(config);log=root/'Papyrus.log'
            points=[route.sample(t*route.fps)['point'] for t in range(12)]
            log.write_text('\n'.join('FAP_PASSENGER|'+str(i)+'|'+'|'.join(str(v*70) for v in p) for i,p in enumerate(points)))
            result=analyze(log,project);self.assertTrue(result['candidate_consistent_motion']);self.assertFalse(result['reliable_passenger_transport_verified'])
            log.write_text('\n'.join('FAP_PASSENGER|'+str(i)+'|'+'|'.join(str(v*70) for v in points[0]) for i in range(12)))
            self.assertFalse(analyze(log,project)['candidate_consistent_motion'])
    def test_donor_registration_uses_independent_records(self):
        # Stages the actual vanilla molerat donor from the clone fixture shared with test_creature_registration.
        import creature_registration as registration
        from game_test.plugin_records import records
        clone=ROOT/'test-output/production/creature/Data/Meshes/Actors/fapmoleratdemo'
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);folder=root/'Data/Meshes/Actors/clone';shutil.copytree(clone,folder)
            report=registration.stage({'folder':str(folder),'donor':'molerat','results':[]},'Clone',root,0x1D810,0x1D966)
            parsed=list(records(report['plugin']));self.assertEqual([r.form_id for r in parsed],[0,0x01000800,0x01000801])
            self.assertTrue(report['behavior_project'].startswith('Actors\\clone\\'),report['behavior_project'])
            self.assertIn(b'Actors\\clone\\',parsed[1].payload)

if __name__=='__main__':unittest.main()
