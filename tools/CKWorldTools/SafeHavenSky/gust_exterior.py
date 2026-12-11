"""Verify the installed surface pool can accumulate and sweep on Safe Haven LAND."""
import csv
import json
import math
import sys
import time
from pathlib import Path
from observe import capture, GAME

def verify(out):
    t = capture.Capture(out)
    c = t.client
    probe = GAME/'Data/F4SE/Plugins/SafeHavenSurface.csv'
    mods = c.call('inspect',kind='mods')['plugins']
    sky = next(p['index'] << 24 for p in mods if p['name']=='SafeHavenSky.esp')
    deadline = time.monotonic()+45
    while (c.call('inspect',kind='scene').get('worldspace') or {}).get('editorId')!='000UPT':
        if time.monotonic()>=deadline:
            raise TimeoutError('Safe Haven exterior did not attach')
        time.sleep(.5)
    results = {}
    c.console('set timescale to 1')
    try:
        for mode, hour, suffix, x in [('Storm',10.4,0x808,2048),('Aurora',1.4,0x806,4190)]:
            c.console('set gamehour to 13');time.sleep(2.5)
            c.console(f'set gamehour to {hour}');c.console(f'fw {sky | suffix:08x} 1')
            t.face(x,2048,12,24,51)
            start = time.perf_counter()
            while time.perf_counter()-start < 65:
                time.sleep(2)
                scene = c.call('inspect',kind='scene')
                assert scene['worldspace']['editorId']=='000UPT'
                if scene['weather']['formId'] != sky | suffix or not probe.is_file():
                    continue
                with probe.open() as stream:
                    rows=[r for r in csv.DictReader(stream) if r.get('lifeOrRadius') and r['lab']=='0'
                          and float(r['time'])>=start and (abs(float(r['front']))>.30)==(mode=='Storm')]
                settled, released, traveled = {}, {}, {}
                for r in rows:
                    i=r['index'];e=r['event']
                    point=tuple(float(r[k]) for k in ('x','y','z'))
                    if e=='settle':
                        settled[i]=point
                        released.pop(i,None)
                    elif e=='release' and i in settled and math.dist(settled[i],point)<.75 and float(r['lifeOrRadius'])>=2.35:
                        released[i]=point
                    elif e=='slide' and i in released and abs(point[2])<.1:
                        traveled[i]=max(traveled.get(i,0),math.dist(point,released[i]))
                moved=[d for d in traveled.values() if d>12]
                if len(moved)>=3:
                    results[mode]=dict(worldspace=scene['worldspace']['editorId'], weather=scene['weather']['editorId'],
                                       flakesTrackedFromRest=len(moved), longestTravelUnits=round(max(moved),1),
                                       player=scene['position'])
                    print(mode,results[mode],flush=True)
                    break
            else:
                raise RuntimeError(f'{mode}: no verified LAND release and sweep')
    finally:
        c.console('set timescale to 20')
    (out/'exterior-acceptance.json').write_text(json.dumps(results,indent=2))
if __name__=='__main__':
    verify(Path(sys.argv[1]).resolve())
