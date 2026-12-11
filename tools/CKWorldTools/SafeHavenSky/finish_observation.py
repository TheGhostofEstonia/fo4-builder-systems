"""Record the northern lights at normal timescale and verify the exterior handoff."""
import json
from pathlib import Path
import sys
import time
from observe import capture,HERE

sys.modules['capture']=capture
sys.path.insert(0,str(HERE.parent/'MoonGarden'))
from motion_capture import recorder


def run(out):
    t=capture.Capture(out)
    c=t.client
    def where():
        s=c.call('inspect',kind='scene')
        return dict(world=(s.get('worldspace') or {}).get('editorId'),weather=(s.get('weather') or {}).get('editorId'),hour=s.get('gameHour'))
    assert where()['world']=='000UPT'
    c.console('set gamehour to 23')
    c.console('set timescale to 20')
    c.console('tm')
    try:
        c.console('player.setangle z 114')
        c.console('player.setangle x -27')
        time.sleep(2.5)
        t.frame('Night-sky')
        c.console('player.setangle z 10')
        c.console('player.setangle x -13')
        time.sleep(2.5)
        t.frame('Northern-lights')
        proc=recorder(t,out/'Northern-lights.mp4',12)
        end=time.monotonic()+26
        try:
            while proc.poll() is None and time.monotonic()<end:
                if t.user.GetForegroundWindow()!=t.window:raise RuntimeError('Test window lost focus')
                time.sleep(.25)
        finally:
            if proc.poll() is None:proc.communicate(input=b'q\n',timeout=15)
        assert proc.returncode==0
    finally:
        c.console('tm')
    handoff=[]
    for world,command in [('Commonwealth','cow Commonwealth -21 19'),('000UPT','cow 000UPT 0 0')]:
        c.console(command)
        end=time.monotonic()+60
        while time.monotonic()<end:
            s=where()
            expected=s['weather']=='SafeHavenSkyCycle' if world=='000UPT' else s['weather'] and not s['weather'].startswith('SafeHavenSky')
            if s['world']==world and expected:break
            time.sleep(.6)
        else:raise RuntimeError(f'Exterior handoff did not settle: {s}')
        handoff.append(s)
    (out/'handoff.json').write_text(json.dumps(handoff,indent=2))


if __name__=='__main__':run(Path(sys.argv[1]).resolve())

