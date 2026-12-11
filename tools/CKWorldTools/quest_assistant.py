"""One local tool API for Claude, Codex, and the Quest Workshop command line.

Run `python quest_assistant.py --project-root PROJECT mcp` for stdio MCP.
Run `python quest_assistant.py --project-root PROJECT call TOOL --args FILE`.
No model API, network listener, or third-party Python package is required.
"""
import argparse
import contextlib
import copy
import json
from pathlib import Path
import subprocess
import sys

import quest_native as native
import quest_patch as patching


PROTOCOL_VERSION = '2025-03-26'
MAX_MESSAGE = 8 * 1024 * 1024
STRING = {'type': 'string', 'minLength': 1}
HASH = {'type': 'string', 'pattern': '^[0-9a-f]{64}$'}
BOOLEAN = {'type': 'boolean'}
OBJECT = {'type': 'object'}
TIMEOUT = {'type': 'number', 'minimum': 0.1, 'maximum': 60}


def _tool(name, description, properties, required, read_only=False):
    return {'name': name, 'description': description,
            'inputSchema': {'type': 'object', 'properties': properties,
                            'required': required, 'additionalProperties': False},
            'annotations': {'readOnlyHint': read_only, 'destructiveHint': not read_only,
                            'openWorldHint': False}}


TOOLS = [
    _tool('quest_inspect_blueprint', 'Read a validated blueprint, stable identities and source SHA256 before editing.',
          {'input': STRING}, ['input'], True),
    _tool('quest_inspect_plugin', 'Read actual installed or project native quest records; this is not gameplay verification.',
          {'plugin': STRING}, ['plugin'], True),
    _tool('quest_inspect_bundle', 'Read the built manifest and review hash required by publication.',
          {'bundle': STRING}, ['bundle'], True),
    _tool('quest_preview_patch', 'Dry-run keyed partial edits; return semantic differences and full validated candidate without writing.',
          {'input': STRING, 'patch': OBJECT, 'expected_sha256': HASH}, ['input', 'patch', 'expected_sha256'], True),
    _tool('quest_apply_patch', 'Write a NEW blueprint revision after validating stable IDs and the inspected source hash.',
          {'input': STRING, 'patch': OBJECT, 'out': STRING, 'expected_sha256': HASH}, ['input', 'patch', 'out', 'expected_sha256']),
    _tool('quest_recipe', 'Expand a delivery, escort, defense, conversation or evidence investigation recipe. Preview by default; out writes a NEW revision.',
          {'input': STRING, 'spec': OBJECT, 'expected_sha256': HASH, 'out': STRING}, ['input', 'spec', 'expected_sha256']),
    _tool('quest_build', 'Validate native references and compile a NEW bundle; installed updates need replace_installed=true.',
          {'input': STRING, 'out': STRING, 'expected_sha256': HASH, 'replace_installed': BOOLEAN}, ['input', 'out', 'expected_sha256']),
    _tool('quest_publish', 'Transactionally publish a reviewed bundle with CK/game closed. Replacement must also be explicit at build.',
          {'bundle': STRING, 'expected_manifest_sha256': HASH, 'replace_installed': BOOLEAN}, ['bundle', 'expected_manifest_sha256']),
    _tool('quest_verify', 'Compare installed native semantics and every manifest asset hash. Never claims gameplay success.',
          {'bundle': STRING, 'plugin': STRING}, ['bundle', 'plugin'], True),
    _tool('quest_runtime_capabilities', 'Read local runtime bridge availability and supported inspection/actions.',
          {'timeout': TIMEOUT}, [], True),
    _tool('quest_runtime_configure', 'Register a validated blueprint with the separately installed local runtime bridge.',
          {'input': STRING}, ['input']),
    _tool('quest_runtime_inspect', 'Inspect a registered quest through the local runtime bridge; unavailable is not a game-state observation.',
          {'quest': STRING, 'timeout': TIMEOUT}, ['quest'], True),
    _tool('quest_test_run', 'Run a bounded test specification into a NEW report directory; game actions require explicit allow_actions=true.',
          {'spec': STRING, 'out': STRING, 'allow_actions': BOOLEAN}, ['spec', 'out']),
]
TOOL_MAP = {tool['name']: tool for tool in TOOLS}


