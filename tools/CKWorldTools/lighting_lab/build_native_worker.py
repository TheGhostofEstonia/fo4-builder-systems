"""Prepare auditable CK generation hosts; native execution remains pilot-gated.

Only copied plugins/configuration/runtime files are left in the host. Stock BA2
hardlinks exist only during ArchiveLease, under a Windows handle that denies
write/delete access to the underlying file through every name. This is storage
isolation, not an OS sandbox or proof of CK's profile/output semantics.
"""
from contextlib import ExitStack
import configparser
import ctypes
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import stat
import sys

from . import GAME
from .build_incremental import read_json, save
import production_build as fap
from game_test.plugin_records import records

CK_SHA256 = '222fd0aad949e76721d85c922ae508ada6816ba2f3e1fc11647c7239c24c2e13'
COMMANDS = {'precombine': '-GeneratePreCombined:', 'previs': '-GeneratePreVisData:'}
OUTPUT_PLUGINS = {'precombine': 'CombinedObjects.esp', 'previs': 'PreVis.esp'}
MAX_PILOT_RECORDS = 100000
MAX_PILOT_CELLS = 64
REMAINING = [
    'Direct CK bootstrap and active PC precombine patch must be observed in this host.',
    'Private CK profile and load-order ownership must be established before launch.',
    'Generated plugin master/FormID linkage, PSG dependency and native NIF/UVD products require readback.',
    'Whole-fixture dependency closure must be validated before incremental native reuse.',
]


def sha256(path):
    # Stock archives can exceed RAM: the existing FAP digest reads a whole file.
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def plain_path(path):
    """Reject junctions/symlinks before resolution, including ancestor redirects."""
    path = Path(os.path.abspath(path))
    for parent in (path, *path.parents):
        try:
            info = parent.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Worker inputs/hosts cannot traverse reparse points: ' + str(parent))
    return path


