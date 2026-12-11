"""Build the smelter furniture and local-space FX with the Fallout Effect Workshop."""
import io
import math
from pathlib import Path
import sys

from fo4_effect_workshop import native

here = Path(__file__).resolve().parent
game = here.parents[2]
sys.path.insert(0, str(game / 'Tools/FalloutAnimationPipeline'))
from ba2_assets import read_asset
codec = native.dependencies(game)
from nifgen.formats.nif import classes as N

out = here / 'build/Data/Meshes/Weapons/M7SeamCutter'
archive = game / 'Data/Fallout4 - Meshes.ba2'
pot = 'setdressing/industrial/foundrysmeltingpot02'
molten = 'effects/moltenironplane01'
center = (20, 54, 84.8)
receiver = (20, 31, 67.2)


def asset(name):
    return codec.from_stream(io.BytesIO(read_asset(archive, 'meshes/' + name + '.nif')))


def children(node, parts):
    node.num_children = len(parts)
    node.reset_field('children')
    node.children[:] = parts


def node(doc, name, parts, xyz=(0, 0, 0), scale=1):
    root = N.NiNode(doc)
    root.name, root.flags, root.scale = name, 14, scale
    root.rotation.set_identity()
    root.translation.x, root.translation.y, root.translation.z = xyz
    children(root, parts)
    return root


def write(doc, name):
    buf = io.BytesIO()
    for block in doc.roots[0].tree():
        block._context = doc
    codec.to_stream(doc, buf)
    data = buf.getvalue()
    codec.from_stream(io.BytesIO(data))
    (out / (name + '.nif')).write_bytes(data)


stove = asset('furniture/workstations/workbenchcookingstove/workbenchcookingstove')
root = stove.roots[0]
hardware = []
for name, pos, scale in [('Crucible', (20,54,57), .20), ('Casting cup', (20,31,57), .074)]:
    shapes = [s for s in asset(pot).roots[0].children if s and s.name.startswith('FoundrySmeltingPot')]
    hardware.append(node(stove, name, shapes, pos, scale))
def stretch_x_y(parts, x_scale, y_scale):
    for shape in parts:
        for v in shape.vertex_data:
            v.vertex.x *= x_scale
            v.vertex.y *= y_scale
        shape.bounding_sphere.radius *= max(x_scale,y_scale)

# The FO4 component bars are 26 x 7 units. Widen the receiving mold across the stove.
stretch_x_y(hardware[1].children,4.0,1.55)
cast=node(stove,'M7CastSocket',[],(20,31,66.6))
table=node(stove,'M7CollectionTableSocket',[],(-38,45,0))
slots=[node(stove,'M7CollectionSocket'+str(i),[],(-38,y,61)) for i,y in enumerate((39,51))]
for socket in [cast,*slots]:
    socket.rotation.m_11=socket.rotation.m_22=0
    socket.rotation.m_12=1
    socket.rotation.m_21=-1
children(root, [*root.children, *hardware, node(stove, 'M7ChargeSocket', [], center),cast,table,*slots])
write(stove, 'SmelterStove')

def build_bronze():
    import numpy as np
    from texture_workshop import fo4_export, fo4_material

    # Project the die mark in billet coordinates so it stays centered across UV seams.
    n=512
    row,col=np.indices((n,n))
    u=(col+.5)/n
    v=(row+.5)/n
    grain=np.random.default_rng(882).normal(0,1,(n,n))
    brush=.035*np.sin(row*1.81)+.024*grain
    def line(x1,y1,x2,y2):
        x,y=(u-x1)*3,v-y1
        dx,dy=(x2-x1)*3,y2-y1
        along=np.clip((x*dx+y*dy)/(dx*dx+dy*dy),0,1)
        return np.hypot(x-along*dx,y-along*dy)
    strokes=[(.40,.66,.445,.34),(.445,.34,.49,.66),(.416,.55,.473,.55),
             (.525,.66,.525,.34),(.525,.34,.578,.34),(.578,.34,.594,.42),
             (.594,.42,.578,.495),(.578,.495,.525,.495),(.578,.495,.60,.57),
             (.60,.57,.578,.66),(.578,.66,.525,.66)]
    distance=np.minimum.reduce([line(*s) for s in strokes])
    stamp=np.clip((.019-distance)*180,0,1)
    bands=np.exp(-((u-.22-.024*(v-.5))/.009)**2)+np.exp(-((u-.252-.024*(v-.5))/.009)**2)
    relief=.025*grain-.65*stamp-.32*bands
    dy,dx=np.gradient(relief)
    normals=np.stack((-dx*2,-dy*2,np.ones_like(dx)),axis=-1)
    normals/=np.linalg.norm(normals,axis=-1,keepdims=True)
    def rgba(rgb):
        layer=np.ones((n,n,4),np.float32)
        layer[:,:,:3]=np.clip(rgb,0,1)
        return layer
    mottling=(np.sin(73*u+5*np.sin(19*v))+np.sin(35*v+8*u)+np.sin(93*v-22*u))/3
    dark_ends=np.clip((np.abs(u-.5)-.31)*4,0,.65)
    color=np.array([.78,.53,.215])*(1+brush+.10*mottling-.72*stamp-.4*bands-.38*dark_ends)[:,:,None]
    spec=rgba(0)
    spec[:,:,0]=.76-.25*stamp
    spec[:,:,1]=.63+.06*np.sin(row*1.81)-.26*stamp
    name='AluminumBronze'
    namespace='Weapons/M7SeamCutter'
    data=here/'build/Data'
    maps=fo4_export.write_maps(data/'Textures'/namespace,name,dict(
        diffuse=rgba(color),normal=rgba(.5+.5*normals),smoothspec=spec))
    paths={k:namespace+'/'+Path(path).name for k,path in maps.items()}
    (data/'Materials'/namespace/(name+'.bgsm')).write_bytes(fo4_material.encode(paths))
    billet=asset('props/component/component_lead')
    shape=next(b for b in billet.blocks if hasattr(b,'vertex_data'))
    shape.shader_property.name=r'Materials\Weapons\M7SeamCutter\AluminumBronze.bgsm'
    for vert in shape.vertex_data:
        vert.uv.u=.5-vert.vertex.y/28
        vert.uv.v=.08+.84*vert.vertex.z/4.4
    write(billet,name)

    # Only the finished ingot has collision. These two feed bars melt together.
    feed=asset('setdressing/quest/ms07/copperbar01')
    parts=[]
    for offset,source in [(-2.6,feed),(2.6,asset('props/component/component_lead'))]:
        parts.append(node(feed,'Copper feed' if offset<0 else 'Aluminum feed',
                          list(source.roots[0].children),(offset,0,0),.64))
    feed.roots=[node(feed,'Copper and aluminum charge',parts)]
    write(feed,'SmeltAluminumBronze')

