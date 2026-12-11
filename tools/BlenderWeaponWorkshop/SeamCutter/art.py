"""Run with the installed Blender and its Texture Workshop and Weapon Workshop add-ons."""
from pathlib import Path
import io
import math
import sys
import bpy
import numpy as np
from mathutils import Vector
from texture_workshop import fo4_export, fo4_material
from fo4_weapon_workshop import publish
from fo4_effect_workshop import native

here = Path(__file__).resolve().parent
game = here.parents[2]
sys.path.insert(0, str(game / 'Tools/FalloutAnimationPipeline'))
from ba2_assets import read_asset
from game_test.plugin_records import records
stage = here / 'build'
data = stage / 'Data'
namespace = 'Weapons/M7SeamCutter'
scene = bpy.context.scene
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
scene.unit_settings.system = 'METRIC'
art = bpy.data.collections.new('M-7 cutter assembly')
scene.collection.children.link(art)
rng = np.random.default_rng(707)

def finish_material(name, color, spec, gloss, kind):
    n = 512
    y, x = np.indices((n, n))
    grain = rng.normal(0, 1, (n, n))
    # Smooth, periodic multi-scale grime and pitting. Material-specific relief
    # drives both the tangent normal and the reflectance of exposed surfaces.
    def field(scale):
        a = rng.normal(size=(scale, scale))
        ix = x*scale/n
        iy = y*scale/n
        u, v = ix%1, iy%1
        u, v = u*u*(3-2*u), v*v*(3-2*v)
        i, j = ix.astype(int), iy.astype(int)
        return ((1-u)*(1-v)*a[j,i]+u*(1-v)*a[j,(i+1)%scale]+
                (1-u)*v*a[(j+1)%scale,i]+u*v*a[(j+1)%scale,(i+1)%scale])
    wear = field(24)*.7+field(72)*.32+grain*.14
    chips = np.clip((wear-1.10)*4, 0, 1)
    if kind == 'rubber':
        relief = .5*np.cos((x+y)*2*np.pi/16)*np.cos((x-y)*2*np.pi/16)+grain*.045
    elif kind == 'metal':
        relief = grain*.12+np.sin(x*2*np.pi/4)*.08
    else:
        relief = .42*chips+grain*.06
    diffuse = np.array(color)[None,None,:]*(1+(.09*wear+.055*field(7))[:,:,None])
    if kind == 'paint':
        diffuse = diffuse*(1-chips[:,:,None])+chips[:,:,None]*np.array([.18,.15,.105])
    if kind == 'lens':
        radial = np.hypot((x-255)/255,(y-255)/255)
        diffuse *= (.65+.35*np.cos(26*radial)**2)[:,:,None]
    def rgba(rgb):
        a = np.ones((n,n,4),np.float32)
        a[:,:,:3] = np.clip(rgb,0,1)
        return a
    nx = (np.roll(relief,1,1)-np.roll(relief,-1,1))*.35
    ny = (np.roll(relief,1,0)-np.roll(relief,-1,0))*.35
    normal = np.stack((nx,ny,np.ones_like(nx)),axis=-1)
    normal /= np.linalg.norm(normal,axis=-1,keepdims=True)
    smooth = rgba(0)
    smooth[:,:,0] = np.clip(spec+.08*chips,0,1)
    smooth[:,:,1] = np.clip(gloss-.07*wear,0,1)
    maps = dict(diffuse=rgba(diffuse), normal=rgba(.5+.5*normal), smoothspec=smooth)
    if kind=='lens':
        maps['glow']=rgba(diffuse)
    dest = data/'Textures'/namespace
    dest.mkdir(parents=True,exist_ok=True)
    files = fo4_export.write_maps(dest,name,maps)
    paths = {k:namespace+'/'+Path(v).name for k,v in files.items()}
    material_dir = data/'Materials'/namespace
    material_dir.mkdir(parents=True,exist_ok=True)
    (material_dir/(name+'.bgsm')).write_bytes(fo4_material.encode(paths,emittance=2.2))
    mat=bpy.data.materials.new(name)
    mat.diffuse_color=(*color,1)
    mat.fo4_weapon_bgsm=namespace+'/'+name+'.bgsm'
    mat.use_nodes=True
    shader=mat.node_tree.nodes.get('Principled BSDF')
    tex=mat.node_tree.nodes.new('ShaderNodeTexImage')
    tex.image=bpy.data.images.load(str(dest/'Sources'/(name+'_d.png')))
    tex.image.pack()
    mat.node_tree.links.new(tex.outputs['Color'],shader.inputs['Base Color'])
    shader.inputs['Roughness'].default_value=1-gloss
    return mat

