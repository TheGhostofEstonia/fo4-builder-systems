"""Versioned benchmark captures using the official portable PresentMon CLI."""
import csv
import json
import math
from pathlib import Path
import statistics
import subprocess
import time
import uuid

from . import GAME, ROOT
from .audit import identity, active_names, LoadOrder


def summarize(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        rows = list(csv.DictReader(stream))
    # A process can have multiple swapchains; don't mix their frame intervals.
    counts = {}
    for row in rows:
        key = (row.get('ProcessID'), row.get('SwapChainAddress'))
        counts[key] = counts.get(key, 0) + 1
    if not counts:
        raise ValueError('No frames captured; the game must be rendering and ETW capture must be available')
    selected = max(counts, key=counts.get)
    rows = [r for r in rows if (r.get('ProcessID'), r.get('SwapChainAddress')) == selected]
    metrics = {}
    columns = {
        'FrameTime': ('FrameTime',), 'CPUFrameTime': ('CPUFrameTime', 'MsBetweenAppStart'),
        'CPUBusy': ('CPUBusy', 'MsCPUBusy'), 'CPUWait': ('CPUWait', 'MsCPUWait'),
        'GPUBusy': ('GPUBusy', 'MsGPUBusy'), 'GPUTime': ('GPUTime', 'MsGPUTime'),
        'GPULatency': ('GPULatency', 'MsGPULatency'),
        'MsBetweenPresents': ('MsBetweenPresents',), 'MsUntilRenderComplete': ('MsUntilRenderComplete',),
    }
    for column, aliases in columns.items():
        source = next((name for name in aliases if name in rows[0]), None)
        if source is None:
            continue
        values = []
        for row in rows:
            try:
                value = float(row[source])
                interval = column in ('FrameTime', 'CPUFrameTime', 'MsBetweenPresents')
                if math.isfinite(value) and value >= 0 and (value > 0 or not interval):
                    values.append(value)
            except (KeyError, ValueError, TypeError):
                pass
        if values:
            values.sort()
            metrics[column] = {'median_ms': statistics.median(values),
                               'p95_ms': values[max(0, math.ceil(len(values)*.95)-1)],
                               'samples': len(values), 'csv_column': source}
    if not metrics:
        raise ValueError('No recognized frame metrics in PresentMon CSV')
    return {'frames': len(rows), 'swapchain': selected, 'metrics': metrics,
            'limits': ['PresentMon measures frame events, not individual lighting-pass timings.',
                       'A capped scene cannot establish an uncapped FPS improvement.',
                       'Use the same view and cache state for comparisons.']}


def capture(label, presentmon, seconds=30, game=GAME, cache_state='warm', view='wide', log=print, elevate=False, delay=5):
    if not 5 <= seconds <= 120:
        raise ValueError('Capture duration must be 5..120 seconds')
    if not 0 <= delay <= 120:
        raise ValueError('Capture delay must be 0..120 seconds')
    game, presentmon = Path(game), Path(presentmon)
    if not presentmon.is_file():
        raise ValueError('Select the official PresentMon portable executable')
    if view not in ('wide', 'materials', 'shadow') or cache_state not in ('cold', 'warm'):
        raise ValueError('Choose a known view and cache state')
    run = ROOT / 'runs' / ('capture-' + time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6])
    run.mkdir(parents=True)
    order = LoadOrder(game / 'Data', active_names(game))
    snapshots = {}
    preferences = Path.home() / 'Documents/My Games/Fallout4'
    for file in [preferences / n for n in ('Fallout4.ini', 'Fallout4Custom.ini', 'Fallout4Prefs.ini')] + [
        game / 'CERemake/ce.ini', game / 'Data/F4SE/Plugins/FO4CommunityShaders/FO4CommunityShaders.toml']:
        if file.is_file():
            key = file.name
            snapshots[key] = identity(file)
            (run / key).write_bytes(file.read_bytes())
    manifest = {'schema': 1, 'label': label, 'view': view, 'cache_state': cache_state,
        'seconds': seconds, 'created': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'game': identity(game / 'Fallout4.exe'), 'presentmon': identity(presentmon),
        'plugins': [identity(order.data / n) for n in order.names], 'settings': snapshots,
        'f4se_plugins': [identity(p) for p in sorted((game / 'Data/F4SE/Plugins').glob('*.dll'))],
        'status': 'capturing', 'elevated_trace_requested': elevate, 'delay_seconds': delay,
        'view_confirmation': 'Operator must apply the named fixture view before starting'}
    (run / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    csv_path = run / 'frames.csv'
    command = [str(presentmon), '--process_name', 'Fallout4.exe', '--timed', str(seconds),
               '--delay', str(delay),
               '--terminate_after_timed', '--no_console_stats', '--no_track_input',
               '--session_name', 'CKWLighting-' + uuid.uuid4().hex[:8], '--output_file', str(csv_path)]
    if elevate:
        # ShellExecute's runas verb leaves the Windows consent decision to the user.
        # Quote data as PowerShell literals and native arguments, never as shell code.
        literal = lambda text: "'" + text.replace("'", "''") + "'"
        script = ('$p = Start-Process -FilePath ' + literal(str(presentmon)) +
                  ' -ArgumentList ' + literal(subprocess.list2cmdline(command[1:])) +
                  ' -Verb RunAs -WindowStyle Hidden -Wait -PassThru -ErrorAction Stop; exit $p.ExitCode')
        command = ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script]
        log('Approve the Windows elevation prompt to start the trace, then focus the game.')
    log(f'Capturing {seconds} seconds after a {delay} second settling delay. Keep the game view fixed.')
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=seconds+delay+(120 if elevate else 30),
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        (run / 'presentmon.log').write_text(result.stdout + '\n' + result.stderr)
        if result.returncode:
            if 'access denied' in (result.stdout + result.stderr).lower():
                raise RuntimeError('PresentMon ETW access was denied. Run the capture from an elevated terminal; '
                                   'no Windows group or security setting was changed. See ' + str(run / 'presentmon.log'))
            raise RuntimeError('PresentMon failed; see ' + str(run / 'presentmon.log'))
        manifest['summary'] = summarize(csv_path)
        manifest['status'] = 'complete'
    except Exception as error:
        manifest.update(status='failed', error=str(error))
        if not (run / 'presentmon.log').exists():
            (run / 'presentmon.log').write_text(str(error))
        raise
    finally:
        (run / 'manifest.json').write_text(json.dumps(manifest, indent=2))
    log('Capture saved: ' + str(run))
    return manifest


