"""Record the two gust treatments from fixed viewpoints in the disposable test cell."""
import json
import sys
import time
from pathlib import Path
from capture_storm_sound import capture, record

CAMERAS = {
    'Eave': (-25, -43, 96, 75, 31),
    'Bank': (-52, -264, 16, 30, 40),
}

def run(out):
    t = capture.Capture(out)
    c = t.client
    mods = {p['name']: p['index'] << 24 for p in c.call('inspect', kind='mods')['plugins']}
    cell = mods['SafeHavenFallLab.esp'] | 0x800
    sky = mods['SafeHavenSky.esp']
    shots = []
    assert c.call('inspect', kind='scene')['cell']['formId'] == cell
    c.console('tm')
    c.console('tcl')  # Fix the camera in space while live world collision keeps running.
    try:
        c.console('set timescale to 1')
        c.console('fov 60')
        for mode, hour, suffix in [('Storm', 10.4, 0x808), ('Aurora', 1.4, 0x806)]:
            # Let the previous treatment unload its effect before the next capture.
            c.console('set gamehour to 13')
            time.sleep(2.5)
            c.console(f'set gamehour to {hour}')
            c.console(f'fw {sky | suffix:08x} 1')
            for view, camera in CAMERAS.items():
                t.face(*camera)
                time.sleep(2)
                scene = c.call('inspect', kind='scene')
                assert scene['cell']['formId'] == cell and scene['weather']['formId'] == sky | suffix
                stem = f'{mode}-{view}'
                t.frame(stem)
                record(t, stem, 40)
                shots.append(dict(mode=mode, view=view, camera=camera, file=stem+'.mp4',
                                  weather=scene['weather']['editorId'], hour=scene['gameHour'], cell=scene['cell']))
                (out/'gust-shots.json').write_text(json.dumps(shots, indent=2))
                print(stem, flush=True)
    finally:
        c.console('tcl')
        c.console('tm')
        c.console('set timescale to 20')

if __name__ == '__main__':
    run(Path(sys.argv[1]).resolve())
