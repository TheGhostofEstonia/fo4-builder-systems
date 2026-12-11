"""Build a flowering Japanese hill cherry in Blender and export its collision-equipped Fallout 4 NIF."""
import json
import math
import os
from pathlib import Path
import random
import sys
from types import SimpleNamespace

import bpy
from mathutils import Vector

HOME = Path(__file__).resolve().parent
TOOLS = HOME.parents[2]
OUT = HOME.parent/'stage/Data'
addons=Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons'
for path in [addons,TOOLS/'BlenderAutoCollision',TOOLS/'BlenderOvergrowth']:
    sys.path.insert(0,str(path))
import io_scene_nifly
from io_scene_nifly.pyn import pynifly
import fo4_auto_collision
from verdant_wrap import game
sys.path.insert(0,str(HOME))
import wind

io_scene_nifly.register()
fo4_auto_collision.register()
bpy.ops.wm.read_homefile(use_empty=True)
bpy.context.preferences.filepaths.save_version=0
rng=random.Random(43496)
up=Vector((0,0,1))
def polar(a): return Vector((math.cos(a),math.sin(a),0))


class Surface:
    def __init__(self):
        self.verts=[]; self.faces=[]; self.uv=[]
        self.branch='Trunk'
        self.face_branches=[]

    def add(self,vertices,faces,uv):
        start=len(self.verts)
        self.verts.extend(vertices)
        self.faces.extend(tuple(start+i for i in f) for f in faces)
        self.face_branches.extend([self.branch]*len(faces))
        self.uv.extend(uv)

    def mesh(self,name,factor):
        mesh=bpy.data.meshes.new(name)
        mesh.from_pydata([v*factor for v in self.verts], [], self.faces)
        mesh.update()
        tex=mesh.uv_layers.new(name='SurfaceUV')
        for face, coords in zip(mesh.polygons,self.uv):
            face.use_smooth=True
            for i,coord in zip(face.loop_indices,coords):
                tex.data[i].uv=coord
        obj=bpy.data.objects.new(name,mesh)
        bpy.context.collection.objects.link(obj)
        return obj


wood=Surface()
leaves=Surface()
collision=Surface()
pivots={}
def tube(pts,radii,sides,level,physical=False):
    pts=[Vector(p) for p in pts]
    lateral=polar(rng.uniform(0,math.tau))
    vertices=[]; faces=[]; uv=[]
    vcoord=[rng.uniform(0,2)]
    ustart=rng.uniform(0,1)
    circumference=max(1,round(math.tau*radii[0]/.5))
    phase=rng.random()*math.tau
    for k,(p,r) in enumerate(zip(pts,radii)):
        d=(pts[min(k+1,len(pts)-1)]-pts[max(0,k-1)]).normalized()
        lateral=(lateral-d*d.dot(lateral)).normalized()
        cross=d.cross(lateral)
        if k:vcoord.append(vcoord[-1]+(p-pts[k-1]).length/.52)
        for j in range(sides):
            a=math.tau*j/sides
            ridges=1+(.085 if level<2 else .035)*math.sin(3*a+phase+k*.13)+.03*math.sin(5*a-phase)
            vertices.append(p+(lateral*math.cos(a)+cross*math.sin(a))*r*ridges)
    for k in range(len(pts)-1):
        for j in range(sides):
            nxt=(j+1)%sides
            faces.append((k*sides+j,k*sides+nxt,(k+1)*sides+nxt,(k+1)*sides+j))
            u0=ustart+j/sides*circumference;u1=ustart+(j+1)/sides*circumference
            uv.append(((u0,vcoord[k]),(u1,vcoord[k]),(u1,vcoord[k+1]),(u0,vcoord[k+1])))
    for k,indices in [(0,range(sides-1,-1,-1)), (len(pts)-1,range(sides))]:
        indices=list(indices)
        faces.append(tuple(k*sides+j for j in indices))
        uv.append(tuple((.5+.45*math.cos(math.tau*j/sides),.5+.45*math.sin(math.tau*j/sides)) for j in indices))
    wood.add(vertices,faces,uv)
    if physical:collision.add(vertices,faces,uv)


