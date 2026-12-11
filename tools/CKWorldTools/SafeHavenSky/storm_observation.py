"""Sample the day and two natural storm passages in an owned F4SE test game."""
import csv
import json
from pathlib import Path
import sys
import time
from finish_observation import capture,recorder
from observe import PROBE

def run(out):
    t=capture.Capture(out)
    c=t.client
    end=time.monotonic()+70
    while time.monotonic()<end:
        scene=c.call('inspect',kind='scene')
        if (scene.get('worldspace') or {}).get('editorId')=='000UPT' and PROBE.exists() and PROBE.stat().st_size>100:break
        time.sleep(.5)
    else:raise RuntimeError('No live Safe Haven cycle')
    def state():
        scene=c.call('inspect',kind='scene')
        with PROBE.open() as f:readback=list(csv.DictReader(f))[-1]
        return dict(weather=(scene.get('weather') or {}).get('editorId'),world=(scene.get('worldspace') or {}).get('editorId'),day=readback['calendarDay'],weights=readback)
    evidence=[]
    log=Path.home()/'Documents/My Games/Fallout4/Logs/Script/Papyrus.0.log'
    import re
    # Papyrus reports the next bearing during the lull ahead of each natural strike.
    # Position the test camera from that event; it never creates or forces a bolt.
    def upcoming():
        note=log.read_text(encoding='utf-8-sig',errors='replace')[-250000:]
        matches=list(re.finditer(r'SafeHavenSky front approaching bearing=([0-9.]+) color=(\d+)',note))
        return (matches[-1][0],float(matches[-1][1])) if matches else (None,None)

    def visit(name,hour,weather,angle,pitch):
        c.console(f'set gamehour to {hour}')
        c.console(f'player.setangle z {angle}')
        c.console(f'player.setangle x {pitch}')
        deadline=time.monotonic()+65
        while time.monotonic()<deadline:
            point=state()
            if point['world']=='000UPT' and point['weather']=='SafeHavenSky'+weather and abs(float(point['weights']['hour'])-hour)<.26:break
            time.sleep(.6)
        else:raise RuntimeError((name,point))
        if name in ('Sea-squall','Copper-front'):
            settled=time.monotonic()+16
            while time.monotonic()<settled:
                rows=capture.command(c,'GetCurrentWeatherPercent')
                if rows and '>>' in rows[-1] and float(rows[-1].split('>>')[-1])>=.995:break
                time.sleep(.65)
        time.sleep(2.2)
        point=state()
        t.frame(name)
        evidence.append(dict(name=name,**point))
        (out/'weather.json').write_text(json.dumps(evidence,indent=2))
    def record(name,seconds):
        proc=recorder(t,out/(name+'.mp4'),seconds)
        heading=None
        try:
            end=time.monotonic()+seconds+12
            while proc.poll() is None and time.monotonic()<end:
                if t.user.GetForegroundWindow()!=t.window:raise RuntimeError('Lost owned game window')
                mark,angle=upcoming()
                if mark and mark!=heading:
                    c.console(f'player.setangle z {angle}')
                    heading=mark
                time.sleep(.27)
        finally:
            if proc.poll() is None:proc.communicate(input=b'q\n',timeout=15)
        assert proc.returncode==0
    c.console('set timescale to 1')
    c.console('fov 85')
    c.console('tm')
    try:
        t.face(2048,2048,12,114,-24)
        visit('Night',1,'Cycle',116,-27)
        visit('Aurora',2,'Cycle',5,-14)
        visit('First-light',5.9,'Cycle',90,-14)
        visit('Morning',8.4,'Cycle',90,-12)
        visit('Cold-front-arriving',8.7,'Cycle',0,-15)
        visit('Sea-squall',10.3,'Squall',0,-18)
        record('Lightning-front',56)
        visit('Rain-clearing',12.22,'Cycle',0,-15)
        visit('Copper-front',16.2,'Afterglow',125,-15)
        visit('After-rain',18.35,'Cycle',125,-13)
        visit('Last-light',19.85,'Cycle',125,-16)
        visit('Night-return',22.2,'Cycle',116,-27)
        # GameDaysPassed is derived by Calendar. Cross two real engine midnights.
        for day in (1,2):
            c.console('set gamehour to 23.96')
            c.console('set timescale to 360')
            end=time.monotonic()+14
            while time.monotonic()<end:
                if int(state()['day'])>=day:break
                time.sleep(.2)
            else:raise RuntimeError('Engine calendar did not cross midnight')
            c.console('set timescale to 1')
        visit('Fair-day',10.3,'Cycle',0,-15)
        assert abs(float(evidence[-1]['weights']['front']))<.0001 and evidence[-1]['day']=='2'
        (out/'discharges.txt').write_text('\n'.join(l for l in log.read_text(encoding='utf-8-sig',errors='replace').splitlines() if 'SafeHavenSky discharge' in l or 'SafeHavenSky front approaching' in l))
    finally:
        c.console('tm')
        c.console('set timescale to 20')
if __name__=='__main__':run(Path(sys.argv[1]).resolve())

