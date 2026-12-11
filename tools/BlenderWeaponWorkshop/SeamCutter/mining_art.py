"""Build the cutter's bounded FX rig and three collidable mineral samples in Blender."""
import io
import math
from pathlib import Path
import sys
import numpy as np
from fo4_effect_workshop import native
from texture_workshop import fo4_export

here = Path(__file__).resolve().parent
game = here.parents[2]
sys.path.insert(0, str(game / 'Tools/FalloutAnimationPipeline'))
from ba2_assets import read_asset
codec = native.dependencies(game)
out = here / 'build/Data'
meshes = out / 'Meshes/Weapons/M7SeamCutter'
archive = game / 'Data/Fallout4 - Meshes.ba2'
material_dir = r'Textures\Weapons\M7SeamCutter' 
def asset(name):
    return codec.from_stream(io.BytesIO(read_asset(archive, 'meshes/'+name+'.nif')))
def write(model, target):
    for block in model.roots[0].tree():
        block._context=model
    stream = io.BytesIO()
    codec.to_stream(model,stream)
    target.write_bytes(stream.getvalue())
    codec.from_stream(io.BytesIO(stream.getvalue()))
def node_children(node, children):
    node.num_children = len(children)
    node.reset_field('children')
    node.children[:] = children
def geom(name, verts, faces, refract=False, color=(1,.38,.06), flame=False):
    model=asset('effects/moltenironplane01' if refract else 'effects/laserbeamloopred')
    shape=next(b for b in model.blocks if type(b).__name__=='BSTriShape' and (not refract or 'refraction' in str(b.name)))
    shape.name=name
    size=(shape.data_size-int(shape.num_triangles)*6)//int(shape.num_vertices)
    shape.num_vertices=len(verts)
    shape.num_triangles=len(faces)
    shape.data_size=len(verts)*size+len(faces)*6
    shape.reset_field('vertex_data')
    shape.reset_field('triangles')
    for v,(x,y,z,u,t) in zip(shape.vertex_data,verts):
        v.vertex.x,v.vertex.y,v.vertex.z=x,y,z
        v.uv.u,v.uv.v=u,t
        v.vertex_colors.r=v.vertex_colors.g=v.vertex_colors.b=v.vertex_colors.a=255
        v.normal.x,v.normal.y,v.normal.z=0,0,1
        v.tangent.x,v.tangent.y,v.tangent.z=1,0,0
    for tri,(a,b,c) in zip(shape.triangles,faces):
        tri.v_1,tri.v_2,tri.v_3=a,b,c
    shape.translation.x=shape.translation.y=shape.translation.z=0
    shape.scale=1
    shape.rotation.set_identity()
    shape.bounding_sphere.center.x=shape.bounding_sphere.center.y=shape.bounding_sphere.center.z=0
    shape.bounding_sphere.radius=max(math.sqrt(x*x+y*y+z*z) for x,y,z,*_ in verts)+1
    shader=shape.shader_property
    if refract:
        shader.refraction_strength=.065
    else:
        shader.controller=None
        shader.source_texture=material_dir+('\\Tongues_d.dds' if flame else '\\CuttingArc_d.dds')
        shader.base_color.r,shader.base_color.g,shader.base_color.b=color
        shader.base_color.a=1
        shader.base_color_scale=1.15 if flame else 2.2
    return shape
def shell(name,length,radius,refract=False):
    verts=[]; faces=[]; sides=9; rings=24
    for j in range(rings+1):
        t=j/rings
        for i in range(sides+1):
            a=2*math.pi*i/sides
            r=radius*(.37+.63*math.sin(math.pi*t)**.40)*(1+.18*math.sin(5*a+24*t))
            verts.append((r*math.cos(a),length*t,r*math.sin(a),i/sides,t*(1.4 if length<100 else 4)))
        if j:
            for i in range(sides):
                k=(j-1)*(sides+1)+i
                faces.extend([(k,k+sides+1,k+1),(k+1,k+sides+1,k+sides+2)])
    return geom(name,verts,faces,refract,flame=not refract)
