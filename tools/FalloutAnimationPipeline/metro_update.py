"""Apply/revert the prepared Metro script patch; never replaces the CK-edited ESP."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
import installation,test_session
from pipeline import game_directory

PATCH=ROOT/'test-output/metro-tools-20261113/metro-script-update/patch.json'

def apply():
    from production_build import lock
    with lock(PATCH.with_suffix('.install.lock')):return _apply()

def _apply():
    if test_session.running_games():raise RuntimeError('Close Fallout 4 before updating its loaded scripts. Nothing was changed.')
    game=game_directory().resolve();data=game/'Data';patch=json.loads(PATCH.read_text(encoding='utf-8'))
    if Path(patch['game']).resolve()!=game:raise ValueError('Game location changed; prepare this patch again')
    if patch['plugin']!='FAPObj_FAPMetro.esp' or installation.digest(data/patch['plugin'])!=patch['plugin_sha256']:
        raise ValueError('Metro plugin changed since preparation; regenerate the patch before applying')
    if set(patch['models'])!={'AnimatedObject.nif','Stations.nif','Track.nif'}:raise ValueError('Incomplete Metro model evidence')
    for name,expected in patch['models'].items():
        if installation.digest(data/'Meshes/FAPObjects/FAPMetro'/name)!=expected:
            raise ValueError('Metro model changed; rebuild its timetable and prepare the patch again: '+name)
    marker=PATCH.with_name('applied.json')
    active=False;old=None
    if marker.exists():
        old=json.loads(marker.read_text(encoding='utf-8'));receipt=Path(old['receipt'])
        active=json.loads(receipt.read_text(encoding='utf-8'))['state']=='installed'
    allowed={str((data/'Scripts/FAPTrain_FAPMetro.pex').resolve()),str((data/'Scripts/Source/User/FAPTrain_FAPMetro.psc').resolve())}
    changes={}
    for item in patch['files']:
        target=Path(item['destination']).resolve();source=Path(item['source']).resolve()
        if str(target) not in allowed or target in changes or source.parent!=PATCH.parent.resolve():raise ValueError('Unexpected patch file')
        if installation.digest(source)!=item['sha256']:raise ValueError('Prepared patch file changed: '+str(source))
        if not target.is_file() or installation.digest(target)!=item['sha256' if active else 'expected_before_sha256']:
            raise ValueError('Installed script was edited; refusing to overwrite it: '+str(target))
        changes[target]=source.read_bytes()
    if {str(p) for p in changes}!=allowed:raise ValueError('The patch must contain exactly the Metro controller source and PEX')
    if active:return old
    result=installation.transact(changes,label='Metro controller update 2026-11-13')
    info={'receipt':result['receipt'],'state':'installed','runtime_verified':False}
    try:installation.write(marker,json.dumps(info,indent=2).encode('utf-8'))
    except BaseException:installation.rollback(result['receipt']);raise
    return info

def rollback():
    from production_build import lock
    with lock(PATCH.with_suffix('.install.lock')):
        if test_session.running_games():raise RuntimeError('Close Fallout 4 before reverting its loaded scripts. Nothing was changed.')
        info=json.loads(PATCH.with_name('applied.json').read_text(encoding='utf-8'))
        return installation.rollback(info['receipt'])

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=('apply','rollback'));args=parser.parse_args()
    try:print(json.dumps(apply() if args.command=='apply' else rollback(),indent=2))
    except (ValueError,RuntimeError,OSError) as error:print(str(error),file=sys.stderr);sys.exit(1)

if __name__=='__main__':main()
