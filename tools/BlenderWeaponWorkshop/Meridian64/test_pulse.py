"""Record one player-fired pulse, on-target heat and its expiry in a disposable hall session."""
from pathlib import Path
import ctypes
from ctypes import wintypes
import sys
import time
import json
from PIL import ImageGrab
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'SeamCutter'))
from test_chunks import ChunkTest
from accept import command

def run(out):
    t=ChunkTest(out);c=t.client
    assert t.user.GetForegroundWindow()==t.window
    t.face(220,-850,180,25)
    def targets():
        return {r['formIdHex'][2:] for r in c.call('inspect',kind='refs',formType='ACHR',radius=1600,limit=300)['refs'] if r['base'].get('editorId')=='WorkshopBrahmin'}
    old=targets();c.console('player.placeatme 00114A65 1');time.sleep(.8);target,=targets()-old
    for cmd in ('.setrestrained 1','.setav aggression 0','.setpos x 220','.setpos y -1020','.setpos z 8','.setangle z 90'):c.console(target+cmd)
    c.console('cgf "Game.SetInChargen" 0 0 0');c.console('player.drawweapon')
    time.sleep(1.3);t.key(0x13,.09);time.sleep(2.6)
    def hp():return float(command(c,target+'.getav health')[-1].split('>>')[-1])
    def ammo():return next(r['count'] for r in c.call('inspect',kind='inventory',formId='00000014',limit=256)['items'] if r.get('editorId')=='M64AuroraAmmo')
    origin=wintypes.POINT();rect=wintypes.RECT();t.user.GetClientRect(t.window,ctypes.byref(rect));t.user.ClientToScreen(t.window,ctypes.byref(origin))
    box=(origin.x,origin.y,origin.x+rect.right,origin.y+rect.bottom)
    initial=ammo();samples=[(-1,hp())];t.frame('target-before')
    frames=[];start=time.perf_counter();t.user.mouse_event(2,0,0,0,0)
    try:
        while time.perf_counter()-start<.42:
            frames.append((time.perf_counter()-start,ImageGrab.grab(box,all_screens=True)))
            if time.perf_counter()-start>.07:t.user.mouse_event(4,0,0,0,0)
    finally:t.user.mouse_event(4,0,0,0,0)
    for delay in (.48,1.3,2.4,3.8,5):
        time.sleep(max(0,start+delay-time.perf_counter()))
        samples.append((round(time.perf_counter()-start,3),hp()))
        t.frame('target-'+str(delay))
    for elapsed,frame in frames:frame.save(out/f'pulse-{elapsed:.3f}.jpg',quality=94)
    report=dict(instance=c.instance,target=target,ammoBefore=initial,ammoAfter=ammo(),health=samples)
    (out/'pulse-test.json').write_text(json.dumps(report,indent=2));print(report)
    assert report['ammoAfter']==initial-1 and samples[0][1]>samples[1][1]>samples[3][1] and samples[-1][1]==samples[-2][1],report
if __name__=='__main__':run(Path(sys.argv[1]).resolve())
