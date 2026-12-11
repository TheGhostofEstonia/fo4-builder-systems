"""Use the isolated F4SE session to measure the rendered grove at rest, in a gust, and in natural wind."""
import argparse
import csv
import ctypes
import json
import math
import time
from pathlib import Path
import numpy as np
from PIL import Image,ImageChops,ImageStat
from capture import Capture,command,game,here
from motion_capture import recorder

POSE=game/'Data/F4SE/Plugins/MoonGardenWindPose.txt'
LOG=POSE.with_name('MoonGardenWind.csv')
TARGETS=json.loads((here/'forest/wind-witnesses.json').read_text())
CAMERAS={'Spruce':(45,590,-13,324,9),'Flower':(-27,530,-83,315,20),'Grass':(-61,371,-86,307,21)}
DIRECTION=np.array([.8411785,.5407576,0.])

def field():
    with LOG.open(encoding='ascii') as f:
        rows=[r for r in csv.DictReader(f) if r.get('updateMicroseconds')]
    return rows[-1]

def pose(mode):
    p=POSE.with_suffix('.tmp')
    p.write_text(mode,encoding='ascii');p.replace(POSE)
    deadline=time.monotonic()+6
    while time.monotonic()<deadline:
        r=field()
        if r['mode']==mode:
            time.sleep(.28)
            return
        time.sleep(.15)
    raise RuntimeError(f'Wind override {mode} was not acknowledged: {field()}')

def sample(t,role,duration,stem):
    dest=t.out/(stem+'.csv')
    rel=dest.resolve().relative_to(game).as_posix()
    t.client.console(f'cgf "MoonGardenMotionProbe.Sample" {TARGETS[role]["local"]} "{role}" "{rel}" {duration:.2f}')
    return dest

def vectors(path,role):
    groups={}
    with path.open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            if not r.get('scale'):continue
            matrix=np.array([float(r[f'r{i}{j}']) for i in range(3) for j in range(3)]).reshape(3,3).T
            groups.setdefault(round(float(r['seconds']),5),{})[r['node']]=(matrix*float(r['scale']),np.array([float(r[k]) for k in 'xyz']))
    def point(node,xyz):return node[1]+node[0]@xyz
    out=[]
    for seconds,nodes in sorted(groups.items()):
        data={}
        for part in ('tip','base'):
            w=TARGETS[role][part]
            if role=='Spruce':
                if w['shape'] not in nodes:break
                p=point(nodes[w['shape']],w['point'])
            else:
                root='GroveRoot';bend='Wind'+role+'01'
                if root not in nodes or bend not in nodes:break
                p=(1-w['weight'])*point(nodes[root],w['point'])+w['weight']*point(nodes[bend],w['point'])
            data[part]=p
        if len(data)==2:out.append((seconds,data))
    if len(out)<2:raise ValueError(f'No complete {role} anchor and tip samples in {path}')
    return out

def movement(out,role):
    series=[vectors(out/f'{role}-{mode}.csv',role) for mode in ('still','strong','natural')]
    extent={}
    for part in ('tip','base'):
        values=[np.array([s[1][part] for s in g]) for g in series]
        delta=values[1].mean(axis=0)-values[0].mean(axis=0)
        natural=np.linalg.norm(values[2][:,None]-values[2],axis=2).max()
        extent[part]={'strongMinusStillXYZ':delta.round(4).tolist(),
            'downwindUnits':round(float(delta@DIRECTION),4),'naturalRangeUnits':round(float(natural),4),
            'stillPosition':values[0].mean(axis=0).round(4).tolist()}
    # Compare matched shots as actually rendered. Exclude the transient desktop notification,
    # and keep the natural fixed-camera change as a control for incidental effects.
    frames=[Image.open(out/f'{role}-{k}.jpg').convert('L') for k in ('still','still-repeat','strong','strong-repeat')]
    w,h=frames[0].size
    box=(int(.26*w),int(.24*h),int(.73*w),int(.75*h))
    a,b,c,d=[np.asarray(im.crop(box)).astype(float) for im in frames]
    signal=np.abs((a+b-c-d)/2)
    noise=np.maximum(np.abs(a-b),np.abs(c-d))
    changed=(signal>np.maximum(5,2*noise))
    return {'nativeMesh':TARGETS[role],'derivedFrom':'live Hydra node world matrices and exported native vertices / skin weights',
        'sampleCounts':[len(s) for s in series],**extent,'renderedCrop':box,'pixelsChangedAboveControl':int(np.sum(changed)),
        'fractionChangedAboveControl':round(float(changed.mean()),5),
        'anchorStable':np.linalg.norm(extent['base']['strongMinusStillXYZ'])<.07 and extent['base']['naturalRangeUnits']<.07,
        'movesDownwind':extent['tip']['downwindUnits']>.10,'naturalMotion':extent['tip']['naturalRangeUnits']>.065}