def relative_name(value):
    if not isinstance(value, str) or not value or any(c in value for c in ':\0<>"|?*'):
        raise ValueError('Expected a relative Windows filename')
    path = PureWindowsPath(value)
    if path.is_absolute() or path.drive or path.root or any(p in ('..', '.') for p in value.replace('\\', '/').split('/')):
        raise ValueError('Relative filenames cannot escape the host')
    if any(not p or p.endswith((' ', '.')) for p in value.replace('\\', '/').split('/')):
        raise ValueError('Ambiguous Windows filename')
    if any(re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', p, re.I) for p in path.parts):
        raise ValueError('Reserved Windows filename')
    return Path(*path.parts)


def tree(root):
    root = plain_path(root)
    if not root.is_dir():
        raise ValueError('Source tree is missing')
    return sorted(plain_path(p) for p in root.rglob('*') if plain_path(p).is_file())


class ReadGuard:
    """No content/attributes/ACL edits; handle sharing prevents concurrent writers."""
    def __init__(self, path):
        self.path = plain_path(path)
        self.handle = None

    def __enter__(self):
        if os.name != 'nt':
            raise OSError('Native archive guards require Windows')
        self.api = ctypes.WinDLL('kernel32', use_last_error=True)
        self.api.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        self.api.CreateFileW.restype = ctypes.c_void_p
        self.api.CloseHandle.argtypes = [ctypes.c_void_p]
        # GENERIC_READ, FILE_SHARE_READ, OPEN_EXISTING. No inherited handle.
        self.handle = self.api.CreateFileW(str(self.path), 0x80000000, 1, None, 3, 0, None)
        if self.handle in (None, ctypes.c_void_p(-1).value):
            self.handle = None
            raise ctypes.WinError(ctypes.get_last_error())
        return self

    def __exit__(self, *unused):
        if self.handle is not None:
            self.api.CloseHandle(self.handle)
            self.handle = None


def pinned(entry, base):
    if set(entry) != {'source', 'destination', 'sha256'} or not re.fullmatch('[0-9a-fA-F]{64}', entry['sha256']):
        raise ValueError('Pinned files need source, destination and SHA256')
    source = plain_path(base / entry['source'])
    if not source.is_file():
        raise ValueError('Pinned source file is missing: ' + str(source))
    return {'source': str(source), 'destination': relative_name(entry['destination']).as_posix(),
            'sha256': entry['sha256'].lower()}


def verify(entry):
    source = plain_path(entry['source'])
    if sha256(source) != entry['sha256']:
        raise ValueError('Pinned source changed: ' + str(source))


def plugin_header(path, *, allow_localized=False):
    header = next(records(path), None)
    if header is None or header.signature != b'TES4' or header.form_id:
        raise ValueError('Invalid plugin TES4 header')
    if header.flags & 0x200 or (header.flags & 0x80 and not allow_localized):
        raise ValueError('Native pilot currently requires nonlocalized, full plugins')
    masters = [value.rstrip(b'\0').decode('ascii') for key, value in header.subs() if key == b'MAST']
    if len(masters) > 253 or len(set(m.lower() for m in masters)) != len(masters):
        raise ValueError('Duplicate or excessive masters')
    for name in masters:
        if relative_name(name).name != name:
            raise ValueError('Master must be a bare filename')
    return masters


def validate_ini(path):
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.read(path, encoding='utf-8-sig')
    if ini.get('General', 'bUseMyGamesDirectory', fallback='').strip() != '0':
        raise ValueError('Worker INI must explicitly disable My Games lookup')
    if ini.get('General', 'SLocalMasterPath', fallback='').strip().replace('\\', '/').lower() != 'data/':
        raise ValueError('Worker INI master path must be relative Data\\')
    # Native archive lists may not silently escape the staged Data folder.
    for section in ini.sections():
        if section.lower() == 'archive':
            for _, value in ini.items(section):
                if '.ba2' in value.lower():
                    for name in value.split(','):
                        if relative_name(name.strip()).name != name.strip():
                            raise ValueError('Worker archive INI must use bare staged archive names')


def prepare(recipe_path, host):
    """Create a fresh, never-reused host. No CK, loader or native tool is started."""
    recipe_path = plain_path(recipe_path)
    recipe = read_json(recipe_path)
    if recipe.get('schema') != 1 or recipe.get('kind') not in COMMANDS:
        raise ValueError('Expected schema 1 native precombine/previs recipe')
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,47}', recipe.get('id', '')):
        raise ValueError('Invalid worker id')
    plugin = recipe.get('plugin', '')
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,47}\.(esm|esp)', plugin, re.I):
        raise ValueError('Native pilot plugin requires a simple full-plugin filename')
    base = recipe_path.parent
    source = plain_path(base / recipe['source_root'])
    host = plain_path(host)
    game = plain_path(GAME)
    if host.exists() or host == game or host.is_relative_to(game) or source == game / 'Data' or source.is_relative_to(game / 'Data'):
        raise ValueError('Use a new host and isolated source tree outside installed Data')
    if host == source or host.is_relative_to(source) or source.is_relative_to(host):
        raise ValueError('Worker host and source tree must be separate')
    runtime = [pinned(item, base) for item in recipe['runtime']]
    masters = [pinned(item, base) for item in recipe['masters']]
    archives = [pinned(item, base) for item in recipe['archives']]
    files = [{'source': str(p), 'destination': 'Data/' + p.relative_to(source).as_posix(), 'sha256': sha256(p)} for p in tree(source)]
    if not files or not (source / plugin).is_file():
        raise ValueError('Owned source plugin is absent')
    if any(Path(entry['destination']).suffix.lower() in ('.esm', '.esp', '.esl') and
           entry['destination'].casefold() != ('Data/' + plugin).casefold() for entry in files):
        raise ValueError('Pilot source_root may contain only its one owned plugin; pin master dependencies separately')
    for entry in runtime:
        if entry['destination'].lower().startswith('data/'):
            raise ValueError('Runtime files cannot replace staged Data')
        if entry['destination'].lower() == 'worker-plan.json':
            raise ValueError('Runtime files cannot replace the worker receipt')
    for entry in masters:
        name = Path(entry['destination'])
        if len(name.parts) != 2 or name.parts[0].lower() != 'data' or name.suffix.lower() not in ('.esm', '.esp'):
            raise ValueError('Master destinations must be Data/<full plugin>')
    for entry in archives:
        name = Path(entry['destination'])
        if len(name.parts) != 2 or name.parts[0].lower() != 'data' or name.suffix.lower() != '.ba2':
            raise ValueError('Archive destinations must be Data/<archive>.ba2')
        if Path(entry['source']).drive.lower() != host.drive.lower():
            raise ValueError('Guarded BA2 hardlinks require the host on the same volume')
    all_entries = runtime + masters + files + archives
    names = [entry['destination'].lower() for entry in all_entries]
    if len(names) != len(set(names)):
        raise ValueError('Case-insensitive staged destination collision')
    blocked = {'data/' + OUTPUT_PLUGINS[recipe['kind']].lower()}
    if any(name in blocked for name in names):
        raise ValueError('Native output names must not exist before this pilot')
    runtime_names = {entry['destination'].lower(): entry for entry in runtime}
    if runtime_names.get('creationkit.exe', {}).get('sha256') != CK_SHA256:
        raise ValueError('Worker requires the exact researched CK 1.11.137 executable')
    if 'creationkit.ini' not in runtime_names:
        raise ValueError('Worker needs a private pinned CreationKit.ini')
    validate_ini(runtime_names['creationkit.ini']['source'])
    if 'creationkitcustom.ini' in runtime_names:
        # Require the isolation overrides in this higher-precedence file too.
        validate_ini(runtime_names['creationkitcustom.ini']['source'])
    available = {Path(entry['destination']).name.lower(): Path(entry['source'])
                 for entry in masters + files if Path(entry['destination']).suffix.lower() in ('.esm', '.esp')}
    dependencies = []
    for name, path in available.items():
        names = [master.lower() for master in plugin_header(path, allow_localized=name != plugin.lower())]
        if any(master not in available for master in names):
            raise ValueError('Incomplete plugin master closure for ' + name)
        dependencies.append({'id': name, 'depends': names})
    master_order = [entry['id'] for entry in fap.order(dependencies)]
    source_masters = plugin_header(source / plugin)
    if not source_masters or source_masters[0].lower() != 'fallout4.esm':
        raise ValueError('Owned pilot must master Fallout4.esm first')
    owned_records = []
    for record in records(source / plugin):
        list(record.subs())  # Boundaries/compression are checked by FAP's reader.
        if record.signature != b'TES4':
            if record.form_id >> 24 != len(source_masters) or record.flags & 0x20:
                raise ValueError('Pilot source must contain only new, undeleted owned records')
            owned_records.append({'type': record.signature.decode('ascii'), 'local_id': record.form_id & 0xffffff})
            if len(owned_records) > MAX_PILOT_RECORDS:
                raise ValueError('Owned fixture exceeds the 100000-record pilot limit')
    if not any(record['type'] == 'CELL' for record in owned_records):
        raise ValueError('Pilot source must own a CELL')
    if sum(record['type'] == 'CELL' for record in owned_records) > MAX_PILOT_CELLS:
        raise ValueError('Owned fixture exceeds the 64-cell pilot limit')
    if len({record['local_id'] for record in owned_records}) != len(owned_records):
        raise ValueError('Duplicate owned FormID in pilot source')
    initial_source = {entry['source']: entry['sha256'] for entry in files}
    tool_paths = [Path(__file__), Path(fap.__file__), Path(sys.modules[records.__module__].__file__),
                  Path(sys.modules[save.__module__].__file__), Path(sys.executable)]
    tools = {str(path.resolve()): sha256(path) for path in tool_paths}
    host.parent.mkdir(parents=True, exist_ok=True)
    with fap.lock(host.parent / (host.name + '.prepare.lock')):
        host.mkdir()  # Fail if another preparer won the name.
        plan = {'schema': 1, 'id': recipe['id'], 'kind': recipe['kind'], 'host': str(host),
            'source_root': str(source), 'recipe': str(recipe_path), 'recipe_sha256': sha256(recipe_path),
            'command': [str(host / 'CreationKit.exe'), COMMANDS[recipe['kind']] + plugin, 'clean', 'all', '1', '1'],
            'command_selection_verified': False,
            'declared_master_dependency_order': master_order,
            'preparation_tools': tools,
            'copied_inputs': runtime + masters + files, 'archives': archives, 'owned_records': owned_records,
            'expected_plugin': 'Data/' + OUTPUT_PLUGINS[recipe['kind']], 'state': 'preparing',
            'native_execution_enabled': False, 'native_build_complete': False, 'remaining': REMAINING}
        try:
            for entry in runtime + masters + files:
                destination = host / relative_name(entry['destination'])
                destination.parent.mkdir(parents=True, exist_ok=True)
                with ReadGuard(entry['source']):
                    verify(entry)
                    shutil.copyfile(entry['source'], destination)
                    if sha256(destination) != entry['sha256']:
                        raise ValueError('Copied input hash mismatch')
            for entry in archives:
                with ReadGuard(entry['source']):
                    verify(entry)
                    with Path(entry['source']).open('rb') as stream:
                        if stream.read(4) != b'BTDX':
                            raise ValueError('Pinned archive is not BA2')
            if {str(p): sha256(p) for p in tree(source)} != initial_source:
                raise ValueError('Source tree changed during worker preparation')
            if any(sha256(path) != expected for path, expected in tools.items()):
                raise ValueError('Preparation tool changed while copying the host')
            identity = {'recipe': plan['recipe_sha256'], 'files': all_entries, 'tools': tools,
                        'command': plan['command'], 'master_order': master_order}
            plan['content_identity'] = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
            plan['state'] = 'prepared_native_pilot_required'
        except BaseException as error:
            plan.update(state='failed', error=str(error))
            raise
        finally:
            save(host / 'worker-plan.json', plan)
    return host / 'worker-plan.json'


