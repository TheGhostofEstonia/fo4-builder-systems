"""Local-user Fallout 4 runtime bridge client and explicit bundle registration.

No engine offsets, memory writing, console commands, or arbitrary evaluation.
The F4SE transport delegates engine work to the independent Papyrus service.
Failures are machine-readable dictionaries; validation/build errors raise.
"""
from __future__ import annotations

import argparse
import csv
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import uuid

ROOT = Path(__file__).resolve().parent
GAME = ROOT.parents[1]
NATIVE = ROOT / 'native' / 'quest_runtime'
REGISTRY = ROOT / 'runtime-registry.json'
MAX_BYTES = 65536
ACTIONS = ('begin_test', 'end_test', 'set_stage', 'reset_quest', 'kill_alias', 'travel_alias', 'activate_alias', 'evaluate_alias', 'supply_delivery')


class _BridgeError(Exception):
    def __init__(self, result):
        super().__init__(result['error'])
        self.result = result


def _error(status, detail, **extra):
    return {'ok': False, 'status': status, 'error': detail, **extra}


def _read_json(path, limit=1024 * 1024):
    raw = Path(path).read_bytes()
    if len(raw) > limit:
        raise ValueError('JSON input exceeds the size limit')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate JSON key: ' + key)
            result[key] = value
        return result
    return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)


def _atomic_json(path, value):
    path = Path(path)
    temporary = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def configure(blueprint_path, *, registry=REGISTRY, game=GAME):
    """Register one validated, installed quest. Derive indices and owned aliases.

    Configuration is not a game action. It checks the current native plugin
    identity and indices before updating only this quest's registry entry.
    Restart Fallout 4 after publishing different quest assets.
    """
    from quest_native import read_json, record_plan
    from quest_native_records import build_plugin, inspect_plugin
    blueprint = read_json(blueprint_path)
    plan = record_plan(blueprint)
    build_plugin(plan)
    plugin = Path(game) / 'Data' / plan['plugin']
    actual = inspect_plugin(plugin)
    if actual['quest']['editor_id'] != plan['quest']['editor_id'] or actual['masters'] != plan['masters']:
        raise ValueError('Installed quest identity/master list differs from this blueprint')
    for key, identity in (('stages', 'index'), ('objectives', 'index'), ('aliases', 'id')):
        if len(plan[key]) > 512:
            raise ValueError('Runtime inspection supports at most 512 ' + key)
        if {item[identity] for item in actual[key]} != {item[identity] for item in plan[key]}:
            raise ValueError('Installed ' + key + ' differ from this blueprint')
    if {a['id']: a['fill'] for a in actual['aliases']} != {a['id']: a['fill'] for a in plan['aliases']}:
        raise ValueError('Installed alias bindings differ from this blueprint')
    own_index = len(plan['masters'])
    owned = {str(a['id']): a['fill']['form'] & 0xFFFFFF for a in plan['aliases']
             if a['fill']['kind'] == 'reference' and a['fill']['form'] >> 24 == own_index}
    spec = {'plugin': plan['plugin'], 'local_id': actual['form_id'] & 0xFFFFFF,
            'stages': [s['index'] for s in plan['stages']],
            'objectives': [o['index'] for o in plan['objectives']],
            'aliases': [a['id'] for a in plan['aliases']], 'owned_aliases': owned,
            'enemy_aliases': [a['alias'] for a in blueprint.get('actors', []) if not a.get('friendly', False)],
            'contact_aliases': sorted({a['alias'] for a in blueprint.get('contacts', [])}
                                      | {a['alias'] for a in blueprint.get('conversations', []) if str(a['alias']) in owned}
                                      | {a['recipient_alias'] for a in blueprint.get('deliveries', [])}),
            'plugin_sha256': _digest(plugin), 'blueprint': str(Path(blueprint_path).resolve())}
    location_forms = {p['form'] for p in blueprint.get('properties', []) if p.get('type') == 'Location'}
    location_forms.update(e['location'] for e in blueprint.get('events', []) if e.get('location'))
    if len(location_forms) > 512:
        raise ValueError('Runtime supports at most 512 registered locations')
    spec['locations'] = [{'file_id': form, 'local_id': form & 0xFFFFFF,
                          'plugin': plan['masters'][form >> 24]} for form in sorted(location_forms)]
    files = [*plan['masters'], plan['plugin']]
    spec['deliveries'] = [{'id': item['id'], 'local_id': item['item'] & 0xFFFFFF,
                           'plugin': files[item['item'] >> 24], 'count': item['count'],
                           'recipient_alias': item['recipient_alias'],
                           'recipient_local': owned[str(item['recipient_alias'])]} for item in blueprint.get('deliveries', [])]
    if not set(spec['enemy_aliases'] + spec['contact_aliases']).issubset({int(key) for key in owned}):
        raise ValueError('Declared actors/contacts must use their own plugin-owned reference aliases')
    path = Path(registry)
    data = _read_json(path) if path.exists() else {'schema': 1, 'quests': {}}
    if data.get('schema') != 1 or not isinstance(data.get('quests'), dict):
        raise ValueError('Unsupported runtime registry')
    editor = plan['quest']['editor_id']
    existing = data['quests'].get(editor, {})
    if existing.get('plugin') == '000UPTFINAL.esp' and spec['plugin'] != existing['plugin']:
        merged = existing['plugin']
        index = Path(game) / 'Creations/000UPTFINAL/Merged/asset-index.csv'
        with index.open(encoding='utf-8-sig', newline='') as stream:
            ids = {(r['Source plugin'].casefold(), int(r['Source local ID'], 16)):
                   int(r['Target local ID'], 16) for r in csv.DictReader(stream)}
        owner = spec['plugin'].casefold()
        spec['local_id'] = ids[owner, spec['local_id']]
        spec['owned_aliases'] = {key: ids[owner, value] for key, value in owned.items()}
        for item in spec['locations'] + spec['deliveries']:
            key = (item['plugin'].casefold(), item['local_id'])
            if key in ids:
                item.update(plugin=merged, local_id=ids[key])
            if 'recipient_alias' in item:
                item['recipient_local'] = spec['owned_aliases'][str(item['recipient_alias'])]
        spec.update(plugin=merged, plugin_sha256=_digest(plugin.with_name(merged)))
        if any(existing.get(k) != v for k, v in spec.items() if k != 'blueprint'):
            raise ValueError('Consolidated registration differs from the installed bundle. Rebuild the merged bundle before registering edits.')
    data['quests'][editor] = spec
    _atomic_json(path, data)
    return {'ok': True, 'status': 'configured', 'quest': plan['quest']['editor_id'],
            'registry': str(path), 'spec': spec}


