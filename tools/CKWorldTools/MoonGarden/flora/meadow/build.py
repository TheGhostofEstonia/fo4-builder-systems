"""Rebuild two authored cluster variants per species and photograph real geometry in Blender."""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import bpy
from mathutils import Vector

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
TOOLS=ROOT.parents[1]
OUT=ROOT/'stage/Data'
sys.path[:0]=[str(HERE),str(TOOLS/'BlenderOvergrowth'),str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons')]
from habits import SPECIES,build
from texture_workshop import nif_export
from verdant_wrap import game

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.preferences.filepaths.save_version=0
scene=bpy.context.scene
scene.unit_settings.system='METRIC'
lib=nif_export._library()
matfile='Materials/MoonGarden/Flora/MeadowBotanicals.bgsm'
rel='MoonGarden/Flora/MeadowBotanicals'
path=OUT/matfile;path.parent.mkdir(parents=True,exist_ok=True)
path.write_bytes(game.write_bgsm(dict(diffuse=rel+'_d.dds',normal=rel+'_n.dds',smooth_spec=rel+'_s.dds',
                                     two_sided=True,subsurface=True,specular_mult=.32,subsurface_rolloff=.25,
                                     receive_shadows=True,non_occluder=True,root_material='Template/LeafTemplate_Wet.bgsm')))
files={'diffuse':f'textures/{rel}_d.dds','normal':f'textures/{rel}_n.dds','smoothspec':f'textures/{rel}_s.dds'}
mat=bpy.data.materials.new('Meadow botanicals • foliage, pollen and petals');mat.use_nodes=True
tree=mat.node_tree;bs=tree.nodes['Principled BSDF']
for s in ('d','n','s'):
    image=bpy.data.images.load(str(HERE/'paint'/f'MeadowBotanicals_{s}.png'))
    if s!='d':image.colorspace_settings.name='Non-Color'
    image.pack()
    tex=tree.nodes.new('ShaderNodeTexImage');tex.image=image
    if s=='d':tree.links.new(tex.outputs['Color'],bs.inputs['Base Color'])
    elif s=='n':
        norm=tree.nodes.new('ShaderNodeNormalMap');norm.inputs['Strength'].default_value=.60
        tree.links.new(tex.outputs['Color'],norm.inputs['Color']);tree.links.new(norm.outputs[0],bs.inputs['Normal'])
    else:
        invert=tree.nodes.new('ShaderNodeInvert');tree.links.new(tex.outputs[0],invert.inputs['Color'])
        tree.links.new(invert.outputs[0],bs.inputs['Roughness'])

meshdir=OUT/'Meshes/MoonGarden/Flora'
meshdir.mkdir(parents=True,exist_ok=True)
authoring={};show=[];specimens=[]
for i,(name,_,_,_) in enumerate(SPECIES):
    collection=bpy.data.collections.new(name)
    scene.collection.children.link(collection)
    for variant in (0,1):
        id=name+('B' if variant else '')
        plant=build(i,variant)
        mesh=bpy.data.meshes.new(id)
        mesh.from_pydata(plant.v,[],plant.f);mesh.update()
        mesh.validate(verbose=False)
        uvs=mesh.uv_layers.new(name='Botanical atlas')
        for face,coords in zip(mesh.polygons,plant.uv):
            face.use_smooth=True
            for idx,uv in zip(face.loop_indices,coords):
                uvs.data[idx].uv=uv
        ob=bpy.data.objects.new(id,mesh);collection.objects.link(ob)
        ob.data.materials.append(mat)
        dest=meshdir/(id+'.nif')
        nif=lib.NifFile();nif.initialize('FO4',str(dest),'BSFadeNode',id)
        for k,(vs,tris,uv,normals) in enumerate(nif_export._chunks(ob,70.0)):
            props=lib.BSTriShapeBuf();props.hasFullPrecision=1;props.hasVertices=props.hasNormals=props.hasUV=1
            shape=nif.createShapeFromData(id+str(k),vs,tris,uv,normals,props=props)
            nif_export._shader(shape,matfile.replace('/','\\'),files,SimpleNamespace(two_sided=True),0)
        nif.save()
        actual=lib.NifFile(str(dest))
        assert actual.shapes and all(s.shader.name.lower().replace('\\','/')==matfile.lower() for s in actual.shapes)
        tris=sum(len(s.tris) for s in actual.shapes)
        bounds=[[round(func(v[d] for v in plant.v),4) for d in range(3)] for func in (min,max)]
        authoring[id]=dict(path='MoonGarden\\Flora\\'+id+'.nif',bounds_metres=bounds,triangles=tris,draws=len(actual.shapes),
                           material=matfile,flower_tips=[list(v) for v in plant.blooms])
        ob.location=Vector((i%5*.95,(i//5*2+variant)*.95,0))
        specimens.append(ob)
        if variant==0:show.append((ob,plant,bounds))
        print('EXPORTED',id,tris,flush=True)
(HERE/'export-report.json').write_text(json.dumps(authoring,indent=2))

world=bpy.data.worlds.new('Open shade');scene.world=world;world.use_nodes=True
world.node_tree.nodes['Background'].inputs[0].default_value=(.29,.34,.38,1)
world.node_tree.nodes['Background'].inputs[1].default_value=.66
for name,energy,direction,color in [('Daylight',2.45,(1,-1.7,2.1),(1,.89,.76)),('Leaf transmission',1.45,(-1,.8,1.1),(.72,.86,1))]:
    lamp=bpy.data.lights.new(name,'SUN');lamp.energy=energy;lamp.angle=.35;lamp.color=color
    ob=bpy.data.objects.new(name,lamp);scene.collection.objects.link(ob);ob.rotation_euler=(-Vector(direction)).to_track_quat('-Z','Y').to_euler()
cam=bpy.data.cameras.new('Herbarium camera');cam.type='ORTHO';cam.clip_start=.001;cam.clip_end=30
camera=bpy.data.objects.new(cam.name,cam);scene.collection.objects.link(camera);scene.camera=camera
scene.render.engine='CYCLES';scene.cycles.samples=6;scene.cycles.use_denoising=True
scene.render.resolution_x=512;scene.render.resolution_y=480;scene.render.resolution_percentage=100
scene.render.image_settings.file_format='JPEG';scene.render.image_settings.quality=93
scene.view_settings.view_transform='AgX'
def look(point,direction,span):
    camera.location=point+direction*2
    camera.rotation_euler=(-direction).to_track_quat('-Z','Y').to_euler();cam.ortho_scale=span
look(Vector((1.85,1.3,.12)),Vector((.4,-1,.88)),4.9)
for ar in bpy.context.screen.areas:
    if ar.type=='VIEW_3D':ar.spaces.active.region_3d.view_perspective='CAMERA'
bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'MeadowBotanicals.blend'))
if '--no-render' not in sys.argv:
    views=HERE/'views';views.mkdir(exist_ok=True)
    for item in specimens:item.hide_render=True
    for i,(ob,plant,b) in enumerate(show):
        ob.hide_render=False
        center=(Vector(b[0])+Vector(b[1]))/2
        span=max((b[1][j]-b[0][j]) for j in range(3))
        look(ob.location+center,Vector((.4,-1,.48)),span*1.22)
        scene.render.filepath=str(views/(ob.name+'Habit.jpg'))
        bpy.ops.render.render(write_still=True)
        # Frontmost upper bloom. Aim along its natural axis for the nodding cowslip.
        upper=max(v[2] for v in plant.blooms)
        choices=[Vector(v) for v in plant.blooms if v[2]>upper*.72]
        direction=Vector((.23,-1,.77 if i!=9 else -.33))
        tip=max(choices,key=lambda p:p.dot(direction)*.72+p.z*.22)
        span=[.052,.106,.12,.086,.055,.057,.118,.074,.061,.084][i]
        look(ob.location+tip,direction,span)
        scene.render.filepath=str(views/(ob.name+'Flower.jpg'))
        bpy.ops.render.render(write_still=True)
        ob.hide_render=True
