"""Sample ammo and actual game-window frames under a held trigger, then release."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
import time
from PIL import ImageGrab
here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path[:0]=[str(game/'Tools/CKWorldTools'),str(game/'Tools/FalloutAnimationPipeline')]
from quest_live import LiveQuest

def observe(folder,seconds):
    c=LiveQuest(None,None)
    u=ctypes.windll.user32
    u.SetProcessDPIAware()
    w=u.FindWindowW(None,'Fallout4')
    pid=wintypes.DWORD()
    u.GetWindowThreadProcessId(w,ctypes.byref(pid))
    assert pid.value==int(c.instance.split('-')[0])
    assert c.call('inspect',kind='scene')['cell']['editorId'] in (None,'UPTAssetTest')
    assert c.call('inspect',kind='scene')['cell']['name']=='UPT Asset Test Hall'
    rect=wintypes.RECT()
    origin=wintypes.POINT()
    u.GetClientRect(w,ctypes.byref(rect))
    u.ClientToScreen(w,ctypes.byref(origin))
    bbox=(origin.x,origin.y,origin.x+rect.right,origin.y+rect.bottom)
    folder.mkdir(exist_ok=False)
    data=[]
    start=time.monotonic()
    try:
        while time.monotonic()-start < seconds:
            assert w==u.GetForegroundWindow()
            inv=c.call('inspect',kind='inventory',formId='00000014',limit=256)['items']
            assert any(r.get('editorId')=='UPTW_M7SeamCutter' and r['equipped'] for r in inv)
            frame=ImageGrab.grab(bbox=bbox,all_screens=True)
            file=f'{len(data):03}.jpg'
            frame.save(folder/file,quality=88)
            data.append({'time':round(time.monotonic()-start,3),'cells':next((r['count'] for r in inv if r.get('editorId')=='AmmoFusionCell'),0),'frame':file})
            if len(data)==1:u.mouse_event(2,0,0,0,0)
            time.sleep(.16)
    finally:
        u.mouse_event(4,0,0,0,0)
        (folder/'samples.json').write_text(json.dumps(data,indent=2))
    print([(r['time'],r['cells']) for i,r in enumerate(data) if i==0 or data[i-1]['cells']!=r['cells']])
if __name__=='__main__':observe(Path(sys.argv[1]),float(sys.argv[2]))
