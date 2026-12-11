"""Actual native HKX/NIF proof plus rejection of stale or altered physical rigs."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from copy import deepcopy

import native_rig as native
from installation import digest


def fixture():
    pose=lambda t:dict(translation=t,rotation=[0,0,0,1],scale=[1,1,1])
    rig=dict(name='LabRoot',bones=['LabRoot','LabCore','LabHead','LabTail'],parents=[-1,0,1,1],
             reference_pose=[pose([0,0,0]),pose([0,0,8]),pose([0,12,2]),pose([0,-15,-1])])
    joint=dict(type='ragdoll',twist=[-.4,.4],cone=.5,plane=[-.3,.3])
    physics=dict(kind='creature_physics',version=1,bodies=[
        dict(bone='LabCore',parent=None,end='LabHead',radius=4,mass=3,joint=joint),
        dict(bone='LabHead',parent='LabCore',end='LabHead',radius=3,mass=1,joint=joint),
        dict(bone='LabTail',parent='LabCore',end='LabTail',radius=2,mass=.5,joint=dict(type='hinge',twist=[-.6,.6]))],
        controller=dict(radius=4,height=20,center=[0,0,10]))
    return rig,physics


class NativeRigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory(prefix='fap-native-rig-tests-')
        cls.root=Path(cls.temporary.name);rig,physics=fixture()
        cls.profile=cls.root/'profile.json';cls.spec=cls.root/'physics.json'
        cls.profile.write_text(json.dumps(rig));cls.spec.write_text(json.dumps(physics))
        cls.output=cls.root/'native';cls.receipt=native.build(cls.profile,cls.spec,cls.output)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_actual_unrelated_hierarchy_and_ragdoll(self):
        self.assertEqual(self.receipt['bone_count'],4)
        self.assertEqual(self.receipt['physical_order'],['LabCore','LabHead','LabTail'])
        self.assertEqual(self.receipt['constraint_count'],2)
        self.assertTrue(native.audit(self.output/'native-rig.json')['ok'])

    def test_nif_reopens_with_independent_nifly_library(self):
        from creature_registration import _load_nif
        with _load_nif()(str(self.output/'Skeleton.nif')) as nif:
            self.assertEqual(nif.game,'FO4')
            self.assertEqual(set(nif.nodes),{'Skeleton.nif','LabRoot','LabCore','LabHead','LabTail','CharacterBumper','CharacterController'})
            self.assertEqual(nif.nodes['LabHead'].parent.name,'LabCore')
            self.assertEqual(nif.nodes['LabHead'].collision_object.body_id,1)

    def test_audit_does_not_write_to_author_bundle(self):
        before={str(p.relative_to(self.output)):digest(p) for p in self.output.rglob('*') if p.is_file()}
        self.assertTrue(native.audit(self.output/'native-rig.json')['ok'])
        after={str(p.relative_to(self.output)):digest(p) for p in self.output.rglob('*') if p.is_file()}
        self.assertEqual(before,after)

    def test_native_bounds_include_capsules_and_controller(self):
        import struct
        rig,spec=fixture();world=dict(zip(rig['bones'],native.world_poses(rig)))
        parts=native._nif_parts((self.output/'Skeleton.nif').read_bytes())
        raw=next(b for kind,b in parts[3] if kind=='BSBound');values=struct.unpack('<I6f',raw)
        low=[values[i+1]-values[i+4] for i in range(3)];high=[values[i+1]+values[i+4] for i in range(3)]
        for body in spec['bodies']:
            for bone in (body['bone'],body['end']):
                for axis,value in enumerate(world[bone][1]):
                    self.assertLessEqual(low[axis],value-body['radius']+.0001)
                    self.assertGreaterEqual(high[axis],value+body['radius']-.0001)
        controller=spec['controller'];extents=[controller['radius']]*2+[controller['height']/2]
        for axis in range(3):
            self.assertLessEqual(low[axis],controller['center'][axis]-extents[axis]+.0001)
            self.assertGreaterEqual(high[axis],controller['center'][axis]+extents[axis]-.0001)

    def test_hinge_axis_is_transverse_and_frames_coincide_at_rest(self):
        import xml.etree.ElementTree as ET
        # Inspect the independently decoded native binary's frame, not its input.
        tree=ET.parse(self.output/'.native-rig-work/readback/Skeleton.xml').getroot()
        joint=tree.find('.//hkobject[@class="hkpLimitedHingeConstraintData"]')
        frames=joint.find('.//hkobject[@class="hkpSetLocalTransformsConstraintAtom"]')
        a=native._floats(native._p(frames,'transformA').text)
        b=native._floats(native._p(frames,'transformB').text)
        self.assertEqual(a[:3],[0,0,1])
        rig,spec=fixture();world=dict(zip(rig['bones'],native.world_poses(rig)))
        def rotation(values):return [[values[j*4+i] for j in range(3)] for i in range(3)]
        ar=native._mul(world['LabTail'][0],rotation(a));br=native._mul(world['LabCore'][0],rotation(b))
        self.assertLess(max(abs(x-y) for ra,rb in zip(ar,br) for x,y in zip(ra,rb)),.0001)
        position=[a+b for a,b in zip(native._mv(world['LabCore'][0],b[12:15]),world['LabCore'][1])]
        self.assertLess(max(abs(a-b) for a,b in zip(position,world['LabTail'][1])),.0001)
        # Explicit axes are accepted; a zero vector cannot define a hinge frame.
        spec['bodies'][2]['joint']['axis']=[1,0,0]
        self.assertEqual(native.validate_spec(rig,spec)['bodies'][2]['joint']['axis'],[1,0,0])
        spec['bodies'][2]['joint']['axis']=[0,0,0]
        with self.assertRaises(ValueError):native.validate_spec(rig,spec)

    def test_wider_bumper_retains_ground_clearance_and_main_controller(self):
        import struct
        from creature_registration import _asset
        from havok_capsule import body_capsules
        parts=native._nif_parts((self.output/'Skeleton.nif').read_bytes())
        current=next(raw[4:] for kind,raw in parts[3] if kind=='bhkPhysicsSystem')
        stock=native._nif_parts(_asset('Actors/molerat/CharacterAssets/Skeleton.nif'))
        original=next(raw[4:] for kind,raw in stock[3] if kind=='bhkPhysicsSystem')
        bodies=body_capsules(current);source=body_capsules(original)
        def endpoints(body):
            return [[a+b for a,b in zip(native._mv(native._rot(body['rotation']),point),body['position'])] for point in (body['shape']['a'],body['shape']['b'])]
        def bottom(body):return min(v[2] for v in endpoints(body))-body['shape']['radius']
        self.assertGreater(bottom(source[0]),0)
        self.assertGreaterEqual(bottom(bodies[0]),bottom(source[0])-.000001)
        rig,spec=fixture();controller=spec['controller'];main=bodies[1]
        self.assertEqual(main['position'],[0,0,0])
        self.assertAlmostEqual(main['shape']['radius']*native.HAVOK_SCALE,controller['radius'],places=5)
        self.assertAlmostEqual(bottom(main)*native.HAVOK_SCALE,controller['center'][2]-controller['height']/2,places=5)
        self.assertAlmostEqual((max(v[2] for v in endpoints(main))+main['shape']['radius'])*native.HAVOK_SCALE,controller['center'][2]+controller['height']/2,places=5)
        raw=next(raw for kind,raw in parts[3] if kind=='BSBound');bound=struct.unpack('<I6f',raw)
        low=[bound[i+1]-bound[i+4] for i in range(3)];high=[bound[i+1]+bound[i+4] for i in range(3)]
        for body in bodies:
            radius=body['shape']['radius']*native.HAVOK_SCALE
            for point in endpoints(body):
                for axis in range(3):
                    self.assertLessEqual(low[axis],point[axis]*native.HAVOK_SCALE-radius+.0001)
                    self.assertGreaterEqual(high[axis],point[axis]*native.HAVOK_SCALE+radius-.0001)

    def test_input_change_is_refused(self):
        original=self.spec.read_bytes()
        try:
            self.spec.write_bytes(original+b' ')
            self.assertFalse(native.audit(self.output/'native-rig.json')['ok'])
        finally:self.spec.write_bytes(original)

    def test_changed_nif_even_with_updated_output_hash_is_refused(self):
        altered=self.root/'altered';shutil.copytree(self.output,altered)
        data=(altered/'Skeleton.nif').read_bytes();parts=native._nif_parts(data);blocks=list(parts[3])
        kind,blob=blocks[5];raw=bytearray(blob)
        import struct
        struct.pack_into('<f',raw,16,100.)
        blocks[5]=(kind,bytes(raw));(altered/'Skeleton.nif').write_bytes(native._nif_write(parts,parts[2],blocks))
        receipt=json.loads((altered/'native-rig.json').read_text());receipt['files']['Skeleton.nif']=digest(altered/'Skeleton.nif')
        (altered/'native-rig.json').write_text(json.dumps(receipt))
        audit=native.audit(altered/'native-rig.json')
        self.assertFalse(audit['ok']);self.assertIn('rest pose',';'.join(audit['errors']))

    def test_changed_joint_even_with_updated_output_hash_is_refused(self):
        altered=self.root/'altered-joint';shutil.copytree(self.output,altered)
        import xml.etree.ElementTree as ET
        root=ET.parse(self.output/'.native-rig-work/Skeleton.xml').getroot()
        cone=root.find('.//hkobject[@class="hkpRagdollConstraintData"]/hkparam[@name="atoms"]/hkobject/hkparam[@name="coneLimit"]/hkobject')
        native._set(cone,'maxAngle',1.25)
        work=self.root/'altered-joint-work';work.mkdir()
        binary,_=native._pack_checked(root,work/'Skeleton.xml',native._tools())
        (altered/'Skeleton.hkx').write_bytes(binary.read_bytes())
        receipt=json.loads((altered/'native-rig.json').read_text());receipt['files']['Skeleton.hkx']=digest(altered/'Skeleton.hkx')
        (altered/'native-rig.json').write_text(json.dumps(receipt))
        audit=native.audit(altered/'native-rig.json')
        self.assertFalse(audit['ok']);self.assertIn('joint frames/limits',';'.join(audit['errors']))

    def test_invalid_physics_and_hierarchy_are_refused(self):
        rig,physics=fixture()
        for edit in ('mass','radius','parent','joint','controller'):
            invalid=deepcopy(physics)
            if edit=='mass':invalid['bodies'][1]['mass']=-1
            elif edit=='radius':invalid['bodies'][1]['radius']=float('nan')
            elif edit=='parent':invalid['bodies'][1]['parent']='LabTail'
            elif edit=='joint':invalid['bodies'][1]['joint']['twist']=[.1,.4]
            else:invalid['controller']['height']=2
            with self.subTest(edit=edit),self.assertRaises(ValueError):native.validate_spec(rig,invalid)
        rig['parents'][3]=3
        with self.assertRaises(ValueError):native.profile(rig)

    def test_duplicate_keys_and_live_data_outputs_are_refused(self):
        source=self.root/'duplicate.json';source.write_text('{"version":1,"version":2}')
        with self.assertRaises(ValueError):native.profile(source)
        from pipeline import game_directory
        with self.assertRaises(ValueError):native.build(self.profile,self.spec,game_directory()/'Data/FAPForbiddenNativeTest')


if __name__=='__main__':unittest.main()
