"""Exercise the M-7's world loot in a fresh disposable equipped session."""
import ctypes
from ctypes import wintypes
import json
import math
from pathlib import Path
import sys
import time
from PIL import ImageGrab
from accept import LiveQuest

ORES=('Copper','Lead','Aluminum')
def nearby_chunks(client):
    rows=client.call('inspect',kind='refs',formType='ACTI',radius=2000,limit=500)['refs']
    names={f'M7{ore}Chunk':ore for ore in ORES}
    return {r['formIdHex'][2:]:dict(ore=names[r['base']['editorId']],position=r['position'])
            for r in rows if r.get('base',{}).get('editorId') in names and not r.get('disabled',False)}

class ChunkTest:
    def __init__(self,out):
        self.out=out
        self.client=LiveQuest(None,None)
        self.user=ctypes.windll.user32;self.user.SetProcessDPIAware()
        self.window=self.user.FindWindowW(None,'Fallout4')
        pid=wintypes.DWORD();self.user.GetWindowThreadProcessId(self.window,ctypes.byref(pid))
        assert pid.value==int(self.client.instance.split('-')[0])
        assert (out/'equipped.json').is_file()
        assert Path(self.client.call('inspect',kind='saves')['dir']).name.startswith('QuestQA_')
        self.report={'instance':self.client.instance}
    def record(self,key,result):
        self.report[key]=result
        (self.out/'chunks.json').write_text(json.dumps(self.report,indent=2))
        print(key,result,flush=True)
    def frame(self,name):
        xy=wintypes.POINT();r=wintypes.RECT();self.user.GetClientRect(self.window,ctypes.byref(r))
        self.user.ClientToScreen(self.window,ctypes.byref(xy))
        ImageGrab.grab((xy.x,xy.y,xy.x+r.right,xy.y+r.bottom),all_screens=True).save(self.out/(name+'.jpg'),quality=92)
    def inventory(self, refined=False):
        rows=self.client.call('inspect',kind='inventory',formId='00000014',limit=256)['items']
        names={ore:('c_'+ore+'_scrap' if refined else 'M7Raw'+ore+'Ore') for ore in ORES}
        return {ore:sum(r['count'] for r in rows if r.get('editorId')==name) for ore,name in names.items()}
    def refs(self):
        return nearby_chunks(self.client)
    def face(self,x,y,yaw,pitch):
        for cmd in (f'player.setpos x {x}',f'player.setpos y {y}','player.setpos z 8',f'player.setangle z {yaw}',f'player.setangle x {pitch}'):
            self.client.console(cmd)
        time.sleep(.65)
    def key(self,scan,seconds=.14):
        assert self.user.GetForegroundWindow()==self.window
        self.user.keybd_event(0,scan,8,0);time.sleep(seconds);self.user.keybd_event(0,scan,10,0)
    def fire(self,seconds):
        assert self.user.GetForegroundWindow()==self.window
        try:self.user.mouse_event(2,0,0,0,0);time.sleep(seconds)
        finally:self.user.mouse_event(4,0,0,0,0)
    def wait_for_rest(self,ident):
        game=Path(__file__).resolve().parents[3]
        log=game/'Data/F4SE/Plugins/M7SeamCutter.log'
        if not log.with_suffix('.trace').exists():
            time.sleep(6)
            return
        prefix='chunk-body '+str(int(ident,16))+' '
        deadline=time.monotonic()+15
        while time.monotonic()<deadline:
            rows=[line.split() for line in log.read_text().splitlines() if line.startswith(prefix)]
            # Require a full second of sleep after reaching the floor.
            if len(rows)>5 and float(rows[-1][3])>1.5:
                last=float(rows[-1][3])
                tail=[r for r in rows if float(r[3])>=last-1]
                if all(int(r[9])&2 and not int(r[9])&8 for r in tail) and float(rows[-1][7])*70<16:break
            time.sleep(.25)
        else:raise AssertionError(('Chunk did not settle',ident,rows[-1:] if rows else []))
        t=[float(r[3]) for r in rows]
        pos=[tuple(70*float(k) for k in r[5:8]) for r in rows]
        z=[p[2] for p in pos]
        trough=None;bounce=0.0
        for i in range(1,len(z)):
            if t[i]<.5 or z[i]>16:continue
            if trough is None or z[i]<trough:trough=z[i]
            bounce=max(bounce,z[i]-trough)
        assert bounce>.07 and math.dist(pos[0][:2],pos[-1][:2])>15,(ident,bounce)
        self.record('physics-'+ident,dict(travelXY=round(math.dist(pos[0][:2],pos[-1][:2]),2),
            floorRebound=round(bounce,2),restZ=round(z[-1],2),sleepVerified=True))
    def mine(self):
        self.client.console('cgf "Game.SetInChargen" 0 0 0')
        for t in (.75,.12):self.key(0x13,t);time.sleep(1.3)
        assert not self.refs()
        start=self.inventory()
        self.record('start',start)
        for ore,x in zip(ORES,(307,58,-178)):
            self.face(x,-808,180,24);old=self.refs()
            self.fire(1.9);time.sleep(.4)
            self.frame('release-'+ore)
            found=self.refs()
            new=set(found)-set(old)
            assert len(new)==1,(ore,found,old)
            ident=new.pop();assert found[ident]['ore']==ore
            self.wait_for_rest(ident);found=self.refs()
            self.record('landed-'+ore,{'id':ident,**found[ident]})
            assert self.inventory()==start
        self.record('after-mining',self.inventory())
    def collect(self,ident,chunk):
        p=chunk['position']
        # The first-person camera is just forward of the player origin on this profile.
        before=self.inventory();ore=chunk['ore']
        center=math.degrees(math.atan2(126.48-p['z'],75))
        for pitch in (center,center-2,center+2,center-4,center+4):
            self.face(p['x'],p['y']+87,180,pitch)
            self.frame('pickup-'+ore)
            self.key(0x12)
            time.sleep(.6)
            after=self.inventory()
            if after[ore]==before[ore]+1:break
        else:raise AssertionError(('pickup input missed',ident,chunk,after))
        assert all(after[k]==before[k]+(k==ore) for k in ORES)
        self.record('took-'+ore,after)
    def checkpoint(self):
        saved=self.client.call('inspect',kind='saves')
        previous={s['name'] for s in saved['saves']}
        self.client.console('cgf "Game.RequestSave"')
        for _ in range(60):
            saved=self.client.call('inspect',kind='saves')
            added={s['name'] for s in saved['saves']}-previous
            if len(added)==1:
                name=added.pop()
                if (Path(saved['dir'])/(name+'.f4se')).is_file():return name
            time.sleep(.25)
        raise TimeoutError('Missing paired save')
    def reload(self,name):
        queued=self.client.call('game',action='load',name=name)
        for _ in range(75):
            try:
                status=self.client.call('inspect',kind='saveload')
                if status.get('postLoadSucceeded') and status['eventCursor']>queued['actionCursor']:break
            except (OSError,RuntimeError):pass
            time.sleep(.4)
        else:raise TimeoutError('Load did not finish')
        time.sleep(2)
    def pickups_and_reload(self):
        found=self.refs()
        byore={r['ore']:(i,r) for i,r in found.items()}
        self.collect(*byore['Copper'])
        expected=self.refs();assert len(expected)==2
        inv=self.inventory();self.record('before-save',expected)
        name=self.checkpoint()
        self.collect(*byore['Lead'])
        self.reload(name)
        loaded=self.refs()
        self.record('after-reload',loaded)
        assert self.inventory()==inv and set(loaded)==set(expected)
        for i,r in expected.items():
            assert loaded[i]['ore']==r['ore']
            assert math.dist([r['position'][axis] for axis in 'xyz'],[loaded[i]['position'][axis] for axis in 'xyz'])<2,(r,loaded[i])
        for ore in ('Lead','Aluminum'):
            i=byore[ore][0];self.collect(i,loaded[i])
        assert not self.refs()
        self.record('final',self.inventory())
if __name__=='__main__':
    test=ChunkTest(Path(sys.argv[1]));test.mine();test.pickups_and_reload()


