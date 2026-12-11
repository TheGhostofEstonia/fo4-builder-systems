"""Stable-ID edits, readable diffs, drift refusal and immutable revisions."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quest_native as native
import quest_patch as qp


class BlueprintPatchTests(unittest.TestCase):
    def setUp(self):
        self.blueprint = native.read_json(native.ROOT / 'projects/QuestGraphExamples/NativeWorkflow/blueprint-v4.json')

    def changes(self, *operations, **metadata):
        return {'schema': 1, 'operations': list(operations), **metadata}

    def update(self, collection, key, values, **parent):
        return dict(op='update', collection=collection, key=key, values=values, **parent)

    def test_partial_edits_target_stable_ids_and_preserve_unmentioned_data(self):
        operations = [
            self.update('stages', {'index': 30}, {'log': 'Protect Sanctuary.'}),
            self.update('objectives', {'index': 30}, {'text': 'Defeat every marked raider'}),
            self.update('contacts', {'editor_id': 'ckwtelise'}, {'name': 'Elise of Sanctuary'}),
            self.update('actors', {'editor_id': 'CKWTBridgeRaider02'}, {'offset': [120, 80, 8]}),
            self.update('dialogues', {'local_id': 2067}, {'shared_response': 336393}, contact='CKWTElise'),
            self.update('events', {'alias': 0, 'event': 'OnLocationChange'}, {'location': 127528}),
            self.update('kill_groups', {'id': 'BridgeRaiders'}, {'aliases': [4, 3, 2]}),
            self.update('rewards', {'stage': 100}, {'caps': 175}),
        ]
        original = copy.deepcopy(self.blueprint)
        changed = qp.patched(self.blueprint, self.changes(*operations))
        self.assertEqual(self.blueprint, original)
        self.assertEqual(changed['stages'][2]['code'], original['stages'][2]['code'])
        self.assertEqual(changed['rewards'][0]['xp'], 100)
        self.assertEqual(changed['contacts'][0]['dialogues'][1], original['contacts'][0]['dialogues'][1])
        self.assertEqual(changed['actors'][1]['local_id'], 2082)
        self.assertEqual(changed['rewards'][0]['caps'], 175)

    def test_reordering_arrays_does_not_change_patch_or_semantic_preview(self):
        operations = self.changes(self.update('objectives', {'index': 20}, {'text': 'Speak with Elise'}))
        reordered = copy.deepcopy(self.blueprint)
        reordered['objectives'].reverse()
        reordered['contacts'][0]['dialogues'].reverse()
        self.assertEqual(qp.semantic_diff(self.blueprint, reordered), [])
        first = qp.semantic_diff(self.blueprint, qp.patched(self.blueprint, operations))
        second = qp.semantic_diff(reordered, qp.patched(reordered, operations))
        self.assertEqual(first, second)
        self.assertEqual(first[0]['path'], 'objectives[index=20].text')

    def test_add_and_upsert_do_not_overwrite_unrelated_entities(self):
        change = self.changes(dict(op='add', collection='stages', key={'index': 50}, values={'log': 'Optional clue.'}))
        result = qp.patched(self.blueprint, change)
        self.assertEqual(result['stages'][:-1], self.blueprint['stages'])
        with self.assertRaisesRegex(ValueError, 'already exists'):
            qp.patched(result, change)
        change['operations'][0]['op'] = 'upsert'
        self.assertEqual(qp.patched(result, change), result)

    def test_identity_changes_and_ambiguous_types_fail_before_writing(self):
        cases = [
            self.update('contacts', {'editor_id': 'CKWTElise'}, {'local_id': 2100}),
            self.update('contacts', {'editor_id': 'CKWTElise'}, {'alias': 5}),
            self.update('actors', {'editor_id': 'CKWTBridgeRaider01'}, {'local_id': 2100}),
            self.update('stages', {'index': 30}, {'index': 50}),
            self.update('objectives', {'index': 30}, {'text': 42}),
            self.update('rewards', {'stage': 100}, {'caps': True}),
            self.update('events', {'alias': False, 'event': 'OnLocationChange'}, {'stage': 30}),
            self.update('dialogues', {'local_id': 2067}, {'local_id': 2103}, contact='CKWTElise'),
            self.update('contacts', {'editor_id': 'CKWTElise'}, {'dialogues': []}),
            self.update('stages', {'index': 999}, {'log': 'Missing.'}),
        ]
        for operation in cases:
            with self.subTest(operation=operation), self.assertRaises((ValueError, TypeError)):
                qp.patched(self.blueprint, self.changes(operation))
        for change in (self.changes(quest={'editor_id': 'Replacement'}), self.changes(instructions=123),
                       {'schema': True, 'operations': []}, {'schema': 1, 'operations': [], 'plugin': 'Other.esp'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                qp.patched(self.blueprint, change)

    def test_legacy_dialogue_is_promoted_without_losing_its_info_identity(self):
        contact = self.blueprint['contacts'][0]
        row = contact.pop('dialogues')[0]
        contact.update({key: value for key, value in row.items() if key != 'local_id'})
        result = qp.patched(self.blueprint, self.changes(self.update('dialogues', {'local_id': 2067},
                                {'shared_response': 336393}, contact='CKWTElise')))
        self.assertNotIn('shared_response', result['contacts'][0])
        self.assertEqual(result['contacts'][0]['dialogues'][0]['local_id'], 2067)

    def test_validate_rejects_duplicate_ids_and_nonfinite_data(self):
        self.blueprint['objectives'].append(copy.deepcopy(self.blueprint['objectives'][0]))
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            qp.validate(self.blueprint)
        with self.assertRaises(ValueError):
            qp.canonical({'bad': float('nan')})

    def test_preview_is_read_only_apply_is_new_and_source_drift_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, out = root / 'v1.json', root / 'v2.json'
            source.write_bytes(native.json_bytes(self.blueprint))
            digest = native.digest(source)
            change = self.changes(self.update('rewards', {'stage': 100}, {'caps': 200}))
            first = qp.preview_patch(source, change, digest)
            self.assertEqual(first, qp.preview_patch(source, change, digest))
            self.assertEqual(sorted(path.name for path in root.iterdir()), ['v1.json'])
            result = qp.apply_patch_revision(source, change, out, digest)
            self.assertEqual(result['change_count'], 1)
            self.assertEqual(native.read_json(out)['rewards'][0]['caps'], 200)
            self.assertEqual(native.digest(source), digest)
            with self.assertRaisesRegex(ValueError, 'NEW'):
                qp.apply_patch_revision(source, change, out, digest)
            source.write_bytes(source.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'changed'):
                qp.apply_patch_revision(source, change, root / 'v3.json', digest)
            self.assertFalse((root / 'v3.json').exists())

    def test_creation_race_never_replaces_a_newly_existing_revision(self):
        with tempfile.TemporaryDirectory() as temporary:
            source, out = Path(temporary) / 'v1.json', Path(temporary) / 'v2.json'
            source.write_bytes(native.json_bytes(self.blueprint))
            link = qp.os.link
            def competing_link(old, new):
                out.write_bytes(b'Other author revision')
                return link(old, new)
            with patch.object(qp.os, 'link', side_effect=competing_link), self.assertRaises(FileExistsError):
                qp.write_revision(source, self.blueprint, out, native.digest(source))
            self.assertEqual(out.read_bytes(), b'Other author revision')
            self.assertFalse(list(Path(temporary).glob('*.pending-*')))

    def test_generic_identity_guard_refuses_removing_existing_records(self):
        for collection in ('stages', 'objectives', 'aliases', 'contacts', 'actors', 'events', 'rewards'):
            changed = copy.deepcopy(self.blueprint)
            changed[collection].pop()
            with self.subTest(collection=collection), self.assertRaisesRegex(ValueError, 'remove|renumber'):
                qp.protect_identities(self.blueprint, changed)


if __name__ == '__main__':
    unittest.main()
