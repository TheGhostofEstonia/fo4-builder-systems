"""Exercise player activations and dialog buttons in a disposable, unstarted Sanctuary session."""
import argparse
import json
from math import dist
import sys
import time

from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from quest_live import LiveQuest

QUEST = 'UPTLastDelivery'

class Playtest(LiveQuest):
    def __init__(self, path):
        super().__init__(path, QUEST)

    def inventory(self):
        results={}
        for name,owner in [('driver',self.prefix|0x811),('ward',self.prefix|0x815),('player',20)]:
            row=self.call('inspect',kind='inventory',formId=f'{owner:08X}',limit=128)
            results[name]={str(i['formId']&0xffffff):i['count'] for i in row['items'] if i['formId']>>24==self.prefix>>24}
        self.record('inventory',results)
        return results

    def intro(self):
        first=self.stage(0)
        assert not first['running'] and not first['completed']
        self.activate(0x885)
        self.dialog('one case short')
        self.stage(5)
        self.activate(0x883)
        self.dialog('signed BOTH lines')
        self.stage(10)

    def finish(self, route):
        first=self.stage(10)
        assert not first['stages']['30'] and not first['stages']['40']
        self.activate(0x811)
        self.dialog('I sold two bundles', 0 if route=='expose' else 1)
        if route=='expose':
            self.stage(35)
            assert self.inventory()['player'].get(str(0x886))==1
            self.activate(0x815)
            self.stage(60)
        else:
            self.stage(40)
            assert self.inventory()['driver'].get(str(0x886))==1
            start=self.call('inspect',kind='ckw.physics',formId=f'{self.prefix|0x811:08X}')['position']
            self.record('driver en route', start)
            row=self.stage(45,170)
            assert not row['stages']['44'], 'Escort used recovery instead of reaching the gate'
            end=self.call('inspect',kind='ckw.physics',formId=f'{self.prefix|0x811:08X}')['position']
            self.record('driver arrived', end)
            gate=self.call('inspect',kind='ckw.physics',formId=f'{self.prefix|0x815:08X}')['position']
            assert dist(end,gate)<120, 'Driver left the handover before Ward spoke'
            post=self.call('inspect',kind='ckw.physics',formId=f'{self.prefix|0x885:08X}')['position']
            assert dist(gate,post)<120, 'The receiving gate is unattended'
            self.activate(0x815)
            self.dialog('Ward cuts the seal')
            self.stage(65)
        assert self.inventory()['ward'].get(str(0x886))==1
        self.record('clock before dawn',self.call('inspect',kind='scene'))
        self.console('set timescale to 2400')
        try: self.stage(80 if route=='expose' else 85,70)
        finally: self.console('set timescale to 20')
        self.record('clock after dawn',self.call('inspect',kind='scene'))
        self.activate(0x815 if route=='expose' else 0x811)
        self.dialog('threaded the GAZ keys' if route=='expose' else 'keys over in his palm')
        final=self.stage(100 if route=='expose' else 110)
        assert final['completed'] and not final['stages']['110' if route=='expose' else '100']
        inv=self.inventory()
        owner='ward' if route=='expose' else 'driver'
        assert inv[owner].get(str(0x88d))==1 and sum(v.get(str(0x88d),0) for v in inv.values())==1
        assert inv['ward'].get(str(0x886))==1 and inv['ward'].get(str(0x88e))==1
        self.record('PASS',dict(route=route,key_holder=owner,clinic_cases=1,completed=True))

    def run(self, route):
        self.intro()
        self.finish(route)


def paired(out):
    """Keep both branch reports and the identity of their shared save."""
    out.mkdir()
    common=Playtest(out/'start.json')
    common.intro()
    name='UPTLD_QA_'+uuid4().hex[:12]
    common.record('save before choosing',common.call('game',action='save',name=name))
    until=time.monotonic()+40
    while time.monotonic()<until:
        saves=common.call('game',action='list')['saves']
        if any(s['name'].casefold()==name.casefold() for s in saves):
            break
        time.sleep(.5)
    else:
        raise TimeoutError('The game did not report the branch-point save')
    common.record('checkpoint',name)
    for route in ('confess','expose'):
        test=Playtest(out/(route+'.json'))
        if test.instance!=common.instance:
            raise RuntimeError('The disposable game session changed')
        if route=='expose':
            test.record('load shared checkpoint',test.call('game',action='load',name=name))
        test.finish(route)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('route',choices=['expose','confess','both'])
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    if args.out.exists(): parser.error('Choose a new evidence file')
    if args.route=='both':
        paired(args.out)
    else:
        Playtest(args.out).run(args.route)

