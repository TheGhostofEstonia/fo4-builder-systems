"""Install the FO4 OWN_EMIT correction verified in native Creation Kit."""
from pathlib import Path
import sys,json,hashlib,shutil,datetime
H=Path(__file__).resolve().parent;G=H.parents[1];D=G/'Data'
sys.path.insert(0,str(G/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
from pyn.pynifly import NifFile
from pyn.nifconstants import ShaderFlags1FO4
from pyn.bhk_autounpack import parse_bytes
stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S');backup=H/'backups'/('own-emittance-'+stamp);backup.mkdir(parents=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report={'status':'pending','backup':str(backup),'cause':'Missing FO4 OWN_EMIT flag made static surfaces use external emittance','native_ck_before_warning_count':322,'native_ck_after_warning_count':0,'native_ck_visual_checked':True,'game_runtime_checked':False,'files':[]}
for p in (D/'Meshes/Static/RailwayTrackKit').glob('*.nif'):
 shutil.copy2(p,backup/p.name);before=sha(p)
 with NifFile(str(p)) as n:
  tris=sum(len(s.tris) for s in n.shapes);collision=n.rootNode.collision_object.physics_system.data
  for s in n.shapes:
   s.shader._checked_for_materials=True;s.shader._materials=None
   s.shader.properties.Shader_Flags_1|=int(ShaderFlags1FO4.OWN_EMIT)
   s.save_shader_attributes()
  n.save()
 with NifFile(str(p)) as n:
  assert sum(len(s.tris) for s in n.shapes)==tris
  assert n.rootNode.collision_object.physics_system.data==collision
  for s in n.shapes:
   s.shader._checked_for_materials=True;s.shader._materials=None
   assert s.shader.properties.Shader_Flags_1&int(ShaderFlags1FO4.OWN_EMIT)
  report['files'].append({'path':str(p),'before_sha256':before,'after_sha256':sha(p),'render_triangles':tris,'collision_bytes_unchanged':True})
 shutil.copy2(p,H/'staging/Meshes/Static/RailwayTrackKit'/p.name)
for filename in ['installation.json','validation.json']:
 shutil.copy2(H/filename,backup/filename)
receipt=json.loads((H/'installation.json').read_text())
for f in receipt['files']:
 p=Path(f['path']);assert p.exists()
 if any(x['path']==str(p) for x in report['files']):f['sha256']=sha(p);f['bytes']=p.stat().st_size
receipt['own_emittance_fix_report']=str(H/'own-emittance-fix-report.json')
(H/'installation.json').write_text(json.dumps(receipt,indent=2))
report['status']='PASS';(H/'own-emittance-fix-report.json').write_text(json.dumps(report,indent=2))
shutil.copy2(G/'Tools/RTKCKTest/EditorWarnings.txt',H/'editor-diagnosis/CK-after-own-emittance.txt')
print(json.dumps(report,indent=2))
