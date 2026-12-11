"""Validate and stage official renderer packages; install only with the game closed."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import time
import uuid
import zipfile

from . import GAME, ROOT, TOOLS
from installation import transact, digest
from test_session import running_games

PACKAGES = {
    'FO4CommunityShaders-v0.5.1.zip': '50a42b26a2e40cb7f5a97f5ee8ac594ddd1482f182abbf03530b2aa751def5a1',
    'DearModdingUI-0.2.2-release.zip': 'ce520670323736155cc8db5498ed3cc1d6cac53dacfc073f2b16e06eb14f751a',
}


def stage(packages):
    output = ROOT / 'renderer' / (time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
    output.mkdir(parents=True)
    files = {}
    for name, expected in PACKAGES.items():
        archive = Path(packages) / name
        if digest(archive) != expected:
            raise ValueError('Official package hash differs from the reviewed download: ' + name)
        with zipfile.ZipFile(archive) as source:
            for item in source.infolist():
                rel = PurePosixPath(item.filename)
                if rel.is_absolute() or '..' in rel.parts or '\\' in item.filename or ':' in item.filename:
                    raise ValueError('Unsafe package path')
                if item.is_dir() or item.filename.endswith('.pdb'):
                    continue
                if rel.parts[0] not in ('F4SE', 'Shaders', 'Meshes', 'Textures', 'Interface'):
                    if item.filename not in ('LICENSE', 'EXCEPTIONS.md'):
                        continue
                    rel = PurePosixPath('F4SE/Plugins/FO4CommunityShaders/Licenses') / item.filename
                raw = source.read(item)
                destination = output / 'Data' / Path(*rel.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)
                if str(rel) in files and files[str(rel)] != hashlib.sha256(raw).hexdigest():
                    raise ValueError('Packages contain conflicting destinations')
                destination.write_bytes(raw)
                files[str(rel)] = hashlib.sha256(raw).hexdigest()
    plan = {'schema': 1, 'stage': str(output.resolve()), 'packages': PACKAGES, 'files': files}
    (output / 'plan.json').write_text(json.dumps(plan, indent=2))
    return output / 'plan.json'


def display_mode(raw):
    """Change only the two display keys; preserve the rest of the user's INI."""
    text = raw.decode('utf-8-sig')
    section = re.search(r'(?im)^\[Display\]\s*$', text)
    if not section:
        raise ValueError('No Display section in Fallout4Prefs.ini')
    next_section = re.search(r'(?m)^\[', text[section.end():])
    end = section.end()+next_section.start() if next_section else len(text)
    block = text[section.end():end]
    for key, value in (('bFull Screen', '0'), ('bBorderless', '1')):
        pattern = r'(?im)^' + re.escape(key) + r'\s*=.*$'
        if re.search(pattern, block):
            block = re.sub(pattern, key+'='+value, block)
        else:
            block += '\n'+key+'='+value+'\n'
    return (text[:section.end()] + block + text[end:]).encode('utf-8')


