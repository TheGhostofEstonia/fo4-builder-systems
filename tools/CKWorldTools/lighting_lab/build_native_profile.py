"""Worker-only CK import redirection; never patches the installed executable."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import struct

from . import GAME
from .build_native_worker import CK_SHA256, plain_path, ReadGuard, sha256
from .build_incremental import read_json, save

SHELL_EXPORTS = {'ShellExecuteA', 'SHFileOperationA', 'SHGetDesktopFolder',
    'SHGetFolderPathA', 'ShellExecuteW', 'DragQueryFileA', 'ShellExecuteExA',
    'SHBrowseForFolderA', 'SHGetPathFromIDListA', 'SHGetMalloc'}


def redirect_import(raw):
    """Locate the import through PE headers, with exact artifact/import checks."""
    if hashlib.sha256(raw).hexdigest() != CK_SHA256:
        raise ValueError('Profile patch requires exact researched CK 1.11.137')
    pe, = struct.unpack_from('<I', raw, 0x3c)
    if raw[:2] != b'MZ' or raw[pe:pe+4] != b'PE\0\0':
        raise ValueError('Invalid CK PE')
    machine, count = struct.unpack_from('<HH', raw, pe+4)
    optsize, = struct.unpack_from('<H', raw, pe+20)
    magic, = struct.unpack_from('<H', raw, pe+24)
    if machine != 0x8664 or magic != 0x20b:
        raise ValueError('Expected AMD64 PE32+')
    sections = [struct.unpack_from('<IIII', raw, pe+24+optsize+40*i+8) for i in range(count)]
    def offset(rva):
        for _, address, size, start in sections:
            if address <= rva < address+size:
                return start+rva-address
        raise ValueError('Import RVA outside file')
    def string(rva):
        at = offset(rva)
        end = raw.index(b'\0', at, min(at+4096, len(raw)))
        return raw[at:end].decode('ascii')
    rva, size = struct.unpack_from('<II', raw, pe+24+120)
    start = offset(rva)
    matches = []
    for index in range(min(1024, size//20)):
        names, _, _, dll, iat = struct.unpack_from('<5I', raw, start+20*index)
        if not any((names, dll, iat)):
            break
        if string(dll).lower() == 'shell32.dll':
            functions = []
            for item in range(65536):
                name, = struct.unpack_from('<Q', raw, offset(names or iat)+8*item)
                if not name:
                    break
                if name & (1 << 63):
                    raise ValueError('Unexpected ordinal SHELL32 import')
                functions.append(string(name+2))
            if set(functions) != SHELL_EXPORTS or len(functions) != len(SHELL_EXPORTS):
                raise ValueError('Unexpected CK SHELL32 import set')
            matches.append(offset(dll))
    if len(matches) != 1:
        raise ValueError('Expected exactly one SHELL32 import descriptor')
    at = matches[0]
    before = raw[at:at+12]
    if before.lower() != b'shell32.dll\0':
        raise ValueError('Unexpected import string size')
    after = b'CKWPROF.dll\0'  # Same size; preserve the original 12-byte allocation.
    changed = raw[:at] + after + raw[at+12:]
    if len(changed) != len(raw):
        raise AssertionError('Import patch changed image length')
    return changed, {'offset': at, 'before_hex': before.hex(), 'after_hex': after.hex(),
                     'original_sha256': CK_SHA256, 'derived_sha256': hashlib.sha256(changed).hexdigest()}


def configure(host, proxy, expected_proxy_sha256):
    """Finish a newly prepared private host, without starting any process."""
    host, proxy = plain_path(host), plain_path(proxy)
    game = plain_path(GAME)
    if host == game or host.is_relative_to(game):
        raise ValueError('Profile configuration cannot modify the live game installation')
    plan = read_json(host/'worker-plan.json')
    if plain_path(plan['host']) != host or plan['state'] != 'prepared_native_pilot_required':
        raise ValueError('Expected a newly prepared native host')
    if plan.get('profile') or (host/'CKWPROF.dll').exists() or (host/'Profile').exists():
        raise ValueError('Private profile already exists')
    executable = host/'CreationKit.exe'
    if os.path.samefile(executable, game/'CreationKit.exe'):
        raise ValueError('Worker executable aliases the installed CK')
    with ReadGuard(proxy):
        if sha256(proxy) != expected_proxy_sha256:
            raise ValueError('Profile proxy hash changed')
        shutil.copyfile(proxy, host/'CKWPROF.dll')
    with ReadGuard(executable):
        raw = executable.read_bytes()
        changed, receipt = redirect_import(raw)
    # Only the newly prepared, copied executable is replaced. Keep original bytes.
    backup = host/'CreationKit.original.exe'
    with backup.open('xb') as stream:
        stream.write(raw)
    temporary = host/'CreationKit.profile-tmp'
    with temporary.open('xb') as stream:
        stream.write(changed)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, executable)
    local = host/'Profile'/'Local'/'Fallout4'
    documents = host/'Profile'/'Documents'
    local.mkdir(parents=True)
    documents.mkdir(parents=True)
    (host/'Profile'/'Temp').mkdir()
    plugin = Path(plan['command'][1].split(':', 1)[1]).name
    order = [Path(name).name for name in plan['declared_master_dependency_order']]
    # The command line names the source; these private files are explicitly scoped.
    (local/'Plugins.txt').write_text('\n'.join('*'+name for name in order)+'\n', encoding='ascii')
    (local/'loadorder.txt').write_text('\n'.join(order)+'\n', encoding='ascii')
    receipt.update(proxy_sha256=sha256(host/'CKWPROF.dll'), proxy_source=str(proxy),
        redirected_calls=[{'api': 'SHGetFolderPathA', 'csidl': 28, 'token': 0, 'flags': 0},
                          {'api': 'SHGetFolderPathA', 'csidl': 5, 'token': 0, 'flags': 0}],
        private_local=str(local), private_documents=str(documents), source_plugin=plugin,
        other_calls='forwarded to system SHELL32; this is not an OS sandbox',
        native_runtime_accepted=False)
    plan['profile'] = receipt
    receipt['tools'] = {str(path): sha256(path) for path in (
        Path(__file__), Path(__file__).with_name('build_native_process.py'),
        Path(__file__).with_name('build_native_pilot.py'),
        Path(__file__).with_name('build_native_phases.py'),
        Path(__file__).with_name('build_native_previs_patch.py'))}
    save(host/'worker-plan.json', plan)
    return receipt
