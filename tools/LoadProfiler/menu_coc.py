"""Time a load from the main menu into a cell: launch through F4SE, wait for data ready,
type `coc <cell>` into the main-menu console, and time until the loading screen closes.

  python -I menu_coc.py --label base [--cell sanctuaryext] [--runs 3] [--ce key=value ...]
                        [--ini Fallout4Custom.ini:Section:key=value ...]

Startup prompts from the game's process tree are answered No (dialog_guard). Keys are only
sent while the game window is in front. The game is killed afterwards (no exit save), and any
save file the run wrote is removed. --ce sets CERemake/ce.ini keys and --ini sets
Documents/My Games/Fallout4 INI keys and --file sets keys in a game-relative INI/TOML file, for
the run only; the files' bytes are restored after. --dll runs with another CERemake.dll
(restored after).
Results: menu_coc/<label>.json and one line per run in menu_coc/results.tsv.
"""
import argparse, ctypes, json, re, shutil, subprocess, sys, time
from ctypes import wintypes
from pathlib import Path

HERE = Path(__file__).resolve().parent
GAME = HERE.parents[1]
sys.path.insert(0, str(GAME / 'Tools/FalloutAnimationPipeline'))
from dialog_guard import NoAnswerer  # noqa: E402

DOCS = Path.home() / 'Documents/My Games/Fallout4'
SAVES = DOCS / 'Saves'
SPID = DOCS / 'F4SE/po3_SpellPerkItemDistributorF4.log'
LOADS = GAME / 'CERemake/loads.txt'
CE_INI = GAME / 'CERemake/ce.ini'
CE_DLL = GAME / 'Data/F4SE/Plugins/CERemake.dll'
OUT = HERE / 'menu_coc'
OFF_HOLD = HERE / 'off_hold'   # files --off moved aside, while a run is going
MCM_SETTINGS = GAME / 'Data/MCM/Settings'   # put back after every run: plugins save their MCM pages while the game runs

user = ctypes.WinDLL('user32', use_last_error=True)
kernel = ctypes.WinDLL('kernel32', use_last_error=True)
user.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
user.MapVirtualKeyW.restype = wintypes.UINT
user.GetForegroundWindow.restype = wintypes.HWND
user.SetForegroundWindow.argtypes = [wintypes.HWND]
user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user.GetWindow.restype = wintypes.HWND
user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user.IsWindowVisible.argtypes = [wintypes.HWND]
user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user.EnumWindows.argtypes = [ENUM, wintypes.LPARAM]


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                ('th32DefaultHeapID', ctypes.c_size_t), ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD),
                ('th32ParentProcessID', wintypes.DWORD), ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD),
                ('szExeFile', wintypes.WCHAR * 260)]


kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel.Process32FirstW.argtypes = kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]


def processes():
    """(pid, parent pid, exe name lower) of every process."""
    snap = kernel.CreateToolhelp32Snapshot(2, 0); entry = PROCESSENTRY32W(); entry.dwSize = ctypes.sizeof(entry); rows = []
    ok = kernel.Process32FirstW(snap, ctypes.byref(entry))
    while ok:
        rows.append((entry.th32ProcessID, entry.th32ParentProcessID, entry.szExeFile.lower()))
        ok = kernel.Process32NextW(snap, ctypes.byref(entry))
    kernel.CloseHandle(snap)
    return rows


def game_pids():
    return [pid for pid, _, name in processes() if name == 'fallout4.exe']


def main_window(pid):
    """Largest visible unowned top-level window of the game process."""
    found = []
    def visit(hwnd, _):
        owner = wintypes.DWORD(); user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user.IsWindowVisible(hwnd) and not user.GetWindow(hwnd, 4):  # GW_OWNER
            r = wintypes.RECT(); user.GetWindowRect(hwnd, ctypes.byref(r))
            found.append(((r.right - r.left) * (r.bottom - r.top), hwnd))
        return True
    user.EnumWindows(ENUM(visit), 0)
    return max(found)[1] if found else None


