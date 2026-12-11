"""Mine, collect and refine each metal in a fresh equipped hall session (English UI)."""
import argparse
import json
import math
from pathlib import Path
import time

from test_chunks import ChunkTest, ORES
from test_smelter_fx import leave
from accept import command


def bars(test):
    rows=test.client.call('inspect',kind='refs',formType='MISC',radius=600,limit=500)['refs']
    names={'c_'+metal+'_scrap':metal for metal in ORES}
    return {r['formIdHex'][2:]:dict(metal=names[r['base']['editorId']],position=r['position'])
            for r in rows if r.get('base',{}).get('editorId') in names and
            command(test.client,r['formIdHex'][2:]+'.HasLoaded3D')[-1].endswith('1.00')}


def take(test,ident):
    bar=bars(test)[ident]
    p=bar['position']
    before=test.inventory(True)
    for angle in (0,-2,2,-4,4):
        pitch=math.degrees(math.atan2(126.48-p['z']-2,75))+angle
        test.face(p['x'],p['y']+87,180,pitch)
        test.frame('take-'+bar['metal'])
        test.key(0x12)
        time.sleep(.5)
        after=test.inventory(True)
        if after!=before:
            assert after=={k:v+int(k==bar['metal']) for k,v in before.items()},(bar,after)
            assert ident not in bars(test)
            return
        assert 'CookingMenu' not in test.client.call('menu',action='list')['openMenus'],bar
    raise AssertionError(('missed ingot',ident,bar))


def cast_and_reload(test):
    report={}
    initial=test.inventory(True)
    leave(test)
    time.sleep(2)
    test.face(-454,-997,180,25)
    formed=set()
    until=time.monotonic()+80
    while time.monotonic()<until:
        found=bars(test)
        for ident in set(found)-formed:
            bar=found[ident]
            if math.dist([bar['position'][axis] for axis in 'xyz'],[-455,-1081,74.6])>=6:
                continue
            time.sleep(.6)
            test.frame('casting-'+bar['metal'])
            report[bar['metal']+'-formed']=bar
            formed.add(ident)
        if len(formed)==3:break
        time.sleep(.15)
    assert len(formed)==3 and test.inventory(True)==initial,(formed,test.inventory(True))
    time.sleep(4)
    before=bars(test)
    assert len(before)==3 and {v['metal'] for v in before.values()}==set(ORES)
    for bar in before.values():
        if bar['metal']!='Aluminum':
            p=bar['position']
            assert abs(p['x']+397)<21 and abs(p['y']+1095)<16 and 57<p['z']<75,bar
    report['before-save']=before
    test.frame('three-uncollected')
    name=test.checkpoint()
    report['save']=name
    (test.out/'physical-casts.json').write_text(json.dumps(report,indent=2))
    aluminum=next(i for i,v in before.items() if v['metal']=='Aluminum')
    take(test,aluminum)
    test.reload(name)
    loaded=bars(test)
    report['after-reload']=loaded
    (test.out/'physical-casts.json').write_text(json.dumps(report,indent=2))
    assert test.inventory(True)==initial and loaded.keys()==before.keys()
    for i,bar in before.items():
        assert loaded[i]['metal']==bar['metal']
        assert math.dist([bar['position'][k] for k in 'xyz'],[loaded[i]['position'][k] for k in 'xyz'])<2,(bar,loaded[i])
    for i in sorted(loaded,key=lambda i:-loaded[i]['position']['z']):
        take(test,i)
        report['took-'+loaded[i]['metal']]=test.inventory(True)
    assert not bars(test) and test.inventory(True)=={k:v+1 for k,v in initial.items()}
    (test.out/'physical-casts.json').write_text(json.dumps(report,indent=2))


def run(out, supply_ore=False):
    test = ChunkTest(out)
    report = {}

    def sample(stage):
        state = {'raw': test.inventory(), 'refined': test.inventory(refined=True)}
        report[stage] = state
        (out / 'refining.json').write_text(json.dumps(report, indent=2))
        return state

    def press(scan, delay):
        test.key(scan)
        time.sleep(delay)

    def menus():
        return test.client.call('menu', action='list')['openMenus']

    start = sample('before-mining')
    assert not any(start['raw'].values())
    if supply_ore:
        test.client.console('cgf "Game.SetInChargen" 0 0 0')
        for metal in ORES:
            test.client.console('player.additem M7Raw'+metal+'Ore 1')
        time.sleep(.5)
    else:
        test.mine()
        for ident, chunk in test.refs().items():
            test.collect(ident, chunk)
    picked = sample('after-pickup')
    assert picked['raw'] == dict.fromkeys(ORES, 1)
    assert picked['refined'] == start['refined']

    test.key(0x13, .75)  # Holster the cutter before using the stove.
    time.sleep(1.3)
    test.face(-467, -987, 180, 22)
    test.frame('station')
    press(0x12, 4)
    assert 'CookingMenu' in menus()
    test.frame('categories')
    press(0x12, .6)  # Select Refine Ore.
    expected_raw = picked['raw'].copy()
    expected_refined = picked['refined'].copy()
    for index, metal in enumerate(sorted(ORES)):
        if index:
            press(0x1f, .35)  # Move down one recipe.
        press(0x12, .5)
        assert 'ExamineConfirmMenu' in menus()
        test.frame('confirm-' + metal.lower())
        press(0x1c, 1)
        expected_raw[metal] -= 1
        assert sample(metal) == {'raw': expected_raw, 'refined': expected_refined}

    press(0x12, .5)
    assert 'ExamineConfirmMenu' not in menus()
    assert sample('out-of-ore') == report['Lead']
    cast_and_reload(test)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence',type=Path)
    parser.add_argument('--supply-ore',action='store_true',help='Start at the smelter with one raw ore of each kind')
    args=parser.parse_args()
    run(args.evidence,args.supply_ore)
