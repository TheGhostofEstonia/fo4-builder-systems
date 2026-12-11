import copy
import importlib.util
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS/'mesh_paint_demo'))
from lighting_lab.authoring import RoomProject, default_project, check_project, room_lighting
from game_test.plugin_records import Record, sub
from fo4_files import write_bgsm
from lighting_lab.cues import validate_cue


class AuthoringTests(unittest.TestCase):
    def test_assembly_edits_undo_as_one_action_and_rejected_edit_is_atomic(self):
        model = RoomProject()
        before = copy.deepcopy(model.data)
        changed = copy.deepcopy(before)
        changed['fixtures'].append({'id': 'Window', 'preset': 'warm', 'position': [200, 100, 170], 'switch': True})
        model.replace(changed)
        self.assertTrue(model.undo())
        self.assertEqual(model.data, before)
        self.assertTrue(model.redo())
        self.assertEqual(model.data, changed)
        invalid = copy.deepcopy(changed)
        invalid['fixtures'].append(copy.deepcopy(invalid['fixtures'][0]))
        with self.assertRaises(ValueError):
            model.replace(invalid)
        self.assertEqual(model.data, changed)

    def test_native_lighting_groups_clear_only_their_inheritance_bits(self):
        raw = bytearray(136)
        raw[92:] = bytes(range(44))
        struct.pack_into('<I', raw, 88, 0xFFFF)
        record = Record(b'CELL', 0x800, 0, sub('XCLL', raw))
        output = room_lighting(record, 'neutral')
        self.assertEqual(output[92:], raw[92:])
        self.assertEqual(struct.unpack_from('<I', output, 88)[0], 0xFFFF & ~(1|2|8|16))
        self.assertEqual(output[:3], bytes((28, 30, 34)))
        for axis in range(6):
            self.assertEqual(output[40+4*axis:43+4*axis], output[:3])

    def test_visibility_labels_cannot_be_smuggled_into_project_identifiers(self):
        for name in ('../Other', 'A/B', 'C:\\Elsewhere', 'A;quit', ''):
            value = default_project()
            value['id'] = name
            with self.assertRaises(ValueError):
                check_project(value)

    def test_radius_and_coordinates_reject_nonfinite_values(self):
        for radius in (True, float('inf'), .5, -1):
            value = default_project()
            value['fixtures'][0]['radius'] = radius
            with self.assertRaises(ValueError):
                check_project(value)
        value['fixtures'][0].pop('radius')
        value['fixtures'][0]['position'][0] = float('nan')
        with self.assertRaises(ValueError):
            check_project(value)

    def test_project_save_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'room.json'
            model = RoomProject()
            model.save(path)
            self.assertEqual(RoomProject(json.loads(path.read_text())).data, model.data)

    def test_cues_reject_missing_bindings_and_unordered_or_nonfinite_times(self):
        valid = {'fixtures': ['Key'], 'steps': [{'at': 0, 'enabled': True}, {'at': 2, 'enabled': False}]}
        self.assertEqual(validate_cue(valid, {'Key'}), valid)
        for invalid in (
            {**valid, 'fixtures': ['Missing']},
            {**valid, 'fixtures': ['Key', 'Key']},
            {**valid, 'steps': [{'at': 2, 'enabled': True}, {'at': 1, 'enabled': False}]},
            {**valid, 'steps': [{'at': float('nan'), 'enabled': True}]},
            {**valid, 'steps': [{'at': 1, 'enabled': 1}]},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_cue(invalid, {'Key'})

    def test_emission_color_and_strength_survive_native_material_readback(self):
        reader = TOOLS.parent/'BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly/pyn/bgsmaterial.py'
        spec = importlib.util.spec_from_file_location('authoring_test_material', reader)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'lamp.bgsm'
            write_bgsm(path, reader, 'd.dds', 'n.dds', 's.dds', emissive=True,
                       emission_color=(.1, .2, .3), emission_strength=4)
            material = module.BGSMaterial(str(path))
            self.assertTrue(material.emitEnabled)
            self.assertAlmostEqual(material.emittanceMult, 4)
            self.assertAlmostEqual(material.emittanceColor[1], .2)
            with self.assertRaises(ValueError):
                write_bgsm(path, reader, 'd.dds', 'n.dds', 's.dds', emission_strength=float('nan'))


if __name__ == '__main__':
    unittest.main()
