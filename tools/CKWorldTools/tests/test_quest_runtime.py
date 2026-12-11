"""Client boundary tests; these never launch, mutate, or impersonate the game."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import quest_runtime as runtime


class RuntimeClientTests(unittest.TestCase):
    def test_action_requires_disposable_and_session(self):
        with patch.object(runtime, '_request') as request:
            self.assertFalse(runtime.action('Q', 'begin_test', disposable=False)['ok'])
            self.assertFalse(runtime.action('Q', 'kill_alias', alias=1)['ok'])
            self.assertFalse(runtime.action('Q', 'set_stage', session='a'*64, stage=True)['ok'])
            self.assertFalse(runtime.action('Q', 'console', command='quit')['ok'])
            self.assertFalse(runtime.action('Q', 'supply_delivery', id='D', count=100, session='a'*64)['ok'])
            self.assertFalse(runtime.action('Q', 'reset_quest')['ok'])
            self.assertFalse(runtime.action('Q', 'reset_quest', stage=0, session='a'*64)['ok'])
            self.assertFalse(runtime.action('Q', 'evaluate_alias', alias=True, session='a'*64)['ok'])
            self.assertFalse(runtime.action('Q', 'evaluate_alias', alias=1, reset_ai=True, session='a'*64)['ok'])
            request.assert_not_called()

    def test_scoped_reset_and_evaluation_use_exact_arguments(self):
        with patch.object(runtime, '_request', return_value={'ok': True, 'accepted': True}) as request:
            self.assertTrue(runtime.action('Q', 'reset_quest', session='a'*64)['accepted'])
            request.assert_called_once_with('reset_quest', 'Q', timeout=5.0, session='a'*64)
            request.reset_mock()
            self.assertTrue(runtime.action('Q', 'evaluate_alias', alias=1, session='a'*64)['accepted'])
            request.assert_called_once_with('evaluate_alias', 'Q', timeout=5.0, alias=1, session='a'*64)

    def test_no_game_is_structured(self):
        with patch.object(runtime.os, 'name', 'nt'), patch.object(runtime, '_game_pids', return_value=[]):
            result = runtime.capabilities()
        self.assertEqual(result['status'], 'game_not_running')
        self.assertNotIn('stage', result)

    def test_wire_requires_matching_envelope(self):
        for wire in ({'ok': True}, [], {'ok': True, 'protocol': 1, 'request_id': 'wrong'}):
            with self.subTest(wire=wire), patch.object(runtime.os, 'name', 'nt'), \
                    patch.object(runtime, '_game_pids', return_value=[123]), \
                    patch.object(runtime, '_pipe_request', return_value=wire):
                self.assertEqual(runtime.capabilities()['status'], 'protocol_error')

    def test_wire_accepts_matching_request_id(self):
        def transport(pid, payload, timeout):
            request = json.loads(payload)
            return {'ok': True, 'protocol': 1, 'request_id': request['request_id'], 'service_ready': False}
        with patch.object(runtime.os, 'name', 'nt'), patch.object(runtime, '_game_pids', return_value=[123]), \
                patch.object(runtime, '_pipe_request', side_effect=transport):
            self.assertFalse(runtime.capabilities()['service_ready'])

    def test_snapshot_keeps_unknown_reward_and_unfilled_alias(self):
        observed = {'ok': True, 'form_id': -2147481600, 'stage': 100,
                    'player': {'caps': 500, 'position': {'x': -120.5, 'y': 240.0, 'z': -8.0}, 'worldspace': -2147483392},
                    'aliases': {'1': {'filled': False}, '2': {'filled': True, 'form_id': -2147481567, 'dead': True,
                                'position': {'x': -100.0, 'y': 200.0, 'z': 16.0}, 'cell': -2147483391,
                                'current_package': -2147483390, 'current_scene': -2147483389}}}
        with patch.object(runtime, '_request', return_value=copy.deepcopy(observed)):
            snapshot = runtime.inspect('TestQuest')
        self.assertEqual(snapshot['quest'], 'TestQuest')
        self.assertEqual(snapshot['aliases']['2']['form_id'], 0x80000821)
        self.assertIsNone(snapshot['aliases']['1']['form_id'])
        self.assertIsNone(snapshot['reward_state']['paid'])
        self.assertIsNone(snapshot['player']['experience'])
        self.assertEqual(snapshot['player']['position']['x'], -120.5)
        self.assertEqual(snapshot['aliases']['2']['position']['x'], -100.0)
        self.assertEqual(snapshot['player']['worldspace'], 0x80000100)
        self.assertEqual(snapshot['aliases']['2']['cell'], 0x80000101)
        self.assertIsNone(snapshot['aliases']['1']['position'])
        self.assertIsNone(snapshot['aliases']['1']['cell'])
        self.assertIsNone(snapshot['aliases']['2']['worldspace'])
        self.assertIsNone(snapshot['aliases']['1']['current_package'])
        self.assertIsNone(snapshot['aliases']['1']['current_scene'])
        self.assertEqual(snapshot['aliases']['2']['current_package'], 0x80000102)
        self.assertEqual(snapshot['aliases']['2']['current_scene'], 0x80000103)

    def test_enable_preserves_order_comments_and_bom(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            original = b'\xef\xbb\xbf# user order\r\n*First.esp\r\nCKWTQuestRuntime.esp\r\n*Last.esp\r\n'
            (path/'Plugins.txt').write_bytes(original)
            (path/'loadorder.txt').write_bytes(b'First.esp\r\nCKWTQuestRuntime.esp\r\nLast.esp\r\n')
            changes = runtime._enabled_service_lists(path)
            self.assertEqual(changes[path/'Plugins.txt'], original.replace(b'\nCKWTQuest', b'\n*CKWTQuest'))
            self.assertNotIn(path/'loadorder.txt', changes)

    def test_duplicate_load_order_entry_is_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)
            (path/'Plugins.txt').write_text('*CKWTQuestRuntime.esp\nCKWTQuestRuntime.esp\n')
            with self.assertRaises(ValueError):
                runtime._enabled_service_lists(path)

    def test_configuration_excludes_friendly_actor_and_checks_alias_drift(self):
        import quest_native
        import quest_native_records
        plan = {'schema': 1, 'plugin': 'Test.esp', 'masters': ['Fallout4.esm'],
                'quest': {'editor_id': 'TestQuest'}, 'stages': [{'index': 10}], 'objectives': [],
                'aliases': [{'id': 1, 'fill': {'kind': 'reference', 'form': 0x01000811}},
                            {'id': 2, 'fill': {'kind': 'reference', 'form': 0x01000821}}]}
        blueprint = {'actors': [{'alias': 1, 'friendly': True}, {'alias': 2}], 'contacts': [],
                     'properties': [{'name': 'Target', 'type': 'Location', 'form': 127528}]}
        actual = {**copy.deepcopy(plan), 'form_id': 0x01000800}
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary); (path/'Data').mkdir(); (path/'Data/Test.esp').write_bytes(b'test')
            with patch.object(quest_native, 'read_json', return_value=blueprint), \
                    patch.object(quest_native, 'record_plan', return_value=plan), \
                    patch.object(quest_native_records, 'build_plugin'), \
                    patch.object(quest_native_records, 'inspect_plugin', return_value=actual):
                result = runtime.configure(path/'source.json', registry=path/'registry.json', game=path)
                self.assertEqual(result['spec']['enemy_aliases'], [2])
                self.assertEqual(result['spec']['locations'][0], {'file_id':127528,'local_id':127528,'plugin':'Fallout4.esm'})
                actual['aliases'][0]['fill']['form'] = 0x01000899
                with self.assertRaisesRegex(ValueError, 'alias bindings'):
                    runtime.configure(path/'source.json', registry=path/'registry.json', game=path)

    def test_install_refuses_unknown_files_and_user_drift(self):
        import lighting_lab.session
        targets = ['CKWTQuestRuntime.esp', 'F4SE/Plugins/CKWTQuestRuntime.dll',
                   'Scripts/CKWT_RuntimeAPI.pex', 'Scripts/CKWT_RuntimeService.pex',
                   'Scripts/Source/User/CKWT_RuntimeAPI.psc', 'Scripts/Source/User/CKWT_RuntimeService.psc']
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); bundle = root/'bundle'; game = root/'game'
            bundle.mkdir(); (game/'Data').mkdir(parents=True)
            files = {}
            for target in targets:
                source = bundle/target; source.parent.mkdir(parents=True, exist_ok=True); source.write_bytes(b'fixture')
                files[target] = {'source': target, 'sha256': runtime._digest(source)}
            runtime._atomic_json(bundle/'manifest.json', {'schema':1,'runtime':'1.11.240','files':files})
            existing = game/'Data/CKWTQuestRuntime.esp'; existing.write_bytes(b'user asset')
            with patch.object(lighting_lab.session, 'require_closed'), patch.object(runtime, 'ROOT', root):
                with self.assertRaisesRegex(ValueError, 'already exists'):
                    runtime.install(bundle, game=game, enable=False)
                self.assertEqual(existing.read_bytes(), b'user asset')
                existing.unlink()
                self.assertTrue(runtime.install(bundle, game=game, enable=False)['ok'])
                existing.write_bytes(b'user edit')
                with self.assertRaisesRegex(ValueError, 'changed since publication'):
                    runtime.install(bundle, game=game, enable=False)
                self.assertEqual(existing.read_bytes(), b'user edit')


if __name__ == '__main__':
    unittest.main()
