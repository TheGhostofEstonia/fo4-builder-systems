"""Check decoded dance output for conversion damage, drift and restart jumps."""
from pathlib import Path
import json, math, sys, unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from skeleton_pose import world_positions
from validate_hkx import load_reader

class DanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile=json.loads((ROOT/'profiles/human_third.json').read_text())
        cls.animation=load_reader().load_fo4_animation(ROOT/'exports/FAPDance.hkx')
        cls.frames=[dict(zip(cls.profile['bones'],world_positions(cls.animation,cls.profile['parents'],i)))
                    for i in range(cls.animation.num_frames)]

    def test_conversion_preserves_authored_limbs(self):
        expected=json.loads((ROOT/'test-output/dance/authored-joints.json').read_text())
        self.assertEqual(self.animation.num_frames,240)
        self.assertAlmostEqual(self.animation.duration,8.0,places=4)
        for name in ('LArm_Hand','RArm_Hand','LLeg_Foot','RLeg_Foot','HEAD'):
            error=max(math.dist(f[name],expected[i][name]) for i,f in enumerate(self.frames))
            self.assertLess(error,.6,name)

    def test_root_stays_still_and_feet_remain_planted(self):
        for name in ('Root','LLeg_Foot','RLeg_Foot','LLeg_Toe1','RLeg_Toe1'):
            drift=max(math.dist(f[name],self.frames[0][name]) for f in self.frames)
            self.assertLess(drift,.25,name)
        for name in ('COM','LArm_Hand','RArm_Hand'):
            self.assertGreater(max(math.dist(f[name],self.frames[0][name]) for f in self.frames),3,name)

    def test_loop_seam_is_no_larger_than_normal_frame_motion(self):
        # The importer omits the source's terminal sample. The seam must remain a normal frame step.
        for name in ('COM','Pelvis','Chest','HEAD','LArm_Hand','RArm_Hand','LLeg_Foot','RLeg_Foot'):
            seam=math.dist(self.frames[0][name],self.frames[-1][name])
            step=max(math.dist(a[name],b[name]) for a,b in zip(self.frames,self.frames[1:]))
            self.assertLessEqual(seam,step*1.25+.02,name)

    def test_preview_uses_female_body_and_hands_with_full_animation(self):
        preview=json.loads((ROOT/'test-output/dance/preview/pose.json').read_text())
        self.assertEqual(preview['source_meshes'],['femalebody.nif','femalehands.nif'])
        self.assertEqual(preview['animation_frames'],240)
        self.assertTrue(all('ARMATURE' in m['skin_modifiers'] for m in preview['meshes']))

if __name__=='__main__':unittest.main()
