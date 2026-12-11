"""Reopen the shipped NIFs, check clearances and render a small planting detail."""
from pathlib import Path
import json
import math
import os
import subprocess
import sys
import tempfile
import bpy
import numpy as np
from mathutils import Vector

here=Path(__file__).resolve().parent
project=here.parent
game=project.parents[2]
data=project/'stage/Data'
sys.path.append(str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons'))
from texture_workshop import nif_export
lib=nif_export._library()
tmp=tempfile.TemporaryDirectory()
textures={}
for arch,key,asset in [(1,'PreWarLawnGrassTree8bit','Grass/PreWarLawnGrassObj01_d'),(2,'Fern01','Plants/Fern01_d')]:
    dest=Path(tmp.name)/(key+'.dds')
    result=subprocess.run([str(game/'Tools/FalloutAnimationPipeline/tools/CEArchive/ce.exe'),'ba2',
                         str(game/f'Data/Fallout4 - Textures{arch}.ba2'),'Textures/Landscape/'+asset+'.DDS',str(dest)],capture_output=True,check=True)
    if dest.read_bytes()[:4]!=b'DDS ':
        raise ValueError(f'The archive decoder did not return a DDS for {asset}')
    textures[key.lower()]=dest
for name in ('MossCarpet','Underleaf','RiverCobble','Flora/MeadowBotanicals','Flora/Woodland/Woodland'):
    textures[Path(name).name.lower()]=data/'Textures/MoonGarden'/(name+'_d.dds')
bpy.ops.wm.read_factory_settings(use_empty=True)
used={}
def view_material(name):
    key=Path(name).stem.lower()
    if key not in used:
        m=bpy.data.materials.new(key);m.use_nodes=True;nt=m.node_tree;shader=nt.nodes.get('Principled BSDF')
        shader.inputs['Roughness'].default_value=.79
        if key in textures:
            t=nt.nodes.new('ShaderNodeTexImage');t.image=bpy.data.images.load(str(textures[key]),check_existing=True)
            nt.links.new(t.outputs['Color'],shader.inputs['Base Color'])
            if key in ('prewarlawngrasstree8bit','fern01'):nt.links.new(t.outputs['Alpha'],shader.inputs['Alpha'])
        else:shader.inputs['Base Color'].default_value=(.105,.096,.081,1)
        used[key]=m
    return used[key]

def show(name,p,ts,uv,material):
    # Crop only the preview scene. The validation below uses every shipped vertex.
    valid=(p[:,0]>-14)&(p[:,0]<3.2)&(p[:,1]>-38)&(p[:,1]<-16)
    fs=ts[valid[ts].all(axis=1)]
    if not len(fs):return
    used,inverse=np.unique(fs.ravel(),return_inverse=True)
    m=bpy.data.meshes.new(name);m.from_pydata(p[used].tolist(),[],inverse.reshape((-1,3)).tolist())
    ob=bpy.data.objects.new(name,m);bpy.context.scene.collection.objects.link(ob)
    m.materials.append(view_material(material));uv=uv[used].copy();uv[:,1]=1-uv[:,1]
    lay=m.uv_layers.new();data_uv=uv[inverse].astype('f').ravel();lay.data.foreach_set('uv',data_uv)
    for poly in m.polygons:poly.use_smooth=True

count=triangles=shapes=0;max_over=0
sections=json.loads((here/'understory-layout.json').read_text())
for row in sections:
    ref=lib.NifFile(str(data/'Meshes'/row['mesh']));origin=np.array(row['pos'])
    assert ref.game=='FO4' and ref.rootNode.collision_object is None
    for shape in ref.shapes:
        p=(np.asarray(shape.verts)+origin)/70;f=np.asarray(shape.tris)
        assert np.isfinite(p).all()
        lane=(abs(p[:,0])<1.799)&(p[:,1]<.999)&(p[:,1]>-41.599)
        assert not lane.any(),row['mesh']
        assert np.hypot(p[:,0],p[:,1]).min()>4.29,row['mesh']
        bounds=shape.properties;ms=(p*70-origin)-np.asarray(bounds.boundingSphereCenter)
        max_over=max(max_over,float(np.linalg.norm(ms,axis=1).max()-bounds.boundingSphereRadius))
        triangles+=len(f);shapes+=1;count+=len(p)
        if origin[0]/70 in (-24,-12,0) and origin[1]/70 in (-48,-36,-24):
            show(shape.name,p,f,np.asarray(shape.uvs),shape.shader.name)
assert max_over<1.0,('render sphere underbound',max_over)
assert triangles==sum(r['triangles'] for r in sections)
for row in json.loads((here/'mesh-layout.json').read_text()):
    if row['id'].startswith('GardenBank') or row['id']=='PilgrimWalk':
        doc=lib.NifFile(str(data/'Meshes'/row['mesh']))
        for shape in doc.shapes:show(shape.name,(np.array(shape.verts)+row['pos'])/70,np.array(shape.tris),np.array(shape.uvs),shape.shader.name)
plans=json.loads((here/'flora-layout.json').read_text())
for row in plans:
    x,y,z=np.array(row['pos'])/70
    if not(-14<x<3 and -38<y<-16):continue
    source=lib.NifFile(str(data/'Meshes/MoonGarden/Flora'/(row['variant']+'.nif')))
    # The planting manifest supplies exact reference transforms read from the ESP.
    for sh in source.shapes:
        p=np.asarray(sh.verts)*row['scale']/70
        if 'rot' in row:
            a=-row['rot'][2];xx=p[:,0].copy();yy=p[:,1].copy()
            p[:,0]=xx*math.cos(a)-yy*math.sin(a);p[:,1]=xx*math.sin(a)+yy*math.cos(a)
        show(sh.name,p+[x,y,z],np.asarray(sh.tris),np.asarray(sh.uvs),sh.shader.name)
scene=bpy.context.scene;scene.world=bpy.data.worlds.new('Garden study skylight');scene.world.use_nodes=True
scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.48,.57,.79,1)
scene.world.node_tree.nodes['Background'].inputs[1].default_value=.42
bpy.ops.object.light_add(type='SUN',rotation=(.76,-.38,-.58));bpy.context.object.data.energy=2.2;bpy.context.object.data.angle=.28
eye=Vector((-1.95,-34.0,1.30));look=Vector((-3.9,-31.2,.015))
bpy.ops.object.camera_add(location=eye);cam=bpy.context.object;cam.rotation_euler=(look-eye).to_track_quat('-Z','Y').to_euler()
cam.data.lens=40;scene.camera=cam;scene.render.engine='CYCLES';scene.cycles.samples=6;scene.cycles.use_denoising=True
scene.render.resolution_x=825;scene.render.resolution_y=480;scene.render.resolution_percentage=100
scene.render.filepath=str(here/'Groundcover-detail.jpg');scene.render.image_settings.file_format='JPEG'
bpy.ops.render.render(write_still=True)
(here/'understory-readback.json').write_text(json.dumps(dict(tiles=len(sections),shapes=shapes,vertices=count,triangles=triangles,
    min_pavement_clearance_m=1.799,min_shrine_clearance_m=4.29,maximum_bounding_sphere_error_units=round(max_over,4),
    custom_species=len({r['species'] for r in plans}),flower_reference_count=len(plans)),indent=2))
