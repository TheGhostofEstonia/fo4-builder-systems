"""Reopen the authored forest trees, check packed assets, and photograph their habit."""
from pathlib import Path
import bpy
from mathutils import Vector

here=Path(__file__).resolve().parent
bpy.ops.wm.open_mainfile(filepath=str(here/'NorwaySpruce.blend'))
scene=bpy.context.scene
trees=[o for o in scene.objects if o.type=='MESH']
assert len(trees)==4 and all(o.data.uv_layers.active for o in trees)
imgs=[i for i in bpy.data.images if i.filepath]
assert len(imgs)==6 and all(i.packed_file for i in imgs)
scene.world=bpy.data.worlds.new('Overcast sky');scene.world.use_nodes=True
background=scene.world.node_tree.nodes.get('Background')
background.inputs[0].default_value=(.51,.59,.65,1)
background.inputs[1].default_value=.79
for p,color,energy in [((-8,-14,18),(.98,.92,.78),2.2),((4,9,13),(.81,.90,1),2.3)]:
    light=bpy.data.lights.new('Sun','SUN');light.energy=energy;light.angle=.22;light.color=color
    obj=bpy.data.objects.new('Sun',light);scene.collection.objects.link(obj)
    obj.location=p;obj.rotation_euler=(Vector((0,0,6))-obj.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.mesh.primitive_plane_add(size=220)
ground=bpy.context.object;ground.name='Study floor';m=bpy.data.materials.new('Shade');m.diffuse_color=(.21,.23,.22,1)
ground.data.materials.append(m)
cam=bpy.data.cameras.new('Botanical study')
obj=bpy.data.objects.new(cam.name,cam);scene.collection.objects.link(obj);scene.camera=obj
cam.type='ORTHO';scene.render.engine='CYCLES';scene.cycles.samples=6;scene.cycles.use_denoising=True
scene.render.resolution_percentage=100;scene.render.image_settings.file_format='JPEG'
scene.render.image_settings.quality=93
for target,angle,size,w,h,file in [((0,0,7.36),(4,-39,8.0),20,1100,900,'Spruce-study'),
                                 ((-4.1,-2.36,5.3),(-1.3,-8,5.9),2.3,800,600,'Spruce-needles')]:
    cam.ortho_scale=size;obj.location=angle;obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()
    scene.render.resolution_x=w;scene.render.resolution_y=h
    scene.render.filepath=str(here/(file+'.jpg'))
    bpy.ops.render.render(write_still=True)
