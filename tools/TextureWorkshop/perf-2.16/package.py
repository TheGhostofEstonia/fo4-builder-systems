"""Build and verify texture_workshop-2.16.0.zip; writes delivery-verification.json from the logs in logs/."""
import ast, hashlib, json, re
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).parent
VERSION = '2.16.0'
ADDONS = Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'
ADDON = ADDONS / 'texture_workshop'
ORIGINAL = ROOT / 'original-2.15.1/texture_workshop'
PACKER = ADDONS / 'io_scene_nifly/pyn/bhk_autopack.py'
sha = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()

files = sorted(p for p in ADDON.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
for path in files:
    if path.suffix == '.py':
        ast.parse(path.read_text(encoding='utf-8-sig'), str(path))
assert "'version': (2, 16, 0)" in (ADDON / '__init__.py').read_text(encoding='utf-8'), 'bl_info version is not 2.16.0'
archive = ROOT / f'texture_workshop-{VERSION}.zip'
with ZipFile(archive, 'w', ZIP_DEFLATED) as package:
    for path in files:
        package.write(path, 'texture_workshop/' + path.relative_to(ADDON).as_posix())
with ZipFile(archive) as package:
    assert package.testzip() is None
    for path in files:
        assert package.read('texture_workshop/' + path.relative_to(ADDON).as_posix()) == path.read_bytes()

# The PyNifly collision writer did not change in this round: the 2.15.1 companion is still current.
assert sha(PACKER) == sha(ROOT / 'original-packer-2.15.1/bhk_autopack.py') == sha(ROOT.parent / 'perf-2.15/bhk_autopack.py')

changed = sorted(p.relative_to(ADDON).as_posix() for p in files
                 if not (ORIGINAL / p.relative_to(ADDON)).is_file()
                 or (ORIGINAL / p.relative_to(ADDON)).read_bytes() != p.read_bytes())


def log(name):
    return (ROOT / 'logs' / f'{name}.log').read_text(encoding='utf-8', errors='replace')


def results(name):
    """PASS/FAIL lines and exit code of one suite log."""
    text = log(name)
    return {'passed': len(re.findall(r'^PASS', text, re.M)), 'failed': len(re.findall(r'^FAIL', text, re.M)),
            'exit': int(re.findall(r'^EXIT (\d+)', text, re.M)[-1])}


def counted(name, pattern):
    """Suites that print a 'passed / total' summary instead of PASS lines."""
    text = log(name); passed, total = map(int, re.findall(pattern, text)[-1])
    return {'passed': passed, 'total': total, 'exit': int(re.findall(r'^EXIT (\d+)', text, re.M)[-1])}


suites = {name: results(name) for name in (
    'map-controls_test_map_controls', 'map-controls_smoke_ui', 'collision-export-upgrade_test_collision_helper',
    'perf-2.15_check_nif_identical', 'perf-2.15_check_misc_identical', 'perf-2.15_check_packer_identical',
    'perf-2.16_check_export_identical', 'perf-2.16_check_mask_identical')}
suites['packed-maps_test_packed_maps'] = counted('packed-maps_test_packed_maps', r'"passed": (\d+),\s*"total": (\d+)')
suites['packed-maps_regression_mask_memory'] = counted('packed-maps_regression_mask_memory', r'MASK_MEMORY_TESTS (\d+) / (\d+)')
suites['packed-maps_check_slot_map'] = {'identical': 'identical' in log('packed-maps_check_slot_map'),
                                        'exit': results('packed-maps_check_slot_map')['exit']}
suites['collision-export-upgrade_test_collision_integration'] = {
    'ok': '"ok": true' in log('collision-export-upgrade_test_collision_integration'),
    'exit': results('collision-export-upgrade_test_collision_integration')['exit']}
for name, r in suites.items():
    assert r['exit'] == 0 and r.get('failed', 0) == 0 and r.get('passed', 1) == r.get('total', r.get('passed', 1)) \
        and r.get('identical', True) and r.get('ok', True) and (r.get('passed', 1) > 0), (name, r)

export_times = [tuple(map(float, m)) for m in re.findall(r'^PASS .*\(old ([\d.]+)s, new ([\d.]+)s\)', log('perf-2.16_check_export_identical'), re.M)]
mask_stats = re.findall(r'^PASS optimise stats identical (.*)$', log('perf-2.16_check_mask_identical'), re.M)


def interactive(label):
    data = json.loads((ROOT / f'benchmark-interactive-{label}.json').read_text())
    assert 'error' not in data and not any(s.get('error') for s in data['stages']), label
    return data


old, new = interactive('baseline-2.15.1'), interactive('final-2.16')
report = {
    'version': VERSION, 'archive': str(archive), 'packaged_files': len(files), 'changed_files': changed,
    'backup': str(ORIGINAL),
    'collision_writer_unchanged': {'installed': str(PACKER), 'sha256': sha(PACKER)},
    'suites': suites,
    'export_stack_seconds_2_15_1_vs_2_16_0': export_times,
    'mask_optimise_stats': mask_stats,
    'interactive_benchmark_seconds_2_15_1_vs_2_16_0': {
        'note': 'same session, back to back; 2.15.1 loaded from original-2.15.1',
        'total': [old['total_seconds'], new['total_seconds']],
        'panel_draws_ms': [old['draw_total_ms'], new['draw_total_ms']],
        'stages': {s['stage']: [s['seconds'], next(x['seconds'] for x in new['stages'] if x['stage'] == s['stage'])] for s in old['stages']}},
}
(ROOT / 'delivery-verification.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=1))