def focus(hwnd):
    # Alt tap so Windows lets us bring the window forward. It carries Alt's real scan code: with scan code 0 the
    # game sees key 0, which F4SE Menu Framework matches to unbound hotkeys (it toggled Upscaling's DLSS-NR).
    alt = user.MapVirtualKeyW(0x12, 0) & 0xFF
    user.keybd_event(0x12, alt, 0, 0); user.SetForegroundWindow(hwnd); user.keybd_event(0x12, alt, 2, 0)
    time.sleep(.3)
    return user.GetForegroundWindow() == hwnd


def tap(vk, hwnd):
    """Virtual-key tap (the console reads virtual keys), only into the game window."""
    if user.GetForegroundWindow() != hwnd:
        raise RuntimeError('game window lost focus; no key sent')
    scan = user.MapVirtualKeyW(vk, 0) & 0xFF
    user.keybd_event(vk, scan, 0, 0); time.sleep(.12); user.keybd_event(vk, scan, 2, 0); time.sleep(.06)


def type_text(text, hwnd):
    for ch in text.upper():
        tap(0x20 if ch == ' ' else ord(ch), hwnd)


def lines(path):
    return path.read_text(encoding='utf-8', errors='replace').splitlines() if path.exists() else []


def set_ini_bytes(path, section, key, value):
    """Set key=value in [section] (added if missing); returns the original bytes."""
    data = path.read_bytes(); nl = b'\r\n' if b'\r\n' in data else b'\n'
    text = data.decode('latin-1'); rows = re.split(r'\r?\n', text)   # a bare LF in a CRLF file still ends a row
    start = next((i for i, r in enumerate(rows) if r.strip().lower() == f'[{section.lower()}]'), None) if section else 0
    if start is None:
        rows += [f'[{section}]', f'{key}={value}']
    else:
        end = next((i for i in range(start + 1, len(rows)) if rows[i].strip().startswith('[')), len(rows)) if section else len(rows)
        hit = next((i for i in range(start, end) if re.match(rf'\s*{re.escape(key)}\s*=', rows[i], re.I)), None)
        if hit is None:
            rows.insert(end if rows[end - 1].strip() else end - 1, f'{key}={value}')
        else:
            rows[hit] = f'{key}={value}'
    path.write_bytes(nl.decode().join(rows).encode('latin-1'))
    return data


def screenshot(hwnd, path):
    """GDI copy of the game window (not desktop automation), quarter size."""
    ps = (f"Add-Type -AssemblyName System.Drawing;$b=New-Object System.Drawing.Bitmap {{w}},{{h}};"
          f"[System.Drawing.Graphics]::FromImage($b).CopyFromScreen({{x}},{{y}},0,0,$b.Size);"
          f"$s=New-Object System.Drawing.Bitmap $b,([int]({{w}}/4)),([int]({{h}}/4));$s.Save('{path}')")
    r = wintypes.RECT(); user.GetWindowRect(hwnd, ctypes.byref(r))
    subprocess.run(['powershell', '-NoProfile', '-Command', ps.format(w=r.right - r.left, h=r.bottom - r.top, x=r.left, y=r.top)],
                   capture_output=True, timeout=30)


