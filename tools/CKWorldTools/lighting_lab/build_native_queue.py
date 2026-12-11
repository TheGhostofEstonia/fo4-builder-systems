"""Immutable successful-export jobs bound to real owned plugin placements.

Enqueue never fabricates native outputs or publishes Data. The native runner
consumes these snapshots only after its separate worker contract is accepted.
"""
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import time

from . import GAME
from .build_incremental import read_json, save
from .build_native_worker import plain_path, relative_name, tree, sha256, ReadGuard, plugin_header
from .build_native_dates import reference_date
from game_test.plugin_records import records
import production_build as fap


def local_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-fA-F]{6,8}', value):
        raise ValueError('Placement identities require 6..8 hexadecimal local FormIDs')
    result = int(value, 16)
    if not 0 < result <= 0xffffff:
        raise ValueError('Placement identity is not a full-plugin local FormID')
    return result


def project(path):
    path = plain_path(path)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError('Native export project exceeds 1 MiB')
    value = read_json(path)
    required = {'schema', 'kind', 'game', 'source_root', 'plugin', 'plugin_sha256', 'exports', 'workspace'}
    if not isinstance(value, dict) or set(value) - required - {'worker_recipe', 'assets'} or required - set(value):
        raise ValueError('Incomplete or unsupported native export project fields')
    if value['schema'] != 1 or value['kind'] != 'native_previs_export':
        raise ValueError('Expected schema 1 native_previs_export project')
    if plain_path(value['game']) != plain_path(GAME):
        raise ValueError('Native project belongs to a different game/backend installation')
    source = plain_path(path.parent / value['source_root'])
    workspace = plain_path(path.parent / value['workspace'])
    if workspace == source or workspace.is_relative_to(source) or source.is_relative_to(workspace):
        raise ValueError('Native queue and source tree must be separate')
    if workspace == plain_path(GAME) or workspace.is_relative_to(plain_path(GAME)):
        raise ValueError('Native queue must be outside the live game installation')
    if (source == plain_path(GAME / 'Data') or source.is_relative_to(plain_path(GAME / 'Data'))) and 'assets' not in value:
        raise ValueError('Live Data requires an explicit owned asset inventory; never snapshot the whole installation')
    name = value['plugin']
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,47}\.(esp|esm)', name, re.I):
        raise ValueError('Native pilot requires a simple full-plugin filename')
    if not re.fullmatch('[0-9a-fA-F]{64}', value['plugin_sha256']):
        raise ValueError('Owning plugin requires an explicitly reviewed SHA256')
    if 'assets' in value:
        assets = value['assets']
        if not isinstance(assets, list) or not 1 <= len(assets) <= 10000:
            raise ValueError('Explicit asset inventory needs 1..10000 relative files')
        keys = set()
        for item in assets:
            relative = relative_name(item)
            key = relative.as_posix().casefold()
            if key in keys:
                raise ValueError('Duplicate explicit asset path')
            keys.add(key)
            kind = relative.parts[0].casefold()
            suffix = relative.suffix.casefold()
            if key != name.casefold() and not (
                (kind == 'meshes' and suffix == '.nif') or
                (kind == 'materials' and suffix in ('.bgsm', '.bgem')) or
                (kind == 'textures' and suffix == '.dds')):
                raise ValueError('Explicit assets allow only the owned plugin and NIF/material/DDS inputs')
        required_assets = {name.casefold()} | {relative_name(model).as_posix().casefold() for model in value['exports']}
        if not required_assets <= keys:
            raise ValueError('Explicit assets must include the owning plugin and every bound exported NIF')
    if not isinstance(value['exports'], dict) or not 1 <= len(value['exports']) <= 256:
        raise ValueError('Native pilot requires 1..256 explicit export bindings')
    names = set()
    for model, binding in value['exports'].items():
        relative = relative_name(model)
        key = relative.as_posix().casefold()
        if relative.parts[0].casefold() != 'meshes' or relative.suffix.lower() != '.nif' or key in names:
            raise ValueError('Export bindings require unique Data-relative Meshes/...NIF paths')
        names.add(key)
        if not isinstance(binding, dict) or set(binding) != {'cells', 'references'}:
            raise ValueError('Export binding needs exact cells and references')
        for field, limit in (('cells', 64), ('references', 1024)):
            values = binding[field]
            if not isinstance(values, list) or not 1 <= len(values) <= limit:
                raise ValueError('Placement binding is empty or exceeds the pilot bound')
            identities = list(map(local_id, values))
            if len(identities) != len(set(identities)):
                raise ValueError('Duplicate placement identity')
    return path, value, source, workspace


