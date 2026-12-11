from pathlib import Path
import hashlib
import json
import sys
import zipfile
import bpy

root = Path(__file__).resolve().parents[1]
archive = root / 'dist' / 'verdant_wrap-1.3.0.zip'
with zipfile.ZipFile(archive) as z:
    assert set(z.namelist()) == {'verdant_wrap/__init__.py', 'verdant_wrap/game.py', 'verdant_wrap/README.md'}
    for name in ('__init__.py', 'game.py'):
        assert z.read('verdant_wrap/' + name) == (root / 'verdant_wrap' / name).read_bytes()
sys.path.insert(0, str(archive))
import verdant_wrap as addon
assert '.zip' in addon.__file__
addon.register()
cube = bpy.context.object
cube.verdant.enabled = True
assert cube.verdant.enabled and len(addon.generated(cube)) == 4
cube.verdant.roots = True
cube.verdant.branches = True
assert {o[addon.TAG] for o in addon.generated(cube)} == {'Vines', 'Leaves', 'Moss', 'Dirt', 'Roots', 'Branches'}
cube.verdant.game_output = True
assert all(len(p.vertices) == 4 for p in next(o for o in addon.generated(cube) if o[addon.TAG] == 'Leaves').data.polygons)
cube.verdant.enabled = False
assert not addon.generated(cube)
addon.unregister()
report = {'zip_verified': True, 'roots_branches_verified': True, 'blender': bpy.app.version_string,
          'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}
(root / 'test-output' / 'package-report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
print('VERDANT_PACKAGE_RESULT=' + json.dumps(report))
