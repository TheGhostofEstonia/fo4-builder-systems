"""Build Meridian's original rigid artwork, game textures and dynamic pickup hulls in Blender."""
import io
import math
import sys
from pathlib import Path, PureWindowsPath
import bpy
import numpy as np
from mathutils import Vector
from texture_workshop import fo4_export, fo4_material, nif_collision, nif_export
from fo4_weapon_workshop import publish
from fo4_effect_workshop import native

here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
from finish_workshop import paint_shell, gauge_material, dial_uv
import corona
game=here.parents[2]
sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
data=here/'build/Data'
ns='Weapons/Meridian64'
meshdir=data/'Meshes'/ns
meshdir.mkdir(parents=True,exist_ok=True)
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()
scene=bpy.context.scene
lib=nif_export._library()
pack,unpack,units=nif_collision.preflight(lib)
scene.unit_settings.scale_length=1/units
codec=native.dependencies(game)
rng=np.random.default_rng(1964)

def finish(name,base,metal,smooth,kind='paint'):
    n=512
    y,x=np.indices((n,n))
    noise=rng.normal(size=(n,n))
    veins=np.sin(x*.065+.5*np.sin(y*.041)+3.6*np.sin((x+y)*.018))
    grain=veins+.40*np.sin(veins*13+x*.026) if kind=='grip' else np.sin(y*math.tau/4)*.35
    relief=.33*grain+.14*noise
    wear=np.clip((noise-2.2)*.40,0,.7) if kind=='paint' else np.zeros_like(x)
    def field(grid):
        samples=rng.normal(size=(grid,grid))
        u=x*grid/n;v=y*grid/n;i=u.astype(int);j=v.astype(int);u%=1;v%=1
        u=u*u*(3-2*u);v=v*v*(3-2*v)
        return (1-v)*((1-u)*samples[j,i]+u*samples[j,(i+1)%grid])+v*((1-u)*samples[(j+1)%grid,i]+u*samples[(j+1)%grid,(i+1)%grid])
    cloud=field(8)*.6+field(26)*.3+field(64)*.1
    rough_variation=.06*cloud;reflectance=metal+.025*cloud
    def rgba(rgb):
        a=np.ones((n,n,4),dtype=np.float32)
        a[:,:,:3]=np.clip(rgb,0,1)
        return a
    color=np.array(base)*(1+(.075*grain+.035*noise+.15*cloud)[:,:,None])
    if kind=='grip':
        color+=np.maximum(grain-.23,0)[:,:,None]*[.083,.035,.012]
    if kind=='metal':
        brush=(np.sin(y*.57+.6*cloud)+.55*np.cos(y*1.41))
        dragged=np.clip((field(32)+.28*brush-1.10)*1.7,0,1)
        color*=1+(.095*brush-.28*dragged)[:,:,None]
        rough_variation=.035*brush+.092*cloud-.23*dragged;reflectance=metal-.18*dragged
        relief=.085*brush-.28*dragged+.034*noise
    if kind=='checkering':
        u=x/(n-1);v=y/(n-1)
        frame=np.minimum(np.minimum(u,1-u)*1.9,np.minimum(v,1-v)*3.2)
        inset=np.clip((frame-.11)/.019,0,1)
        a=np.abs(2*((u*11+v*22)%1)-1);b=np.abs(2*((u*11-v*22)%1)-1)
        diamond=np.minimum(a,b);tops=np.clip((diamond-.31)*2.5,0,1)
        hand=np.exp(-((u-.59)/.35)**2-((v-.52)/.36)**2)
        color*= (.66+.43*tops*inset+.22*hand+.19*veins)[:,:,None]
        color+=((1-tops)*inset*.65)[:,:,None]*[.044,.026,.014]
        seam=np.exp(-((frame-.095)/.008)**2)
        color*=1-.56*seam[:,:,None]
        relief=2.8*inset*diamond*(1-.38*hand)-1.15*seam+.065*noise
        rough_variation=.18*tops+.18*hand-.20*(1-tops)*inset+.05*cloud
        reflectance=metal+.11*tops*inset
    color=color*(1-wear[:,:,None])+wear[:,:,None]*[.31,.30,.25]
    strength=1.35 if kind=='checkering' else (.15 if kind=='metal' else .22)
    normal=np.stack([strength*(np.roll(relief,1,1)-np.roll(relief,-1,1)),strength*(np.roll(relief,1,0)-np.roll(relief,-1,0)),np.ones_like(relief)],axis=-1)
    normal/=np.linalg.norm(normal,axis=-1)[:,:,None]
    spec=rgba(0);spec[:,:,0]=np.clip(reflectance,0,1);spec[:,:,1]=np.clip(smooth+rough_variation+.016*noise,.04,.96)
    maps=dict(diffuse=rgba(color),normal=rgba(.5+.5*normal),smoothspec=spec)
    if kind=='lamp':maps['glow']=rgba(color*.85)
    dest=data/'Textures'/ns;dest.mkdir(parents=True,exist_ok=True)
    files=fo4_export.write_maps(dest,name,maps)
    matdir=data/'Materials'/ns;matdir.mkdir(parents=True,exist_ok=True)
    (matdir/(name+'.bgsm')).write_bytes(fo4_material.encode({k:ns+'/'+Path(v).name for k,v in files.items()},emittance=1.1))
    mat=bpy.data.materials.new(name);mat.diffuse_color=(*base,1);mat.fo4_weapon_bgsm=ns+'/'+name+'.bgsm'
    mat.use_nodes=True;shader=mat.node_tree.nodes.get('Principled BSDF')
    tex=mat.node_tree.nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(dest/'Sources'/(name+'_d.png')));tex.image.pack()
    mat.node_tree.links.new(tex.outputs['Color'],shader.inputs['Base Color'])
    normal_tex=mat.node_tree.nodes.new('ShaderNodeTexImage')
    normal_tex.image=bpy.data.images.load(str(dest/'Sources'/(name+'_n.png')))
    normal_tex.image.colorspace_settings.name='Non-Color';normal_tex.image.pack()
    normal_node=mat.node_tree.nodes.new('ShaderNodeNormalMap')
    mat.node_tree.links.new(normal_tex.outputs['Color'],normal_node.inputs['Color'])
    mat.node_tree.links.new(normal_node.outputs['Normal'],shader.inputs['Normal'])
    shader.inputs['Metallic'].default_value=.82 if kind=='metal' else .12
    packed=mat.node_tree.nodes.new('ShaderNodeTexImage');packed.label='Fallout reflectance and smoothness'
    packed.image=bpy.data.images.load(str(dest/'Sources'/(name+'_s.png')))
    packed.image.colorspace_settings.name='Non-Color';packed.image.pack()
    split=mat.node_tree.nodes.new('ShaderNodeSeparateColor')
    inv=mat.node_tree.nodes.new('ShaderNodeMath');inv.operation='SUBTRACT';inv.inputs[0].default_value=1
    links=mat.node_tree.links;links.new(packed.outputs['Color'],split.inputs[0])
    links.new(split.outputs['Red'],shader.inputs['Specular IOR Level']);links.new(split.outputs['Green'],inv.inputs[1])
    links.new(inv.outputs[0],shader.inputs['Roughness'])
    return mat

