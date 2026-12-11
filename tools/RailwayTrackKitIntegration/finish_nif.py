"""Complete read-back and test-floor export after the Havok-flag correction."""
import bpy,sys,json
from pathlib import Path
HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1]
sys.path.insert(0,str(GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0'))
sys.path.insert(0,str(GAME/'Tools/BlenderAutoCollision'))
import io_scene_nifly;io_scene_nifly.register()
from io_scene_nifly.pyn.pynifly import NifFile,BSXFlags
import fo4_auto_collision
OUT=HERE/'staging/Meshes/Static/RailwayTrackKit'
path=OUT/'SM_Track_01_StandardStraight_12m.nif'
with NifFile(str(path)) as nif:
 if not nif.rootNode.get_extra_data('BSXFlags'):BSXFlags.New(nif,flags=2,parent=nif.rootNode)
 nif.save()
fo4_auto_collision.validate_nif(io_scene_nifly,path)
from io_scene_nifly.pyn.bhk_autounpack import parse_bytes
with NifFile(str(path)) as nif:
 counts=[dict(name=s.name,vertices=len(s.verts),triangles=len(s.tris),material=s.shader.name) for s in nif.shapes]
 assert all(s['vertices']<65535 and s['triangles']<65535 for s in counts)
 assert sum(s['triangles'] for s in counts)==1200090 and len(counts)==107
 assert all(s['material'].startswith('Materials\\RailwayTrackKit\\') for s in counts)
 xs=[v[0] for s in nif.shapes for v in s.verts];length=max(xs)-min(xs);assert abs(length-840)<.05
 physics=parse_bytes(nif.rootNode.collision_object.physics_system.data)
 report={'status':'PASS','game':nif.game,'units_per_meter':70,'length_game_units':length,'source_triangles':1200090,'render_shapes':counts,'collision_triangles':sum(len(s.faces) for s in physics),'collision':'Static layer 1 compressed Havok; rail, sleeper and bed surfaces; body ID 0','source_blend_unchanged':True}
(HERE/'nif-manifest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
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
print(json.dumps({'status':'PASS','shapes':len(counts),'triangles':report['source_triangles'],'collision_triangles':report['collision_triangles'],'length_game_units':length,'test_floor':True},indent=2))
