"""Behavioral proofs for native quest authoring and publication guards."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quest_native as native


class NativeAuthoringTests(unittest.TestCase):
    def setUp(self):
        self.blueprint = native.read_json(native.ROOT / 'projects/QuestGraphExamples/NativeWorkflow/blueprint.json')

    def test_native_fragment_and_alias_bindings(self):
        plan, fragment, aliases, source = native.scripts_for(self.blueprint)
        self.assertEqual([f['stage'] for f in fragment['fragments']], [10, 20, 100])
        self.assertEqual(fragment['properties'][0]['form'], 0x01000800)
        self.assertEqual(fragment['properties'][0]['alias'], 0)
        event = source[aliases[0][0]['name']]
        self.assertIn('Event OnLocationChange(Location akOldLoc, Location akNewLoc)', event)
        self.assertIn('q.GetStage() == 10 && !q.GetStageDone(20)', event)
        self.assertIn('q.SetStage(20)', event)
        self.assertNotIn('OnStageSet', source[fragment['name']])
        self.assertNotIn('code', plan['stages'][0])

    def test_missing_and_ambiguous_bindings_rejected(self):
        for mutate in [
            lambda b: b['events'][0].update(stage=99),
            lambda b: b['events'][0].update(requires_stage=20),
            lambda b: b['events'][0].update(player_only=True),
            lambda b: b['events'].append(copy.deepcopy(b['events'][0])),
            lambda b: b['properties'][0].update(alias=7),
            lambda b: b['aliases'][0]['fill'].update(form=None),
            lambda b: b.update(silent_unknown='bad'),
        ]:
            blueprint = copy.deepcopy(self.blueprint)
            mutate(blueprint)
            with self.subTest(blueprint=blueprint), self.assertRaises((ValueError, TypeError)):
                native.scripts_for(blueprint)

    def test_player_only_event(self):
        self.blueprint['events'][0].update(event='OnActivate', player_only=True)
        _, _, aliases, sources = native.scripts_for(self.blueprint)
        self.assertIn('akActionRef == Game.GetPlayer()', sources[aliases[0][0]['name']])

    def test_location_filter_binds_the_same_typed_destination_to_native_event(self):
        self.blueprint['properties'].append(dict(name='SanctuaryLocation',type='Location',form=0x1F228))
        self.blueprint['events'][0]['location'] = 0x1F228
        plan, fragment, aliases, sources = native.scripts_for(self.blueprint)
        self.assertIn('Location Property SanctuaryLocation Auto Const',sources[fragment['name']])
        event = aliases[0][0]
        self.assertEqual(event['properties'],[dict(name='CKWTDestination',type='object',form=0x1F228,alias=-1)])
        self.assertIn('akNewLoc && CKWTDestination && (akNewLoc == CKWTDestination || CKWTDestination.IsChild(akNewLoc))',sources[event['name']])
        with tempfile.TemporaryDirectory() as folder:
            plugin = Path(folder)/plan['plugin']
            plugin.write_bytes(native.build_plugin(plan,fragment,aliases))
            self.assertEqual(native.inspect_plugin(plugin)['alias_scripts'][0],aliases[0])

    def test_location_filter_rejects_wrong_events_missing_and_wrong_record_types(self):
        for value in (0, -1, True, 'Sanctuary', 0xFE000001):
            b = copy.deepcopy(self.blueprint); b['events'][0]['location'] = value
            with self.subTest(value=value), self.assertRaises(ValueError): native.scripts_for(b)
        self.blueprint['events'][0].update(event='OnActivate',location=0x1F228)
        with self.assertRaisesRegex(ValueError,'location filter'): native.scripts_for(self.blueprint)
        self.blueprint['events'][0].update(event='OnLocationChange',location=0x01000800)
        with self.assertRaisesRegex(ValueError,'compatible'):
            native.check_references(native.record_plan(self.blueprint),self.blueprint)

    def test_long_quest_ids_keep_compilable_script_names(self):
        self.blueprint['quest']['editor_id'] = 'Q' * 99
        self.blueprint['aliases'][0]['id'] = 32767
        self.blueprint['objectives'][0]['targets'] = [32767]
        self.blueprint['properties'][0]['alias'] = 32767
        self.blueprint['events'][0]['alias'] = 32767
        _, _, _, sources = native.scripts_for(self.blueprint)
        self.assertTrue(all(len(name) <= 38 for name in sources))

    def test_graph_crlf_does_not_double_encode_line_endings(self):
        self.blueprint['stages'][0]['code'] = '; Graph fragment\r\nSetObjectiveDisplayed(10)\r\n'
        _, _, _, sources = native.scripts_for(self.blueprint)
        self.assertTrue(all('\r' not in source for source in sources.values()))

    def test_publish_refuses_missing_script_and_existing_destination(self):
        with tempfile.TemporaryDirectory() as folder, patch('lighting_lab.session.require_closed'), patch.object(native, 'check_references'):
            folder = Path(folder)
            bundle = folder / 'bundle'
            bundle.mkdir()
            (bundle / 'source').mkdir()
            (bundle / 'compiled').mkdir()
            plan, fragment, aliases, sources = native.scripts_for(self.blueprint)
            plugin = bundle / plan['plugin']
            plugin.write_bytes(native.build_plugin(plan, fragment, aliases))
            (bundle / 'expected-native.json').write_bytes(native.json_bytes(native.inspect_plugin(plugin)))
            (bundle / 'blueprint.json').write_bytes(native.json_bytes(self.blueprint))
            files = {plan['plugin']: {'source': plan['plugin'], 'sha256': native.digest(plugin)}}
            for name, source in sources.items():
                for target, relative, data in [
                    ('Scripts/' + name + '.pex', 'compiled/' + name + '.pex', b'\xde\xc0\x57\xfa'),
                    ('Scripts/Source/User/' + name + '.psc', 'source/' + name + '.psc', source.encode('utf-8')),
                ]:
                    (bundle / relative).write_bytes(data)
                    files[target] = {'source': relative, 'sha256': native.digest(bundle / relative)}
            complete = {'schema': 1, 'plugin': plan['plugin'], 'quest': plan['quest']['editor_id'], 'files': files}
            manifest = copy.deepcopy(complete)
            game = folder / 'game'
            (game / 'Data').mkdir(parents=True)
            removed = next(key for key in manifest['files'] if key.endswith('.pex'))
            del manifest['files'][removed]
            (bundle / 'manifest.json').write_bytes(native.json_bytes(manifest))
            with patch.object(native, 'transact') as transaction, self.assertRaisesRegex(ValueError, 'exactly'):
                native.publish(bundle, game)
            transaction.assert_not_called()
            (bundle / 'manifest.json').write_bytes(native.json_bytes(complete))
            existing = game / 'Data' / self.blueprint['plugin']
            existing.write_bytes(b'User edits')
            with patch.object(native, 'transact') as transaction, self.assertRaisesRegex(ValueError, 'already exists'):
                native.publish(bundle, game)
            transaction.assert_not_called()
            self.assertEqual(existing.read_bytes(), b'User edits')

    def test_semantic_verification_and_changed_objective(self):
        plan, fragment, aliases, _ = native.scripts_for(self.blueprint)
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            plugin = folder / plan['plugin']
            plugin.write_bytes(native.build_plugin(plan, fragment, aliases))
            (folder / 'expected-native.json').write_bytes(native.json_bytes(native.inspect_plugin(plugin)))
            self.assertTrue(native.verify(folder, plugin)['ok'])
            reordered = native.inspect_plugin(plugin)
            reordered['fragment_script']['fragments'].reverse()
            with patch.object(native, 'inspect_plugin', return_value=reordered):
                self.assertTrue(native.verify(folder, plugin)['ok'])
            plan['objectives'][0]['text'] = 'Changed in CK'
            plugin.write_bytes(native.build_plugin(plan, fragment, aliases))
            self.assertEqual(native.verify(folder, plugin)['differences'], ['objectives'])

    def test_self_quest_cannot_be_bound_as_a_scene(self):
        self.blueprint['properties'] = [{'name': 'WrongScene', 'type': 'Scene', 'form': 0x01000800}]
        plan = native.record_plan(self.blueprint)
        with self.assertRaisesRegex(ValueError, 'compatible'):
            native.check_references(plan, self.blueprint)

    def test_duplicate_json_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'input.json'
            path.write_text('{"schema":1,"schema":2}')
            with self.assertRaisesRegex(ValueError, 'Duplicate'):
                native.read_json(path)



class LightMasterTests(unittest.TestCase):
    """Light (ESL) masters keep their file-relative master index; IDs stop at FFF."""
    def plan(self, masters):
        return {'schema': 1, 'plugin': 'LightQuest.esp', 'masters': masters,
                'quest': {'editor_id': 'CKWTLightQuest'}, 'stages': [], 'objectives': [], 'aliases': []}

    def fake_game(self, folder, light_name, light_flag):
        from game_test.plugin_records import Record, packed, group, sub, zstr
        import struct
        def record(kind, form, flags, fields):
            return packed(Record(kind, form, flags, b''.join(sub(k, v) for k, v in fields), b'\0\0\0\0\x83\0\0\0'))
        data = Path(folder) / 'Data'
        data.mkdir()
        (data / 'Fallout4.esm').write_bytes(record(b'TES4', 0, 1, [('HEDR', struct.pack('<fII', 1., 0, 0x800))]))
        header = record(b'TES4', 0, 0x200 if light_flag else 0,
                        [('HEDR', struct.pack('<fII', 1., 2, 0x802)), ('MAST', zstr('Fallout4.esm')), ('DATA', bytes(8))])
        globs = b''.join(record(b'GLOB', form, 0, [('EDID', zstr(name)), ('FNAM', b'f'), ('FLTV', struct.pack('<f', 1.))])
                         for form, name in ((0x01000001, 'CKWTLowGlobal'), (0x01000FFF, 'CKWTTopGlobal')))
        (data / light_name).write_bytes(header + group(b'GLOB', 0, globs))
        return Path(folder)

    def test_esl_master_resolves_full_light_range(self):
        with tempfile.TemporaryDirectory() as folder:
            game = self.fake_game(folder, 'ccCKWTest.esl', light_flag=False)
            blueprint = {'properties': [{'name': 'Low', 'type': 'GlobalVariable', 'form': 0x01000001},
                                        {'name': 'Top', 'type': 'GlobalVariable', 'form': 0x01000FFF}]}
            evidence = native.check_references(self.plan(['Fallout4.esm', 'ccCKWTest.esl']), blueprint, game)
            self.assertEqual({(e['master'], e['local_id'], e['editor_id']) for e in evidence},
                             {('ccCKWTest.esl', '000001', 'CKWTLowGlobal'), ('ccCKWTest.esl', '000FFF', 'CKWTTopGlobal')})

    def test_light_flagged_esp_rejects_ids_beyond_fff(self):
        with tempfile.TemporaryDirectory() as folder:
            game = self.fake_game(folder, 'LightFlagged.esp', light_flag=True)
            blueprint = {'properties': [{'name': 'Wide', 'type': 'GlobalVariable', 'form': 0x01001000}]}
            with self.assertRaisesRegex(ValueError, 'only owns object IDs 000-FFF: 001000'):
                native.check_references(self.plan(['Fallout4.esm', 'LightFlagged.esp']), blueprint, game)

    def test_esl_master_name_accepted_by_record_builder(self):
        blueprint = native.read_json(native.ROOT / 'projects/QuestGraphExamples/NativeWorkflow/blueprint.json')
        blueprint['masters'] = ['Fallout4.esm', 'ccCKWTest.esl']
        for prop in blueprint.get('properties', []):
            if prop['type'] == 'ReferenceAlias':
                prop.pop('form', None)
        plan, fragment, _, _ = native.scripts_for(blueprint)
        self.assertEqual(plan['masters'][1], 'ccCKWTest.esl')
        # The quest's own FormID moves to the index after both masters.
        self.assertEqual(fragment['properties'][0]['form'], 0x02000800)

    @unittest.skipUnless((native.GAME / 'Data/ccOTMFO4001-Remnants.esl').is_file(), 'Creation Club Remnants not installed')
    def test_installed_creation_club_light_master(self):
        blueprint = {'properties': [{'name': 'TowerLink', 'type': 'Form', 'form': 0x010001E6}]}
        evidence = native.check_references(self.plan(['Fallout4.esm', 'ccOTMFO4001-Remnants.esl']), blueprint)
        self.assertIn({'master': 'ccOTMFO4001-Remnants.esl', 'local_id': '0001E6', 'signature': 'KYWD',
                       'editor_id': 'ccOTMFO4001_EnclaveComTowerLink'}, evidence)

if __name__ == '__main__':
    unittest.main()
