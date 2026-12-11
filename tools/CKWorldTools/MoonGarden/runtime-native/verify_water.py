"""Check actual shader alpha, ring scale and flowing water material offsets in a recorded garden visit."""
import argparse
import csv
import itertools
import json
import statistics
from pathlib import Path

from verify_live import GAME, PROJECT, sha256, timing


def manifest_sources():
    landscape = PROJECT / 'landscape'
    ordinary = json.loads((landscape / 'river-petal-tracks.json').read_text())
    bursts = json.loads((landscape / 'gust-petal-check.json').read_text())['reaches']
    tracks = {t['node']: t for reach in ordinary + bursts for t in reach['tracks']}
    return tracks


def check_witness(rows, prefix, track):
    target = track['ripple']
    frames, errors = [], []
    for r in rows:
        age = float(r[prefix+'RingClock']) - target['contactClock']
        if prefix == 'current':
            age %= track['period']
        radius = float(r[prefix+'RingRadius'])
        alpha = float(r[prefix+'RingAlpha'])
        active = 0 <= age < target['lifetime']
        if active:
            u = age / target['lifetime']
            expected_radius = 1.05 + 11.45 * (2*u-u*u)
            expected_alpha = .93 * min(1, .24 + age/.075) * (1-3*u*u+2*u*u*u)
        else:
            expected_radius, expected_alpha = (0 if 'gustRingDrawScale' in r else .0001), 0
        errors.append((abs(radius-expected_radius), abs(alpha-expected_alpha)))
        frames.append((active,float(r['gardenSeconds']),age,radius,alpha))
    pulses = []
    for active, sample in itertools.groupby(frames, key=lambda x:x[0]):
        if not active:
            continue
        group = list(sample)
        pulses.append(dict(start=group[0][1], end=group[-1][1], samples=len(group),
                           radiusRange=[min(x[3] for x in group), max(x[3] for x in group)],
                           peakReadbackAlpha=max(x[4] for x in group), lastReadbackAlpha=group[-1][4],
                           hiddenBeforeAndAfter=group[0][1]>frames[0][1] and group[-1][1]<frames[-1][1]))
    radius_error, opacity_error = map(max, zip(*errors))
    return dict(petal=track['node'], contactClock=target['contactClock'], centre=target['centre'],
                lifetime=target['lifetime'], pulses=pulses, idleSamples=sum(not x[0] for x in frames),
                maxRadiusError=round(radius_error,5), maxMaterialAlphaError=round(opacity_error,5),
                passed=sum(p['hiddenBeforeAndAfter'] for p in pulses)>=2 and radius_error<.02 and opacity_error<.003)


def check_flow(rows, key, speed):
    samples = [(float(r['gardenSeconds']),float(r[key])) for r in rows]
    signed_steps = []
    errors = []
    for (ta,a),(tb,b) in zip(samples,samples[1:]):
        if tb<=ta:
            continue
        delta = (b-a+.5)%1-.5
        signed_steps.append(delta/(tb-ta))
        errors.append(abs(delta+speed*(tb-ta)))
    return dict(expectedCyclesPerSecond=-speed, medianCyclesPerSecond=round(statistics.median(signed_steps),7),
                maxStepError=round(max(errors),6), passed=max(errors)<.001)


def main(args):
    directory = args.directory.resolve()
    plugin = GAME / 'Data/F4SE/Plugins'
    source = args.csv or plugin/'MoonGardenWind.csv'
    with source.open(newline='') as stream:
        rows = [r for r in csv.DictReader(stream) if r.get('waterGlintsU') and
                int(r['visit']) == args.visit and args.start<=float(r['gardenSeconds'])<=args.start+args.seconds]
    if not rows or float(rows[-1]['gardenSeconds']) < args.start+args.seconds-.5:
        raise SystemExit('Requested water observation window has not finished.')
    tracks = manifest_sources()
    current = check_witness(rows,'current',tracks['West02 petal 01'])
    gust = check_witness(rows,'gust',tracks['GustEastReach petal 01'])
    mirror, glints = check_flow(rows,'waterMirrorU',.37/8), check_flow(rows,'waterGlintsU',.27/5)
    ring_counts = sorted({int(r['ringCount']) for r in rows})
    flow_layers = sorted({int(r['waterFlowLayers']) for r in rows})
    raw = directory/'water-native-samples.csv'
    with raw.open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    ready = json.loads((directory/'ready.json').read_text())
    report = dict(instance=ready['instance'],runtimeVersion=args.version,installedDllSHA256=sha256(plugin/'MoonGardenRuntime.dll'),
                  cell=ready['scene']['cell']['formIdHex'],samples=len(rows),
                  activeSeconds=[float(rows[0]['gardenSeconds']),float(rows[-1]['gardenSeconds'])],
                  uptimeMs=[int(rows[0]['uptimeMs']),int(rows[-1]['uptimeMs'])],
                  source=raw.name,sourceSHA256=sha256(raw),expectedRings=len(tracks),registeredRings=ring_counts,
                  maximumSimultaneousRings=max(int(r['activeRings']) for r in rows),current=current,gust=gust,
                  activeWaterLayers=flow_layers,waterMirror=mirror,waterGlints=glints,
                  sampledNativeUpdateMicroseconds=timing(rows),
                  rippleModes=sorted({r.get('ripplePose', 'natural') for r in rows}),
                  passed=ring_counts==[len(tracks)] and flow_layers==[2] and
                         all(r.get('ripplePose', 'natural')=='natural' for r in rows) and
                         all(x['passed'] for x in (current,gust,mirror,glints)))
    if 'gustRingDrawScale' in rows[0]:
        idle = [r for r in rows if float(r['gustRingAlpha'])==0 and float(r['gustRingRadius'])==0]
        report['gustDrawable'] = dict(idleScale=sorted({float(r['gustRingDrawScale']) for r in idle}),
                                      idleBounds=sorted({float(r['gustRingWorldBound']) for r in idle}),
                                      nodeCullFlags=sorted({int(r['gustRingNodeCulled']) for r in rows}),
                                      meshCullFlags=sorted({int(r['gustRingGeometryCulled']) for r in rows}))
    (directory/'water-native-check.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    parser.add_argument('--csv',type=Path)
    parser.add_argument('--visit',type=int,default=1)
    parser.add_argument('--seconds',type=float,default=60)
    parser.add_argument('--start',type=float,default=0,help='First active garden second of the observation')
    parser.add_argument('--version',required=True)
    raise SystemExit(main(parser.parse_args()))
