"""Read-only native asset closure check in a separate Python process.

Never loads a second PyNifly version into Blender. The supplied inspector is an
explicitly pinned native-reader owner, not an arbitrary project command string.
"""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from .build_incremental import read_json, save
from .build_native_worker import plain_path, relative_name, sha256, ReadGuard


def inspect_request(request_path, inspector_path, inspector_sha256, *, output=None):
    request_path, inspector_path = plain_path(request_path), plain_path(inspector_path)
    request = read_json(request_path)
    source = plain_path(request['source_root'])
    if source != request_path.parent/'source/Data' or request_path.parent.name != request['signature']:
        raise ValueError('Expected an immutable native queue snapshot')
    identity = {'project_sha256': request['project_sha256'], 'files': request['files'], 'placement': request['placements']}
    if hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest() != request['signature']:
        raise ValueError('Request identity changed')
    files = {relative_name(name).as_posix().casefold(): (relative_name(name), digest)
             for name, digest in request['files'].items()}
    if len(files) != len(request['files']) or len(files) > 10000:
        raise ValueError('Duplicate or excessive request assets')
    models = [source/name for name, _ in files.values() if name.suffix.casefold() == '.nif']
    if not models:
        raise ValueError('No source NIF to inspect')
    with ExitStack() as guards:
        guards.enter_context(ReadGuard(inspector_path))
        if sha256(inspector_path) != inspector_sha256:
            raise ValueError('Native dependency inspector changed')
        for name, digest in files.values():
            path = plain_path(source/name)
            guards.enter_context(ReadGuard(path))
            if sha256(path) != digest:
                raise ValueError('Immutable request asset changed: '+str(name))
        # Revalidate old immutable jobs as well as newly enqueued exports.
        from .build_native_queue import placements
        binding = next(((name, value) for name, value in request['config']['exports'].items()
            if relative_name(name).as_posix().casefold() == request['export'].casefold()), None)
        if binding is None or placements(source/request['config']['plugin'], *binding) != request['placements']:
            raise ValueError('Immutable source placement binding changed')
        command = [sys.executable, '-I', str(inspector_path), '--data', str(source), *map(str, models)]
        result = subprocess.run(command, capture_output=True, text=True, timeout=60,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode:
            raise ValueError('Native source readback failed: '+(result.stdout+result.stderr)[-8192:])
        if len(result.stdout) > 4*1024*1024:
            raise ValueError('Native dependency report exceeds 4 MiB')
        inspected = json.loads(result.stdout)
        inspected_models = {}
        for item in inspected.get('files', []):
            key = relative_name(item['path']).as_posix().casefold()
            if key in inspected_models or item.get('game') != 'FO4':
                raise ValueError('Native reader returned duplicate or non-FO4 models')
            inspected_models[key] = item['sha256']
        expected_models = {name: digest for name, (path, digest) in files.items() if path.suffix.casefold() == '.nif'}
        if inspected_models != expected_models:
            raise ValueError('Native reader did not cover every declared source NIF exactly')
        provenance = inspected.get('tool_files')
        if not isinstance(provenance, dict) or not provenance:
            raise ValueError('Native inspector did not retain decoder provenance')
        for tool, digest in provenance.items():
            if sha256(plain_path(tool)) != digest:
                raise ValueError('Native decoder changed during inspection: '+tool)
        if inspected.get('closure_complete') is not True or inspected.get('unresolved_dependencies'):
            raise ValueError('Source native asset closure is unresolved: '+str(inspected.get('unresolved_dependencies'))[:8192])
        for dependency in inspected['asset_dependencies']:
            name = relative_name(dependency['path'])
            declared = files.get(name.as_posix().casefold())
            if declared is None or declared[1] != dependency['sha256']:
                raise ValueError('Native dependency is absent from the immutable inventory: '+str(name))
            if (source/declared[0]).stat().st_size != dependency['size']:
                raise ValueError('Dependency byte count differs')
    receipt = {'schema': 1, 'state': 'source_native_dependencies_verified',
        'request': str(request_path), 'request_signature': request['signature'],
        'inspector': str(inspector_path), 'inspector_sha256': inspector_sha256,
        'python': sys.executable, 'python_sha256': sha256(sys.executable),
        'inspection': inspected, 'native_build_complete': False, 'published': False}
    if output is not None:
        save(output, receipt)
    return receipt
