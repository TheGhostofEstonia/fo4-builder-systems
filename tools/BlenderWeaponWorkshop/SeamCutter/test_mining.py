"""Exercise three real deposits through the mapped trigger in a disposable hall session."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
import time
from PIL import ImageGrab
from accept import LiveQuest
from test_chunks import nearby_chunks

def run(out):
    c=LiveQuest(None,None)
    assert c.call('inspect',kind='scene')['cell']['name']=='UPT Asset Test Hall'
    u=ctypes.windll.user32;u.SetProcessDPIAware()
    w=u.FindWindowW(None,'Fallout4')
    pid=wintypes.DWORD();u.GetWindowThreadProcessId(w,ctypes.byref(pid))
    assert pid.value==int(c.instance.split('-')[0])
    def frame(name):
        xy=wintypes.POINT();r=wintypes.RECT();u.GetClientRect(w,ctypes.byref(r));u.ClientToScreen(w,ctypes.byref(xy))
        ImageGrab.grab((xy.x,xy.y,xy.x+r.right,xy.y+r.bottom),all_screens=True).save(out/(name+'.jpg'),quality=92)
    def aim(x):
        for cmd in (f'player.setpos x {x}','player.setpos y -808','player.setpos z 8','player.setangle z 180','player.setangle x 24'):
            c.console(cmd)
        time.sleep(.8)
    def hold(seconds,shot=None):
        assert u.GetForegroundWindow()==w,'Fallout 4 is not foreground'
        try:
            u.mouse_event(2,0,0,0,0);time.sleep(seconds)
            if shot:frame(shot)
        finally:u.mouse_event(4,0,0,0,0)
        time.sleep(.28)
    names=['Copper','Lead','Aluminum']
    def world_counts():
        chunks=nearby_chunks(c).values()
        return [sum(r['ore']==name for r in chunks) for name in names]
    rows={}
    def sample(key):
        rows[key]=world_counts()
        print(key,rows[key],flush=True)
        (out/'mining-yields.json').write_text(json.dumps({'instance':c.instance,'columns':names,'samples':rows},indent=2))
    # Complete the equip/draw animation after the field-case script hands off.
    assert u.GetForegroundWindow()==w
    for duration in (.75,.12):
        u.keybd_event(0,0x13,8,0);time.sleep(duration);u.keybd_event(0,0x13,10,0);time.sleep(1.3)
    aim(298);frame('seams');sample('initial')
    hold(.70);hold(.92);sample('interrupted')
    hold(1.86,'copper-contact');sample('copper')
    frame('cut-mark');time.sleep(2.4)
    for i,(name,x) in enumerate(zip(names[1:],(58,-178)),1):
        aim(x);hold(1.90,name.lower()+'-contact');sample(name.lower());time.sleep(1.5)
    aim(298);time.sleep(2)
    hold(6.75,'vent');sample('exhausted');time.sleep(5.4)
    hold(1.82,'dry-seam');sample('repeat')
    start=rows['initial']
    for label,delta in {'interrupted':[0,0,0],'copper':[1,0,0],'lead':[1,1,0],'aluminum':[1,1,1],'exhausted':[4,1,1],'repeat':[4,1,1]}.items():
        assert rows[label]==[a+b for a,b in zip(start,delta)],(label,rows[label],delta)
if __name__=='__main__':run(Path(sys.argv[1]))
