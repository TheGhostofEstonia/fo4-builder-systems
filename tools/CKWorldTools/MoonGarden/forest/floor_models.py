"""Model the mushrooms and luminous forest herbs in metres, then export at garden scale."""
from math import cos, sin, tau, pi, floor, ceil
from pathlib import Path
from types import SimpleNamespace
import json
import os
import random
import sys

import bpy

HERE=Path(__file__).resolve().parent
DATA=HERE.parent/'stage/Data'
folder=DATA/'Meshes/MoonGarden/Forest'
folder.mkdir(parents=True,exist_ok=True)
sys.path.append(str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons'))
from texture_workshop import nif_export

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.unit_settings.system='METRIC'
lib=nif_export._library()
materials={}
for name,strength in [('ForestFloor',0.),('ForestBloom',1.85)]:
    m=bpy.data.materials.new(name);m.use_nodes=True
    shader=m.node_tree.nodes.get('Principled BSDF')
    for channel,suffix in [('Base Color','d'),('Normal','n'),('Emission Color','g')]:
        if channel=='Emission Color' and strength==0:continue
        n=m.node_tree.nodes.new('ShaderNodeTexImage')
        n.image=bpy.data.images.load(str(HERE/'art'/f'ForestFloor_{suffix}.png'),check_existing=True)
        output=n.outputs['Color']
        if channel=='Normal':
            n.image.colorspace_settings.name='Non-Color'
            normal=m.node_tree.nodes.new('ShaderNodeNormalMap')
            m.node_tree.links.new(output,normal.inputs['Color']);output=normal.outputs['Normal']
        m.node_tree.links.new(output,shader.inputs[channel])
    shader.inputs['Roughness'].default_value=.55;shader.inputs['Emission Strength'].default_value=strength
    m['Fallout material']='materials/MoonGarden/Forest/'+name+'.bgsm'
    materials[name]=m

class Surface:
    def __init__(self):
        self.vert=[];self.uv=[];self.faces=[];self.organs=[]
    def grid(self,rows,tile,organ,flip=False):
        """Rows contain (position, local UV); reserve an inset against mip bleed."""
        base=len(self.vert);m=len(rows[0]);left=.014;span=1-2*left
        for row in rows:
            for p,(u,v) in row:
                self.vert.append(p)
                self.uv.append(((tile%4+left+span*u)/4,(3-tile//4+left+span*v)/4))
        for j in range(len(rows)-1):
            for i in range(m-1):
                a=base+j*m+i;f=(a,a+m,a+m+1,a+1)
                self.faces.append(f[::-1] if flip else f)
        self.organs.append((organ,base,len(self.vert)))

def tube(m,organ,tile,levels,n=19,flute=0):
    rows=[]
    for j,(cx,cy,z,r) in enumerate(levels):
        row=[]
        for i in range(n+1):
            q=tau*i/n;rad=r*(1+flute*sin(q*7+j*.24))
            row.append(((cx+rad*cos(q),cy+rad*sin(q),z),(i/n,j/(len(levels)-1))))
        rows.append(row)
    m.grid(rows,tile,organ,True)

def mushroom(m,kind,x,y,h,r,phase):
    cap,stem_tile,underside=[(0,7,4),(1,8,5),(2,9,6)][kind]
    bend=.11*h;cx=x+bend*cos(phase);cy=y+bend*sin(phase)
    widths=[.20,.23,.13,.11,.14] if kind==0 else [.14,.16,.13,.18,.27] if kind==1 else [.135,.11,.085,.09,.13]
    levels=[(x+(cx-x)*t,y+(cy-y)*t,h*t-.005,r*w) for t,w in zip([0,.14,.31,.55,.69 if kind==1 else .79],widths)]
    tube(m,'Stipes',stem_tile,levels,19,.09)
    if kind==0:
        tube(m,'Skirts and volva',7,[(cx,cy,h*.57,r*.265),(cx,cy,h*.61,r*.22),(cx,cy,h*.65,r*.11)],21,.19)
        for t in (.13,.19):
            tube(m,'Skirts and volva',7,[(x,y,h*t,r*.235),(x,y,h*(t+.025),r*.185)],18,.13)
    seg=64;counts=[38,21,24];gill_count=counts[kind]
    def point(a,t):
        ripple=sin(a*5+phase)*.045+sin(a*9-phase)*.027+sin(2*a+phase)*.055
        rad=r*t*(1+ripple*t)
        shape=[.68+.32*(1-t*t)**.65,.73+.22*t**1.8-.075*sin(pi*t),.78+.17*(1-t)**.65-.05*(1-t)**6][kind]
        wave=[.026,.091,.050][kind]*t**2*(sin(4*a+phase)+.47*sin(7*a))
        return (cx+rad*cos(a),cy+rad*sin(a),h*(shape+wave)+r*t*.105*cos(a-phase))
    top=[]
    for t in (.002,.11,.25,.43,.63,.79,.92,.986,1.):
        top.append([(point(tau*i/seg,t),(.5+.475*t*cos(tau*i/seg),.5+.475*t*sin(tau*i/seg))) for i in range(seg+1)])
    m.grid(top,cap,'Caps')
    rows=[]
    for t in (1.,.985,.88,.62,.40,.22,.14):
        row=[]
        for i in range(seg+1):
            a=tau*i/seg;px,py,outer=point(a,t);edge=point(a,1)[2]
            zz=(outer-h*(.095*(1-t)+.014*sin(pi*t)) if kind==1 else h*.69*(1-t)+edge*t)
            ridge=(.5+.5*cos(a*gill_count+.29*sin(t*4+a*2)))**4
            zz-=r*(.035+(.085 if kind==1 else .12)*ridge)*sin(pi*t)**.65
            row.append(((px,py,zz),(i/seg,t)))
        rows.append(row)
    m.grid(rows,underside,'Gills and false gills')
    if kind==0:
        # Veil remnants protrude above the photographic cuticle in profile light.
        rg=random.Random(round(phase*10000))
        for j in range(22):
            a=rg.uniform(0,tau);t=rg.uniform(.11,.88)**.70;px,py,z=point(a,t)
            w=r*rg.uniform(.019,.046)
            tube(m,'Veil fragments',7,[(px,py,z-.0005,w*.9),(px,py,z+w*.33,w),(px,py,z+w*.62,w*.33)],6,.19)

def leaf(m,x,y,z,a,length,width,lift,tile):
    rows=[]
    for j in range(10):
        t=j/9;w=width*max(.007,sin(pi*t)**.84)
        row=[]
        for s in (-1,-.38,0,.38,1):
            reach=length*t
            pos=(x+cos(a)*reach-sin(a)*w*s,y+sin(a)*reach+cos(a)*w*s,
                 z+length*(lift*t+.28*sin(pi*t))+.17*w*abs(s)+.038*length*s*sin(t*pi*1.6))
            row.append((pos,((s+1)/2,t)))
        rows.append(row)
    m.grid(rows,tile,'Basal leaves')

def bloom(m,kind,x,y,scale,phase):
    height=(.47 if kind==0 else .19)*scale
    for j in range(8 if kind==0 else 13):
        a=j*2.4+phase;L=(.14+.06*(.5+.5*sin(j*9)))*scale
        leaf(m,x,y,.007,a,L,.042*scale if kind==0 else .039*scale,.24+.17*cos(j*2.3),3)
    for sprig in range(3 if kind==0 else 4):
        a=phase+sprig*2.4;h=height*(1-.12*sprig);spread=.12*scale
        ex=x+cos(a)*spread;ey=y+sin(a)*spread
        tube(m,'Flowering stems',14,[(x,y,0,.0055*scale),(x+.25*(ex-x),y+.25*(ey-y),.52*h,.0045*scale),
            (ex,ey,h,.0038*scale)],8)
        if kind==0:
            # Nodding corolla with a ribbed lantern, scalloped lip and free anthers.
            rows=[]
            for t,rad in [(0,.003),(.16,.013),(.40,.023),(.72,.029),(.9,.026),(1,.034)]:
                row=[]
                for i in range(31):
                    q=tau*i/30;rr=rad*scale*(1+.11*cos(q*5))
                    row.append(((ex+.03*scale*t*cos(a)+rr*cos(q),ey+.03*scale*t*sin(a)+rr*sin(q),
                         h-.091*scale*t+.006*scale*t**4*cos(q*5)),(i/30,t)))
                rows.append(row)
            m.grid(rows,11,'Moonbell corollas')
            for k in range(4):
                q=a+k*tau/4;px=ex+.03*scale*cos(a)+.008*scale*cos(q);py=ey+.03*scale*sin(a)+.008*scale*sin(q)
                tube(m,'Anthers',13,[(px,py,h-.079*scale,.0019*scale),(px,py,h-.098*scale,.003*scale),(px,py,h-.102*scale,.0007)],6)
        else:
            for k in range(7):
                q=a+k*tau/7
                leaf(m,ex,ey,h,q,.054*scale,.014*scale,.32,12)
            tube(m,'Pollen',13,[(ex,ey,h,.008*scale),(ex,ey,h+.006*scale,.012*scale),(ex,ey,h+.012*scale,.002)],11)

def export(name,m,matname,index):
    me=bpy.data.meshes.new(name);me.from_pydata(m.vert,[],m.faces);me.update()
    ob=bpy.data.objects.new(name,me);bpy.context.scene.collection.objects.link(ob)
    me.materials.append(materials[matname]);uv=me.uv_layers.new(name='Woodland macro')
    for face in me.polygons:
        face.use_smooth=True
        for idx in face.loop_indices:uv.data[idx].uv=m.uv[me.loops[idx].vertex_index]
    for label,lo,hi in m.organs:
        g=ob.vertex_groups.get(label) or ob.vertex_groups.new(name=label)
        g.add(list(range(lo,hi)),1,'REPLACE')
    dest=folder/(name+'.nif')
    nif=lib.NifFile();nif.initialize('FO4',str(dest),'BSFadeNode',name)
    maps={k:r'Textures\MoonGarden\Forest\ForestFloor_'+s+'.dds' for k,s in [('diffuse','d'),('normal','n'),('smoothspec','s')]}
    if matname=='ForestBloom':maps['glow']=r'Textures\MoonGarden\Forest\ForestFloor_g.dds'
    spec=SimpleNamespace(alpha_mode='OPAQUE',two_sided=True)
    for i,(v,f,uvs,no) in enumerate(nif_export._chunks(ob,70.)):
        props=lib.BSTriShapeBuf();props.hasFullPrecision=1;props.hasVertices=props.hasNormals=props.hasUV=1
        shape=nif.createShapeFromData(name+str(i),v,f,uvs,no,props=props)
        nif_export._shader(shape,r'materials\MoonGarden\Forest'+'\\'+matname+'.bgsm',maps,spec,1.85 if matname=='ForestBloom' else 0)
    nif.save()
    reread=lib.NifFile(str(dest))
    assert sum(len(s.tris) for s in reread.shapes)>150
    if matname=='ForestBloom':assert 'ForestFloor_g.dds' in str(reread.shapes[0].textures)
    bounds=[f(op(v[i]*70 for v in m.vert)) for f,op in [(floor,min),(ceil,max)] for i in range(3)]
    ob.location=(index*.86,0,0)
    return dict(id=name,mesh=f'MoonGarden\\Forest\\{name}.nif',bounds=bounds,triangles=sum(len(s.tris) for s in reread.shapes))

manifest=[]
for i,name in enumerate(('FlyAgaric','Chanterelle','AmethystDeceiver','Moonbell','StarRosette')):
    m=Surface();rng=random.Random(8971+i)
    if i<3:
        for j in range((5,8,9)[i]):
            a=j*2.399+.73;d=(j**.62)*(.078 if i==0 else .067)
            h=rng.uniform(.135,.28) if i==0 else rng.uniform(.085,.18)
            r=h*([.52,.62,.45][i])*rng.uniform(.8,1.1)
            mushroom(m,i,cos(a)*d,sin(a)*d,h,r,rng.uniform(0,tau))
    else:
        for j in range(3 if i==3 else 4):
            a=j*2.4;d=.108*j**.7
            bloom(m,i-3,cos(a)*d,sin(a)*d,rng.uniform(.73,1.04),a+.3)
    manifest.append(export(name,m,'ForestBloom' if i>=3 else 'ForestFloor',i))
(HERE/'floor-models.json').write_text(json.dumps(manifest,indent=2))
bpy.ops.file.pack_all();bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'ForestFloor.blend'),compress=True)
print(manifest,flush=True)
