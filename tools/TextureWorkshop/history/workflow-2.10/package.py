from pathlib import Path
import zipfile,hashlib,json,ast
root=Path(__file__).parent
addon=Path(r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\texture_workshop')
files=[p for p in addon.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
for path in files:
    if path.suffix=='.py':ast.parse(path.read_text(encoding='utf-8-sig'),filename=str(path))
archive=root/'texture_workshop-2.10.0.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for path in files:z.write(path,Path('texture_workshop')/path.relative_to(addon))
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    assert all(z.read((Path('texture_workshop')/p.relative_to(addon)).as_posix())==p.read_bytes() for p in files)
report={name:json.loads((root/name).read_text()) for name in ('verification.json','case-verification.json','stroke-verification.json','export-verification.json','live-verification.json')}
report['package']={'path':str(archive),'files':len(files),'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'installed_bytes_match':True}
(root/'delivery-verification.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report['package']))