build_bronze()

# Center each temporary mesh on the furniture origin. The cue then works at any bench heading.
for metal in ('Copper', 'Lead', 'Aluminum'):
    chunk = codec.from_stream(io.BytesIO((out / (metal+'Chunk.nif')).read_bytes()))
    parts = list(chunk.roots[0].children)
    charge = node(chunk, metal+' charge', parts)
    chunk.roots = [node(chunk, 'Charge FX', [charge])]
    write(chunk, 'Smelt'+metal)

heat = asset(molten)
surface = node(heat, 'Molten bath', list(heat.roots[0].children), center, .195)
for part in surface.children:
    if part.name=='refraction001':
        part.scale=1.65
        part.translation.z=52
children(heat.roots[0], [surface])
write(heat, 'SmeltHeat')

_, source = native.load(game, 'SPARKS')
opts = {p.name:dict(speed=.78, size=1.35, life=1.65, brightness=1.25, rate=.65,
                    tint=(1,.72,.35), box=(4,4,2)) for p in native.layers(source)}
raw, _ = native.compile_effect(game, 'SPARKS', opts, scale=.63)
(out/'SmeltSparks.nif').write_bytes(raw)

# A short arcing runner falls from the crucible lip into the receiving cup.
pour = asset(molten)
prototype = next(b for b in pour.blocks if getattr(b,'name','')=='MoltenIronPlane01:0')
stream = prototype
lengths = 12
sides = 10
stride = (stream.data_size - 6*stream.num_triangles)//stream.num_vertices
stream.num_vertices = (lengths+1)*(sides+1)
stream.num_triangles = lengths*sides*2
stream.data_size = stride*stream.num_vertices + 6*stream.num_triangles
stream.reset_field('vertex_data')
stream.reset_field('triangles')
stream.scale = 1
stream.translation.x = stream.translation.y = stream.translation.z = 0
stream.rotation.set_identity()
for j in range(lengths+1):
    t = j/lengths
    for i in range(sides+1):
        angle = 2*math.pi*i/sides
        v = stream.vertex_data[j*(sides+1)+i]
        radius = 1.65-.58*t+.18*math.sin(9*t)
        v.vertex.x = radius*math.cos(angle)
        v.vertex.y = -13*t
        v.vertex.z = -18.2*t*t+radius*math.sin(angle)
        v.uv.u, v.uv.v = i/sides, t*2
        v.vertex_colors.r = v.vertex_colors.g = v.vertex_colors.b = v.vertex_colors.a = 255
        v.normal.x, v.normal.y, v.normal.z = math.cos(angle),0,math.sin(angle)
        if i<sides and j<lengths:
            k = j*(sides+1)+i
            for tri,ids in zip(stream.triangles[(j*sides+i)*2:(j*sides+i)*2+2],
                               [(k,k+1,k+sides+1),(k+1,k+sides+2,k+sides+1)]):
                tri.v_1,tri.v_2,tri.v_3 = ids
stream.bounding_sphere.center.x,stream.bounding_sphere.center.y,stream.bounding_sphere.center.z = 0,-6,-7
stream.bounding_sphere.radius = 18
runner = node(pour, 'Molten runner', [stream], (20,44,85.4))
pool_parts = [s for s in asset(molten).roots[0].children if s.name!='refraction001']
stretch_x_y(pool_parts,4.0,1.55)
pool = node(pour, 'Casting cup surface', pool_parts, receiver, .074)
children(pour.roots[0], [runner,pool])
write(pour, 'SmeltPour')
