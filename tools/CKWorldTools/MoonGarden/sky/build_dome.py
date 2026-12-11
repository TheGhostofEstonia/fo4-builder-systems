"""Create the inward facing wrap with the Fallout Effect Workshop NIF writer."""
from pathlib import Path
import math
import io
import sys
here=Path(__file__).resolve().parent
garden=here.parent
game=garden.parents[2]
sys.path.insert(0,str(game/'Tools/BlenderEffectWorkshop'))
from fo4_effect_workshop import native
codec=native.dependencies(game)
from ba2_assets import read_asset
from nifgen.formats.nif import classes
doc=codec.from_stream(io.BytesIO(read_asset(game/'Data/Fallout4 - Meshes.ba2','meshes/effects/laserbeamloopred.nif')))
shape=next(b for b in doc.blocks if type(b).__name__=='BSTriShape')
node=classes.NiNode(doc)
node.name='MoonGarden sky';node.flags=14
doc.roots=[node];node.num_children=1;node.reset_field('children');node.children[0]=shape
shape.name='Night sky';shape.controller=None;shape.alpha_property=None
shape.translation.x=shape.translation.y=shape.translation.z=0;shape.scale=1
shape.rotation.set_identity()
shader=classes.BSEffectShaderProperty(doc);shader.name=''
shader.source_texture=r'Textures\MoonGarden\LunarSilk.dds'
shader.shader_flags_1=1<<31;shader.shader_flags_2=1<<4
shader.base_color.r=shader.base_color.g=shader.base_color.b=shader.base_color.a=1
shader.base_color_scale=.52;shader.texture_clamp_mode=3
shape.shader_property=shader
radius=21000
cols,rows=96,48
stride=(shape.data_size-int(shape.num_triangles)*6)//int(shape.num_vertices)
shape.num_vertices=(cols+1)*(rows+1);shape.num_triangles=2*cols*rows
shape.data_size=stride*shape.num_vertices+shape.num_triangles*6
shape.reset_field('vertex_data');shape.reset_field('triangles')
for j in range(rows+1):
    phi=math.pi*(.5-j/rows)
    for i in range(cols+1):
        lon=2*math.pi*(i/cols-.5)
        v=shape.vertex_data[j*(cols+1)+i]
        x,y,z=math.sin(lon)*math.cos(phi),math.cos(lon)*math.cos(phi),math.sin(phi)
        v.vertex.x,v.vertex.y,v.vertex.z=radius*x,radius*y,radius*z
        v.uv.u,v.uv.v=i/cols,j/rows
        v.vertex_colors.r=v.vertex_colors.g=v.vertex_colors.b=v.vertex_colors.a=255
        v.normal.x,v.normal.y,v.normal.z=-x,-y,-z
        v.tangent.x=math.cos(lon);v.tangent.y=-math.sin(lon)
for j in range(rows):
    for i in range(cols):
        k=j*(cols+1)+i
        for offset,ids in enumerate(((k,k+cols+1,k+1),(k+1,k+cols+1,k+cols+2))):
            tri=shape.triangles[2*(j*cols+i)+offset];tri.v_1,tri.v_2,tri.v_3=ids
shape.bounding_sphere.center.x=shape.bounding_sphere.center.y=shape.bounding_sphere.center.z=0
shape.bounding_sphere.radius=radius+16
dst=garden/'stage/Data/Meshes/MoonGarden/NightSky.nif';dst.parent.mkdir(parents=True,exist_ok=True)
with dst.open('wb') as f:codec.to_stream(doc,f)
with dst.open('rb') as f: check=codec.from_stream(f)
assert check.roots[0].children[0].num_triangles==2*cols*rows
print(dst)

