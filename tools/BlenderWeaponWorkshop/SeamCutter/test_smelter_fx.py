"""Confirm each refinement at the placed bench and observe its world FX until idle."""
from pathlib import Path
import json
import sys
import time
from test_chunks import ChunkTest, ORES


def menus(t):
    return t.client.call('menu', action='list')['openMenus']


def press(t, key, delay=.4):
    t.key(key)
    time.sleep(delay)


def enter(t):
    t.face(-467,-987,180,22)
    press(t,0x12,3)
    assert 'CookingMenu' in menus(t), menus(t)
    press(t,0x12)


def leave(t):
    press(t,0x0f)
    press(t,0x0f)
    if 'CookingMenu' in menus(t):
        press(t,0x1c,.2)
    assert 'CookingMenu' not in menus(t), menus(t)


def refs(t):
    rows=t.client.call('inspect',kind='refs',formType='MSTT',radius=600,limit=500)['refs']
    return sorted(r['base']['editorId'] for r in rows if not r.get('disabled') and
                  r.get('base',{}).get('editorId','').startswith('M7Smelt'))


def watch(t, metal):
    started=time.monotonic()
    phases=[]
    first_pour=False
    framed=False
    while time.monotonic()-started < 20:
        active=refs(t)
        if not phases or phases[-1]['active']!=active:
            elapsed=round(time.monotonic()-started,2)
            phases.append(dict(seconds=elapsed,active=active))
            print(metal, phases[-1],flush=True)
        if not framed and 'M7Smelt'+metal in active:
            t.face(-454,-997,180,25)
            t.frame(metal+'-charge')
            framed=True
        if 'M7SmeltPour' in active and not first_pour:
            time.sleep(.65)
            t.frame(metal+'-pour')
            first_pour=True
        elif 'M7SmeltHeat' in active and 'M7SmeltSparks' in active and not first_pour and not (t.out/(metal+'-melt.jpg')).exists():
            time.sleep(.3)
            t.frame(metal+'-melt')
        if not active and first_pour:
            time.sleep(.8)
            assert not refs(t)
            t.frame(metal+'-idle')
            break
        time.sleep(.1)
    (t.out/(metal+'-effects.json')).write_text(json.dumps(phases,indent=2))
    names={f for row in phases for f in row['active']}
    assert names=={'M7Smelt'+metal,'M7SmeltHeat','M7SmeltSparks','M7SmeltPour'} and not phases[-1]['active'],phases


def batch(t,metal):
    assert not refs(t)
    raw=t.inventory()
    finished=t.inventory(True)
    enter(t)
    for _ in range(sorted(ORES).index(metal)):
        press(t,0x1f)
    press(t,0x12)
    assert 'ExamineConfirmMenu' in menus(t)
    press(t,0x1c,.8)
    raw[metal]-=1
    inventory={'raw':t.inventory(),'refined':t.inventory(True)}
    assert inventory=={'raw':raw,'refined':finished}
    (t.out/(metal+'-inventory.json')).write_text(json.dumps(inventory,indent=2))
    leave(t)
    watch(t,metal)


if __name__=='__main__':
    t=ChunkTest(Path(sys.argv[1]))
    for metal in ORES:
        t.client.console('player.additem M7Raw'+metal+'Ore 1')
    t.client.console('cgf "Game.SetInChargen" 0 0 0')
    t.key(0x13,.75)
    time.sleep(1.3)
    for metal in sorted(ORES):
        batch(t,metal)
    enter(t)
    leave(t)
    deadline=time.monotonic()+4
    while time.monotonic()<deadline:
        assert not refs(t)
        time.sleep(.15)
    (t.out/'empty-visit.json').write_text(json.dumps({'effects':[],'observedSeconds':4}))
