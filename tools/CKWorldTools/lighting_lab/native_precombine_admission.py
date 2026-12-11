"""Verify one completed owned native pilot; never launches CK or publishes files."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import struct
import subprocess
import sys
import uuid

from .generated_merge import GAME, leaves, masters, merge_owned_generated, parse, subs
from . import native_shared_geometry as shared


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def inside(root, name):
    relative = PurePosixPath(name)
    if relative.is_absolute() or '..' in relative.parts or '\\' in name or ':' in name:
        raise ValueError('Invalid native product inventory path')
    candidate = root.joinpath(*relative.parts)
    for path in (candidate, *candidate.parents):
        if path == root:
            break
        if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
            raise ValueError('Native product cannot be a link/junction')
    if not candidate.resolve().is_relative_to(root):
        raise ValueError('Native product escaped the owned host')
    return candidate


def validate(plan_path, *, require_nif_decode=False):
    plan_path = Path(plan_path).resolve()
    plan = read(plan_path)
    host = Path(plan['host']).resolve()
    if host == GAME or host.is_relative_to(GAME) or plan_path != host / 'worker-plan.json':
        raise ValueError('Expected an isolated prepared worker host')
    process_path = host / 'native-precombine-process.json'
    inventory_path = host / 'native-precombine-inventory.json'
    process, inventory = read(process_path), read(inventory_path)
    identity = {'recipe': plan['recipe_sha256'], 'files': plan['copied_inputs'] + plan['archives'],
                'tools': plan['preparation_tools'], 'command': plan['command'],
                'master_order': plan['declared_master_dependency_order']}
    if hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest() != plan['content_identity']:
        raise ValueError('Prepared worker identity changed')
    if (process.get('state') != 'exited' or process.get('exit_code') != 0 or
            process.get('remaining_processes') != 0):
        raise ValueError('Native process did not finish normally with an empty owned process job')
    if (process != inventory['process'] or process['command'] != plan['command'] or
            process.get('request_signature') != plan.get('request_signature') or
            inventory.get('request_signature') != plan.get('request_signature') or
            Path(inventory['host']).resolve() != host):
        raise ValueError('Process/inventory/request identity mismatch')
    if inventory['changed_inputs']:
        raise ValueError('CK changed a staged input; retain evidence for review')
    for entry in plan['copied_inputs']:
        if entry['destination'].lower() == 'creationkit.exe':
            expected = plan['profile']['derived_sha256']
        else:
            expected = entry['sha256']
        if sha256(inside(host, entry['destination'].replace('\\', '/'))) != expected:
            raise ValueError('Copied input changed after native execution: ' + entry['destination'])
    products = {}
    for entry in inventory['generated_files']:
        name = entry['path']
        if not name.startswith('Data/') or name.casefold() in products:
            raise ValueError('Invalid/duplicate generated Data inventory entry')
        path = inside(host, name)
        if path.stat().st_size != entry['size'] or sha256(path) != entry['sha256']:
            raise ValueError('Generated product changed: ' + name)
        products[name.casefold()] = path
    plugin = plan['command'][1].split(':', 1)[1]
    if Path(plugin).name != plugin or plan['command'][1:] != ['-GeneratePreCombined:' + plugin, 'clean', 'all', '1', '1']:
        raise ValueError('Unexpected native command')
    source = host / 'Data' / plugin
    native = host / 'Data' / 'CombinedObjects.esp'
    if 'data/combinedobjects.esp' not in products:
        raise ValueError('Native CombinedObjects.esp was not freshly produced')
    source_nodes = parse(source.read_bytes())
    cells = [node.form_id for node in leaves(source_nodes) if node.sig == b'CELL']
    # Preserve original source bytes and reject foreign generated fields before
    # output linkage inspection. The separate merge directory is not published.
    output = host / 'merged-precombine' / plugin
    audit_copy = host / 'merge-audit' / uuid.uuid4().hex / plugin if output.exists() else output
    merged = merge_owned_generated(source, native, 'precombine', audit_copy, cells)
    if output != audit_copy:
        if sha256(output) != merged['output_sha256']:
            raise ValueError('Existing merged source differs from independently recomputed audit copy')
        merged['audit_copy'] = str(audit_copy)
        merged['output'] = str(output)
    merged_nodes = parse(output.read_bytes())
    from .build_native_dates import combined_reference_dates
    reference_dates = combined_reference_dates(merged_nodes)
    expected_nifs = []
    for cell in (node for node in leaves(merged_nodes) if node.sig == b'CELL'):
        fields = dict(subs(cell.payload()))
        mesh_count = struct.unpack_from('<I', fields[b'XCRI'])[0]
        keys = struct.unpack_from('<' + 'I' * mesh_count, fields[b'XCRI'], 8)
        for key in keys:
            name = f'Data/Meshes/PreCombined/{plugin}/{cell.form_id & 0xffffff:08X}_{key:08X}_OC.nif'
            path = products.get(name.casefold())
            if path is None or not path.stat().st_size:
                raise ValueError('XCRI mesh key has no matching fresh native NIF: ' + name)
            expected_nifs.append(path)
    psg_name = f'Data/{Path(plugin).stem} - Geometry.psg'
    psg = products.get(psg_name.casefold())
    if psg is None or not psg.stat().st_size:
        raise ValueError('Clean build did not produce nonempty shared geometry PSG')
    nif_report = {'files': [{'path': str(path), 'game': 'FO4',
                           'metadata': shared.shared_metadata(path.read_bytes())}
                          for path in expected_nifs]}
    if require_nif_decode:
        raise ValueError('Full shared geometry decoding requires the later CSG phase')
    return {'schema': 1, 'state': 'precombine_metadata_and_key_links_verified',
            'request_signature': plan.get('request_signature'), 'host': str(host),
            'process_receipt_sha256': sha256(process_path), 'inventory_sha256': sha256(inventory_path),
            'merge': merged, 'native_nifs': nif_report, 'psg': {'path': str(psg), 'sha256': sha256(psg)},
            'independent_nif_decode_pending': not require_nif_decode,
            'xcri_mesh_key_files': [{'path': str(p), 'sha256': sha256(p)} for p in expected_nifs],
            'source_master_order': masters(source_nodes[0]), 'reference_dates': reference_dates,
            'remaining': ['Compress PSG and validate CSG', 'Build and validate CDX',
                          'Generate PreVis against the merged same-name source copy',
                          'Merge VISI/RVIS/XPRI and validate owned nonempty UVD',
                          'Native reload and in-game verification'],
            'native_build_complete': False, 'installed': False}
