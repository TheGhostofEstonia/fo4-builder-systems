"""One native worker per project, with guarded publication through its owner.

Activation requires an explicit accepted native contract. Until that contract
exists, enqueue only snapshots inputs. This module does not invent CK outputs.
"""
from pathlib import Path
import json
import os
import subprocess
import sys
import time

from .build_incremental import read_json, save
from .build_native_worker import plain_path, relative_name, sha256
import production_build as fap

PROFILE_ID = 'owned-static-interior-v1'
TRUSTED_PROFILE = Path(__file__).with_name('native_worker_profile.json')


def required_tool_paths():
    names = ('build_native_coordinator', 'build_native_execute', 'build_native_queue', 'build_native_reuse',
        'build_native_worker', 'build_native_profile', 'build_native_process', 'build_native_pilot',
        'build_native_phases', 'build_native_previs_patch', 'build_native_assets', 'build_native_publish',
        'native_source_inspection', 'native_product_validation', 'native_precombine_admission',
        'native_shared_geometry', 'generated_merge', 'build_native_dates', 'build_incremental', '__init__', 'session')
    paths = [Path(__file__).with_name(name+'.py') for name in names]
    import installation
    from game_test import plugin_records
    paths += [Path(fap.__file__), Path(installation.__file__), Path(plugin_records.__file__)]
    from .build_native_previs_patch import SPEC, CPU
    from .build_native_execute import PROXY
    paths += [SPEC, CPU, PROXY]
    paths.append(Path.home()/'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/io_scene_nifly/pyn/bhk_autounpack.py')
    return paths


def gate(project_path):
    from .build_native_queue import project
    path, config, source, workspace = project(project_path)
    if not config.get('worker_recipe'):
        return {'enabled': False, 'reason': 'Native worker is not configured.'}
    recipe_path = plain_path(path.parent/config['worker_recipe'])
    if recipe_path.stat().st_size > 128*1024:
        raise ValueError('Native worker recipe exceeds 128 KiB')
    recipe = read_json(recipe_path)
    if recipe.get('schema') != 1 or recipe.get('kind') != 'native_previs_worker' or type(recipe.get('enabled')) is not bool:
        raise ValueError('Invalid native worker activation recipe')
    if not recipe['enabled']:
        return {'enabled': False, 'reason': 'Automatic native generation is disabled pending acceptance.'}
    if set(recipe) != {'schema', 'kind', 'enabled', 'profile'} or recipe['profile'] != PROFILE_ID:
        raise ValueError('Project worker recipe may select only the installed owned-static-interior-v1 profile')
    # This owner-controlled path is independent of all project JSON fields.
    # Pins are integrity checks, not authority to run arbitrary project code.
    backend_path = plain_path(TRUSTED_PROFILE)
    backend = read_json(backend_path)
    if (backend.get('schema') != 1 or backend.get('kind') != 'native_previs_worker_backend' or
            backend.get('profile') != PROFILE_ID):
        raise ValueError('Trusted native worker backend is not installed')
    resolved = {}
    for key in ('python', 'acceptance'):
        entry = backend[key]
        if not isinstance(entry, dict) or set(entry) != {'path', 'sha256'}:
            raise ValueError('Worker pins require path and SHA256')
        target = plain_path(backend_path.parent/entry['path'])
        if key == 'acceptance' and not target.is_relative_to(backend_path.parent):
            raise ValueError('Native acceptance must belong to the trusted backend installation')
        if sha256(target) != entry['sha256']:
            raise ValueError('Worker '+key+' identity changed')
        resolved[key] = target
    accepted = read_json(resolved['acceptance'])
    if (accepted.get('schema') != 1 or accepted.get('native_generation_accepted') is not True or
            plain_path(accepted['project']) != path or accepted['plugin'] != config['plugin'] or
            accepted['exports'] != config['exports'] or plain_path(accepted['source_root']) != source):
        raise ValueError('Native acceptance does not cover this exact owned export project')
    tools = accepted.get('tools', {})
    required = required_tool_paths()
    if any(str(tool) not in tools for tool in required):
        raise ValueError('Native acceptance omits responsible backend implementations')
    for tool, digest in tools.items():
        if sha256(plain_path(tool)) != digest:
            raise ValueError('Accepted native implementation changed: '+tool)
    return {'enabled': True, 'recipe': str(recipe_path), 'recipe_sha256': sha256(recipe_path),
            'python': str(resolved['python']), 'acceptance': str(resolved['acceptance']),
            'backend_profile': str(backend_path), 'backend_profile_sha256': sha256(backend_path),
            'workspace': str(workspace)}


def start_if_enabled(project_path):
    checked = gate(project_path)
    if not checked['enabled']:
        return {'state': 'disabled', 'message': checked['reason']}
    workspace = plain_path(checked['workspace'])
    workspace.mkdir(parents=True, exist_ok=True)
    # The interpreter is explicitly pinned: sys.executable is Blender.exe when
    # called from the add-on. No shell interpolation or arbitrary command field.
    code = ('import sys;sys.path.insert(0,sys.argv[1]);'
            'from lighting_lab.build_native_coordinator import run_worker;run_worker(sys.argv[2])')
    command = [checked['python'], '-I', '-c', code, str(Path(__file__).parent.parent), str(plain_path(project_path))]
    with (workspace/'worker-launch.log').open('ab') as log:
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
            cwd=workspace, close_fds=True,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0))
    return {'state': 'started', 'pid': child.pid, 'message': 'Owned native worker started.'}


