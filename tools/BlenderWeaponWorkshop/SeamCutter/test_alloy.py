"""Verify an alloy cast using two physical bars from a disposable smelter test save."""
import argparse
import json
import math
from pathlib import Path
import shutil
import time

from accept import command
from test_chunks import ChunkTest
from test_smelter import bars, take
from test_smelter_fx import leave, menus, press, refs

INGOT='M7AluminumBronzeIngot'


def inventory(t):
    rows=t.client.call('inspect',kind='inventory',formId='00000014',limit=256)['items']
    return {name:sum(r['count'] for r in rows if r.get('editorId')==name)
            for name in ('c_Copper_scrap','c_Aluminum_scrap',INGOT)}


def world_bars(t):
    rows=t.client.call('inspect',kind='refs',formType='MISC',radius=600,limit=500)['refs']
    return {r['formIdHex'][2:]:r['position'] for r in rows if r['base'].get('editorId')==INGOT
            and command(t.client,r['formIdHex'][2:]+'.HasLoaded3D')[-1].endswith('1.00')}


def foundry_test(t):
    report={}
    def record(key,value):
        report[key]=value
        (t.out/'alloy-test.json').write_text(json.dumps(report,indent=2))
    assert 'ExamineConfirmMenu' in menus(t)
    before=inventory(t)
    assert list(before.values())==[1,1,0] and not world_bars(t)
    record('before',before)
    press(t,0x1c,.7)
    assert not any(inventory(t).values())
    record('after-recipe',inventory(t))
    leave(t)
    time.sleep(2)
    t.face(-454,-997,180,25)
    seen=set()
    start=time.monotonic()
    while time.monotonic()-start<27:
        active=set(refs(t))
        if 'M7SmeltPour' in active and 'M7SmeltPour' not in seen:
            time.sleep(.5)
            t.frame('alloy-pour')
        seen.update(active)
        formed=world_bars(t)
        if formed:break
        time.sleep(.12)
    else:raise AssertionError(('Missing alloy ingot',seen))
    assert {'M7SmeltAluminumBronze','M7SmeltHeat','M7SmeltSparks','M7SmeltPour'}==seen,seen
    record('effects',sorted(seen))
    ident,pos=next(iter(formed.items()))
    assert len(formed)==1 and math.dist([pos[k] for k in 'xyz'],[-455,-1081,74.6])<2
    time.sleep(.45)
    t.frame('alloy-hot')
    time.sleep(2.8)
    t.frame('alloy-cold')
    assert not refs(t) and not any(inventory(t).values())
    record('in-cup',formed)
    name=t.checkpoint()
    t.reload(name)
    loaded=world_bars(t)
    record('after-reload',loaded)
    assert loaded.keys()==formed.keys() and math.dist([pos[k] for k in 'xyz'],[loaded[ident][k] for k in 'xyz'])<2
    assert not any(inventory(t).values())
    pitch=math.degrees(math.atan2(126.48-pos['z']-2,75))
    for offset in (0,-2,2,-4,4):
        t.face(pos['x'],pos['y']+87,180,pitch+offset)
        t.frame('alloy-take')
        t.key(0x12)
        time.sleep(.6)
        if inventory(t)[INGOT]:break
    assert list(inventory(t).values())==[0,0,1] and not world_bars(t)
    record('after-pickup',inventory(t))
    record('save',name)


def run(out,source):
    t=ChunkTest(out)
    dest=Path(t.client.call('inspect',kind='saves')['dir'])
    assert dest.name.startswith('QuestQA_') and not list(dest.glob('*.fos'))
    for ext in ('.f4se','.fos'):
        shutil.copy2(source.with_suffix(ext),dest/(source.stem+ext))
    t.reload(source.stem)
    old=bars(t)
    for metal in ('Aluminum','Copper'):
        take(t,next(i for i,row in old.items() if row['metal']==metal))
    t.face(-467,-987,180,22)
    press(t,0x12,3)
    assert 'CookingMenu' in menus(t)
    press(t,0x1f)
    press(t,0x12)
    press(t,0x12)
    foundry_test(t)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence',type=Path)
    parser.add_argument('source_save',type=Path)
    args=parser.parse_args()
    run(args.evidence,args.source_save)
