"""Verify the cutter against one expendable target in an owned UPTAssetTest session."""
import ctypes
import json
from pathlib import Path
import time
import sys
here=Path(__file__).resolve().parent
game=here.parents[2]
sys.path[:0]=[str(game/"Tools/CKWorldTools"),str(game/"Tools/FalloutAnimationPipeline")]
from quest_live import LiveQuest

def command(client,cmd):
    result=client.call("console",command=cmd,capture=True)
    capture=result["captureId"]
    for _ in range(25):
        time.sleep(.08)
        lines=client.call("console",action="read",captureId=capture).get("lines",[])
        if lines:return lines
    raise TimeoutError(cmd)
from PIL import ImageGrab
from ctypes import wintypes

def run(out):
    c=LiveQuest(None,None)
    assert c.call('inspect',kind='scene')['cell']['name']=='UPT Asset Test Hall'
    u=ctypes.windll.user32; u.SetProcessDPIAware()
    w=u.FindWindowW(None,'Fallout4')
    pid=wintypes.DWORD()
    u.GetWindowThreadProcessId(w,ctypes.byref(pid))
    assert pid.value==int(c.instance.split('-')[0])
    def press(on):
        if on:assert u.GetForegroundWindow()==w
        u.mouse_event(2 if on else 4,0,0,0,0)
    def frame(name):
        xy=wintypes.POINT();r=wintypes.RECT();u.GetClientRect(w,ctypes.byref(r));u.ClientToScreen(w,ctypes.byref(xy))
        ImageGrab.grab((xy.x,xy.y,xy.x+r.right,xy.y+r.bottom),all_screens=True).save(out/(name+'.jpg'),quality=92)
    def target_ids():
        refs=c.call('inspect',kind='refs',formType='ACHR',radius=1600,limit=256)['refs']
        return {r['formIdHex'][2:] for r in refs if r['base'].get('editorId')=='WorkshopBrahmin'}
    old=target_ids()
    c.console('player.placeatme 00114A65 1')
    time.sleep(.8)
    target,=target_ids()-old
    for cmd in [target+'.tai',target+'.setpos x 300',target+'.setpos y -270',target+'.setpos z 0',
                'player.setangle z 0','player.setangle x 16','player.drawweapon']:
        c.console(cmd);time.sleep(.12)
    time.sleep(1)
    def hp():return float(command(c,target+'.getav health')[-1].split('>>')[-1])
    def cells():
        rows=c.call('inspect',kind='inventory',formId='00000014',limit=256)['items']
        return next((r['count'] for r in rows if r.get('editorId')=='AmmoFusionCell'),0)
    report={'instance':c.instance,'target':target,'coldHealth':hp(),'startingCells':cells()}
    try:
        press(True);time.sleep(1.7);frame('cutting')
        report['underBeam']=hp()
        c.console('player.setangle z 49');time.sleep(.65);frame('sweep')
        time.sleep(1);report['sweptAway']=hp()
    finally:press(False)
    time.sleep(.6);frame('released');report['released']=hp()
    time.sleep(4)
    try:
        press(True);time.sleep(6.6);frame('vent');time.sleep(5.5);frame('ready_held')
    finally:press(False)
    time.sleep(.3)
    try:
        press(True);time.sleep(1.0);frame('restart')
    finally:press(False)
    # Local QA profile uses V for camera toggle.
    u.keybd_event(ord('V'),u.MapVirtualKeyW(ord('V'),0),0,0)
    time.sleep(.12)
    u.keybd_event(ord('V'),u.MapVirtualKeyW(ord('V'),0),2,0)
    c.console('player.setangle z 0')
    time.sleep(.9)
    report['thirdBefore']=hp()
    try:
        press(True);time.sleep(1);report['thirdContact']=hp()
        c.console('player.setangle z 49');time.sleep(.8);frame('beam-in-game')
    finally:press(False)
    report['endingCells']=cells()
    (out/'acceptance.json').write_text(json.dumps(report,indent=2))
    assert report["startingCells"]==report["endingCells"]==0
    assert report["coldHealth"]>report["underBeam"] and report["sweptAway"]==report["released"]
    assert report['thirdContact']<report['thirdBefore']
    print(report)
if __name__=='__main__':run(Path(sys.argv[1]))