def current_inputs_match(request):
    from .build_native_queue import project, source_inputs
    try:
        path, config, source, _ = project(request['project'])
        if sha256(path) != request['project_sha256']:
            return False
        names = {p.relative_to(source).as_posix(): p for p in source_inputs(config, source)}
        return names.keys() == request['files'].keys() and all(sha256(names[name]) == digest for name, digest in request['files'].items())
    except (OSError, ValueError, KeyError):
        return False


def _execute_native(request_path, checked):
    # Installed only when the complete native-output contract has passed. The
    # gate also requires this owner's exact source hash in the acceptance record.
    from .build_native_execute import run, checked_receipt
    output = run(request_path, checked['backend_profile'])
    result = checked_receipt(output, request_path)
    result['build_receipt'] = str(output)
    return result


def run_worker(project_path, *, _execute=None, _gate=None):
    """Drain snapshots serially; only the publisher may commit verified products.

    Underscore injection points test concurrency/input freshness without starting
    CK or pretending test products are native generation results.
    """
    from .build_native_queue import project
    path, _, _, workspace = project(project_path)
    checked = (_gate or gate)(path)
    if not checked['enabled']:
        return {'state': 'disabled'}
    owner = fap.lock(workspace/'worker.lock')
    try:
        owner.__enter__()
    except RuntimeError as error:
        if str(error) == 'Another build owns this project':
            return {'state': 'already_running'}
        raise
    execute = _execute or _execute_native
    try:
        while True:
            checked = (_gate or gate)(path)
            if not checked['enabled']:
                return {'state': 'disabled'}
            with fap.lock(workspace/'queue.lock'):
                latest = read_json(workspace/'latest.json')
                request_path = plain_path(latest['job'])
                if not request_path.is_relative_to(workspace/'jobs') or plain_path(latest['project']) != path:
                    raise ValueError('Latest queue request belongs to a different project')
                request = read_json(request_path)
                status_path = request_path.parent/'status.json'
                status = read_json(status_path)
                # A leftover running state is abandoned: obtaining worker.lock
                # proves no other native coordinator still owns this project.
                # Explicit re-export queues failed/stale work; never spin-retry.
                if status['state'] not in ('queued', 'pending', 'publication_pending', 'running'):
                    owner.__exit__(None, None, None)
                    owner = None
                    return {'state': status['state']}
                save(status_path, dict(status, state='running', message='Generating native precombine/PreVis in a private worker.',
                    worker_pid=os.getpid(), native_build_complete=False, published=False))
            try:
                if not current_inputs_match(request):
                    raise ValueError('Queued export inputs are no longer current')
                if status['state'] == 'publication_pending':
                    from .build_native_execute import checked_receipt
                    build_receipt = status['result']['build_receipt']
                    result = checked_receipt(build_receipt, request_path)
                    result['build_receipt'] = build_receipt
                else:
                    result = execute(request_path, checked)
                state, message = 'staged', 'Native outputs are staged; publication is handled separately.'
            except Exception as error:
                result = {'native_build_complete': False}
                state, message = 'error', str(error)
            with fap.lock(workspace/'queue.lock'):
                latest = read_json(workspace/'latest.json')
                current = latest['signature'] == request['signature'] and current_inputs_match(request)
                if not current:
                    state, message = 'superseded', 'A newer export or edited input superseded this retained build.'
                elif state == 'staged' and result.get('native_build_complete') is True:
                    try:
                        refreshed = (_gate or gate)(path)
                    except Exception as error:
                        refreshed = {'enabled': False}
                        message = 'Native outputs retained; accepted activation changed: '+str(error)
                    if not refreshed['enabled'] or refreshed.get('backend_profile_sha256') != checked.get('backend_profile_sha256'):
                        state = 'publication_pending'
                        if not refreshed['enabled']:
                            message = 'Native outputs retained; activation is disabled or changed before publication.'
                        else:
                            message = 'Native outputs retained; activation/profile changed before publication.'
                    else:
                        try:
                            from .build_native_publish import publish_locked
                            publication = publish_locked(request_path, result)
                            result['publication'] = publication
                            state, message = 'published', 'Validated native precombine and PreVis products published.'
                            # Publication intentionally changes the source plugin
                            # and project pin. Do not compare them to old inputs.
                        except Exception as error:
                            state, message = 'publication_pending', 'Native outputs retained; publication is pending: '+str(error)
                save(status_path, {'schema': 1, 'signature': request['signature'], 'state': state,
                    'message': message, 'result': result, 'finished_unix': time.time(),
                    'native_build_complete': bool(current and state in ('staged', 'publication_pending', 'published') and result.get('native_build_complete')),
                    'published': state == 'published'})
                if latest['signature'] == request['signature']:
                    # Release worker ownership while the queue lock is held.
                    # An export arriving after this point starts a new owner;
                    # an earlier export is handled by this loop. No lost wakeup.
                    owner.__exit__(None, None, None)
                    owner = None
                    return {'state': state}
    finally:
        if owner is not None:
            owner.__exit__(None, None, None)
