"""Fit an aluminum-bronze cooling jacket to the finished cutter in its barrel coordinates."""
import io
import math
import sys
import tempfile
from pathlib import Path

import bpy
from fo4_effect_workshop import native
from fo4_weapon_workshop import publish

here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
stage=here/'build'
meshes=stage/'Data/Meshes/Weapons/M7SeamCutter'
codec=native.dependencies(game)
art=bpy.data.collections.new('Bronze cooling jacket')
bpy.context.scene.collection.children.link(art)
material=bpy.data.materials.new('Brushed aluminum bronze')
material.fo4_weapon_bgsm='Weapons/M7SeamCutter/AluminumBronze.bgsm'
verts=[]
faces=[]
uvs=[]


def face(points,marked=False):
    start=len(verts)
    verts.extend(points)
    faces.append(tuple(range(start,start+len(points))))
    for x,y,z in points:
        # Reserve the foundry mark for the cover. Fins use the brushed part of the sheet.
        uvs.append((.5+x/.105, .5+(y-.078)/.12) if marked else
                   (.68+.13*math.cos(15*y+4*x), .42+2*z))


for i in range(8):
    y=.148+i*.016
    r=.067 if i in (0,7) else .063
    profiles=[(y,r-.003),(y+.0015,r),(y+.006,r),(y+.0075,r-.003),
              (y+.0075,.049),(y,.049)]
    for j,(ya,ra) in enumerate(profiles):
        yb,rb=profiles[(j+1)%len(profiles)]
        for side in range(12):
            a,b=[(side+k+.5)*math.tau/12 for k in (0,1)]
            def point(angle,length,radius):
                return (radius*math.cos(angle),length,-.01+radius*math.sin(angle))
            face([point(a,ya,ra),point(a,yb,rb),point(b,yb,rb),point(b,ya,ra)])

# Folded cover clears the right-side exhaust ferrules and exposes the fin gaps.
section=[(-.076,.034),(-.076,.058),(-.053,.073),(.053,.073),(.076,.058),(.076,.034),
         (.071,.034),(.071,.055),(.051,.068),(-.051,.068),(-.071,.055),(-.071,.034)]
front=[(x,.139,z) for x,z in section]
rear=[(x,.017,z) for x,z in section]
for i in range(len(section)):
    j=(i+1)%len(section)
    face([rear[i],rear[j],front[j],front[i]],marked=i==2)
face(rear[::-1])
face(front)
mesh=bpy.data.meshes.new('Octagonal heat sink and folded cover')
mesh.from_pydata(verts,[],faces)
mesh.update()
uv=mesh.uv_layers.new()
for loop in mesh.loops:
    uv.data[loop.index].uv=uvs[loop.vertex_index]
part=bpy.data.objects.new('Bronze jacket',mesh)
art.objects.link(part)
mesh.materials.append(material)
with tempfile.TemporaryDirectory() as work:
    path=Path(work)/'jacket.nif'
    publish.build_art(bpy.context,art,path,stage)
    addition=codec.from_stream(io.BytesIO(path.read_bytes()))
doc=codec.from_stream(io.BytesIO((meshes/'Cutter.nif').read_bytes()))
root=doc.roots[0]
parts=list(root.children)+list(addition.roots[0].children)
parts[-1].name='M7BronzeCoolingJacket'
root.num_children=len(parts)
root.reset_field('children')
root.children[:]=parts
for block in root.tree():
    block._context=doc
buf=io.BytesIO()
codec.to_stream(doc,buf)
check=codec.from_stream(io.BytesIO(buf.getvalue()))
assert any(b.name=='M7Muzzle' for b in check.roots[0].children)
assert any(b.name=='M7BronzeCoolingJacket' for b in check.roots[0].children)
(meshes/'CutterBronzeJacket.nif').write_bytes(buf.getvalue())
