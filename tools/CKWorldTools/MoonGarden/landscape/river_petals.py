"""Bake non-colliding cherry petals into independent looping reaches of MoonGarden's rivers.

Run with Blender's bundled Python. The mesh controller owns flutter, contact and advection.
Coordinates are in metres until keyed on a native NIF node in Creation Kit units.
"""
import io
import json
import math
import random
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from garden import UNITS, WATER, channels, ground, west_x, east_x, south_y, fork_y
from bank_eddies import POCKETS,BankOrbit,write_manifest

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
GAME = PROJECT.parents[2]
STAGE = PROJECT / 'stage/Data'
sys.path.insert(0, str(GAME / 'Tools/BlenderEffectWorkshop/fo4_effect_workshop'))
import native
codec = native.dependencies(GAME)
from nifgen.formats.nif import classes as N
from ba2_assets import read_asset

# The ripple companion is 1.6 units above native water; the lowest cupped edge
# needs a further fraction of a unit to stay visible at shallow viewing angles.
SURFACE = (1.6 + .40) / UNITS
PATHS = {
    'West': (west_x, True, (-37, -25, -12, 1, 15, 27)),
    'East': (east_x, True, (-38, -27, -16, -3, 10, 23)),
    'South': (south_y, False, (-10.0, 3.1)),
    'Fork': (fork_y, False, (-10.2, 3.9)),
}
TEXTURE = r'Textures\MoonGarden\RiverPetal.dds'


def paint():
    """Local pigment, fold shadows, and forked veins spanning the actual petal UV."""
    w = 256
    y,x = np.indices((w,w))
    u,v = (x+.5)/w*2-1, (y+.5)/w
    root = np.exp(-v*5)
    ridge = u - .11*np.sin(4*v)
    mid = np.exp(-(ridge/.055)**2)
    vein = np.zeros_like(u)
    for i in range(1,7):
        direction = v-.105*i-.29*np.abs(ridge)**.73
        vein += np.exp(-(direction/.010)**2)*np.minimum(abs(ridge)*8,1)
    blush = np.exp(-((u+.42)/.55)**2 - ((v-.42)/.58)**2)
    rim = np.clip((abs(u)-.74)*3.9,0,1)
    rng = np.random.default_rng(411)
    grain = rng.normal(0,1.3,u.shape)
    rgb = np.stack((241-42*root+7*rim, 169-92*root-21*blush+36*v,
                    197-56*root-12*blush+25*v),axis=-1)
    rgb += (4*mid-4*vein+grain)[...,None]
    bgr = np.uint8(np.clip(rgb,0,255))[:,:,::-1].copy()
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp)/'RiverPetal.tga'
        image.write_bytes(struct.pack('<BBBHHBHHHHBB',0,0,2,0,0,0,0,0,w,w,24,0x20)+bgr.tobytes())
        out = STAGE/'Textures/MoonGarden'
        subprocess.run([str(GAME/'Tools/TextureWorkshop/materials49/tools/texconv.exe'),
                        '-nologo','-y','-f','BC7_UNORM_SRGB','-o',str(out),str(image)],check=True,
                       stdout=subprocess.DEVNULL)


