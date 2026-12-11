"""Author finite gust releases from actual flower texels on the garden's placed cherries."""
import io
import json
import math
import random
from pathlib import Path

import numpy as np
from garden import UNITS,WATER,west_x,east_x,ground,channels
from river_petals import STAGE,PROJECT,GAME,HERE,N,codec,read_asset,petal_shape,rotation,add_motion,SURFACE
from bank_eddies import POCKETS,BankOrbit,write_manifest

EAST,NORTH=.8412,.5407
LENGTH=22.0
# Native DDS UVs of opaque, rose-coloured areas on the painted cherry spray.
PINK_UV=((.199707,.399414),(.284668,.500000),(.328125,.327148))

def blossom_anchors():
    with (STAGE/'Meshes/MoonGarden/FloweringCherry.nif').open('rb') as f:doc=codec.from_stream(f)
    points=[]
    def visit(node,parent):
        trans=parent+np.array(tuple(node.translation))
        assert node.rotation.is_identity() and abs(node.scale-1.)<1.e-6
        if isinstance(node,N.NiNode):
            for child in node.children:visit(child,trans)
        if not node.name.endswith('_Blossoms'):return
        vs=np.array([tuple(v.vertex) for v in node.vertex_data])+trans
        uv=np.array([(v.uv.u,v.uv.v) for v in node.vertex_data])
        fs=np.array([(t.v_1,t.v_2,t.v_3) for t in node.triangles]);triangle=uv[fs]
        a,b,c=np.moveaxis(triangle,1,0);d1=b-a;d2=c-a
        det=d1[:,0]*d2[:,1]-d1[:,1]*d2[:,0]
        for i,p in enumerate(PINK_UV):
            q=p-a
            u=(q[:,0]*d2[:,1]-q[:,1]*d2[:,0])/det
            v=(d1[:,0]*q[:,1]-d1[:,1]*q[:,0])/det
            for face in np.flatnonzero((u>=0)&(v>=0)&(u+v<=1)):
                a0,b0,c0=vs[fs[face]]
                xyz=a0+u[face]*(b0-a0)+v[face]*(c0-a0)
                points.append((node.name,int(face),i,xyz))
    visit(doc.roots[0],np.zeros(3))
    return points

def world_blossoms(anchors,ref):
    a=ref['rot'][2];s,c=math.sin(a),math.cos(a)
    mat=np.array(((c,s,0),(-s,c,0),(0,0,1)))*ref['scale']
    return (np.array([p[3] for p in anchors])@mat.T+ref['pos'])/UNITS

def candidates(anchors,ref):
    positions=world_blossoms(anchors,ref)
    result=[]
    for i,(x,y,z) in enumerate(positions):
        if not 2.45<z-WATER<5.7:continue
        for dist in (1.45,2.1,2.9):
            lx,ly=x+dist*EAST,y+dist*NORTH
            name,line=min((('West',west_x),('East',east_x)),key=lambda a:abs(lx-a[1](ly)))
            lane=lx-line(ly)
            if abs(lane)>(1.47 if name=='West' else 1.94):continue
            if ground(lx,ly)>WATER-.33:continue
            if any(ground(line(ly+k)+lane,ly+k)>WATER-.20 for k in (0,1.3,2.8,4.2,5.7)):continue
            result.append((i,name,dist,tuple(positions[i]),(lx,ly)))
            break
    return result