def _kernel():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                  wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateEventW.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.GetNamedPipeServerProcessId.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
    kernel.GetNamedPipeServerProcessId.restype = wintypes.BOOL
    return kernel


def _game_pids(game=GAME):
    """Find only this installation's game executable, without spawning a shell."""
    if os.name != 'nt':
        return []
    kernel = _kernel()
    class ProcessEntry(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                    ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD),
                    ('cntThreads', wintypes.DWORD), ('th32ParentProcessID', wintypes.DWORD),
                    ('pcPriClassBase', wintypes.LONG), ('dwFlags', wintypes.DWORD), ('szExeFile', wintypes.WCHAR * 260)]
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise OSError(ctypes.get_last_error(), 'Cannot enumerate game processes')
    found = []
    try:
        entry = ProcessEntry(); entry.dwSize = ctypes.sizeof(entry)
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        expected = os.path.normcase(str((Path(game) / 'Fallout4.exe').resolve()))
        while more:
            if entry.szExeFile.lower() == 'fallout4.exe':
                process = kernel.OpenProcess(0x1000, False, entry.th32ProcessID)
                if process:
                    try:
                        size = wintypes.DWORD(32768); buffer = ctypes.create_unicode_buffer(size.value)
                        if kernel.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)) and os.path.normcase(buffer.value) == expected:
                            found.append(entry.th32ProcessID)
                    finally:
                        kernel.CloseHandle(process)
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    return found


