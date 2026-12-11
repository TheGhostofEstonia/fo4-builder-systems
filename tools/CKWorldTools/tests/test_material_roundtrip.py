"""Isolated source-byte, DDS-boundary, staging, process-gate and rollback tests."""
import importlib.util
import io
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
from lighting_lab import material_files as mf
from lighting_lab import material_roundtrip as mr
from installation import rollback


def fixture_material(kind='BGSM'):
    module = mf._reader(mf.READER)
    base = module.BGSMaterial if kind == 'BGSM' else module.BGEMaterial
    class Writer(base):
        def read_field(self, name, field):
            value = getattr(self, name)
            if hasattr(field, '_length_'):
                fmt = '<'+(str(field._length_)+'s' if field._type_._type_ == 'c' else field._type_._type_*field._length_)
                data = struct.pack(fmt, value) if fmt.endswith('s') else struct.pack(fmt, *value)
            else:
                data = struct.pack('<'+field._type_, value)
            self.sourcefile.write(data)
        def read_text(self, name, condition=True):
            if condition:
                value = (('old/'+name+'.dds').encode()+b'\x00') if name != 'RootMaterialPath' else b'base\\inherited.bgsm\x00'
                self.sourcefile.write(struct.pack('<I', len(value))+value)
    value = Writer()
    value.signature = kind.encode()
    value.Alpha = .7125
    value.alphatestref = 203
    stream = io.BytesIO()
    value._read(stream)
    return stream.getvalue()+b'\x9fFUTURE-UNKNOWN\x00\xff\x03'


