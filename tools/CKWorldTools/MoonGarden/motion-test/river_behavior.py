"""Observe live landing rings, bank circulation and the adjacent through-current."""
import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import sys
import numpy as np

PROJECT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PROJECT))
from capture import Capture, game


def sources():
    land=PROJECT/'landscape'
    pools=json.loads((land/'petal-eddies.json').read_bytes())
    docs=json.loads((land/'river-petal-tracks.json').read_bytes())
    gusts=json.loads((land/'gust-petal-check.json').read_bytes())['reaches']
    landings={t['node']:t['landing'] for r in docs+gusts for t in r['tracks']}
    watch=defaultdict(set)
    for pool in pools:
        for track in [*pool['tracks'],pool['throughCurrent']]:
            watch[track['ref']].add(track['node'])
    # Include the four gust emitters; the paired ordinary controls already
    # exercise looping entries and bank-bound petals at each pocket.
    for i,rec in enumerate(gusts):
        watch[0x3180+i].add(rec['tracks'][0]['node'])
    return pools,landings,watch


def observe(out,seconds):
    tool=Capture(out)
    assert tool.client.call('inspect',kind='scene')['cell']['name']=='Garden of the Moon'
    _,_,watch=sources()
    for ref,petals in watch.items():
        names=sorted(petals | {n+' ripple' for n in petals})
        config=out/f'nodes-{ref:04x}.txt'
        output=out/f'nodes-{ref:04x}.csv'
        if output.exists():raise FileExistsError(output)
        config.write_text('\n'.join(names)+'\n',encoding='ascii')
        rel=lambda p:p.relative_to(game).as_posix()
        tool.client.console(f'cgf "MoonGardenRiverProbe.Sample" {ref} "{rel(config)}" "{rel(output)}" {seconds:.1f}')


def segments(active):
    idx=np.flatnonzero(active)
    return [s for s in np.split(idx,np.flatnonzero(np.diff(idx)>1)+1) if len(s)]


def contact(p,r,landing):
    # A recorded interval may start or end in the middle of a ring.
    # Only complete pulses can establish both its onset and disappearance.
    land=np.array(landing)
    pairs={v[0]:v for v in p}
    r=np.array([v for v in r if v[0] in pairs])
    p=np.array([pairs[v[0]] for v in r])
    # The disabled surface retains a nondegenerate draw bound at zero shader
    # opacity. Older captures used a near-zero idle transform instead.
    levels,counts=np.unique(np.round(r[:,4],4),return_counts=True)
    idle=levels[counts.argmax()]
    active=abs(r[:,4]-idle)>.003
    events=[]
    for ids in segments(active):
        lo,hi=ids[0],ids[-1]
        if lo==0 or hi+1==len(r) or len(ids)<3:continue
        around=(p[:,0]>=r[lo,0]-.75)&(p[:,0]<=r[lo,0]+.18)
        before=(p[:,0]>=r[lo,0]-1.25)&(p[:,0]<=r[lo,0])
        distance=np.linalg.norm(p[around,1:4]-land,axis=1).min()
        horizontal=float(np.linalg.norm(r[lo,1:3]-land[:2]))
        duration=r[hi+1,0]-r[lo,0]
        sizes=r[ids,4]
        events.append(dict(time=round(float(r[lo,0]),3),duration=round(float(duration),3),
            closestPetalUnits=round(float(distance),3),centerErrorUnits=round(horizontal,3),
            heightBeforeUnits=round(float(p[before,3].max()-land[2]),3),
            maxScale=round(float(sizes.max()),3),startScale=round(float(sizes[0]),4),
            visibleAtImpact=bool(p[lo,4]>.3),grew=bool(np.max(sizes)>sizes[0]+.04),
            cleared=bool(not active[hi+1])))
    def good(e):
        return (e['visibleAtImpact'] and e['grew'] and e['cleared'] and e['heightBeforeUnits']>1 and
                e['centerErrorUnits']<.35 and e['closestPetalUnits']<8 and .45<e['duration']<2.8)
    return dict(passed=bool(events) and all(map(good,events)),idleTransformScale=float(idle),events=events)