class ArchiveLease:
    """Temporary guarded links for a future owned worker; never launches one.

    Caller must retain this context until every owned worker has exited. This
    primitive alone is not a launch API and does not remove the native gate.
    """
    def __init__(self, host, entries):
        self.host = plain_path(host)
        self.entries = entries
        self.stack = ExitStack()
        self.created = []

    def __enter__(self):
        try:
            for entry in self.entries:
                source = plain_path(entry['source'])
                name = relative_name(entry['destination'])
                if len(name.parts) != 2 or name.parts[0].lower() != 'data' or name.suffix.lower() != '.ba2':
                    raise ValueError('Archive lease only accepts Data/<archive>.ba2')
                destination = plain_path(self.host / name)
                if destination.exists() or not destination.parent.is_dir():
                    raise ValueError('Archive destination must be absent inside the prepared host')
                self.stack.enter_context(ReadGuard(source))
                verify(entry)
                os.link(source, destination)
                self.created.append((destination, source, destination.stat().st_ino))
                # NTFS sharing blocks content writes across all hardlinks, but
                # delete/rename sharing is per opened name. Guard both names.
                self.stack.enter_context(ReadGuard(destination))
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *unused):
        self.stack.close()
        for path, source, inode in reversed(self.created):
            # Do not delete a file substituted by somebody else after release.
            if path.exists() and path.stat().st_ino == inode and os.path.samefile(path, source):
                path.unlink()
        self.created.clear()


def cli():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('recipe')
    parser.add_argument('host')
    args = parser.parse_args()
    print(prepare(args.recipe, args.host))


if __name__ == '__main__':
    cli()
