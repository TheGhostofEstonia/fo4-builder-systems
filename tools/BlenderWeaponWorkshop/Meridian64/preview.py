"""Make a product view from the saved model without changing the editable scene."""
import math
from pathlib import Path
import bpy
from mathutils import Vector
here=Path(__file__).resolve().parent
scene=bpy.context.scene
# Review the actual published casting maps. Keep the six paint layers editable in
# the saved source. A studio render of the layer graph can hide bake/export errors.
def preview_maps(casting,prefix,metal):
    mat=casting.active_material.copy()
    casting.data.materials[0]=mat
    tree=mat.node_tree;tree.nodes.clear()
    shader=tree.nodes.new('ShaderNodeBsdfPrincipled');output=tree.nodes.new('ShaderNodeOutputMaterial')
    tree.links.new(shader.outputs[0],output.inputs['Surface'])
    def casting_map(suffix):
        p=here/'build/Data/Textures/Weapons/Meridian64/Sources'/(prefix+'_'+suffix+'.png')
        tex=tree.nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(p))
        if suffix!='d':tex.image.colorspace_settings.name='Non-Color'
        return tex.outputs[0]
    tree.links.new(casting_map('d'),shader.inputs['Base Color'])
    normal=tree.nodes.new('ShaderNodeNormalMap')
    split=tree.nodes.new('ShaderNodeSeparateColor');tree.links.new(casting_map('n'),split.inputs[0])
    flip=tree.nodes.new('ShaderNodeMath');flip.operation='SUBTRACT';flip.inputs[0].default_value=1
    tree.links.new(split.outputs[1],flip.inputs[1]);combine=tree.nodes.new('ShaderNodeCombineColor')
    for i,socket in enumerate([split.outputs[0],flip.outputs[0],split.outputs[2]]):tree.links.new(socket,combine.inputs[i])
    tree.links.new(combine.outputs[0],normal.inputs['Color']);tree.links.new(normal.outputs[0],shader.inputs['Normal'])
    rg=tree.nodes.new('ShaderNodeSeparateColor');tree.links.new(casting_map('s'),rg.inputs[0])
    rough=tree.nodes.new('ShaderNodeMath');rough.operation='SUBTRACT';rough.inputs[0].default_value=1
    tree.links.new(rg.outputs[1],rough.inputs[1]);tree.links.new(rough.outputs[0],shader.inputs['Roughness'])
    tree.links.new(rg.outputs[0],shader.inputs['Specular IOR Level'])
    
    shader.inputs['Metallic'].default_value=metal
preview_maps(bpy.data.objects['Lagoon pressure shell'],'Casting',.13)
preview_maps(bpy.data.objects['Knurled focusing collar'],'Nickel',.84)
for obj in bpy.context.scene.objects:
    if obj.get('palm_side'):preview_maps(obj,'Phenolic',.06)
scene.render.engine='CYCLES';scene.cycles.samples=20;scene.cycles.use_denoising=True
scene.world.color=(.20,.20,.20)
def aim(o,point):
    o.rotation_euler=(Vector(point)-o.location).to_track_quat('-Z','Y').to_euler()
def lamp(name,location,energy,size,color):
    bpy.ops.object.light_add(type='AREA',location=location);o=bpy.context.object;o.name=name;o.data.energy=energy
    o.data.shape='DISK';o.data.size=size;o.data.color=color;aim(o,(0,3,-.6))
bpy.ops.object.camera_add(location=(-42,23,15))
cam=bpy.context.object;aim(cam,(0,4.0,-.8));cam.data.type='ORTHO';cam.data.ortho_scale=25;scene.camera=cam
lamp('Softbox',(-9,12,17),4900,8,(1,.88,.71));lamp('Rim',(8,-6,13),7400,9,(.67,.85,1));lamp('Fill',(-15,-12,1),1450,12,(.77,.88,1))
bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,-8))
m=bpy.data.materials.new('Studio slate');m.diffuse_color=(.044,.068,.084,1);bpy.context.object.data.materials.append(m)
scene.render.resolution_x=1100;scene.render.resolution_y=730;scene.render.resolution_percentage=100
out=here/'instrument-review';out.mkdir(exist_ok=True)
def render(label,position,center,width):
    cam.location=position;aim(cam,center);cam.data.ortho_scale=width
    scene.render.filepath=str(out/(label+'.png'));bpy.ops.render.render(write_still=True)
render('Blender-full',(-39,24,12),(0,4.0,-.8),25)
from shutil import copyfile
copyfile(out/'Blender-full.png',here/'Meridian64.png')
render('Blender-enamel',(-32,2.4,8.5),(0,1.2,2.05),10.0)
render('Blender-nickel',(-25,29,10),(0,10.7,2.0),9.2)
render('Blender-Bakelite',(-32,-12,4),(-.6,-1.7,-3.85),9.3)