def lozenge(name, dims, color):
    x,y,z=dims
    points=[(-x,0,0),(x,0,0),(0,-y,0),(0,y,0),(0,0,z),(0,0,-z)]
    ring=[0,2,1,3]
    faces=[tri for i in range(4) for tri in ((4,ring[i],ring[(i+1)%4]),(5,ring[(i+1)%4],ring[i]))]
    return geom(name,[(a,b,c,.5+.28*a/x,.5) for a,b,c in points],faces,color=color)
def branch(model,name):
    n=type(asset('effects/laserbeamloopred').roots[0])(model)
    n.name=name;n.flags=14;n.scale=1;n.rotation.set_identity()
    return n

# Tileable tongues with narrow yellow ridges and gaps revealing the incandescent core.
v,u=np.mgrid[0:256,0:128]/np.array([256,128])[:,None,None]
phase=2*np.pi*(3*u+v+.18*np.sin(2*np.pi*(v-u))+.10*np.sin(2*np.pi*(3*v+u)))
hot=(.5+.5*np.cos(phase+.85*np.sin(2*np.pi*(5*v+u))))**5*(.5+.5*np.sin(2*np.pi*(v+u)))**.6
rgba=np.stack((np.ones_like(hot),.23+.72*hot,.04+.24*hot,.72*hot),axis=-1).astype('float32')
fo4_export.write_maps(out/'Textures/Weapons/M7SeamCutter','Tongues',{'diffuse':rgba})
stream=codec.from_stream(io.BytesIO((meshes/'Stream.nif').read_bytes()))
core=stream.roots[0]
if str(core.name)!='M7OpticalStream':raise ValueError('Run art.py first to regenerate the plain optical stream')
root=branch(stream,'M7EffectRig')
# The vanilla outer billboard swivels towards the eye during oblique cuts.
# Fit the incandescent core and outer flows to one common longitudinal axis.
tip=next(n for n in core.children if str(n.name)=='BeamEnd')
def coreTube(name,radius,color):
    vs=[];fs=[]
    for y in (0,512):
        for i in range(10):
            a=2*math.pi*i/9
            vs.append((radius*math.cos(a),y,radius*math.sin(a),.5,.5))
    for i in range(9):fs.extend(((i,i+10,i+1),(i+1,i+10,i+11)))
    shape=geom(name,vs,fs,color=color)
    return shape
node_children(core,[tip,coreTube('M7IncandescentCore',.75,(1,.9,.65))])
core.scale=.0001
nodes=[core,shell('M7FireSleeve',512,3.8),shell('M7BeamHaze',512,7,True)]
for i in range(20):nodes.append(lozenge('M7Spatter'+str(i),(.46,1.6,.6),(1,.57,.11)))
for i in range(16):nodes.append(lozenge('M7Kerf'+str(i),(1.6,3,.40),(1,.29,.035)))
def stone_shader():
    stone=asset('landscape/rocks/rockboulder01')
    return next(b for b in stone.blocks if type(b).__name__=='BSLightingShaderProperty')
for n in nodes:n.scale=.0001
node_children(root,nodes)
stream.roots=[root]
write(stream,meshes/'Stream.nif')

weapon=codec.from_stream(io.BytesIO((meshes/'Cutter.nif').read_bytes()))
wroot=weapon.roots[0]
muzzle=next(n for n in wroot.children if str(n.name)=='M7Muzzle')
unit=muzzle.translation.y/.326
for i,y in enumerate((.066,.116)):
    socket=branch(weapon,'M7RightOutlet'+str(i))
    socket.translation.x,socket.translation.y,socket.translation.z= .098*unit,(y+.0092)*unit,.0161*unit
    plume=shell('M7VentHaze'+str(i),24,3.8,True)
    # Point each outlet outboard and slightly up.
    for v in plume.vertex_data:
        x,y0,z=v.vertex.x,v.vertex.y,v.vertex.z
        v.vertex.x,v.vertex.y,v.vertex.z=.95*y0-.30*x,.30*y0+.95*x,z+.18*y0
    plume.scale=.0001
    node_children(socket,[plume])
    node_children(wroot,[*wroot.children,socket])
