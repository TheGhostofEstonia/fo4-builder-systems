"""Native support arrays are decoded independently of HKXPack's XML codec."""
import struct
import unittest
import havok_capsule as capsule


class CapsuleTests(unittest.TestCase):
    def test_authored_segment_has_complete_field_relative_support_arrays(self):
        value=capsule.decode(capsule.encode([-3,1,2],[4,5,8],.7))
        self.assertEqual([(d['count'],d['target']) for d in value['descriptors']],[(8,0x70),(8,0xF0),(6,0x170),(24,0x190)])
        self.assertEqual(value['a'],[-3,1,2]);self.assertEqual(value['b'],[4,5,8])
        self.assertEqual(len(value['vertices']),8);self.assertEqual(len(value['planes']),8)

    def test_zero_count_and_wrong_descriptor_are_rejected(self):
        original=capsule.encode([0,0,0],[1,2,3],1)
        for field,_,count,width in capsule.ARRAYS:
            raw=bytearray(original);struct.pack_into('<H',raw,field,0)
            with self.subTest(field=field,case='zero'),self.assertRaises(ValueError):capsule.decode(raw)
            raw=bytearray(original);struct.pack_into('<H',raw,field+2,0xffff)
            with self.subTest(field=field,case='outside'),self.assertRaises(ValueError):capsule.decode(raw)

    def test_old_xml_empty_array_layout_is_invalid(self):
        # This is the actual faulty layout: a 0x70-byte capsule with count=1
        # arrays pointing beyond its allocated object, produced from empty XML.
        raw=bytearray(0x70);struct.pack_into('<If',raw,0x10,0x010001C3,1)
        for field in (0x30,0x40,0x44,0x48):struct.pack_into('<HH',raw,field,1,0x70)
        with self.assertRaises(ValueError):capsule.decode(raw)

    def test_invalid_face_indices_and_plane_geometry_are_rejected(self):
        raw=bytearray(capsule.encode([0,0,0],[1,2,3],1));raw[0x190]=255
        with self.assertRaises(ValueError):capsule.decode(raw)
        raw=bytearray(capsule.encode([0,0,0],[1,2,3],1));struct.pack_into('<f',raw,0xF0+12,100)
        with self.assertRaises(ValueError):capsule.decode(raw)

    def test_actual_vanilla_hkx_and_nif_capsules_pass_same_decoder(self):
        from creature_registration import _asset
        from native_rig import _nif_parts
        hkx=capsule.audit(_asset('Actors/molerat/CharacterAssets/Skeleton.hkx'))
        self.assertEqual(len(hkx),22)
        nif=_nif_parts(_asset('Actors/molerat/CharacterAssets/Skeleton.nif'))
        counts=[]
        for name,raw in nif[3]:
            if name in ('bhkRagdollSystem','bhkPhysicsSystem'):counts.append(len(capsule.audit(raw[4:])))
        self.assertEqual(counts,[18,2])


if __name__=='__main__':unittest.main()