def petal_shape(doc, descriptor, size, tint):
    """A subtly asymmetric cupped blade, tapered claw and two shallowly notched lobes."""
    shape = N.BSTriShape(doc)
    shape.name = 'Sakura blade'
    shape.vertex_desc = descriptor
    shader=N.BSEffectShaderProperty(doc);shader.source_texture=TEXTURE
    shader.shader_flags_1=1<<31;shader.shader_flags_2=(1<<5)|(1<<4)|1
    shader.base_color.r=shader.base_color.g=shader.base_color.b=shader.base_color.a=1
    shader.base_color_scale=.82;shader.lighting_influence=26;shader.texture_clamp_mode=0
    # A Fallout geometry owns its mutable shader/render-pass state; only the DDS is shared.
    shape.shader_property = shader
    cols,rows = 9,13
    shape.num_vertices = cols*rows
    shape.num_triangles = (cols-1)*(rows-1)*2
    shape.data_size = shape.num_vertices*24 + shape.num_triangles*6
    shape.reset_field('vertex_data'); shape.reset_field('triangles')
    lengths = []
    for j in range(rows):
        t = j/(rows-1)
        width = .30*(.10+.90*math.sin(math.pi*t*.93)**.67)*(.53+.58*math.sqrt(t))
        for i in range(cols):
            u = 2*i/(cols-1)-1
            k = j*cols+i
            p = shape.vertex_data[k]
            sx = size*(u*width*(1+.07*u)+.033*math.sin(t*math.pi*1.1))
            sy = size*(t-.48-(.10*math.exp(-(u/.28)**2)+.18*abs(u)**3)*t**4)
            sz = size*(.048*u*u+.035*(t-.38)**2+.017*u*t)
            p.vertex.x,p.vertex.y,p.vertex.z = sx,sy,sz
            p.normal.x,p.normal.y,p.normal.z = -.13*u,0,math.sqrt(1-(.13*u)**2)
            p.tangent.x,p.tangent.y,p.tangent.z = 1,0,0
            p.bitangent_x,p.bitangent_y,p.bitangent_z = 0,1,0
            p.uv.u,p.uv.v = (u+1)*.5,t
            p.vertex_colors.r,p.vertex_colors.g,p.vertex_colors.b,p.vertex_colors.a = *tint,255
            lengths.append(math.sqrt(sx*sx+sy*sy+sz*sz))
            if j<rows-1 and i<cols-1:
                for off,ids in enumerate(((k,k+1,k+cols+1),(k,k+cols+1,k+cols))):
                    tri=shape.triangles[2*(j*(cols-1)+i)+off]
                    tri.v_1,tri.v_2,tri.v_3=ids
    shape.bounding_sphere.radius = max(lengths)+.1
    return shape


def rotation(roll,pitch,yaw):
    cr,sr = math.cos(roll/2),math.sin(roll/2)
    cp,sp = math.cos(pitch/2),math.sin(pitch/2)
    cy,sy = math.cos(yaw/2),math.sin(yaw/2)
    return (cr*cp*cy+sr*sp*sy, sr*cp*cy-cr*sp*sy,
            cr*sp*cy+sr*cp*sy, cr*cp*sy-sr*sp*cy)


class Drift:
    def __init__(self, path, station, randomizer, slot, count, showcase):
        self.curve, self.vertical, _ = PATHS[path]
        r = randomizer
        self.station = station
        self.s = station+r.uniform(-.50,.50)
        self.lane = (r.uniform(.35,.91) if showcase else
                     r.uniform(-.80,.80) if self.vertical else r.uniform(-.30,.30))
        self.fall = r.uniform(3.2,4.4)
        self.drift = r.uniform(16.0,23.5) if self.vertical else r.uniform(14,18)
        self.speed = r.uniform(.28,.39) if self.vertical else r.uniform(.20,.25)
        self.h = r.uniform(1.05,2.60)
        self.yaw = r.uniform(-math.pi,math.pi)
        self.twist = r.choice((-1,1))*r.uniform(.9,1.8)
        self.seed = r.uniform(0,2*math.pi)
        self.period = self.fall+self.drift+1.6
        self.offset = self.period*((slot+.2+r.uniform(-.08,.08))/count)
        self.size = r.uniform(2.7,4.05)

    def xy(self,s,lane):
        transverse = self.curve(s)+lane
        return (transverse,s) if self.vertical else (s,transverse)

    def state(self,t):
        t = 0 if t>self.period-.58 else t
        f = max(0,1-t/self.fall)
        d = max(0,min(self.drift+.9,t-self.fall))
        # A stronger apparent cross-current during descent dies away on contact.
        s = self.s+self.speed*d + f*(.29*math.sin(5.4*t+self.seed)-.15)
        lane = self.lane+f*(.31*math.sin(3.7*t+self.seed)+.26)
        lane += .073*(math.sin(.88*d+self.seed)-math.sin(self.seed))
        x,y = self.xy(s,lane)
        # Tilt settles over the first half-second, leaving small surface rolls.
        z = SURFACE + self.h*f**1.05 + .0013*math.sin(3*d+self.seed)*min(d,1)
        roll = f*(.95*math.sin(4.4*t+self.seed))+.047*math.sin(2.9*d+self.seed)*(1-f)
        pitch = f*(.51*math.cos(3.9*t+self.seed))+.024*math.sin(1.8*d+self.seed)*(1-f)
        yaw = self.yaw + self.twist*min(t,self.fall)+.14*d+.18*math.sin(.76*d)
        scale = max(.0001,min(1,t/.42,(self.fall+self.drift+.83-t)/.83))
        return (x,y,WATER+z),rotation(roll,pitch,yaw),scale

    def timeline(self):
        stops = set(np.arange(0,self.fall,.12)) | set(np.arange(self.fall,self.period,.32))
        stops.update((0,.42,self.fall,self.fall+self.drift,self.fall+self.drift+.83,
                      self.period-.62,self.period-.55,self.period))
        times = {round((float(t)-self.offset)%self.period,7) for t in stops}
        return sorted(times | {0.,self.period})