def film(t,movie,seconds):
    proc=recorder(t,movie,seconds)
    try:
        while proc.poll() is None:
            if t.user.GetForegroundWindow()!=t.window:raise RuntimeError('Game lost foreground during grove recording')
            time.sleep(.22)
        if proc.returncode:raise RuntimeError(f'Grove recording failed: {proc.returncode}')
    finally:
        if proc.poll() is None:proc.communicate(input=b'q\n',timeout=6)

def run(out,roles,seconds):
    t=Capture(out);c=t.client
    assert c.call('inspect',kind='scene')['cell']['name']=='Garden of the Moon'
    assert POSE.with_name('MoonGardenWindProbe.flag').is_file() and (game/'Data/Scripts/MoonGardenMotionProbe.pex').is_file()
    original=POSE.read_bytes() if POSE.is_file() else None
    pos=c.call('inspect',kind='scene')['position']
    angles=[float(command(c,'player.getangle '+axis)[-1].split('>>')[-1]) for axis in ('z','x')]
    oldnoclip='on' in ' '.join(command(c,'tcl')).lower().split('->')[-1].strip().split()
    if oldnoclip:c.console('tcl')
    try:
        for role in roles:
            t.face(*CAMERAS[role])
            for mode in ('still','strong'):
                pose(mode)
                sample(t,role,1.20,role+'-'+mode)
                t.frame(role+'-'+mode);time.sleep(.32);t.frame(role+'-'+mode+'-repeat')
                time.sleep(1.05)
            measured=[vectors(out/f'{role}-{m}.csv',role) for m in ('still','strong')]
            ends=[np.mean([q[1]['tip'] for q in rows],axis=0) for rows in measured]
            print(role,'held displacement',(ends[1]-ends[0]).round(3),flush=True)
        t.face(*CAMERAS['Spruce'])
        pose('natural')
        # All three nearby references stay loaded throughout the natural grove shot.
        started=field()
        uptime=ctypes.windll.kernel32.GetTickCount64()
        for role in roles:sample(t,role,seconds-1,role+'-natural')
        movie=out/'Northern-grove-natural.mp4'
        film(t,movie,seconds)
        t.frame('Northern-grove')
        ended=field()
        if 'Flower' in roles:
            t.face(*CAMERAS['Flower'])
            # Start on the rising edge while still leaving two seconds of gentle motion.
            until=time.monotonic()+44
            while time.monotonic()<until:
                v=field();s=float(v['gardenSeconds'])
                events=[146*n+t for n in range(int(s//146),int(s//146)+2) for t in (7,42,84,115)]
                if any(-.5<=a-s<=2.4 for a in events):break
                time.sleep(.25)
            sample(t,'Flower',10.6,'Moonbells-natural-clip')
            film(t,out/'Moonbells-natural.mp4',12);t.frame('Moonbells-natural')
        evidence={r:movement(out,r) for r in roles}
        (out/'grove-wind-verification.json').write_text(json.dumps({'session':c.instance,'naturalStart':started,
            'uptimeAtVideoStart':uptime,'naturalEnd':ended,'subjects':evidence},indent=2))
        for role,r in evidence.items():print(role,r['tip'],r['anchorStable'],r['fractionChangedAboveControl'],flush=True)
    finally:
        if original is None:POSE.unlink(missing_ok=True)
        else:POSE.write_bytes(original)
        t.face(pos['x'],pos['y'],pos['z'],*angles)
        if not oldnoclip:c.console('tcl')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('out',type=Path)
    parser.add_argument('--roles',nargs='+',choices=TARGETS,default=list(TARGETS))
    parser.add_argument('--seconds',type=int,default=13)
    args=parser.parse_args();run(args.out.resolve(),args.roles,args.seconds)
