"""Batch a continuous, terrain-conforming understory into cullable 12 m patches."""
from collections import defaultdict, Counter
from pathlib import Path
from types import SimpleNamespace
import io
import json
import math
import os
import random
import sys
import numpy as np

here=Path(__file__).resolve().parent
project=here.parent
game=project.parents[2]
sys.path[:0]=[str(here),str(game/'Tools/BlenderEffectWorkshop/fo4_effect_workshop'),str(Path(os.environ['APPDATA'])/'Blender Foundation/Blender/5.2/scripts/addons')]
from garden import UNITS,WATER,ground,channels
from texture_workshop import nif_export
import native
codec=native.dependencies(game)
from ba2_assets import read_asset

out=project/'stage/Data/Meshes/MoonGarden/Understory'
out.mkdir(parents=True,exist_ok=True)
lib=nif_export._library()
rng=random.Random(301162)
NATIVE={
    'Lawn1':('landscape/grass/prewargrassclump01',39),
    'Lawn2':('landscape/grass/prewargrassclump02',39),
    'Woodfern1':('landscape/plants/treefern01',128),
}
def donor(path):
    arc=game/'Data/Fallout4 - Meshes.ba2'
    d=codec.from_stream(io.BytesIO(read_asset(arc,'meshes/'+path+'.nif')))
    s=next(b for b in d.blocks if type(b).__name__=='BSTriShape')
    vs=np.array([[v.vertex.x,v.vertex.y,v.vertex.z] for v in s.vertex_data])/UNITS
    no=np.array([[v.normal.x,v.normal.y,v.normal.z] for v in s.vertex_data])
    uv=np.array([[v.uv.u,v.uv.v] for v in s.vertex_data])
    tr=np.array([[t.v_1,t.v_2,t.v_3] for t in s.triangles])
    # Stock grass often repeats identical vertices on UV-identical adjacent cards.
    joined=np.round(np.hstack((vs,no,uv)),5)
    _,index,inv=np.unique(joined,axis=0,return_index=True,return_inverse=True)
    return vs[index],no[index],uv[index],inv[tr],s.shader_property.name

def original(name):
    vs=[];ts=[];uv=[]
    broad=name.startswith('Rosette');count=9 if broad else 10
    design=random.Random(32+len(name) if name.endswith('2') else 219+len(name))
    for k in range(count):
        a=k*2.39996+design.uniform(-.31,.31);ca,sa=math.cos(a),math.sin(a)
        if broad:
            length=design.uniform(.13,.20);width=design.uniform(.036,.064);rise=design.uniform(.045,.15)
        else:
            length=design.uniform(.12,.25);width=design.uniform(.008,.015);rise=design.uniform(.21,.41)
        x0=design.uniform(-.026,.026);y0=design.uniform(-.026,.026);start=len(vs)
        for i in range(4):
            t=i/3
            # A broad pointed, keeled blade or a slim drooping sedge ribbon.
            span=width*(.02+.98*math.sin(math.pi*t)**(.68 if broad else .5))
            travel=length*t**(1.05 if broad else 1.65)
            center=rise*math.sin(t*math.pi*(.59 if broad else .73))
            for side in (-1,0,1):
                offset=span*side;keel=.24*span if side==0 else -.10*span
                vs.append((x0+ca*travel-sa*offset,y0+sa*travel+ca*offset,-.011+center+keel))
                uv.append((.04+.46*(side+1),.98-.95*t))
            if i:
                q=start+3*i-3
                ts.extend(((q,q+3,q+4),(q,q+4,q+1),(q+1,q+4,q+5),(q+1,q+5,q+2)))
    vs=np.array(vs);ts=np.array(ts);n=np.zeros_like(vs)
    normal=np.cross(vs[ts[:,1]]-vs[ts[:,0]],vs[ts[:,2]]-vs[ts[:,0]])
    for k in range(3):np.add.at(n,ts[:,k],normal)
    n/=np.maximum(1e-8,np.linalg.norm(n,axis=1))[:,None]
    return vs,n,np.array(uv),ts,r'materials\MoonGarden\Underleaf.bgsm'

