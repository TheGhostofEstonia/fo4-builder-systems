"""Capture paired visible/background frames for per-reference renderer verification."""
import sys
import time
from pathlib import Path
from grove_capture import Capture, command, pose, POSE, film, TARGETS

CAMERAS={'Spruce':(-30,692,-91,324,-42),'Grass':(-80,382,-108,309,14)}

def run(out):
    t=Capture(out);c=t.client
    scene=c.call('inspect',kind='scene')
    assert scene['cell']['name']=='Garden of the Moon'
    index=next(p['index'] for p in c.call('inspect',kind='mods')['plugins'] if p['name']=='MoonGarden.esp')
    angles=[float(command(c,'player.getangle '+axis)[-1].split('>>')[-1]) for axis in ('z','x')]
    original=POSE.read_bytes() if POSE.is_file() else None
    pos=scene['position']
    already='on' in ' '.join(command(c,'tcl')).lower().split('->')[-1].strip().split()
    if already:c.console('tcl')
    try:
        for role,cam in CAMERAS.items():
            fid=f'{index:02X}{TARGETS[role]["local"]:06X}'
            t.face(*cam);pose('still')
            for mode in ('still','strong'):
                pose(mode)
                t.frame(role+'-outline-'+mode);time.sleep(.35);t.frame(role+'-outline-'+mode+'-repeat')
            try:
                c.console(fid+'.disable');time.sleep(.9)
                t.frame(role+'-outline-empty');time.sleep(.4);t.frame(role+'-outline-empty-repeat')
            finally:
                c.console(fid+'.enable');time.sleep(1.0);pose('still')
            t.frame(role+'-outline-return')
            pose('natural')
            if role=='Spruce':
                film(t,out/'Spruce-spire-natural.mp4',8)
                t.frame('Spruce-spire-natural')
        t.face(0,421,-85,315,14);pose('natural')
        film(t,out/'Yellow-iris-natural.mp4',8);t.frame('Yellow-iris-natural')
    finally:
        if original is None:POSE.unlink(missing_ok=True)
        else:POSE.write_bytes(original)
        t.face(pos['x'],pos['y'],pos['z'],*angles)
        if not already:c.console('tcl')

if __name__=='__main__':run(Path(sys.argv[1]).resolve())