def compare(first, second):
    a, b = [json.loads(Path(p).read_text()) for p in (first, second)]
    if a.get('status') != 'complete' or b.get('status') != 'complete':
        raise ValueError('Both captures must be complete')
    if any(a[k] != b[k] for k in ('view', 'cache_state', 'seconds')):
        raise ValueError('View, cache state and duration must match')
    differences = {}
    for name in a['summary']['metrics'].keys() & b['summary']['metrics'].keys():
        old, new = a['summary']['metrics'][name], b['summary']['metrics'][name]
        differences[name] = {'before': old, 'after': new,
                             'median_change_percent': (new['median_ms']/old['median_ms']-1)*100}
    return {'before': a['label'], 'after': b['label'], 'metrics': differences,
            'settings_changed': [k for k in a['settings'].keys() | b['settings'].keys()
                if a['settings'].get(k, {}).get('sha256') != b['settings'].get(k, {}).get('sha256')],
            'plugins_identical': a['plugins'] == b['plugins'],
            'f4se_plugins_identical': a.get('f4se_plugins') == b.get('f4se_plugins'),
            'game_binary_identical': a.get('game', {}).get('sha256') == b.get('game', {}).get('sha256'),
            'warning': 'Frame-level comparison; does not prove a lighting-pass gain or identical operator camera state.'}
