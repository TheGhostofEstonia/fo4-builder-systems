"""2.13.1: version bump, guide note, package zip, delivery report."""
import ast, json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).parent
ADDON = Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/texture_workshop'

init = ADDON / '__init__.py'
b = init.read_bytes()
if b"(2, 13, 0)" in b:
    init.write_bytes(b.replace(b"(2, 13, 0)", b"(2, 13, 1)"))
guide = ADDON / 'USER_GUIDE.txt'
t = guide.read_bytes().decode('utf-8')
if '2.13.1:' not in t:
    t = t.replace('TEXTURE WORKSHOP 2.13.0 | Blender 5.x\r\n\r\n',
                  'TEXTURE WORKSHOP 2.13.1 | Blender 5.x\r\n\r\n'
                  '2.13.1: Fallout export bundles stay small. baked_mesh.blend now references the bundle\'s own\r\n'
                  'DDS maps (relative paths, so bundles can be moved) instead of packing a second copy; a 4K\r\n'
                  'export dropped from about 66 MB to under 3 MB. Maps Blender can only read through its decode\r\n'
                  'cache stay packed.\r\n\r\n', 1)
    assert '2.13.1:' in t
    guide.write_bytes(t.encode('utf-8'))

files = sorted(p for p in ADDON.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
for path in files:
    if path.suffix == '.py':
        ast.parse(path.read_text(encoding='utf-8-sig'), str(path))
archive = ROOT / 'texture_workshop-2.13.1.zip'
with ZipFile(archive, 'w', ZIP_DEFLATED) as z:
    for path in files:
        z.write(path, 'texture_workshop/' + path.relative_to(ADDON).as_posix())
with ZipFile(archive) as z:
    assert z.testzip() is None
    for path in files:
        assert z.read('texture_workshop/' + path.relative_to(ADDON).as_posix()) == path.read_bytes()
orig = ROOT / 'original-2.13.0'
changed = sorted(p.relative_to(ADDON).as_posix() for p in files
                 if not (orig / p.relative_to(ADDON)).is_file() or (orig / p.relative_to(ADDON)).read_bytes() != p.read_bytes())
test = json.loads((ROOT / 'report.json').read_text())
(ROOT / 'delivery-verification.json').write_text(json.dumps({
    'version': '2.13.1', 'archive': str(archive), 'packaged_files': len(files), 'changed_files': changed,
    'export_test': {'passed': sum(c['pass'] for c in test['checks']), 'total': len(test['checks']),
                    'bundle_blend_mb': {'full_stack': test['full_stack']['mb'], 'high_to_low': test['high_to_low']['mb']}},
    'backup': str(orig)}, indent=2))
print(json.dumps({'archive': str(archive), 'changed': changed}, indent=1))
