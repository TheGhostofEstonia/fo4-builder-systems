"""Explicit first-stage pilot. Native process exit is never build completion."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import time

from .build_incremental import read_json, save
from .build_native_worker import plain_path, relative_name, sha256, ArchiveLease, tree
from .build_native_process import run_owned
from . import GAME
import production_build as fap


def run_precombine(plan_path, *, timeout=600, emit=print):
    plan_path = plain_path(plan_path)
    plan = read_json(plan_path)
    host = plain_path(plan['host'])
    game = plain_path(GAME)
    if host == game or host.is_relative_to(game) or os.path.samefile(host/'CreationKit.exe', game/'CreationKit.exe'):
        raise ValueError('Pilot cannot execute from or alias the live game installation')
    identity = {'recipe': plan['recipe_sha256'], 'files': plan['copied_inputs']+plan['archives'],
        'tools': plan['preparation_tools'], 'command': plan['command'],
        'master_order': plan['declared_master_dependency_order']}
    if hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest() != plan['content_identity']:
        raise ValueError('Prepared plan identity changed')
    if sha256(plan['recipe']) != plan['recipe_sha256']:
        raise ValueError('Preparation recipe changed')
    plugin = plan['command'][1].split(':', 1)[1]
    expected = [str(host/'CreationKit.exe'), '-GeneratePreCombined:'+plugin, 'clean', 'all', '1', '1']
    if plan_path != host/'worker-plan.json' or plan.get('kind') != 'precombine' or plan['command'] != expected:
        raise ValueError('Pilot command does not match the prepared host')
    if not plan.get('command_selection_verified') or plan.get('state') != 'prepared_native_pilot_required':
        raise ValueError('Unverified selector or unprepared host')
    profile = plan['profile']
    for path, expected_hash in (plan['preparation_tools'] | profile['tools']).items():
        if sha256(path) != expected_hash:
            raise ValueError('Worker implementation changed after preparation: '+path)
    if sha256(host/'CreationKit.exe') != profile['derived_sha256'] or sha256(host/'CKWPROF.dll') != profile['proxy_sha256']:
        raise ValueError('Prepared native runtime changed')
    for entry in plan['copied_inputs']:
        if entry['destination'].lower() != 'creationkit.exe' and sha256(host/relative_name(entry['destination'])) != entry['sha256']:
            raise ValueError('Copied worker input changed: '+entry['destination'])
    process_path = host/'native-precombine-process.json'
    with fap.lock(host/'native-run.lock'):
        if process_path.exists() or (host/'Data'/'CombinedObjects.esp').exists():
            raise ValueError('Pilot host already ran; preserve evidence and prepare a new one')
        before = {p.relative_to(host/'Data').as_posix(): sha256(p) for p in tree(host/'Data')}
        env = dict(os.environ)
        env['TEMP'] = env['TMP'] = str(host/'Profile'/'Temp')
        env['LOCALAPPDATA'] = str(host/'Profile'/'Local')
        save(process_path, {'state': 'starting', 'native_build_complete': False, 'command': expected})
        try:
            with ArchiveLease(host, plan['archives']):
                result = run_owned(expected, host, timeout=timeout, environment=env,
                    cancel=lambda: (host/'cancel-requested').exists(), emit=emit)
            result.update(command=expected, request_signature=plan.get('request_signature'),
                finished_unix=time.time(), native_build_complete=False)
            save(process_path, result)
        except BaseException as error:
            save(process_path, {'state': 'failed', 'error': str(error), 'native_build_complete': False})
            raise
        # Archive links are gone and every job process is already confirmed exited.
        outputs = []
        changed_inputs = []
        for path in tree(host/'Data'):
            name = path.relative_to(host/'Data').as_posix()
            digest = sha256(path)
            if name not in before:
                outputs.append({'path': 'Data/'+name, 'size': path.stat().st_size, 'sha256': digest})
            elif before[name] != digest:
                changed_inputs.append({'path': 'Data/'+name, 'before': before[name], 'after': digest})
        inventory = {'schema': 1, 'host': str(host), 'request_signature': plan.get('request_signature'),
            'process': result, 'generated_files': outputs, 'changed_inputs': changed_inputs,
            'native_build_complete': False, 'validation': 'Native product/linkage readback and merge still required'}
        save(host/'native-precombine-inventory.json', inventory)
        return inventory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan')
    parser.add_argument('--timeout', type=float, default=600)
    args = parser.parse_args()
    import json
    print(json.dumps(run_precombine(args.plan, timeout=args.timeout), indent=2))


if __name__ == '__main__':
    main()