class EddyDrift(Drift):
    def __init__(self,path,station,rng,slot,pocket):
        super().__init__(path,station,rng,slot,4,False)
        x=pocket.x-pocket.side*(pocket.radius+.34+.14*slot)
        self.s=pocket.y-1.11-.13*slot
        self.lane=x-self.curve(self.s)
        self.eddy=BankOrbit(pocket,(x,self.s),slot)
        self.drift=self.eddy.total
        self.period=self.fall+self.drift+1.6
        self.offset=self.period*(slot+.24)/4

    def state(self,t):
        point,rotation,scale=super().state(t)
        if self.fall<=t<=self.period-.58:
            x,y=self.eddy.xy(t-self.fall)
            point=(x,y,point[2])
        return point,rotation,scale


def vec(obj,v):
    obj.x,obj.y,obj.z = v


def add_motion(doc,node,trajectory,origin,*,loop=True):
    ctl = N.NiTransformController(doc)
    ctl.flags,ctl.frequency,ctl.start_time,ctl.stop_time = (72 if loop else 76),1.,0.,trajectory.period
    ctl.target = node; node.controller = ctl
    ip = N.NiTransformInterpolator(doc); data = N.NiTransformData(doc)
    ctl.interpolator = ip; ip.data = data
    times = trajectory.timeline()
    for g in (data.translations,data.scales):
        g.num_keys=len(times);g.interpolation=1;g.reset_field('keys')
    data.num_rotation_keys=len(times);data.rotation_type=1;data.reset_field('quaternion_keys')
    track = []
    lastq = None
    for i,t in enumerate(times):
        p,q,scale = trajectory.state((t+trajectory.offset)%trajectory.period if loop else t)
        local = tuple(UNITS*(a-b) for a,b in zip(p,origin))
        if lastq and sum(a*b for a,b in zip(q,lastq))<0:q=tuple(-v for v in q)
        lastq=q
        pos = data.translations.keys[i];pos.time=t;vec(pos.value,local)
        rot = data.quaternion_keys[i];rot.time=t;rot.value.w,rot.value.x,rot.value.y,rot.value.z=q
        s = data.scales.keys[i];s.time=t;s.value=scale
        if not i:
            vec(node.translation,local);node.scale=scale
        track.append(local)
    return track


