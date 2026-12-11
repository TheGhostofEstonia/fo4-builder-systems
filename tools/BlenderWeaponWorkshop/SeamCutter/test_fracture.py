"""Verify fractures and save restoration in a disposable, field-case-equipped UPTAssetTest."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
import time
from PIL import Image, ImageChops, ImageGrab, ImageStat
from accept import LiveQuest
from test_chunks import nearby_chunks

def compare_rocks(out):
    def difference(left,right):
        with Image.open(out/(left+'.png')) as a, Image.open(out/(right+'.png')) as b:
            w,h=a.size
            box=(round(.27*w),round(.35*h),round(.61*w),round(.67*h))
            difference=ImageChops.difference(a.convert('RGB').crop(box),b.convert('RGB').crop(box))
            return round(sum(ImageStat.Stat(difference).mean)/3,3)
    restored={name:difference(name+'-saved',name+'-reloaded') for name in ('copper','lead','aluminum')}
    removed=difference('copper-saved','copper-deeper')
    assert removed>3 and max(restored.values())<removed/3,(restored,removed)
    return {'savedVsReloaded':restored,'savedVsFurtherMining':removed}

def run(out):
    c=LiveQuest(None,None)
    saves=c.call('inspect',kind='saves')
    assert Path(saves['dir']).name.startswith('QuestQA_') and saves['count']==0
    assert (out/'equipped.json').is_file() and c.call('inspect',kind='scene')['cell']['name']=='UPT Asset Test Hall'
    u=ctypes.windll.user32;u.SetProcessDPIAware()
    w=u.FindWindowW(None,'Fallout4');pid=wintypes.DWORD()
    u.GetWindowThreadProcessId(w,ctypes.byref(pid));assert pid.value==int(c.instance.split('-')[0])
    def frame(name):
        r=wintypes.RECT();start=wintypes.POINT()
        u.GetClientRect(w,ctypes.byref(r));u.ClientToScreen(w,ctypes.byref(start))
        im=ImageGrab.grab((start.x,start.y,start.x+r.right,start.y+r.bottom),all_screens=True)
        im.save(out/(name+'.png'))
    def aim(x):
        for cmd in (f'player.setpos x {x}','player.setpos y -808','player.setpos z 8','player.setangle z 180','player.setangle x 24'):
            c.console(cmd)
        time.sleep(.8)
    def cut(seconds,shots=False):
        assert u.GetForegroundWindow()==w
        try:
            u.mouse_event(2,0,0,0,0);start=time.monotonic()
            if shots:
                for i,t in enumerate((1.45,1.58,1.74,2.0)):
                    time.sleep(max(0,start+t-time.monotonic()));frame('break-'+str(i))
            time.sleep(max(0,start+seconds-time.monotonic()))
        finally:u.mouse_event(4,0,0,0,0)
        time.sleep(.35)
    def world_counts():
        chunks=nearby_chunks(c).values()
        return {ore:sum(r['ore']==ore for r in chunks) for ore in ('Copper','Lead','Aluminum')}
    cutter=json.loads((out/'equipped.json').read_bytes())['formIdHex'][2:]
    def equip(value):
        c.console('player.'+('equipitem ' if value else 'unequipitem ')+cutter)
        time.sleep(.65)
        if value:c.console('player.drawweapon')
        time.sleep(1.2)
    def photos(label):
        for name,x in [('copper',307),('lead',58),('aluminum',-178)]:
            aim(x);frame(name+'-'+label)
    report={'instance':c.instance}
    def record(label,expected):
        counts=world_counts()
        report[label]=counts;(out/'fracture-test.json').write_text(json.dumps(report,indent=2))
        assert list(counts.values())==expected,(label,counts,expected)
        print(label,counts,flush=True)
    c.console('cgf "Game.SetInChargen" 0 0 0')
    # Finish drawing after the field-case script hands off.
    for duration in (.75,.12):
        u.keybd_event(0,0x13,8,0);time.sleep(duration);u.keybd_event(0,0x13,10,0);time.sleep(1.3)
    photos('intact')
    aim(307);cut(.65);record('interrupted',[0,0,0])
    cut(2.12,True);record('first-break',[1,0,0])
    aim(58);time.sleep(3.0);cut(6.72);record('lead-depleted',[1,4,0])
    equip(False);time.sleep(4);photos('saved')
    before=set(x['name'] for x in c.call('inspect',kind='saves')['saves'])
    c.console('cgf "Game.RequestSave"')
    for _ in range(60):
        saved=c.call('inspect',kind='saves')
        names={x['name'] for x in saved['saves']}-before
        if len(names)==1 and (Path(saved['dir'])/(next(iter(names))+'.f4se')).is_file():break
        time.sleep(.25)
    else:raise TimeoutError('No paired game and F4SE save')
    report['save']=name=next(iter(names))
    equip(True);aim(307);cut(4.95);record('copper-depleted-after-save',[4,4,0])
    equip(False);time.sleep(3.6);aim(307);frame('copper-deeper')
    queued=c.call('game',action='load',name=name)
    for _ in range(65):
        try:
            status=c.call('inspect',kind='saveload')
            if status.get('postLoadSucceeded') and status['eventCursor']>queued['actionCursor'] and world_counts()['Copper']==1:break
        except (OSError,RuntimeError):pass
        time.sleep(.4)
    else:raise TimeoutError('Saved checkpoint did not return')
    time.sleep(1.6);photos('reloaded');report['rockPixelDifferences']=compare_rocks(out);record('loaded-unequipped',[1,4,0])
    equip(True);aim(58);cut(1.95);record('exhausted-recut',[1,4,0])
    aim(307);time.sleep(2);cut(1.95);record('partial-recut',[2,4,0])
if __name__=='__main__':run(Path(sys.argv[1]))
