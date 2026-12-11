"""Pure scheduling proof and a small real NIF bake (the latter is opt-in during live ride studies)."""
from pathlib import Path
import copy,json,math,os,subprocess,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from object_route import Route
from rail_network import Network,from_legacy,conflict,cyclic,route_for_config,write_project
from rail_consequences import segments,source

EXAMPLE=ROOT/'examples/PassingLoop.network.json'

class NetworkTests(unittest.TestCase):
    def test_legacy_config_and_samples_exact_for_real_metro_and_townline(self):
        for path in (ROOT/'examples/metro-loop.json',ROOT/'route-plans/TownLine.project.json'):
            config=json.loads(path.read_text(encoding='utf-8'));network=Network(from_legacy(config))
            self.assertEqual(network.service_config(0),config,str(path));a=Route(config);b=network.services[0]['route']
            self.assertEqual(a.timetable(),b.timetable())
            for frame in (0,1,a.frames//3,a.frames-1,a.frames):self.assertEqual(a.sample(frame),b.sample(frame))
    def test_circle_open_and_closed_geometry_roundtrip(self):
        for config in ({'radius_m':25,'fps':10},{'path_m':[[0,0,0],[40,0,0]],'route_type':'shuttle','fps':10},
                       {'path_m':[[0,0,0],[40,0,0],[40,40,0],[0,0,0]],'route_type':'loop','fps':10}):
            self.assertEqual(Network(from_legacy(config)).service_config(0),config)
    def test_passing_loop_has_no_shared_edge_or_junction_overlap(self):
        network=Network(json.loads(EXAMPLE.read_text())).schedule(4,4)
        self.assertEqual(network.offsets,[0,0]);self.assertEqual(len(network.services),2)
        first,second=network.reservations
        for resource in first.keys()&second.keys():self.assertFalse(conflict(first[resource],second[resource]),resource)
        self.assertTrue({'node:L','node:R'}<=set(first)&set(second))
        self.assertEqual(network.sample(0,0)['point'],network.sample(0,network.frames)['point'])
        self.assertEqual(network.sample(1,0)['point'],network.sample(1,network.frames)['point'])
    def test_missing_passing_loop_is_explained(self):
        raw=json.loads(EXAMPLE.read_text());raw['services'][1]['edges'][1]['edge']='Upper';raw['cycle_s']=79.8
        with self.assertRaisesRegex(ValueError,'No conflict-free.*resources'):Network(raw).schedule(4,4)
    def test_common_period_pads_shorter_service_and_preserves_end_pose(self):
        raw=json.loads(EXAMPLE.read_text());raw['services']=raw['services'][:1];raw['cycle_s']=100
        n=Network(raw).schedule(4,4);r=n.services[0]['route'];self.assertEqual(n.frames,1000)
        end=n.sample(0,r.frames);hold=n.sample(0,n.frames)
        self.assertEqual(end['point'],hold['point']);self.assertEqual(end['wheel'],hold['wheel']);self.assertFalse(hold['moving'])
        self.assertEqual(route_for_config({'fps':10,'network':raw},{'network':{'front_m':4,'rear_m':4}}).timetable()['cycle_seconds'],100)
    def test_bad_paths_and_timing_are_rejected(self):
        for change in ('disconnect','bad_node','duplicate','short_cycle','nonfinite','unknown_edge'):
            raw=json.loads(EXAMPLE.read_text())
            if change=='disconnect':raw['services'][0]['edges']=['RB','AL']
            elif change=='bad_node':raw['edges']['AL']['from']='Missing'
            elif change=='duplicate':raw['services'][1]['id']=raw['services'][0]['id']
            elif change=='short_cycle':raw['cycle_s']=1
            elif change=='nonfinite':raw['nodes']['A'][0]=float('nan')
            else:raw['services'][0]['edges']=['missing']
            with self.subTest(change=change),self.assertRaises(ValueError):Network(raw).schedule(4,4)
    def test_cyclic_windows_are_split_before_comparison(self):
        self.assertEqual(cyclic([[-2,3],[8,12]],10),[[0,3],[8,10]])
        self.assertTrue(conflict(cyclic([[-2,3]],10),[[9,10]]))
        self.assertFalse(conflict([[0,2]],[[2,3]]))
    def test_graph_is_authoritative_after_a_legacy_import(self):
        raw=from_legacy({'radius_m':20});raw['edges']['Line']['circle_radius_m']=30;raw['nodes']['Origin']=[30,0,0]
        self.assertEqual(Network(raw).service_config(0)['radius_m'],30)
        config={'path_m':[[0,0,0],[40,0,0],[40,40,0]],'route_type':'loop'};raw=from_legacy(config)
        raw['edges']['Line']['path_m'][1]=[50,0,0]
        self.assertEqual(Network(raw).service_config(0)['path_m'][1],[50,0,0])
    def test_unmarked_crossing_is_rejected(self):
        raw=json.loads(EXAMPLE.read_text());raw['nodes'].update(C=[0,-30,0],D=[0,30,0]);raw['edges']['Crossing']={'from':'C','to':'D'}
        with self.assertRaisesRegex(ValueError,'Unprotected crossing'):Network(raw)
    def test_new_project_import_resolves_source_and_preserves_the_old_file(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)/'Base.json';base.write_text(json.dumps({'source':'mesh.blend','output':'old','body':['Body'],'ground':True,'signals':{}}),encoding='utf-8')
            original=base.read_bytes();target=Path(d)/'Network.json';report=write_project(base,EXAMPLE,target)
            config=json.loads(target.read_text());self.assertEqual(config['source'],str((Path(d)/'mesh.blend').resolve()))
            self.assertIn('ground',report['removed_legacy_options']);self.assertEqual(base.read_bytes(),original)
            with self.assertRaisesRegex(ValueError,'new project path'):write_project(base,EXAMPLE,target)

class LegTests(unittest.TestCase):
    def config(self):return {'route_type':'shuttle','path_m':[[0,0,0],[40,0,0]],'fps':10,'stations_m':[0,40],'speed_m_s':8}
    def test_segments_exactly_partition_the_original_animation(self):
        route=Route(self.config());parts=segments(route)
        self.assertEqual(parts[0]['start_frame'],0);self.assertEqual(parts[-1]['end_frame'],route.frames)
        self.assertEqual(sum(p['seconds'] for p in parts),route.frames/route.fps)
        for a,b in zip(parts,parts[1:]):self.assertEqual(a['end_frame'],b['start_frame'])
        self.assertEqual([p['kind'] for p in parts],['dwell','leg','dwell','leg'])
    def test_hold_controller_compiles(self):
        from production_authoring import compile_script
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'FAPRailLegs_Test.psc';p.write_text(source('Test',Route(self.config())),encoding='utf-8')
            self.assertEqual(compile_script(p,Path(d)).read_bytes()[:4],bytes.fromhex('dec057fa'))
            text=p.read_text();self.assertIn('CancelTimer(1)',text);self.assertIn('Blocker.IsDisabled()',text)
            self.assertNotIn('FAPObjectLoop',text)

@unittest.skipUnless(os.environ.get('FAP_NETWORK_BLENDER_TEST')=='1','Set FAP_NETWORK_BLENDER_TEST=1 for isolated Blender integration')
class BakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pipeline import load_config
        out=ROOT/'test-output/network';out.mkdir(parents=True,exist_ok=True)
        p=subprocess.run([load_config()['blender'],'--background','--factory-startup','--python-exit-code','1','--python',str(ROOT/'tests/network_blender_fixture.py'),'--',str(out)],capture_output=True,text=True,timeout=600)
        (out/'blender.log').write_text(p.stdout+'\n'+p.stderr,encoding='utf-8')
        if p.returncode:raise AssertionError((p.stdout+p.stderr)[-5000:])
        cls.data=json.loads((out/'results.json').read_text())
    def test_two_services_switch_blades_signals_track_and_sequences_read_back(self):
        d=self.data;self.assertEqual(d['network']['trains'],2);self.assertEqual(len(d['network']['network']['junction_features']),2)
        self.assertEqual(d['track_edges'],4);self.assertTrue(d['blades_checked']);self.assertTrue(d['signals_checked'])
    def test_leg_sequence_boundaries_are_the_original_loop_poses(self):
        self.assertTrue(self.data['leg_seams_exact']);self.assertTrue(self.data['network_legacy_same_keys'])

if __name__=='__main__':unittest.main()