def one_run(args, index):
    if game_pids():
        raise RuntimeError('Fallout 4 is already running')
    saves_before = {p.name: p.stat().st_mtime for p in SAVES.iterdir() if p.is_file()}
    loads_before = len(lines(LOADS))
    launch = time.time()
    loader = subprocess.Popen([str(GAME / 'f4se_loader.exe')], cwd=str(GAME))
    guard = NoAnswerer(lambda: game_pids() + ([loader.pid] if loader.poll() is None else []), report=None); guard.start()
    result = {'run': index, 'cell': args.cell, 'launched': time.strftime('%H:%M:%S', time.localtime(launch))}
    try:
        ready = lambda: SPID.exists() and SPID.stat().st_mtime > launch and 'MAIN MENU DISTRIBUTION' in SPID.read_text(errors='replace')
        if args.at is None:
            while time.time() - launch < 180 and not ready():
                time.sleep(.1)
            if not ready():
                raise RuntimeError('no data-ready line within 180 s')
            result['data_ready_s'] = round(time.time() - launch, 2)
            time.sleep(args.settle)
        else:                                      # type the command at a fixed time, data ready or not
            while time.time() - launch < args.at:
                time.sleep(.1)
        pids = game_pids()
        if not pids:
            raise RuntimeError('game exited before the main menu')
        hwnd = main_window(pids[0])
        if not hwnd or not focus(hwnd):
            raise RuntimeError('could not bring the game window to the front; no keys sent')
        tap(0xC0, hwnd); time.sleep(1.5)          # ~ opens the console
        type_text(f'coc {args.cell}', hwnd)
        count = len(lines(LOADS))
        tap(0x0D, hwnd); command = time.time()
        result['command_at_s'] = round(command - launch, 2)
        done = None
        while time.time() - command < 120 and game_pids():
            new = lines(LOADS)[count:]
            if 'data_ready_s' not in result and ready():
                result['data_ready_s'] = round(time.time() - launch, 2)
            if done is None and any(' loading_screen: ' in l for l in new):
                done = time.time(); result['coc_to_ingame_s'] = round(done - command, 2)
            if done and (any(' after load: ' in l for l in new) or time.time() - done > 15):
                break
            time.sleep(.05)
        if done is None:
            raise RuntimeError('no loading screen logged within 120 s of the coc command')
        new = lines(LOADS)[loads_before:]
        result['ce_lines'] = new
        screen = next(l for l in new if ' loading_screen: ' in l)
        result['loading_screen_s'] = float(re.search(r'loading_screen: ([\d.]+) s', screen).group(1))
        result['read_mb'] = int(re.search(r'read (\d+) MB', screen).group(1))
        start_line = next((l for l in new if ' startup: ' in l), '')
        m = re.search(r'startup: ([\d.]+) s', start_line); result['ce_startup_s'] = float(m.group(1)) if m else None
        after = next((l for l in new if ' after load: ' in l), '')
        m = re.search(r'longest frame (\d+) ms', after); result['after_longest_frame_ms'] = int(m.group(1)) if m else None
        if args.shot:
            OUT.mkdir(exist_ok=True); screenshot(hwnd, OUT / f'{args.label}_{index}.png')
        if args.stay:                              # keep playing (standing still) for sampling and gameplay profiles
            time.sleep(args.stay)
    finally:
        guard.stop()
        result['dialogs'] = [{k: d[k] for k in ('title', 'text', 'answered')} for d in guard.dialogs]
        subprocess.run(['taskkill', '/F', '/IM', 'Fallout4.exe'], capture_output=True)
        t = time.time()
        while game_pids() and time.time() - t < 15:
            time.sleep(.3)
        for p in SAVES.iterdir():
            if p.is_file() and p.name not in saves_before and p.stat().st_mtime >= launch - 1:
                p.unlink(); result.setdefault('removed_saves', []).append(p.name)
            elif p.is_file() and p.name in saves_before and p.stat().st_mtime != saves_before[p.name]:
                result.setdefault('changed_saves', []).append(p.name)
        result.setdefault('missing_saves', [n for n in saves_before if not (SAVES / n).exists()])
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--label', required=True); ap.add_argument('--cell', default='sanctuaryext')
    ap.add_argument('--runs', type=int, default=1); ap.add_argument('--settle', type=float, default=4.0)
    ap.add_argument('--ce', action='append', default=[]); ap.add_argument('--ini', action='append', default=[])
    ap.add_argument('--file', action='append', default=[], help='game-relative path:Section:key=value (INI or TOML)')
    ap.add_argument('--dll', help='CERemake.dll to run with (path relative to this folder or absolute)')
    ap.add_argument('--shot', action='store_true')
    ap.add_argument('--stay', type=float, default=0, help='seconds to stay in the cell after the after-load line before the game is killed')
    ap.add_argument('--at', type=float, help='send the coc command this many seconds after launch instead of after data ready')
    ap.add_argument('--off', action='append', default=[], help='game-relative file to move aside for the run (a plugin DLL, for example)')
    args = ap.parse_args()
    restore = {p: p.read_bytes() for p in MCM_SETTINGS.glob('*.ini')}   # plugins save MCM settings during a run
    applied = {}   # bytes as the game starts; a file that differs at the end was rewritten by the game
    rewritten = []
    moved = []   # (game path, holding path): files moved aside for the run
    try:
        for name in args.off:
            src = GAME / name; held = OFF_HOLD / src.name
            if held.exists():
                raise RuntimeError(f'{held} already exists: an earlier run did not put it back')
            OFF_HOLD.mkdir(exist_ok=True); src.rename(held); moved.append((src, held))
        if args.dll:
            restore[CE_DLL] = CE_DLL.read_bytes(); CE_DLL.write_bytes((HERE / args.dll).read_bytes())
        for item in args.ce:
            key, value = item.split('=', 1); restore.setdefault(CE_INI, CE_INI.read_bytes())
            set_ini_bytes(CE_INI, None, key, value)
        for item in args.ini:
            name, section, rest = item.split(':', 2); key, value = rest.split('=', 1); path = DOCS / name
            restore.setdefault(path, path.read_bytes()); set_ini_bytes(path, section, key, value)
        for item in args.file:
            name, section, rest = item.split(':', 2); key, value = rest.split('=', 1); path = GAME / name
            restore.setdefault(path, path.read_bytes()); set_ini_bytes(path, section, key, value)
        applied = {p: p.read_bytes() for p in restore}
        runs = []
        for i in range(args.runs):
            r = one_run(args, i + 1); runs.append(r)
            print(json.dumps({k: v for k, v in r.items() if k != 'ce_lines'}), flush=True)
            time.sleep(3)
    finally:
        rewritten = [p.name for p, data in applied.items() if p.read_bytes() != data]
        for name in rewritten:   # keep the game's version for a diff
            (OUT / 'rewritten').mkdir(parents=True, exist_ok=True)
            shutil.copy2(next(p for p in applied if p.name == name), OUT / 'rewritten' / f'{args.label}.{name}')
        for path, data in restore.items():
            if path.read_bytes() != data:
                path.write_bytes(data)
        for src, held in moved:
            held.rename(src)
        if rewritten:
            print(f'put back files the game rewrote during the run: {rewritten}', flush=True)
    OUT.mkdir(exist_ok=True)
    changes = args.ce + args.ini + args.file + ([f'dll={args.dll}'] if args.dll else []) + [f'off={n}' for n in args.off]
    saved = OUT / f'{args.label}.json'   # runs accumulate across invocations of one label
    earlier = json.loads(saved.read_text())['runs'] if saved.exists() else []
    for r in runs:
        r['rewritten_by_game'] = rewritten
    saved.write_text(json.dumps({'label': args.label, 'changes': changes, 'runs': earlier + runs}, indent=1))
    with open(OUT / 'results.tsv', 'a', encoding='utf-8') as f:
        for r in runs:
            f.write('\t'.join(map(str, (time.strftime('%Y-%m-%d %H:%M'), args.label, r['cell'], r.get('data_ready_s'), r.get('coc_to_ingame_s'),
                                        r.get('loading_screen_s'), r.get('read_mb'), r.get('after_longest_frame_ms'), ' '.join(changes)))) + '\n')
    cocs = [r['coc_to_ingame_s'] for r in runs]
    print(f"{args.label}: coc->in-game {cocs} (mean {sum(cocs)/len(cocs):.2f} s); loading screen {[r['loading_screen_s'] for r in runs]}; "
          f"data ready {[r['data_ready_s'] for r in runs]}")


if __name__ == '__main__':
    main()
