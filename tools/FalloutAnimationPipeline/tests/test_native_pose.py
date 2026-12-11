from pathlib import Path
import json, math, sys, unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from retarget_fbx import matches_native_hierarchy
from skeleton_pose import world_positions
from validate_hkx import load_reader


class NativePoseTests(unittest.TestCase):
    def setUp(self):
        self.profile=json.loads((ROOT/'profiles/human_third.json').read_text())
        self.names=self.profile['bones']
        self.mapping={n:n for n in self.names}
        self.methods={n:'exact' for n in self.names}
        self.parents={n:self.names[p] if p>=0 else None for n,p in zip(self.names,self.profile['parents'])}

    def test_complete_native_hierarchy(self):
        self.assertTrue(matches_native_hierarchy(self.parents,'AuthorRig',self.profile,self.mapping,self.methods))

    def test_promoted_fbx_root(self):
        self.parents.pop('Root')
        self.parents={n:None if p=='Root' else p for n,p in self.parents.items()}
        self.assertTrue(matches_native_hierarchy(self.parents,'Root',self.profile,self.mapping,self.methods))

    def test_generic_aliases_require_retarget(self):
        self.methods['HEAD']='humanoid-alias'
        self.assertFalse(matches_native_hierarchy(self.parents,'AuthorRig',self.profile,self.mapping,self.methods))

    def test_wrong_hierarchy_requires_retarget(self):
        self.parents['RArm_Hand']='Chest'
        self.assertFalse(matches_native_hierarchy(self.parents,'AuthorRig',self.profile,self.mapping,self.methods))

    def test_native_retarget_preserves_direct_export_pose(self):
        from pipeline import convert
        # direct.hkx predates importer timing compensation, so compare like with like.
        output=ROOT/'test-output/hand-diagnosis/regression-native.hkx'
        receipt=convert(ROOT/'examples/CharacterAnimation.fbx',output,retarget=True,overwrite=True,emit=lambda _:None,timing='legacy')
        self.assertEqual(receipt['retarget_report']['strategy'],'native_absolute')
        reader=load_reader()
        a=reader.load_fo4_animation(ROOT/'test-output/hand-diagnosis/direct.hkx')
        b=reader.load_fo4_animation(output)
        self.assertEqual(a.num_frames,b.num_frames)
        for frame in range(a.num_frames):
            left=world_positions(a,self.profile['parents'],frame)
            right=world_positions(b,self.profile['parents'],frame)
            self.assertLess(max(math.dist(x,y) for x,y in zip(left,right)),0.001)
        # Exact timing keeps the same authored pose at the shared first sample. Spline compression
        # fits a different curve, so allow its 0.001 rad tolerance accumulated along the limbs.
        exact=ROOT/'test-output/hand-diagnosis/regression-native-exact.hkx'
        receipt=convert(ROOT/'examples/CharacterAnimation.fbx',exact,retarget=True,overwrite=True,emit=lambda _:None)
        self.assertEqual(receipt['timing'],'exact')
        c=reader.load_fo4_animation(exact)
        self.assertEqual(c.num_frames,a.num_frames);self.assertAlmostEqual(c.duration,a.duration,places=4)
        left=world_positions(a,self.profile['parents'],0);right=world_positions(c,self.profile['parents'],0)
        self.assertLess(max(math.dist(x,y) for x,y in zip(left,right)),0.2)

    def test_wave_matches_authored_hand_positions(self):
        expected=json.loads((ROOT/'test-output/hand-diagnosis/wave-authored-joints.json').read_text())
        animation=load_reader().load_fo4_animation(ROOT/'exports/HandWave.hkx')
        maximum=0
        for frame in range(animation.num_frames):
            actual=world_positions(animation,self.profile['parents'],frame)
            for name in ('LArm_Hand','RArm_Hand','LArm_ForeArm1','RArm_ForeArm1'):
                maximum=max(maximum,math.dist(actual[self.names.index(name)],expected[frame][name]))
        self.assertLess(maximum,0.6,'Decoded joints must preserve authored positions within compression tolerance')
        first=world_positions(animation,self.profile['parents'],0)
        last=world_positions(animation,self.profile['parents'],animation.num_frames-1)
        self.assertLess(max(math.dist(x,y) for x,y in zip(first,last)),0.05,'Wave must return to its neutral pose')


if __name__=='__main__':unittest.main()