def _pipe_request(pid, payload, timeout):
    kernel = _kernel()
    class Overlapped(ctypes.Structure):
        _fields_ = [('Internal', ctypes.c_size_t), ('InternalHigh', ctypes.c_size_t),
                    ('Offset', wintypes.DWORD), ('OffsetHigh', wintypes.DWORD), ('hEvent', wintypes.HANDLE)]
    for name in ('ReadFile', 'WriteFile'):
        method = getattr(kernel, name)
        method.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
                           ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(Overlapped)]
        method.restype = wintypes.BOOL
    kernel.GetOverlappedResult.argtypes = [wintypes.HANDLE, ctypes.POINTER(Overlapped), ctypes.POINTER(wintypes.DWORD), wintypes.BOOL]
    kernel.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.POINTER(Overlapped)]
    kernel.SetNamedPipeHandleState.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p]
    deadline = time.monotonic() + timeout + 1.0
    invalid = ctypes.c_void_p(-1).value
    while True:
        pipe = kernel.CreateFileW(r'\\.\pipe\CKWTQuestRuntime-' + str(pid), 0xC0000000, 0, None, 3, 0x40000000, None)
        if pipe != invalid:
            break
        error = ctypes.get_last_error()
        if error not in (2, 231) or time.monotonic() >= deadline:
            raise _BridgeError(_error('bridge_unavailable', 'F4SE runtime bridge is not loaded or accessible', winerror=error))
        time.sleep(0.025)
    try:
        server = wintypes.ULONG()
        if not kernel.GetNamedPipeServerProcessId(pipe, ctypes.byref(server)) or server.value != pid:
            raise _BridgeError(_error('wrong_server', 'Pipe does not belong to the selected Fallout 4 process'))
        mode = wintypes.DWORD(2)
        if not kernel.SetNamedPipeHandleState(pipe, ctypes.byref(mode), None, None):
            raise OSError(ctypes.get_last_error(), 'Cannot select message mode')
        def io(name, buffer, length):
            event = kernel.CreateEventW(None, True, False, None)
            if not event:
                raise OSError(ctypes.get_last_error(), 'Cannot create pipe wait event')
            try:
                over = Overlapped(); over.hEvent = event; count = wintypes.DWORD()
                if not getattr(kernel, name)(pipe, buffer, length, ctypes.byref(count), ctypes.byref(over)):
                    error = ctypes.get_last_error()
                    if error != 997:
                        raise OSError(error, name + ' failed')
                    remaining = max(0, int((deadline - time.monotonic()) * 1000))
                    if kernel.WaitForSingleObject(event, remaining) != 0:
                        kernel.CancelIoEx(pipe, ctypes.byref(over))
                        kernel.GetOverlappedResult(pipe, ctypes.byref(over), ctypes.byref(count), True)
                        raise TimeoutError('Runtime pipe response timed out')
                    if not kernel.GetOverlappedResult(pipe, ctypes.byref(over), ctypes.byref(count), False):
                        raise OSError(ctypes.get_last_error(), name + ' completion failed')
                return count.value
            finally:
                kernel.CloseHandle(event)
        outgoing = ctypes.create_string_buffer(payload)
        if io('WriteFile', outgoing, len(payload)) != len(payload):
            raise _BridgeError(_error('transport_error', 'Incomplete pipe request'))
        incoming = ctypes.create_string_buffer(MAX_BYTES)
        count = io('ReadFile', incoming, MAX_BYTES)
        if count >= MAX_BYTES:
            raise _BridgeError(_error('transport_error', 'Oversized bridge response'))
        response = json.loads(incoming.raw[:count].decode('utf-8'))
        # Acknowledge consumption before the server disconnects its message pipe.
        # Failed ACK cannot turn an already received action result into a retry.
        acknowledgement = json.loads(payload)['request_id'].encode('ascii')
        try:
            io('WriteFile', ctypes.create_string_buffer(acknowledgement), len(acknowledgement))
        except (OSError, TimeoutError):
            pass
        return response
    finally:
        kernel.CloseHandle(pipe)


def _request(op, quest=None, *, timeout=5.0, **arguments):
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0.1 <= timeout <= 60:
        return _error('invalid_request', 'Timeout must be 0.1..60 seconds')
    if os.name != 'nt':
        return _error('unsupported_platform', 'The live bridge requires Windows')
    request_id = uuid.uuid4().hex
    request = {'protocol': 1, 'request_id': request_id, 'op': op, 'timeout_ms': int(timeout * 1000), **arguments}
    if quest is not None:
        if not isinstance(quest, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,100}', quest):
            return _error('invalid_request', 'Quest must be a registered editor ID')
        request['quest'] = quest
    try:
        pids = _game_pids()
        if not pids:
            return _error('game_not_running', 'Fallout 4 is not running from this installation')
        if len(pids) != 1:
            return _error('ambiguous_game', 'More than one matching Fallout 4 process is running')
        if quest is not None:
            registry = _read_json(REGISTRY)
            spec = registry['quests'][quest]
            if _digest(GAME / 'Data' / spec['plugin']) != spec['plugin_sha256']:
                return _error('plugin_changed', 'Installed plugin changed; configure the matching current blueprint and restart the game')
        payload = json.dumps(request, ensure_ascii=False, allow_nan=False).encode('utf-8')
        if len(payload) >= MAX_BYTES:
            return _error('invalid_request', 'Request exceeds 64 KiB')
        response = _pipe_request(pids[0], payload, timeout)
        if not isinstance(response, dict) or response.get('request_id') != request_id or response.get('protocol') != 1:
            return _error('protocol_error', 'Response request ID or protocol does not match')
        return response
    except _BridgeError as error:
        return error.result
    except TimeoutError as error:
        return _error('timeout', str(error), may_have_executed=op in ACTIONS)
    except (OSError, ValueError, KeyError, TypeError) as error:
        return _error('unavailable', str(error))