def validate_arguments(name, args, tool_map=TOOL_MAP):
    if name not in tool_map:
        raise ValueError('Unknown tool: ' + str(name))
    schema = tool_map[name]['inputSchema']
    if not isinstance(args, dict) or set(args) - schema['properties'].keys() or set(schema['required']) - args.keys():
        raise ValueError('Missing or unknown tool arguments')
    for field, value in args.items():
        rule = schema['properties'][field]
        kind = rule['type']
        valid = ((kind == 'string' and isinstance(value, str) and bool(value)) or
                 (kind == 'object' and isinstance(value, dict)) or
                 (kind == 'boolean' and type(value) is bool) or
                 (kind == 'number' and type(value) in (int, float) and 0.1 <= value <= 60))
        if not valid:
            raise ValueError('Invalid type or range for ' + field)
        if rule is HASH:
            import re
            if not re.fullmatch(rule['pattern'], value):
                raise ValueError(field + ' must be a lowercase SHA256 hash')
    patching.canonical(args)


class AssistantService:
    def __init__(self, project_root, game=native.GAME):
        self.root, self.game = Path(project_root).resolve(), Path(game).resolve()
        self.data = (self.game / 'Data').resolve()
        if not self.root.is_dir():
            raise ValueError('Project root must be an existing directory')
        if self.root.is_relative_to(self.data):
            raise ValueError('Project root cannot be the installed Data directory')

    def project_path(self, value, *, output=False):
        path = Path(value)
        path = (self.root / path).resolve() if not path.is_absolute() else path.resolve()
        if not path.is_relative_to(self.root) or path == self.root or path.is_relative_to(self.data):
            raise ValueError('Path escapes the configured project root')
        if output:
            if path.exists() or not path.parent.is_dir():
                raise ValueError('Output must be NEW and its parent must exist')
        elif not path.exists():
            raise ValueError('Input does not exist: ' + str(path))
        return path

    def plugin_path(self, value):
        path = Path(value)
        if not path.is_absolute():
            # A bare filename means an installed plugin; project paths are relative to root.
            path = (self.game / 'Data' / path) if len(path.parts) == 1 else self.root / path
        path = path.resolve()
        if not (path.is_relative_to(self.root) or path.is_relative_to(self.data)):
            raise ValueError('Plugin must be inside the project or installed Data directory')
        if path.suffix.casefold() not in ('.esp', '.esm') or not path.is_file():
            raise ValueError('Expected an existing full native plugin file')
        return path

    def bundle_path(self, value):
        bundle = self.project_path(value)
        if not bundle.is_dir():
            raise ValueError('Bundle must be a directory')
        for name in ('manifest.json', 'blueprint.json', 'expected-native.json'):
            path = (bundle / name).resolve()
            if not path.is_relative_to(bundle) or not path.is_file():
                raise ValueError('Bundle metadata is missing or escapes its directory: ' + name)
        return bundle

    def _checked_source(self, path, expected):
        value, digest = patching.read_snapshot(path)
        if digest != expected:
            raise ValueError('Blueprint changed since inspection; inspect again')
        return value

    def call(self, name, args):
        validate_arguments(name, args)
        if name == 'quest_inspect_blueprint':
            path = self.project_path(args['input'])
            value, digest = patching.read_snapshot(path)
            patching.validate(value)
            return {'ok': True, 'path': str(path), 'sha256': digest, 'blueprint': value,
                    'identities': {key: [dict(zip(patching.COLLECTION_KEYS[key], patching._key(row, key))) for row in rows]
                                   for key, rows in value.items() if key in patching.COLLECTION_KEYS},
                    'gameplay_verified': False}
        if name == 'quest_inspect_plugin':
            path = self.plugin_path(args['plugin'])
            return {'ok': True, 'path': str(path), 'sha256': native.digest(path), 'native': native.inspect_plugin(path), 'gameplay_verified': False}
        if name == 'quest_inspect_bundle':
            bundle = self.bundle_path(args['bundle'])
            manifest = native.read_json(bundle / 'manifest.json')
            return {'ok': True, 'bundle': str(bundle), 'manifest': manifest,
                    'manifest_sha256': native.digest(bundle / 'manifest.json'),
                    'expected_native': native.read_json(bundle / 'expected-native.json')}
        if name in ('quest_preview_patch', 'quest_apply_patch'):
            path = self.project_path(args['input'])
            if name == 'quest_preview_patch':
                return patching.preview_patch(path, args['patch'], args['expected_sha256'])
            return patching.apply_patch_revision(path, args['patch'], self.project_path(args['out'], output=True), args['expected_sha256'])
        if name == 'quest_recipe':
            from quest_patterns import expand_recipe
            path = self.project_path(args['input'])
            before = self._checked_source(path, args['expected_sha256'])
            after = expand_recipe(copy.deepcopy(before), args['spec'])
            patching.protect_identities(before, after)
            patching.validate(after)
            changes = patching.semantic_diff(before, after)
            result = {'ok': True, 'changes': changes, 'change_count': len(changes), 'blueprint': after,
                      'source_sha256': args['expected_sha256'], 'gameplay_verified': False}
            if 'out' in args:
                result.update(patching.write_revision(path, after, self.project_path(args['out'], output=True), args['expected_sha256']))
            return result
        if name == 'quest_build':
            path, out = self.project_path(args['input']), self.project_path(args['out'], output=True)
            self._checked_source(path, args['expected_sha256'])
            result = native.build(path, out, game=self.game, replace_installed=args.get('replace_installed', False))
            self._checked_source(path, args['expected_sha256'])
            if patching.read_snapshot(out / 'blueprint.json')[0] != native.read_json(path):
                raise ValueError('Built blueprint differs from the inspected source')
            return {**result, 'manifest_sha256': native.digest(out / 'manifest.json'), 'source_sha256': args['expected_sha256']}
        if name == 'quest_publish':
            bundle = self.bundle_path(args['bundle'])
            if native.digest(bundle / 'manifest.json') != args['expected_manifest_sha256']:
                raise ValueError('Manifest changed since review; inspect the bundle again')
            return native.publish(bundle, game=self.game, replace_installed=args.get('replace_installed', False))
        if name == 'quest_verify':
            return self.verify(self.bundle_path(args['bundle']), self.plugin_path(args['plugin']))
        if name.startswith('quest_runtime_'):
            import quest_runtime
            if name == 'quest_runtime_configure':
                return quest_runtime.configure(self.project_path(args['input']), game=self.game)
            if name == 'quest_runtime_capabilities':
                return quest_runtime.capabilities(timeout=args.get('timeout', 5.0))
            return quest_runtime.inspect(args['quest'], timeout=args.get('timeout', 5.0))
        if name == 'quest_test_run':
            from quest_test import run
            result = run(self.project_path(args['spec']), self.project_path(args['out'], output=True), allow_actions=args.get('allow_actions', False))
            return {**result, 'ok': result.get('status') == 'passed'}
        raise ValueError('Tool has no implementation: ' + name)

    def verify(self, bundle, plugin):
        result = native.verify(bundle, plugin)
        manifest = native.read_json(bundle / 'manifest.json')
        if plugin.name != manifest.get('plugin'):
            raise ValueError('Verification plugin differs from bundle identity')
        asset_root = plugin.parent.resolve()
        mismatches = []
        for target, info in manifest['files'].items():
            relative = Path(target)
            path = (asset_root / relative).resolve()
            if relative.is_absolute() or '..' in relative.parts or not path.is_relative_to(asset_root):
                raise ValueError('Manifest asset escapes plugin directory')
            actual = native.digest(path) if path.is_file() else None
            if actual != info['sha256']:
                mismatches.append({'path': target, 'expected': info['sha256'], 'actual': actual})
        result.update(asset_mismatches=mismatches, asset_hashes_match=not mismatches,
                      ok=bool(result['ok']) and not mismatches, gameplay_verified=False)
        return result


