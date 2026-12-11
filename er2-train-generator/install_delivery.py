from pathlib import Path
import json,shutil,hashlib,struct,datetime
ROOT=Path(__file__).resolve().parents[1]
GAME=Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Data')
STAGE=ROOT/'Fallout4/Data'
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
reports={}
for kind in ('Head','Motor','Trailer','Consist'):
    geom=json.loads((ROOT/f'verification_{kind}.json').read_text());native=json.loads((ROOT/f'nif_{kind}.json').read_text())
    assert geom['passed'] and native['passed'] and native['collision']['verified']
    assert geom['source']['triangles']==native['triangles']
    assert geom['source']['non_manifold_edges']==0
    f=STAGE/'Meshes/000UPT/ER2'/f'ER2_{kind}.nif';assert digest(f)==native['sha256']
    reports[kind]=dict(triangles=native['triangles'],shapes=native['shapes'],collision_triangles=native['collision']['triangles'],source_verified=True,nif_verified=True)
catalog=json.loads((ROOT/'materials.json').read_text());files=list((STAGE/'Meshes/000UPT/ER2').glob('*.nif'));textures=[]
for role,info in catalog.items():
    if role=='Dust':continue # Spare authoring role is not used by the train.
    files.append(STAGE/info['shader'])
    for channel,rel in info['textures'].items():
        f=STAGE/'Textures'/rel;data=f.read_bytes();assert data[:4]==b'DDS ' and struct.unpack_from('<II',data,12)==(2048,2048)
        assert struct.unpack_from('<I',data,28)[0]==12 and data[84:88]==b'DX10'
        dxgi=struct.unpack_from('<I',data,128)[0];assert dxgi==(99 if channel=='diffuse' else 83),(f,dxgi)
        files.append(f);textures.append(dict(file=str(f.relative_to(STAGE)),size=2048,mips=12,dxgi=dxgi))
installed=[]
for src in files:
    rel=src.relative_to(STAGE);target=GAME/rel;target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists() and digest(target)!=digest(src):
        backup=ROOT/'PreviousInstall'/rel;backup.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,backup)
    shutil.copy2(src,target);assert digest(src)==digest(target)
    installed.append(dict(path=str(target),sha256=digest(target),bytes=target.stat().st_size))
report=dict(passed=True,assets=reports,installed_files=installed,textures=textures,creation_kit_verified=False,in_game_walkthrough=False)
(ROOT/'delivery.json').write_text(json.dumps(report,indent=2));print('INSTALLED_AND_HASH_VERIFIED',len(installed),'files',reports)