ochre=finish_material('PitYellow',(.48,.255,.033),.31,.48,'paint')
steel=finish_material('Gunmetal',(.073,.085,.088),.64,.52,'metal')
copper=finish_material('OxideCopper',(.32,.106,.039),.67,.66,'metal')
rubber=finish_material('CableRubber',(.021,.025,.023),.11,.29,'rubber')
lens=finish_material('EmitterGlass',(.95,.11,.016),.55,.88,'lens')

def part(name,mat):
    obj=bpy.context.object
    for coll in list(obj.users_collection):
        coll.objects.unlink(obj)
    art.objects.link(obj)
    obj.name=name
    obj.data.materials.append(mat)
    return obj

def box(name,xyz,size,mat,bevel=.004):
    bpy.ops.mesh.primitive_cube_add(size=1,location=xyz)
    ob=part(name,mat)
    ob.dimensions=size
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    if min(size)<.005:
        return ob
    mod=ob.modifiers.new('Machined corners','BEVEL')
    mod.width=min(bevel,min(size)*.3)
    mod.segments=2
    ob.modifiers.new('Flat machined faces','WEIGHTED_NORMAL')
    return ob

def tube(name,start,end,radius,mat,sides=16):
    a,b=Vector(start),Vector(end)
    bpy.ops.mesh.primitive_cylinder_add(vertices=sides,radius=radius,depth=(b-a).length,location=(a+b)/2)
    ob=part(name,mat)
    ob.rotation_euler=(b-a).to_track_quat('Z','Y').to_euler()
    return ob

box('Forged spine',(0,.061,-.012),(.105,.47,.085),steel,.012)
box('Rear power housing',(0,-.077,.005),(.113,.173,.096),ochre,.017)
box('Recessed operator instrument plate',(0,-.164,.011),(.087,.004,.046),steel,.003)
for i in range(5):
    box('Thermal scale tick',(-.032+i*.010,-.168,.017),(.003,.003,.012),copper,.0006)
box('Calibration witness mark',(-.016,-.169,.002),(.030,.003,.004),ochre,.0006)
tube('Pilot lamp bezel',(.030,-.168,.008),(.030,-.171,.008),.009,steel)
tube('Pilot lamp',(.030,-.171,.008),(.030,-.173,.008),.006,lens)
box('Upper insulated rail',(0,-.085,.087),(.048,.151,.023),rubber)
for y in (-.16,-.01):
    box('Lifting handle foot',(0,y,.064),(.047,.024,.044),steel)
for side in (-1,1):
    for y in (-.137,-.022):
        tube('Flush cover fastener',(side*.054,y,.02),(side*.060,y,.02),.009,steel,6)
    box('Radiator manifold',(side*.049,.101,-.008),(.023,.16,.105),copper)
    for i in range(10):
        box('Radiator lamella',(side*.057,.034+i*.015,-.006),(.027,.005,.112),steel,.0015)
    box('Armoured cheek',(side*.074,.144,.045),(.015,.245,.031),ochre)
    points=[(side*.053,-.145,-.028),(side*.09,-.103,-.057),
            (side*.091,.025,-.068),(side*.067,.14,-.048)]
    for a,b in zip(points,points[1:]):
        tube('Coolant return hose',a,b,.012,rubber)
    for i in range(3):
        ob=box('Recessed warning slash',(side*.057,-.11+i*.021,.003),(.003,.009,.045),rubber,.001)
        ob.rotation_euler.x=-.37
# Two bored outboard vents on the right radiator. Their throats sit at the FX sockets.
for y in (.066,.116):
    tube('Right exhaust ferrule',(.065,y,.012),(.094,y+.008,.016),.012,copper,16)
    tube('Right exhaust lip',(.088,y+.006,.015),(.097,y+.009,.016),.014,steel,16)
    tube('Recessed exhaust throat',(.097,y+.009,.016),(.0976,y+.0092,.0161),.009,rubber,16)
tube('Optical sleeve',(0,.16,-.01),(0,.312,-.01),.05,steel,12)
for i in range(4):
    tube('Copper collimator ring',(0,.186+.022*i,-.01),(0,.193+.022*i,-.01),.055,copper,16)
