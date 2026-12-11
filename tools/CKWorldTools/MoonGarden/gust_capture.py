"""Verify naturally triggered world petals in an already running, owned MoonGarden test."""
import argparse
from collections import defaultdict
import csv
import ctypes
import json
import math
from pathlib import Path
import shutil
import subprocess
import time

from capture import Capture,command,game,here
from motion_capture import recorder
from installation import transact,rollback
from gust_showcase import BOUGH,WATER,Showcase,cut_showcase

REACHES=('GustEastReach','GustEastShrine','GustWestEntry','GustWestGrove')
TRACE=game/'Data/F4SE/Plugins/MoonGardenWind.csv'
GET_TICKS=ctypes.windll.kernel32.GetTickCount64
GET_TICKS.restype=ctypes.c_ulonglong

def expected():
    d=json.loads((here/'landscape/gust-petal-check.json').read_text())
    return {t['node']:t for reach in d['reaches'] for t in reach['tracks']}

def groups(path):
    results=defaultdict(list)
    if path.exists():
        with path.open(newline='',encoding='utf-8-sig') as f:
            for row in csv.DictReader(f):
                try:r={k:float(row[k]) for k in ('seconds','x','y','z','scale')}
                except (KeyError,ValueError,TypeError):continue # still-appending Papyrus batch
                results[row['node']].append(r)
    return results

def bursts(samples,track):
    rises=[];runs=[];start=None;quiet=None
    for i,r in enumerate(samples):
        if r['scale']<=.02:
            if start is not None:
                runs.append((start,i,quiet));start=None
            if i==0 or samples[i-1]['scale']>.02:quiet=i
        elif start is None:
            start=i;rises.append(i)
    out=[]
    for s,e,b in runs:
        if b is None or samples[s]['seconds']-samples[b]['seconds']<.55:continue
        run=samples[s:e]
        air=[r for r in run if r['scale']>=.16 and r['z']>track['landing'][2]+30]
        wet=[r for r in run if r['scale']>=.30 and abs(r['z']-track['landing'][2])<.24]
        if not air or len(wet)<3:continue
        src=track['source'];contact=track['landing']
        source_error=min(math.dist(src,[r[k] for k in 'xyz']) for r in run[:3])
        land_error=math.dist(contact,[wet[0][k] for k in 'xyz'])
        if source_error>40 or land_error>16:continue
        dx=wet[0]['x']-air[0]['x'];dy=wet[0]['y']-air[0]['y']
        coast=wet[-1]['y']-wet[0]['y']
        if min(dx,dy)<20 or coast<80 or any(q['y']<p['y']-.45 for p,q in zip(wet,wet[1:])):continue
        again=next((k for k in rises if k>e),None)
        stop=samples[again]['seconds'] if again is not None else samples[-1]['seconds']
        if stop-samples[e]['seconds']<.60:continue
        out.append(dict(firstVisible=round(run[0]['seconds'],3),touchdownBy=round(wet[0]['seconds'],3),
            hiddenBy=round(samples[e]['seconds'],3),quietBefore=round(samples[s]['seconds']-samples[b]['seconds'],3),
            quietAfter=round(stop-samples[e]['seconds'],3),nextRelease=round(stop,3) if again is not None else None,
            sourceErrorUnits=round(source_error,2),contactErrorUnits=round(land_error,2),
            fallUnits=round(air[0]['z']-wet[0]['z'],2),windTravelXY=[round(dx,2),round(dy,2)],
            currentTravelY=round(coast,2),wetHeightDeviation=round(max(abs(v['z']-contact[2]) for v in wet),3)))
    return out

def trace_rows(path,lower,upper):
    if not path.is_file():return []
    with path.open(newline='',encoding='utf-8-sig') as f:
        rows=[]
        for r in csv.DictReader(f):
            try:ms=int(r['uptimeMs'])
            except (TypeError,KeyError,ValueError):continue
            if lower<=ms<=upper:rows.append(r)
        return rows