class BurstTrack:
    period=LENGTH
    def __init__(self,candidate,slot,rng,pocket=None):
        _,side,_,self.source,landing=candidate
        self.lx,self.ly=landing
        self.curve=west_x if side=='West' else east_x
        self.lane=self.lx-self.curve(self.ly)
        self.release=.22+slot*.30+rng.uniform(-.07,.07)
        self.flight=2.85+.48*(self.source[2]-WATER)+rng.uniform(-.25,.25)
        self.touch=self.release+self.flight
        self.speed=rng.uniform(.27,.355)
        self.finish=rng.uniform(18.9,21.6)
        self.phase=rng.uniform(0,math.tau)
        self.twist=rng.choice((-1,1))*rng.uniform(.9,1.58)
        self.tint=(255,rng.randint(198,235),rng.randint(221,250))
        self.size=rng.uniform(3.0,4.35)
        self.eddy=(BankOrbit(pocket,landing,(1,3,7).index(slot),self.finish-self.touch)
                   if pocket and slot in (1,3,7) else None)

    def state(self,t):
        u=max(0,min(1,(t-self.release)/self.flight))
        trail=max(0,min(self.finish-self.touch,t-self.touch))
        sx,sy,sz=self.source
        if t<self.touch:
            # A brief upward flick frees the petal. Gust travel is ENE, with
            # side-to-side flutter tapering away immediately before contact.
            spread=math.sin(math.pi*u)
            arc=1.0-(1-u)**1.37
            sweep=.21*math.sin(11*u+self.phase)*spread
            x=sx+(self.lx-sx)*arc-NORTH*sweep
            y=sy+(self.ly-sy)*arc+EAST*sweep
            h=(sz-WATER-SURFACE)*(1-u**1.28)
            z=WATER+SURFACE+h+.27*math.sin(min(1,u*2.7)*math.pi)*(1-u)
            amplitude=.82*(1-u)**.68
            roll=amplitude*math.sin(self.phase+15*u)
            pitch=amplitude*.60*math.cos(self.phase+11*u)
        else:
            y=self.ly+self.speed*trail
            x=self.curve(y)+self.lane+.069*(math.sin(.77*trail+self.phase)-math.sin(self.phase))
            if self.eddy:x,y=self.eddy.xy(trail)
            z=WATER+SURFACE+.0010*math.sin(trail*2.7+self.phase)*min(trail,1)
            roll=.043*math.sin(2.8*trail+self.phase)*min(1,trail/.48)
            pitch=.028*math.sin(1.7*trail+self.phase)*min(1,trail/.48)
        yaw=self.phase+self.twist*u*3.2+.14*trail+.12*math.sin(trail*.8)
        scale=max(.0001,min(1,(t-self.release)/.16,(self.finish-t)/.86))
        return (x,y,z),rotation(roll,pitch,yaw),scale

    def timeline(self):
        ts=[0,LENGTH,self.release,self.release+.16,self.touch,self.finish-.86,self.finish]
        ts.extend(np.arange(self.release+.12,self.touch,.12))
        ts.extend(np.arange(self.touch+.29,self.finish,.29))
        return sorted({round(float(t),5) for t in ts})


def pick(choices,rng,n):
    # Keep one burst attached to a coherent group of neighbouring flower sprays.
    # Sort as a deterministic species asset operation so edits can be replayed.
    target=min(choices,key=lambda p:p[3][2])
    near=[p for p in choices if math.dist(target[3],p[3])<1.38]
    rng.shuffle(near)
    selected=[target]
    for r in (.19,.10,.045):
        for p in near:
            if all(math.dist(p[3],c[3])>r for c in selected):
                selected.append(p)
                if len(selected)==n:return selected
    raise ValueError(f'Only {len(selected)} distinct flowers could supply gust')


def verify(path,tracks,origin,anchors,source,selected):
    from petal_ripples import verify_ripple
    with path.open('rb') as f:d=codec.from_stream(f)
    root=d.roots[0]
    assert len(root.children)==len(tracks)*2
    assert len({id(n.children[0].shader_property) for n in root.children})==len(root.children)
    evidence=[]
    for j,(n,track,choice) in enumerate(zip(root.children,tracks,selected)):
        c=n.controller;keys=c.interpolator.data
        assert c.target is n and c.next_controller is None and int(c.flags)==76
        assert c.start_time==0 and c.stop_time==LENGTH and c.frequency==1 and n.scale<.001
        t=np.array([k.time for k in keys.translations.keys])
        pos=np.array([tuple(k.value) for k in keys.translations.keys])+np.array(origin)*UNITS
        scale=np.array([k.value for k in keys.scales.keys])
        assert (np.diff(t)>0).all() and (scale[t<=track.release-.00002]<.001).all() and (scale[t>=track.finish+.00002]<.001).all()
        assert scale[0]<.001 and scale[-1]<.001 and scale.max()==1
        i,_,_,_,_=choice
        emitted=np.asarray(source[i])*UNITS
        assert np.linalg.norm(pos[0]-emitted)<.005
        contact=int(np.abs(t-track.touch).argmin());assert abs(t[contact]-track.touch)<.00002
        dx,dy,_=pos[contact]-pos[0]
        assert abs(dx/dy-EAST/NORTH)<.002
        wet=(t>track.touch-.00002)&(t<track.finish-.01);p=pos[wet]
        assert abs(p[:,2]-(WATER+SURFACE)*UNITS).max()<.10
        if not track.eddy:assert np.min(np.diff(p[:,1]))>.001
        assert all(ground(x/UNITS,y/UNITS)<WATER-.09 and channels(x/UNITS,y/UNITS)<1 for x,y,z in p)
        group,triangle,ui,_=anchors[i]
        evidence.append(dict(node=n.name,sourceGroup=group,triangle=triangle,flowerUV=PINK_UV[ui],
            source=pos[0].round(2).tolist(),releaseSec=round(track.release,3),contactSec=round(track.touch,3),
            landing=pos[contact].round(2).tolist(),driftEnd=p[-1].round(2).tolist(),hiddenSec=round(track.finish,3),
            ripple=verify_ripple(root.children[len(tracks)+j],n,track,origin,loop=False)))
        if track.eddy:evidence[-1]['eddy']=track.eddy.proof(p,t[wet]-track.touch)
    return evidence


