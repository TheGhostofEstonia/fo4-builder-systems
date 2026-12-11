"""Summarize a continuous natural-wind window from an owned MoonGarden playtest."""
import argparse
import csv
import hashlib
import itertools
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
GAME = PROJECT.parents[2]
sys.path.insert(0, str(GAME / 'Tools/FalloutAnimationPipeline'))
from game_test.plugin_records import records


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_counts():
    model_rows = json.loads((PROJECT / 'forest/wind-models.json').read_text())
    roles = {model['local']: model['role'] for model in model_rows}
    counts, plant_types = Counter(), Counter()
    for record in records(GAME / 'Data/MoonGarden.esp', {b'REFR'}):
        value = dict(record.subs()).get(b'NAME')
        base = int.from_bytes(value or b'', 'little') & 0xFFFFFF
        if base == 0x2F00:
            counts['cherries'] += 1
        elif 0x3000 <= base < 0x3010:
            counts['currents'] += 1
        elif 0x3080 <= base < 0x3084:
            counts['gustReaches'] += 1
        elif 0x7200 <= base < 0x7300:
            counts['plants'] += 1
            plant_types['spruce' if base in (0x7200, 0x7201) else roles[base]] += 1
    counts.update(sprucePivots=3 * plant_types['spruce'], grassPivots=plant_types['grass'],
                  flowerPivots=plant_types['flower'])
    return counts, plant_types


def timing(rows):
    values = [int(row['updateMicroseconds']) for row in rows]
    quantiles = statistics.quantiles(values, n=100, method='inclusive')
    return dict(samples=len(values), median=statistics.median(values), p95=round(quantiles[94], 1),
                p99=round(quantiles[98], 1), max=max(values))


def active_seconds(row):
    return float(row['gardenSeconds'])


def main(args):
    directory = args.directory.resolve()
    plugins = GAME / 'Data/F4SE/Plugins'
    source = args.csv or (plugins / 'MoonGardenWind.csv')
    with source.open(newline='') as stream:
        rows = [r for r in csv.DictReader(stream) if r.get('burstInstancePhase') and
                int(r['visit']) == args.visit and float(r['gardenSeconds']) <= args.seconds]
    if len(rows) < 10 or float(rows[-1]['gardenSeconds']) < args.seconds - .5:
        raise SystemExit('The requested observation window has not finished.')
    expected, types = expected_counts()
    loaded = {k: sorted({int(row[k]) for row in rows}) for k in expected}
    events = []
    for number, group in itertools.groupby(rows, key=lambda row: int(row['gustEvent'])):
        if number == 0:
            continue
        group = list(group)
        peak_at = max(range(len(group)), key=lambda i: float(group[i]['gustEnvelope']))
        releases = [row for row in group if float(row['burstSeconds']) >= 0]
        events.append(dict(event=number, firstObservedSeconds=active_seconds(group[0]),
                           peakEnvelope=float(group[peak_at]['gustEnvelope']),
                           firstObservedBurstSeconds=active_seconds(releases[0]) if releases else None,
                           calmAfterPeak=any(float(r['gustEnvelope']) == 0 for r in group[peak_at:])))
    error = max(abs(float(r['burstNativeSample']) - max(0, float(r['burstSeconds']))) for r in rows)
    intervals = [round(b['firstObservedSeconds'] - a['firstObservedSeconds'], 3)
                 for a, b in zip(events, events[1:])]
    expected_intervals = [(35, 42, 31, 38)[(e['event'] - 1) % 4] for e in events[:-1]]
    mode = sorted({r['mode'] for r in rows})
    file = directory / 'wind-driver-samples.csv'
    with file.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    start, end = int(rows[0]['uptimeMs']), int(rows[-1]['uptimeMs'])
    ready = json.loads((directory / 'ready.json').read_text())
    result = dict(instance=ready['instance'], cell=ready['scene']['cell']['formIdHex'], visit=args.visit,
                  mode=mode, runtimeVersion=args.version, installedDllSHA256=sha256(plugins / 'MoonGardenRuntime.dll'),
                  installedEspSHA256=sha256(GAME / 'Data/MoonGarden.esp'), evidence=file.name,
                  evidenceSHA256=sha256(file), activeSeconds=[active_seconds(rows[0]), active_seconds(rows[-1])], uptimeMs=[start, end],
                  sampledHz=round((len(rows)-1) * 1000 / (end-start), 3), expectedRegistration=dict(expected),
                  observedRegistration=loaded, northernPlantsByType=dict(types), events=events,
                  onsetIntervalsSeconds=intervals, expectedIntervalsSeconds=expected_intervals,
                  peakClipTimeErrorSeconds=round(error, 6),
                  burstInstancePhases=sorted({float(r['burstInstancePhase']) for r in rows}),
                  nativeUpdateMicroseconds=timing(rows),
                  afterFirstSecondMicroseconds=timing([r for r in rows if active_seconds(r) >= 1]),
                  rootsUpdatedPerSample=[min(int(r['rootsUpdated']) for r in rows),
                                         max(int(r['rootsUpdated']) for r in rows)],
                  scope='Sampled game-thread scenery CPU through scene graph update and probe counting. Excludes GPU, frame time, logging I/O and other systems.')
    result['passed'] = (mode == ['natural'] and all(loaded[k] == [n] for k, n in expected.items()) and
                        error < .001 and len(intervals) >= 2 and
                        all(abs(actual - target) < .5 for actual, target in zip(intervals, expected_intervals)) and
                        all(e['peakEnvelope'] > .99 and e['calmAfterPeak'] and e['firstObservedBurstSeconds'] is not None
                            for e in events))
    (directory / 'wind-driver-check.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='Test output directory containing ready.json')
    parser.add_argument('--csv', type=Path, help='Use a saved telemetry file in place of the live one')
    parser.add_argument('--visit', type=int, default=1)
    parser.add_argument('--seconds', type=float, default=95)
    parser.add_argument('--version', default='1.2.1')
    sys.exit(main(parser.parse_args()))
