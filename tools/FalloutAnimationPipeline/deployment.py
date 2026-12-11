"""Animation-only updates, independent of ESP rebuilding or script deployment."""
from pathlib import Path,PureWindowsPath
import json,sys
from pipeline import ROOT,load_config,profile_data
from validate_hkx import validate
from installation import transact
sys.path.insert(0,str(ROOT/'game_test'))
from plugin_records import records
from pipeline import game_directory
GAME=game_directory()

def slots():
    result=[]
    plugins=[GAME/'Data/FAPAnimationLab.esp']
    plugins.extend(GAME/'Data'/p.name for p in (ROOT/'published').glob('*/FAP_*.esp'))
    for plugin in plugins:
        if not plugin.is_file():continue
        for r in records(plugin,{b'IDLE'}):
            path=dict(r.subs()).get(b'GNAM',b'').rstrip(b'\0').decode('utf-8')
            if path.lower().endswith('.hkx'):result.append({'label':plugin.name+' / '+r.editor_id,'path':path})
    return result

def update(source,target_path):
    from test_session import running_games
    if running_games():raise RuntimeError('Close Fallout 4 before updating a cached animation')
    path=PureWindowsPath(target_path)
    if path.is_absolute() or path.drive or '..' in path.parts or path.suffix.lower()!='.hkx':raise ValueError('Expected a relative mesh animation path')
    if not any(s['path'].lower()==str(path).lower() for s in slots()):raise ValueError('Choose a registered animation slot')
    check=validate(source,profile_data('human_third')['bones'],reader_path=load_config()['pynifly_reader'])
    if not check['valid']:raise ValueError('; '.join(check['errors']))
    target=GAME/'Data/Meshes'/Path(*path.parts)
    result=transact({target:Path(source).read_bytes()},label='Animation only: '+str(path))
    return {'transaction':result,'duration':check['duration'],'note':'ESP, scripts and repeat timing were not changed. Restart the game to clear cached animation.'}