def card(base,direction,slot,length):
    d=direction.normalized()
    normal=polar(rng.uniform(0,math.tau))+up*rng.uniform(-.45,1.05)
    side=d.cross(normal).normalized()
    front=side.cross(d).normalized()
    # Two segments gently curl the twig plane and break up grazing-angle cross cards.
    anchor=.485 if slot==0 else .58
    if rng.random()<.5:
        anchor=1-anchor; rev=True
    else:rev=False
    verts=[]
    for t in (0,.48,1):
        center=base+d*length*t+front*(length*t*t*.16)
        verts.extend([center+side*(u-anchor)*length for u in (0,1)])
    left=(slot+(1 if rev else 0))*.5
    right=(slot+(0 if rev else 1))*.5
    leaves.add(verts,[(0,1,3,2),(2,3,5,4)],
               [((left,0),(right,0),(right,.48),(left,.48)),
                ((left,.48),(right,.48),(right,1),(left,1))])


def arch(start,delta,count,swell,side):
    return [start+delta*(i/count)+swell*math.sin(math.pi*i/count)+side*math.sin(2*math.pi*i/count) for i in range(count+1)]


# Flaring root collars, tapered exposed radial roots and low division into five scaffold limbs.
main=[(0,0,-.17),(.02,.04,.12),(.04,.06,.47),(-.1,.10,.95),(-.16,.11,1.44),(-.08,.09,1.92),(.12,.07,2.52),(.16,.18,2.98)]
tube(main,[.54,.46,.34,.29,.26,.23,.17,.12],16,0,True)
for i in range(10):
    a=i*math.tau/10+rng.uniform(-.19,.19);rad=polar(a);tan=polar(a+math.pi/2)
    path=[Vector((0,0,.39)),rad*.29+up*.22,rad*.58+tan*.06+up*.055,rad*.96+tan*.14-up*.01,
          rad*rng.uniform(1.18,1.55)+tan*rng.uniform(.06,.3)-up*.085]
    tube(path,[.15,.19,.12,.064,.012],7,1)

for i in range(8):
    angle=i*2.39996+rng.uniform(-.17,.17)
    rad=polar(angle);tan=polar(angle+math.pi/2)
    start=Vector(main[3+i%5]); tall=i%3==0
    end=rad*rng.uniform(1.25,2.1)+up*rng.uniform(2.35 if tall else 1.65,3.55 if tall else 2.45)
    major=arch(start,end,7,-rad*.28+tan*rng.uniform(-.42,.42),tan*rng.uniform(-.13,.13))
    inner,outer=f'Bough{i+1:02d}',f'Spray{i+1:02d}'
    pivots[inner]=(start,'Trunk')
    pivots[outer]=(major[6],inner)
    wood.branch=inner
    radius=rng.uniform(.115,.185)
    first_face=len(wood.faces)
    tube(major,[radius*((1-j/8)**.79) for j in range(8)],9,1,True)
    # The outer scaffold section and everything growing from it bend at the same ring.
    for face in [*range(first_face+6*9,first_face+7*9),len(wood.faces)-1]:
        wood.face_branches[face]=outer
    for j,k in enumerate([3,5,6,7]):
        wood.branch=leaves.branch=outer if k>=6 else inner
        b=angle+(1 if j%2 else -1)*rng.uniform(.24,1.04)
        side=polar(b)
        delta=side*rng.uniform(.72,1.75)+up*rng.uniform(.65,1.65)
        second=arch(major[k],delta,5,up*.1+polar(b+1.57)*rng.uniform(-.20,.20),tan*rng.uniform(-.075,.075))
        radius2=radius*rng.uniform(.32,.54)
        tube(second,[radius2*((1-h/6)**.83) for h in range(6)],7,2)
        for q,branch_index in enumerate([2,3,4,5]):
            c=b+rng.uniform(.38,1.35)*(1 if q%2 else -1)
            forward=polar(c); droop=rng.uniform(-.44,.65)
            third=arch(second[branch_index],forward*rng.uniform(.61,1.28)+up*droop,4,up*rng.uniform(.12,.28),polar(c+1.57)*rng.uniform(-.10,.10))
            tube(third,[.026,.022,.015,.010,.005],5,3)
            for h in range(1,5):
                for sign in (-1,1):
                    e=c+sign*rng.uniform(.35,1.45); twigdir=polar(e)
                    line=arch(third[h],twigdir*rng.uniform(.22,.62)+up*rng.uniform(-.3,.46),2,up*.06,tan*.015)
                    tube(line,[.009,.0065,.003],3,4)
                    for ix in range(rng.randint(3,5)):
                        t=(ix+.4)/4.5
                        base=line[0].lerp(line[-1],t)
                        v=polar(e+(1 if ix%2 else -1)*rng.uniform(.40,1.42))+up*rng.uniform(-.55,1.36)
                        slot=int(rng.random()<.24)
                        card(base,v,slot,rng.uniform(.255,.39) if not slot else rng.uniform(.22,.34))

