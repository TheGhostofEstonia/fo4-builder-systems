import ast,json,struct
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
ROOT=Path(__file__).parent
ADDON=Path.home()/'AppData/Roaming/Blender Foundation/Blender/5.2/scripts/addons/texture_workshop'
files=sorted(p for p in ADDON.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc')
for path in files:
    if path.suffix=='.py':ast.parse(path.read_text(encoding='utf-8-sig'),str(path))
archive=ROOT/'texture_workshop-2.10.2.zip'
with ZipFile(archive,'w',ZIP_DEFLATED) as package:
    for path in files:package.write(path,'texture_workshop/'+path.relative_to(ADDON).as_posix())
with ZipFile(archive) as package:
    assert package.testzip() is None
    for path in files:assert package.read('texture_workshop/'+path.relative_to(ADDON).as_posix())==path.read_bytes()
report=json.loads((ROOT/'verification.json').read_text())
report['live']=json.loads((ROOT/'live-verification.json').read_text())
report['archive']=str(archive);report['packaged_files']=len(files)
for path in Path(report['bundle']).rglob('*'):
    if path.suffix.lower()!='.dds':continue
    with path.open('rb') as stream:header=stream.read(148)
    assert header[:4]==b'DDS '
    height,width=struct.unpack_from('<II',header,12)
    mips=struct.unpack_from('<I',header,28)[0]
    assert (height,width,mips)==(2048,2048,12)
    fourcc=header[84:88]
    if path.stem.endswith('_d'):
        assert fourcc==b'DX10' and struct.unpack_from('<I',header,128)[0]==99
        format='BC7_UNORM_SRGB'
    else:
        assert fourcc in (b'ATI2',b'BC5U') or (fourcc==b'DX10' and struct.unpack_from('<I',header,128)[0]==83)
        format='BC5_UNORM'
    report['dds'].append({'file':str(path),'size':[width,height],'mips':mips,'format':format})
assert len(report['dds'])==3
(ROOT/'delivery-verification.json').write_text(json.dumps(report,indent=2))
print(json.dumps({'archive':str(archive),'files':len(files),'dds_validated':len(report['dds'])}))