assets={key:donor(src) for key,(src,_) in NATIVE.items()}
for k in ('Rosette1','Rosette2','Sedge1','Sedge2'):assets[k]=original(k)
threshold={data[4]:NATIVE[k][1] if k in NATIVE else 0 for k,data in assets.items()}
step=32/36
heights=np.array([[ground(-64+step*i,-64+step*j) for i in range(145)] for j in range(145)])
def under(x,y):
    # Match the 36-quad Blender terrain tiles. Avoid sinking short grass on the banks.
    u=(x+64)/step;v=(y+64)/step
    i=u.astype(int);j=v.astype(int);a=u-i;b=v-j
    return (1-b)*((1-a)*heights[j,i]+a*heights[j,i+1])+b*((1-a)*heights[j+1,i]+a*heights[j+1,i+1])

per_tile=defaultdict(lambda:defaultdict(list))
instances=[];counts=Counter()
def plant(key,x,y,size,stretch=1):
    base=ground(x,y)
    if base<WATER+.006:return
    vs,no,uv,ts,mat=assets[key];a=rng.random()*math.tau;c,s=math.cos(a),math.sin(a)
    px=x+size*(vs[:,0]*c-vs[:,1]*s);py=y+size*(vs[:,0]*s+vs[:,1]*c)
    soil=under(px,py)
    zbase=under(np.array([x]),np.array([y]))[0]
    floor=soil if key.startswith('Lawn') else (zbase*.68+soil*.32)
    pz=floor+vs[:,2]*size*stretch-.009
    # Preserve the garden's granite island, curb top, lantern foot and open water.
    valid=((abs(px)>1.80)|(py>1.)|(py < -41.60)) & (px*px+py*py>4.30**2) & (soil>WATER+.005)
    for side in (-1,1):
        if abs(x-side*1.67)<2:
            for ly in (-38,-31,-24,-17,-10,-3.6):
                if abs(y-ly)<2:valid&=((px-side*1.67)**2+(py-ly)**2>.36**2)
    fs=ts[valid[ts].all(axis=1)]
    if not len(fs):return
    used,inverse=np.unique(fs.ravel(),return_inverse=True);fs=inverse.reshape((-1,3))
    ti,tj=math.floor(x/12),math.floor(y/12)
    coords=np.stack(((px[used]-ti*12)*UNITS,(py[used]-tj*12)*UNITS,pz[used]*UNITS),axis=1)
    normal=no[used].copy();normal[:,0],normal[:,1]=no[used,0]*c-no[used,1]*s,no[used,0]*s+no[used,1]*c
    per_tile[ti,tj][mat].append((coords,normal,uv[used],fs))
    instances.append((key,round(x,3),round(y,3),round(size,3)));counts[key]+=1

def drift(x,y):
    return .5+.19*math.sin(.58*x+.22*y)+.16*math.cos(.23*x-.65*y)+.15*math.sin(.91*x-.35*y)

# Under each canopy, plant a carpet first. Different densities at the shoulders,
# outer banks and distant hillside avoid a uniform grid or a hard border.
for j in range(126):
    for i in range(92):
        x=-29+(i+rng.random())*.63;y=-45+(j+rng.random())*.63
        edge=min((29-abs(x))/5,(34-y)/7,(y+45)/4,1)
        if edge<0 or abs(x)<1.70 and y<1 or math.hypot(x,y)<4.1:continue
        h=ground(x,y)
        if h<WATER+.03:continue
        field=drift(x,y)
        near=abs(x)<15.8 and y<9;density=(.61 if near else .27)*max(.12,edge)*(.58+.75*field)
        if rng.random()<density:
            plant('Lawn2' if rng.random()<.30 else 'Lawn1',x,y,rng.uniform(.49,.98)*(1.07 if not near else 1),rng.uniform(1.1,1.67))
        wet=channels(x,y)<2.0
        accent=.17 if near else .072
        if rng.random()<accent*(.28+1.65*field)*max(.18,edge):
            kind=rng.choice(('Sedge1','Sedge2')) if wet else rng.choice(('Rosette1','Rosette2'))
            for k in range(rng.randint(2,5)):
                plant(kind,x+rng.uniform(-.4,.4),y+rng.uniform(-.4,.4),rng.uniform(.8,1.55))
        if rng.random()<(.056 if near else .035)*max(.12,edge)*(.2+1.55*field):
            plant('Woodfern1',x,y,rng.uniform(.23,.61))

