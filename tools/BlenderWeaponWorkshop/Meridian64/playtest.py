"""Exercise actual fire/reload input in the owned field-case test session."""
import argparse
import json
from pathlib import Path
import sys
import time
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'SeamCutter'))
from test_chunks import ChunkTest
from accept import command

def hit_check(t):
    def targets():
        rows=t.client.call('inspect',kind='refs',formType='ACHR',radius=1600,limit=300)['refs']
        return {r['formIdHex'][2:] for r in rows if r['base'].get('editorId')=='WorkshopBrahmin'}
    t.face(220,-850,180,25)
    old=targets()
    t.client.console('player.placeatme 00114A65 1')
    time.sleep(.85)
    target,=targets()-old
    for suffix in ('.tai','.setpos x 220','.setpos y -1020','.setpos z 8','.setangle z 90'):
        t.client.console(target+suffix)
    time.sleep(1)
    def health():
        return float(command(t.client,target+'.getav health')[-1].split('>>')[-1])
    start=health()
    t.fire(.075)
    time.sleep(.7)
    end=health()
    t.frame('ballistic-hit')
    result={'testActor':target,'before':start,'after':end}
    (t.out/'hit.json').write_text(json.dumps(result,indent=2))
    assert 0<end<start,result

def run(out):
    t=ChunkTest(out)
    if t.user.GetForegroundWindow()!=t.window:
        t.user.ShowWindow(t.window,9)
        t.user.keybd_event(0x12,0,0,0)
        try:t.user.SetForegroundWindow(t.window)
        finally:t.user.keybd_event(0x12,0,2,0)
        time.sleep(.5)
    assert t.user.GetForegroundWindow()==t.window
    def ammo():
        items=t.client.call('inspect',kind='inventory',formId='00000014',limit=256)['items']
        assert any(row.get('editorId')=='UPTW_Meridian64' and row['equipped'] for row in items)
        return next(row['count'] for row in items if row.get('editorId')=='M64AuroraAmmo')
    t.client.console('cgf "Game.SetInChargen" 0 0 0')
    # Fire toward the empty south wall. The nearby bench attracts sandboxing settlers.
    t.face(-350,-850,180,4)
    t.client.console('player.drawweapon')
    time.sleep(2)
    t.key(0x13,.10)
    time.sleep(2)
    t.frame('ready')
    initial=ammo()
    def shoot(label):
        assert t.user.GetForegroundWindow()==t.window
        t.user.mouse_event(2,0,0,0,0)
        try:
            time.sleep(.075)
            if label:t.frame(label)
        finally:t.user.mouse_event(4,0,0,0,0)
        time.sleep(.52)
    shoot('fire')
    shoot(None)
    spent=ammo()
    assert initial-spent==2,(initial,spent)
    t.frame('before-reload')
    t.key(0x13,.10)
    time.sleep(.45);t.frame('reload-out')
    time.sleep(.43);t.frame('reload-in')
    time.sleep(1.25);t.frame('after-reload')
    reloaded=ammo()
    assert reloaded==spent
    # More shots than the six remaining before the manual reload, paced so an
    # automatic reload cannot finish unnoticed between rounds.
    counts=[]
    for i in range(8):
        shoot(None);counts.append(ammo())
    assert counts==[spent-i for i in range(1,9)],counts
    time.sleep(2.5);shoot(None);end=ammo();assert end==counts[-1]-1
    report=dict(instance=t.client.instance,initial=initial,afterTwoShots=spent,afterManualReload=reloaded,
        nextEightShots=counts,afterEmptyReloadAndShot=end)
    (out/'fire-reload.json').write_text(json.dumps(report,indent=2))
    hit_check(t)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('out',type=Path);run(parser.parse_args().out)
