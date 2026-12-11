"""Export a full-detail FO4 static NIF in a clean Blender process."""
import bpy,bmesh,json,sys,math,time,traceback
from pathlib import Path
from mathutils import Vector,Matrix
HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1]
SRC=Path(r'E:\000UEProjects\Meshes\RailwayTrackKit\SM_Track_01_StandardStraight_12m\RealisticFinal')
OUT=HERE/'staging/Meshes/Static/RailwayTrackKit';OUT.mkdir(parents=True,exist_ok=True)
LOG=HERE/'nif-export-progress.log'
def log(s):
 print(s,flush=True)
 with LOG.open('a',encoding='utf-8') as f:f.write(str(s)+'\n')
sys.path.insert(0,str(GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0'))
sys.path.insert(0,str(GAME/'Tools/BlenderAutoCollision'))
import io_scene_nifly
io_scene_nifly.register()
from io_scene_nifly.nif import pyn_props
from io_scene_nifly.pyn.pynifly import NifFile
import fo4_auto_collision
U=70.;LIMIT=12000
manifest=json.loads((HERE/'material-manifest.json').read_text(encoding='utf-8'))
bpy.ops.wm.open_mainfile(filepath=str(SRC/'SM_Track_01_StandardStraight_12m_Realistic.blend'))
sources=list(bpy.data.collections['ASSET_StandardStraight_12m'].objects)
source_triangles=sum(len(o.data.polygons) for o in sources)
for o in list(bpy.data.objects):
 if o not in sources:bpy.data.objects.remove(o,do_unlink=True)

MATS={}
for name,info in manifest['materials'].items():
 m=bpy.data.materials.new('FO4_'+name);m.use_nodes=True
 m['BSLSP_Shader_Name']=info['shader_path'];m['BS_Shader_Block_Name']='BSLightingShaderProperty'
 m['Shader_Flags_1']='SPECULAR | CAST_SHADOWS | OWN_EMIT | ZBUFFER_TEST';m['Shader_Flags_2']='ZBUFFER_WRITE'
 bs=m.node_tree.nodes.get('Principled BSDF');bs.inputs['Roughness'].default_value=.65
 for slot,input_name in [('Diffuse','Base Color'),('Normal','Normal')]:
  path=HERE/'staging/Textures'/info['textures'][slot].replace('\\','/')
  tex=m.node_tree.nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(path),check_existing=True)
  if slot=='Normal':
   tex.image.colorspace_settings.name='Non-Color';n=m.node_tree.nodes.new('ShaderNodeNormalMap')
   m.node_tree.links.new(tex.outputs['Color'],n.inputs['Color']);m.node_tree.links.new(n.outputs['Normal'],bs.inputs[input_name])
  else:m.node_tree.links.new(tex.outputs['Color'],bs.inputs[input_name])
 MATS[name]=m

root=bpy.data.objects.new('RTK_StandardStraight_12m_Root',None);bpy.context.scene.collection.objects.link(root)
root['pynRoot']=True;root['pynBlockName']='BSFadeNode'
exported=[];shape_material={};chunk_reports=[]
for src in sources:
 mesh=src.data;mesh.calc_loop_triangles();uv=mesh.uv_layers[0]
 groups={}
 for p in mesh.polygons:groups.setdefault(p.material_index,[]).append(p.index)
 for mi,indices in groups.items():
  matname=mesh.materials[mi].name
  # Material-sorted spatial batches respect the 16-bit geometry format even
  # after every corner is split for different normals and UV coordinates.
  indices.sort(key=lambda i:sum(mesh.vertices[mesh.loops[l].vertex_index].co.x for l in mesh.polygons[i].loop_indices))
  for start in range(0,len(indices),LIMIT):
   batch=indices[start:start+LIMIT];verts=[];normals=[];uvs=[];faces=[];lookup={}
   for pi in batch:
    face=[]
    for li in mesh.polygons[pi].loop_indices:
     vi=mesh.loops[li].vertex_index;co=src.matrix_world@mesh.vertices[vi].co
     normal=src.matrix_world.to_3x3().inverted().transposed()@mesh.corner_normals[li].vector
     normal.normalize();tc=uv.data[li].uv
     key=(vi,round(tc.x,6),round(tc.y,6),*(round(c,6) for c in normal))
     idx=lookup.get(key)
     if idx is None:
      idx=len(verts);lookup[key]=idx;verts.append(tuple(co*U));normals.append(tuple(normal));uvs.append(tuple(tc))
     face.append(idx)
    faces.append(tuple(face))
   name=f'RTK_{src.name.removeprefix("SM_Track_")}_{mi:02d}_{start//LIMIT:03d}'
   data=bpy.data.meshes.new(name);data.from_pydata(verts,[],faces);data.update()
   layer=data.uv_layers.new(name='UVMap')
   for li,loop in enumerate(data.loops):layer.data[li].uv=uvs[loop.vertex_index]
   for p in data.polygons:p.use_smooth=True
   data.normals_split_custom_set_from_vertices(normals)
   data.materials.append(MATS[matname]);obj=bpy.data.objects.new(name,data);bpy.context.scene.collection.objects.link(obj);obj.parent=root
   exported.append(obj);shape_material[name]=matname
   assert len(verts)<65535 and len(faces)<=LIMIT
   chunk_reports.append(dict(name=name,material=matname,vertices=len(verts),triangles=len(faces)))
 log(f'Split {src.name}; cumulative shapes {len(exported)}')

# Actual rail and sleeper surfaces plus the support-bed hull form a reduced
# collider; tiny fasteners and the 21k individual stones are excluded.
verts=[];faces=[]
for src in sources:
 if src.name not in ('SM_Track_Rails_60E1','SM_Track_Sleepers_B70_20','SM_Track_BallastSupportBed'):continue
 offset=len(verts);verts.extend(tuple((src.matrix_world@v.co)*U) for v in src.data.vertices)
 faces.extend(tuple(offset+v for v in p.vertices) for p in src.data.polygons)
mesh=bpy.data.meshes.new('RTK_StaticCollision');mesh.from_pydata(verts,[],faces);mesh.update()
physics=bpy.data.objects.new('RTK_StaticCollision',mesh);bpy.context.scene.collection.objects.link(physics)
physics['pynRigidBody']='bhkPhysicsSystem';physics['pynCollisionShapeType']='compressed_mesh';physics['pynCollisionRadius']=0.;physics.hide_render=True
pyn_props.set_group(physics,'pyn_fo4phys',filter_hex='1',gravity_factor=0.,collision_radius=0.)
root['pynCollisionTarget']=physics.name
bsx=bpy.data.objects.new('BSXFlags_RTKHavok',None);bpy.context.scene.collection.objects.link(bsx);bsx.parent=root
pyn_props.set_group(bsx,'pyn_bsxflags',name='BSX',value='HAVOC')
for src in sources:bpy.data.objects.remove(src,do_unlink=True)
bpy.ops.object.select_all(action='DESELECT')
for o in [root,physics,bsx,*exported]:o.hide_set(False);o.select_set(True)
bpy.context.view_layer.objects.active=exported[0]
path=OUT/'SM_Track_01_StandardStraight_12m.nif'
log(f'Exporting {len(exported)} render shapes / {source_triangles} triangles / {len(faces)} collision triangles')
status=bpy.ops.export_scene.pynifly(filepath=str(path),target_game='FO4',intuit_defaults=False,export_modifiers=False,export_animations=False,export_full_precision=True,write_tris=False,blender_xf=False,preserve_hierarchy=True)
assert 'CANCELLED' not in status and path.is_file()
with NifFile(str(path)) as nif:
 assert nif.game=='FO4'
 counts=[]
 for shape in nif.shapes:
  matname=shape_material.get(shape.name)
  if matname is None:raise RuntimeError('Unexpected NIF shape '+shape.name)
  info=manifest['materials'][matname]
  shape.shader._checked_for_materials=True;shape.shader._materials=None
  shape.shader.name=info['shader_path']
  for slot,tex in info['textures'].items():shape.set_texture(slot,'Textures\\'+tex)
  props=shape.shader.properties;props.Shader_Flags_1=0x80400201;props.Shader_Flags_2=1
  if matname=='M_Rail_TrafficPolished':props.Shader_Flags_2|=1<<21
  shape.save_shader_attributes()
  counts.append(dict(name=shape.name,vertices=len(shape.verts),triangles=len(shape.tris),material=info['shader_path']))
 assert sum(c['triangles'] for c in counts)==source_triangles
 assert all(c['vertices']<65535 and c['triangles']<65535 for c in counts)
 from io_scene_nifly.pyn.pynifly import BSXFlags
 if not nif.rootNode.get_extra_data('BSXFlags'):BSXFlags.New(nif,flags=2,parent=nif.rootNode)
 nif.save()
fo4_auto_collision.validate_nif(io_scene_nifly,path)
with NifFile(str(path)) as nif:
 assert all(s.shader.name.startswith('Materials\\RailwayTrackKit\\') for s in nif.shapes)
 xs=[v[0] for s in nif.shapes for v in s.verts]
 assert abs(max(xs)-min(xs)-840)<.05
report={'status':'PASS','game':'FO4','units_per_meter':U,'length_game_units':840,'source_triangles':source_triangles,'render_shapes':counts,'collision_triangles':len(faces),'collision':'Static layer 1 compressed Havok; rail, sleeper and bed surfaces; body ID 0','source_blend_unchanged':True}
(HERE/'nif-manifest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
log('NIF structural read-back PASS')
# A small test-room floor also uses native static collision.
bpy.ops.wm.read_factory_settings(use_empty=True)
fo4_auto_collision.register()
bpy.ops.mesh.primitive_cube_add(size=1,location=(0,0,-16))
floor=bpy.context.object;floor.name='RTK_TestFloor';floor.dimensions=(2200,1600,32)
bpy.ops.object.transform_apply(location=True,rotation=True,scale=True)
m=bpy.data.materials.new('TestFloorConcrete');m.use_nodes=True;m['BSLSP_Shader_Name']='Materials\\RailwayTrackKit\\M_Sleeper_WeatheredConcrete.bgsm';floor.data.materials.append(m)
uv=floor.data.uv_layers.new(name='UVMap')
for li,loop in enumerate(floor.data.loops):
 co=floor.data.vertices[loop.vertex_index].co;uv.data[li].uv=(co.x/128,co.y/128)
floor.f4ac.enabled=True
fo4_auto_collision.export_nif(floor,bpy.context,str(OUT/'RTK_TestFloor.nif'))
with NifFile(str(OUT/'RTK_TestFloor.nif')) as nif:
 for shape in nif.shapes:
  shape.shader._checked_for_materials=True;shape.shader._materials=None
  shape.shader.properties.Shader_Flags_1|=1<<22
  shape.save_shader_attributes()
 nif.save()
log('Test floor export PASS')