# Interlocking grass, sedge and rosette swathes immediately outside the edging.
for sign in (-1,1):
    for i in range(184):
        y=-41.5+i*.214+rng.uniform(-.16,.16)
        if abs(y)<4.4:continue
        x=sign*(1.9+rng.uniform(0,1.48)+.28*math.sin(.68*y))
        if i%2==0:plant('Lawn1',x,y,rng.uniform(.36,.62),rng.uniform(1.34,1.78))
        plant(rng.choice(('Sedge1','Rosette1','Rosette2')),x,y,rng.uniform(.76,1.29))

manifest=[];total_tri=total_shapes=0
for index,((ix,iy),batches) in enumerate(sorted(per_tile.items())):
    name=f'Understory_{ix+4}_{iy+5}';target=out/(name+'.nif')
    file=lib.NifFile();file.initialize('FO4',str(target),'BSFadeNode',name)
    tri_count=0;shape_count=0;lo=np.full(3,np.inf);hi=-lo
    for mat,blobs in batches.items():
        pending=[];size=0
        def finish(bucket):
            vs,ns,uv,faces=[],[],[],[]
            pos=0
            for p,n,t,f in bucket:
                vs.append(p);ns.append(n);uv.append(t);faces.append(f+pos);pos+=len(p)
            p=np.concatenate(vs);lo[:]=np.minimum(lo,p.min(axis=0));hi[:]=np.maximum(hi,p.max(axis=0))
            props=lib.BSTriShapeBuf();props.hasFullPrecision=1;props.hasVertices=props.hasNormals=props.hasUV=1
            arrays=(p,np.concatenate(faces),np.concatenate(uv),np.concatenate(ns))
            shape=file.createShapeFromData('Leaves'+str(len(file.shapes)),*(list(map(tuple,a.tolist())) for a in arrays),props=props)
            settings=SimpleNamespace(two_sided=True,alpha_mode='CLIP' if threshold[mat] else 'OPAQUE',alpha_threshold=threshold[mat])
            nif_export._shader(shape,mat,{},settings,0)
            return len(np.concatenate(faces))
        for b in blobs:
            if size+len(b[0])>58000:
                tri_count+=finish(pending);shape_count+=1;size=0;pending=[]
            pending.append(b);size+=len(b[0])
        if pending:tri_count+=finish(pending);shape_count+=1
    file.save()
    check=lib.NifFile(str(target));assert len(check.shapes)==shape_count
    assert sum(len(s.tris) for s in check.shapes)==tri_count
    total_tri+=tri_count;total_shapes+=shape_count
    manifest.append(dict(id=name,mesh='MoonGarden\\Understory\\'+target.name,bounds=np.r_[np.floor(lo),np.ceil(hi)].astype(int).tolist(),
                         pos=[ix*12*UNITS,iy*12*UNITS,0],triangles=tri_count,shapes=shape_count))
(here/'understory-layout.json').write_text(json.dumps(manifest,indent=2))
(here/'understory-diagnostic.json').write_text(json.dumps(dict(instances=len(instances),counts=counts,tiles=len(manifest),shapes=total_shapes,triangles=total_tri,plants=instances),
                                                               separators=(',',':')))
print('Understory',len(instances),'plants',len(manifest),'tiles',total_shapes,'shapes',total_tri,'triangles',flush=True)