def capabilities(*, timeout=2.0):
    return _request('capabilities', timeout=timeout)


def inspect(quest, *, timeout=5.0):
    """Read an observed snapshot. An error never contains invented game state."""
    result = _request('inspect', quest, timeout=timeout)
    if result.get('ok'):
        result['quest'] = quest
        result['observed_at'] = time.time()
        result['reward_state'] = {'available': False, 'paid': None,
                                  'reason': 'Private generated-script reward flags are not accessed; compare caps/experience and stage observations.'}
        result.setdefault('player', {}).setdefault('experience', None)
        if result['player']['experience'] is None:
            result['player']['experience_reason'] = 'The native Experience actor value was not available'
        result['player'].setdefault('location', None)
        result['player'].setdefault('cell', None)
        result['player'].setdefault('worldspace', None)
        result['player'].setdefault('position', None)
        for alias in result.get('aliases', {}).values():
            alias.setdefault('dead', None)
            alias.setdefault('position', None)
            for key in ('form_id', 'cell', 'worldspace', 'current_package', 'current_scene'):
                alias.setdefault(key, None)
                if alias[key] is not None:
                    alias[key] &= 0xFFFFFFFF
        for owner, key in ((result, 'form_id'), (result['player'], 'location'), (result['player'], 'cell'), (result['player'], 'worldspace')):
            if owner.get(key) is not None:
                owner[key] &= 0xFFFFFFFF
    return result