height=max(v.z for v in leaves.verts)
units=70*7.9/height
bark=wood.mesh('CherryBark',units)
crown=leaves.mesh('FloweringCherry_Foliage',units)
proxy=collision.mesh('FloweringCherry',units)
rel={'mesh':'Meshes/MoonGarden/FloweringCherry.nif','base_bgsm':'Materials/MoonGarden/CherryBark.bgsm',
     'foliage_bgsm':'Materials/MoonGarden/CherryCrown.bgsm'}
for role,name in [('base','CherryBark'),('atlas','CherryCrown')]:
    for kind in 'dns':rel[f'{role}_{kind}']=f'Textures/MoonGarden/{name}_{kind}'
for key,maker in [('base_bgsm',game.base_bgsm),('foliage_bgsm',game.foliage_bgsm)]:
    path=OUT/rel[key];path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(maker(rel))


def material(obj,role,name,field):
    tex={slot:rel[f'{role}_{s}'] for slot,s in [('Diffuse','d'),('Normal','n'),('Specular','s')]}
    img=bpy.data.images.load(str(HOME/f'art/{name}_d.png'));img.pack()
    mat=game.shader_material(name,rel[field],tex,preview=img)
    node=mat.node_tree.nodes.get('Image Texture')
    if role=='atlas':
        # Match the native alpha test for source rendering.
        threshold=mat.node_tree.nodes.new('ShaderNodeMath')
        threshold.operation='GREATER_THAN'
        threshold.inputs[1].default_value=.5
        mat.node_tree.links.new(node.outputs['Alpha'],threshold.inputs[0])
        mat.node_tree.links.new(threshold.outputs[0],mat.node_tree.nodes['Principled BSDF'].inputs['Alpha'])
    obj.data.materials.append(mat)
    return tex


bark_textures=material(bark,'base','CherryBark','base_bgsm')
atlas_textures=material(crown,'atlas','CherryCrown','foliage_bgsm')
dest=OUT/rel['mesh'];dest.parent.mkdir(exist_ok=True,parents=True)
proxy.f4ac.mode='FULL';proxy.f4ac.enabled=True
reader=SimpleNamespace(NifFile=lambda path:fo4_auto_collision.read_nif(pynifly,path),PynBufferTypes=pynifly.PynBufferTypes)
with game.staged_nif(dest) as staged:
    # The exporter resolves preview image nodes before explicit fallback paths. Export with
    # the runtime slots alone, then restore the packed authoring material to the blend.
    preview=bark.active_material
    export_mat=game.shader_material('CherryBark export',rel['base_bgsm'],bark_textures)
    bark.data.materials[0]=export_mat
    try:
        fo4_auto_collision.export_nif(proxy,bpy.context,str(staged),visible=bark)
    finally:
        bark.data.materials[0]=preview
        bpy.data.materials.remove(export_mat)
    tris=game.append_shape(reader,staged,'FloweringCherry_Foliage',crown.data,rel['foliage_bgsm'],atlas_textures,
                           game.FOLIAGE_SHADER_FLAGS,True)
    report=game.validate(reader,staged,True,tris)
    wind_report=wind.write(staged,wood,leaves,pivots,units)
