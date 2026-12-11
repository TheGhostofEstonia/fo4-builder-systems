"""Verify the distributed ZIP itself, without writing user add-on preferences."""
from pathlib import Path
import hashlib
import json
import sys
import zipfile
import bpy

root = Path(__file__).resolve().parents[1]
archive = root / 'dist' / 'fo4_auto_collision-1.1.0.zip'
with zipfile.ZipFile(archive) as z:
    assert set(z.namelist()) == {'fo4_auto_collision/__init__.py', 'fo4_auto_collision/reduce.py',
                                 'fo4_auto_collision/README.md'}
    for name in ('__init__.py', 'reduce.py'):
        assert z.read('fo4_auto_collision/' + name) == (root / 'fo4_auto_collision' / name).read_bytes()
sys.path.insert(0, str(archive))
import fo4_auto_collision as addon
assert '.zip' in addon.__file__
addon.register()
cube = bpy.context.object
cube.f4ac.enabled = True
assert cube.f4ac.enabled and len(addon.generated_for(cube)) == 1
assert cube.f4ac.triangles == 12
assert addon.exporter_module() is None
try:
    addon.export_nif(cube, bpy.context, str(root / 'test-output' / 'should-not-export.nif'))
    raise AssertionError('Missing exporter must be refused')
except ValueError as exc:
    assert 'PyNifly 29.1.0' in str(exc)
cube.f4ac.enabled = False
assert not addon.generated_for(cube)
addon.unregister()
report = {'zip_verified': True, 'zip_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
          'blender': bpy.app.version_string, 'missing_exporter_refused': True}
(root / 'test-output' / 'package-report.json').write_text(json.dumps(report, indent=2), encoding='utf8')
print('F4AC_PACKAGE_RESULT=' + json.dumps(report))
