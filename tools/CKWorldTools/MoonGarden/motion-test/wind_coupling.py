"""Compare a live cherry bough and flower with the natural gust clock in the same visit."""
import csv
import ctypes
import json
import sys
import time
from pathlib import Path

import numpy as np

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT))
from capture import Capture, game
from grove_capture import LOG, field, DIRECTION

ticks_now = ctypes.windll.kernel32.GetTickCount64
ticks_now.restype = ctypes.c_ulonglong


def run(out):
    t = Capture(out)
    if field()['mode'] != 'natural':
        raise RuntimeError('Return the grove to natural wind before recording')
    witnesses = json.loads((PROJECT/'forest/wind-witnesses.json').read_bytes())
    targets = [('Cherry',0x946,'Bough02'),('Flower',witnesses['Flower']['local'],'WindFlower01')]
    epochs = {}
    duration = 47
    for role,local,_ in targets:
        dest = out/('Shared-'+role+'.csv')
        epochs[role] = ticks_now()
        rel = dest.resolve().relative_to(game).as_posix()
        t.client.console(f'cgf "MoonGardenMotionProbe.Sample" {local} "{role}" "{rel}" {duration}')
    time.sleep(duration+1)
    with LOG.open() as f:
        trace = [r for r in csv.DictReader(f) if r.get('updateMicroseconds')]
    result = {}
    for role,local,node in targets:
        with (out/('Shared-'+role+'.csv')).open(encoding='utf-8-sig') as f:
            samples = [r for r in csv.DictReader(f) if r['node']==node]
        at = np.array([epochs[role]+1000*float(r['seconds']) for r in samples])
        selected = [r for r in trace if min(at)-500<=int(r['uptimeMs'])<=max(at)+500]
        assert all(r['mode']=='natural' and r['visit']==selected[0]['visit'] for r in selected)
        ticks = [int(r['uptimeMs']) for r in selected]
        strength = np.interp(at,ticks,[float(r['windStrength']) for r in selected])
        envelope = np.interp(at,ticks,[float(r['gustEnvelope']) for r in selected])
        if role=='Cherry':
            # The physical world-space direction of the bough's upward local axis.
            xyz = [[float(r[k]) for k in ('r20','r21','r22')] for r in samples]
        else:
            xyz = [[float(r[k]) for k in 'xyz'] for r in samples]
        lean = np.array(xyz) @ DIRECTION
        calm = lean[envelope<.1]
        gust = lean[envelope>.85]
        correlation = float(np.corrcoef(lean,strength)[0,1])
        result[role] = dict(node=node,localReference=local,
            samples=len(samples),calmSamples=len(calm),crestSamples=len(gust),
            crestMinusCalmDownwind=round(float(gust.mean()-calm.mean()),5),
            correlationWithSharedStrength=round(correlation,4))
    result['passed'] = all(r['crestSamples']>=5 and r['calmSamples']>=10 and
                           r['crestMinusCalmDownwind']>0 and r['correlationWithSharedStrength']>.40
                           for r in result.values())
    (out/'wind-coupling.json').write_text(json.dumps(result,indent=2))
    print(result,flush=True)
    return result['passed']


if __name__=='__main__':
    sys.exit(0 if run(Path(sys.argv[1]).resolve()) else 1)
