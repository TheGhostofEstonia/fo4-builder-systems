"""Camera captures, local/placed clock comparison and session identity checks."""
from pathlib import Path
import math
import sys
import json
import ctypes
import time
from datetime import datetime
from ctypes import wintypes
from PIL import ImageGrab
here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path[:0]=[str(here.parent),str(game/'Tools/FalloutAnimationPipeline'),str(game/'Tools/BlenderWeaponWorkshop/SeamCutter')]
from quest_live import LiveQuest
from accept import command

class Capture:
    def __init__(self,out):
        self.out=Path(out)
        self.client=LiveQuest(None,None)
        assert self.client.instance==json.loads((self.out/'ready.json').read_text())['instance']
        self.user=ctypes.windll.user32;self.user.SetProcessDPIAware()
        self.window=self.user.FindWindowW(None,'Fallout4')
        pid=wintypes.DWORD()
        self.user.GetWindowThreadProcessId(self.window,ctypes.byref(pid))
        assert pid.value==int(self.client.instance.split('-')[0])
        if self.user.GetForegroundWindow()!=self.window:
            self.user.ShowWindow(self.window,9);self.user.keybd_event(0x12,0,0,0)
            try:self.user.SetForegroundWindow(self.window)
            finally:self.user.keybd_event(0x12,0,2,0)
            time.sleep(.6)
        assert self.user.GetForegroundWindow()==self.window

    def frame(self,name):
        origin=wintypes.POINT();rect=wintypes.RECT()
        self.user.GetClientRect(self.window,ctypes.byref(rect));self.user.ClientToScreen(self.window,ctypes.byref(origin))
        assert self.user.GetForegroundWindow()==self.window
        path=self.out/(name+'.jpg')
        ImageGrab.grab((origin.x,origin.y,origin.x+rect.right,origin.y+rect.bottom),all_screens=True).convert('RGB').save(path,quality=95,subsampling=0)
        return path

    def face(self,x,y,z,yaw,pitch=0):
        for command in [f'player.setpos x {x}',f'player.setpos y {y}',f'player.setpos z {z}',f'player.setangle z {yaw}',f'player.setangle x {pitch}']:
            self.client.console(command)
        time.sleep(1.3)

    def hands(self):
        client=self.client
        index=next(p['index'] for p in client.call('inspect',kind='mods')['plugins'] if p['name']=='MoonGarden.esp')
        data={}
        for name,local in [('minute',0x923),('hour',0x924)]:
            fid=f'{index:02X}{local:06X}';value=float(command(client,f'{fid}.getangle z')[-1].split('>>')[-1])
            data[name]=value%360
        now=datetime.now()
        s=now.hour*3600+now.minute*60+now.second
        return dict(local=now.isoformat(timespec='seconds'),observed=data,expected={'minute':s%3600/10,'hour':s%43200/120})

if __name__=='__main__':
    t=Capture(sys.argv[1])
    if len(sys.argv)>3:t.face(*map(float,sys.argv[3:]))
    t.frame(sys.argv[2])
    print(t.client.call('menu',action='list')['openMenus'])
    print(t.hands())

