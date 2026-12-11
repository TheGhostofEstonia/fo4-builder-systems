"""Commit validated native products while preserving later author edits.

The coordinator owns queue.lock. Native generation never writes live Data, and
publication never changes the user's enabled plugins or launches an application.
"""
import hashlib
import json
from contextlib import ExitStack
from pathlib import Path

from . import GAME
from .build_incremental import read_json, save
from .build_native_worker import plain_path, relative_name, sha256, ReadGuard
from .build_native_queue import project, source_inputs
from .session import require_closed
from installation import transact
import production_build as fap


def encoded(value):
    return (json.dumps(value, indent=2, allow_nan=False) + '\n').encode()


def identity_signature(identity):
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def input_asset(name, plugin):
    relative = relative_name(name)
    if relative.as_posix().casefold() == plugin.casefold():
        return relative
    kind, suffix = relative.parts[0].casefold(), relative.suffix.casefold()
    if not ((kind == 'meshes' and suffix == '.nif') or
            (kind == 'materials' and suffix in ('.bgsm', '.bgem')) or
            (kind == 'textures' and suffix == '.dds')):
        raise ValueError('Native publication does not own this input asset: ' + name)
    return relative


def product_name(entry, plugin):
    relative = relative_name(entry['path'])
    name = relative.as_posix().casefold()
    role = entry['role']
    expected = {'plugin': plugin, 'shared_geometry': Path(plugin).stem + ' - Geometry.csg',
                'combined_index': Path(plugin).stem + '.cdx'}
    valid = role in expected and name == expected[role].casefold()
    if role == 'precombined_mesh':
        valid = name.startswith('meshes/precombined/' + plugin.casefold() + '/') and relative.suffix.casefold() == '.nif'
    elif role == 'visibility':
        valid = name.startswith('vis/' + plugin.casefold() + '/') and relative.suffix.casefold() == '.uvd'
    if not valid:
        raise ValueError('Native product is outside its plugin namespace: ' + entry['path'])
    return relative