tube('Octagonal nose guard',(0,.277,-.01),(0,.321,-.01),.066,ochre,8)
tube('Recessed ceramic rim',(0,.32,-.01),(0,.325,-.01),.047,steel,24)
tube('Coated output optic',(0,.324,-.01),(0,.326,-.01),.036,lens,32)
# One draw shape per surface, while keeping the editable component build in this file.
cfg=scene.fo4_weapon
cfg.asset_id='M7SeamCutter'
cfg.title='M-7 Seam Cutter'
cfg.profile='LASER_RIFLE'
cfg.art=art
cfg.damage=8
cfg.weight=8.5
cfg.value=285
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(here/'M7SeamCutter.blend'))
# Collapse evaluated meshes by material for the runtime only.
bpy.ops.object.select_all(action='DESELECT')
for ob in list(art.objects):
    bpy.context.view_layer.objects.active=ob
    ob.select_set(True)
    bpy.ops.object.convert(target='MESH')
    ob.select_set(False)
for mat in (ochre,steel,copper,rubber,lens):
    obs=[ob for ob in art.objects if ob.data.materials[0]==mat]
    for ob in obs: ob.select_set(True)
    bpy.context.view_layer.objects.active=obs[0]
    bpy.ops.object.join()
    bpy.ops.object.select_all(action='DESELECT')
codec=native.dependencies(game)
from texture_workshop import nif_export, nif_collision
_,_,units=nif_collision.preflight(nif_export._library())
# build_art resolves material paths from Data. Let it see staged materials and
# the actual vanilla archives used for its dependencies independently.
bounds,count=publish.build_art(bpy.context,art,stage/'art.nif',stage)
barrel=next(r for r in records(game/'Data/Fallout4.esm',{b'OMOD'}) if r.form_id==publish.LASER_LONG_BARREL)
model=dict(barrel.subs())[b'MODL'][:-1].decode()
template=read_asset(game/'Data/Fallout4 - Meshes.ba2','meshes/'+model)
target=data/'Meshes'/namespace/'Cutter.nif'
target.parent.mkdir(parents=True,exist_ok=True)
model=codec.from_stream(io.BytesIO(publish.model_variant(codec,template,(stage/'art.nif').read_bytes(),count)))
weapon_root=model.roots[0]
socket=type(weapon_root)(model)
socket.name='M7Muzzle'
socket.translation.y=.326*units
socket.translation.z=-.010*units
socket.scale=1
socket.rotation.set_identity()
socket.flags=14
children=[*weapon_root.children,socket]
weapon_root.num_children=len(children)
weapon_root.reset_field('children')
weapon_root.children[:]=children
stream=io.BytesIO()
codec.to_stream(model,stream)
target.write_bytes(stream.getvalue())
assert count==5
# This model is attached to the world scene. Its depth and FOV match the
# contact surface, independently of first-person weapon camera projection.
vfx=codec.from_stream(io.BytesIO(read_asset(game/'Data/Fallout4 - Meshes.ba2','meshes/effects/laserbeamloopred.nif')))
root=vfx.roots[0]
root.name='M7OpticalStream'
root.scale=.0001
# Give the ribbon a straight incandescent core and a diffuse amber sheath.
# A fixed emissive profile keeps the beam continuous at every animation phase.
u=np.linspace(-1,1,512)[None,:]
profile=np.ones((32,512,4),dtype=np.float32)
profile[:,:,0]=1
profile[:,:,1]=.16+.78*np.exp(-42*u*u)
profile[:,:,2]=.027+.68*np.exp(-70*u*u)
profile[:,:,3]=np.exp(-7*u*u)
beamdir=data/'Textures'/namespace
fo4_export.write_maps(beamdir,'CuttingArc',{'diffuse':profile})
for block in vfx.blocks:
    if type(block).__name__!='BSTriShape':continue
    vertices=list(block.vertex_data)
    low=min(v.vertex.x for v in vertices)
    width=max(v.vertex.x for v in vertices)-low
    for vert in vertices:
        vert.uv.u=(vert.vertex.x-low)/width
        vert.uv.v=vert.vertex.y/518
        vert.vertex.x*=.60
    shader=block.shader_property
    shader.controller=None
    shader.source_texture=r'Textures\Weapons\M7SeamCutter\CuttingArc_d.dds'
    shader.uv_offset.u=shader.uv_offset.v=0
    shader.uv_scale.u=shader.uv_scale.v=1
    shader.base_color.r=shader.base_color.g=shader.base_color.b=1
    shader.base_color.a=1
    shader.base_color_scale=2.8
stream=io.BytesIO()
codec.to_stream(vfx,stream)
(target.parent/'Stream.nif').write_bytes(stream.getvalue())
print('Built M-7 assembly and five Texture Workshop surfaces.')