proxy.f4ac.enabled=False
proxy.display_type='WIRE';proxy.hide_render=True;proxy.hide_set(True)
scene=bpy.context.scene
scene.unit_settings.system='METRIC';scene.unit_settings.scale_length=1/70
wind.rig(bark,crown,wood,leaves,pivots,units)
for obj,name in [(bark,'CherryBark'),(crown,'CherryCrown')]:
    mat=obj.active_material
    src=mat.node_tree.nodes.new('ShaderNodeTexImage')
    src.image=bpy.data.images.load(str(HOME/f'art/{name}_n.png'));src.image.colorspace_settings.name='Non-Color';src.image.pack()
    normal=mat.node_tree.nodes.new('ShaderNodeNormalMap')
    normal.inputs['Strength'].default_value=.65 if obj==bark else .3
    mat.node_tree.links.new(src.outputs['Color'],normal.inputs['Color'])
    mat.node_tree.links.new(normal.outputs['Normal'],mat.node_tree.nodes['Principled BSDF'].inputs['Normal'])
# An independent presentation floor sits at the intended grade and is excluded from the NIF.
bpy.ops.mesh.primitive_plane_add(size=9000)
floor=bpy.context.object;floor.name='Studio ground at planting grade'
ground=bpy.data.materials.new('Studio slate');ground.diffuse_color=(.14,.18,.18,1);floor.data.materials.append(ground)
scene.world=bpy.data.worlds.new('Garden twilight')
scene.world.use_nodes=True
scene.world.node_tree.nodes['Background'].inputs[0].default_value=(.24,.28,.31,1)
scene.world.node_tree.nodes['Background'].inputs[1].default_value=.75
for loc,energy,colour in [((-320,-660,850),3,(1,.88,.81)),((430,250,560),2,(.84,.87,1))]:
    lamp=bpy.data.lights.new('Soft directional light','SUN');lamp.energy=energy;lamp.angle=.24;lamp.color=colour
    obj=bpy.data.objects.new(lamp.name,lamp);scene.collection.objects.link(obj);obj.location=loc
    obj.rotation_euler=(Vector((0,0,230))-obj.location).to_track_quat('-Z','Y').to_euler()
cam=bpy.data.cameras.new('Botanical study');cam.type='ORTHO'
obj=bpy.data.objects.new('Botanical study',cam);scene.collection.objects.link(obj);scene.camera=obj
obj.location=(680,-1140,445)
target=Vector((0,0,268))
obj.rotation_euler=(target-obj.location).to_track_quat('-Z','Y').to_euler()
cam.ortho_scale=max((max(v[i] for v in leaves.verts)-min(v[i] for v in leaves.verts))*units for i in (0,1))*1.12
cam.clip_end=3500
scene.render.engine='CYCLES';scene.cycles.samples=12;scene.cycles.use_denoising=True
scene.render.resolution_x=1080;scene.render.resolution_y=1000;scene.render.resolution_percentage=100
scene.render.filepath=str(HOME/'FloweringCherry.jpg')
scene.render.image_settings.file_format='JPEG';scene.render.image_settings.quality=94
scene.view_settings.view_transform='AgX'
for area in bpy.context.screen.areas:
    if area.type=='VIEW_3D':area.spaces.active.region_3d.view_perspective='CAMERA'
bpy.ops.wm.save_as_mainfile(filepath=str(HOME/'FloweringCherry.blend'))
report.update(card_count=len(leaves.faces)//2,height_metres=7.9,texture_size=[2048,1024],
              mesh_bounds_units=[[round(min(v[i] for v in wood.verts+leaves.verts)*units,2) for i in range(3)],
                                 [round(max(v[i] for v in wood.verts+leaves.verts)*units,2) for i in range(3)]])
(HOME/'tree-inspection.json').write_text(json.dumps(report,indent=2))
(HOME/'wind-inspection.json').write_text(json.dumps(wind_report,indent=2))
print(report,flush=True)
if '--mesh-only' in sys.argv:sys.exit(0)
bpy.ops.render.render(write_still=True)
# Keep the full tree selected on open, but photograph the front terminal sprays as a second view.
sprigs=[v*units for v in leaves.verts[::6]]
front=Vector((.5,-1,0)).normalized()
focus=max((v for v in sprigs if 340<v.z<430),key=lambda v:v.dot(front)-.6*abs(v.x-105))
obj.location=focus+front*480+up*60
obj.rotation_euler=(focus-obj.location).to_track_quat('-Z','Y').to_euler()
cam.ortho_scale=121
scene.render.resolution_x=1000;scene.render.resolution_y=790;scene.cycles.samples=20
scene.render.filepath=str(HOME/'CherrySpraysDetail.jpg')
bpy.ops.render.render(write_still=True)