write(weapon,meshes/'Cutter.nif')

# Clip the original surface into four irregular, closed ore-bearing plates. The
# unmodified boulder beneath them owns the collision and is the exhausted rock.
def seam_coordinate(pt):
    x,y,z=pt
    return x+.18*y+.12*z+3*math.sin(y/14)

def clip(poly, slot, limit, sign):
    result=[]
    for a,b in zip(poly,poly[1:]+poly[:1]):
        da,db=sign*(a[slot]-limit),sign*(b[slot]-limit)
        if da>=0:result.append(a)
        if (da>0 and db<0) or (da<0 and db>0):
            result.append(a+(b-a)*da/(da-db))
    return result

def push(pt,normal):
    # The veins sit over solid rock and continue round its shoulder.
    thickness=6.8+1.6*math.sin(pt[0]*.15+pt[1]*.09)+1.2*math.cos(pt[2]*.21)
    return pt+normal*thickness

def mineral_shape(name,triangles,shader):
    vertices=[];faces=[];normals=[]
    for poly in triangles:
        base=len(vertices)
        for pos,uv,n in poly:
            vertices.append((*pos,*uv));normals.append(n)
        faces.extend((base,base+i,base+i+1) for i in range(1,len(poly)-1))
    shape=geom(name,vertices,faces)
    shape.shader_property=shader;shape.alpha_property=None
    for v,n in zip(shape.vertex_data,normals):
        v.normal.x,v.normal.y,v.normal.z=np.clip(n,-1,1)
    return shape

for kind in ('Copper','Lead','Aluminum'):
    rock=asset('landscape/rocks/rockboulder01')
    surface=next(b for b in rock.blocks if type(b).__name__=='BSMeshLODTriShape')
    def metal_shader():
        if kind=='Copper':
            donor=codec.from_stream(io.BytesIO((meshes/'Cutter.nif').read_bytes()))
            return next(b for b in donor.blocks if type(b).__name__=='BSLightingShaderProperty' and 'OxideCopper' in str(b.name))
        donor=asset('props/component/component_lead')
        return next(b for b in donor.blocks if type(b).__name__=='BSLightingShaderProperty')
    src=[]
    for v in surface.vertex_data:
        pt=np.array((v.vertex.x,v.vertex.y,v.vertex.z))
        n=np.array((v.normal.x,v.normal.y,v.normal.z))
        n/=max(np.linalg.norm(n),1e-8)
        x,y,z=pt
        src.append(np.r_[pt,push(pt,n),n,[v.uv.u,v.uv.v],seam_coordinate(pt),
                             x+.48*z+.16*y+5*math.sin(y/16)])
    children=list(rock.roots[0].children)
    for section,(lo,hi) in enumerate(zip((-250,-5,24,53),(-5,24,53,250))):
        crust=[];veins=[]
        for tri in surface.triangles:
            poly=[src[i] for i in (tri.v_1,tri.v_2,tri.v_3)]
            poly=clip(clip(poly,11,lo+.40,1),11,hi-.40,-1)
            if len(poly)<3:continue
            crust.append([(v[3:6],v[9:11],v[6:9]) for v in poly])
            for a,b in zip(poly,poly[1:]+poly[:1]):
                if any(abs(a[11]-edge)<.001 and abs(b[11]-edge)<.001 for edge in (lo+.40,hi-.40)):
                    n=np.cross(b[3:6]-a[3:6],a[:3]-a[3:6]);n/=max(np.linalg.norm(n),1e-8)
                    crust.append([(b[3:6],b[9:11],-n),(a[3:6],a[9:11],-n),
                                  (a[:3],a[9:11]+[0,.12],-n),(b[:3],b[9:11]+[0,.12],-n)])
            for vein in (-25,-9,17,43,67,81):
                band=clip(clip(poly,12,vein-1.6,1),12,vein+1.6,-1)
                if len(band)>=3:veins.append([(v[3:6]+v[6:9]*.35,v[9:11],v[6:9]) for v in band])
        plate=branch(rock,'M7OrePlate'+str(section))
        node_children(plate,[mineral_shape('Fractured host '+str(section),crust,stone_shader()),
                             mineral_shape(kind+' veins '+str(section),veins,metal_shader())])
        children.append(plate)
    node_children(rock.roots[0],children)
    write(rock,meshes/(kind+'Deposit.nif'))

