from pathlib import Path
import zipfile,json,hashlib

root=Path(__file__).parent
addon=Path(r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\texture_workshop')
manifest=json.loads((root/'manifest.json').read_text())
assert len(manifest['stencils'])==19
for record in manifest['stencils']:
    installed=addon/'assets'/'stencils'/record['file']
    assert hashlib.sha256(installed.read_bytes()).hexdigest()==record['sha256']
with zipfile.ZipFile(root/'material-stencils-19.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for path in (root/'stencils').glob('*.png'): archive.write(path,'stencils/'+path.name)
    for name in ('manifest.json','STENCIL_GUIDE.txt','contact-sheet.png','generate_stencils.py','RESEARCH.txt'):
        archive.write(root/name,name)
with zipfile.ZipFile(root/'texture_workshop-2.3.0.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(addon.rglob('*')):
        if path.is_file() and '__pycache__' not in path.parts: archive.write(path,'texture_workshop/'+path.relative_to(addon).as_posix())
for name in ('material-stencils-19.zip','texture_workshop-2.3.0.zip'):
    with zipfile.ZipFile(root/name) as archive:
        assert archive.testzip() is None
        names=archive.namelist()
        assert sum(n.endswith('.png') and '/stencils/' in '/'+n for n in names)==19
result={'version':'2.3.0','installed_stencils':19,'addon_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in addon.glob('*.py')},'packages':{name:{'bytes':(root/name).stat().st_size,'sha256':hashlib.sha256((root/name).read_bytes()).hexdigest()} for name in ('material-stencils-19.zip','texture_workshop-2.3.0.zip')}}
(root/'delivery-verification.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
