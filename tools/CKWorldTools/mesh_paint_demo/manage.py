"""Publish only owned assets, with exact-byte backups and edit-safe rollback."""
import argparse
import json
import re
import struct
import subprocess
import sys
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parent
GAME = ROOT.parents[2]
sys.path.insert(0, str(ROOT.parent.parent / 'FalloutAnimationPipeline'))
from installation import digest, transact, rollback
from game_test.plugin_records import Record, packed, group, sub, zstr, records


def no_editors():
    output = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout.lower()
    if '"creationkit.exe"' in output or '"fallout4.exe"' in output:
        raise RuntimeError('Close Creation Kit and Fallout 4 before publishing or reverting the demo')


def plugin_bytes(name, bounds):
    tail = b'\0\0\0\0\x83\0\0\0'
    def record(sig, form, fields):
        return Record(sig, form, 0, b''.join(sub(k, v) for k, v in fields), tail)
    header = record(b'TES4', 0, [(b'HEDR', struct.pack('<fII', 1, 1, 0x801)),
                                (b'CNAM', zstr('CK Mesh Paint Demo')),
                                (b'MAST', zstr('Fallout4.esm')), (b'DATA', b'\0' * 8)])
    limits = bounds['min'] + bounds['max']
    if len(limits) != 6 or any(not isinstance(v, int) or not -32768 <= v <= 32767 for v in limits):
        raise ValueError('Asset bounds exceed CK limits; export a smaller mesh section')
    static = record(b'STAT', 0x01000800, [(b'EDID', zstr(name)),
                                        (b'OBND', struct.pack('<6h', *limits)),
                                        (b'MODL', zstr('CKWorldTools\\MeshPaint\\' + name + '.nif')),
                                        (b'DNAM', struct.pack('<4f', 90, 0, 1, 1))])
    return packed(header) + group(b'STAT', 0, packed(static))


def checked_build(manifest_path):
    manifest_path = Path(manifest_path).resolve()
    manifest = json.loads(manifest_path.read_text())
    name = manifest['asset']
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,39}', name):
        raise ValueError('Invalid asset name')
    expected = {manifest['model'], manifest['material'], *manifest['textures']}
    safe = {'Meshes/CKWorldTools/MeshPaint/' + name + '.nif',
            'Materials/CKWorldTools/MeshPaint/' + name + '.bgsm',
            *('Textures/CKWorldTools/MeshPaint/' + name + '/' + name + '_' + c + '.dds' for c in ('d', 'n', 's'))}
    if expected != safe or set(manifest['files']) != safe or not manifest.get('collision_readback'):
        raise ValueError('Unexpected/incomplete asset set; bake the mesh again')
    changes = {}
    for relative, info in manifest['files'].items():
        path = Path(info['source']).resolve()
        if not path.is_relative_to(manifest_path.parent / 'Data') or digest(path) != info['sha256']:
            raise ValueError('Build file changed or escaped its folder: ' + str(path))
        rel = PureWindowsPath(relative)
        changes[GAME / 'Data' / Path(*rel.parts)] = path.read_bytes()
    return manifest, changes


def publish(manifest_path, history=None):
    no_editors()
    manifest, changes = checked_build(manifest_path)
    name = manifest['asset']
    plugin = name + '.esp'
    changes[GAME / 'Data' / plugin] = plugin_bytes(name, manifest['bounds'])
    registry = ROOT / 'installed' / (name + '.json')
    owned = json.loads(registry.read_text())['files'] if registry.is_file() else {}
    import hashlib
    for path, raw in changes.items():
        if path.exists() and digest(path) not in (owned.get(str(path)), hashlib.sha256(raw).hexdigest()):
            raise ValueError('Refusing to replace an unowned or edited file: ' + str(path))
    changes[registry] = json.dumps({'manifest': str(Path(manifest_path).resolve()),
                                   'files': {str(p): hashlib.sha256(data).hexdigest() for p, data in changes.items()}}, indent=2).encode()
    result = transact(changes, history=history or ROOT / 'install-history', label='Mesh Paint ' + name)
    # The generic transaction verifies every written hash; verify plugin parsing too.
    parsed = list(records(GAME / 'Data' / plugin))
    if [r.signature for r in parsed] != [b'TES4', b'STAT'] or parsed[1].editor_id != name:
        rollback(result['receipt'])
        raise ValueError('Plugin readback failed; installation reverted')
    (ROOT / 'latest-install.json').write_text(json.dumps({'receipt': result['receipt'], 'plugin': plugin}, indent=2))
    return {'receipt': result['receipt'], 'plugin': plugin, 'load_order_changed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['publish-demo', 'rollback'])
    parser.add_argument('--receipt', type=Path)
    args = parser.parse_args()
    if args.command == 'publish-demo':
        verification = json.loads((ROOT / 'verification.json').read_text())
        print(json.dumps(publish(verification['manifest']), indent=2))
    else:
        no_editors()
        receipt = args.receipt or Path(json.loads((ROOT / 'latest-install.json').read_text())['receipt'])
        print(json.dumps(rollback(receipt), indent=2))
