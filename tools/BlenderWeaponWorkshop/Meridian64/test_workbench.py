"""Enter the placed hall workbench with the Meridian as the only carried weapon."""
from pathlib import Path
import sys
import time
import json
import ctypes
from ctypes import wintypes
from PIL import ImageGrab
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'SeamCutter'))
from test_chunks import ChunkTest
from test_smelter_fx import menus,press

def run(out):
    test=ChunkTest(out);client=test.client
    if test.user.GetForegroundWindow()!=test.window:
        test.user.ShowWindow(test.window,9);test.user.keybd_event(0x12,0,0,0)
        try:test.user.SetForegroundWindow(test.window)
        finally:test.user.keybd_event(0x12,0,2,0)
        time.sleep(.45)
    client.console('cgf "Game.SetInChargen" 0 0 0')
    carried=[r['editorId'] for r in client.call('inspect',kind='inventory',formId='00000014',limit=256)['items'] if r['formType']=='WEAP']
    assert carried==['UPTW_Meridian64'],carried
    test.face(365,-835,0,24)
    actors=client.call('inspect',kind='refs',formType='ACHR',radius=200,limit=20)['refs']
    for actor in actors:
        pos=actor['position']
        if actor['base'].get('editorId')=='EncMinutemenFaceM01' and abs(pos['x']-365)<5 and abs(pos['y']+740)<5:
            ref=actor['formIdHex'][2:]
            client.console(ref+'.setpos x -1200');client.console(ref+'.disable')
    time.sleep(.7);test.frame('bench-prompt');press(test,0x12,3)
    opened=menus(test);test.frame('workbench')
    assert 'ExamineMenu' in opened,opened
    origin=wintypes.POINT();rect=wintypes.RECT()
    test.user.GetClientRect(test.window,ctypes.byref(rect));test.user.ClientToScreen(test.window,ctypes.byref(origin))
    ImageGrab.grab((origin.x,origin.y,origin.x+rect.right,origin.y+rect.bottom),all_screens=True).save(out/'workbench.png')

    (out/'workbench.json').write_text(json.dumps(dict(cell='UPTAssetTest',session=client.instance,carriedWeapons=carried,menus=opened),indent=2))
if __name__=='__main__':run(Path(sys.argv[1]).resolve())
