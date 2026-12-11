"""Archive the installed collision update after all required checks pass."""
from pathlib import Path
import ast,hashlib,json,zipfile
root=Path(__file__).resolve().parent
addon=Path.home()/'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/texture_workshop'
files=sorted(p for p in addon.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc')
for path in files:
    if path.suffix=='.py':ast.parse(path.read_text(encoding='utf-8-sig'),filename=str(path))
output=root/'texture_workshop-2.11.1.zip'
with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED) as archive:
    for path in files:archive.write(path,'texture_workshop/'+path.relative_to(addon).as_posix())
with zipfile.ZipFile(output) as archive:
    assert archive.testzip() is None
    for path in files:assert archive.read('texture_workshop/'+path.relative_to(addon).as_posix())==path.read_bytes()
migration=json.loads((root/'migration_report.json').read_text())
report={'addon_version':'2.11.1','archive':str(output),'files':len(files),
        'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
        'installed_nif':migration['nif'],'installed_sha256':migration['sha256'],
        'backup_bundle':migration['bundle'],'runtime_verified':False,
        'collision':'Automatic static triangle collision from the baked mesh'}
(root/'release_report.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