aqua=finish('Lagoon',(.034,.32,.295),.30,.62)
cream=finish('Ivory',(.81,.69,.45),.23,.56)
dark=finish('Bakelite',(.048,.025,.02),.20,.38,'grip')
checkered=finish('PressedPhenolic',(.090,.039,.024),.21,.41,'checkering')
steel=finish('SatinNickel',(.36,.43,.44),.76,.75,'metal')
amber=finish('Amber',(.98,.26,.024),.30,.76,'lamp')

def collection(name):
    coll=bpy.data.collections.new(name);scene.collection.children.link(coll);return coll
gun=collection('Meridian 64');ammo=collection('Aurora carton');rounds=collection('Aurora pellet');case=collection('Spent case');flash=collection('Corona flash')
target=gun
def part(name,mat,bone=None):
    ob=bpy.context.object;ob.name=name
    for coll in list(ob.users_collection):coll.objects.unlink(ob)
    target.objects.link(ob);ob.data.materials.append(mat)
    if bone:ob['joint']=bone
    return ob
def block(name,pos,size,mat,r=.28,tilt=0,bone=None):
    bpy.ops.mesh.primitive_cube_add(size=1,location=pos);o=part(name,mat,bone);o.dimensions=size
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);o.rotation_euler.x=tilt
    b=o.modifiers.new('Die casting fillet','BEVEL');b.width=min(r,min(size)*.44);b.segments=4
    o.modifiers.new('Machined normals','WEIGHTED_NORMAL');return o
