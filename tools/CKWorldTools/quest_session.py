"""Temporary F4SE quest QA, using the existing transaction, profile and owned-process implementations."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from uuid import uuid4

import quest_native as native
import quest_runtime
from quest_live import LiveQuest
from quest_routes import run_routes
import installation
import test_session
from f4se_test import Process

ROOT,GAME=native.ROOT,native.GAME
PLUGINS=GAME/'Data/F4SE/Plugins'
SOURCES={
    'devbench.dll':('devbench/build/fallout4/windows/x64/releasedbg/devbench.dll','27c2cbc2dfc62c6985a6f8ae5a7b36af7672c8bcb098b9d0e23a386427097e0b'),
    'CKWPhysicsProbe.dll':('physics-probe/v3/CKWPhysicsProbe.dll','86ae86aa90351a312eca10dc7f1e7aeaa9dcce8d0a6cb9904726ee055aef7e5e')}


def diagnostics(physics):
    directory=Path(os.environ.get('CKWT_QA_TOOLS',Path.home()/'source/fo4-roadmap-work'))
    changes={}
    for name,(relative,sha) in SOURCES.items():
        if name=='CKWPhysicsProbe.dll' and not physics:continue
        installed=PLUGINS/name
        if installed.exists() and installation.digest(installed)==sha:continue
        source=directory/relative
        if not source.is_file() or installation.digest(source)!=sha:
            raise ValueError(f'Missing matching {name} at {source}; set CKWT_QA_TOOLS to the tool checkout')
        changes[installed]=source.read_bytes()
    bundle=ROOT/'native/quest_runtime/bundle-v10'
    manifest=native.read_json(bundle/'manifest.json')
    if test_session.file_version(GAME/'Fallout4.exe') not in (manifest['runtime'],manifest['runtime']+'.0'):
        raise ValueError('Quest Runtime requires Fallout 4 '+manifest['runtime'])
    if not (GAME/'f4se_loader.exe').is_file():raise ValueError('F4SE loader missing')
    for target,info in manifest['files'].items():
        dest=GAME/'Data'/target
        if dest.exists() and installation.digest(dest)==info['sha256']:continue
        source=bundle/info['source']
        if installation.digest(source)!=info['sha256']:raise ValueError('Service bundle hash mismatch: '+target)
        changes[dest]=source.read_bytes()
    changes[PLUGINS/'devbench/config.json']=(ROOT/'quest-devbench.json').read_bytes()
    return changes


def restore_run(out):
    path=out/'session.json'
    state=native.read_json(path)
    if state.get('restored'):return
    if not re.fullmatch(r'QuestQA_[0-9a-f]{32}',state['checkpoint']):
        raise ValueError('Invalid QA checkpoint identity')
    if test_session.running_games():raise RuntimeError('Exit the game before recovering '+str(out))
    profile=state.get('profile')
    if profile:
        if not Path(state['profile']).resolve().is_relative_to(out/'profile'):
            raise ValueError('Session profile belongs to a different run')
        if test_session.LOCK.exists() and native.read_json(test_session.LOCK).get('journal')!=state['profile']:
            raise ValueError('Another test owns the game profile')
    elif test_session.LOCK.exists():
        lock=native.read_json(test_session.LOCK)
        journal=Path(lock.get('journal',''))
        if journal.is_relative_to(out/'profile'):profile=journal
    history=out/'temporary-files'
    for receipt in sorted(history.glob('*/receipt.json'),reverse=True):
        tx=native.read_json(receipt)
        if tx['state'] in ('rolled-back','reverted-after-failure'):continue
        config=PLUGINS/'devbench/config.json'
        entry=next((x for x in tx['files'] if Path(x['path'])==config),None)
        if entry and config.exists() and installation.digest(config) not in (entry['after_sha256'],entry['before_sha256']):
            expected=out/'devbench-config.json'
            if installation.digest(expected)==entry['after_sha256'] and native.read_json(config)==native.read_json(expected):
                installation.write(config,expected.read_bytes())
        installation.rollback(receipt)
    receipts=list((out/'publication').glob('*/receipt.json'))
    if state.get('publication') and Path(state['publication']) not in receipts:
        receipt=Path(state['publication']).resolve()
        if not receipt.is_relative_to(ROOT/'install-history'):raise ValueError('Unexpected publication receipt')
        receipts.append(receipt)
    for receipt in receipts:
        if native.read_json(receipt)['state'] not in ('rolled-back','reverted-after-failure'):installation.rollback(receipt)
    if profile:test_session.restore(profile)
    settings=test_session.documents()/'My Games/Fallout4'
    # Archive only this run's unique save folder and exact named checkpoint.
    folder=settings/state['checkpoint']
    if folder.is_dir():shutil.move(str(folder),str(out/'saves'))
    for slot in [state['checkpoint'],*(state['checkpoint']+'_history'+str(i+1) for i in range(state.get('history_count',0))),
                 *(state['checkpoint']+'_branch'+str(i) for i in state.get('branch_saves',[]))]:
        for ext in ('.fos','.f4se'):
            src=settings/'Saves'/(slot+ext)
            if src.exists():
                (out/'saves').mkdir(exist_ok=True)
                shutil.move(str(src),str(out/'saves'/src.name))
    state['restored']=True
    quest_runtime._atomic_json(path,state)


def installed_matches(b,bundle):
    manifest=native.read_json(bundle/'manifest.json')
    plan,fragment,aliases,sources=native.scripts_for(b)
    expected={b['plugin']:b['plugin']}
    for name in sources:
        expected['Scripts/'+name+'.pex']='compiled/'+name+'.pex'
        expected['Scripts/Source/User/'+name+'.psc']='source/'+name+'.psc'
    if set(expected)!=set(manifest['files']):raise ValueError('Bundle inventory differs')
    for target,rel in expected.items():
        info=manifest['files'][target]
        if rel!=info['source'] or installation.digest(bundle/rel)!=info['sha256']:
            raise ValueError('Bundle file differs: '+target)
    if (bundle/b['plugin']).read_bytes()!=native.assembled(b,plan,fragment,aliases,GAME)[0]:
        raise ValueError('Bundle plugin differs from authored records')
    if any((bundle/'source'/(k+'.psc')).read_text(encoding='utf-8')!=v for k,v in sources.items()):
        raise ValueError('Bundle source differs from blueprint')
    return all((GAME/'Data'/k).is_file() and installation.digest(GAME/'Data'/k)==manifest['files'][k]['sha256'] for k in expected)


def managed(out,b,s,bundle,replace,history=None):
    from lighting_lab.session import require_closed
    if test_session.running_games() or test_session.LOCK.exists():raise RuntimeError('An existing game or test profile is active')
    from quest_outcomes import sources
    history=history or []
    suites=[s,*(suite for _,suite in history)]
    changes=diagnostics(any('near' in step or 'world' in step for suite in suites
                            for steps in [suite['intro'],*(r['steps'] for r in suite['routes'])] for step in steps))
    installed=installed_matches(b,bundle)
    if not installed:require_closed()
    state=dict(checkpoint='QuestQA_'+uuid4().hex,restored=False,publication=None,profile=None)
    def save():quest_runtime._atomic_json(out/'session.json',state)
    save()
    game=client=None
    try:
        # Snapshot the real player profile before Vortex can discover any staged ESP.
        service='CKWTQuestRuntime.esp'
        staged={b['plugin']:bundle/b['plugin'],service:ROOT/'native/quest_runtime/bundle-v10'/service}
        source_plugins=list(dict.fromkeys([*(old['plugin'] for old,_ in history),
            *(origin['plugin'] for p in b.get('props',[]) if 'outcome_start' in p for origin in sources(p['outcome_start']))]))
        if history:state['history_count']=len(s['routes'])
        state['branch_saves']=[i for i,r in enumerate(s['routes'],1)
                               if history or any('reload_stage' in step for step in r['steps'])]
        profile=test_session.prepare(s['cell'],[service,*source_plugins,b['plugin']],history=out/'profile',
                                     save_subdir=state['checkpoint'],pin_test_plugins=True,staged=staged)
        state['profile']=profile['journal']
        save()
        if not installed:
            state['publication']=native.publish(bundle,replace_installed=replace,history=out/'publication')['receipt']
            save()
        verified=native.verify(bundle,GAME/'Data'/b['plugin'])
        if not verified['ok']:raise ValueError(verified['differences'])
        registry=out/'runtime-registry.json'
        if quest_runtime.REGISTRY.exists():shutil.copyfile(quest_runtime.REGISTRY,registry)
        for i,(previous,suite) in enumerate(history):
            stem='predecessor' if len(history)==1 else f'predecessor-{i+1}'
            prior_path=out/(stem+'.json')
            quest_runtime._atomic_json(prior_path,previous)
            quest_runtime._atomic_json(out/(stem+'-routes.json'),suite)
            quest_runtime.configure(prior_path,registry=registry)
        quest_runtime.configure(out/'blueprint.json',registry=registry)
        changes[quest_runtime.REGISTRY]=registry.read_bytes()
        (out/'devbench-config.json').write_bytes(changes[PLUGINS/'devbench/config.json'])
        installation.transact(changes,history=out/'temporary-files',label='Quest QA tools')
        conflicts=test_session.profile_changes(profile)
        if conflicts:raise RuntimeError('Test plugin pins differ: '+str(conflicts))
        if any(master.lower().endswith('.esp') for master in b.get('masters',[])):
            # The INI pins select the files. Fallout also consults the profile
            # order for ESP masters; a newly discovered child can come first.
            # Both original lists are already in the disposable profile journal.
            ordered=profile['plugins']
            lists={Path(f['path']).name.lower():Path(f['path']) for f in profile['files']}
            installation.write(lists['plugins.txt'],''.join('*'+p+'\r\n' for p in ordered if p.lower()!='fallout4.esm').encode())
            installation.write(lists['loadorder.txt'],''.join(p+'\r\n' for p in ordered).encode())
            conflicts=test_session.profile_changes(dict(profile,plugin_selection='lists'))
            if conflicts:raise RuntimeError('Master order differs: '+str(conflicts))
        game=Process([],cwd=GAME,env=dict(os.environ,SteamAppId='377160',SteamGameId='377160'),
                     creationflags=subprocess.CREATE_NO_WINDOW)
        deadline=time.monotonic()+150
        detail=''
        while time.monotonic()<deadline:
            if game.poll() is not None:raise RuntimeError('Test game exited during startup: '+detail)
            if game.pid:
                try:
                    candidate=LiveQuest(out/'startup.json',b['quest']['editor_id'])
                    if int(candidate.instance.split('-')[0])==game.pid:
                        client=candidate
                        menus=client.call('menu',action='list')['openMenus']
                        if 'HUDMenu' in menus and 'LoadingMenu' not in menus:break
                except (OSError,ValueError,RuntimeError) as e:detail=str(e)
            time.sleep(.5)
        else:raise TimeoutError('Game HUD unavailable: '+detail)
        state['instance']=client.instance
        save()
        return run_routes(b,s,out,state['checkpoint'],client.instance,history=history)
    finally:
        try:
            if game:
                try:
                    if client and game.poll() is None:
                        try:client.console('qqq')
                        except (OSError,RuntimeError):pass
                    try:game.wait(timeout=12)
                    except subprocess.TimeoutExpired:
                        game.terminate()
                        game.wait(timeout=35)
                finally:game.close()
        finally:restore_run(out)

