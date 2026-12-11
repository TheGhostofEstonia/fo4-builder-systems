"""Use the live rendered petal clock to film a water contact at the exact landing point."""
import argparse
import csv
import json
from pathlib import Path
import time

from river_take import Capture,TRACE,command,recorder,close_movie,ticks


CAMERAS={'gust':(561,-436,-76,209,59),'current':(-794,-1698,-74,208,59)}


def latest():
    with TRACE.open('rb') as f:
        header=f.readline().decode('utf-8-sig')
        start=f.tell()
        f.seek(max(start,f.seek(0,2)-2048))
        lines=f.read().decode().splitlines()
    for line in reversed(lines):
        r=next(csv.DictReader([header,line]))
        if r.get('waterFlowLayers') and r.get('mode')=='natural':
            return r
    raise RuntimeError('No complete natural telemetry row')


def take(out,kind,name,camera):
    dest=out/(name+'.mp4')
    if dest.exists():raise FileExistsError(dest)
    t=Capture(out);c=t.client
    scene=c.call('inspect',kind='scene')
    assert scene['cell']['name']=='Garden of the Moon'
    pos=scene['position']
    angles=[float(command(c,'player.getangle '+ax)[-1].split('>>')[-1]) for ax in ('z','x')]
    already_off='on' in ' '.join(command(c,'tcl')).lower().split('->')[-1].strip().split()
    if already_off:c.console('tcl')
    proc=None;hud=False
    try:
        c.console('tm');hud=True
        t.face(*camera);t.frame(name+'-setup')
        contact=4.57684 if kind=='gust' else 2.83521
        field=kind+'RingClock'
        deadline=time.monotonic()+52
        while time.monotonic()<deadline:
            row=latest()
            clock=float(row[field])
            if contact-2.25<=clock<contact-1.6:
                impact=int(row['uptimeMs'])+1000*(contact-clock)
                break
            time.sleep(.045)
        else:raise RuntimeError('The natural petal clock did not approach impact')
        started=ticks();proc=recorder(t,dest,8)
        snaps=[]
        for i,offset in enumerate((-.8,-.4,-.14,.02,.15,.28,.41,.56,.72,.90,1.08,1.26,1.43,1.68,1.98,2.52,3.8)):
            while ticks()<impact+offset*1000:time.sleep(.012)
            now=latest();stamp=ticks();photo=f'{name}-{i:02}';t.frame(photo)
            snaps.append(dict(file=photo+'.jpg',targetAge=offset,stamp=stamp,
                nativeTime=float(now[field]),nativeRadius=float(now[kind+'RingRadius']),
                nativeAlpha=float(now[kind+'RingAlpha']),telemetryUptimeMs=int(now['uptimeMs'])))
        proc.wait(timeout=20)
        assert proc.returncode==0 and dest.stat().st_size>16384
        (out/(name+'.json')).write_text(json.dumps(dict(kind=kind,contactClock=contact,
            camera=camera,startUptimeMs=started,expectedImpactUptimeMs=impact,frames=snaps),indent=2))
    finally:
        if proc and proc.poll() is None:close_movie(proc)
        if hud:c.console('tm')
        t.face(pos['x'],pos['y'],pos['z'],*angles)
        if not already_off:c.console('tcl')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path);p.add_argument('kind',choices=tuple(CAMERAS));p.add_argument('name')
    p.add_argument('--camera',type=float,nargs=5)
    a=p.parse_args()
    assert Path(a.name).name==a.name
    take(a.out.resolve(),a.kind,a.name,a.camera or CAMERAS[a.kind])
