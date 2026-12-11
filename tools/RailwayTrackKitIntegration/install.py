"""Install only the staged track package; refuse to overwrite different files."""
from pathlib import Path
import hashlib,json,shutil,datetime
HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1];DATA=GAME/'Data';STAGE=HERE/'staging'
assert json.loads((HERE/'nif-manifest.json').read_text())['status']=='PASS'
assert (STAGE/'Meshes/Static/RailwayTrackKit/RTK_TestFloor.nif').is_file()
files=[p for p in STAGE.rglob('*') if p.is_file()]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for source in files:
 target=DATA/source.relative_to(STAGE)
 assert target.resolve().is_relative_to(DATA.resolve())
 if target.exists() and digest(target)!=digest(source):raise RuntimeError('Existing different file protected: '+str(target))
receipt={'installed_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'data_root':str(DATA),'plugin':'RTK_RailwayTrackTest.esp','cell':'RTKTrackTest01','activated_in_game_load_order':False,'files':[]}
for source in files:
 target=DATA/source.relative_to(STAGE);target.parent.mkdir(parents=True,exist_ok=True)
 existed=target.exists()
 if not existed:shutil.copy2(source,target)
 assert digest(source)==digest(target)
 receipt['files'].append({'path':str(target),'bytes':target.stat().st_size,'sha256':digest(target),'new_file':not existed})
(HERE/'installation.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
print(json.dumps({'installed_files':len(files),'mesh_folder':str(DATA/'Meshes/Static/RailwayTrackKit'),'texture_folder':str(DATA/'Textures/RailwayTrackKit'),'material_folder':str(DATA/'Materials/RailwayTrackKit'),'plugin':str(DATA/receipt['plugin'])},indent=2))