def fixture_dds(width=16, height=8, format='BC7_UNORM_SRGB', mip_delta=0):
    mips = max(width, height).bit_length()+mip_delta
    raw = bytearray(148)
    raw[:4] = b'DDS '
    struct.pack_into('<7I', raw, 4, 124, 0xA1007, height, width, 0, 0, mips)
    struct.pack_into('<II4s', raw, 76, 32, 4, b'DX10')
    struct.pack_into('<I', raw, 108, 0x401008)
    dxgi, block, channels = mf.FORMATS[format]
    struct.pack_into('<5I', raw, 128, dxgi, 3, 0, 1, 0)
    for _ in range(mips):
        size = max(1, (width+3)//4)*max(1, (height+3)//4)*block if block else width*height*4
        raw.extend(bytes(size))
        width, height = max(1, width//2), max(1, height//2)
    return bytes(raw)


class Materials(unittest.TestCase):
    def test_bgsm_bgem_selected_spans_only_and_extension_tail_survives(self):
        for kind in ('BGSM', 'BGEM'):
            original = fixture_material(kind)
            old = mf.inspect_material(original)
            selected = {'Diffuse': 'Textures/CKWorldTools/MaterialRoundtrip/Test/changed_longer.dds',
                        'Normal': 'Textures/CKWorldTools/MaterialRoundtrip/Test/n.dds'}
            changed = mf.patch_material(original, selected)
            new = mf.inspect_material(changed)
            def untouched(raw, info):
                last, result = 0, b''
                for start, end in sorted(info['spans'][slot] for slot in selected):
                    result += raw[last:start]; last = end
                return result+raw[last:]
            self.assertEqual(untouched(original, old), untouched(changed, new))
            self.assertEqual(new['unknown_tail_bytes'], old['unknown_tail_bytes'])
            self.assertEqual(new['textures'].get('RootMaterialPath'), old['textures'].get('RootMaterialPath'))

    def test_every_truncation_before_known_end_is_rejected(self):
        for kind in ('BGSM', 'BGEM'):
            raw = fixture_material(kind)
            end = mf.inspect_material(raw)['known_bytes']
            for cut in range(end):
                with self.assertRaises((ValueError, struct.error, UnicodeDecodeError), msg=f'{kind} truncation at {cut}'):
                    mf.inspect_material(raw[:cut])

    def test_version_signature_and_root_inheritance_are_guarded(self):
        raw = fixture_material()
        for value in (b'ABCD'+raw[4:], raw[:4]+struct.pack('<I', 20)+raw[8:]):
            with self.assertRaises(ValueError):mf.inspect_material(value)
        for updates in ({'Missing': 'Textures/a.dds'}, {'RootMaterialPath': 'Textures/a.dds'}, {'Diffuse': '../a.dds'}):
            with self.assertRaises(ValueError):mf.patch_material(raw, updates)

    def test_dds_precise_mip_size_and_resource_shape(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder)/'test.dds'
            for format in mf.FORMATS:
                file.write_bytes(fixture_dds(format=format))
                info = mf.inspect_dds(file)
                self.assertEqual(info['format'], format)
                self.assertEqual(info['mips'], 5)
            base = fixture_dds()
            invalid = [base[:-1], base+b'junk', fixture_dds(mip_delta=-1)]
            for offset, value in ((136, 4), (140, 2), (132, 4), (112, 0x200000), (76, 16), (144, 2), (144, 4)):
                altered = bytearray(base); struct.pack_into('<I', altered, offset, value); invalid.append(altered)
            for raw in invalid:
                file.write_bytes(raw)
                with self.assertRaises(ValueError):mf.inspect_dds(file)

    def test_linear_png_copy_preserves_pixel_stream_and_rejects_corruption(self):
        def chunk(kind, data):
            return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xFFFFFFFF)
        pixels=zlib.compress(bytes((0,64,192,128,255)))
        body=chunk(b'IHDR',struct.pack('>IIBBBBB',1,1,8,6,0,0,0))
        ending=chunk(b'IDAT',pixels)+chunk(b'IEND',b'')
        raw=b'\x89PNG\r\n\x1a\n'+body+chunk(b'sRGB',b'\x00')+chunk(b'gAMA',struct.pack('>I',45455))+ending
        data=mf.png_data_copy(raw)
        self.assertEqual(data,b'\x89PNG\r\n\x1a\n'+body+ending)
        self.assertIn(pixels,data)
        for invalid in (raw[:-1],raw+b'x',raw[:-10]+b'brokenxxxx'):
            with self.assertRaises(ValueError):mf.png_data_copy(invalid)


class Publication(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace, self.game = self.root/'work', self.root/'game'
        self.material = self.root/'original.bgsm'; self.material.write_bytes(fixture_material())
        self.texture = self.root/'edit.dds'; self.texture.write_bytes(fixture_dds())
        self.recipe = {'schema': 1, 'id': 'Test', 'material': {'source': str(self.material), 'sha256': mf.sha(self.material.read_bytes()),
                       'destination': 'Materials/Example/Original.bgsm'},
                       'textures': [{'slot': 'Diffuse', 'source': str(self.texture),
                       'destination': 'Textures/CKWorldTools/MaterialRoundtrip/Test/edit.dds',
                       'format': 'BC7_UNORM_SRGB', 'color_space': 'srgb', 'usage': 'albedo_opacity'}]}
        self.recipe_path = self.root/'recipe.json'
    def stage(self):
        self.recipe_path.write_text(json.dumps(self.recipe))
        return mr.stage(self.recipe_path, workspace=self.workspace, game=self.game)
    def test_publish_and_exact_rollback_on_isolated_installation(self):
        target = self.game/'Data'/self.recipe['material']['destination']
        target.parent.mkdir(parents=True); target.write_bytes(self.material.read_bytes())
        original = target.read_bytes()
        plan = self.stage()
        with patch('lighting_lab.session.require_closed') as gate:
            report = mr.publish(plan, workspace=self.workspace, game=self.game)
        self.assertEqual(gate.call_count, 2)
        self.assertNotEqual(target.read_bytes(), original)
        self.assertFalse(report['native_hot_reload'])
        self.assertFalse(report['visuals_verified'])
        rollback(report['receipt'])
        self.assertEqual(target.read_bytes(), original)
        self.assertFalse((self.game/'Data'/self.recipe['textures'][0]['destination']).exists())
    def test_live_process_refuses_before_writing(self):
        plan = self.stage()
        with patch('lighting_lab.session.require_closed', side_effect=RuntimeError('live')):
            with self.assertRaises(RuntimeError):mr.publish(plan, workspace=self.workspace, game=self.game)
        self.assertFalse((self.game/'Data').exists())
    def test_changed_image_or_original_source_refuses(self):
        for source in (self.texture, self.material):
            with self.subTest(source=source):
                original = source.read_bytes(); plan = self.stage(); source.write_bytes(original+b'edited')
                with self.assertRaises(ValueError):mr.checked_plan(plan, workspace=self.workspace, game=self.game)
                source.write_bytes(original)
    def test_changed_destination_refuses(self):
        plan = self.stage()
        target = self.game/'Data'/self.recipe['material']['destination']
        target.parent.mkdir(parents=True); target.write_bytes(b'external editor change')
        with self.assertRaises(ValueError):mr.checked_plan(plan, workspace=self.workspace, game=self.game)
    def test_unowned_material_or_texture_refuses_at_stage(self):
        for rel in (self.recipe['material']['destination'], self.recipe['textures'][0]['destination']):
            target = self.game/'Data'/rel; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(b'unowned')
            with self.assertRaises(ValueError):self.stage()
            target.unlink()
    def test_material_mutations_cannot_hide_behind_updated_plan_hash(self):
        plan_path = self.stage(); plan = json.loads(plan_path.read_text())
        relative = self.recipe['material']['destination']; target = plan_path.parent/'Data'/relative
        raw = bytearray(target.read_bytes()); raw[12] ^= 1; target.write_bytes(raw)
        plan['files'][relative]['sha256'] = mf.sha(raw); plan_path.write_text(json.dumps(plan))
        with self.assertRaises(ValueError):mr.checked_plan(plan_path, workspace=self.workspace, game=self.game)
    def test_foreign_destination_cannot_be_adopted_by_editing_plan_hash(self):
        plan_path=self.stage(); plan=json.loads(plan_path.read_text())
        relative=self.recipe['material']['destination']; target=self.game/'Data'/relative
        target.parent.mkdir(parents=True);target.write_bytes(b'foreign edited material')
        plan['files'][relative]['before_sha256']=mf.sha(target.read_bytes());plan_path.write_text(json.dumps(plan))
        with self.assertRaises(ValueError):mr.checked_plan(plan_path, workspace=self.workspace, game=self.game)
    def test_snapshot_and_embedded_recipe_cannot_replace_actual_sources(self):
        plan_path = self.stage(); plan = json.loads(plan_path.read_text())
        original = plan_path.parent/'original.material'
        raw = bytearray(original.read_bytes()); raw[12] ^= 1; original.write_bytes(raw)
        plan['material_sha256'] = plan['recipe']['material']['sha256'] = mf.sha(raw)
        destination = plan['recipe']['material']['destination']
        staged = plan_path.parent/'Data'/destination
        staged.write_bytes(mf.patch_material(bytes(raw), {t['slot']:t['destination'] for t in plan['recipe']['textures']}))
        plan['files'][destination]['sha256'] = mf.sha(staged.read_bytes())
        plan_path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, 'recipe differs'):
            mr.checked_plan(plan_path, workspace=self.workspace, game=self.game)
    def test_required_source_provenance_cannot_be_dropped(self):
        plan_path = self.stage(); plan = json.loads(plan_path.read_text())
        del plan['dependencies'][str(self.material)]
        plan_path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, 'actual source'):
            mr.checked_plan(plan_path, workspace=self.workspace, game=self.game)
    def test_color_channel_and_path_contracts(self):
        original = dict(self.recipe['textures'][0])
        for key, value in (('color_space', 'linear'), ('slot', 'Normal'), ('destination', 'Textures/foreign/a.dds'),
                           ('destination', 'Textures/CKWorldTools/MaterialRoundtrip/Test/../escape.dds'),
                           ('format', 'BC5_UNORM')):
            self.recipe['textures'][0] = dict(original, **{key: value})
            with self.assertRaises(ValueError):self.stage()


if __name__ == '__main__':
    unittest.main(verbosity=2)
