"""Record a stationary river camera, optionally timed to a naturally occurring gust."""
import argparse
import ctypes
import json
import sys
import time
from pathlib import Path

PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT))
from capture import Capture, command, game
from gust_showcase import current_phase
from gust_capture import close_movie
from motion_capture import recorder

TRACE=game/'Data/F4SE/Plugins/MoonGardenWind.csv'
ticks=ctypes.windll.kernel32.GetTickCount64
ticks.restype=ctypes.c_ulonglong


def take(out,name,camera,duration,age):
    dest=out/(name+'.mp4')
    if dest.exists():raise FileExistsError(dest)
    t=Capture(out);c=t.client
    scene=c.call('inspect',kind='scene')
    if scene['cell']['name']!='Garden of the Moon':raise RuntimeError('Expected MoonGarden')
    pos=scene['position']
    angles=[float(command(c,'player.getangle '+axis)[-1].split('>>')[-1]) for axis in ('z','x')]
    already='on' in ' '.join(command(c,'tcl')).lower().split('->')[-1].strip().split()
    if already:c.console('tcl')
    proc=None
    hud=False
    try:
        c.console('tm');hud=True
        t.face(*camera)
        if age is not None:
            end=time.monotonic()+60
            while time.monotonic()<end:
                status=current_phase(TRACE)
                if status and status[2]=='natural' and age<=status[1]<=age+.35:break
                time.sleep(.045)
            else:raise RuntimeError('No matching natural gust in one minute')
        started=ticks();proc=recorder(t,dest,duration)
        frames=[]
        for sec in (.45,1.15,2.1,3.2,duration*.66,duration-.7):
            deadline=started+sec*1000
            while ticks()<deadline:time.sleep(.035)
            t.frame(f'{name}-{len(frames)+1:02}')
            frames.append(dict(seconds=(ticks()-started)/1000,phase=current_phase(TRACE)))
        proc.wait(timeout=20)
        if proc.returncode or dest.stat().st_size<16384:raise RuntimeError('Failed river recording')
        (out/(name+'.json')).write_text(json.dumps(dict(camera=camera,instance=c.instance,
            startUptimeMs=started,endUptimeMs=ticks(),frames=frames),indent=2))
    finally:
        if proc and proc.poll() is None:close_movie(proc)
        if hud:c.console('tm')
        t.face(pos['x'],pos['y'],pos['z'],*angles)
        if not already:c.console('tcl')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('out',type=Path);p.add_argument('name');p.add_argument('camera',nargs=5,type=float)
    p.add_argument('--seconds',type=int,default=10);p.add_argument('--burst-age',type=float)
    a=p.parse_args()
    assert Path(a.name).name==a.name and a.seconds>=5
    take(a.out.resolve(),a.name,a.camera,a.seconds,a.burst_age)
