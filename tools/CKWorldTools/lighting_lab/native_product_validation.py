"""Validate exact CK137 owned cube products; never launch or publish anything.

This is a bounded native-build gate, not a general worldspace/Umbra validator.
Native consumer passes and independently decoded geometry are retained apart
from the later in-game appearance and collision-contact acceptance.
"""
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import struct
import sys
import uuid

from . import generated_merge as gm
from . import build_native_dates as dates
from . import native_shared_geometry as shared

DEFAULT_HAVOK = (Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/'
                 'addons/io_scene_nifly/pyn/bhk_autounpack.py')


def validate_precombine(plan_path):
    """Admit only next isolated native consumers; full CSG/PreVis readback follows."""
    from .native_precombine_admission import validate
    return validate(plan_path, require_nif_decode=False)


def sha256(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def inside(root, relative):
    relative = Path(relative)
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('Native product path must be relative')
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('Native product resolves outside its owned root')
    return path


def read_json(path):
    path = Path(path)
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError('Unexpectedly large native build receipt')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def verify(path, identity):
    if (not path.is_file() or path.stat().st_size != identity['size'] or
            sha256(path) != identity['sha256']):
        raise ValueError('Native product/input identity changed: ' + str(path))


def verify_process(process):
    if (process.get('state') != 'exited' or process.get('exit_code') != 0 or
            process.get('remaining_processes') != 0):
        raise ValueError('Native process did not exit successfully with zero descendants')


def uvd_contract(raw, expected_id, expected_bounds):
    # Exact CK137 1418E0850 (version) and 1418E0340 (serialized size).
    if len(raw) < 0xc0 or len(raw) > 64 * 1024 * 1024:
        raise ValueError('UVD is empty/truncated or exceeds the cube limit')
    magic, _, size = struct.unpack_from('<III', raw)
    if magic != 0xd6000012 or size != len(raw) or len(raw) % 16:
        raise ValueError('UVD Tome version/serialized size/alignment mismatch')
    count, bounds_offset, groups_offset, starts_offset, ids_offset = struct.unpack_from('<5I', raw, 0x40)
    # CK137 1418E020F..023C and 1418E0940: direct IDs when group/start tables absent.
    if count != 1 or groups_offset or starts_offset:
        raise ValueError('Only the proven single direct-ID cube Tome is supported')
    def region(offset, size):
        if offset < 0xc0 or offset + size > len(raw) or offset % 4:
            raise ValueError('UVD object table exceeds its serialized bounds')
        return raw[offset:offset + size]
    actual_id = struct.unpack('<I', region(ids_offset, 4))[0]
    bounds = struct.unpack('<6f', region(bounds_offset, 24))
    if actual_id != expected_id:
        raise ValueError('UVD object ID does not address the combined mesh index')
    if (not all(math.isfinite(value) for value in bounds) or
            any(bounds[i] > bounds[i + 3] for i in range(3)) or
            any(abs(a - b) > 0.05 for a, b in zip(bounds, expected_bounds))):
        raise ValueError('UVD object bounds differ from the combined cube geometry')
    return {'version': 18, 'serialized_bytes': size, 'object_count': count,
            'object_ids': [f'{actual_id:08X}'], 'object_bounds': list(bounds),
            'scope': 'CK137 Tome header/direct-object table; not an Umbra query replay'}


def cdx_contract(raw, cell, key, file_hash):
    if len(raw) < 8 or raw[:4] != b'bcdx':
        raise ValueError('CDX signature/truncation mismatch')
    count = struct.unpack_from('<I', raw, 4)[0]
    if not 1 <= count <= 256 or len(raw) != 8 + count * 16:
        raise ValueError('CDX bounded 16-byte entry table mismatch')
    entries = [struct.unpack_from('<IIQ', raw, 8 + i * 16) for i in range(count)]
    expected = (0x80, cell, (file_hash << 32) | key)
    if entries.count(expected) != 1 or any(entry[1] != cell for entry in entries):
        raise ValueError('CDX does not uniquely link this owned CELL/key/shared file')
    return {'entries': count, 'combined_cell': f'{cell:08X}', 'mesh_key': f'{key:08X}',
            'shared_file_hash': f'{file_hash:08X}',
            'scope': 'bounded CDX table and combined resource identity; native PreVis consumed CDX'}


def collision_contract(nif_path, validator_path):
    blocks, _ = shared.nif_blocks(nif_path.read_bytes())
    systems = [body for name, body in blocks if name == 'bhkPhysicsSystem']
    objects = [body for name, body in blocks if name == 'bhkNPCollisionObject']
    if len(systems) != 1 or len(objects) != 1:
        raise ValueError('Final cube must retain one native collision system/object')
    body = systems[0]
    if len(body) < 4 or struct.unpack_from('<I', body)[0] != len(body) - 4:
        raise ValueError('Collision ByteArray length differs from its NIF block')
    key = '_ckw_native_product_havok_' + sha256(validator_path)[:16]
    if key not in sys.modules:
        spec = importlib.util.spec_from_file_location(key, validator_path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[key] = module
        spec.loader.exec_module(module)
    module = sys.modules[key]
    if not hasattr(module, 'compressed_mesh_contract'):
        raise ValueError('Serializer owner lacks its compressed mesh safety contract')
    return {'payload_sha256': hashlib.sha256(body[4:]).hexdigest(),
            'material_finish': module.material_finish_contract(body[4:]),
            'compressed_mesh': module.compressed_mesh_contract(body[4:]),
            'validator': str(validator_path), 'validator_sha256': sha256(validator_path),
            'collision_contact_runtime_verified': False}


def validate_completed(plan_path, merge_admission_path, *, havok_validator_path=None):
    """Return guarded publisher inputs for one new owned interior static cube.

    files[].path is Data-relative; files[].source is the exact retained staged
    file to publish. No generated incomplete ESP or intermediate PSG is included.
    """
    plan_path, admission_path = Path(plan_path).resolve(), Path(merge_admission_path).resolve()
    from .build_native_previs_patch import checked_previs_geometry_patch
    geometry_patch = checked_previs_geometry_patch(plan_path)
    plan, admission = read_json(plan_path), read_json(admission_path)
    host = Path(plan['host']).resolve()
    data = inside(host, 'Data')
    if host == gm.GAME or host.is_relative_to(gm.GAME):
        raise ValueError('Native validation requires a private host outside the game')
    if plan_path != host / 'worker-plan.json' or admission_path.parent != host:
        raise ValueError('Plan/admission are not in the same owned worker host')
    if (Path(admission['host']).resolve() != host or
            admission['request_signature'] != plan['request_signature']):
        raise ValueError('Precombine admission/request identity mismatch')
    plugin = plan['command'][1].split(':', 1)[1]
    if Path(plugin).name != plugin or not plugin.lower().endswith('.esp'):
        raise ValueError('Expected same-basename owned full ESP')
    admission_sha = sha256(admission_path)
    process_path, inventory_path = host / 'native-precombine-process.json', host / 'native-precombine-inventory.json'
    if (sha256(process_path) != admission['process_receipt_sha256'] or
            sha256(inventory_path) != admission['inventory_sha256']):
        raise ValueError('Precombine process/inventory changed since admission')
    process, inventory = read_json(process_path), read_json(inventory_path)
    verify_process(process)
    if inventory['process'] != process or inventory['changed_inputs']:
        raise ValueError('Precombine inputs/process mismatch')
    original = inside(Path(plan['source_root']).resolve(), plugin)
    if sha256(original) != admission['merge']['source_sha256']:
        raise ValueError('Immutable original source changed since precombine')
    merged = inside(host, Path('merged-precombine') / plugin)
    if (Path(admission['merge']['output']).resolve() != merged or
            sha256(merged) != admission['merge']['output_sha256'] or
            sha256(data / plugin) != admission['merge']['output_sha256']):
        raise ValueError('Private source no longer matches accepted precombine merge')
    phase_receipts, phases, previous = {}, {}, None
    commands = {'compress': ['-CompressPSG:' + plugin], 'cdx': ['-BuildCDX:' + plugin],
                'previs': ['-GeneratePreVisData:' + plugin, 'clean', 'all', '1', '1']}
    for phase in ('compress', 'cdx', 'previs'):
        path = host / 'phases' / phase / 'receipt.json'
        receipt = read_json(path)
        if (receipt.get('schema') != 1 or receipt.get('phase') != phase or
                Path(receipt['host']).resolve() != host or
                receipt['request_signature'] != plan['request_signature'] or
                receipt['merge_sha256'] != admission_sha or
                receipt['merged_plugin_sha256'] != admission['merge']['output_sha256'] or
                receipt['command'] != [str(host / 'CreationKit.exe'), *commands[phase]] or
                receipt['changed_inputs'] or not receipt['command_completed_with_expected_files']):
            raise ValueError('Native phase receipt identity/command mismatch: ' + phase)
        verify_process(receipt['process'])
        expected_image = (geometry_patch['current_executable_sha256']
                          if phase == 'previs' and geometry_patch else plan['profile']['derived_sha256'])
        if receipt.get('executable_sha256', expected_image) != expected_image:
            raise ValueError('Native phase executed an unexpected worker image: ' + phase)
        if phase == 'previs' and geometry_patch:
            if (receipt.get('executable_sha256') != expected_image or
                    receipt.get('geometry_patch') != geometry_patch):
                raise ValueError('PreVis phase does not pin the active geometry repair receipt')
        elif receipt.get('geometry_patch') is not None:
            raise ValueError('Unexpected native geometry repair in another phase')
        if previous is not None and receipt['before'] != previous:
            raise ValueError('Native phase file inventories do not form an unchanged-input chain')
        if any(receipt['after'].get(name) != identity for name, identity in receipt['before'].items()):
            raise ValueError('Native phase changed an existing Data input')
        previous = receipt['after']
        phases[phase] = receipt
        phase_receipts[phase] = {'path': str(path), 'sha256': sha256(path)}
    for name, identity in previous.items():
        verify(inside(data, name), identity)
    # Link the first phase back to the admitted precombine products and all
    # prepared loose inputs. The source ESP has the one intentional transition.
    expected_start = {entry['destination'][5:].casefold(): entry['sha256']
                      for entry in plan['copied_inputs'] if entry['destination'].startswith('Data/')}
    expected_start[plugin.casefold()] = admission['merge']['output_sha256']
    expected_start.update({entry['path'][5:].casefold(): entry['sha256']
                           for entry in inventory['generated_files']})
    actual_start = {name.casefold(): identity['sha256']
                    for name, identity in phases['compress']['before'].items()}
    if expected_start != actual_start:
        raise ValueError('Native phase chain does not begin with the admitted inputs/products')
    # This intentionally remains narrow until exterior/multi-object evidence exists.
    nodes = gm.parse(merged.read_bytes())
    dates.combined_reference_dates(nodes)
    cells = [node for node in gm.leaves(nodes) if node.sig == b'CELL']
    refs = [node for node in gm.leaves(nodes) if node.sig == b'REFR']
    if len(cells) != 1 or len(refs) != 2:
        raise ValueError('Only the proven one-cube plus arrival-marker fixture is supported')
    cell = cells[0]
    fields = gm.field_map(cell)
    xcri = fields[b'XCRI']
    if len(xcri) != 20 or struct.unpack_from('<II', xcri) != (1, 2):
        raise ValueError('Expected one combined mesh and one source reference')
    key = struct.unpack_from('<I', xcri, 8)[0]
    nif_name = f'Meshes/PreCombined/{plugin}/{cell.form_id & 0xffffff:08X}_{key:08X}_OC.NIF'
    nif = inside(data, nif_name)
    stem = Path(plugin).stem
    psg, csg, cdx = (inside(data, stem + suffix) for suffix in (' - Geometry.psg', ' - Geometry.csg', '.cdx'))
    geometry = shared.inspect(nif, psg, csg)
    item = geometry['metadata']['shapes'][0]['shared']['data'][0]
    if item['rotation'] != [1, 0, 0, 0, 1, 0, 0, 0, 1] or item['scale'] != 1:
        raise ValueError('Rotated/scaled combined instances need expanded transform coverage')
    bounds = [geometry['external_geometry']['bounds_min'][i] + item['translation'][i] for i in range(3)]
    bounds += [geometry['external_geometry']['bounds_max'][i] + item['translation'][i] for i in range(3)]
    uvd_name = f'Vis/{plugin}/{cell.form_id & 0xffffff:08X}.uvd'
    for phase, names in (('compress', [csg.name]), ('cdx', [cdx.name]),
                         ('previs', ['PreVis.esp', uvd_name])):
        for name in names:
            receipt = phases[phase]
            if (name in receipt['before'] or name not in receipt['generated_files'] or
                    receipt['generated_files'][name] != receipt['after'].get(name) or
                    not receipt['after'][name]['size']):
                raise ValueError('Required fresh native product absent from phase receipt: ' + name)
    nif_identity = next((entry for entry in inventory['generated_files']
                         if entry['path'].casefold() == ('Data/' + nif_name).casefold()), None)
    if nif_identity is None:
        raise ValueError('Precombined mesh was not generated by the admitted precombine process')
    verify(nif, nif_identity)
    uvd = inside(data, uvd_name)
    uvd_info = uvd_contract(uvd.read_bytes(), 0xfd000000, bounds)
    cdx_info = cdx_contract(cdx.read_bytes(), cell.form_id, key, item['filename_hash'])
    collision = collision_contract(nif, Path(havok_validator_path or DEFAULT_HAVOK).resolve())
    output = inside(host, Path('merged-final') / plugin)
    candidate = host / 'merge-audit' / uuid.uuid4().hex / plugin if output.exists() else output
    merge = gm.merge_owned_generated(merged, data / 'PreVis.esp', 'previs', candidate, [cell.form_id])
    if candidate != output:
        if sha256(output) != merge['output_sha256']:
            raise ValueError('Existing final plugin differs from independently recomputed merge')
        # Keep the exclusive audit copy on disk, but publisher identity must be
        # stable across repeated validation of the same immutable products.
        merge['output'] = str(output)
    reference_dates = dates.combined_reference_dates(gm.parse(output.read_bytes()), require_visibility=True)
    selected = [(plugin, output, 'plugin'), (nif_name, nif, 'precombined_mesh'),
                (csg.name, csg, 'shared_geometry'), (cdx.name, cdx, 'combined_index'),
                (uvd_name, uvd, 'visibility')]
    return {'schema': 1, 'state': 'native_products_verified', 'host': str(host),
            'request_signature': plan['request_signature'], 'plan_sha256': sha256(plan_path),
            'admission_sha256': admission_sha, 'merge': merge,
            'geometry_patch': geometry_patch, 'reference_dates': reference_dates,
            'files': [{'path': name, 'source': str(path), 'sha256': sha256(path),
                       'size': path.stat().st_size, 'role': role} for name, path, role in selected],
            'receipts': {'precombine': {'path': str(process_path), 'sha256': sha256(process_path)},
                         **phase_receipts}, 'geometry': geometry, 'cdx': cdx_info,
            'uvd': uvd_info, 'collision': collision,
            'tool_files': {str(Path(module.__file__).resolve()): sha256(module.__file__)
                           for module in (sys.modules[__name__], gm, shared, dates,
                                          sys.modules[checked_previs_geometry_patch.__module__])},
            'scope': 'one new owned interior CELL, one static cube, same plugin basename; full collision retained',
            'native_build_complete': True, 'runtime_verified': False, 'published': False,
            'remaining': ['In-game appearance and collision contact verification']}