def source_inputs(config, source):
    """Explicit live-Data inventory or the already bounded isolated pilot tree."""
    if 'assets' in config:
        files = [plain_path(source/relative_name(name)) for name in config['assets']]
        if any(not path.is_file() for path in files):
            raise ValueError('Declared source asset is missing')
        return sorted(files)
    return tree(source)


def placements(plugin, model, binding):
    master_names = plugin_header(plugin)
    own_index = len(master_names)
    rows = list(records(plugin))
    owned = {r.form_id & 0xffffff: r for r in rows if r.signature != b'TES4' and r.form_id >> 24 == own_index}
    if len(owned) != len(rows) - 1:
        raise ValueError('Pilot plugin must contain only unique new owned records')
    cells = set(map(local_id, binding['cells']))
    wanted_model = relative_name(model).as_posix().casefold()
    result = []
    for identity in cells:
        cell = owned.get(identity)
        if cell is None or cell.signature != b'CELL' or cell.flags & 0x20:
            raise ValueError('Bound CELL is absent, deleted, or not owned by this plugin')
    for identity in map(local_id, binding['references']):
        ref = owned.get(identity)
        if ref is None or ref.signature != b'REFR' or ref.flags & (0x20 | 0x800):
            raise ValueError('Bound REFR is absent, deleted, disabled or unowned')
        reference_date(ref.tail, ref.form_id)
        fields = dict(ref.subs())
        if any(key in fields for key in (b'VMAD', b'XESP')):
            raise ValueError('Native pilot requires an un-scripted reference without an enable parent')
        parent = next((int.from_bytes(bytes.fromhex(label), 'little') for label, kind in reversed(ref.groups) if kind == 6), None)
        if parent is None or parent >> 24 != own_index or parent & 0xffffff not in cells:
            raise ValueError('Bound REFR does not belong to its declared owned CELL group')
        if len(fields.get(b'NAME', b'')) != 4:
            raise ValueError('Reference has no valid base form')
        base_id, = struct.unpack('<I', fields[b'NAME'])
        base = owned.get(base_id & 0xffffff) if base_id >> 24 == own_index else None
        if base is None or base.signature != b'STAT' or base.flags & 0x20:
            raise ValueError('Native pilot reference requires an owned static base')
        raw_model = dict(base.subs()).get(b'MODL', b'')
        if not raw_model.endswith(b'\0'):
            raise ValueError('Static base has no terminated model path')
        actual_model = raw_model[:-1].decode('ascii').replace('\\', '/')
        if not actual_model.casefold().startswith('meshes/'):
            actual_model = 'Meshes/' + actual_model
        if relative_name(actual_model).as_posix().casefold() != wanted_model:
            raise ValueError('Bound reference uses a different NIF')
        result.append({'cell': f'{parent & 0xffffff:08X}', 'reference': f'{identity:08X}',
                       'static': f'{base_id & 0xffffff:08X}', 'model': model})
    if {local_id(item['cell']) for item in result} != cells:
        raise ValueError('Every declared cell must contain a bound exported-mesh reference')
    return result


