"""Root-invoked native lifecycle pilots after a strict, same-name CELL merge.

Each stage performs real CK work in an existing private host. These receipts do
not publish Data or establish final CSG/CDX/UVD semantics or runtime acceptance.
"""
from contextlib import ExitStack
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import time

from . import GAME
from .build_incremental import read_json, save
from .build_native_worker import plain_path, relative_name, sha256, tree, ReadGuard, ArchiveLease
from .build_native_process import run_owned
import production_build as fap

COMMANDS = {'compress': '-CompressPSG:', 'cdx': '-BuildCDX:', 'previs': '-GeneratePreVisData:'}


def expected_products(plan, plugin, phase):
    if phase == 'compress':
        return [f'{Path(plugin).stem} - Geometry.csg']
    if phase == 'cdx':
        return [f'{Path(plugin).stem}.cdx']
    cells = [entry['local_id'] for entry in plan['owned_records'] if entry['type'] == 'CELL']
    if (not cells or any(type(cell) is not int or not 0 < cell <= 0xffffff for cell in cells)
            or len(set(cells)) != len(cells)):
        raise ValueError('PreVis requires distinct owned CELL local IDs')
    return ['PreVis.esp', *[f'Vis/{plugin}/{cell:08X}.uvd' for cell in sorted(cells)]]


def inventory(data):
    return {p.relative_to(data).as_posix(): {'sha256': sha256(p), 'size': p.stat().st_size}
            for p in tree(data)}


