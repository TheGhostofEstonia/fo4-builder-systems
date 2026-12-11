"""Build original fine forest grasses in Blender and bake them into cullable terrain sections."""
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
from forest_layout import UNITS,WATER,soil,outer_weight,channels
from north_grove import dry as north_dry
sys.path.append(str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons'))
from texture_workshop import nif_export

OUT=HERE.parent/'stage/Data/Meshes/MoonGarden/Forest/Grass'
MATERIAL=r'materials\MoonGarden\Forest\ForestFloor.bgsm'
LIB=nif_export._library()

def atlas(tile,u,v):
    # Native UV starts at the top edge of the source DDS.
    return ((tile%4+.02+.96*u)/4,(tile//4+.98-.96*v)/4)

class Tuft:
    def __init__(self):
        self.v=[];self.uv=[];self.faces=[]

    def ribbon(self,points,widths,angle,tile):
        first=len(self.v);sn,cs=math.sin(angle),math.cos(angle)
        for i,((x,y,z),w) in enumerate(zip(points,widths)):
            self.v.extend([(x-w*sn,y+w*cs,z),(x+w*sn,y-w*cs,z)])
            self.uv.extend((atlas(tile,0,i/(len(points)-1)),atlas(tile,1,i/(len(points)-1))))
            if i:
                a=first+(i-1)*2;self.faces.extend(((a,a+1,a+2),(a+1,a+3,a+2)))

def bracken(k):
    """Young low pinnate fronds for the north glades and more open woodland floor."""
    m=Tuft();r=random.Random(6450+k)
    for j in range(4 if k==6 else 5):
        a=j*2.39996+r.uniform(-.35,.35);cx,cy=math.cos(a),math.sin(a)
        length=r.uniform(.24,.38) if k==6 else r.uniform(.37,.49)
        def point(t):
            return (length*cx*t**1.11,length*cy*t**1.11,length*(1.9*t-1.42*t*t)-.008)
        m.ribbon([point(t) for t in (0,.35,.72,1)],(.0047,.0043,.003,.0004),a,10)
        for i in range(5):
            t=.27+.14*i;px,py,pz=point(t)
            for side in (-1,1):
                length_leaf=length*(.23-.13*t)*r.uniform(.82,1.14)
                ux,uy=.42*cx-side*cy,.42*cy+side*cx
                q=math.atan2(uy,ux)
                m.ribbon([(px,py,pz),(px+ux*length_leaf*.43,py+uy*length_leaf*.43,pz+.018),
                          (px+ux*length_leaf,py+uy*length_leaf,pz+.011)],
                         (.0014,.014*(1-.39*t),.001),q,10)
    return arrays(m)

def cultivar(k):
    if k>=6:return bracken(k)
    mesh=Tuft();r=random.Random(995+k*41)
    stature=(.33,.44,.49,.59,.63,.40)[k]
    for i in range(r.randint(12,18)):
        a=i*2.39996+r.uniform(-.25,.25);cs,sn=math.cos(a),math.sin(a)
        h=stature*r.uniform(.48,1.1);length=h*r.uniform(.40,1.20)
        dx=r.uniform(-.051,.051);dy=r.uniform(-.051,.051);w=r.uniform(.0045,.011)
        curve=r.uniform(-.1,.1)
        points=[]
        for t in (0,.38,.76,1):
            fly=length*t**1.62
            points.append((dx+cs*fly-sn*curve*t*t,dy+sn*fly+cs*curve*t*t,
                           h*(1.60*t-.70*t*t-.11*t**4)-.012))
        mesh.ribbon(points,(w*.35,w,w*.69,w*.025),a,10)
    if k in (1,3,4):
        for j in range(1 if k!=4 else 3):
            a=r.uniform(0,math.tau);cs,sn=math.cos(a),math.sin(a)
            h=stature*r.uniform(1.0,1.4);lean=r.uniform(.07,.17)
            def stem(t):
                return (cs*(lean*t**1.7+.05*j),sn*(lean*t**1.7+.05*j),h*t)
            mesh.ribbon([stem(t) for t in (0,.5,.8,1)],(.0041,.0036,.0032,.0008),a,10)
            for i in range(6):
                ang=a+i*2.4;ux,uy=math.cos(ang),math.sin(ang)
                t=.67+.047*i;x,y,z=stem(t)
                spread=h*(.12-.013*i)
                hx,hy,hz=x+ux*spread,y+uy*spread,z+h*.073
                mesh.ribbon([(x,y,z),(hx,hy,hz)],(.0027,.0012),ang,15)
                mesh.ribbon([(hx,hy,hz),(hx+.012*ux,hy+.012*uy,hz+.011),
                             (hx+.027*ux,hy+.027*uy,hz+.037)],(.0007,.0082,.0007),ang,15)
    return arrays(mesh)

def arrays(mesh):
    verts=np.array(mesh.v);tris=np.array(mesh.faces);norm=np.zeros_like(verts)
    normals=np.cross(verts[tris[:,1]]-verts[tris[:,0]],verts[tris[:,2]]-verts[tris[:,0]])
    for i in range(3):np.add.at(norm,tris[:,i],normals)
    norm/=np.maximum(1.e-10,np.linalg.norm(norm,axis=1))[:,None]
    return verts,norm,np.array(mesh.uv),tris

def specimens(variants):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system='METRIC'
    mat=bpy.data.materials.new('Forest grass leaf and seed');mat.use_nodes=True
    shader=mat.node_tree.nodes.get('Principled BSDF')
    tex=mat.node_tree.nodes.new('ShaderNodeTexImage');tex.image=bpy.data.images.load(str(HERE/'art/ForestFloor_d.png'))
    mat.node_tree.links.new(tex.outputs['Color'],shader.inputs['Base Color'])
    shader.inputs['Roughness'].default_value=.69;mat['Fallout material']=MATERIAL
    for i,(vs,ns,uv,ts) in enumerate(variants):
        m=bpy.data.meshes.new(f'Forest grass habit {i+1}')
        m.from_pydata(vs.tolist(),[],ts.tolist());m.update()
        ob=bpy.data.objects.new(m.name,m);bpy.context.scene.collection.objects.link(ob)
        ob.location.x=(i%3)*1.1;ob.location.y=(i//3)*.95;m.materials.append(mat)
        layer=m.uv_layers.new(name='Forest floor atlas')
        for p in m.polygons:
            for ln in p.loop_indices:
                u,v=uv[m.loops[ln].vertex_index]
                layer.data[ln].uv=(u,1-v)
    bpy.ops.file.pack_all();bpy.context.preferences.filepaths.save_version=0
    bpy.ops.wm.save_as_mainfile(filepath=str(HERE/'ForestGrasses.blend'),compress=True)

def original_clumps():
    rng=random.Random(164536)
    for j in range(152):
        for i in range(152):
            x=-62.5+(i+rng.random())*.82;y=-62.5+(j+rng.random())*.82
            weight=outer_weight(x,y)
            if weight<.015 or channels(x,y)<1.17 or soil(x,y)<WATER+.11:continue
            waves=.48+.22*math.sin(.31*x+.13*y)+.19*math.cos(.23*y-.13*x)+.12*math.sin(.57*x-.39*y)
            density=weight*(.27+.60*waves)
            if rng.random()>density:continue
            # Stolon clusters and open strips of moss follow the slope; leave a narrow
            # lip at the edge for the water and its flowing blossom debris.
            if channels(x,y)<1.54:k=rng.choice((2,3))
            elif waves>.77:k=rng.choice((3,4,5))
            else:k=rng.randrange(6)
            yield x,y,k,rng.uniform(.65,1.35),rng.uniform(0,math.tau)

def clumps():
    bins=defaultdict(list)
    for p in original_clumps():
        x,y=p[:2]
        if y>3:bins[math.floor(x),math.floor(y)].append((x,y))
        yield p
    rng=random.Random(143594)
    for j in range(70):
        for i in range(148):
            x=-62.8+(i+rng.random())*.85;y=4.32+(j+rng.random())*.85
            if not north_dry(x,y,.4):continue
            # Fill gaps between existing northern grass. Inside the former open
            # corridor, little frond colonies alternate with fine, upright seedheads.
            central=abs(x)<26
            distance=.60 if central else 1.08
            bx,by=math.floor(x),math.floor(y)
            if any(math.hypot(x-a,y-b)<distance for dx in (-2,-1,0,1,2) for dy in (-2,-1,0,1,2)
                   for a,b in bins.get((bx+dx,by+dy),())):continue
            field=.48+.22*math.sin(.61*x+.31*y)+.20*math.cos(.23*x-.64*y)
            if not central and rng.random()>.70:continue
            if field>.69 and rng.random()<.54:k=rng.choice((6,7))
            elif .36<field<.49 and y<46:k=rng.choice((1,3))
            else:k=rng.choice((0,2,5))
            size=rng.uniform(.65,1.13)*(1.12 if y>17 else .89)
            bins[bx,by].append((x,y))
            yield x,y,k,size,rng.uniform(0,math.tau)

def build():
    variants=[cultivar(i) for i in range(8)];specimens(variants)
    OUT.mkdir(exist_ok=True,parents=True)
    cells=defaultdict(list)
    for x,y,k,size,angle in clumps():
        ix=int((x+64)//16);iy=int((y+64)//16)
        cells[ix,iy].append((x,y,k,size,angle))
    records=[]
    for (ix,iy),points in sorted(cells.items()):
        x0=ix*16-64;y0=iy*16-64;name=f'WoodGrass{ix}{iy}'
        target=OUT/(name+'.nif');file=LIB.NifFile();file.initialize('FO4',str(target),'BSFadeNode',name)
        batches=[];count=0;total=0;lo=np.full(3,np.inf);hi=-lo
        def finish():
            nonlocal total
            vert=np.concatenate([b[0] for b in batches]);norm=np.concatenate([b[1] for b in batches])
            uv=np.concatenate([b[2] for b in batches]);tris=np.concatenate([b[3] for b in batches])
            props=LIB.BSTriShapeBuf();props.hasFullPrecision=1;props.hasVertices=props.hasNormals=props.hasUV=1
            arrays=(vert,tris,uv,norm)
            shape=file.createShapeFromData('Forest grass '+str(len(file.shapes)),*(list(map(tuple,a.tolist())) for a in arrays),props=props)
            maps={t:r'Textures\MoonGarden\Forest\ForestFloor_'+s+'.dds' for t,s in [('diffuse','d'),('normal','n'),('smoothspec','s')]}
            nif_export._shader(shape,MATERIAL,maps,SimpleNamespace(two_sided=True,alpha_mode='OPAQUE'),0)
            lo[:]=np.minimum(lo,vert.min(axis=0));hi[:]=np.maximum(hi,vert.max(axis=0));total+=len(tris)
        for x,y,k,size,angle in points:
            vs,ns,uv,fs=variants[k]
            if count+len(vs)>54000:
                finish();batches=[];count=0
            sn,cs=math.sin(angle),math.cos(angle)
            px=vs[:,0]*cs-vs[:,1]*sn;py=vs[:,0]*sn+vs[:,1]*cs
            h=soil(x,y)-.011
            # Match the local canopy lean to the slope without bending the flower heads into the ground.
            dx=(soil(x+.09,y)-soil(x-.09,y))/.18;dy=(soil(x,y+.09)-soil(x,y-.09))/.18
            z=h+size*(vs[:,2]+.83*(px*dx+py*dy))
            verts=UNITS*np.column_stack((x-x0+size*px,y-y0+size*py,z))
            normals=np.column_stack((ns[:,0]*cs-ns[:,1]*sn,ns[:,0]*sn+ns[:,1]*cs,ns[:,2]))
            batches.append((verts,normals,uv,fs+count));count+=len(vs)
        if batches:finish()
        file.save();read=LIB.NifFile(str(target))
        assert sum(len(s.tris) for s in read.shapes)==total
        bounds=np.r_[np.floor(lo),np.ceil(hi)].astype(int).tolist()
        records.append(dict(id=name,mesh=f'MoonGarden\\Forest\\Grass\\{name}.nif',bounds=bounds,
                            tile=ix*8+iy,pos=[x0*UNITS,y0*UNITS,0],tufts=len(points),triangles=total))
    (HERE/'grass-sections.json').write_text(json.dumps(records,indent=2))
    ground_check(records)
    print('Forest grasses:',len(records),'sections,',sum(r['tufts'] for r in records),'tufts,',
          sum(r['triangles'] for r in records),'triangles',flush=True)

def ground_check(records):
    # Measure actual native vertex positions against the one-metre sampling grid.
    # Updating neighbouring samples in a batch avoids approximate quantized bins.
    squared=np.full((59,123),np.inf)
    for row in records:
        x0,y0,_=row['pos']
        if y0<0:continue
        read=LIB.NifFile(str(OUT/(row['id']+'.nif')))
        for shape in read.shapes:
            pts=(np.asarray(shape.verts)[:,:2]+np.array((x0,y0)))/UNITS
            x,y=pts.T
            i=np.rint(x+61).astype(int);j=np.rint(y-4.5).astype(int)
            for dx in (-1,0,1):
                for dy in (-1,0,1):
                    xx,yy=i+dx,j+dy
                    good=(xx>=0)&(xx<123)&(yy>=0)&(yy<59)
                    d=(xx[good]-61-x[good])**2+(yy[good]+4.5-y[good])**2
                    np.minimum.at(squared,(yy[good],xx[good]),d)
    coverage={}
    for name,xmin,xmax in [('north',-61,61),('middle',-12,12),('centre',-3,3)]:
        distances=[]
        for yy in np.arange(4.5,63.4,1.0):
            for xx in np.arange(xmin,xmax+.1,1.0):
                if not north_dry(xx,yy,.12):continue
                distances.append(math.sqrt(squared[int(yy-4.5),int(xx+61)]))
        v=np.asarray(distances)
        assert np.isfinite(v).all() and v.max()<1.5
        coverage[name]=dict(dryMetreSamples=len(v),withinOneMetrePct=round(float(np.mean(v<=1)*100),2),
                            medianMetres=round(float(np.median(v)),2),p95Metres=round(float(np.quantile(v,.95)),2),
                            maximumMetres=round(float(v.max()),2))
    assert coverage['centre']['withinOneMetrePct']>93 and coverage['middle']['withinOneMetrePct']>93
    (HERE/'north-ground-check.json').write_text(json.dumps(coverage,indent=2))
if __name__=='__main__':
    if '--coverage-only' in sys.argv:ground_check(json.loads((HERE/'grass-sections.json').read_text()))
    else:build()
