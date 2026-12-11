"""Shared service boundaries and real MCP lifecycle/framing, without game actions."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quest_native as native
import quest_assistant as assistant


class AssistantBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.project, self.game = self.root / 'project', self.root / 'game'
        self.project.mkdir()
        (self.game / 'Data').mkdir(parents=True)
        self.service = assistant.AssistantService(self.project, self.game)
        self.blueprint = native.read_json(native.ROOT / 'projects/QuestGraphExamples/NativeWorkflow/blueprint-v4.json')
        self.source = self.project / 'v1.json'
        self.source.write_bytes(native.json_bytes(self.blueprint))

    def test_inspection_patch_and_apply_share_the_same_contract(self):
        inspected = self.service.call('quest_inspect_blueprint', {'input': 'v1.json'})
        args = {'input': 'v1.json', 'expected_sha256': inspected['sha256'],
                'patch': {'schema': 1, 'operations': [], 'quest': {'title': 'A revised title'}}}
        preview = self.service.call('quest_preview_patch', args)
        applied = self.service.call('quest_apply_patch', {**args, 'out': 'v2.json'})
        self.assertEqual(preview['changes'], applied['changes'])
        self.assertEqual(native.read_json(self.project / 'v2.json')['quest']['title'], 'A revised title')

    def test_paths_reject_escape_data_writes_and_existing_destinations(self):
        for value in ('../outside.json', str(self.game / 'Data' / 'source.json'), str(self.root / 'elsewhere.json')):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'escapes'):
                self.service.project_path(value, output=True)
        with self.assertRaisesRegex(ValueError, 'NEW'):
            self.service.project_path('v1.json', output=True)
        with self.assertRaisesRegex(ValueError, 'Data'):
            assistant.AssistantService(self.game / 'Data', self.game)
        with self.assertRaisesRegex(ValueError, 'project or installed'):
            self.service.plugin_path(str(self.root / 'outside.esp'))

    def test_tool_arguments_do_not_coerce_boolean_or_accept_unknown_fields(self):
        base = {'input': 'v1.json', 'out': 'build', 'expected_sha256': native.digest(self.source)}
        for args in ({**base, 'replace_installed': 'false'}, {**base, 'replace_installed': 1},
                     {**base, 'skip_validation': True}, {**base, 'expected_sha256': 'wrong'}):
            with self.subTest(args=args), self.assertRaises(ValueError), patch.object(native, 'build') as build:
                self.service.call('quest_build', args)
            build.assert_not_called()

    def test_build_delegates_explicit_replacement_and_checks_source_hash(self):
        def fake_build(source, out, **kwargs):
            out.mkdir()
            (out / 'blueprint.json').write_bytes(source.read_bytes())
            (out / 'manifest.json').write_text('{}')
            return {'ok': True, 'bundle': str(out)}
        args = {'input': 'v1.json', 'out': 'build', 'expected_sha256': native.digest(self.source), 'replace_installed': True}
        with patch.object(native, 'build', side_effect=fake_build) as build:
            result = self.service.call('quest_build', args)
        self.assertEqual(build.call_args.kwargs, {'game': self.game, 'replace_installed': True})
        self.assertEqual(result['manifest_sha256'], native.digest(self.project / 'build' / 'manifest.json'))
        with patch.object(native, 'build') as build, self.assertRaisesRegex(ValueError, 'changed'):
            self.service.call('quest_build', {**args, 'out': 'build2', 'expected_sha256': '0' * 64})
        build.assert_not_called()

    def test_publication_requires_review_hash_and_retains_native_guards(self):
        bundle = self.project / 'build'
        bundle.mkdir()
        manifest = bundle / 'manifest.json'
        manifest.write_text('{}')
        (bundle / 'blueprint.json').write_bytes(native.json_bytes(self.blueprint))
        (bundle / 'expected-native.json').write_text('{}')
        args = {'bundle': 'build', 'expected_manifest_sha256': native.digest(manifest), 'replace_installed': True}
        with patch.object(native, 'publish', return_value={'ok': True, 'receipt': 'retained'}) as publish:
            self.assertEqual(self.service.call('quest_publish', args)['receipt'], 'retained')
        publish.assert_called_once_with(bundle, game=self.game, replace_installed=True)
        manifest.write_text('{"changed":true}')
        with patch.object(native, 'publish') as publish, self.assertRaisesRegex(ValueError, 'changed'):
            self.service.call('quest_publish', args)
        publish.assert_not_called()

    def test_verify_reports_script_hash_drift_even_when_native_semantics_match(self):
        bundle = self.project / 'build'
        bundle.mkdir()
        (bundle / 'blueprint.json').write_bytes(native.json_bytes(self.blueprint))
        (bundle / 'expected-native.json').write_text('{}')
        plugin = self.game / 'Data' / 'Example.esp'
        plugin.write_bytes(b'native fixture')
        manifest = {'plugin': plugin.name, 'files': {plugin.name: {'sha256': native.digest(plugin)},
                                                   'Scripts/Missing.pex': {'sha256': '0' * 64}}}
        (bundle / 'manifest.json').write_bytes(native.json_bytes(manifest))
        with patch.object(native, 'verify', return_value={'ok': True, 'native_records_preserved': True}):
            result = self.service.call('quest_verify', {'bundle': 'build', 'plugin': plugin.name})
        self.assertFalse(result['ok'])
        self.assertTrue(result['native_records_preserved'])
        self.assertEqual(result['asset_mismatches'][0]['path'], 'Scripts/Missing.pex')
        self.assertFalse(result['gameplay_verified'])

    def test_runtime_and_runner_are_lazy_and_preserve_explicit_action_flag(self):
        runtime = Mock()
        runtime.inspect.return_value = {'ok': False, 'status': 'unavailable'}
        with patch.dict(sys.modules, {'quest_runtime': runtime}):
            result = self.service.call('quest_runtime_inspect', {'quest': 'CKWTNativeWorkflow'})
            self.assertEqual(result['status'], 'unavailable')
            runtime.inspect.assert_called_once_with('CKWTNativeWorkflow', timeout=5.0)
        runner = Mock()
        runner.run.return_value = {'status': 'blocked'}
        spec = self.project / 'test.json'
        spec.write_text('{}')
        with patch.dict(sys.modules, {'quest_test': runner}):
            result = self.service.call('quest_test_run', {'spec': 'test.json', 'out': 'report'})
        runner.run.assert_called_once_with(spec, self.project / 'report', allow_actions=False)
        self.assertEqual(result['status'], 'blocked')
        self.assertFalse(result['ok'])

    def test_recipe_previews_and_new_revisions_use_real_pattern_owner(self):
        fixtures = native.ROOT / 'projects/QuestGraphExamples/NativePatterns'
        for kind in ('delivery', 'escort', 'defense', 'conversation'):
            with self.subTest(kind=kind):
                source = self.project / ('base-' + kind + '.json')
                source.write_bytes((fixtures / source.name).read_bytes())
                args = {'input': source.name, 'spec': native.read_json(fixtures / (kind + '-recipe.json')),
                        'expected_sha256': native.digest(source)}
                preview = self.service.call('quest_recipe', args)
                self.assertGreater(preview['change_count'], 0)
                self.assertEqual(preview['blueprint'], native.read_json(fixtures / ('blueprint-' + kind + '.json')))
                out = kind + '-next.json'
                self.assertFalse((self.project / out).exists())
                written = self.service.call('quest_recipe', {**args, 'out': out})
                self.assertEqual(written['changes'], preview['changes'])
                self.assertEqual(native.read_json(self.project / out), preview['blueprint'])
                self.assertEqual(native.digest(source), args['expected_sha256'])


class MCPProtocolTests(unittest.TestCase):
    def setUp(self):
        self.service = Mock()
        self.service.call.return_value = {'ok': True, 'value': 'Elise\nSanctuary'}
        self.server = assistant.MCPServer(self.service)

    def request(self, method, params=None, request_id=1):
        return {'jsonrpc': '2.0', 'id': request_id, 'method': method, 'params': params or {}}

    def initialize(self):
        result = self.server.handle(self.request('initialize', {'protocolVersion': '2099-01-01', 'capabilities': {}, 'clientInfo': {'name': 'Fixture', 'version': '1'}}))
        self.assertEqual(result['result']['protocolVersion'], assistant.PROTOCOL_VERSION)
        self.server.handle({'jsonrpc': '2.0', 'method': 'notifications/initialized'})

    def test_lifecycle_and_tool_catalog(self):
        self.assertEqual(self.server.handle(self.request('tools/list'))['error']['code'], -32002)
        self.initialize()
        result = self.server.handle(self.request('tools/list'))
        self.assertEqual({tool['name'] for tool in result['result']['tools']}, set(assistant.TOOL_MAP))
        self.assertEqual(self.server.handle(self.request('ping'))['result'], {})
        self.assertEqual(self.server.handle(self.request('unknown'))['error']['code'], -32601)

    def test_notifications_cannot_trigger_mutations(self):
        self.initialize()
        result = self.server.handle({'jsonrpc': '2.0', 'method': 'tools/call', 'params': {'name': 'quest_publish'}})
        self.assertIsNone(result)
        self.service.call.assert_not_called()

    def test_editor_catalog_restricts_dispatch_to_registered_tools(self):
        import editor_mcp
        self.server = assistant.MCPServer(self.service, tools=editor_mcp.TOOLS, name='ck-editor')
        self.initialize()
        catalog = self.server.handle(self.request('tools/list'))['result']['tools']
        self.assertEqual({tool['name'] for tool in catalog},
                         {'ck_editor_status', 'ck_frame_reference', 'ck_capture_view'})
        for args in ({'name': 'quest_publish'},
                     {'name': 'ck_capture_view', 'arguments': {'inspection_light': 'true'}}):
            rejected = self.server.handle(self.request('tools/call', args))
            self.assertEqual(rejected['error']['code'], -32602)
        self.service.call.assert_not_called()

    def test_tool_failures_are_distinct_from_protocol_errors(self):
        self.initialize()
        unknown = self.server.handle(self.request('tools/call', {'name': 'execute_shell'}))
        self.assertEqual(unknown['error']['code'], -32602)
        bad_args = self.server.handle(self.request('tools/call', {'name': 'quest_inspect_blueprint', 'arguments': {'input': 4}}))
        self.assertEqual(bad_args['error']['code'], -32602)
        self.service.call.side_effect = ValueError('Blueprint changed since inspection')
        failed = self.server.handle(self.request('tools/call', {'name': 'quest_inspect_blueprint', 'arguments': {'input': 'v1.json'}}))
        self.assertTrue(failed['result']['isError'])
        self.assertIn('Blueprint changed', failed['result']['content'][0]['text'])

    def test_stdio_is_utf8_newline_framed_and_recovers_after_invalid_json(self):
        lines = [b'{bad json', json.dumps(self.request('initialize', {'protocolVersion': assistant.PROTOCOL_VERSION,
                 'capabilities': {}, 'clientInfo': {'name': 'Test', 'version': '1'}})).encode(),
                 b'{"jsonrpc":"2.0","method":"notifications/initialized"}',
                 json.dumps(self.request('tools/call', {'name': 'quest_inspect_blueprint', 'arguments': {'input': 'v1.json'}}, 2)).encode()]
        out = io.BytesIO()
        self.server.serve(io.BytesIO(b'\n'.join(lines) + b'\n'), out)
        responses = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(responses), 3)
        self.assertEqual(responses[0]['error']['code'], -32700)
        self.assertEqual(responses[2]['id'], 2)
        self.assertEqual(json.loads(responses[2]['result']['content'][0]['text'])['value'], 'Elise\nSanctuary')

    def test_batch_and_duplicate_json_keys(self):
        self.initialize()
        responses = self.server.handle([self.request('ping', request_id='p'), {'jsonrpc': '2.0', 'method': 'notifications/cancelled'}])
        self.assertEqual(len(responses), 1)
        self.assertEqual(responses[0]['id'], 'p')
        self.assertEqual(self.server.handle([])['error']['code'], -32600)
        out = io.BytesIO()
        self.server.serve(io.BytesIO(b'{"jsonrpc":"2.0","id":1,"id":2,"method":"ping"}\n'), out)
        self.assertEqual(json.loads(out.getvalue())['error']['code'], -32700)


if __name__ == '__main__':
    unittest.main()