def retained_logs(host, destination):
    result = {}
    for name in ('worker-ckpe-console.log', 'CreationKitPlatformExtendedCrashReport.log',
                 'Logs/CKPE/CreationKitPlatformExtended.log'):
        source = host/relative_name(name)
        if source.is_file():
            target = destination/relative_name(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            result[name] = sha256(target)
    return result


def checked_inputs(plan_path, merge_path):
    plan_path, merge_path = plain_path(plan_path), plain_path(merge_path)
    plan, admission = read_json(plan_path), read_json(merge_path)
    merge = admission['merge']
    host, game = plain_path(plan['host']), plain_path(GAME)
    if host == game or host.is_relative_to(game) or plan_path != host/'worker-plan.json':
        raise ValueError('Expected an isolated owned worker host')
    if (admission.get('state') != 'precombine_metadata_and_key_links_verified' or
            plain_path(admission['host']) != host or admission['request_signature'] != plan.get('request_signature') or
            sha256(host/'native-precombine-process.json') != admission['process_receipt_sha256'] or
            sha256(host/'native-precombine-inventory.json') != admission['inventory_sha256']):
        raise ValueError('Strict merge admission is not bound to this native run')
    for entry in [admission['psg'], *admission['xcri_mesh_key_files']]:
        path = plain_path(entry['path'])
        if not path.is_relative_to(host/'Data') or sha256(path) != entry['sha256']:
            raise ValueError('Audited native linkage product changed')
    if os.path.samefile(host/'CreationKit.exe', game/'CreationKit.exe'):
        raise ValueError('Worker aliases the installed executable')
    identity = {'recipe': plan['recipe_sha256'], 'files': plan['copied_inputs']+plan['archives'],
        'tools': plan['preparation_tools'], 'command': plan['command'],
        'master_order': plan['declared_master_dependency_order']}
    if hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest() != plan['content_identity']:
        raise ValueError('Prepared host identity changed')
    if sha256(host/'CreationKit.exe') != plan['profile']['derived_sha256'] or sha256(host/'CKWPROF.dll') != plan['profile']['proxy_sha256']:
        raise ValueError('Native runtime changed')
    for path, digest in (plan['preparation_tools'] | plan['profile']['tools']).items():
        if sha256(path) != digest:
            raise ValueError('Pinned implementation changed after host preparation')
    plugin = plan['command'][1].split(':', 1)[1]
    if plan['command'] != [str(host/'CreationKit.exe'), '-GeneratePreCombined:'+plugin, 'clean', 'all', '1', '1']:
        raise ValueError('Unexpected source command')
    source, generated, output = map(plain_path, (merge['source'], merge['generated'], merge['output']))
    if (merge.get('phase') != 'precombine' or source != host/'Data'/plugin or
            generated != host/'Data/CombinedObjects.esp' or not output.is_relative_to(host) or
            output.is_relative_to(host/'Data') or output.name != plugin):
        raise ValueError('Expected a strict same-name precombine merge within this host')
    if sha256(generated) != merge['generated_sha256'] or sha256(output) != merge['output_sha256']:
        raise ValueError('Merge inputs/products changed')
    source_entry = next(entry for entry in plan['copied_inputs'] if entry['destination'].casefold() == ('Data/'+plugin).casefold())
    if merge['source_sha256'] != source_entry['sha256']:
        raise ValueError('Merge source does not match the immutable input')
    for entry in plan['copied_inputs']:
        name = entry['destination']
        if name.casefold() == 'creationkit.exe':
            continue
        accepted = {entry['sha256']}
        if name.casefold() == ('Data/'+plugin).casefold():
            accepted.add(merge['output_sha256'])
        if sha256(host/relative_name(name)) not in accepted:
            raise ValueError('Worker input changed: '+name)
    process = read_json(host/'native-precombine-process.json')
    products = read_json(host/'native-precombine-inventory.json')
    if (process.get('state') != 'exited' or process.get('exit_code') != 0 or process.get('remaining_processes') != 0 or
            process != products['process'] or products['changed_inputs'] or
            process.get('request_signature') != plan.get('request_signature')):
        raise ValueError('Precombine process/inventory is not an observed successful pilot')
    for entry in products['generated_files']:
        path = plain_path(host/relative_name(entry['path']))
        if not path.is_relative_to(host/'Data') or sha256(path) != entry['sha256'] or path.stat().st_size != entry['size']:
            raise ValueError('Original native precombine output changed')
    psg = host/'Data'/(Path(plugin).stem+' - Geometry.psg')
    if not psg.is_file() or not psg.stat().st_size:
        raise ValueError('Nonempty native shared geometry PSG is required')
    return plan, merge, host, plugin


def run_phase(plan_path, merge_path, phase, *, timeout=600, emit=print):
    if phase not in COMMANDS:
        raise ValueError('Unsupported native pilot phase')
    plan, merge, host, plugin = checked_inputs(plan_path, merge_path)
    folder = host/'phases'/phase
    expected = expected_products(plan, plugin, phase)
    with fap.lock(host/'native-run.lock'):
        if folder.exists() or any((host/'Data'/name).exists() for name in expected):
            raise ValueError('Phase already has outputs/evidence; preserve it instead of overwriting')
        prior = {'cdx': 'compress', 'previs': 'cdx'}.get(phase)
        if prior:
            previous = read_json(host/'phases'/prior/'receipt.json')
            if not previous.get('command_completed_with_expected_files') or previous['merge_sha256'] != sha256(merge_path):
                raise ValueError('Previous native phase has not produced its expected files')
            for name, entry in previous['after'].items():
                path = host/'Data'/relative_name(name)
                if not path.is_file() or sha256(path) != entry['sha256']:
                    raise ValueError('Native phase input changed: '+name)
        if (host/'cancel-requested').exists():
            raise ValueError('Host has an outstanding cancellation request')
        folder.mkdir(parents=True)
        retained_logs(host, folder/'before-logs')
        current = host/'Data'/plugin
        if sha256(current) != merge['output_sha256']:
            with ReadGuard(merge['output']):
                if sha256(merge['output']) != merge['output_sha256']:
                    raise ValueError('Merged plugin changed before staging')
                temporary = host/'Data'/(plugin+'.phase-tmp')
                with temporary.open('xb') as stream:
                    stream.write(Path(merge['output']).read_bytes())
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, current)
        before = inventory(host/'Data')
        command = [str(host/'CreationKit.exe'), COMMANDS[phase]+plugin]
        geometry_patch = None
        if phase == 'previs':
            command += ['clean', 'all', '1', '1']
            from .build_native_previs_patch import apply_for_previs
            geometry_patch = apply_for_previs(plan_path, command[1])
        receipt = {'schema': 1, 'phase': phase, 'host': str(host), 'command': command,
            'request_signature': plan.get('request_signature'), 'merge': str(merge_path),
            'merge_sha256': sha256(merge_path), 'merged_plugin_sha256': merge['output_sha256'],
            'before': before, 'tool_sha256': sha256(__file__), 'state': 'starting',
            'executable_sha256': sha256(host/'CreationKit.exe'), 'geometry_patch': geometry_patch,
            'expected_products': expected,
            'native_build_complete': False, 'published': False}
        if phase == 'previs':
            receipt['geometry_position_format'] = 'float32' if geometry_patch else 'half16'
        save(folder/'receipt.json', receipt)
        env = dict(os.environ)
        env['TEMP'] = env['TMP'] = str(host/'Profile/Temp')
        env['LOCALAPPDATA'] = str(host/'Profile/Local')
        try:
            with ArchiveLease(host, plan['archives']):
                result = run_owned(command, host, timeout=timeout, environment=env,
                    cancel=lambda: (host/'cancel-requested').exists(), emit=emit)
            after = inventory(host/'Data')
            changed = [name for name, data in before.items() if after.get(name) != data]
            missing = [name for name in expected if name not in after or after[name]['size'] <= 0]
            receipt.update(process=result, after=after, changed_inputs=changed,
                missing_expected_products=missing,
                generated_files={name: data for name, data in after.items() if name not in before},
                logs=retained_logs(host, folder/'logs'), finished_unix=time.time(),
                command_completed_with_expected_files=(result['state'] == 'exited' and result['exit_code'] == 0 and
                    result['remaining_processes'] == 0 and not changed and
                    not missing),
                state='native_phase_needs_product_validation')
            if sha256(__file__) != receipt['tool_sha256']:
                raise ValueError('Phase implementation changed during the run')
            if not receipt['command_completed_with_expected_files']:
                raise RuntimeError('Native phase did not complete with unchanged inputs and required products: ' +
                                   ', '.join(missing or [phase]))
        except BaseException as error:
            receipt.update(state='failed', error=str(error))
            raise
        finally:
            save(folder/'receipt.json', receipt)
    return folder/'receipt.json'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan')
    parser.add_argument('merge_receipt')
    parser.add_argument('phase', choices=COMMANDS)
    parser.add_argument('--timeout', type=float, default=600)
    args = parser.parse_args()
    print(run_phase(args.plan, args.merge_receipt, args.phase, timeout=args.timeout))