def publish_locked(request_path, validation):
    """Called by the coordinator with this project's queue.lock held.

    validation is the result of the trusted canonical native validator, never
    project-supplied JSON. The public publish() wrapper computes it itself.
    """
    require_closed()
    request_path = plain_path(request_path)
    request = read_json(request_path)
    path, config, source, workspace = project(request['project'])
    if request_path != workspace / 'jobs' / request['signature'] / 'request.json':
        raise ValueError('Native publication request escaped its owning queue')
    identity = {'project_sha256': request['project_sha256'], 'files': request['files'],
                'placement': request['placements']}
    if identity_signature(identity) != request['signature']:
        raise ValueError('Immutable request identity changed')
    latest = read_json(workspace / 'latest.json')
    if latest.get('signature') != request['signature'] or plain_path(latest['job']) != request_path:
        raise ValueError('A newer export superseded this native build')
    if sha256(path) != request['project_sha256'] or config != request['config']:
        raise ValueError('Build project changed during native generation')
    current = {p.relative_to(source).as_posix(): p for p in source_inputs(config, source)}
    if current.keys() != request['files'].keys():
        raise ValueError('Authoring input inventory changed during native generation')
    for name, expected in request['files'].items():
        input_asset(name, config['plugin'])
        with ReadGuard(current[name]):
            if sha256(current[name]) != expected:
                raise ValueError('Authoring input changed during native generation: ' + name)
    host = plain_path(validation['host'])
    if (validation.get('schema') != 1 or validation.get('state') != 'native_products_verified' or
            validation.get('native_build_complete') is not True or
            validation.get('request_signature') != request['signature'] or
            host == plain_path(GAME) or host.is_relative_to(plain_path(GAME))):
        raise ValueError('A complete matching isolated native product validation is required')
    snapshot = plain_path(request['source_root'])
    if snapshot != request_path.parent / 'source' / 'Data':
        raise ValueError('Unexpected immutable source snapshot')
    incoming, roles = {}, set()
    for entry in validation['files']:
        relative = product_name(entry, config['plugin'])
        key = relative.as_posix()
        if key.casefold() in {name.casefold() for name in incoming}:
            raise ValueError('Duplicate native product path')
        asset = plain_path(entry['source'])
        if not asset.is_relative_to(host):
            raise ValueError('Native product escaped its validated worker')
        with ReadGuard(asset):
            if asset.stat().st_size != entry['size'] or sha256(asset) != entry['sha256']:
                raise ValueError('Validated native product changed: ' + key)
            incoming[key] = asset.read_bytes()
        roles.add(entry['role'])
    if not {'plugin', 'precombined_mesh', 'shared_geometry', 'combined_index', 'visibility'} <= roles:
        raise ValueError('Native deliverables are incomplete')
    native_names = {name.casefold() for name in incoming}
    for name, expected in request['files'].items():
        if name.casefold() == config['plugin'].casefold():
            continue
        if name.casefold() in native_names:
            raise ValueError('Source input cannot replace a validated native product: ' + name)
        asset = plain_path(snapshot / relative_name(name))
        with ReadGuard(asset):
            if sha256(asset) != expected:
                raise ValueError('Immutable input asset changed before publication: ' + name)
            incoming[name] = asset.read_bytes()
    registry_path = workspace / 'published.json'
    previous = read_json(registry_path) if registry_path.exists() else {}
    if previous and plain_path(previous['project']) != path:
        raise ValueError('Another build project owns the publication registry')
    owned = previous.get('files', {})
    owned_folded = {name.casefold(): digest for name, digest in owned.items()}
    originals = {name.casefold(): digest for name, digest in request['files'].items()}
    changes, delivered = {}, {}
    for name, raw in incoming.items():
        target = plain_path(GAME / 'Data' / relative_name(name))
        desired = hashlib.sha256(raw).hexdigest()
        existing = sha256(target) if target.exists() else None
        allowed = {None, desired, owned_folded.get(name.casefold()), originals.get(name.casefold())}
        if existing not in allowed:
            raise ValueError('Refusing to replace an unowned or edited game asset: ' + str(target))
        if existing != desired:
            changes[target] = raw
        delivered[name] = desired
    plugin_name = next(name for name in incoming if name.casefold() == config['plugin'].casefold())
    plugin_raw = incoming[plugin_name]
    plugin_hash = hashlib.sha256(plugin_raw).hexdigest()
    author_plugin = plain_path(source / config['plugin'])
    if sha256(author_plugin) != plugin_hash:
        changes[author_plugin] = plugin_raw
    updated_config = dict(config, plugin_sha256=plugin_hash)
    project_raw = encoded(updated_config)
    changes[path] = project_raw
    post_files = dict(request['files'])
    source_plugin_name = next(name for name in post_files if name.casefold() == config['plugin'].casefold())
    post_files[source_plugin_name] = plugin_hash
    post_identity = {'project_sha256': hashlib.sha256(project_raw).hexdigest(),
                     'files': post_files, 'placement': request['placements']}
    validation_path = host / 'publication-validation.json'
    validation_raw = encoded(validation)
    if validation_path.exists() and validation_path.read_bytes() != validation_raw:
        raise ValueError('A different validation already owns this publication')
    if not validation_path.exists():
        with validation_path.open('xb') as stream:
            stream.write(validation_raw)
    registry = {'schema': 1, 'project': str(path), 'request': str(request_path),
        'request_sha256': sha256(request_path), 'signature': request['signature'],
        'post_identity': post_identity, 'post_signature': identity_signature(post_identity),
        'validation': {'path': str(validation_path), 'sha256': sha256(validation_path)},
        'files': dict(owned, **delivered), 'delivered_files': delivered,
        'native_build_complete': True, 'runtime_verified': False, 'published': True}
    changes[registry_path] = encoded(registry)
    # Blender replaces its NIF before it takes queue.lock. Deny replacement of
    # source assets throughout the commit, not just while hashing them. The
    # plugin is intentionally updated under the closed-editor ownership policy.
    with ExitStack() as guards:
        for name, asset in current.items():
            if asset != author_plugin:
                guards.enter_context(ReadGuard(asset))
        if sha256(path) != request['project_sha256'] or any(
                sha256(current[name]) != expected for name, expected in request['files'].items()):
            raise ValueError('Authoring inputs changed while preparing publication')
        require_closed()
        transaction = transact(changes, history=workspace / 'publish-history',
                               label='Publish validated native precombine and PreVis')
    return {'state': 'published', 'published': True, 'native_build_complete': True,
            'runtime_verified': False, 'registry': str(registry_path),
            'transaction': transaction['receipt'], 'post_identity': post_identity,
            'post_signature': registry['post_signature'], 'files': delivered}


def publish(request_path, plan_path, admission_path, **validation_options):
    """Explicit operator entry; automatic callers use the trusted coordinator."""
    from .native_product_validation import validate_completed
    request = read_json(plain_path(request_path))
    _, _, _, workspace = project(request['project'])
    validation = validate_completed(plan_path, admission_path, **validation_options)
    with fap.lock(workspace / 'queue.lock'):
        return publish_locked(request_path, validation)