def build():
    from petal_ripples import add_ripple,paint_ripple
    paint_ripple()
    anchors=blossom_anchors()
    references=next(r['refs'] for r in json.loads((PROJECT/'scene-assets.json').read_text()) if r['id']=='MoonGardenCherry')
    names=('GustEastReach','GustEastShrine','GustWestEntry','GustWestGrove')
    targets=(6,7,12,13)
    template=read_asset(GAME/'Data/Fallout4 - Meshes.ba2','meshes/effects/laserbeamloopred.nif')
    folder=STAGE/'Meshes/MoonGarden/RiverPetals';rows=[];report=[]
    for index,(reach,tree_id) in enumerate(zip(names,targets)):
        ref=next(r for r in references if r['id']==f'MoonGardenCherry{tree_id:02d}')
        rng=random.Random(9217+index)
        selected=pick(candidates(anchors,ref),rng,9)
        pocket=next((p for p in POCKETS if p.gust==reach),None)
        tracks=[BurstTrack(chosen,i,rng,pocket) for i,chosen in enumerate(selected)]
        x,y=tracks[0].lx,tracks[0].ly;origin=(x,y,WATER)
        doc=codec.from_stream(io.BytesIO(template))
        desc=next(b.vertex_desc for b in doc.blocks if isinstance(b,N.BSTriShape))
        root=N.NiNode(doc);root.name=reach;doc.roots=[root]
        bsx=N.BSXFlags(doc);bsx.name='BSX';bsx.integer_data=1;root.add_extra_data(bsx)
        root.num_children=2*len(tracks);root.reset_field('children')
        extent=[]
        for j,track in enumerate(tracks,1):
            node=N.NiNode(doc);node.name=f'{reach} petal {j:02d}';root.children[j-1]=node
            node.num_children=1;node.reset_field('children');shape=petal_shape(doc,desc,track.size,track.tint)
            shape.name=node.name+' blade';node.children[0]=shape
            extent.extend(add_motion(doc,node,track,origin,loop=False))
            ring=add_ripple(doc,desc,node,track,origin,loop=False)
            root.children[len(tracks)+j-1]=ring
            cx,cy,cz=tuple(ring.translation)
            extent.extend(((cx-16,cy-16,cz),(cx+16,cy+16,cz)))
        extent=np.asarray(extent)
        bounds=np.r_[np.floor(extent.min(axis=0)-4),np.ceil(extent.max(axis=0)+4)].astype(int).tolist()
        dest=folder/(reach+'.nif')
        with dest.open('wb') as f:codec.to_stream(doc,f)
        evidence=verify(dest,tracks,origin,anchors,world_blossoms(anchors,ref),selected)
        row=dict(id=reach,local=0x3080+index,ref=0x3180+index,mesh='MoonGarden\\RiverPetals\\'+dest.name,
                 pos=[round(q*UNITS,4) for q in origin],bounds=bounds,sourceCherry=ref['id'])
        rows.append(row);report.append(dict(id=reach,sourceRef=hex(ref['local']),tracks=evidence))
    (HERE/'gust-petals.json').write_text(json.dumps(rows,indent=2))
    (HERE/'gust-petal-check.json').write_text(json.dumps(dict(gustENE=[EAST,NORTH],durationSeconds=LENGTH,reaches=report),indent=2))
    write_manifest(HERE)
    print(f'{len(rows)} one-shot reaches, {sum(len(r["tracks"]) for r in report)} verified flower releases, {LENGTH}s including hidden endpoints')

if __name__=='__main__':build()
