"""A/B configurations for load time and gameplay CPU, GPU and memory, interleaved over rounds.

usage: ab_res.py CONFIGS NAME [--rounds 2] [--stay 20]
CONFIGS has one configuration per line, "label menu_coc-arguments..." (# starts a comment).
For each round and configuration it runs menu_coc.py (main menu -> coc, stays --stay seconds in
the cell), with res_sampler.py logging the process every 0.5 s and mem_map.py taking a memory map
when the after-load line appears. The game files menu_coc changes are hashed before and after the
whole set and must match.
Writes menu_coc/<NAME>.tsv (one row per run) and prints per-configuration medians:
  startup = launch -> data ready, load = coc -> in game, fps = frame rate in the 10 s after the load,
  play_* = averages over the standing window (from 12 s after the load to the end of the stay).
"""
import csv, hashlib, json, re, shlex, shutil, statistics, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[1]
DOCS = Path.home() / 'Documents/My Games/Fallout4'
PY = sys.executable
WATCHED = [DOCS / 'Fallout4Prefs.ini', DOCS / 'Fallout4Custom.ini', DOCS / 'Fallout4.ini', GAME / 'CERemake/ce.ini',
           GAME / 'Data/MCM/Settings/Upscaling.ini', GAME / 'Data/F4SE/Plugins/HighFPSPhysicsFix.ini',
           GAME / 'Data/F4SE/Plugins/AddictolCustom.toml', GAME / 'Data/F4SE/Plugins/FO4CommunityShaders/FO4CommunityShaders.toml',
           GAME / 'Data/F4SE/Plugins/CERemake.dll']


def hashes():
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None for p in WATCHED}


def window(rows, start, end):
    sel = [r for r in rows if start <= float(r['t_s']) < end]
    num = lambda k: [float(r[k]) for r in sel if r.get(k) not in (None, '', '[N/A]')]
    avg = lambda k: round(statistics.fmean(num(k)), 2) if num(k) else None
    return {'n': len(sel), 'cpu': avg('cpu_cores'), 'ws': avg('working_set_mb'), 'priv': avg('private_mb'),
            'gpu': avg('gpu_util'), 'gpu_w': avg('gpu_w'), 'mhz': avg('gpu_mhz'), 'vram': avg('gpu_mem_mb')}


def one(label, extra, rnd, stay, name):
    tag = f'{name}-{label}-r{rnd}'
    res = HERE / f'menu_coc/res/{tag}.tsv'; mem = HERE / f'menu_coc/mem/{tag}.json'
    res.parent.mkdir(parents=True, exist_ok=True); mem.parent.mkdir(parents=True, exist_ok=True)
    flags = 0x08000000
    sampler = subprocess.Popen([PY, '-I', str(HERE / 'res_sampler.py'), str(res), '--wait-start', '120'], creationflags=flags)
    mapper = subprocess.Popen([PY, '-I', str(HERE / 'mem_map.py'), '--wait-loaded', '--out', str(mem)],
                              stdout=subprocess.DEVNULL, creationflags=flags)
    cmd = [PY, '-I', str(HERE / 'menu_coc.py'), '--label', tag, '--stay', str(stay)] + extra
    rc = subprocess.run(cmd, cwd=HERE).returncode
    sampler.wait(timeout=60)
    try:
        mapper.wait(timeout=5)
    except subprocess.TimeoutExpired:
        mapper.kill()
    out = {'label': label, 'round': rnd, 'rc': rc}
    up = DOCS / 'F4SE/Upscaling.log'   # frame generation switches on and off around loads; keep the record
    if up.exists():
        kept = HERE / f'menu_coc/logs/{tag}.Upscaling.log'; kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(up, kept)
        text = up.read_text(encoding='utf-8', errors='replace')
        mult = re.findall(r'\[Presentation\].* multiplier=(\d+)', text)
        out.update(fg_last=int(mult[-1]) if mult else None, nr_hotkey='enabled by hotkey' in text)
    try:
        run = json.loads((HERE / f'menu_coc/{tag}.json').read_text(encoding='utf-8'))['runs'][-1]
    except (OSError, KeyError, IndexError, ValueError):
        return out
    rows = list(csv.DictReader(res.open(encoding='utf-8'), delimiter='\t'))
    ready, cmd_at, coc = run.get('data_ready_s'), run.get('command_at_s'), run.get('coc_to_ingame_s')
    out.update(startup=ready, load=coc, longest_ms=run.get('after_longest_frame_ms'))
    after = next((l for l in run.get('ce_lines', []) if ' after load: ' in l), '')
    m = re.search(r'(\d+) frames in ([\d.]+) s', after)   # CERemake times the frames that follow the load
    if m and float(m.group(2)):
        out['fps'] = round(int(m.group(1)) / float(m.group(2)), 1)
    if ready and cmd_at and coc:
        s = window(rows, 0, ready); out.update(startup_cpu_s=round((s['cpu'] or 0) * ready, 1))
        l = window(rows, cmd_at, cmd_at + coc); out.update(load_cpu=l['cpu'])
        p = window(rows, cmd_at + coc + 12, 1e9)
        out.update({f'play_{k}': v for k, v in p.items()})
    if mem.exists():
        m = json.loads(mem.read_text(encoding='utf-8'))
        out.update(mem_private_mb=m['by_type'].get('private', {}).get('committed_mb'),
                   mem_private_resident_mb=m['by_type'].get('private', {}).get('resident_mb'))
    return out


def main():
    configs_path, name = Path(sys.argv[1]), sys.argv[2]
    rounds = int(sys.argv[sys.argv.index('--rounds') + 1]) if '--rounds' in sys.argv else 2
    stay = float(sys.argv[sys.argv.index('--stay') + 1]) if '--stay' in sys.argv else 20
    configs = []
    for line in configs_path.read_text(encoding='utf-8').splitlines():
        if line.strip() and not line.lstrip().startswith('#'):
            label, *extra = shlex.split(line, posix=False)
            configs.append((label, [a.strip('"') for a in extra]))
    before = hashes()
    results = []
    out_tsv = HERE / f'menu_coc/{name}.tsv'
    for rnd in range(1, rounds + 1):
        for label, extra in configs:
            r = one(label, extra, rnd, stay, name)
            results.append(r)
            print(json.dumps(r), flush=True)
            keys = sorted({k for x in results for k in x})
            with out_tsv.open('w', encoding='utf-8', newline='') as f:
                w = csv.DictWriter(f, keys, delimiter='\t'); w.writeheader(); w.writerows(results)
            time.sleep(3)
    after = hashes()
    changed = [p for p in before if before[p] != after[p]]
    held = list((HERE / 'off_hold').glob('*')) if (HERE / 'off_hold').exists() else []
    print('settings restored' if not changed else f'CHANGED: {changed}')
    print('no files left aside' if not held else f'FILES STILL ASIDE in off_hold: {[h.name for h in held]}')
    cols = ['startup', 'startup_cpu_s', 'load', 'load_cpu', 'fps', 'play_cpu', 'play_gpu', 'play_gpu_w', 'play_mhz', 'play_vram',
            'play_ws', 'play_priv', 'mem_private_resident_mb']
    print('config      ' + ' '.join(f'{c:>12}' for c in cols))
    for label, _ in configs:
        rs = [r for r in results if r['label'] == label]
        med = lambda c: statistics.median(v) if (v := [r[c] for r in rs if r.get(c) is not None]) else None
        print(f'{label:<12}' + ' '.join(f'{m:>12.2f}' if (m := med(c)) is not None else f'{"-":>12}' for c in cols))


if __name__ == '__main__':
    main()
