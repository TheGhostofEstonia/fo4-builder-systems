"""Independent render of installed NIF geometry and decoded installed DDS albedos.

This checks the exported surface assignments, rather than the original Blend.
It is not a Creation Kit or game render.
"""
import bpy,sys,json
from pathlib import Path
from mathutils import Vector
HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1];DATA=GAME/'Data'
sys.path.insert(0,str(GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'))
from pyn.pynifly import NifFile
from pyn.bgsmaterial import BGSMaterial
bpy.ops.wm.read_factory_settings(use_empty=True)
mats={}
with NifFile(str(DATA/'Meshes/Static/RailwayTrackKit/SM_Track_01_StandardStraight_12m.nif')) as n:
 for s in n.shapes:
  name=s.shader.name
  if name not in mats:
   bg=BGSMaterial(str(DATA/name.replace('\\','/')))
   m=bpy.data.materials.new(Path(name).stem);m.use_nodes=True
   bs=m.node_tree.nodes.get('Principled BSDF')
   tex=m.node_tree.nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(DATA/'Textures'/bg.textures['Diffuse'].replace('\\','/')),check_existing=True)
   tex.image.colorspace_settings.name='sRGB';m.node_tree.links.new(tex.outputs['Color'],bs.inputs['Base Color'])
   bs.inputs['Roughness'].default_value=.78
   if 'TrafficPolished' in name:bs.inputs['Metallic'].default_value=.9;bs.inputs['Roughness'].default_value=.3
   mats[name]=m
  mesh=bpy.data.meshes.new(s.name)
  mesh.from_pydata([tuple(c/70 for c in v) for v in s.verts],[],s.tris);mesh.update()
  uv=s.uvs;layer=mesh.uv_layers.new(name='UVMap')
  layer.data.foreach_set('uv',[v for l in mesh.loops for v in (uv[l.vertex_index][0],1-uv[l.vertex_index][1])])
  mesh.normals_split_custom_set_from_vertices(s.normals)
  for p in mesh.polygons:p.use_smooth=True
  mesh.materials.append(mats[name]);obj=bpy.data.objects.new(s.name,mesh);bpy.context.scene.collection.objects.link(obj)
scene=bpy.context.scene
scene.render.engine='CYCLES';scene.cycles.samples=24;scene.cycles.use_denoising=True
scene.world=bpy.data.worlds.new('World');scene.world.color=(.22,.22,.22)
ld=bpy.data.lights.new('Softbox','AREA');lo=bpy.data.objects.new('Softbox',ld);scene.collection.objects.link(lo);lo.location=(5,-3,9);ld.energy=2000;ld.shape='DISK';ld.size=7
cam=bpy.data.cameras.new('Camera');co=bpy.data.objects.new('Camera',cam);scene.collection.objects.link(co);co.location=(13,-7,10);co.rotation_euler=(Vector((6,0,-.2))-co.location).to_track_quat('-Z','Y').to_euler();cam.type='ORTHO';cam.ortho_scale=15;scene.camera=co
scene.render.resolution_x=1500;scene.render.resolution_y=900;scene.render.resolution_percentage=100
scene.view_settings.view_transform='AgX';scene.render.filepath=str(HERE/'InstalledNIF_MaterialCheck.png')
bpy.ops.render.render(write_still=True)
print('Installed NIF material render complete',flush=True)