def rod(name,p1,p2,rad,mat,bone=None,sides=32):
    a,b=Vector(p1),Vector(p2);bpy.ops.mesh.primitive_cylinder_add(vertices=sides,radius=rad,depth=(b-a).length,location=(a+b)/2)
    ob=part(name,mat,bone);ob.rotation_euler=(b-a).to_track_quat('Z','Y').to_euler()
    return ob
def label(name,string,pos,size,mat):
    bpy.ops.object.text_add(location=pos)
    o=bpy.context.object;o.data.body=string;o.data.size=size;o.data.extrude=.014
    o.rotation_euler=(math.pi/2,0,-math.pi/2);bpy.ops.object.convert(target='MESH');part(name,mat)
    bpy.ops.object.mode_set(mode='EDIT');bpy.ops.mesh.select_all(action='SELECT');bpy.ops.uv.smart_project();bpy.ops.object.mode_set(mode='OBJECT')

from instrument_mesh import build as build_instrument
violet=finish('OpticalQuartz',(.19,.035,.43),.67,.88,'lamp')
shell=build_instrument(gun,dict(aqua=aqua,cream=cream,steel=steel,dark=dark,amber=amber,index=dark,checkered=checkered,lens=violet))
paint_shell(shell,here,data,ns)
index_face=gauge_material(here,data,ns)
from finish_workshop import paint_component
for obj in gun.objects:
    if obj.get('dial_side'):
        obj.data.materials[0]=index_face
        dial_uv(obj,obj['dial_side'])
    if obj.get('palm_side'):
        side=obj['palm_side']
        stations=[(-6.83,-2.82,1.86),(-5.65,-2.65,1.72),(-3.75,-1.98,1.60),(-2.05,-1.28,1.46),(-.98,-.92,1.38),(-.35,-1.28,1.77)]
        for loop in obj.data.loops:
            x,y,z=obj.data.vertices[loop.vertex_index].co
            center=np.interp(z,[r[0] for r in stations],[r[1] for r in stations])
            width=np.interp(z,[r[0] for r in stations],[r[2] for r in stations])
            obj.data.uv_layers.active.data[loop.index].uv=(.5+side*(y-center)/(1.77*width),(z+6.84)/6.50)
palms=[obj for obj in gun.objects if obj.get('palm_side')]
paint_component(palms[0],here,data,ns,'Phenolic')
palms[1].data.materials[0]=palms[0].active_material
paint_component(gun.objects['Knurled focusing collar'],here,data,ns,'Nickel')
target=ammo
block('Box of Aurora rounds',(0,0,0),(7.7,4.1,2.8),cream,.18)
block('Carton sleeve',(0,.52,0),(7.79,1.97,2.87),aqua,.15)
label('Lot marking','A64',(-3.87,1.43,-.40),1.18,dark)
target=rounds
rod('Projectile',(0,-.8,0),(0,.75,0),.24,steel)
target=case
rod('Spent shell',(0,-.57,0),(0,.58,0),.30,cream)
corona.build(flash,data,ns)

def children(node,items):
    node.num_children=len(items);node.reset_field('children');node.children[:]=items
def branch(doc,name,pos=(0,0,0)):
    n=type(doc.roots[0])(doc);n.name=name;n.scale=1;n.rotation.set_identity()
    n.translation.x,n.translation.y,n.translation.z=pos
    return n
def batch_weapon(source):
    """Keep authoring parts separate in Blender, join only compatible game surfaces."""
    import bmesh
    baked=collection('Runtime batches')
    graph=bpy.context.evaluated_depsgraph_get()
    buckets={}
    for obj in source.objects:
        key=(obj.get('joint',''),obj.active_material)
        buckets.setdefault(key,[]).append(obj)
    for (joint,mat),objects in buckets.items():
        merged=bmesh.new()
        for obj in objects:
            ev=obj.evaluated_get(graph);mesh=ev.to_mesh()
            try:
                mesh.transform(ev.matrix_world)
                merged.from_mesh(mesh)
            finally:ev.to_mesh_clear()
        mesh=bpy.data.meshes.new(mat.name);merged.to_mesh(mesh);merged.free()
        ob=bpy.data.objects.new((joint or 'Body')+' '+mat.name,mesh);baked.objects.link(ob)
        mesh.materials.append(mat)
        ob['source_game_material']=mat.fo4_weapon_bgsm
        if joint:ob['joint']=joint
    bpy.context.view_layer.update()
    return baked