def _snapshot(project_path, nif_path):
    path, config, source, workspace = project(project_path)
    nif = plain_path(nif_path)
    if not nif.is_relative_to(source):
        return {'state': 'unplaced', 'job': None, 'status': None,
                'message': 'Export is outside this native-build project source tree.'}
    relative = nif.relative_to(source).as_posix()
    selected = next(((name, data) for name, data in config['exports'].items()
        if relative_name(name).as_posix().casefold() == relative.casefold()), None)
    if selected is None:
        return {'state': 'unplaced', 'job': None, 'status': None,
                'message': 'Export has no explicit owning plugin/CELL/REFR binding.'}
    if not nif.is_file():
        raise ValueError('Successful exported NIF is missing')
    plugin = plain_path(source / config['plugin'])
    with ReadGuard(plugin):
        if sha256(plugin) != config['plugin_sha256'].lower():
            raise ValueError('Owning plugin changed; review its placement binding and hash')
        bound = placements(plugin, *selected)
    inputs = source_inputs(config, source)
    if len(inputs) > 10000 or sum(p.stat().st_size for p in inputs) > 1024**3:
        raise ValueError('Single-fixture native queue exceeds 10000 files/1 GiB; use an explicitly larger accepted project')
    inventory = {}
    for file in inputs:
        with ReadGuard(file):
            inventory[file.relative_to(source).as_posix()] = sha256(file)
    canonical = {name.casefold(): name for name in inventory}
    if inventory.get(canonical.get(config['plugin'].casefold())) != config['plugin_sha256'].lower():
        raise ValueError('Owning plugin changed during export validation')
    relative = canonical[relative.casefold()]
    project_sha = sha256(path)
    identity = {'project_sha256': project_sha, 'files': inventory, 'placement': bound}
    signature = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    folder = workspace / 'jobs' / signature
    request = folder / 'request.json'
    status = folder / 'status.json'
    with fap.lock(workspace / 'queue.lock'):
        from .build_native_reuse import published_alias
        reused = published_alias(path, workspace, identity)
        if reused is not None:
            return reused
        if folder.exists():
            previous = read_json(request)
            if previous.get('signature') != signature or previous.get('files') != inventory:
                raise ValueError('Existing queue job identity changed')
            for name, expected in inventory.items():
                if sha256(folder / 'source/Data' / relative_name(name)) != expected:
                    raise ValueError('Existing immutable queue snapshot changed')
            value = read_json(status)
            if value['state'] in ('error', 'superseded'):
                # A successful re-export is an explicit retry. Keep the prior
                # failure/status and immutable native attempts for diagnosis.
                history = folder/'status-history'
                history.mkdir(exist_ok=True)
                with (history/(str(time.time_ns())+'.json')).open('x', encoding='utf-8') as stream:
                    json.dump(value, stream, indent=2)
                    stream.write('\n')
                value = {'schema': 1, 'signature': signature, 'state': 'queued',
                    'message': 'Unchanged export queued for a fresh native attempt; prior evidence retained.',
                    'native_build_complete': False, 'published': False}
                save(status, value)
            # Re-exporting older identical bytes makes that snapshot current again.
            save(workspace / 'latest.json', {'project': str(path), 'signature': signature,
                'job': str(request), 'status': str(status)})
            # Public add-on states are stable even while the native runner gains
            # phases. A terminal status alone is not a validated reusable build.
            public_state = value['state'] if value['state'] in ('queued', 'pending', 'error') else 'pending'
            return {'state': public_state, 'internal_state': value['state'], 'job': str(request),
                    'status': str(status), 'duplicate': True, 'message': value['message']}
        folder.mkdir(parents=True)
        try:
            for name, expected in inventory.items():
                original = source / relative_name(name)
                target = folder / 'source/Data' / relative_name(name)
                target.parent.mkdir(parents=True, exist_ok=True)
                with ReadGuard(original):
                    if sha256(original) != expected:
                        raise ValueError('Source changed while snapshotting the successful export')
                    shutil.copyfile(original, target)
                    if sha256(target) != expected:
                        raise ValueError('Queue snapshot copy mismatch')
            if sha256(path) != project_sha or {p.relative_to(source).as_posix() for p in source_inputs(config, source)} != set(inventory):
                raise ValueError('Project or source inventory changed while queueing')
            value = {'schema': 1, 'signature': signature, 'project': str(path), 'project_sha256': project_sha,
                'created_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'config': config,
                'source_root': str(folder / 'source/Data'), 'files': inventory, 'placements': bound,
                'export': relative, 'export_sha256': inventory[relative], 'native_build_complete': False}
            save(request, value)
            message = 'Export snapshotted and queued; native worker acceptance is pending.'
            save(status, {'schema': 1, 'signature': signature, 'state': 'queued', 'message': message,
                          'native_build_complete': False, 'published': False})
            save(workspace / 'latest.json', {'project': str(path), 'signature': signature, 'job': str(request), 'status': str(status)})
        except BaseException as error:
            save(status, {'schema': 1, 'signature': signature, 'state': 'error', 'message': str(error),
                          'native_build_complete': False, 'published': False})
            raise
    return {'state': 'queued', 'job': str(request), 'status': str(status), 'duplicate': False, 'message': message}


def enqueue(project_path, nif_path):
    result = _snapshot(project_path, nif_path)
    if result['job'] is None or result['state'] == 'reused':
        return result
    # Snapshot's queue lock is already released before a child can acquire it.
    # Reimport the small pure-Python dispatcher in long-running Blender sessions.
    import importlib
    from . import build_native_coordinator
    dispatcher = importlib.reload(build_native_coordinator)
    try:
        result['dispatch'] = dispatcher.start_if_enabled(project_path)
        if result['dispatch']['state'] == 'started':
            result['message'] = 'Export snapshotted; the owned native worker has started.'
    except Exception as error:
        result.update(state='error', message='Export is safely queued, but the native worker could not start: '+str(error),
                      dispatch={'state': 'error', 'message': str(error)})
    return result