def build():
    from petal_ripples import add_ripple,paint_ripple
    paint()
    paint_ripple()
    template = read_asset(GAME/'Data/Fallout4 - Meshes.ba2','meshes/effects/laserbeamloopred.nif')
    folder = STAGE/'Meshes/MoonGarden/RiverPetals'
    folder.mkdir(exist_ok=True,parents=True)
    rows=[];report=[]
    for path,(_,vertical,stations) in PATHS.items():
        for ix,station in enumerate(stations,1):
            doc=codec.from_stream(io.BytesIO(template))
            layout=next(b.vertex_desc for b in doc.blocks if type(b).__name__=='BSTriShape')
            root=N.NiNode(doc);root.name=path+' current';doc.roots=[root]
            bsx=N.BSXFlags(doc);bsx.name='BSX';bsx.integer_data=1;root.add_extra_data(bsx)
            reach=f'{path}{ix:02d}'
            rng=random.Random(3109+1000*list(PATHS).index(path)+ix)
            showcase=reach=='West02'
            n=12 if showcase else 7 if vertical else 5
            pocket=next((p for p in POCKETS if p.reach==reach),None)
            count=n+4 if pocket else n
            root.num_children=count*2;root.reset_field('children')
            track=[];tracks=[]
            for slot in range(count):
                drift=(Drift(path,station,rng,slot,n,showcase) if slot<n else
                       EddyDrift(path,station,rng,slot-n,pocket))
                origin=(*drift.xy(station,0),WATER)
                node=N.NiNode(doc);node.name=f'{reach} petal {slot+1:02d}';root.children[slot]=node
                node.num_children=1;node.reset_field('children')
                tint=(255,rng.randrange(202,249),rng.randrange(224,255))
                node.children[0]=petal_shape(doc,layout,drift.size,tint)
                track.extend(add_motion(doc,node,drift,origin))
                ring=add_ripple(doc,layout,node,drift,origin,loop=True)
                root.children[count+slot]=ring
                cx,cy,cz=tuple(ring.translation)
                track.extend(((cx-16,cy-16,cz),(cx+16,cy+16,cz)))
                tracks.append(drift)
            arr=np.array(track)
            obnd=[*np.floor(arr.min(axis=0)-4).astype(int).tolist(),
                  *np.ceil(arr.max(axis=0)+4).astype(int).tolist()]
            dst=folder/(reach+'.nif')
            with dst.open('wb') as f:codec.to_stream(doc,f)
            rows.append(dict(id='RiverPetals'+reach,mesh='MoonGarden\\RiverPetals\\'+dst.name,
                             bounds=obnd,pos=[round(q*UNITS,4) for q in origin]))
            verify(dst,tracks,origin,report)
    (HERE/'river-petals.json').write_text(json.dumps(rows,indent=2))
    report_path=HERE/'river-petal-tracks.json'
    report_path.write_text(json.dumps(report,indent=2))
    write_manifest(HERE)
    print(f'{len(rows)} reaches, {sum(len(s["tracks"]) for s in report)} independent petals. {report_path}')


def verify(path,tracks,origin,report):
    """Read the actual native key streams back; test seam, bottom clearance, and downstream direction."""
    with path.open('rb') as f:doc=codec.from_stream(f)
    root=doc.roots[0]
    from petal_ripples import verify_ripple
    assert len(root.children)==2*len(tracks) and root.extra_data_list[0].integer_data==1
    assert len({id(node.children[0].shader_property) for node in root.children})==len(root.children)
    reaches=[]
    for i,(node,m) in enumerate(zip(root.children,tracks)):
        ctl=node.controller;data=ctl.interpolator.data
        assert ctl.target is node and int(ctl.flags)==72 and abs(float(ctl.stop_time)-m.period)<.00001
        assert node.children[0].shader_property.source_texture==TEXTURE
        xyz=np.array([(k.value.x,k.value.y,k.value.z) for k in data.translations.keys])+np.array(origin)*UNITS
        assert np.max(abs(xyz[0]-xyz[-1]))<.001
        keys=np.array([k.time for k in data.translations.keys])
        assert np.all(np.diff(keys)>0)
        drift=(keys+m.offset)%m.period
        wet=(drift>=m.fall+.001)&(drift<=m.fall+m.drift)
        wet[-1]=False # Playback wraps to the identical first sample.
        pts=xyz[wet];times=drift[wet].argsort();pts=pts[times]
        if not hasattr(m,'eddy'):
            assert np.all(np.diff(pts[:,1 if m.vertical else 0])>0)
        assert np.max(abs(pts[:,2]-(WATER+SURFACE)*UNITS)) < .12
        assert all(ground(x/UNITS,y/UNITS)<WATER-.09 and channels(x/UNITS,y/UNITS)<.9 for x,y,_ in pts)
        contact=int(np.abs(drift-m.fall).argmin())
        assert abs(drift[contact]-m.fall)<.00002
        assert np.max(xyz[:,2])>WATER*UNITS+65
        reaches.append(dict(node=node.name,period=round(m.period,3),touchdownAt=round(float(keys[contact]),3),
                            landing=[round(float(v),3) for v in xyz[contact]],
                            lastFloating=[round(float(v),3) for v in pts[-1]],
                            gameUnitsPerSecond=round(m.speed*UNITS,2),sizeUnits=round(m.size,3),
                            ripple=verify_ripple(root.children[len(tracks)+i],node,m,origin,loop=True)))
        if hasattr(m,'eddy'):
            reaches[-1]['eddy']=m.eddy.proof(pts,drift[wet][times]-m.fall)
    report.append(dict(reach=path.stem,tracks=reaches))


if __name__=='__main__':build()
