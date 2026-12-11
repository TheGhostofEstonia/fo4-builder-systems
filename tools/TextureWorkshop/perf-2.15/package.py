"""Build and verify texture_workshop-2.15.1.zip plus the companion collision writer; writes delivery-verification.json."""
import ast, hashlib, json, re, shutil
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).parent
VERSION = '2.15.1'
ADDONS = Path.home() / 'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons'
ADDON = ADDONS / 'texture_workshop'
ORIGINAL = ROOT / 'original-2.15.0/texture_workshop'
PACKER = ADDONS / 'io_scene_nifly/pyn/bhk_autopack.py'
PACKER_ORIGINAL = ROOT / 'original-packer/bhk_autopack.py'
sha = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()

files = sorted(p for p in ADDON.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
for path in files + [PACKER]:
    if path.suffix == '.py':
        ast.parse(path.read_text(encoding='utf-8-sig'), str(path))
assert "'version': (2, 15, 1)" in (ADDON / '__init__.py').read_text(encoding='utf-8'), 'bl_info version is not 2.15.1'
archive = ROOT / f'texture_workshop-{VERSION}.zip'
with ZipFile(archive, 'w', ZIP_DEFLATED) as package:
    for path in files:
        package.write(path, 'texture_workshop/' + path.relative_to(ADDON).as_posix())
with ZipFile(archive) as package:
    assert package.testzip() is None
    for path in files:
        assert package.read('texture_workshop/' + path.relative_to(ADDON).as_posix()) == path.read_bytes()

# The collision writer lives in PyNifly, outside the add-on ZIP: ship the installed copy beside it.
companion = ROOT / 'bhk_autopack.py'
shutil.copyfile(PACKER, companion)
assert sha(PACKER_ORIGINAL) == sha(ROOT.parent / 'warped-face-bake-fix/bhk_autopack.fixed.py'), 'packer backup is not the 2.12.1 repair'

changed = sorted(p.relative_to(ADDON).as_posix() for p in files
                 if not (ORIGINAL / p.relative_to(ADDON)).is_file()
                 or (ORIGINAL / p.relative_to(ADDON)).read_bytes() != p.read_bytes())


def results(log):
    """PASS/FAIL lines of one check log in logs/."""
    text = (ROOT / 'logs' / log).read_text(encoding='utf-8', errors='replace')
    return {'passed': len(re.findall(r'^PASS ', text, re.M)), 'failed': len(re.findall(r'^FAIL ', text, re.M))}


def summary(path):
    tests = json.loads(Path(path).read_text())
    return {'passed': sum(t['pass'] for t in tests), 'total': len(tests)}


def interactive(label):
    return json.loads((ROOT / f'benchmark-interactive-{label}.json').read_text())


before, final = interactive('before'), interactive('final')
assert 'error' not in before and 'error' not in final
# 4K regression check: 2.15.0 and 2.15.1 alternated in one session (best of two runs per stage).
four_k = {v: [json.loads((ROOT.parent / f'packed-maps/benchmark-h2h-{v}-{r}.json').read_text()) for r in (1, 2)] for v in ('old', 'new')}
assert all('error' not in r for runs in four_k.values() for r in runs)
assert [r['version'] for r in four_k['old']] == [[2, 15, 0]] * 2 and [r['version'] for r in four_k['new']] == [[2, 15, 1]] * 2
best = {v: {s['stage']: min(x['seconds'] for r in runs for x in r['stages'] if x['stage'] == s['stage']) for s in runs[0]['stages']}
        for v, runs in four_k.items()}

report = {
    'version': VERSION, 'archive': str(archive), 'packaged_files': len(files), 'changed_files': changed,
    'backup': str(ORIGINAL),
    'companion_collision_writer': {'installed': str(PACKER), 'copy': str(companion), 'sha256': sha(PACKER),
                                   'backup': str(PACKER_ORIGINAL), 'backup_sha256': sha(PACKER_ORIGINAL)},
    'byte_identity_checks': {name: results(name + '.log') for name in
                             ('check_packer_identical', 'check_nif_identical', 'check_misc_identical', 'check_export_identical')},
    'map_control_tests': summary(ROOT.parent / 'map-controls/test_map_controls.json'),
    'packed_map_tests': summary(ROOT.parent / 'packed-maps/test_packed_maps.json'),
    'mask_memory_regression': summary(ROOT.parent / 'packed-maps/regression_mask_memory.json'),
    'interactive_benchmark_seconds_2_15_0_vs_2_15_1': {
        'total': [before['total_seconds'], final['total_seconds']],
        'panel_draws_ms': [before['draw_total_ms'], final['draw_total_ms']],
        'stages': {s['stage']: [s['seconds'], next(x['seconds'] for x in final['stages'] if x['stage'] == s['stage'])] for s in before['stages']}},
    'benchmark_4k_seconds_2_15_0_vs_2_15_1': {
        'total': [min(r['total_seconds'] for r in four_k['old']), min(r['total_seconds'] for r in four_k['new'])],
        'stages': {stage: [best['old'][stage], best['new'][stage]] for stage in best['old']}},
}
assert all(r['failed'] == 0 and r['passed'] for r in report['byte_identity_checks'].values())
(ROOT / 'delivery-verification.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=1))
