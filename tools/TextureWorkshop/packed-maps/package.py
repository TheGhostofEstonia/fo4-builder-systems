import ast, json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).parent
VERSION = '2.14.0'
ADDON = Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/texture_workshop'
files = sorted(p for p in ADDON.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
for path in files:
    if path.suffix == '.py':
        ast.parse(path.read_text(encoding='utf-8-sig'), str(path))
archive = ROOT / f'texture_workshop-{VERSION}.zip'
with ZipFile(archive, 'w', ZIP_DEFLATED) as package:
    for path in files:
        package.write(path, 'texture_workshop/' + path.relative_to(ADDON).as_posix())
with ZipFile(archive) as package:
    assert package.testzip() is None
    for path in files:
        assert package.read('texture_workshop/' + path.relative_to(ADDON).as_posix()) == path.read_bytes()
original = ROOT / 'original-2.13.2'
changed = sorted(p.relative_to(ADDON).as_posix() for p in files
                 if not (original / p.relative_to(ADDON)).is_file()
                 or (original / p.relative_to(ADDON)).read_bytes() != p.read_bytes())
def summary(name):
    tests = json.loads((ROOT / name).read_text())
    return {'passed': sum(t['pass'] for t in tests), 'total': len(tests)}
report = {'version': VERSION, 'archive': str(archive), 'packaged_files': len(files), 'changed_files': changed,
          'packed_map_tests': summary('test_packed_maps.json'),
          'mask_memory_regression': summary('regression_mask_memory.json'),
          'backup': str(original)}
baseline = ROOT / 'baseline-2.14.0/texture_workshop'
report['performance_changed_files'] = sorted(p.relative_to(ADDON).as_posix() for p in files
                                             if (baseline / p.relative_to(ADDON)).read_bytes() != p.read_bytes())
before, after = (json.loads((ROOT / f'benchmark-{label}.json').read_text()) for label in ('baseline', 'optimised'))
assert 'error' not in before and 'error' not in after
seconds = {s['stage']: s['seconds'] for s in after['stages']}
report['benchmark_4k'] = {'total_seconds': [before['total_seconds'], after['total_seconds']],
                          'stages': {s['stage']: [s['seconds'], seconds[s['stage']]] for s in before['stages']}}
(ROOT / 'delivery-verification.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=1))
