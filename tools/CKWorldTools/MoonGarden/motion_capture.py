"""Record live cherry/river close-ups and measure their actual rendered-node transforms."""
import argparse
from collections import Counter,defaultdict
import csv
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import shutil
import subprocess
import time

import numpy as np
from capture import Capture,command,game,here
from game_test.plugin_records import records

CAMERAS={'Cherry':(14,-2699,277,319.64,-5.36),'River':(-697,-1750,-57,270,28)}


def placed_id(subject):
    rows=list(records(game/'Data/MoonGarden.esp',{b'STAT',b'MSTT',b'REFR'}))
    if subject=='Cherry':
        return next(r.form_id&0xffffff for r in rows if dict(r.subs()).get(b'EDID')==b'MoonGardenCherry01\0')
    model=next(r.form_id for r in rows if dict(r.subs()).get(b'MODL',b'').lower().endswith(b'riverpetals\\west02.nif\0'))
    refs=[r.form_id&0xffffff for r in rows if r.signature==b'REFR' and int.from_bytes(dict(r.subs())[b'NAME'],'little')==model]
    assert len(refs)==1,refs
    return refs[0]


def recorder(t,path,duration):
    tool=shutil.which('ffmpeg') or 'D:/PSHAnalysisTools/python/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe'
    assert Path(tool).is_file()
    xy=wintypes.POINT();rect=wintypes.RECT()
    t.user.GetClientRect(t.window,ctypes.byref(rect));t.user.ClientToScreen(t.window,ctypes.byref(xy))
    assert t.user.GetForegroundWindow()==t.window
    args=[tool,'-hide_banner','-loglevel','error','-y','-f','gdigrab','-framerate','24','-draw_mouse','0',
          '-offset_x',str(xy.x),'-offset_y',str(xy.y),'-video_size',f'{rect.right}x{rect.bottom}',
          '-i','desktop','-t',str(duration),'-an','-vf','scale=1440:-2','-pix_fmt','yuv420p',
          '-c:v','libx264','-preset','veryfast','-crf','17','-movflags','+faststart',str(path)]
    return subprocess.Popen(args,stdin=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)


def capture(out,subject,camera,duration,stem):
    t=Capture(out);c=t.client
    assert c.call('inspect',kind='scene')['cell']['name']=='Garden of the Moon'
    local=placed_id(subject)
    if not (game/'Data/Scripts/MoonGardenMotionProbe.pex').is_file():raise RuntimeError('Launch playtest.py with --motion')
    path=out/(stem+'.csv');movie=out/(stem+'.mp4')
    if path.exists() or movie.exists():raise FileExistsError('Choose a new --name for a repeated recording')
    assert path.resolve().is_relative_to(game)
    state=c.call('inspect',kind='scene');pos=state['position']
    angles=[float(command(c,'player.getangle '+axis)[-1].split('>>')[-1]) for axis in ('z','x')]
    lines=' '.join(command(c,'tcl')).lower()
    already_off='on' in lines.split('->')[-1].strip().split()
    if already_off:c.console('tcl')
    proc=None
    try:
        t.face(*camera)
        t.frame(stem)
        relative=path.resolve().relative_to(game).as_posix()
        proc=recorder(t,movie,duration)
        c.console(f'cgf "MoonGardenMotionProbe.Sample" {local} "{subject}" "{relative}" {duration-1:.1f}')
        end=time.monotonic()+duration
        while proc.poll() is None and time.monotonic()<end:
            if t.user.GetForegroundWindow()!=t.window:raise RuntimeError('The test window lost focus during capture')
            time.sleep(.25)
        # A busy desktop can deliver fewer capture frames per second. Ask ffmpeg
        # to finish its container at the wall-time limit instead of killing its muxer.
        if proc.poll() is None:proc.communicate(input=b'q\n',timeout=20)
        if proc.returncode!=0 or movie.stat().st_size<16384:raise RuntimeError('No usable game video was written')
        t.frame(stem+'-end')
        if not path.is_file():raise RuntimeError('Video saved; no Hydra transform log was written')
    finally:
        if proc and proc.poll() is None:
            try:proc.communicate(input=b'q\n',timeout=8)
            except (subprocess.TimeoutExpired,ValueError):proc.terminate();proc.wait(timeout=8)
        t.face(pos['x'],pos['y'],pos['z'],*angles)
        if not already_off:c.console('tcl')


