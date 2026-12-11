"""Capture the native sky cycle and material readbacks in one owned test session."""
import csv
import importlib.util
import json
from pathlib import Path
import sys
import time
from weather import HERE,GAME

spec=importlib.util.spec_from_file_location('garden_capture',HERE.parent/'MoonGarden/capture.py')
capture=importlib.util.module_from_spec(spec)
spec.loader.exec_module(capture)
PROBE=GAME/'Data/F4SE/Plugins/SafeHavenSkyProbe.csv'


def observe(out):
    t=capture.Capture(out)
    c=t.client
    limit=time.monotonic()+80
    while time.monotonic()<limit:
        scene=c.call('inspect',kind='scene')
        if (scene.get('worldspace') or {}).get('editorId')=='000UPT' and (scene.get('weather') or {}).get('editorId')=='SafeHavenSkyCycle' and PROBE.exists() and PROBE.stat().st_size>100:break
        time.sleep(1)
    else:raise RuntimeError('No private cycle with live material readback in Safe Haven')
    c.console('set gamehour to 1')
    c.console('set timescale to 20')
    c.console('fov 82')
    c.console('tm')
    frames=[]
    def face(yaw,pitch):
        c.console(f'player.setangle z {yaw}')
        c.console(f'player.setangle x {pitch}')
        time.sleep(1.0)
    def frame(name):
        scene=c.call('inspect',kind='scene')
        assert scene['worldspace']['editorId']=='000UPT' and scene['weather']['editorId'] in ('SafeHavenSkyCycle','SafeHavenSkySquall','SafeHavenSkyAfterglow')
        t.frame(name)
        rows=list(csv.DictReader(PROBE.read_text().splitlines()))
        frames.append(dict(name=name,hour=scene['gameHour'],readback=rows[-1]))
        (out/'frames.json').write_text(json.dumps(frames,indent=2))
    try:
        # Initially let the engine finish its entry blend from the previous world.
        end=time.monotonic()+60
        while time.monotonic()<end:
            try:
                if float(capture.command(c,'GetCurrentWeatherPercent')[-1].split('>>')[-1])>=.99:break
            except TimeoutError:pass
            time.sleep(1)
        face(114,-28)
        frame('Milky-Way')
        face(8,-13)
        frame('Aurora-A')
        time.sleep(6)
        frame('Aurora-B')
        face(106,-16)
        c.console('set gamehour to 3.95')
        c.console('set timescale to 540')
        pending=[(4.5,'Before-dawn'),(5.35,'Night-into-dawn'),(6.32,'Dawn'),(7.43,'Dawn-into-day'),
                 (11.8,'Day'),(17.65,'Day-into-dusk'),(18.64,'Dusk'),(19.97,'Dusk-into-night'),(21.36,'Night')]
        end=time.monotonic()+200
        while pending and time.monotonic()<end:
            scene=c.call('inspect',kind='scene')
            if scene['gameHour']>=pending[0][0]:
                frame(pending.pop(0)[1])
            time.sleep(.5)
        if pending:raise TimeoutError(str(pending))
    finally:
        c.console('set timescale to 20')
        c.console('tm')


if __name__=='__main__':observe(Path(sys.argv[1]).resolve())

