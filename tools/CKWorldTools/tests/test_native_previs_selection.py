"""Offline regressions: no native worker, game, CPU DLL, or real host is run."""
from contextlib import nullcontext
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lighting_lab import build_native_phases as phases
from lighting_lab import build_native_previs_patch as repair

HALF, FULL = 0x0001B00000430205, 0x0041B00000650407


def psg(descriptors):
    table, payload = [], bytearray()
    for desc in descriptors:
        table.append(struct.pack('<IQII', len(payload), desc, 3, 3))
        payload += bytes(3 * (desc & 15) * 4 + 6)
    return b'bpsg' + struct.pack('<I', len(table)) + b''.join(table) + payload


class PrevisSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.host = Path(self.temp.name)
        (self.host/'Data').mkdir()
        self.psg = self.host/'Data/Test - Geometry.psg'

    def test_homogeneous_source_formats(self):
        for descriptors, expected in (([HALF], 'half16'), ([HALF, HALF], 'half16'),
                                      ([FULL], 'float32'), ([FULL, FULL], 'float32')):
            self.psg.write_bytes(psg(descriptors))
            self.assertEqual(repair.shared_position_format(self.psg), expected)

    def test_mixed_sources_are_refused(self):
        self.psg.write_bytes(psg([HALF, FULL]))
        with self.assertRaisesRegex(ValueError, 'Mixed half/full'):
            repair.shared_position_format(self.psg)

    def test_unknown_or_truncated_layout_is_refused(self):
        for raw in (psg([HALF])[:-1], psg([HALF & ~(1 << 44)]), b'bpsg\x01'):
            self.psg.write_bytes(raw)
            with self.assertRaises(ValueError):
                repair.shared_position_format(self.psg)

    def test_half_uses_original_image_and_full_keeps_patch_path(self):
        plan = {'command': ['CreationKit.exe', '-GeneratePreCombined:Test.esp']}
        with patch.object(repair, '_host', return_value=(plan, self.host, self.host/'CreationKit.exe')), \
             patch.object(repair, 'checked_previs_geometry_patch', return_value=None) as checked, \
             patch.object(repair, 'spec_and_capabilities', side_effect=RuntimeError('full patch path')) as spec:
            self.psg.write_bytes(psg([HALF]))
            self.assertIsNone(repair.apply_for_previs(self.host/'worker-plan.json', '-GeneratePreVisData:Test.esp'))
            checked.assert_called_once()
            spec.assert_not_called()
            self.psg.write_bytes(psg([FULL]))
            with self.assertRaisesRegex(RuntimeError, 'full patch path'):
                repair.apply_for_previs(self.host/'worker-plan.json', '-GeneratePreVisData:Test.esp')
            spec.assert_called_once()

    def test_existing_float_patch_is_rejected_for_half_sources(self):
        self.psg.write_bytes(psg([HALF]))
        executable = self.host/'CreationKit.exe'
        executable.write_bytes(b'private patched image fixture')
        (self.host/'previs-geometry-patch.json').write_text('{}')
        plan = {'command': ['CreationKit.exe', '-GeneratePreCombined:Test.esp'],
                'profile': {'derived_sha256': 'original image identity'}}
        with patch.object(repair, '_host', return_value=(plan, self.host, executable)), \
             patch.object(repair, 'spec_and_capabilities') as spec:
            with self.assertRaisesRegex(ValueError, 'cannot decode half PSG'):
                repair.checked_previs_geometry_patch(self.host/'worker-plan.json')
            spec.assert_not_called()

    def run_previs(self, produce_uvds):
        plugin = 'Test.esp'
        source = self.host/'Data'/plugin
        source.write_bytes(b'immutable merged plugin')
        (self.host/'CreationKit.exe').write_bytes(b'not an executable')
        plan = {'request_signature': 'offline-test', 'archives': [], 'owned_records': [
            {'type': 'CELL', 'local_id': 0x800}, {'type': 'CELL', 'local_id': 0x801}]}
        merge_path = self.host/'merge.json'
        merge_path.write_text('{}')
        merge = {'output_sha256': phases.sha256(source)}
        prior = self.host/'phases/cdx'
        prior.mkdir(parents=True)
        (prior/'receipt.json').write_text(json.dumps({
            'command_completed_with_expected_files': True,
            'merge_sha256': phases.sha256(merge_path), 'after': phases.inventory(self.host/'Data')}))

        def native_stub(*args, **kwargs):
            (self.host/'Data/PreVis.esp').write_bytes(b'ESP exists even after CK visibility failure')
            if produce_uvds:
                folder = self.host/'Data/Vis/Test.esp'
                folder.mkdir(parents=True)
                for cell in (0x800, 0x801)[:produce_uvds]:
                    (folder/f'{cell:08X}.uvd').write_bytes(b'offline UVD presence fixture')
            return {'state': 'exited', 'exit_code': 0, 'remaining_processes': 0}

        with patch.object(phases, 'checked_inputs', return_value=(plan, merge, self.host, plugin)), \
             patch.object(phases.fap, 'lock', return_value=nullcontext()), \
             patch.object(phases, 'ArchiveLease', return_value=nullcontext()), \
             patch.object(phases, 'run_owned', side_effect=native_stub), \
             patch.object(repair, 'apply_for_previs', return_value=None):
            return phases.run_phase(self.host/'worker-plan.json', merge_path, 'previs')

    def test_zero_exit_and_esp_without_owned_uvds_is_failure(self):
        with self.assertRaisesRegex(RuntimeError, '00000800.uvd.*00000801.uvd'):
            self.run_previs(False)
        receipt = json.loads((self.host/'phases/previs/receipt.json').read_text())
        self.assertFalse(receipt['command_completed_with_expected_files'])
        self.assertEqual(receipt['state'], 'failed')
        self.assertEqual(len(receipt['missing_expected_products']), 2)

    def test_every_owned_uvd_is_required_before_product_validation(self):
        receipt = json.loads(self.run_previs(2).read_text())
        self.assertTrue(receipt['command_completed_with_expected_files'])
        self.assertEqual(receipt['missing_expected_products'], [])
        self.assertFalse(receipt['native_build_complete'])
        self.assertEqual(receipt['geometry_position_format'], 'half16')

    def test_one_of_two_owned_uvds_is_insufficient(self):
        with self.assertRaisesRegex(RuntimeError, '00000801.uvd'):
            self.run_previs(1)
        receipt = json.loads((self.host/'phases/previs/receipt.json').read_text())
        self.assertEqual(receipt['missing_expected_products'], ['Vis/Test.esp/00000801.uvd'])


if __name__ == '__main__':
    unittest.main()
