"""Author Aurora's procedural beam, molten pool and surface textures in the FO4 runtime format."""
from pathlib import Path
import io
import sys
import math
import numpy as np
from fo4_effect_workshop import native
from texture_workshop import map_tools

here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
from ba2_assets import read_asset
codec=native.dependencies(game)
from nifgen.formats.nif import classes
stage=here/'build/Data'
meshdir=stage/'Meshes/Weapons/Meridian64'
texdir=stage/'Textures/Weapons/Meridian64'

def publish_tex(name,r,g,b,a,normal=False):
    rgb=np.broadcast_arrays(r,g,b,a)
    image=np.clip(np.stack(rgb,-1),0,1).astype('f')
    png=texdir/'Sources'/(name+'.png')
    map_tools.save_png(image,png,not normal)
    map_tools.dds(png,texdir,'BC5_UNORM' if normal else 'BC7_UNORM_SRGB')

n=512
y,x=(np.indices((n,n))+.5)/n
dx,dy=2*x-1,2*y-1
angle=np.arctan2(dy,dx)
radius=np.hypot(dx,dy)
grain=np.sin(5*angle+.8*np.sin(7*angle))*.045+.033*np.cos(11*angle)
r=radius*(1+grain)
rim=np.exp(-((r-.56)/.069)**2)
weld=.5+.5*np.cos(15*angle+6*r+1.6*np.sin(3*angle))
cracks=np.maximum(0,(weld-.84)/.16)**2*np.exp(-((r-.53)/.22)**2)
pool=np.exp(-(r/.40)**3)
hot=np.maximum(.77*rim,cracks)+pool*(.94+.06*np.sin(36*r+3*angle))
publish_tex('MoltenPool',.94+.06*hot,.045+.75*hot**2,.012+.32*hot**4,np.clip(hot*1.6,0,1))
publish_tex('VitrifiedScar',.049+.15*rim,.031+.077*rim,.032+.077*rim,np.clip((.91-r)*4,0,.91))
# Tiling warm fissures for the hit actor. They follow the surface through its animation.
seeds=np.random.default_rng(1964).random((28,2))
wx=x+.028*np.sin(2*np.pi*(y*2+x))+.012*np.sin(2*np.pi*(x*6-y*3))
wy=y+.025*np.sin(2*np.pi*(x*2-y))+.008*np.sin(2*np.pi*(x*7+y*5))
dists=np.stack([np.hypot((wx-a+.5)%1-.5,(wy-b+.5)%1-.5) for a,b in seeds])
d1,d2=np.partition(dists,1,axis=0)[:2]
vein=np.exp(-((d2-d1)/(.0045+.0018*np.sin(12*np.pi*x)))**2)
islands=.5+.5*np.sin(2*np.pi*(x*3+y*2)+np.sin(y*4*np.pi))
publish_tex('FusionVeins',.94,.27+.61*vein,.025+.20*vein,vein*(.12+.88*islands)**1.4)
# Procedural lightning samples the profile across its width and tiles along the bolt.
core=np.exp(-((y-.5)/.105)**2)
publish_tex('AuroraPulse',.51+.45*core,.037+.78*core,1,np.exp(-((y-.5)/.245)**2)*(.89+.11*np.cos(2*np.pi*x)))

def save(doc,name):
    buf=io.BytesIO();codec.to_stream(doc,buf)
    dest=meshdir/(name+'.nif');dest.write_bytes(buf.getvalue())
    return codec.from_stream(io.BytesIO(dest.read_bytes()))
def trim(obj,field,count,items):
    setattr(obj,count,len(items));obj.reset_field(field);getattr(obj,field)[:]=items
# Beam projectiles use a 512-unit local endpoint. The game positions the beam
# against a collision hit. Build its billboard ribbon and optical profile here.
beam=codec.from_stream(io.BytesIO(read_asset(game/'Data/Fallout4 - Meshes.ba2','meshes/effects/laserbeamloopred.nif')))
root=beam.roots[0];root.name='AuroraPulse'
anchor,billboard=root.children
assert anchor.name=='BeamEnd' and anchor.translation.y==512
billboard.name='Aurora ribbon'
shape=billboard.children[0]
trim(billboard,'children','num_children',[shape])
shape.name='Violet core and sheath';shape.controller=None
stride=(shape.data_size-int(shape.num_triangles)*6)//int(shape.num_vertices)
rows=[(0,1.35),(.8,1.35),(8,1.55),(128,1.65),(384,1.6),(510,1.5),(512,.76)]
shape.num_vertices=2*len(rows);shape.num_triangles=2*(len(rows)-1)
shape.data_size=stride*shape.num_vertices+6*shape.num_triangles
shape.reset_field('vertex_data');shape.reset_field('triangles')
for i,(y,radius) in enumerate(rows):
    for j in (0,1):
        vert=shape.vertex_data[2*i+j]
        vert.vertex.x=(2*j-1)*radius;vert.vertex.y=y;vert.vertex.z=0
        vert.uv.u=y/512;vert.uv.v=j
        vert.vertex_colors.r=vert.vertex_colors.g=vert.vertex_colors.b=vert.vertex_colors.a=255
        vert.normal.z=1;vert.tangent.x=1
    if i:
        lo=2*i-2
        for tri,ids in zip(shape.triangles[lo:lo+2],[(lo,lo+1,lo+2),(lo+1,lo+3,lo+2)]):
            tri.v_1,tri.v_2,tri.v_3=ids
shape.bounding_sphere.center.y=256;shape.bounding_sphere.radius=258
shader=shape.shader_property;shader.name='';shader.controller=None;shader.shader_flags_1=1<<31;shader.shader_flags_2=1<<4
shader.source_texture=r'Textures\Weapons\Meridian64\AuroraPulse.dds';shader.greyscale_texture=''
shader.base_color.r=.78;shader.base_color.g=.41;shader.base_color.b=1;shader.base_color.a=1
shader.base_color_scale=2.3;shader.uv_scale.u=shader.uv_scale.v=1;shader.uv_offset.u=shader.uv_offset.v=0
save(beam,'AuroraPulse')
flash=codec.from_stream(io.BytesIO((meshdir/'Corona.nif').read_bytes()))
for shape in flash.roots[0].children:shape.shader_property.name=''
save(flash,'Corona')
impact=codec.from_stream(io.BytesIO((meshdir/'Corona.nif').read_bytes()))
root=impact.roots[0];root.name='Aurora contact pool'
card=next(b for b in root.children if 'Face' in b.name)
trim(root,'children','num_children',[card])
card.name='Surface melt';card.scale=2.45
for v in card.vertex_data:v.vertex.y,v.vertex.z=-v.vertex.z,v.vertex.y
shader=card.shader_property;shader.source_texture=r'Textures\Weapons\Meridian64\MoltenPool.dds';shader.base_color_scale=2.6
control=classes.BSEffectShaderPropertyFloatController(impact)
control.flags=69;control.frequency=1;control.start_time=0;control.stop_time=2.65
control.controlled_variable=0;control.target=shader;shader.controller=control
interp=classes.NiFloatInterpolator(impact);control.interpolator=interp
data=classes.NiFloatData(impact);interp.data=data;keys=data.data
points=[(0,1),(.1,.94),(.24,1),(.65,.77),(1.3,.52),(2.12,.20),(2.65,0)]
keys.num_keys=len(points);keys.interpolation=1;keys.reset_field('keys')
for key,(t,value) in zip(keys.keys,points):key.time=t;key.value=value
save(impact,'AuroraContact')

sys.path.insert(0,str(here))
import surface_fx
surface_fx.build(game,codec,meshdir,publish_tex,save)