def motion_report(path,subject):
    with path.open(encoding='utf-8-sig',newline='') as f:
        rows=list(csv.DictReader(f))
    groups=defaultdict(list)
    for r in rows:
        if r.get('scale') is None:continue
        groups[r['node']].append({k:float(v) for k,v in r.items() if k!='node'})
    if not groups:raise ValueError('The probe did not observe a loaded node')
    repeat={}
    for name,g in groups.items():
        if name=='Trunk_Wood':continue
        poses=Counter(tuple(r[k] for k in ('x','y','z','r00','r01','r02')) for r in g)
        repeat[name]=round(poses.most_common(1)[0][1]/len(g),3)
    result={'subject':subject,'source':'Hydra GetNodeWorldTransform in the running Fallout 4 scene',
            'samplesByNode':{k:len(v) for k,v in groups.items()},'mostRepeatedPoseFraction':repeat}
    if subject=='Cherry':
        tip=json.loads((here/'botany/wind-readback.json').read_text())['camera']
        complete='r22' in groups['Trunk_Wood'][0]
        def coords(group,vertex):
            arr=[]
            for r in groups[group]:
                if complete:
                    m=np.array([r[f'r{i}{j}'] for i in range(3) for j in range(3)]).reshape(3,3)
                    # Hydra exposes the three stored basis vectors as rows.
                    arr.append(np.array([r[k] for k in 'xyz'])+m.T@vertex*r['scale'])
                else:
                    row=np.array([r[k] for k in ('r00','r01','r02')])
                    arr.append([r['x']+row@vertex*r['scale']])
            if len(arr)<4:raise ValueError('Too few transform samples for '+group)
            p=np.array(arr)
            return float(np.linalg.norm(p[:,None]-p,axis=-1).max())
        anchor=coords('Trunk_Wood',np.zeros(3));travel=coords(tip['group'],tip['meshPoint'])
        orientation={name:max(np.ptp([r[k] for r in g]) for k in ('r00','r01','r02'))
                     for name,g in groups.items()}
        result.update(blossomVertex=tip['vertex'],tipTravelUnits=round(travel,3),trunkTravelUnits=round(anchor,4),
                      positionMeasurement='world XYZ' if complete else 'world X (lower bound on 3D travel)',
                      worldRotationRowRange={s:round(float(v),5) for s,v in orientation.items()})
        result['passed']=bool(travel>3 and anchor<.15 and orientation['Bough02']>.002 and
                              orientation['Trunk_Wood']<.001 and max(repeat.values())<.18)
    else:
        runs=[]
        contact=-40.70
        for node,samples in groups.items():
            for start,r in enumerate(samples):
                if r['z']<contact+4 or r['scale']<.3:continue
                sequence=[]
                for v in samples[start+1:]:
                    if v['seconds']-r['seconds']>12 or v['scale']<.3:break
                    if abs(v['z']-contact)>.90:
                        if sequence:break
                        continue
                    if sequence and v['y']<sequence[-1]['y']-.3:break
                    sequence.append(v)
                if len(sequence)<3:continue
                a,b=sequence[0],sequence[-1];dist=b['y']-a['y'];dt=b['seconds']-a['seconds']
                if dist<22 or dt<1:continue
                runs.append(dict(node=node,secondsFrom=r['seconds'],touchdownBy=a['seconds'],floatUntil=b['seconds'],
                                 heightBeforeUnits=r['z']-contact,downstreamUnits=dist,driftUnitsPerSecond=dist/dt,
                                 floatMaxDeviationUnits=max(abs(v['z']-contact) for v in sequence)))
        # A given petal can supply several nearby airborne sample origins for one touchdown.
        best={}
        for r in sorted(runs,key=lambda v:v['heightBeforeUnits']):best[r['node']]=r
        result['observedLandings']=list(best.values())
        result['passed']=bool(best and max(repeat.values())<.18)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out',type=Path);parser.add_argument('subject',choices=('cherry','river'))
    parser.add_argument('--camera',type=float,nargs=5,metavar=('X','Y','Z','Yaw','Pitch'))
    parser.add_argument('--seconds',type=int);parser.add_argument('--name')
    parser.add_argument('--analyze-only',action='store_true')
    args=parser.parse_args();subject=args.subject.title();stem=args.name or ('Cherry-wind' if subject=='Cherry' else 'River-petals')
    assert Path(stem).name==stem
    if not args.analyze_only:
        capture(args.out,subject,args.camera or CAMERAS[subject],args.seconds or (13 if subject=='Cherry' else 17),stem)
    result=motion_report(args.out/(stem+'.csv'),subject)
    (args.out/(stem+'-motion.json')).write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
    if not result['passed']:raise RuntimeError('Rendered transform acceptance failed')

if __name__=='__main__':main()
