"""Actual CLI/MCP process integration using temporary revisions only."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main(output):
    output = Path(output)
    with tempfile.TemporaryDirectory(prefix='ckwt-assistant-smoke-') as temporary:
        project = Path(temporary)
        source = project / 'source.json'
        source.write_bytes((ROOT / 'projects/QuestGraphExamples/NativeWorkflow/blueprint-v4.json').read_bytes())
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        base = [sys.executable, str(ROOT / 'quest_assistant.py'), '--project-root', str(project)]
        calls = []
        def cli(name, arguments):
            path = project / (name + '-args.json')
            path.write_text(json.dumps(arguments), encoding='utf-8')
            result = subprocess.run([*base, 'call', name, '--args', str(path)], capture_output=True, timeout=60)
            (output / (name + '.stdout.json')).write_bytes(result.stdout)
            (output / (name + '.stderr.txt')).write_bytes(result.stderr)
            value = json.loads(result.stdout)
            if result.returncode or not value.get('ok'):
                raise AssertionError((name, result.returncode, value, result.stderr.decode(errors='replace')))
            calls.append(name)
            return value
        inspected = cli('quest_inspect_blueprint', {'input': source.name})
        assert inspected['sha256'] == digest
        patch = {'schema': 1, 'operations': [
            {'op': 'update', 'collection': 'objectives', 'key': {'index': 30}, 'values': {'text': 'Smoke-test objective'}},
            {'op': 'update', 'collection': 'rewards', 'key': {'stage': 100}, 'values': {'caps': 125}}]}
        arguments = {'input': source.name, 'expected_sha256': digest, 'patch': patch}
        preview = cli('quest_preview_patch', arguments)
        applied = cli('quest_apply_patch', {**arguments, 'out': 'cli-revision.json'})
        def request(identifier, method, params):
            return {'jsonrpc': '2.0', 'id': identifier, 'method': method, 'params': params}
        requests = [request(1, 'initialize', {'protocolVersion': '2025-03-26', 'capabilities': {}, 'clientInfo': {'name': 'Smoke', 'version': '1'}}),
                    {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                    request(2, 'tools/list', {}),
                    request(3, 'tools/call', {'name': 'quest_inspect_blueprint', 'arguments': {'input': source.name}}),
                    request(4, 'tools/call', {'name': 'quest_preview_patch', 'arguments': arguments}),
                    request(5, 'tools/call', {'name': 'quest_apply_patch', 'arguments': {**arguments, 'out': 'mcp-revision.json'}})]
        wire = ('\n'.join(json.dumps(value) for value in requests) + '\n').encode('utf-8')
        result = subprocess.run([*base, 'mcp'], input=wire, capture_output=True, timeout=60)
        (output / 'mcp.stdout.jsonl').write_bytes(result.stdout)
        (output / 'mcp.stderr.txt').write_bytes(result.stderr)
        assert result.returncode == 0, (result.returncode, result.stderr)
        responses = [json.loads(line) for line in result.stdout.splitlines()]
        assert [response['id'] for response in responses] == [1, 2, 3, 4, 5]
        assert all('result' in response for response in responses)
        assert responses[0]['result']['protocolVersion'] == '2025-03-26'
        assert all(not response['result'].get('isError') for response in responses[2:])
        mcp_preview = json.loads(responses[3]['result']['content'][0]['text'])
        assert mcp_preview['changes'] == preview['changes'] == applied['changes']
        assert len(preview['changes']) == 2
        assert (project / 'cli-revision.json').read_bytes() == (project / 'mcp-revision.json').read_bytes()
        assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
        summary = {'ok': True, 'cli_calls': calls, 'mcp_response_count': len(responses),
                   'tool_count': len(responses[1]['result']['tools']), 'semantic_change_count': 2,
                   'cli_mcp_revisions_identical': True, 'source_preserved': True,
                   'live_assets_changed': False, 'gameplay_verified': False}
        (output / 'smoke-summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(summary))


if __name__ == '__main__':
    main(sys.argv[1])
