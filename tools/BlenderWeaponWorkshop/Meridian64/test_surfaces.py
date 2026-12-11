"""Fire a real Aurora cartridge at three material witnesses in a disposable UPTAssetTest session."""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
import time
from PIL import ImageGrab
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'SeamCutter'))
from test_chunks import ChunkTest
from accept import command

def run(out,only):
    test=ChunkTest(out);client=test.client;user=test.user
    if user.GetForegroundWindow()!=test.window:
        user.ShowWindow(test.window,9);user.keybd_event(0x12,0,0,0)
        try:user.SetForegroundWindow(test.window)
        finally:user.keybd_event(0x12,0,2,0)
        time.sleep(.45)
    assert user.GetForegroundWindow()==test.window
    assert client.call('inspect',kind='scene')['cell']['name']=='UPT Asset Test Hall'
    client.console('cgf "Game.SetInChargen" 0 0 0');client.console('player.drawweapon')
    test.face(-400,-350,180,4);time.sleep(1.2);test.key(0x13,.09);time.sleep(2.5)
    def ammo():
        inv=client.call('inspect',kind='inventory',formId='00000014',limit=256)['items']
        assert any(row.get('editorId')=='UPTW_Meridian64' and row['equipped'] for row in inv)
        return next(row['count'] for row in inv if row.get('editorId')=='M64AuroraAmmo')
    def staged(base,kind):
        return {r['formIdHex'][2:] for r in client.call('inspect',kind='refs',formType=kind,radius=1800,limit=500)['refs']
            if r.get('base',{}).get('formId')==base}
    origin=wintypes.POINT();rect=wintypes.RECT();user.GetClientRect(test.window,ctypes.byref(rect));user.ClientToScreen(test.window,ctypes.byref(origin))
    box=(origin.x,origin.y,origin.x+rect.right,origin.y+rect.bottom)
    # A cabinet presents a vertical steel face, so gravity is visible. The
    # concrete witness presents the upper face of a stock concrete rubble slab.
    fixtures=[('Metal',0xAE52A,'CONT',-440,-835,0,0,90,1.8,130,7),
              ('Concrete',0x1C982B,'STAT',-670,-835,32,0,0,1,170,35),
              ('Flesh',0x114A65,'ACHR',220,-1020,8,0,90,1,170,22)]
    report_path=out/'surface-tests.json'
    report=json.loads(report_path.read_text()) if report_path.exists() else {'instance':client.instance,'cell':'UPTAssetTest','shots':{}}
    assert report['instance']==client.instance
    for name,base,kind,x,y,z,rx,rz,scale,distance,pitch in fixtures:
        if only and name!=only:continue
        test.face(x,y+distance,180,pitch)
        old=staged(base,kind);client.console(f'player.placeatme {base:08X} 1')
        time.sleep(.7);new=staged(base,kind)-old
        if not new: # Some stock objects use an unindexed local static reference.
            raise RuntimeError(f'{name} fixture {base:08X} was not created in the test hall')
        target,=new
        if kind=='ACHR':
            client.console(target+'.setrestrained 1');client.console(target+'.setav aggression 0')
        for cmd in (f'setscale {scale}',f'setangle x {rx}',f'setangle z {rz}',f'setpos x {x}',f'setpos y {y}',f'setpos z {z}'):client.console(target+'.'+cmd)
        if kind!='ACHR':
            client.console(target+'.disable');time.sleep(.4);client.console(target+'.enable');time.sleep(.75)
        test.face(x,y+distance,180,pitch)
        # Light the fixtures for the close-ups with the same neutral fill on each.
        lamps=staged(0x517b0,'LIGH');client.console('player.placeatme 000517B0 1');time.sleep(.3)
        lights=staged(0x517b0,'LIGH')-lamps
        for lamp in lights:
            for cmd in (f'setpos x {x-85}',f'setpos y {y+94}',f'setpos z {z+160}'):client.console(lamp+'.'+cmd)
        client.console('fov 65 73')
        time.sleep(1.45)
        def health():
            return float(command(client,target+'.getav health')[-1].split('>>')[-1])
        before=ammo();hp=health() if kind=='ACHR' else None
        folder=out/name
        if folder.exists():folder=out/(name+'-'+target)
        folder.mkdir(exist_ok=False)
        client.console('tm');time.sleep(.25)
        ImageGrab.grab(box,all_screens=True).save(folder/'before.png')
        frames=[];start=time.perf_counter();user.mouse_event(2,0,0,0,0)
        try:
            for at in (.055,.105,.17,.25,.36,.49,.65,.82,1.,1.21,1.5,1.85,2.25,2.8,3.55,4.6,7.0):
                time.sleep(max(0,start+at-time.perf_counter()))
                elapsed=time.perf_counter()-start;frames.append((elapsed,ImageGrab.grab(box,all_screens=True)))
                if at==.055:user.mouse_event(4,0,0,0,0)
        finally:user.mouse_event(4,0,0,0,0)
        client.console('tm');after=ammo();end=health() if kind=='ACHR' else None
        for elapsed,im in frames:im.save(folder/f'{elapsed:.3f}.jpg',quality=96,subsampling=0)
        report['shots'][name]=dict(targetBase=f'{base:08X}',targetRef=target,ammoBefore=before,ammoAfter=after,
                                  healthBefore=hp,healthAfter=end,frames=len(frames),folder=folder.name)
        report_path.write_text(json.dumps(report,indent=2));print(name,report['shots'][name],flush=True)
        assert before-after==1 and (hp is None or end<hp)
        client.console(target+'.disable')
        for lamp in lights:client.console(lamp+'.disable')
    client.console('fov 80 80')
if __name__=='__main__':
    args=argparse.ArgumentParser(description=__doc__);args.add_argument('out',type=Path);args.add_argument('--only',choices=['Metal','Flesh','Concrete'])
    options=args.parse_args();run(options.out.resolve(),options.only)
