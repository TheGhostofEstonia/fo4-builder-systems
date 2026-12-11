"""Reopen the delivered NIF; evaluate native transforms, bounds and a camera-facing blossom."""
from pathlib import Path
import hashlib
import json
import math
import os
import sys

import numpy as np

here=Path(__file__).resolve().parent
addons=Path(os.environ['APPDATA'])/'Blender Foundation/Blender'
sys.path.append(str(sorted(addons.glob('*/scripts/addons/io_scene_niftools/dependencies'),reverse=True)[0]))
from nifgen.formats.nif import NifFile,classes as N


def rotation(q):
    w,x,y,z=(float(getattr(q,k)) for k in 'wxyz')
    return np.array([[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],
                     [2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],
                     [2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]])


def verify():
    path=here.parent/'stage/Data/Meshes/MoonGarden/FloweringCherry.nif'
    with path.open('rb') as f:doc=NifFile.from_stream(f)
    root=doc.roots[0]
    assert root.controller is None
    collision=next(b.binary_data for b in doc.blocks if isinstance(b,N.BhkPhysicsSystem))
    branches=[b for b in doc.blocks if isinstance(b,N.NiTransformController)]
    assert len(branches)==16 and all(b.target.controller is b for b in branches)
    samples=len(branches[0].interpolator.data.quaternion_keys)
    shapes=[s for s in doc.blocks if isinstance(s,N.BSTriShape)]
    assert len({id(s.shader_property) for s in shapes})==len(shapes)
    alpha=[s.alpha_property for s in shapes if s.alpha_property]
    assert len({id(a) for a in alpha})==len(alpha)
    verts={s.name:np.array([tuple(v.vertex) for v in s.vertex_data]) for s in shapes}
    def pose(n,frame,rotation_parent,position_parent):
        trans=np.array(tuple(n.translation))
        if n.controller:
            c=n.controller;keys=c.interpolator.data.quaternion_keys
            assert tuple(c.interpolator.transform.translation)==tuple(n.translation)
            assert abs(float(keys[-1].time)-c.stop_time)<1e-4
            rot=rotation(keys[frame].value) if frame is not None else np.eye(3)
        else:rot=np.eye(3)
        pos=position_parent+rotation_parent@trans
        mat=rotation_parent@rot
        if isinstance(n,N.BSTriShape):yield n.name,verts[n.name]@mat.T+pos
        else:
            for child in n.children:yield from pose(child,frame,mat,pos)
    def evaluate(frame):return dict(pose(root,frame,np.eye(3),np.zeros(3)))
    bind=evaluate(None);first=evaluate(0);lo=np.full(3,np.inf);hi=-lo
    extent=0.;closed=0.
    for frame in range(samples):
        m=evaluate(frame)
        assert np.array_equal(m['Trunk_Wood'],bind['Trunk_Wood'])
        for name,points in m.items():
            lo=np.minimum(lo,points.min(0));hi=np.maximum(hi,points.max(0))
            extent=max(extent,np.linalg.norm(points-bind[name],axis=1).max())
            if frame==samples-1:closed=max(closed,np.linalg.norm(points-first[name],axis=1).max())
    assert 4<extent<45 and closed<.01
    ref=next(r for r in json.loads((here.parent/'scene-assets.json').read_text()) if r['id']=='MoonGardenCherry')['refs'][0]
    z=ref['rot'][2];c,s=math.cos(z),math.sin(z)
    world=np.array([[c,s,0],[-s,c,0],[0,0,1]])*ref['scale']
    entry=np.array([0,-2800,0]);origin=np.array(ref['pos'])
    front=entry-origin;front[2]=0;front/=np.linalg.norm(front)
    candidates=[]
    for name,vs in bind.items():
        if not name.startswith('Spray') or not name.endswith('_Blossoms'):continue
        points=vs@world.T+origin
        for idx in np.flatnonzero((points[:,2]>235)&(points[:,2]<415)):
            candidates.append((float((points[idx]-origin)@front),name,int(idx)))
    _,name,idx=max(candidates)
    endpoint=bind[name][idx]@world.T+origin
    camera=endpoint+160*front+np.array((0,0,-15))
    d=endpoint-camera;angle=math.degrees(math.atan2(d[0],d[1]))%360
    arcs=np.array([evaluate(i)[name][idx]@world.T+origin for i in range(samples)])
    sweep=np.linalg.norm(arcs[:,None]-arcs,axis=-1).max()
    report={'periodSeconds':float(branches[0].stop_time),'samples':samples,'baseBounds':[*np.floor(lo-1).astype(int).tolist(),*np.ceil(hi+1).astype(int).tolist()],
        'geometryPoseMaxDisplacementUnits':round(float(extent),3),'seamErrorUnits':round(float(closed),7),
        'havokPayloadSHA256':hashlib.sha256(collision).hexdigest(),
        'camera':{'reference':ref['id'],'group':name,'vertex':idx,'meshPoint':verts[name][idx].tolist(),'target':endpoint.round(2).tolist(),
            'eye':camera.round(2).tolist(),'yaw':round(angle,2),'pitch':-5.36,'tipTravelPeakToPeakUnits':round(float(sweep),3)}}
    print(json.dumps(report,indent=2));(here/'wind-readback.json').write_text(json.dumps(report,indent=2))

if __name__=='__main__':verify()
