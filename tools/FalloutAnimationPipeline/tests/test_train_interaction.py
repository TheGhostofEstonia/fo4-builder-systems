"""Offline motion and seating contracts; real Papyrus compilation, no gameplay claim."""
import json,math,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import carrying,train_driving as d,boarding,train_actor
from production_authoring import compile_script

class DriverTests(unittest.TestCase):
    def test_accelerate_brake_and_hard_red_boundary(self):
        state=d.step(d.Motion(),.5,3,max_speed=8,accel=1)
        self.assertAlmostEqual(state.speed_m_s,.5);self.assertAlmostEqual(state.distance_m,.125)
        for _ in range(120):state=d.step(state,.25,3,max_speed=8,accel=1)
        self.assertLessEqual(state.speed_m_s,8)
        stopped=d.step(d.Motion(98,8),.5,3,red_at=100)
        self.assertEqual(stopped,d.Motion(100,0))
        braked=d.step(d.Motion(20,5),.5,-1);self.assertLess(braked.speed_m_s,5)
        with self.assertRaises(ValueError):d.step(state,5,3)
    def test_markers_and_station_end_are_exact(self):
        with tempfile.TemporaryDirectory() as t:
            config=carrying.rig_config(Path(t)/'source.blend',Path(t)/'out');marks=d.markers(config,2)
            self.assertEqual(marks[0]['point_m'],(0,0,0));self.assertEqual(marks[-1]['at_m'],30)
            self.assertEqual(marks[-1]['point_m'],(0,30,0));self.assertTrue(marks[-1]['station'])
            bad={**config,'path_m':[[1,0,0],[1,30,0]]}
            with self.assertRaisesRegex(ValueError,'origin'):d.markers(bad)
            with self.assertRaisesRegex(ValueError,'128'):d.markers({**config,'path_m':[[0,0,0],[0,40,0]]},.25)
    def test_carrying_is_gated_on_observed_and_attested_reference(self):
        with self.assertRaises(ValueError):d.require_carrying({'candidate_consistent_motion':True})
        report={'source':'reference_positions','mode':'reference','minimum_duration_met':True,'continuous_sampling':True,'candidate_consistent_motion':True,'no_movement_input_attested':True,'used_as_platform':True}
        d.require_carrying(report)
        report['source']='predicted_nif_route'
        with self.assertRaises(ValueError):d.require_carrying(report)
    def test_driver_and_lever_compile(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t);config=carrying.rig_config(out/'source.blend',out/'build');config['signals']={'positions_m':[10,20]}
            name,text,details=d.source('Test',config);path=out/(name+'.psc');path.write_text(text,encoding='utf-8')
            self.assertEqual(compile_script(path,out).read_bytes()[:4],bytes.fromhex('dec057fa'))
            self.assertTrue(details['signal_windows'])
            for _,a,b in details['signal_windows']:self.assertLess(a,b)

class BoardingTests(unittest.TestCase):
    def test_bounded_direct_seating_and_fallback(self):
        self.assertEqual(boarding.choose_state(.5,2,True),'pending')
        self.assertEqual(boarding.choose_state(.5,3,True),'seated')
        for args in [(4,2,True),(.5,3,False)]:
            self.assertEqual(boarding.choose_state(*args),'fade')
        self.assertEqual(boarding.choose_state(.5,3,True,door_open=False),'fade')
        self.assertEqual(boarding.choose_state(.5,3,True,drift_units=11),'fade')
        with self.assertRaises(ValueError):boarding.choose_state(math.nan,3,True)
    def test_seating_candidate_compiles_and_default_build_requires_evidence(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError,'paired'):boarding.build(Path(t)/'normal')
            report=boarding.build(Path(t)/'experiment',experimental=True)
            self.assertEqual(Path(report['pex']).read_bytes()[:4],bytes.fromhex('dec057fa'))
            self.assertFalse(report['walking_implemented']);self.assertFalse(report['runtime_verified'])

class ActorProbeTests(unittest.TestCase):
    def test_mount_probe_compiles(self):
        with tempfile.TemporaryDirectory() as t:
            report=train_actor.mount_probe(t,'Unit')
            self.assertEqual(Path(report['compiled']).read_bytes()[:4],bytes.fromhex('dec057fa'))
            self.assertFalse(report['runtime_verified'])
    def test_actual_root_curve_comparison_is_not_engine_evidence(self):
        animation=ROOT/'test-output/rootmotion/planar/animation.hkx'
        report=train_actor.check_leg(animation,math.hypot(120,40),tolerance_units=4)
        self.assertTrue(report['leg_distance_matches'])
        self.assertFalse(train_actor.check_leg(animation,2100)['leg_distance_matches'])
        with self.assertRaises(ValueError):train_actor.check_leg(animation,float('nan'))

if __name__=='__main__':unittest.main()
