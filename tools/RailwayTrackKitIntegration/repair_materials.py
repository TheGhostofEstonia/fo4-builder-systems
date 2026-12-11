"""Repair gamma-expanded FO4 diffuse maps and Skyrim-only shader flags.

Run with the bundled Python containing Pillow/NumPy. Original installed files
are backed up before replacement. Does not modify ESPs or load order.
"""
from pathlib import Path
import sys,json,struct,subprocess,hashlib,shutil,datetime
import numpy as np
from PIL import Image,ImageDraw
HERE=Path(__file__).resolve().parent; GAME=HERE.parents[1];DATA=GAME/'Data'
sys.path.insert(0,str(GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
from pyn.pynifly import NifFile
from pyn.nifconstants import ShaderFlags1FO4,ShaderFlags2FO4
from pyn.bhk_autounpack import parse_bytes
stamp=datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
BACKUP=HERE/'backups'/('materials-'+stamp);OUT=HERE/'material-repair'/stamp
TEX=OUT/'Textures/RailwayTrackKit';MESH=OUT/'Meshes/Static/RailwayTrackKit'
for p in [BACKUP,TEX,MESH]:p.mkdir(parents=True,exist_ok=False)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
manifest=json.loads((HERE/'material-manifest.json').read_text())
report={'repair':'Diffuse gamma preservation and FO4 shader flags','backup':str(BACKUP),'files':[],'texture_checks':[],'nif_checks':[],'creation_kit_visual_verified':False,'runtime_verified':False}
for tex in manifest['textures']:
 if not tex['path'].lower().endswith('_d.dds'):continue
 src=HERE/'converted-source'/(Path(tex['path']).stem+'.png')
 cmd=[str(GAME/'Tools/Elric/texconv.exe'),'-nologo','-w','1024','-h','1024','-m','0','-f','BC7_UNORM','-srgb','-dx10','-wrap','-o',str(TEX),str(src)]
 p=subprocess.run(cmd,capture_output=True,text=True)
 if p.returncode:raise RuntimeError(p.stdout+p.stderr)
 target=TEX/(src.stem+'.DDS'); raw=target.read_bytes()
 assert struct.unpack_from('<I',raw,128)[0]==98
 assert struct.unpack_from('<II',raw,12)==(1024,1024)
 assert struct.unpack_from('<I',raw,28)[0]==11
 source=np.asarray(Image.open(src).convert('RGB').resize((1024,1024)),dtype=float)
 corrected=np.asarray(Image.open(target).convert('RGB'),dtype=float)
 old=np.asarray(Image.open(DATA/tex['path']).convert('RGB'),dtype=float)
 srcmean=source.mean(axis=(0,1));newmean=corrected.mean(axis=(0,1))
 assert np.max(abs(srcmean-newmean))<3,(src,srcmean,newmean)
 report['texture_checks'].append({'path':tex['path'],'source_mean_rgb':srcmean.tolist(),'previous_mean_rgb':old.mean(axis=(0,1)).tolist(),'corrected_mean_rgb':newmean.tolist(),'dxgi_format':98,'mips':11})
 tex.update(dxgi_format=98,bytes=len(raw),sha256=sha(target))

for installed in (DATA/'Meshes/Static/RailwayTrackKit').glob('*.nif'):
 target=MESH/installed.name;shutil.copy2(installed,target)
 with NifFile(str(target)) as n:
  tris=sum(len(s.tris) for s in n.shapes)
  for s in n.shapes:
   s.shader._checked_for_materials=True;s.shader._materials=None
   p=s.shader.properties
   # FO4 bit 8 is RGB_FALLOFF, not Skyrim RECEIVE_SHADOWS.
   # BGSM receiveShadows remains enabled independently.
   p.Shader_Flags_1=int(ShaderFlags1FO4.SPECULAR|ShaderFlags1FO4.CAST_SHADOWS|ShaderFlags1FO4.OWN_EMIT|ShaderFlags1FO4.ZBUFFER_TEST)
   p.Shader_Flags_2=int(ShaderFlags2FO4.ZBUFFER_WRITE)
   if 'TrafficPolished' in s.shader.name:p.Shader_Flags_2|=int(ShaderFlags2FO4.ANISOTROPIC_LIGHTING)
   p.Emissive_Color=(0,0,0,0);p.Emissive_Mult=0
   s.save_shader_attributes()
  n.save()
 with NifFile(str(target)) as n:
  assert sum(len(s.tris) for s in n.shapes)==tris
  assert n.rootNode.collision_object and int(n.rootNode.get_extra_data('BSXFlags').flags)&2
  for s in n.shapes:
   s.shader._checked_for_materials=True;s.shader._materials=None
   assert not s.shader.properties.Shader_Flags_1&int(ShaderFlags1FO4.RGB_FALLOFF)
   assert (DATA/s.shader.name.replace('\\','/')).exists()
  ct=sum(len(s.faces) for s in parse_bytes(n.rootNode.collision_object.physics_system.data))
  report['nif_checks'].append({'path':str(installed.relative_to(DATA)),'render_triangles':tris,'collision_triangles':ct,'material_count':len(set(s.shader.name for s in n.shapes))})

# Install only after every staged correction passes read-back.
changes=list(TEX.glob('*.DDS'))+list(MESH.glob('*.nif'))
for source in changes:
 relative=source.relative_to(OUT);installed=DATA/relative
 backup=BACKUP/'Data'/relative;backup.parent.mkdir(parents=True,exist_ok=True)
 shutil.copy2(installed,backup)
 before=sha(installed);shutil.copy2(source,installed)
 stage=HERE/'staging'/relative
 if stage.exists():
  oldstage=BACKUP/'staging'/relative;oldstage.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(stage,oldstage)
  shutil.copy2(source,stage)
 assert sha(installed)==sha(source)
 report['files'].append({'path':str(installed),'before_sha256':before,'after_sha256':sha(installed)})
for name in ['material-manifest.json','installation.json','validation.json']:
 shutil.copy2(HERE/name,BACKUP/name)
manifest['notes']=[n for n in manifest['notes'] if 'Diffuse BC7' not in n]
manifest['notes'].append('Diffuse BC7_UNORM DXGI98; source and output are sRGB-encoded bytes, texconv -srgb prevents an extra gamma transform. Normal/specular remain linear BC5.')
(HERE/'material-manifest.json').write_text(json.dumps(manifest,indent=2))
receipt=json.loads((HERE/'installation.json').read_text())
for f in receipt['files']:
 p=Path(f['path']);f['sha256']=sha(p)
 if 'bytes' in f:f['bytes']=p.stat().st_size
receipt['material_repair_report']=str(HERE/'material-repair-report.json')
(HERE/'installation.json').write_text(json.dumps(receipt,indent=2))
report['status']='PASS';(HERE/'material-repair-report.json').write_text(json.dumps(report,indent=2))
sheet=Image.new('RGB',(1000,480))
for i,f in enumerate(TEX.glob('*.DDS')):
 x=i%5*200;y=i//5*240;sheet.paste(Image.open(f).convert('RGB').resize((200,200)),(x,y));ImageDraw.Draw(sheet).text((x+4,y+202),f.stem,fill='white')
sheet.save(HERE/'dds-diffuse-corrected.png')
print(json.dumps({'status':'PASS','replaced_files':len(changes),'backup':str(BACKUP),'nif_checks':report['nif_checks']},indent=2))