def action(quest, kind, *, session=None, timeout=5.0, **arguments):
    """Limited test action. Reset clears quest state, not rewards or world state."""
    allowed = {'begin_test': {'disposable'}, 'end_test': set(), 'set_stage': {'stage'},
               'reset_quest': set(), 'kill_alias': {'alias'}, 'travel_alias': {'alias'},
               'activate_alias': {'alias'}, 'evaluate_alias': {'alias'}, 'supply_delivery': {'id'}}
    if kind not in allowed or set(arguments) != allowed[kind]:
        return _error('invalid_request', 'Unsupported action or missing/extra action arguments')
    if kind == 'begin_test' and arguments['disposable'] is not True:
        return _error('opt_in_required', 'A disposable fresh test session must be explicitly acknowledged')
    for key in ('stage', 'alias'):
        if key in arguments and (type(arguments[key]) is not int or not 0 <= arguments[key] <= 65535):
            return _error('invalid_request', key + ' must be a bounded nonnegative integer')
    if kind == 'supply_delivery' and (not isinstance(arguments['id'], str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,100}', arguments['id'])):
        return _error('invalid_request', 'Delivery ID must be a declared pattern identifier')
    if kind != 'begin_test' and (not isinstance(session, str) or not re.fullmatch(r'[0-9a-f]{64}', session)):
        return _error('invalid_session', 'A begin_test session token is required')
    if session is not None:
        arguments['session'] = session
    return _request(kind, quest, timeout=timeout, **arguments)


def build(destination, *, game=GAME):
    """Compile independent service scripts and stage DLL/ESP; never install."""
    from quest_native_records import build_plugin
    destination = Path(destination).resolve()
    if destination.exists() or not destination.parent.is_dir():
        raise ValueError('Runtime build destination must be a NEW directory in an existing parent')
    dll = NATIVE / 'build' / 'Release' / 'CKWTQuestRuntime.dll'
    if not dll.is_file():
        raise ValueError('Build native/quest_runtime/build.ps1 first')
    destination.mkdir()
    sources = destination / 'Scripts' / 'Source' / 'User'; sources.mkdir(parents=True)
    scripts = destination / 'Scripts'
    compiler = Path(game) / 'Papyrus Compiler' / 'PapyrusCompiler.exe'
    base = Path(game) / 'Data' / 'Scripts' / 'Source' / 'Base'
    files = {}
    for name in ('CKWT_RuntimeAPI', 'CKWT_RuntimeService'):
        source = sources / (name + '.psc'); shutil.copy2(NATIVE / source.name, source)
        command = [str(compiler), str(source), '-f=' + str(base / 'Institute_Papyrus_Flags.flg'),
                   '-i=' + str(sources) + ';' + str(base), '-o=' + str(scripts)]
        compiled = subprocess.run(command, cwd=base, capture_output=True, timeout=120,
                                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        (destination / (name + '.compiler.log')).write_bytes(compiled.stdout + compiled.stderr)
        if compiled.returncode or not (scripts / (name + '.pex')).is_file():
            raise ValueError('Papyrus compilation failed: ' + name + '; logs: ' + str(destination))
        files['Scripts/Source/User/' + source.name] = 'Scripts/Source/User/' + source.name
        files['Scripts/' + name + '.pex'] = 'Scripts/' + name + '.pex'
    plan = {'schema': 1, 'plugin': 'CKWTQuestRuntime.esp', 'masters': ['Fallout4.esm'],
            'quest': {'editor_id': 'CKWTQuestRuntimeService', 'title': '', 'priority': 0, 'type': 0,
                      'start_game_enabled': True, 'run_once': False},
            'stages': [], 'objectives': [],
            'aliases': [{'id': 0, 'name': 'Player', 'fill': {'kind': 'reference', 'form': 20}, 'optional': False}]}
    (destination / plan['plugin']).write_bytes(build_plugin(plan, alias_scripts={0: [{'name': 'CKWT_RuntimeService', 'properties': []}]}))
    native_dest = destination / 'F4SE' / 'Plugins' / dll.name; native_dest.parent.mkdir(parents=True)
    shutil.copy2(dll, native_dest)
    files[plan['plugin']] = plan['plugin']; files['F4SE/Plugins/' + dll.name] = 'F4SE/Plugins/' + dll.name
    manifest = {'schema': 1, 'runtime': '1.11.240', 'f4se': '0.7.9', 'plugin': plan['plugin'],
                'files': {target: {'source': source, 'sha256': _digest(destination / source)} for target, source in files.items()},
                'gameplay_verified': False}
    _atomic_json(destination / 'manifest.json', manifest)
    return {'ok': True, 'status': 'built', 'bundle': str(destination), 'manifest': manifest}


def _enabled_service_lists(local):
    """Preserve every existing line/order; enable or append only this service."""
    changes = {}
    for name, prefix in (('Plugins.txt', '*'), ('loadorder.txt', '')):
        path = Path(local) / name
        raw = path.read_bytes() if path.exists() else b''
        bom = raw.startswith(b'\xef\xbb\xbf')
        text = raw.decode('utf-8-sig')
        lines = text.splitlines(keepends=True)
        matches = [i for i, line in enumerate(lines) if line.strip().lstrip('*').casefold() == 'ckwtquestruntime.esp']
        if len(matches) > 1:
            raise ValueError('Duplicate service plugin entries in ' + str(path))
        if matches:
            index = matches[0]
            ending = '\r\n' if lines[index].endswith('\r\n') else ('\n' if lines[index].endswith('\n') else '')
            lines[index] = prefix + 'CKWTQuestRuntime.esp' + ending
        else:
            ending = '\r\n' if '\r\n' in text or not text else '\n'
            if lines and not lines[-1].endswith(('\r', '\n')):
                lines[-1] += ending
            lines.append(prefix + 'CKWTQuestRuntime.esp' + ending)
        desired = (b'\xef\xbb\xbf' if bom else b'') + ''.join(lines).encode('utf-8')
        if desired != raw:
            changes[path] = desired
    return changes


def install(bundle, *, game=GAME, enable=True, local_appdata=None):
    """Publish the complete service with an installation rollback receipt.

    By default enables only the independent service ESP, preserving all other
    plugin entries/order. Both plugin lists are covered by the same receipt.
    """
    from lighting_lab.session import require_closed
    import quest_native  # Shared installation module path.
    from installation import transact
    require_closed()
    bundle = Path(bundle).resolve(); manifest = _read_json(bundle / 'manifest.json')
    expected = {'CKWTQuestRuntime.esp', 'F4SE/Plugins/CKWTQuestRuntime.dll',
                'Scripts/CKWT_RuntimeAPI.pex', 'Scripts/CKWT_RuntimeService.pex',
                'Scripts/Source/User/CKWT_RuntimeAPI.psc', 'Scripts/Source/User/CKWT_RuntimeService.psc'}
    if manifest.get('schema') != 1 or manifest.get('runtime') != '1.11.240' or set(manifest.get('files', {})) != expected:
        raise ValueError('Unexpected runtime bridge bundle manifest')
    state_path = Path(game) / 'Tools' / 'CKWorldTools' / 'runtime-install-state.json'
    previous_raw = state_path.read_bytes() if state_path.exists() else None
    previous = _read_json(state_path) if previous_raw is not None else None
    if previous is not None and (previous.get('schema') != 1 or set(previous.get('files', {})) != expected):
        raise ValueError('Previous runtime installation ownership record is invalid')
    changes, baseline = {}, {}
    for target, info in manifest['files'].items():
        source = (bundle / info['source']).resolve()
        if not source.is_relative_to(bundle) or _digest(source) != info['sha256']:
            raise ValueError('Runtime bundle asset changed or escaped its folder')
        destination = Path(game) / 'Data' / target
        current = _digest(destination) if destination.exists() else None
        if previous is None:
            if current is not None:
                raise ValueError('Runtime target already exists without an ownership receipt: ' + str(destination))
        elif current != previous['files'][target]:
            raise ValueError('Installed runtime asset changed since publication: ' + str(destination))
        baseline[destination] = current
        changes[destination] = source.read_bytes()
    list_baseline = {}
    if enable:
        local = Path(local_appdata) if local_appdata else Path(os.environ['LOCALAPPDATA']) / 'Fallout4'
        list_baseline = {local/name: (local/name).read_bytes() if (local/name).exists() else None
                         for name in ('Plugins.txt', 'loadorder.txt')}
        changes.update(_enabled_service_lists(local))
    state = {'schema': 1, 'bundle': str(bundle), 'files': {target: info['sha256'] for target, info in manifest['files'].items()}}
    changes[state_path] = (json.dumps(state, indent=2) + '\n').encode('utf-8')
    # Recheck both process ownership and all baselines at the publication boundary.
    require_closed()
    for path, digest in baseline.items():
        if (_digest(path) if path.exists() else None) != digest:
            raise ValueError('Runtime target changed during install preparation: ' + str(path))
    for path, before in list_baseline.items():
        if (path.read_bytes() if path.exists() else None) != before:
            raise ValueError('Plugin list changed during install preparation: ' + str(path))
    if (state_path.read_bytes() if state_path.exists() else None) != previous_raw:
        raise ValueError('Runtime ownership record changed during install preparation')
    receipt = transact(changes, history=ROOT / 'runtime-installs', label='Quest Workshop runtime bridge')
    return {'ok': True, 'status': 'installed', 'receipt': receipt, 'plugin_enabled': enable}


def cli(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('capabilities')
    check = commands.add_parser('inspect'); check.add_argument('quest'); check.add_argument('--timeout', type=float, default=5)
    registration = commands.add_parser('configure'); registration.add_argument('--input', required=True, type=Path)
    compilation = commands.add_parser('build'); compilation.add_argument('--out', required=True, type=Path)
    publish = commands.add_parser('install'); publish.add_argument('--bundle', required=True, type=Path)
    action_parser = commands.add_parser('action'); action_parser.add_argument('quest'); action_parser.add_argument('kind', choices=ACTIONS)
    action_parser.add_argument('--session'); action_parser.add_argument('--stage', type=int); action_parser.add_argument('--alias', type=int)
    action_parser.add_argument('--id')
    action_parser.add_argument('--disposable', action='store_true'); action_parser.add_argument('--timeout', type=float, default=5)
    args = parser.parse_args(argv)
    if args.command == 'capabilities': return capabilities()
    if args.command == 'inspect': return inspect(args.quest, timeout=args.timeout)
    if args.command == 'configure': return configure(args.input)
    if args.command == 'build': return build(args.out)
    if args.command == 'install': return install(args.bundle)
    values = {key: getattr(args, key) for key in ('stage', 'alias', 'id') if getattr(args, key) is not None}
    if args.kind == 'begin_test': values['disposable'] = args.disposable
    return action(args.quest, args.kind, session=args.session, timeout=args.timeout, **values)


if __name__ == '__main__':
    try:
        result = cli()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        result = _error('error', str(error))
    print(json.dumps(result, indent=2, default=str))
    raise SystemExit(0 if result.get('ok') else 1)
