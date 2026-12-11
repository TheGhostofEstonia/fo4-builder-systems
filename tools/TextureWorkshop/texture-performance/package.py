import ast, json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).parent
ADDON = Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/texture_workshop'
files = sorted(p for p in ADDON.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
for path in files:
    if path.suffix == '.py':
        ast.parse(path.read_text(encoding='utf-8-sig'), str(path))
archive = ROOT / 'texture_workshop-2.13.0.zip'
with ZipFile(archive, 'w', ZIP_DEFLATED) as package:
    for path in files:
        package.write(path, 'texture_workshop/' + path.relative_to(ADDON).as_posix())
with ZipFile(archive) as package:
    assert package.testzip() is None
    for path in files:
        assert package.read('texture_workshop/' + path.relative_to(ADDON).as_posix()) == path.read_bytes()
original = ROOT / 'original-2.12.3'
changed = sorted(p.relative_to(ADDON).as_posix() for p in files
                 if not (original / p.relative_to(ADDON)).is_file()
                 or (original / p.relative_to(ADDON)).read_bytes() != p.read_bytes())
tests = json.loads((ROOT / 'test_mask_memory.json').read_text())
scene = json.loads((ROOT / 'verify_scene.json').read_text())
report = {'version': '2.13.0', 'archive': str(archive), 'packaged_files': len(files), 'changed_files': changed,
          'unit_tests': {'passed': sum(t['pass'] for t in tests), 'total': len(tests)},
          'scene': {'file': scene['file'], 'optimize': scene['optimize'], 'compare': scene['compare'],
                    'exact_restore': scene['exact_restore']},
          'backup': str(original)}
(ROOT / 'delivery-verification.json').write_text(json.dumps(report, indent=2))
print(json.dumps({'archive': str(archive), 'files': len(files), 'changed': changed}, indent=1))
