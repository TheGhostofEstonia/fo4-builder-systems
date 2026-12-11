"""Path geometry and independent runtime-reset evidence checks."""
from pathlib import Path
import json,math,sys,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from walk_path import trajectory,route_samples
from behavior_probe import path_evidence

class WalkPathTests(unittest.TestCase):
    def test_path_keeps_endpoints_and_rounds_two_opposite_turns(self):
        data=trajectory({'points_m':[[0,0],[0,4],[3,4],[3,7]]})
        self.assertEqual(data['samples'][0]['point'],[0,0,0])
        for actual,expected in zip(data['samples'][-1]['point'],[210,490,0]):self.assertAlmostEqual(actual,expected)
        yaws=[s['yaw'] for s in data['samples']]
        self.assertLess(min(yaws),-1.5);self.assertAlmostEqual(yaws[0],0);self.assertAlmostEqual(yaws[-1],0)
        self.assertTrue(all(a['distance']<=b['distance'] for a,b in zip(data['samples'],data['samples'][1:])))
        self.assertEqual(data['samples'][0]['gait_weight'],0);self.assertEqual(data['samples'][-1]['gait_weight'],0)
    def test_invalid_path_fails_before_export(self):
        for points in ([[0,0]],[[1,0],[2,0]],[[0,0],[0,0]],[[0,0],[float('nan'),1]]):
            with self.assertRaises(ValueError):route_samples(points)
    def test_stationary_actor_or_one_reset_does_not_pass(self):
        build={'id':'Test','states':[{'reset_actor':True,'motion_reference':{'displacement':[210,490,0],'turn_magnitudes_degrees':[90,90]}}]}
        def line(kind,pose):return 'FAP_PATH_'+kind+'|Test|'+'|'.join(map(str,pose))
        home=[0,0,4,0];end=[210,490,4,0]
        cycle=[line('SAMPLE',[0,200,4,0]),line('SAMPLE',[100,280,4,90]),line('SAMPLE',[210,400,4,0]),line('END',end),line('RESET',home)]
        header=[line('HOME',home)]
        self.assertFalse(path_evidence('\n'.join(header+cycle),build)['verified'])
        self.assertTrue(path_evidence('\n'.join(header+cycle+cycle),build)['verified'])
        stationary=[line('END',home),line('RESET',home)]*2
        self.assertFalse(path_evidence('\n'.join(header+stationary),build)['verified'])
        self.assertFalse(path_evidence('\n'.join(header+cycle+cycle).replace('|210|490|4|0','|20|49|4|0'),build)['verified'])
    def test_real_hct_output_has_path_curves_and_animated_gait(self):
        from root_motion import read_root_motion
        from validate_hkx import load_reader
        path=ROOT/'examples/PathWalk/PathWalk.hkx'
        if not path.exists():self.skipTest('Build the path-walk example first')
        motion=read_root_motion(path);self.assertGreater(motion['path_length'],650)
        self.assertAlmostEqual(motion['displacement'][0],210,delta=1);self.assertAlmostEqual(motion['displacement'][1],490,delta=1)
        self.assertGreater(max(abs(s[3]) for s in motion['samples']),1.5)
        animation=load_reader().load_fo4_animation(path)
        profile=json.loads((ROOT/'profiles/human_third.json').read_text());track=animation.tracks[profile['bones'].index('LLeg_Thigh')]
        self.assertGreater(max(math.dist(track.rotations[0],q) for q in track.rotations),.1)

if __name__=='__main__':unittest.main()
