import copy
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quest_native
from quest_native_records import _Reader
from quest_props import base_record


class QuestPropTests(unittest.TestCase):
    def setUp(self):
        project = Path(quest_native.__file__).parent / 'projects/TheLastDelivery'
        self.blueprint = quest_native.read_json(project / 'blueprint.json')

    def test_world_starter_binds_the_quest_and_generates_its_script(self):
        plan, _, _, sources = quest_native.scripts_for(self.blueprint)
        manifest = next(m for m in self.blueprint['props'] if m.get('start_stage') == 10)
        fields = dict(base_record(manifest).subs())
        raw = fields[b'VMAD']
        self.assertEqual(struct.unpack_from('<3H',raw), (6,2,1))
        reader = _Reader(raw[6:])
        script = reader.script()
        self.assertIn(script['name'], sources)
        self.assertEqual(script['properties'][0]['form'], 0x01000800)
        self.assertEqual(plan['local_forms'][str(0x01000883)], 'REFR')

    def test_rejects_bad_placement_before_build(self):
        for field, value in [('model', '../outside.nif'), ('bounds',[0]*6), ('local_id',0x810)]:
            with self.subTest(field=field):
                bad = copy.deepcopy(self.blueprint)
                bad['props'][0][field] = value
                with self.assertRaises(ValueError):
                    quest_native.record_plan(bad)
