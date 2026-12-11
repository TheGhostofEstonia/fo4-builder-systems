"""Measure a trigger press on the equipped test rifle using live fusion-cell deltas."""
import argparse
import ctypes
import json
from pathlib import Path
import sys
import time

game=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(game/'Tools/CKWorldTools'),str(game/'Tools/FalloutAnimationPipeline')]
from quest_live import LiveQuest


def probe(mode, output, duration, weapon):
    client=LiveQuest(None,None)
    user=ctypes.windll.user32
    hwnd=user.FindWindowW(None,'Fallout4')
    pid=ctypes.c_ulong()
    user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
    if not hwnd or pid.value!=int(client.instance.split('-')[0]):
        raise RuntimeError('Test game window and DevBench must match')
    if (client.call('inspect',kind='scene').get('cell') or {}).get('name')!='UPT Asset Test Hall':
        raise RuntimeError('Expected UPTAssetTest')

    def ammo():
        rows=client.call('inspect',kind='inventory',formId='00000014',limit=256)['items']
        if not any(r.get('editorId')==weapon and r['equipped'] for r in rows):
            raise RuntimeError('Expected the test rifle to be equipped')
        return next((r['count'] for r in rows if r.get('editorId')=='AmmoFusionCell'),0)

    baseline=ammo()
    samples=[]
    start=time.perf_counter()
    down=False
    transition=0.0
    try:
        while True:
            now=time.perf_counter()-start
            if now>=duration:break
            if user.GetForegroundWindow()!=hwnd:
                raise RuntimeError('Test game lost focus')
            if now>=transition:
                down=not down
                user.mouse_event(2 if down else 4,0,0,0,0)
                transition=duration if mode=='hold' else now+.045
            n=ammo()
            samples.append([round(time.perf_counter()-start,4),n])
            time.sleep(.007)
    finally:
        if down:user.mouse_event(4,0,0,0,0)
    time.sleep(.35)
    end=ammo()
    edges=[]
    previous=baseline
    for t,n in samples:
        if n!=previous:
            edges.append([t,n])
            previous=n
    rpm=None
    if len(edges)>=2:
        rpm=round(60*(edges[0][1]-edges[-1][1])/(edges[-1][0]-edges[0][0]),1)
    report=dict(instance=client.instance,weapon=weapon,mode=mode,duration=duration,
                before=baseline,after=end,shots=baseline-end,observed_rpm=rpm,edges=edges,samples=samples)
    output.write_text(json.dumps(report,indent=2))
    print({k:v for k,v in report.items() if k!='samples'})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('hold','tap'))
    parser.add_argument('output',type=Path)
    parser.add_argument('--seconds',type=float,default=2)
    parser.add_argument('--weapon',default='UPTW_ExpRifle01')
    args=parser.parse_args()
    probe(args.mode,args.output,args.seconds,args.weapon)
