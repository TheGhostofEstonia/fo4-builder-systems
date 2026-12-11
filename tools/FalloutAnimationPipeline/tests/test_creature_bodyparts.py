"""Serialized native body-part clone has targeting/limb data and no donor gore."""
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from game_test.plugin_records import Record,sub,zstr,packed,records
import creature_bodyparts as body


class BodyPartsTests(unittest.TestCase):
    def donor(self):
        data=bytes(range(101))
        fields=[('EDID',zstr('DonorBodyParts')),('MODL',zstr('Actors/Donor/Skeleton.nif')),('MODT',b'cache'),
            ('BPTN',bytes(4)),('BPNN',zstr('Head')),('BPNT',zstr('Head')),('BPND',data),
            ('NAM1',zstr('DonorSeveredHead.nif')),('NAM4',zstr('Head')),('NAM5',b'cache'),
            ('ENAM',zstr('Head')),('FNAM',zstr('Spine')),('BNAM',struct.pack('<I',123)),('DNAM',zstr('Spine'))]
        return Record(b'BPTD',0x2aa8f,0,b''.join(sub(s,v) for s,v in fields))

    def test_roundtrip_removes_gore_preserves_only_targeting_and_stats(self):
        donor=self.donor();before=donor.payload
        changed=body.clone(donor,'RatLab',r'Actors\fapc_ratlab\CharacterAssets\Skeleton.nif',bones=['Head','Spine'])
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'body.esp';path.write_bytes(packed(changed));loaded=next(records(path))
        info=body.inspect(loaded);self.assertEqual(info['form_id'],'01000804')
        self.assertEqual(donor.payload,before)
        old=dict(donor.subs())[b'BPND'];new=dict(loaded.subs())[b'BPND']
        for begin,end in ((0,4),(65,72),(78,79)):
            self.assertEqual(new[begin:end],old[begin:end])
        self.assertEqual(new[64],old[64]&6)
        for sig in (b'BPNN',b'BPNT',b'ENAM',b'FNAM',b'DNAM'):
            self.assertEqual(dict(loaded.subs())[sig],dict(donor.subs())[sig])
        self.assertNotIn(b'Donor',loaded.payload)
        self.assertEqual(dict(loaded.subs())[b'NAM1'],b'\0')
        self.assertEqual(dict(loaded.subs())[b'BPTN'],b'Body Part\0')

    def test_invalid_layout_unknown_targets_and_unsafe_resource_paths_refused(self):
        donor=self.donor()
        bad=Record(b'BPTD',donor.form_id,0,donor.payload.replace(sub('BPND',bytes(range(101))),sub('BPND',bytes(100))))
        with self.assertRaisesRegex(ValueError,'101-byte'):body.clone(bad,'RatLab','Actors/Rat/Skeleton.nif')
        with self.assertRaisesRegex(ValueError,'absent'):body.clone(donor,'RatLab','Actors/Rat/Skeleton.nif',bones=['Root'])
        for path in ('../Skeleton.nif','C:\\Skeleton.nif','/Skeleton.nif','Actors/foo.hkx','Actors/a?b.nif'):
            with self.subTest(path=path),self.assertRaises(ValueError):body.clone(donor,'RatLab',path)

    def test_installed_molerat_layout_retains_all_nine_part_identities(self):
        master=ROOT.parents[1]/'Data/Fallout4.esm'
        donor=next(r for r in records(master,{b'BPTD'}) if r.form_id==0x2aa8f)
        result=body.clone(donor,'RatLab','Actors/fapc_ratlab/CharacterAssets/Skeleton.nif')
        report=body.inspect(result);self.assertEqual(len(report['parts']),9)
        self.assertEqual([raw for sig,raw in donor.subs() if sig in (b'BPNN',b'BPNT')],
                         [raw for sig,raw in result.subs() if sig in (b'BPNN',b'BPNT')])
        self.assertNotIn(b'Actors\\Molerat',result.payload)
        self.assertTrue(all(raw.endswith(b'\0') and len(raw)!=4 for sig,raw in result.subs() if sig==b'BPTN'))

    def test_actual_segment_remap_and_exact_authored_bone_spelling(self):
        donor=self.donor();donor.payload=donor.payload.replace(zstr('Head'),zstr('HEAD'))
        result=body.clone(donor,'RatLab','Actors/Rat/Skeleton.nif',bones=['Head','Spine'],segment_map={78:0})
        fields=dict(result.subs())
        self.assertEqual(fields[b'BPND'][78],0)
        for sig in (b'BPNN',b'BPNT',b'ENAM'):self.assertEqual(fields[sig],b'Head\0')
        self.assertEqual(fields[b'FNAM'],b'Spine\0')
        self.assertEqual(body.inspect(result)['parts'][0]['vats_target'],'Head')
        for mapping in ({}, {78:256},{True:0},{78:False}):
            with self.subTest(mapping=mapping),self.assertRaises(ValueError):
                body.clone(donor,'RatLab','Actors/Rat/Skeleton.nif',segment_map=mapping)


if __name__=='__main__':unittest.main()