def export(coll,name,physics=False):
    from nifgen.formats.nif import classes
    dest=meshdir/(name+'.nif')
    runtime=batch_weapon(coll) if coll==gun else coll
    bounds,_=publish.build_art(bpy.context,runtime,dest,here/'build')
    if physics:
        raw=lib.NifFile(str(dest))
        import struct
        x,y,z,X,Y,Z=struct.unpack('<6h',bounds)
        verts=[(i/units,j/units,k/units) for k in (z,Z) for j in (y,Y) for i in (x,X)]
        faces=[[0,2,3,1],[4,5,7,6],[0,1,5,4],[2,6,7,3],[0,4,6,2],[1,3,7,5]]
        payload=pack.pack_convex_polytope(verts,faces,physics=unpack.PhysicsProps(is_dynamic=True,collision_filter_info=5))
        co=raw.rootNode.add_collision(None,flags=0,collision_type=lib.PynBufferTypes.bhkNPCollisionObjectBufType,body_id=0)
        lib.bhkPhysicsSystem.New(raw,data=payload,parent=co)
        lib.BSXFlags.New(raw,flags=202 if coll==gun else 2,parent=raw.rootNode);raw.save()
    doc=codec.from_stream(io.BytesIO(dest.read_bytes()));root=doc.roots[0]
    root.name='WEAPON' if coll==gun else name
    parts=list(root.children);main=[];joint={}
    for o,shape in zip(sorted(runtime.objects,key=lambda o:o.name),parts,strict=True):
        shape.name=o.name;k=o.get('joint')
        if coll==gun:
            # The evaluated mesh can expose the pre-bake material RNA after Cycles
            # restores its isolated scene. Bind the authored slot on the saved NIF.
            shape.shader_property.name=str(PureWindowsPath('materials',o['source_game_material']))
        if coll==flash:corona.additive(doc,shape)
        if k:joint.setdefault(k,[]).append(shape)
        else:main.append(shape)
    if coll==gun:
        prn=classes.NiStringExtraData(doc);prn.name='Prn';prn.string_data='WEAPON';root.add_extra_data(prn)
        for k,shapes in joint.items():
            n=branch(doc,k);children(n,shapes);main.append(n)
        main.append(branch(doc,'ProjectileNode',(0,14.6,2)))
    children(root,main)
    buf=io.BytesIO();codec.to_stream(doc,buf);dest.write_bytes(buf.getvalue())
    checked=codec.from_stream(io.BytesIO(dest.read_bytes()))
    if coll==gun:
        by_name={shape.name:shape.shader_property.name for shape in checked.blocks if type(shape).__name__=='BSTriShape'}
        for obj in runtime.objects:
            expected=str(PureWindowsPath('materials',obj['source_game_material']))
            assert by_name[obj.name]==expected,(obj.name,by_name[obj.name],expected)
        assert {'Casting.bgsm','Nickel.bgsm','Phenolic.bgsm'} <= {PureWindowsPath(name).name for name in by_name.values()}
        assert all((here/'build/Data'/name).is_file() and str(PureWindowsPath(name))==name for name in by_name.values())

    if runtime!=coll:
        for ob in list(runtime.objects):
            mesh=ob.data;bpy.data.objects.remove(ob,do_unlink=True);bpy.data.meshes.remove(mesh)
        bpy.data.collections.remove(runtime)
for coll,name in [(gun,'Meridian64'),(ammo,'AuroraCarton'),(rounds,'AuroraRound'),(case,'AuroraCase'),(flash,'Corona')]:
    export(coll,name,coll in (gun,ammo))
    if coll!=gun:coll.hide_viewport=coll.hide_render=True
bpy.ops.object.select_all(action='DESELECT')
bpy.ops.wm.save_as_mainfile(filepath=str(here/'Meridian64.blend'))
