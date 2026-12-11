"""Archive the installed addon and verify its source files and release evidence."""
from pathlib import Path
import ast,hashlib,json,zipfile
root=Path(__file__).resolve().parent
addon=Path.home()/'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/texture_workshop'
files=sorted(p for p in addon.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc')
for path in files:
    if path.suffix=='.py':ast.parse(path.read_text(encoding='utf-8-sig'),filename=str(path))
output=root/'texture_workshop-2.11.0.zip'
with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
    for path in files:archive.write(path,'texture_workshop/'+path.relative_to(addon).as_posix())
with zipfile.ZipFile(output) as archive:
    assert archive.testzip() is None
    for path in files:assert archive.read('texture_workshop/'+path.relative_to(addon).as_posix())==path.read_bytes()
report={'addon_version':'2.11.0','archive':str(output),'files':len(files),
        'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
        'installed_nif':json.loads((root/'migration_report.json').read_text())['nif'],
        'validation':['existing_asset_audit.json','adapter_test_report.json','publisher_test_report.json',
                      'integration_report.json','installed_nif_reimport_report.json','live_reload_report.json'],
        'runtime_verified':False,'collision_generated':False}
(root/'release_report.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