def report(path,meta,native):
    samples=groups(path);exp=expected()
    observed={}
    for reach in REACHES:
        for suffix in ('01','05'):
            name=f'{reach} petal {suffix}'
            observed[name]=bursts(samples.get(name,[]),exp[name])
    complete={n:next((e for e in events if e['nextRelease'] is not None),None) for n,events in observed.items()}
    starts=[e['firstVisible'] for n,e in complete.items() if e and n.endswith('01')]
    controls={}
    for n in ('West02 petal 01','West02 petal 07'):
        seq=samples.get(n,[])
        for r in starts:
            clip=[p for p in seq if abs(p['seconds']-r)<.80 and p['scale']>.65 and abs(p['z']+40.70)<.24]
            if len(clip)>=3 and clip[-1]['seconds']-clip[0]['seconds']>.52:
                advance=clip[-1]['y']-clip[0]['y']
                if advance>7 and all(q['y']>=p['y']-.45 for p,q in zip(clip,clip[1:])):
                    controls[n]=round(advance,2)
    modes={r.get('mode','') for r in native}
    phases={}
    for n,e in complete.items():
        if not native or not e:continue
        ms=meta['probeEpochMs']+e['firstVisible']*1000
        r=min(native,key=lambda x:abs(int(x['uptimeMs'])-ms))
        try:
            age=float(r['burstSeconds']);event=int(r['gustEvent'])
        except (ValueError,TypeError,KeyError):continue
        if abs(int(r['uptimeMs'])-ms)<590 and -.25<=age<=exp[n]['releaseSec']+1.6:
            phases[n]={'event':event,'burstSeconds':age}
    natural=modes=={'natural'}
    passed=all(complete.values()) and bool(controls) and len(phases)==len(complete) and natural
    return dict(passed=bool(passed),independentSource='Hydra scene-node world transform and scale',
                sampledNodes={k:len(v) for k,v in samples.items()},observations=observed,
                naturalGustReplays=complete,normalControlsMovingThroughRelease=controls,
                nativeGustRows=len(native),nativeModes=sorted(modes),nativeReleasePhases=phases)

def camera_for(reach):
    if reach==0:return (422,-804,-29,4,10)
    t=expected()[REACHES[reach]+' petal 01']
    sx,sy,sz=t['source'];lx,ly,lz=t['landing']
    return ((sx+lx)/2,(sy+ly)/2-315,(sz+lz)/2-80,0,9)

def close_movie(proc):
    if proc.poll() is not None:return
    try:proc.communicate(input=b'q\n',timeout=12)
    except (subprocess.TimeoutExpired,ValueError):
        proc.terminate();proc.wait(timeout=8)

def deliver_media(out,stem,result,meta,reach):
    e=result['naturalGustReplays'][REACHES[reach]+' petal 01']
    executable=shutil.which('ffmpeg') or 'D:/PSHAnalysisTools/python/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe'
    base=[executable,'-hide_banner','-loglevel','error','-y']
    delta=(meta['probeEpochMs']-meta['videoStartMs'])/1000
    start=max(0,delta+e['firstVisible']-.8);length=e['hiddenBy']-e['firstVisible']+1.9
    video=out/(stem+'.mp4')
    subprocess.run(base+['-ss',str(start),'-i',str(out/(stem+'-observation.mp4')),'-t',str(length),
                   '-an','-c:v','libx264','-preset','veryfast','-crf','17','-pix_fmt','yuv420p',
                   '-movflags','+faststart',str(video)],check=True)
    for label,sec in [('release',2.2),('landing',delta+e['touchdownBy']-start+.5)]:
        subprocess.run(base+['-ss',str(sec),'-i',str(video),'-frames:v','1','-q:v','2',
                       str(out/(stem+'-'+label+'.jpg'))],check=True)
    assert video.stat().st_size>16384
    if meta.get('showcase'):
        cut_showcase(executable,out/(stem+'-observation.mp4'),stem,meta)

