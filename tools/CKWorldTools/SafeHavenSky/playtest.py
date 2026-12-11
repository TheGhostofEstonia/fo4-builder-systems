"""Launch a disposable F4SE session for sky inspection, then restore its profile."""
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import time
import uuid
from weather import GAME, HERE, PLUGIN
sys.path.insert(0,str(HERE.parent))
from quest_live import LiveQuest
from quest_session import diagnostics, PLUGINS
from installation import rollback, transact
from f4se_test import Process
import test_session


def run(output, surface_lab=False, spring_test=False):
    output.mkdir(parents=True,exist_ok=False)
    client=process=receipt=profile=candidate=None
    changes={p:b for p,b in diagnostics(False).items() if p in (PLUGINS/'devbench.dll',PLUGINS/'devbench/config.json')}
    changes[PLUGINS/'SafeHavenSkyProbe.flag']=b''
    probe=PLUGINS/'SafeHavenSkyProbe.csv'
    if probe.exists():raise FileExistsError(f'Preserve previous QA data before this run: {probe}')
    try:
        plugins=['000UPTFINAL.esp' if spring_test else PLUGIN]
        if surface_lab:
            from surface_lab import FILE,build
            from weather import STAGE
            if test_session.running_games():raise RuntimeError('Close the running game before staging the lab.')
            surface_probe=PLUGINS/'SafeHavenSurface.csv'
            if surface_probe.exists():raise FileExistsError(surface_probe)
            changeset={GAME/'Data'/FILE:build().read_bytes()}
            for name in ('Meshes/SafeHavenSky/SurfaceFall.nif','F4SE/Plugins/SafeHavenSky.dll'):
                changeset[GAME/'Data'/name]=(STAGE/name).read_bytes()
            candidate=transact(changeset,history=output/'candidate',label='Interior precipitation test')['receipt']
            plugins.append(FILE)
        profile=test_session.prepare('QASmoke',plugins,history=output/'profile',
            save_subdir='QuestQA_'+uuid.uuid4().hex,pin_test_plugins=True)
        if spring_test:
            # The profile journal already owns this file and restores it on exit.
            prefs=test_session.documents()/'My Games/Fallout4/Fallout4Prefs.ini'
            test_session.write(prefs,test_session.ini_setting(prefs.read_bytes(),'GamePlay','iDifficulty','4'))
        receipt=transact(changes,history=output/'diagnostics',label='Safe Haven sky inspection')['receipt']
        process=Process([],cwd=GAME,env=dict(os.environ,SteamAppId='377160',SteamGameId='377160'),creationflags=subprocess.CREATE_NO_WINDOW)
        deadline=time.monotonic()+210
        while time.monotonic()<deadline:
            if process.poll() is not None:raise RuntimeError(f'Test game exited during startup: {process.poll():#x}')
            try:
                client=LiveQuest(None,None)
                if int(client.instance.split('-')[0])==process.pid and (client.call('inspect',kind='scene').get('cell') or {}).get('formId')==0x1f7a9:break
            except (OSError,ValueError,RuntimeError):pass
            time.sleep(.8)
        else:raise TimeoutError('No QASmoke scene from owned test game')
        if spring_test:
            def observed(cmd,prefix):
                capture_id=client.call('console',command=cmd,capture=True)['captureId']
                for _ in range(60):
                    lines=client.call('console',action='read',captureId=capture_id).get('lines',[])
                    for line in lines:
                        if line.lower().startswith(prefix):return line
                    time.sleep(.12)
                raise RuntimeError(f'{cmd} did not return its status: {lines}')
            difficulty=observed('getini "iDifficulty:GamePlay"','inisetting')
            assert difficulty.strip().endswith('>> 4'),difficulty
            god=observed('tgm','god mode')
            if 'disabled' in god.lower():god=observed('tgm','god mode')
            assert 'enabled' in god.lower(),god
            (output/'test-settings.json').write_text(json.dumps(dict(difficulty=difficulty,godMode=god),indent=2))
        (output/'ready.json').write_text(json.dumps({'instance':client.instance}))
        client.console('coc SafeHavenFallLab' if surface_lab else 'cow 000UPT 0 0')
        deadline=time.monotonic()+840
        while process.poll() is None and not (output/'finish').exists() and time.monotonic()<deadline:time.sleep(.4)
    finally:
        try:
            if process:
                try:
                    if client and int(client.instance.split('-')[0])==process.pid:client.console('qqq')
                except (OSError,RuntimeError):pass
                try:process.wait(timeout=12)
                except subprocess.TimeoutExpired:process.terminate();process.wait(timeout=30)
                process.close()
        finally:
            try:
                if receipt and probe.exists():shutil.move(probe,output/'sky-opacity.csv')
                surface_probe=PLUGINS/'SafeHavenSurface.csv'
                if receipt and surface_probe.exists():shutil.move(surface_probe,output/'surface-contacts.csv')
                if receipt:
                    cfg=PLUGINS/'devbench/config.json'
                    if json.loads(cfg.read_bytes())==json.loads(changes[cfg]):cfg.write_bytes(changes[cfg])
                    rollback(receipt)
            finally:
                try:
                    if profile:test_session.restore(profile['journal'])
                finally:
                    if candidate:rollback(candidate)


if __name__=='__main__':run(Path(sys.argv[1]).resolve(),'--surface-lab' in sys.argv[2:],'--spring-test' in sys.argv[2:])