def eddy(pool,values):
    center=np.array(pool['center'])
    captures={};occupants=defaultdict(int)
    for t in pool['tracks']:
        obs=values[t['node']]
        ts=obs[:,0]; xy=obs[:,1:3]-center[:2]
        # Use the authored footprint; circulation and concurrent occupancy below
        # are calculated solely from independently sampled in-game positions.
        radius=max(t['axes'])*1.22
        inside=(np.linalg.norm(xy,axis=1)<radius)&(obs[:,4]>.32)&(abs(obs[:,3]-center[2])<1.2)
        if t['mode']=='loop':
            for tick in ts[inside]:occupants[tick]+=1
        best=None
        exit_distance=0.
        for g in segments(inside):
            if len(g)<5:continue
            dt=ts[g[-1]]-ts[g[0]]
            if dt<3:continue
            theta=np.unwrap(np.arctan2(xy[g,1],xy[g,0]))
            turns=(theta[-1]-theta[0])/(2*np.pi)
            speed=float(np.linalg.norm(np.diff(xy[g],axis=0),axis=1).sum()/dt/70)
            # Follow this same petal after its turn until it fades, leaves the
            # surface or has travelled for six seconds in the outgoing current.
            if abs(turns)>.65:
                tail=segments((ts>=ts[g[-1]])&(ts<=ts[g[-1]]+6)&(obs[:,4]>.32)&(abs(obs[:,3]-center[2])<1.2))
                if tail and tail[0][0]==g[-1]:
                    h=tail[0]
                    exit_distance=max(exit_distance,float(np.linalg.norm(xy[h]-xy[g[-1]],axis=1).max()/70))
            item=dict(turns=round(float(turns),3),seconds=round(float(dt),2),
                      speedMetresPerSecond=round(speed,3),maxSurfaceErrorUnits=round(float(abs(obs[g,3]-center[2]).max()),3))
            if best is None or abs(turns)>abs(best['turns']):best=item
        if best:best['visibleTravelAfterTurnMetres']=round(exit_distance,3)
        captures[t['node']]=best
    counts=np.array(list(occupants.values()))
    same=pool['throughCurrent']['node']
    p=values[same]
    # Detect a continuously visible petal traversing open water during this visit.
    coasts=segments((p[:,4]>.4)&(abs(p[:,3]-center[2])<.4))
    control=max((np.linalg.norm(p[a[-1],1:3]-p[a[0],1:3])/70 for a in coasts),default=0)
    return dict(tracks=captures,control=same,controlDriftMetres=round(float(control),2),
            maxSimultaneous=int(counts.max(initial=0)),samplesWithThreeOrMore=int((counts>=3).sum()),
            passed=bool(len(counts) and (counts>=3).sum()>10 and control>1 and all(
                   c and abs(c['turns'])>.32 and c['speedMetresPerSecond']<.4 for c in captures.values())))


def check(out):
    pools,landings,watch=sources()
    rows=defaultdict(list)
    for ref in watch:
        with (out/f'nodes-{ref:04x}.csv').open(encoding='utf-8-sig',newline='') as f:
            for r in csv.DictReader(f):
                if r.get('scale') is not None:
                    rows[r['node']].append([float(r[k]) for k in ('seconds','x','y','z','scale')])
    values={n:np.array(data) for n,data in rows.items()}
    impact={n:contact(values[n],values[n+' ripple'],landings[n]) for group in watch.values() for n in sorted(group)}
    pools={p['pocket']:eddy(p,values) for p in pools}
    result=dict(passed=all(r['passed'] for r in [*impact.values(),*pools.values()]),
                source='Hydra scene nodes in the live Fallout 4 cell',petals=impact,bankPockets=pools)
    (out/'river-behavior.json').write_text(json.dumps(result,indent=2))
    print('Impacts:',sum(len(v['events']) for v in impact.values()),'on',len(impact),'witnesses;',
          'failed:',[n for n,r in (impact|pools).items() if not r['passed']])
    return result['passed']


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('out',type=Path)
    p.add_argument('--check',action='store_true');p.add_argument('--seconds',type=int,default=92)
    args=p.parse_args();out=args.out.resolve()
    if args.check:sys.exit(0 if check(out) else 1)
    observe(out,args.seconds)