def install(plan_path, preset='diagnostics'):
    if preset not in ('diagnostics', 'lighting'):
        raise ValueError('Choose diagnostics or lighting')
    if running_games():
        raise RuntimeError('Close Fallout 4 before installing the renderer')
    if (GAME / 'd3d11.dll').exists() or (GAME / 'enbseries.ini').exists():
        raise ValueError('Resolve the existing ENB/D3D11 wrapper before installing Community Shaders')
    plan_path = Path(plan_path).resolve()
    if not plan_path.is_relative_to((ROOT / 'renderer').resolve()):
        raise ValueError('Expected a staged renderer package')
    plan = json.loads(plan_path.read_text())
    changes = {}
    registry = ROOT / 'renderer-installed.json'
    owned = json.loads(registry.read_text()).get('files', {}) if registry.exists() else {}
    for relative, expected in plan['files'].items():
        rel = PurePosixPath(relative)
        if rel.is_absolute() or '..' in rel.parts or rel.parts[0] not in ('F4SE', 'Shaders', 'Meshes', 'Textures', 'Interface'):
            raise ValueError('Unsafe renderer destination')
        source = (plan_path.parent / 'Data' / Path(*rel.parts)).resolve()
        if not source.is_relative_to(plan_path.parent) or digest(source) != expected:
            raise ValueError('Staged renderer file changed')
        target = GAME / 'Data' / Path(*rel.parts)
        if target.exists() and digest(target) not in (expected, owned.get(str(target))):
            raise ValueError('Renderer would replace an unowned or edited file: ' + str(target))
        changes[target] = source.read_bytes()
    config = GAME / 'Data/F4SE/Plugins/FO4CommunityShaders/FO4CommunityShaders.toml'
    if config.exists() and digest(config) != owned.get(str(config)):
        raise ValueError('Preserve the existing Community Shaders configuration before replacing it')
    active = ['PerformanceOverlay', 'CSEditor']
    if preset == 'lighting':
        active += ['ScreenSpaceShadows', 'Skylighting', 'LightLimitFix']
    settings = '# CKWorldTools controlled evaluation; unlisted features remain inactive.\n'
    settings += '\n'.join(f'\n[features.{name}]\nload = true\n' for name in active)
    settings += '\n# Enable RenderDoc explicitly only for capture sessions.\n[features.RenderDoc]\nload = false\n'
    changes[config] = settings.encode()
    prefs = Path.home() / 'Documents/My Games/Fallout4/Fallout4Prefs.ini'
    changes[prefs] = display_mode(prefs.read_bytes())
    hashes = {str(path): hashlib.sha256(raw).hexdigest() for path, raw in changes.items()}
    changes[registry] = json.dumps({'plan': str(plan_path), 'preset': preset, 'files': hashes}, indent=2).encode()
    return transact(changes, history=TOOLS / 'install-history', label='Community Shaders ' + preset)


def configure_renderdoc(archive):
    """Install the reviewed portable debugger without changing Windows registration."""
    archive = Path(archive)
    if digest(archive) != 'b51712e58d40066b34ca30c7869d15f72e4b5c001b2d92232f6783a636d5a3c1':
        raise ValueError('RenderDoc package differs from the official 1.47 download reviewed here')
    destination = Path.home() / 'Tools/RenderDoc_1.47_64'
    changes = {}
    with zipfile.ZipFile(archive) as source:
        for item in source.infolist():
            rel = PurePosixPath(item.filename)
            if rel.is_absolute() or '..' in rel.parts or '\\' in item.filename or ':' in item.filename:
                raise ValueError('Unsafe RenderDoc package path')
            if rel.parts[0] != 'RenderDoc_1.47_64':
                raise ValueError('Unexpected RenderDoc package root')
            if item.is_dir():
                continue
            target = destination / Path(*rel.parts[1:])
            raw = source.read(item)
            if target.exists() and digest(target) != hashlib.sha256(raw).hexdigest():
                raise ValueError('Refusing to overwrite an edited portable tool: ' + str(target))
            changes[target] = raw
    config = GAME / 'Data/F4SE/Plugins/FO4CommunityShaders/FO4CommunityShaders.toml'
    text = config.read_text(encoding='utf-8')
    section = re.search(r'(?m)^\[features.RenderDoc.settings\]\s*$', text)
    if not section:
        raise ValueError('Initialize Community Shaders before configuring RenderDoc')
    block_end = re.search(r'(?m)^\[', text[section.end():])
    end = section.end()+block_end.start() if block_end else len(text)
    block = text[section.end():end]
    for key, value in [('dll_path', str(destination / 'renderdoc.dll')),
                       ('capture_folder', str(ROOT / 'runs/renderdoc-captures'))]:
        pattern = r'(?m)^#?\s*' + key + r'\s*=.*$'
        line = key + ' = ' + json.dumps(value)
        block = re.sub(pattern, lambda _: line, block) if re.search(pattern, block) else block+'\n'+line+'\n'
    changes[config] = (text[:section.end()]+block+text[end:]).encode('utf-8')
    return transact(changes, history=TOOLS / 'install-history', label='Community Shaders RenderDoc runtime')
