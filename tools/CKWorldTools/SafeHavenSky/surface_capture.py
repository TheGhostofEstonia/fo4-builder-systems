"""Record both weather states inside the owned precipitation test cell."""
import csv
import json
import sys
import time
from pathlib import Path
from capture_storm_sound import capture, record, HERE

CAMERAS={
    'Weather':(30,-330,24,1,-7),
    'Stone':(-267,-47,36,4,36),
    'Roof':(185,100,188,4,43),
    'Water':(192,-292,3,4,36),
}

def run(out):
    t=capture.Capture(out);c=t.client
    mods={p['name']:p['index'] for p in c.call('inspect',kind='mods')['plugins']}
    assert 'SafeHavenFallLab.esp' in mods
    expected=(mods['SafeHavenFallLab.esp']<<24)|0x800
    sky=mods['SafeHavenSky.esp']<<24
    state=lambda:c.call('inspect',kind='scene')
    assert state()['cell']['formId']==expected and state()['cell']['interior']
    contacts=HERE.parents[2]/'Data/F4SE/Plugins/SafeHavenSurface.csv'
    manifest=[]
    c.console('tm')
    try:
        c.console('set timescale to 1')
        for mode,hour,weather in [('Storm',10.4,0x808),('Aurora',1.4,0x806)]:
            c.console(f'set gamehour to {hour}');c.console(f'fw {sky|weather:08x} 1')
            for name,camera in CAMERAS.items():
                c.console('fov 76' if name=='Weather' else 'fov 54')
                t.face(*camera);time.sleep(3.0 if name=='Weather' else 1.8)
                s=state()
                assert s['cell']['formId']==expected and s['weather']['formId']==sky|weather,(s,weather)
                stem=mode+'-'+name
                t.frame(stem)
                start=time.perf_counter()
                record(t,stem,4 if name=='Weather' else 7)
                end=time.perf_counter()
                time.sleep(1.05)
                with contacts.open() as stream:
                    events=[r for r in csv.DictReader(stream) if start<=float(r['time'])<=end and r['event'] in ('settle','ripple')]
                manifest.append(dict(mode=mode,view=name,file=stem+'.mp4',hour=s['gameHour'],weather=s['weather']['editorId'],cell=s['cell'],camera=camera,start=start,end=end,impacts=len(events)))
                (out/'surface-shots.json').write_text(json.dumps(manifest,indent=2))
                print(stem,len(events),flush=True)
    finally:
        c.console('tm')
        c.console('set timescale to 20')
if __name__=='__main__':run(Path(sys.argv[1]).resolve())