def _error(request_id, code, message):
    return {'jsonrpc': '2.0', 'id': request_id, 'error': {'code': code, 'message': message}}


class MCPServer:
    """Small standard newline-delimited stdio server with no remote transport."""
    def __init__(self, service, *, tools=TOOLS, name='ckworldtools-quest',
                 instructions='Inspect before editing. Preserve IDs and source revisions. Build/publish replacements are explicit. Runtime unavailable is not gameplay evidence.'):
        self.service, self.initialized, self.ready = service, False, False
        self.tools = tools
        self.tool_map = {tool['name']: tool for tool in tools}
        self.name, self.instructions = name, instructions

    def handle(self, request):
        if isinstance(request, list):
            if not request:
                return _error(None, -32600, 'Empty JSON-RPC batch')
            if any(isinstance(item, dict) and item.get('method') == 'initialize' for item in request):
                return _error(None, -32600, 'initialize cannot be batched')
            responses = [self.handle(item) for item in request]
            return [item for item in responses if item is not None] or None
        if not isinstance(request, dict) or request.get('jsonrpc') != '2.0' or not isinstance(request.get('method'), str):
            return _error(None, -32600, 'Invalid JSON-RPC request')
        has_id, request_id = 'id' in request, request.get('id')
        if has_id and (type(request_id) not in (str, int) or request_id is None):
            return _error(None, -32600, 'Request ID must be a string or integer')
        method, params = request['method'], request.get('params', {})
        if not isinstance(params, dict):
            return _error(request_id, -32602, 'Parameters must be an object') if has_id else None
        if not has_id:
            if method == 'notifications/initialized' and self.initialized:
                self.ready = True
            # Notifications do not cause authoring or runtime side effects.
            return None
        if method == 'ping':
            result = {}
        elif method == 'initialize':
            if self.initialized:
                return _error(request_id, -32600, 'Already initialized')
            if not isinstance(params.get('protocolVersion'), str) or not isinstance(params.get('capabilities'), dict) or not isinstance(params.get('clientInfo'), dict):
                return _error(request_id, -32602, 'initialize needs protocolVersion, capabilities and clientInfo')
            self.initialized = True
            result = {'protocolVersion': PROTOCOL_VERSION, 'capabilities': {'tools': {'listChanged': False}},
                      'serverInfo': {'name': self.name, 'version': '1.0.0'},
                      'instructions': self.instructions}
        elif not self.ready:
            return _error(request_id, -32002, 'Complete MCP initialization first')
        elif method == 'tools/list':
            if params.get('cursor') is not None:
                return _error(request_id, -32602, 'This tool list has no continuation cursor')
            result = {'tools': self.tools}
        elif method == 'tools/call':
            name, args = params.get('name'), params.get('arguments', {})
            if not isinstance(name, str) or name not in self.tool_map:
                return _error(request_id, -32602, 'Unknown tool')
            try:
                validate_arguments(name, args, self.tool_map)
            except (ValueError, TypeError) as error:
                return _error(request_id, -32602, str(error))
            try:
                # Imported build/compiler logging cannot corrupt the MCP channel.
                with contextlib.redirect_stdout(sys.stderr):
                    value = self.service.call(name, args)
                result = {'content': [{'type': 'text', 'text': json.dumps(value, ensure_ascii=False, allow_nan=False)}],
                          'isError': isinstance(value, dict) and value.get('ok') is False}
            except (ValueError, KeyError, TypeError, OSError, ImportError, RuntimeError, subprocess.SubprocessError) as error:
                result = {'content': [{'type': 'text', 'text': json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False)}], 'isError': True}
        else:
            return _error(request_id, -32601, 'Method not found')
        return {'jsonrpc': '2.0', 'id': request_id, 'result': result}

    def serve(self, input_stream=None, output_stream=None):
        input_stream = input_stream or sys.stdin.buffer
        output_stream = output_stream or sys.stdout.buffer
        while True:
            line = input_stream.readline(MAX_MESSAGE + 2)
            if not line:
                return
            if len(line) > MAX_MESSAGE:
                response = _error(None, -32700, 'Message exceeds 8 MiB')
                output_stream.write((json.dumps(response) + '\n').encode('utf-8'))
                output_stream.flush()
                return  # Do not parse a remainder as another command.
            try:
                def unique(pairs):
                    value = {}
                    for key, item in pairs:
                        if key in value:
                            raise ValueError('Duplicate JSON key')
                        value[key] = item
                    return value
                request = json.loads(line.decode('utf-8'), object_pairs_hook=unique,
                                     parse_constant=lambda value: patching._reject('Nonfinite JSON number'))
                response = self.handle(request)
            except (UnicodeError, json.JSONDecodeError, ValueError, RecursionError) as error:
                response = _error(None, -32700, 'Invalid JSON message: ' + str(error))
            if response is not None:
                output_stream.write((json.dumps(response, ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8'))
                output_stream.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', default=str(native.ROOT / 'projects'))
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('mcp', help='Serve standard MCP on stdin/stdout')
    commands.add_parser('tools', help='Print tool names and their argument schemas')
    p = commands.add_parser('call', help='Invoke the same tool used by MCP')
    p.add_argument('tool', choices=sorted(TOOL_MAP))
    p.add_argument('--args', required=True, help='UTF-8 JSON argument object')
    args = parser.parse_args(argv)
    try:
        service = AssistantService(args.project_root)
        if args.command == 'mcp':
            MCPServer(service).serve()
            return 0
        if args.command == 'tools':
            value = {'ok': True, 'tools': TOOLS}
        else:
            # CLI argument files may live outside the root; tool paths stay scoped.
            arguments = native.read_json(args.args)
            with contextlib.redirect_stdout(sys.stderr):
                value = service.call(args.tool, arguments)
        print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))
        return 2 if isinstance(value, dict) and value.get('ok') is False else 0
    except (ValueError, KeyError, TypeError, OSError, ImportError, RuntimeError, subprocess.SubprocessError) as error:
        stream = sys.stderr if args.command == 'mcp' else sys.stdout
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False), file=stream)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
