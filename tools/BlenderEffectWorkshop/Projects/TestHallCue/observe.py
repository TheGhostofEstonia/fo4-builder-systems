"""Operate the owned game only; record the client area and local QA traces."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import json,os,sys,time,urllib.request
from PIL import Image,ImageDraw
from mss import mss

out=Path(sys.argv[1]).resolve()
cmd=sys.argv[2]
host='http://127.0.0.1:8930/api/'
identity=json.load(urllib.request.urlopen(host+'health'))['instanceId']
def call(tool,**args):
    req=urllib.request.Request(host+'tool/'+tool,json.dumps(args).encode(),{'X-DevBench-Instance':identity,'Content-Type':'application/json'})
    r=json.load(urllib.request.urlopen(req,timeout=12))
    if 'error' in r:raise RuntimeError(r)
    return r
def console(s):
    assert call('console',command=s)['queued']
    time.sleep(.15)
u=c.windll.user32
u.SetProcessDPIAware()
hwnd=u.FindWindowW(None,'Fallout4')
pid=w.DWORD();u.GetWindowThreadProcessId(hwnd,c.byref(pid))
assert hwnd and pid.value==int(identity.split('-')[0])
def activate():
    assert u.GetForegroundWindow()==hwnd
    u.keybd_event(0x45,0x12,8,0)
    time.sleep(.09)
    u.keybd_event(0x45,0x12,10,0)
def image():
    assert u.GetForegroundWindow()==hwnd
    rect=w.RECT();u.GetClientRect(hwnd,c.byref(rect))
    pt=w.POINT();u.ClientToScreen(hwnd,c.byref(pt))
    grab=screen.grab((pt.x,pt.y,pt.x+rect.right,pt.y+rect.bottom))
    return Image.frombytes('RGB',grab.size,grab.bgra,'raw','BGRX').resize((768,432))
with mss() as screen:
    if cmd=='console':
        for s in sys.argv[3:]:console(s)
    elif cmd=='shot':
        image().save(out/'view.jpg',quality=90)
    elif cmd in ('record','watch'):
        tag=sys.argv[3]
        frames=[];elapsed=[]
        duration=float(os.environ.get("UPT_CAPTURE_SECONDS",4))
        shutoff_test=cmd=='record' and bool(os.environ.get('UPT_TEST_SHUTOFF'))
        approached=pressed=False
        started=time.perf_counter()
        while time.perf_counter()-started<duration:
            t=time.perf_counter()-started
            frames.append(image());elapsed.append(t)
            if cmd=='record' and len(frames)==1:
                if len(sys.argv)>4:console(sys.argv[4])
                else:
                    # E, using the game's physical keyboard scan code.
                    activate()
                    if os.environ.get('UPT_PRESS_WHILE_PLAYING'):
                        time.sleep(.35)
                        activate()
                    if os.environ.get('UPT_DEMO_VIEW'):
                        console('player.setpos y -1580')
            if shutoff_test and t>=5.2 and not approached:
                console('player.setpos y -1405')
                console('player.setpos x 660')
                approached=True
            if shutoff_test and t>=6.5 and not pressed:
                activate()
                console('player.setpos x 780')
                console('player.setpos y -1580')
                pressed=True
            time.sleep(.045)
        frames[0].save(out/(tag+'.webp'),save_all=True,append_images=frames[1:],
            duration=[max(1,round((b-a)*1000)) for a,b in zip(elapsed,elapsed[1:]+[duration+.1])],quality=80,loop=0)
        sample=Image.new('RGB',(960,4*154))
        for i in range(12):
            idx=min(range(len(frames)),key=lambda j:abs(elapsed[j]-(i*duration/13)))
            shot=frames[idx].resize((320,154));ImageDraw.Draw(shot).text((5,5),f'{elapsed[idx]:.2f}s')
            sample.paste(shot,(i%3*320,i//3*154))
        sample.save(out/(tag+'.jpg'))
    elif cmd=='state':
        for tool,args in [('inspect',{'kind':'scene'}),('menu',{'action':'list'})]:print(call(tool,**args))