# Render the same convex hull Havok simulates. Each cut creates one collectible.
from io_scene_nifly.pyn import bhk_autounpack, nifconstants
import struct
units=nifconstants.HAVOC_SCALE_FACTOR*nifconstants.game_collision_sf['FO4']
for kind in ('Copper','Lead','Aluminum'):
    # Use a shipped convex clutter hull, including its native face topology,
    # mass properties and sleeping thresholds. Its low, irregular profile fits split ore.
    chunk=asset('landscape/plants/ingredients/mutfruit')
    physics=next(b for b in chunk.blocks if type(b).__name__=='bhkPhysicsSystem')
    source=physics.binary_data;shape,=bhk_autounpack.parse_bytes(source)
    assert shape.shape_type=='polytope' and shape.physics.is_dynamic and shape.physics.collision_filter_info==4
    assert np.allclose(shape.transform.position,0) and np.allclose(shape.transform.rotation,np.identity(3))
    pts=[np.array(p)*units for p in shape.verts]
    faces=shape.faces
    stone=[];veins=[]
    for face in faces:
        poly=[pts[k] for k in face]
        n=np.cross(poly[1]-poly[0],poly[2]-poly[0]);n/=np.linalg.norm(n)
        stone.append([(v,[v[0]*.026+.45,v[2]*.038+.35],n) for v in poly])
        stripe=[np.r_[v,v[0]+.22*v[1]-.30*v[2]] for v in poly]
        for center in (-3.5,2.1,6.5):
            band=clip(clip(stripe,3,center-.63,1),3,center+.63,-1)
            if len(band)>=3:veins.append([(v[:3]+n*.06,[v[0]*.04+.5,v[2]*.05+.5],n) for v in band])
    # Retain all native arrays, fixups, face tables and inertia. Change only the
    # elastic contact flag and its material coefficient; both are FO4 CInfo fields.
    unpack=bhk_autounpack
    headers=unpack.parse_section_headers(source);header=headers['__data__']
    fix=unpack.parse_local_fixups(source,header)
    objects=unpack.parse_virtual_fixups(source,header,headers['__classnames__'].abs_start)
    psd,= [pos for pos,cls in objects if cls=='hknpPhysicsSystemData']
    raw=bytearray(source)
    flags_at=header.abs_start+fix[psd+0x40]+0x18
    flags,=struct.unpack_from('<I',raw,flags_at)
    struct.pack_into('<I',raw,flags_at,flags|0x100000)
    material_at=header.abs_start+fix[psd+0x10]
    struct.pack_into('<H',raw,material_at+0x16,unpack.trunc_f16_encode(.54))
    physics.binary_data=bytes(raw)
    root=chunk.roots[0];root.name='M7'+kind+'Chunk'
    node_children(root,[mineral_shape('Fractured stone',stone,stone_shader()),mineral_shape(kind+' ore',veins,metal_shader())])
    write(chunk,meshes/(kind+'Chunk.nif'))

