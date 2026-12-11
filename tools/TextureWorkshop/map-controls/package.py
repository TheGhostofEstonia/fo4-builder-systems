"""Build and verify texture_workshop-2.15.0.zip from the installed add-on; writes delivery-verification.json."""
import ast, json, shutil
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).parent
VERSION = '2.15.0'
ADDON = Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/texture_workshop'
ORIGINAL = ROOT / 'original-2.14.0/texture_workshop'
files = sorted(p for p in ADDON.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
for path in files:
    if path.suffix == '.py':
        ast.parse(path.read_text(encoding='utf-8-sig'), str(path))
init = (ADDON / '__init__.py').read_text(encoding='utf-8')
assert "'version': (2, 15, 0)" in init, 'bl_info version is not 2.15.0'
archive = ROOT / f'texture_workshop-{VERSION}.zip'
with ZipFile(archive, 'w', ZIP_DEFLATED) as package:
    for path in files:
        package.write(path, 'texture_workshop/' + path.relative_to(ADDON).as_posix())
with ZipFile(archive) as package:
    assert package.testzip() is None
    for path in files:
        assert package.read('texture_workshop/' + path.relative_to(ADDON).as_posix()) == path.read_bytes()
shutil.copyfile(ADDON / 'MAP_CONTROLS.md', ROOT / 'MAP_CONTROLS.md')  # readable copy beside the tests
changed = sorted(p.relative_to(ADDON).as_posix() for p in files
                 if not (ORIGINAL / p.relative_to(ADDON)).is_file()
                 or (ORIGINAL / p.relative_to(ADDON)).read_bytes() != p.read_bytes())


def summary(path):
    tests = json.loads(Path(path).read_text())
    return {'passed': sum(t['pass'] for t in tests), 'total': len(tests)}


report = {'version': VERSION, 'archive': str(archive), 'packaged_files': len(files), 'changed_files': changed,
          'map_control_tests': summary(ROOT / 'test_map_controls.json'),
          'packed_map_tests': summary(ROOT.parent / 'packed-maps/test_packed_maps.json'),
          'mask_memory_regression': summary(ROOT.parent / 'packed-maps/regression_mask_memory.json'),
          'documentation': str(ROOT / 'MAP_CONTROLS.md'), 'backup': str(ORIGINAL)}
(ROOT / 'delivery-verification.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=1))
