"""Resolve loose/BA2 assets and inspect NIF/material/DDS dependencies.

The existing CE CLI owns BA2 decompression, including this install's CE LZ4
chunks. Archive selection follows INI lists and active plugin-associated BA2s;
all candidates are retained because mod-manager virtual filesystems can differ.
"""
import configparser
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import struct
import subprocess
import sys

from . import ROOT


def normalized(name, prefix=None):
    path = PureWindowsPath(name)
    if path.anchor or path.drive or '..' in path.parts:
        raise ValueError('Unsafe game-relative asset path: ' + str(name))
    value = str(path).replace('\\', '/').strip('/').casefold()
    if prefix and not value.startswith(prefix + '/'):
        value = prefix + '/' + value
    return value


class Assets:
    def __init__(self, game, names, cache, log=print):
        self.game, self.cache = Path(game), Path(cache)
        self.cache.mkdir(parents=True, exist_ok=True)
        choices = [Path.home() / 'source/ceremake-menu-fix/target/release/ce.exe',
                   self.game / 'Data/F4SE/Plugins/ce.exe']
        self.ce = next((p for p in choices if p.is_file()), None)
        if not self.ce:
            raise ValueError('The CERemake ce.exe BA2 reader is required for archived assets')
        data = self.game / 'Data'
        config = configparser.ConfigParser(strict=False, interpolation=None)
        config.read([self.game / 'Fallout4.ini', Path.home() / 'Documents/My Games/Fallout4/Fallout4.ini',
                     Path.home() / 'Documents/My Games/Fallout4/Fallout4Custom.ini'], encoding='utf-8-sig')
        self.loose_enabled = config.get('Archive', 'bInvalidateOlderFiles', fallback='0').strip() == '1'
        archives = []
        if config.has_section('Archive'):
            for key, value in config.items('Archive'):
                if key in ('sresourceindexfilelist', 'sresourcestartuparchivelist',
                           'sresourcearchivelist', 'sresourcearchivelist2', 'sresourcearchive2list'):
                    archives += [data / n.strip() for n in value.split(',') if n.strip()]
        for name in names:
            archives += sorted(data.glob(Path(name).stem + ' - *.ba2'))
        archives = list(dict.fromkeys(p.resolve() for p in archives if p.is_file()))
        self.archives = [str(p) for p in archives]
        self.entries = {}
        index_dir = ROOT / 'cache/archive-index'
        index_dir.mkdir(parents=True, exist_ok=True)
        for path in archives:
            stat = path.stat()
            token = hashlib.sha256(f'{path}:{stat.st_size}:{stat.st_mtime_ns}'.encode()).hexdigest()
            index = index_dir / (token + '.json')
            if index.exists():
                members = json.loads(index.read_text())
            else:
                log('Indexing ' + path.name)
                result = subprocess.run([str(self.ce), 'ba2', str(path)], capture_output=True, text=True,
                                        check=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                members = result.stdout.splitlines()[1:]
                index.write_text(json.dumps(members), encoding='utf-8')
            for member in members:
                if member.lower().endswith(('.nif', '.bgsm', '.bgem', '.dds')):
                    self.entries.setdefault(normalized(member), []).append((path, member))

    def candidates(self, name):
        name = normalized(name)
        result = [{'archive': str(p), 'member': member} for p, member in self.entries.get(name, [])]
        loose = self.game / 'Data' / name
        if loose.is_file():
            result.append({'loose': str(loose)})
        return result

    def resolve(self, name):
        name = normalized(name)
        candidates = self.candidates(name)
        if not candidates:
            raise FileNotFoundError(name)
        # Explicitly report uncertainty when loose-file invalidation is disabled.
        if candidates[-1].get('loose') and (self.loose_enabled or len(candidates) == 1):
            return Path(candidates[-1]['loose']), candidates
        archived = [c for c in candidates if 'archive' in c]
        selected = archived[-1] if archived else candidates[-1]
        if 'loose' in selected:
            return Path(selected['loose']), candidates
        stat = Path(selected['archive']).stat()
        token = hashlib.sha256(f'{selected}:{stat.st_size}:{stat.st_mtime_ns}'.encode()).hexdigest()
        destination = self.cache / (token + Path(name).suffix)
        if not destination.exists():
            extraction = subprocess.run([str(self.ce), 'ba2', selected['archive'], selected['member'], str(destination)],
                           capture_output=True, text=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if extraction.returncode:
                raise ValueError('BA2 extraction failed: ' + extraction.stderr.strip())
        return destination, candidates


def dds_info(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(148)
    if len(raw) < 128 or raw[:4] != b'DDS ' or struct.unpack_from('<I', raw, 4)[0] != 124:
        raise ValueError('Invalid DDS header')
    height, width = struct.unpack_from('<II', raw, 12)
    mips = max(1, struct.unpack_from('<I', raw, 28)[0])
    fourcc = raw[84:88].decode('ascii', 'replace')
    dxgi = struct.unpack_from('<I', raw, 128)[0] if fourcc == 'DX10' and len(raw) >= 148 else None
    if not width or not height or width > 32768 or height > 32768:
        raise ValueError('Invalid DDS dimensions')
    return {'width': width, 'height': height, 'mips': mips, 'full_mips': math.floor(math.log2(max(width, height))) + 1,
            'fourcc': fourcc, 'dxgi': dxgi, 'bytes': Path(path).stat().st_size}


def audit_assets(game, names, models, output, log=print):
    game, output = Path(game), Path(output)
    resolver = Assets(game, names, output, log)
    pynifly = game / 'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'
    sys.path.insert(0, str(pynifly))
    from pyn.pynifly import NifFile
    from pyn.bgsmaterial import MaterialFile
    result, problems, visited = [], [], set()
    def inspect(name, owner, kind):
        name = normalized(name, kind)
        if name in visited:
            return
        visited.add(name)
        info = {'asset': name, 'referenced_by': owner}
        result.append(info)
        try:
            path, candidates = resolver.resolve(name)
            info['candidates'] = candidates
            info['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
            if name.endswith('.nif'):
                with NifFile(str(path)) as nif:
                    info['shapes'] = []
                    for shape in nif.shapes:
                        material = shape.shader.name
                        info['shapes'].append({'shape': shape.name, 'material': material})
                        if material.lower().endswith(('.bgsm', '.bgem')):
                            if '/' in material:
                                problems.append({'asset': name, 'code': 'native-material-link-separators',
                                    'message': 'Use backslashes in the NIF shader material link. Normalized asset existence does not prove native material binding.',
                                    'shape': shape.name, 'material': material})
                            inspect(material, name, 'materials')
                        else:
                            shape.shader._checked_for_materials = True
                            shape.shader._materials = None
                            for texture in shape.textures.values():
                                if texture:
                                    inspect(texture, name, 'textures')
            elif name.endswith(('.bgsm', '.bgem')):
                material = MaterialFile.Open(str(path))
                if material is None:
                    raise ValueError('Unsupported material signature')
                info['version'] = material.version
                info['textures'] = material.textures
                info['emission'] = {n: getattr(material, n) for n in ('emitEnabled', 'externalEmittance', 'emittanceMult') if hasattr(material, n)}
                for slot, texture in material.textures.items():
                    if texture:
                        inspect(texture, name + ':' + slot, 'materials' if slot == 'RootMaterialPath' else 'textures')
            elif name.endswith('.dds'):
                info.update(dds_info(path))
                if info['mips'] < info['full_mips']:
                    problems.append({'asset': name, 'code': 'incomplete-mips', 'message': 'Mip chain is incomplete; verify authoring intent'})
                if info['mips'] > info['full_mips']:
                    problems.append({'asset': name, 'code': 'invalid-mips', 'message': 'Mip count exceeds texture dimensions'})
        except Exception as error:
            info['error'] = str(error)
            problems.append({'asset': name, 'referenced_by': owner, 'code': 'asset-unresolved', 'message': str(error)})
    for model in models:
        inspect(model, 'CELL base object MODL', 'meshes')
    return {'entries': result, 'findings': problems, 'archives': resolver.archives,
            'loose_invalidation_enabled': resolver.loose_enabled,
            'limits': ['Archive precedence follows INI lists and active plugin-associated names; virtual mod-manager mounts must already be deployed.',
                       'Material swaps, conditional objects and dynamically replaced materials require runtime inspection.',
                       'Format/channel intent is reported, not automatically converted. Existing material parser is permissive about newer fields.']}
