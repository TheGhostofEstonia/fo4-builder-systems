"""Rat Lab keeps exact asset hashes while a shared index can gain native keys."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import launch_rat_lab as launcher


def sha(raw):return hashlib.sha256(raw).hexdigest()


class RatLabInstallationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.game=self.root/'game';self.data=self.game/'Data'
        self.index=self.data/launcher.PERSISTENT_INDEX
        self.index.parent.mkdir(parents=True)
        self.original=('\n'.join(str(n)+'.txt' for n in range(1,400))+'\n').encode('ascii')
        self.index.write_bytes(self.original)
        self.baseline=self.root/'checked-baseline.txt';self.baseline.write_bytes(self.original)
        self.report_path=self.root/'checked-metadata.json'
        self.report=dict(kind='creature_ck_metadata',ck_verified=True,publishable=True,
            index_publication=dict(destination=launcher.PERSISTENT_INDEX,
                source=str(self.baseline),sha256=sha(self.original),keys=399))
        self.asset=self.data/'FAPCreature_RatLab.esp';self.asset.write_bytes(b'unique native plugin')
        self.delivery=dict(kind='creature_native_demo',metadata_report=str(self.report_path),
            runtime_files={launcher.PERSISTENT_INDEX:sha(self.original),self.asset.name:sha(self.asset.read_bytes())})
        self.delivery_path=self.root/'rat-lab-delivery.json'
        self.save_receipts()
        self.addCleanup(patch.stopall)
        patch.object(launcher,'__file__',str(self.root/'launch_rat_lab.py')).start()
        patch.object(launcher,'game_directory',return_value=self.game).start()

    def save_receipts(self):
        self.report_path.write_text(json.dumps(self.report),encoding='utf-8')
        self.delivery_path.write_text(json.dumps(self.delivery),encoding='utf-8')

    def added_index(self):
        return self.original+b'18446744073709551615.txt\n'

    def test_unchanged_installation_needs_no_metadata_exception_or_report(self):
        self.report_path.unlink()
        with patch.object(launcher,'_shared_index_preserved') as exception:
            self.assertEqual(launcher.verify_installation(),self.delivery)
        exception.assert_not_called()

    def test_valid_superset_keeps_original_399_keys_and_receipts_unchanged(self):
        self.index.write_bytes(self.added_index())
        files=(self.index,self.asset,self.baseline,self.report_path,self.delivery_path)
        before={p:p.read_bytes() for p in files}
        self.assertEqual(launcher.verify_installation(),self.delivery)
        self.assertEqual(before,{p:p.read_bytes() for p in files})

    def test_equal_keys_with_valid_crlf_are_also_a_superset(self):
        self.index.write_bytes(self.original.replace(b'\n',b'\r\n'))
        self.assertEqual(launcher.verify_installation(),self.delivery)

    def test_removed_original_key_rejects_even_with_new_keys(self):
        self.index.write_bytes(self.added_index().replace(b'199.txt\n',b''))
        with self.assertRaisesRegex(ValueError,'discarded'):launcher.verify_installation()

    def test_malformed_or_unbounded_current_index_rejects(self):
        bad=(b'',b'001.txt\n',b'18446744073709551616.txt\n',b'1.txt\n1.txt\n',
             b'../1.txt\n',b'1.hkx\n',b'\xff.txt\n',b'1.txt\n\n',
             b'x'*(1024*1024+1),
             ('\n'.join(str(n)+'.txt' for n in range(100001))+'\n').encode())
        for raw in bad:
            with self.subTest(prefix=raw[:30],size=len(raw)):
                self.index.write_bytes(raw)
                with self.assertRaises(ValueError):launcher.verify_installation()

    def test_changed_baseline_rejects_even_if_current_contains_original_and_added_key(self):
        self.index.write_bytes(self.added_index());self.baseline.write_bytes(b'1.txt\n')
        with self.assertRaisesRegex(ValueError,'baseline changed'):launcher.verify_installation()

    def test_unchecked_wrong_destination_hash_or_count_baseline_rejects(self):
        self.index.write_bytes(self.added_index())
        for field,value in (('kind','other'),('ck_verified',False),('publishable',False),
                            ('destination','Meshes/AnimTextData/AnimationOffsets/other.txt'),
                            ('sha256','0'*64),('keys',1)):
            report=json.loads(json.dumps(self.report))
            target=report['index_publication'] if field in ('destination','sha256','keys') else report
            target[field]=value;self.report_path.write_text(json.dumps(report))
            with self.subTest(field=field),self.assertRaises(ValueError):launcher.verify_installation()

    def test_unique_asset_edit_or_missing_index_still_rejects(self):
        self.index.write_bytes(self.added_index());self.asset.write_bytes(b'edited plugin')
        with self.assertRaisesRegex(ValueError,'FAPCreature_RatLab.esp'):launcher.verify_installation()
        self.asset.write_bytes(b'unique native plugin');self.index.unlink()
        with self.assertRaisesRegex(ValueError,'missing or edited'):launcher.verify_installation()

    def test_no_other_metadata_path_gets_the_exception(self):
        other=self.data/'Meshes/AnimTextData/AnimationOffsets/another.txt'
        other.write_bytes(b'1.txt\n');self.delivery['runtime_files'][str(other.relative_to(self.data))]=sha(b'1.txt\n')
        self.save_receipts();other.write_bytes(b'1.txt\n2.txt\n')
        self.index.write_bytes(self.added_index())
        with self.assertRaisesRegex(ValueError,'another.txt'):launcher.verify_installation()


if __name__=='__main__':unittest.main()
