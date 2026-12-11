"""Turn F4SE plugins off and on by moving their DLLs between Data\\F4SE\\Plugins and disabled_mods\\.

usage: mod_switch.py off NAME.dll [NAME.dll ...] --reason "why"   (NAME relative to Data\\F4SE\\Plugins)
       mod_switch.py on NAME.dll [NAME.dll ...]
       mod_switch.py list
Moves only the DLL (a plugin without its DLL is not loaded; configs and MCM pages stay). Each move is recorded with
the file's SHA-256 in disabled_mods\\manifest.json, and `on` checks the hash before putting it back. Refuses while the
game runs. Vortex deploys these files as hard links, so its next deployment reports them as removed: choose to keep
them removed only by disabling the mod in Vortex; "Restore" brings the file back.
"""
import datetime, hashlib, json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGINS = HERE.parents[1] / 'Data/F4SE/Plugins'
HOLD = HERE / 'disabled_mods'
MANIFEST = HOLD / 'manifest.json'


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def game_running():
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq Fallout4.exe', '/NH'], capture_output=True, text=True).stdout
    return 'Fallout4.exe' in out


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ('off', 'on', 'list'):
        sys.exit(__doc__)
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8')) if MANIFEST.exists() else {}
    if sys.argv[1] == 'list':
        for name, e in manifest.items():
            print(f"{name:36s} off since {e['moved_at']}  {e['reason']}")
        return
    if game_running():
        sys.exit('Fallout 4 is running; close it first')
    args = sys.argv[2:]
    reason = args[args.index('--reason') + 1] if '--reason' in args else ''
    names = [a for i, a in enumerate(args) if a != '--reason' and (i == 0 or args[i - 1] != '--reason')]
    HOLD.mkdir(exist_ok=True)
    for name in names:
        live, held = PLUGINS / name, HOLD / name
        if sys.argv[1] == 'off':
            if not live.exists():
                print(f'{name}: not in Data\\F4SE\\Plugins, skipped'); continue
            if held.exists():
                sys.exit(f'{held} already exists')
            digest = sha256(live)
            held.parent.mkdir(parents=True, exist_ok=True)   # NAME may be a path under Plugins, like Upscaling/Streamline/x.dll
            live.rename(held)
            manifest[name] = {'sha256': digest, 'moved_at': datetime.datetime.now().isoformat(timespec='seconds'), 'reason': reason}
            print(f'{name}: off')
        else:
            if not held.exists():
                print(f'{name}: not in disabled_mods, skipped'); continue
            if live.exists():
                sys.exit(f'{live} exists; not overwriting it')
            expected = manifest.get(name, {}).get('sha256')
            if expected and sha256(held) != expected:
                sys.exit(f'{name}: hash differs from the manifest; left in disabled_mods')
            held.rename(live)
            manifest.pop(name, None)
            print(f'{name}: on')
        MANIFEST.write_text(json.dumps(manifest, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()
