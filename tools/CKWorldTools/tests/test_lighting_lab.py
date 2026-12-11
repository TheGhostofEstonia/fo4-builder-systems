import csv
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
from lighting_lab.audit import LoadOrder, audit, effective_lighting
from lighting_lab.assets import normalized
from lighting_lab.capture import summarize, compare
from lighting_lab.renderer import display_mode, stage as stage_renderer
from game_test.plugin_records import Record, records, packed, group, sub, zstr, subrecords


def record(sig, form, values, flags=0):
    return Record(sig.encode(), form, flags, b''.join(sub(k, v) for k, v in values))


def header(masters=(), flags=0):
    return record('TES4', 0, [(b'HEDR', struct.pack('<fII', 1, 0, 0x1000))] +
        [(b'MAST', zstr(m)) for m in masters], flags)


class ReaderTests(unittest.TestCase):
    def test_filter_skips_unrelated_compression(self):
        bad = struct.pack('<4sIII8s', b'NPC_', 8, 0x40000, 0x800, b'\0'*8) + b'not-zlib'
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'sample.esp'
            path.write_bytes(packed(header()) + bad)
            self.assertEqual(len(list(records(path, {b'TES4'}))), 1)
            with self.assertRaises((ValueError, zlib.error)):
                list(records(path))

    def test_compressed_record_roundtrip(self):
        content = sub('EDID', zstr('Compressed'))
        raw = struct.pack('<I', len(content)) + zlib.compress(content)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'sample.esp'
            path.write_bytes(struct.pack('<4sIII8s', b'CELL', len(raw), 0x40000, 0x800, b'\0'*8)+raw)
            self.assertEqual(next(records(path)).editor_id, 'Compressed')

    def test_zero_length_group_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'sample.esp'
            path.write_bytes(b'GRUP'+b'\0'*20)
            with self.assertRaises(ValueError):
                list(records(path))

    def test_subrecord_overrun_and_dangling_extended_size(self):
        for raw in (b'EDID\xff\xffx', b'XXXX\x04\0\x01\0\0\0', b'XXX'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                list(subrecords(raw))


class LightingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.game = Path(self.tmp.name)
        self.data = self.game/'Data'
        self.data.mkdir()
        self.cell, self.other, self.light, self.template, self.reference = 0x800, 0x803, 0x801, 0x802, 0x900
        raw = bytearray(92)
        raw[:3] = bytes((3, 4, 5))
        struct.pack_into('<I', raw, 88, 1)
        template = bytearray(92)
        template[:3] = bytes((50, 60, 70))
        light = struct.pack('<iI4BI3f', 0, 300, 255, 255, 255, 0, 0, 1, 90, 1)
        cell = record('CELL', self.cell, [('EDID', zstr('TestRoom')), ('XCLL', raw), ('LTMP', struct.pack('<I', self.template))])
        objects = packed(record('LGTM', self.template, [('DATA', template)])) + packed(record('LIGH', self.light, [('DATA', light)]))
        ref = record('REFR', self.reference, [('NAME', struct.pack('<I', self.light)), ('DATA', struct.pack('<6f', 0, 0, 0, 0, 0, 0))])
        (self.data/'Base.esm').write_bytes(packed(header(flags=1)) + packed(cell) + objects +
            group(struct.pack('<I', self.cell), 6, packed(ref)))
        changed = bytearray(light)
        struct.pack_into('<I', changed, 4, 750)
        (self.data/'Override.esp').write_bytes(packed(header(['Base.esm'])) + packed(record('LIGH', self.light, [('DATA', changed)])))

    def tearDown(self):
        self.tmp.cleanup()

    def run_audit(self, names=None):
        return audit('TestRoom', self.game/'report', game=self.game,
                     names=names or ['Base.esm', 'Override.esp'], assets=False, log=lambda _:None)

    def test_winning_light_and_inherited_ambient(self):
        report = self.run_audit()
        self.assertEqual(report['lights'][0]['radius'], 750)
        self.assertEqual(report['lights'][0]['base_plugin'], 'Override.esp')
        self.assertEqual(report['effective_lighting']['ambient_rgb']['value'], [50, 60, 70])
        self.assertEqual(report['effective_lighting']['ambient_rgb']['plugin'], 'Base.esm')

    def test_master_remapping_is_independent_of_runtime_slots(self):
        order = LoadOrder(self.data, ['Override.esp'])
        self.assertEqual(order.key('Override.esp', 0x00000800), 'base.esm|000800')
        self.assertEqual(order.key('Override.esp', 0x01000800), 'override.esp|000800')
        with self.assertRaises(ValueError):
            order.key('Override.esp', 0x03000800)

    def test_reference_moved_out_is_removed(self):
        moved = record('REFR', self.reference, [('NAME', struct.pack('<I', self.light))])
        with (self.data/'Override.esp').open('ab') as stream:
            stream.write(group(struct.pack('<I', self.other), 6, packed(moved)))
        self.assertEqual(self.run_audit()['lights'], [])

    def test_deleted_reference_is_removed(self):
        deleted = record('REFR', self.reference, [], flags=0x20)
        with (self.data/'Override.esp').open('ab') as stream:
            stream.write(group(struct.pack('<I', self.cell), 6, packed(deleted)))
        self.assertEqual(self.run_audit()['lights'], [])

    def test_missing_master_is_refused(self):
        (self.data/'Base.esm').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing'):
            LoadOrder(self.data, ['Override.esp'])

    def test_changed_plugin_invalidates_audit_snapshot(self):
        order = LoadOrder(self.data, ['Base.esm'])
        with (self.data/'Base.esm').open('ab') as stream:
            stream.write(packed(record('STAT', 0xa00, [])))
        with self.assertRaisesRegex(ValueError, 'changed during audit'):
            list(order.scan({b'CELL'}))

    def test_asset_paths_cannot_escape_data(self):
        for name in ('../secret.dds', 'C:/secret.dds', '/root.dds', '\\server\\share.dds'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                normalized(name)


class CaptureTests(unittest.TestCase):
    def test_presentmon_26_gpu_and_cpu_column_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'frames.csv'
            path.write_text('ProcessID,SwapChainAddress,MsBetweenAppStart,MsCPUBusy,MsGPUBusy,MsGPUTime\n1,main,7,2,5,6\n1,main,9,3,7,8\n')
            metrics = summarize(path)['metrics']
            self.assertEqual(metrics['GPUBusy']['median_ms'], 6)
            self.assertEqual(metrics['CPUFrameTime']['median_ms'], 8)
            self.assertEqual(metrics['GPUTime']['csv_column'], 'MsGPUTime')

    def test_zero_gpu_busy_samples_remain_in_statistics(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'frames.csv'
            path.write_text('ProcessID,SwapChainAddress,CPUFrameTime,GPUBusy\n1,main,10,0\n1,main,10,0\n1,main,10,9\n')
            summary = summarize(path)
            self.assertEqual(summary['metrics']['GPUBusy']['median_ms'], 0)
            self.assertEqual(summary['metrics']['GPUBusy']['samples'], 3)

    def test_swapchains_are_not_mixed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'frames.csv'
            path.write_text('ProcessID,SwapChainAddress,CPUFrameTime,GPUBusy\n1,main,10,5\n1,other,100,90\n1,main,20,6\n1,main,30,7\n')
            summary = summarize(path)
            self.assertEqual(summary['frames'], 3)
            self.assertEqual(summary['metrics']['CPUFrameTime']['median_ms'], 20)
            self.assertEqual(summary['metrics']['CPUFrameTime']['p95_ms'], 30)

    def test_incomparable_views_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/'a.json', Path(tmp)/'b.json'
            a.write_text(json.dumps({'status':'complete','view':'wide'}))
            b.write_text(json.dumps({'status':'complete','view':'materials'}))
            with self.assertRaises(ValueError):
                compare(a, b)


class RendererTests(unittest.TestCase):
    def test_borderless_changes_only_display_keys(self):
        raw = b'[Other]\nbFull Screen=1\n[Display]\nbFull Screen=1\nbBorderless=0\niSize W=1920\n[Audio]\nvolume=9\n'
        result = display_mode(raw).decode()
        self.assertIn('[Other]\nbFull Screen=1', result)
        self.assertIn('[Display]\nbFull Screen=0\nbBorderless=1\niSize W=1920', result)
        self.assertIn('[Audio]\nvolume=9', result)

    def test_borderless_requires_display_section(self):
        with self.assertRaises(ValueError):
            display_mode(b'[Other]\nbFull Screen=1\n')

    def test_unreviewed_package_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'bad.zip').write_bytes(b'changed')
            with patch('lighting_lab.renderer.ROOT', root), patch('lighting_lab.renderer.PACKAGES', {'bad.zip':'0'*64}):
                with self.assertRaisesRegex(ValueError, 'hash differs'):
                    stage_renderer(root)


if __name__ == '__main__':
    unittest.main()
