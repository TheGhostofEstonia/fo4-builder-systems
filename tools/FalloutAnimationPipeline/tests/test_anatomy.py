from pathlib import Path
import json,math,sys,unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from anatomy import body_frame,reference_positions,inspect_wave_pose,dot
from skeleton_pose import rotate,world_positions
from validate_hkx import load_reader


class AnatomyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile=json.loads((ROOT/'profiles/human_third.json').read_text())
        cls.frame=body_frame(reference_positions(cls.profile))
        cls.reader=load_reader()

    def test_body_axes_are_orthogonal(self):
        right,forward,up=(self.frame[n] for n in ('right','forward','up'))
        self.assertAlmostEqual(dot(right,forward),0,places=6)
        self.assertAlmostEqual(dot(forward,up),0,places=6)
        self.assertGreater(right[0],.99)
        self.assertGreater(forward[1],.99)

    def test_frame_follows_rotated_character(self):
        joints=reference_positions(self.profile);angle=.7
        quaternion=(0,0,math.sin(angle/2),math.cos(angle/2))
        turned=body_frame({n:[a+b for a,b in zip(rotate(quaternion,p),(11,-7,3))] for n,p in joints.items()})
        for name in ('right','forward','up'):
            self.assertLess(math.dist(turned[name],rotate(quaternion,self.frame[name])),1e-6)

    def test_previous_backwards_curled_wave_fails(self):
        clip=self.reader.load_fo4_animation(ROOT/'test-output/visual-check/HandWave-before-anatomy.hkx')
        joints=dict(zip(self.profile['bones'],world_positions(clip,self.profile['parents'],60)))
        result=inspect_wave_pose(joints,self.frame)
        self.assertFalse(result['valid'])
        self.assertLess(result['wrist_forward_of_shoulder'],0)
        self.assertGreater(max(result['finger_bend_degrees']),35)

    def test_new_wave_is_forward_open_and_outward(self):
        clip=self.reader.load_fo4_animation(ROOT/'exports/HandWave.hkx')
        for frame in range(42,82,3):
            joints=dict(zip(self.profile['bones'],world_positions(clip,self.profile['parents'],frame)))
            result=inspect_wave_pose(joints,self.frame)
            self.assertTrue(result['valid'],f'frame{frame}: {result}')

    def test_preview_contains_real_skinning_and_full_clip(self):
        report=json.loads((ROOT/'test-output/visual-check/animated-preview/pose.json').read_text())
        self.assertEqual(report['animation_frames'],120)
        self.assertEqual(len(report['meshes']),2)
        self.assertTrue(all('ARMATURE' in item['skin_modifiers'] and item['vertices']>1000 for item in report['meshes']))


if __name__=='__main__':unittest.main()
