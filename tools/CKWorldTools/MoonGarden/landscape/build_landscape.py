"""Export collision-equipped garden tiles and furnishings using Texture Workshop."""
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
import json
import math
import os
import random
import sys
import bpy
import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
sys.path.append(str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons'))
from texture_workshop import nif_export,nif_collision
from garden import UNITS, channels, ground
import nouveau_ironwork

OUT=HERE.parent/'stage/Data/Meshes/MoonGarden'
OUT.mkdir(parents=True,exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.unit_settings.system='METRIC'
lib=nif_export._library()
materials={
    'Moss':('MoonGarden/MossCarpet',(.145,.20,.095),3.7),
    'River':('landscape/ground/riverbedrocks02wet',(.20,.22,.21),2.6),
    'Stone':('landscape/ground/coastrockmoss',(.26,.28,.24),1.9),
    'Cobble':('MoonGarden/RiverCobble',(.35,.34,.32),2.64),
    'Curb':('architecture/buildings/concretepaintedwhite01',(.55,.54,.51),2.3),
    'Iron':('MoonGarden/BlackenedIron',(.07,.075,.08),.5),
    'Roof':('MoonGarden/Ironwork/HammeredRoof',(.085,.116,.14),.45),
    'Paper':('MoonGarden/LanternWashi',(.89,.64,.34),.6),
    'Bronze':('MoonGarden/AgedBronze',(.41,.28,.12),.5),
    'Silver':('MoonGarden/Ironwork/ChasedSilver',(.55,.57,.60),.32),
    'SeedGlass':('MoonGarden/Ironwork/SeedGlass',(.31,.49,.51),.31),
    'ClearGlass':('MoonGarden/Ironwork/ChimneyGlass',(.41,.54,.52),.49),
    'Opal':('MoonGarden/Ironwork/Opal',(.48,.60,.48),.25),
    'Mantle':('MoonGarden/Ironwork/Mantle',(1,.66,.28),.25),
    'CurbMosaic':('MoonGarden/Ironwork/PromenadeInlay',(.42,.42,.38),1),
}
class Geometry:
    def __init__(self):self.parts=defaultdict(lambda:[[],[]])
    def add(self,material,verts,faces):
        vs,fs=self.parts[material];start=len(vs);vs.extend(verts);fs.extend([tuple(start+i for i in f) for f in faces])
    def box(self,m,x,y,z,w,l,h,top=True):
        self.add(m,[(x+dx*w/2,y+dy*l/2,z+dz*h) for dz in (0,1) for dy in (-1,1) for dx in (-1,1)],
                 [(0,2,3,1),(0,1,5,4),(2,6,7,3),(0,4,6,2),(1,3,7,5)]+([(4,5,7,6)] if top else []))
    def wheel(self,m,levels,n=12,turn=0,pivot=(0,0)):
        verts=[(pivot[0]+r*math.cos(turn+i*math.tau/n),pivot[1]+r*math.sin(turn+i*math.tau/n),h) for h,r in levels for i in range(n)]
        faces=[tuple(range(n-1,-1,-1))]
        for j in range(len(levels)-1):
            for i in range(n):
                a=j*n+i;b=j*n+(i+1)%n;faces.append((a,b,b+n,a+n))
        faces.append(tuple((len(levels)-1)*n+i for i in range(n)))
        self.add(m,verts,faces)

assets=[];render_mats={}
for key,(bg,color,_) in materials.items():
    m=bpy.data.materials.new(key);m.diffuse_color=(*color,1);m['Fallout material']='materials/'+bg+'.bgsm'
    render_mats[key]=m
    paint=HERE/('ironwork-paint' if '/Ironwork/' in bg else 'paint')
    source=paint/(bg.split('/')[-1]+'_d.png')
    if source.is_file():
        m.use_nodes=True
        shader=m.node_tree.nodes.get('Principled BSDF')
        color=m.node_tree.nodes.new('ShaderNodeTexImage');color.image=bpy.data.images.load(str(source),check_existing=True)
        m.node_tree.links.new(color.outputs['Color'],shader.inputs['Base Color'])
        if key in ('SeedGlass','ClearGlass','Opal'):m.node_tree.links.new(color.outputs['Alpha'],shader.inputs['Alpha'])
        if key in ('Silver','Iron','Roof','Bronze'):shader.inputs['Metallic'].default_value=.85
        if key in ('SeedGlass','ClearGlass','Opal'):shader.inputs['Roughness'].default_value=.15
        if key=='Mantle':
            glow=m.node_tree.nodes.new('ShaderNodeTexImage');glow.image=bpy.data.images.load(str(source.with_name('Mantle_g.png')),check_existing=True)
            m.node_tree.links.new(glow.outputs['Color'],shader.inputs['Emission Color'])
            shader.inputs['Emission Strength'].default_value=.70
        normal_file=source.with_name(source.name.replace('_d.png','_n.png'))
        if normal_file.is_file():
            normal=m.node_tree.nodes.new('ShaderNodeTexImage');normal.image=bpy.data.images.load(str(normal_file),check_existing=True)
            normal.image.colorspace_settings.name='Non-Color'
            vector=m.node_tree.nodes.new('ShaderNodeNormalMap')
            m.node_tree.links.new(normal.outputs['Color'],vector.inputs['Color']);m.node_tree.links.new(vector.outputs['Normal'],shader.inputs['Normal'])
def publish(name,geom,origin=(0,0,0),collision_mesh=None):
    collection=bpy.data.collections.new(name);bpy.context.scene.collection.children.link(collection)
    dest=OUT/(name+'.nif')
    nif=lib.NifFile();nif.initialize('FO4',str(dest),'BSFadeNode',name)
    chunks=[];positions=[]
    for key,(verts,faces) in geom.parts.items():
        if not faces:continue
        path,_,tiling=materials[key]
        mesh=bpy.data.meshes.new(key);mesh.from_pydata(verts,[],faces);mesh.update()
        ob=bpy.data.objects.new(name+'_'+key,mesh);collection.objects.link(ob)
        mesh.materials.append(render_mats[key]);uvs=mesh.uv_layers.new(name='Surface scale')
        for poly in mesh.polygons:
            normal=poly.normal;axis=max(range(3),key=lambda i:abs(normal[i]));a,b=((1,2),(0,2),(0,1))[axis]
            poly.use_smooth=key in ('River','Moss','Stone','Iron','Roof','Silver','Bronze','Mantle','ClearGlass','SeedGlass')
            for loop in poly.loop_indices:
                v=mesh.vertices[mesh.loops[loop].vertex_index].co
                if key=='Mantle':
                    # The knitted light field runs continuously from burner to collar.
                    center=mesh.polygons[poly.index].center
                    u=math.atan2(v.y,v.x)/math.tau
                    uc=math.atan2(center.y,center.x)/math.tau
                    u=uc+(u-uc+.5)%1-.5
                    uvs.data[loop].uv=(u,(v.z-.987)/(1.226-.987))
                else:
                    uvs.data[loop].uv=((abs(v.x)-1.4725)/.287,(v.y+41.17)/2.08) if key=='CurbMosaic' else ((v[a]+origin[a])/tiling,(v[b]+origin[b])/tiling)
        if key in ('Iron','Roof','Silver','Bronze','Mantle','ClearGlass'):
            mesh.set_sharp_from_angle(angle=.64)
        for index,data in enumerate(nif_export._chunks(ob,UNITS)):
            vs,ts,uv,ns=data
            props=lib.BSTriShapeBuf();props.hasFullPrecision=1;props.hasVertices=props.hasNormals=props.hasUV=1
            s=nif.createShapeFromData(key+str(index),vs,ts,uv,ns,props=props)
            optical=key in ('SeedGlass','ClearGlass','Opal')
            prog=SimpleNamespace(alpha_mode='BLEND' if optical else 'OPAQUE',two_sided=optical or key=='Roof')
            maps={}
            if '/Ironwork/' in path:
                root='Textures\\'+path.replace('/','\\')
                maps={k:root+suffix+'.dds' for k,suffix in [('diffuse','_d'),('normal','_n'),('smoothspec','_s')]}
                if key=='Mantle':maps['glow']=root+'_g.dds'
                if key=='Silver' or optical:maps['environment']=r'Textures\MoonGarden\MoonReflection.dds'
            nif_export._shader(s,'materials\\'+path.replace('/','\\')+'.bgsm',maps,prog,.70 if key=='Mantle' else 0)
            if optical:
                s.shader.properties.Shader_Flags_2 &= ~int(lib.ShaderFlags2FO4.ZBUFFER_WRITE)
                s.shader.properties.Env_Map_Scale={'SeedGlass':.32,'ClearGlass':.16,'Opal':.19}[key]
                s.save_shader_attributes()
            chunks.append(data);positions.extend(vs)
        ob.location=origin
    physics=chunks
    if collision_mesh is not None:
        physics=[]
        for vs,faces in collision_mesh.parts.values():
            physics.append(([tuple(q*UNITS for q in v) for v in vs],
                            [(f[0],f[i],f[i+1]) for f in faces for i in range(1,len(f)-1)]))
    expected=nif_collision.add(nif,physics,lib)
    nif.save();check=lib.NifFile(str(dest))
    if expected:nif_collision.verify(check,expected,lib)
    bounds=[math.floor(f(p[i] for p in positions)) if f==min else math.ceil(f(p[i] for p in positions)) for f in (min,max) for i in range(3)]
    assets.append(dict(id=name,mesh='MoonGarden\\'+dest.name,bounds=bounds,pos=[round(q*UNITS,4) for q in origin],collision=True))
    print('GARDEN MESH',name,bounds,flush=True)

def terrain_tile(ix,iy):
    g=Geometry();origin=(ix*32,iy*32,0);steps=36
    verts=[]
    for j in range(steps+1):
        for i in range(steps+1):
            x,y=i*32/steps,j*32/steps
            verts.append((x,y,ground(x+origin[0],y+origin[1])))
    faces=defaultdict(list)
    for j in range(steps):
        for i in range(steps):
            c=j*(steps+1)+i;a,b=origin[0]+(i+.5)*32/steps,origin[1]+(j+.5)*32/steps
            mat='River' if channels(a,b)<1.17 else 'Moss'
            faces[mat].append((c,c+1,c+steps+2,c+steps+1))
    for mat,fs in faces.items():g.add(mat,verts,fs)
    publish('GardenBank'+str(ix+2)+str(iy+2),g,origin)

def path():
    p=Geometry()
    p.box('Cobble',0,-20.4,-.23,2.95,41.6,.23)
    for side in (-1,1):
        for i in range(40):
            y=-40.65+i*1.04
            p.box('Curb',side*1.616,y,-.28,.287,1.036,.32,top=False)
            nouveau_ironwork.border_top(p,side,side*1.616,y)
    # A stone island beneath the fountain and three steps widening the approach.
    p.wheel('Curb',[(-.61,4.24),(-.19,4.24),(-.16,4.19)],48)
    p.wheel('Cobble',[(-.17,4.10),(-.02,4.10)],48)
    proxy=Geometry();proxy.box('Cobble',0,-20.4,-.23,3.519,41.6,.23)
    proxy.wheel('Stone',[(-.61,4.24),(-.02,4.24)],32)
    publish('PilgrimWalk',p,collision_mesh=proxy)

def lantern():
    p=Geometry()
    nouveau_ironwork.lantern(p)
    proxy=Geometry();proxy.wheel('Iron',[(-.11,.27),(.17,.18),(.27,.105),(.76,.10),(.91,.235),(1.43,.30),(1.62,.085),(1.79,.02)],12)
    publish('PathLantern',p,collision_mesh=proxy)

def stone():
    p=Geometry();rng=random.Random(449);n=11;vs=[]
    for z,rad in [(-.12,.51),(.04,.67),(.26,.55),(.39,.30)]:
        for i in range(n):
            a=(i+rng.uniform(-.16,.16))*math.tau/n;r=rad*rng.uniform(.78,1.14)
            vs.append((r*math.cos(a),r*.69*math.sin(a),z+rng.uniform(-.048,.048)))
    fs=[tuple(range(n-1,-1,-1))]
    for j in range(3):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n;fs.append((a,b,b+n,a+n))
    fs.append(tuple(range(3*n,4*n)));p.add('Stone',vs,fs);publish('StreamStone',p)

if '--lantern-only' not in sys.argv:path()
lantern()
if '--ironwork' in sys.argv:
    layout=HERE/'mesh-layout.json'
    updates={row['id']:row for row in assets}
    previous=json.loads(layout.read_text())
    layout.write_text(json.dumps([updates.get(row['id'],row) for row in previous],indent=2))
    source=HERE/('NouveauLantern.blend' if '--lantern-only' in sys.argv else 'NouveauIronwork.blend')
else:
    stone()
    for ix in range(-2,2):
        for iy in range(-2,2):terrain_tile(ix,iy)
    (HERE/'mesh-layout.json').write_text(json.dumps(assets,indent=2))
    source=HERE/'MoonGardenLandscape.blend'
bpy.ops.file.pack_all()
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(source))