def capture(out,stem,reach,camera,limit,paired=False,water=WATER):
    t=Capture(out);client=t.client
    state=client.call('inspect',kind='scene');assert state['cell']['name']=='Garden of the Moon'
    probe=game/'Data/Scripts/MoonGardenGustProbe.pex';source=here/'motion-test/MoonGardenGustProbe.pex'
    path=out/(stem+'.csv');movie=out/(stem+'-observation.mp4')
    if path.exists() or movie.exists():raise FileExistsError('Choose a new --name for a repeated recording')
    assert path.resolve().is_relative_to(game)
    angles=[float(command(client,'player.getangle '+axis)[-1].split('>>')[-1]) for axis in ('z','x')]
    pos=state['position'];receipt=None;proc=None;restore_collision=False;moved=False;hud_toggled=False
    showcase=Showcase(t,TRACE,stem,water) if paired else None
    try:
        if not probe.is_file() or probe.read_bytes()!=source.read_bytes():
            receipt=transact({probe:source.read_bytes()},history=out/'gust-probe',label='Owned gust motion QA')['receipt']
        lines=' '.join(command(client,'tcl')).lower()
        already_off='on' in lines.split('->')[-1].strip().split()
        if already_off:client.console('tcl')
        restore_collision=not already_off
        if showcase:
            if not TRACE.is_file():raise RuntimeError('The paired shots require a --wind session with native telemetry.')
            client.console('tm');hud_toggled=True
        moved=True;t.face(*camera);t.frame(stem+'-camera')
        video_start=GET_TICKS();proc=recorder(t,movie,limit+2)
        issued=GET_TICKS()
        client.console(f'cgf "MoonGardenGustProbe.Sample" "{path.resolve().relative_to(game).as_posix()}" {limit:.1f}')
        epoch=None;deadline=time.monotonic()+limit+1
        while time.monotonic()<deadline:
            if t.user.GetForegroundWindow()!=t.window:raise RuntimeError('Test window lost focus during capture')
            if proc.poll() is not None and time.monotonic()<deadline-3:raise RuntimeError('Recorder stopped early')
            if epoch is None:
                data=groups(path)
                if data:
                    first=min(v[0]['seconds'] for v in data.values())
                    epoch=round((GET_TICKS()+issued)/2-first*1000)
                    issued=None
            if showcase:showcase.tick()
            time.sleep(.09 if showcase else .15 if epoch is None else .75)
        close_movie(proc)
        if proc.returncode or not movie.is_file() or epoch is None:raise RuntimeError('No usable camera recording or node samples')
        meta={'probeEpochMs':epoch,'videoStartMs':video_start,'endMs':GET_TICKS(),'camera':camera,
              'instance':client.instance,'focusReach':REACHES[reach]}
        if showcase:meta['showcase']=showcase.result()
        (out/(stem+'-timing.json')).write_text(json.dumps(meta,indent=2))
        native=trace_rows(TRACE,video_start-550,meta['endMs']+550)
        if native:
            with (out/(stem+'-wind.csv')).open('w',newline='') as f:
                writer=csv.DictWriter(f,fieldnames=list(native[0]));writer.writeheader();writer.writerows(native)
    finally:
        if proc:close_movie(proc)
        try:
            if moved:t.face(pos['x'],pos['y'],pos['z'],*angles)
            if hud_toggled:client.console('tm')
            if restore_collision:client.console('tcl')
        finally:
            if receipt:rollback(receipt)

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('out',type=Path)
    parser.add_argument('--reach',choices=range(4),type=int,default=0);parser.add_argument('--camera',type=float,nargs=5)
    parser.add_argument('--paired',action='store_true',help='Film the first east reach at its source and water, with the HUD hidden.')
    parser.add_argument('--water-camera',type=float,nargs=5,default=WATER)
    parser.add_argument('--name',default='Gust-over-water');parser.add_argument('--seconds',type=int,default=91)
    parser.add_argument('--analyze-only',action='store_true');args=parser.parse_args()
    stem=args.name;out=args.out.resolve();assert Path(stem).name==stem
    if not args.analyze_only:
        if not 35<=args.seconds<=150:parser.error('The recording must span 35–150 seconds.')
        if args.paired and args.reach!=0:parser.error('The two curated cameras target the first east reach.')
        camera=args.camera or (BOUGH if args.paired else camera_for(args.reach))
        capture(out,stem,args.reach,camera,args.seconds,args.paired,args.water_camera)
    meta=json.loads((out/(stem+'-timing.json')).read_text())
    result=report(out/(stem+'.csv'),meta,trace_rows(out/(stem+'-wind.csv'),meta['videoStartMs']-550,meta['endMs']+550))
    (out/(stem+'-proof.json')).write_text(json.dumps(result,indent=2))
    print('Gust river QA',result['passed'],result['sampledNodes'],'natural modes',result['nativeModes'],flush=True)
    if not result['passed']:raise RuntimeError('See the per-node release and current evidence in '+str(out/(stem+'-proof.json')))
    deliver_media(out,stem,result,meta,REACHES.index(meta['focusReach']))

if __name__=='__main__':main()
