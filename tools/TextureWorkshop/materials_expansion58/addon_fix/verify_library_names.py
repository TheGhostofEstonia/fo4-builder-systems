"""Regression proof for numeric material IDs and existing resolution handling."""
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ADDON = Path.home() / r'AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\texture_workshop'

def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

library = load(ADDON / 'library.py', 'updated_library')
previous = load(HERE / 'before_2.11.2' / 'library.py', 'previous_library')
checks = 0
for prefix in ('100', '107'):
    for suffix, role in {'d': 'color', 'n': 'normal_dx', 's': 'smoothspec', 'g': 'emissive'}.items():
        stem = prefix + '_test_material'
        assert library.classify(Path(stem + '_' + suffix + '.dds')) == (stem, role)
        checks += 1

# Every first-pack filename retains its existing role and family.
first_pack = Path(r'E:\000EXTRACT\UPT_RetroWasteland49')
first_files = list(first_pack.rglob('*.dds'))
assert len(first_files) == 148, len(first_files)
for path in first_files:
    assert library.classify(path) == previous.classify(path), str(path)
    checks += 1

# Existing tagged names, including short DDS suffixes, normalize identically.
for tag in ('2K', '2048', '256', '512', '1024', '4096', '8192', '16384'):
    for suffix in ('basecolor.png', 'normaldx.png', 'roughness.png', 'd.dds', 'n.dds', 's.dds', 'g.dds'):
        for stem in (f'concrete_{tag}_{suffix}', f'{tag}_concrete_{suffix}'):
            path = Path(stem)
            assert library.classify(path) == previous.classify(path), stem
            checks += 1

catalog = json.loads((HERE.parent / 'catalog.json').read_text(encoding='utf-8'))
found, warnings = library.discover(catalog['destination'])
expected = {material['slug'] for material in catalog['materials']}
names = {material['name'] for material in found}
assert len(found) == len(expected) == 58, (len(found), len(expected))
assert names == expected, {'missing': sorted(expected - names), 'extra': sorted(names - expected)}
assert not warnings, warnings
for material in found:
    assert {'color', 'normal_dx', 'smoothspec'} <= material['maps'].keys(), material['name']

result = {'passed': True, 'classification_checks': checks, 'first_pack_dds_unchanged': len(first_files),
          'expansion_discovered': len(found), 'warnings': warnings, 'names': sorted(names),
          'addon_version': '2.11.2', 'live_blender_reloaded': False}
(HERE / 'verification.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
print(json.dumps({key: value for key, value in result.items() if key != 'names'}, indent=2))
