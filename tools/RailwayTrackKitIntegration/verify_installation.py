"""Validate actual installed NIF, DDS, BGSM and ESP dependency closure."""
from pathlib import Path
import sys,json,struct,hashlib,importlib.util
HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1];DATA=GAME/'Data'
sys.path.insert(0,str(GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
sys.path.insert(0,str(GAME/'Tools/FalloutAnimationPipeline/game_test'))
from pyn.pynifly import NifFile
from pyn.bgsmaterial import BGSMaterial
from pyn.bhk_autounpack import parse_bytes
from plugin_records import records
from pyn.nifconstants import ShaderFlags1FO4
from PIL import Image
import numpy as np
report={'checks':{},'runtime_play_tested':False,'creation_kit_render_checked':False}
if (HERE/'own-emittance-fix-report.json').exists():
 fix=json.loads((HERE/'own-emittance-fix-report.json').read_text())
 report['creation_kit_render_checked']=fix.get('native_ck_visual_checked',False)
 report['creation_kit_scope']='Native isolated material-only test of identical NIF/DDS/BGSM assets; user cell and normal game not play-tested.'
receipt=json.loads((HERE/'installation.json').read_text())
report['checks']['installed_files_match']=all(Path(f['path']).is_file() and hashlib.sha256(Path(f['path']).read_bytes()).hexdigest()==f['sha256'] for f in receipt['files'])
materials=json.loads((HERE/'material-manifest.json').read_text())
for mat,info in materials['materials'].items():
 m=BGSMaterial(str(DATA/info['path']))
 assert m.signature==b'BGSM' and m.version==2 and m.zbufferwrite and m.zbuffertest
 for slot,path in m.textures.items():assert (DATA/'Textures'/path.replace('\\','/')).is_file(),path
report['checks']['bgsm_texture_paths_resolve']=True
dds=[]
for tex in materials['textures']:
 raw=(DATA/tex['path']).read_bytes()
 assert raw[:4]==b'DDS ' and raw[84:88]==b'DX10'
 h,w=struct.unpack_from('<II',raw,12);mips=struct.unpack_from('<I',raw,28)[0];fmt=struct.unpack_from('<I',raw,128)[0]
 assert (w,h,mips,fmt)==(1024,1024,11,tex['dxgi_format'])
 dds.append(dict(path=tex['path'],width=w,height=h,mip_count=mips,dxgi_format=fmt))
report['dds']=dds;report['checks']['thirty_dds_with_valid_formats_and_mips']=len(dds)==30
for tex in materials['textures']:
 if not tex['path'].lower().endswith('_d.dds'):continue
 source=HERE/'converted-source'/(Path(tex['path']).stem+'.png')
 a=np.asarray(Image.open(source).convert('RGB'),dtype=float).mean(axis=(0,1))
 b=np.asarray(Image.open(DATA/tex['path']).convert('RGB'),dtype=float).mean(axis=(0,1))
 assert np.max(abs(a-b))<3,(source,a,b)
report['checks']['diffuse_colour_matches_source_without_extra_gamma']=True
path=DATA/'Meshes/Static/RailwayTrackKit/SM_Track_01_StandardStraight_12m.nif'
with NifFile(str(path)) as n:
 assert n.game=='FO4' and n.rootNode.blockname=='BSFadeNode'
 assert int(n.rootNode.get_extra_data('BSXFlags').flags)&2
 assert len(n.shapes)==107 and sum(len(s.tris) for s in n.shapes)==1200090
 assert all(len(s.verts)<65535 and len(s.tris)<65535 for s in n.shapes)
 for s in n.shapes:
  s.shader._checked_for_materials=True;s.shader._materials=None
  assert not s.shader.properties.Shader_Flags_1&int(ShaderFlags1FO4.RGB_FALLOFF)
  assert s.shader.properties.Shader_Flags_1&int(ShaderFlags1FO4.OWN_EMIT)
  assert (DATA/s.shader.name.replace('\\','/')).is_file(),s.shader.name
  assert all(all(0<=i<len(s.verts) for i in tri) for tri in s.tris)
 collision=n.rootNode.collision_object
 assert collision.blockname=='bhkNPCollisionObject' and collision.body_id==0
 shapes=parse_bytes(collision.physics_system.data)
 assert sum(len(s.faces) for s in shapes)==45812
 assert all(s.physics.collision_filter_info==1 and not s.physics.is_dynamic for s in shapes)
 report['nif']={'render_shapes':len(n.shapes),'render_triangles':1200090,'collision_triangles':45812,'units_per_meter':70,'source_length_m':12}
report['checks']['nif_geometry_materials_static_collision']=True
report['checks']['fo4_shader_flags_without_skyrim_receive_shadows_bit']=True
report['checks']['fo4_own_emittance_enabled_for_static_materials']=True
with NifFile(str(DATA/'Meshes/Static/RailwayTrackKit/RTK_TestFloor.nif')) as n:
 assert n.rootNode.collision_object and n.rootNode.collision_object.body_id==0
report['checks']['test_floor_has_native_collision']=True
rr=list(records(DATA/'RTK_RailwayTrackTest.esp'));by_id={r.form_id:r for r in rr}
assert len(rr)==11
assert [d.rstrip(b'\0') for s,d in rr[0].subs() if s==b'MAST']==[b'Fallout4.esm']
assert by_id[0x01000800].editor_id=='RTK_Track_StandardStraight12m'
assert by_id[0x01000802].editor_id=='RTKTrackTest01'
assert int.from_bytes(dict(by_id[0x01000803].subs())[b'NAME'],'little')==0x01000800
assert struct.unpack('<6f',dict(by_id[0x01000803].subs())[b'DATA'])==(-420.,0.,44.,0.,0.,0.)
assert all(r.form_id>>24==1 for r in rr[1:])
report['plugin']={'file':'RTK_RailwayTrackTest.esp','cell':'RTKTrackTest01','static':'RTK_Track_StandardStraight12m','reference':'01000803','new_records':10,'existing_records_overridden':0}
report['checks']['plugin_new_cell_static_placement_and_master']=True
report['status']='PASS' if all(report['checks'].values()) else 'FAIL'
(HERE/'validation.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps({'status':report['status'],'checks':report['checks'],'plugin':report['plugin']},indent=2))
