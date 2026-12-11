"""Build, stage and play every authored ending from one quest project."""
import argparse
import hashlib
from contextlib import contextmanager
import json
from pathlib import Path
import os
import sys
import time
from uuid import uuid4

import quest_brief
import quest_native as native
import quest_routes
import quest_runtime
import quest_session
import installation


@contextmanager
def owner(out,recover=False):
    """Serialize shared profile/publication changes and expose interrupted runs."""
    import msvcrt
    root=native.ROOT/'test-output'
    root.mkdir(exist_ok=True)
    pointer=root/'active-quest-run.json'
    with (root/'quest-workflow.lock').open('a+b') as handle:
        handle.seek(0)
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        try:
            if pointer.exists():
                active=Path(native.read_json(pointer)['run'])
                if active!=out or not recover:raise RuntimeError('Recover the previous run: '+str(active))
            quest_runtime._atomic_json(pointer,{'run':str(out)})
            try:yield
            finally:
                path=out/'session.json'
                if not path.exists() or native.read_json(path).get('restored'):pointer.unlink(missing_ok=True)
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)


def inputs(project):
    if (project/'blueprint.json').exists():
        blueprint=native.read_json(project/'blueprint.json')
        routes=native.read_json(project/'routes.json')
    else:
        blueprint,routes=quest_brief.expand(native.read_json(project/'brief.json'))
    sequence=project/'recipes.json'
    if sequence.exists():
        from quest_patterns import expand_recipe
        from quest_encounters import hunt
        recipes=native.read_json(sequence)
        if not isinstance(recipes,list) or not recipes:raise ValueError('recipes.json must be an ordered array')
        for recipe in recipes:
            if recipe.get('kind')=='hunt':
                blueprint=hunt(blueprint,recipe['spec'])
            else:
                blueprint=expand_recipe(blueprint,recipe)
        routes=native.read_json(project/'routes.json')
    if 'derive' in routes:routes=quest_routes.conversation_routes(blueprint,routes)
    return blueprint,routes


def history_chain(project,b,s):
    from quest_outcomes import sources,outcomes
    target,target_suite=b,s
    chain=[]
    seen={b['plugin'].casefold()}
    while 'history' in s:
        project=project.parent/s['history']['project']
        previous,prior_suite=inputs(project)
        quest_routes.validate(previous,prior_suite)
        plugin=previous['plugin'].casefold()
        if plugin in seen or prior_suite['cell']!=s['cell']:
            raise ValueError('Replay needs distinct quests in the same starting cell')
        seen.add(plugin)
        by_name={r['name']:r['ending'] for r in prior_suite['routes']}
        stages=set()
        for p in b.get('props',[]):
            if 'outcome_start' not in p:continue
            gate=p['outcome_start']
            for i,origin in enumerate(sources(gate)):
                if origin['plugin'].casefold()==plugin and origin['quest']==previous['quest']['editor_id']:
                    stages.update(flags[i] for flags,_ in outcomes(gate))
        names=list(s['history']['routes'].values())
        if any(not isinstance(n,str) or n not in by_name or by_name[n] not in stages for n in names):
            raise ValueError('Unknown or unbound predecessor outcome')
        if {by_name[n] for n in names}!=stages:raise ValueError('Replay must cover every bound predecessor outcome')
        chain.append((previous,prior_suite))
        b,s=previous,prior_suite
    chain.reverse()
    if chain:
        paths=[{(old['plugin'].casefold(),old['quest']['editor_id']):selected['ending']
                for old,_,selected in quest_routes.history_routes(target_suite,route,chain)} for route in target_suite['routes']]
        for prop in target.get('props',[]):
            gate=prop.get('outcome_start')
            if not gate or 'sources' not in gate:continue
            keys=[(o['plugin'].casefold(),o['quest']) for o in sources(gate)]
            covered={tuple(path.get(key) for key in keys) for path in paths}
            if covered!={tuple(flags) for flags,_ in outcomes(gate)}:
                raise ValueError('Replay must cover the declared source combinations')
    return chain


def workflow(project,out,mode,bundle=None,replace=False,install=False):
    b,s=inputs(project)
    native.scripts_for(b)
    quest_routes.validate(b,s)
    history=history_chain(project,b,s)
    if bundle is not None:bundle=bundle.resolve()
    if mode=='check':
        return dict(quest=b['quest']['editor_id'],endings=[r['ending'] for r in s['routes']],syntax_verified=True)
    out.mkdir(parents=True,exist_ok=False)
    for name,value in [('blueprint',b),('routes',s)]:quest_runtime._atomic_json(out/(name+'.json'),value)
    cache=native.ROOT/'test-output'/'quest-bundles'
    key=hashlib.sha256(native.json_bytes(b)).hexdigest()
    pointer=cache/(key+'.json')
    if mode=='run' and bundle is None and not replace:
        candidates=sorted(project.glob('build*/manifest.json'),key=lambda p:p.stat().st_mtime,reverse=True)
        if pointer.exists():
            candidates.insert(0,Path(native.read_json(pointer)['bundle'])/'manifest.json')
        for manifest in candidates:
            candidate=manifest.parent
            if not manifest.is_file() or native.read_json(candidate/'blueprint.json')!=b:continue
            try:matches=quest_session.installed_matches(b,candidate)
            except (ValueError,OSError):continue
            if matches or (not (native.GAME/'Data'/b['plugin']).exists() and
                           not native.read_json(manifest).get('replace_installed')):
                bundle=candidate
                break
    if bundle is None:
        bundle=out/'bundle'
        native.build(out/'blueprint.json',bundle,replace_installed=replace)
    elif native.read_json(bundle/'blueprint.json')!=b:
        raise ValueError('Selected bundle belongs to a different blueprint revision')
    result=dict(run=str(out),bundle=str(bundle),quest=b['quest']['editor_id'])
    if mode=='build':
        cache.mkdir(parents=True,exist_ok=True)
        quest_runtime._atomic_json(pointer,{'bundle':str(bundle.resolve())})
        return result
    with owner(out):
        result['endings']=quest_session.managed(out,b,s,bundle,replace,history=history)
        if install:
            if not quest_session.installed_matches(b,bundle):
                result['publication']=native.publish(bundle,replace_installed=replace)['receipt']
            local=Path(os.environ['LOCALAPPDATA'])/'Fallout4'
            changes=installation.enabled_lists(local,b['plugin'],b.get('masters',[]))
            try:
                result['activation_receipt']=installation.transact(changes,history=out/'activation',label='Enable verified quest')['receipt']
            except BaseException:
                if 'publication' in result:installation.rollback(result['publication'])
                raise
    quest_runtime._atomic_json(out/'result.json',result)
    cache.mkdir(parents=True,exist_ok=True)
    quest_runtime._atomic_json(pointer,{'bundle':str(bundle.resolve())})
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    for name in ('check','build','run'):
        cmd=commands.add_parser(name)
        cmd.add_argument('project',type=Path,help='Directory containing brief.json or blueprint.json and routes.json')
        if name!='check':
            cmd.add_argument('--out',type=Path)
            cmd.add_argument('--replace-installed',action='store_true')
        if name=='run':
            cmd.add_argument('--bundle',type=Path,help='Reuse an exact existing compiled revision')
            cmd.add_argument('--install',action='store_true',help='Keep and enable the verified quest after the tests pass')
    commands.add_parser('doctor')
    commands.add_parser('catalog',help='List authoring patterns and installed examples')
    commands.add_parser('recover').add_argument('run',type=Path)
    args=parser.parse_args()
    if args.command=='catalog':
        library=native.ROOT/'projects/QuestGraphExamples'
        return dict(brief='projects/SignalLedger/brief.json',full_example='projects/TheLastDelivery',defense='projects/RelayWatch',
                    recipes={p.stem.split('-')[0]:str(p) for p in sorted((library/'NativePatterns').glob('*-recipe.json'))},
                    hunt=str(library/'NativeWorkflow/hunt-bridge-raiders.json'),
                    investigation='projects/FloodMark/recipes.json',world_changes='projects/FloodMark/blueprint.json',
                    saved_outcomes='projects/ReturnRun/blueprint.json',history_replay='projects/ReturnRun/routes.json',
                    returning_cast='projects/TwoOnTheBill/blueprint.json',campaign_replay='projects/TwoOnTheBill/routes.json',
                    fx_cues='projects/AfterTheFlash/blueprint.json',
                    route_operations=['activate','use_alias','talk','menu','stage','reload_stage','near','world','item','observe','travel','defeat','supply'])
    if args.command=='doctor':
        changes=quest_session.diagnostics(True)
        return dict(game=str(native.GAME),matching_dependencies=True,temporary_files=[str(k) for k in changes])
    if args.command=='recover':
        out=args.run.resolve()
        with owner(out,recover=True):
            if (out/'session.json').exists():quest_session.restore_run(out)
        return dict(restored=True,run=str(out))
    out=getattr(args,'out',None) or native.ROOT/'test-output'/('quest-'+time.strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:6])
    return workflow(args.project.resolve(),out.resolve(),args.command,getattr(args,'bundle',None),
                    getattr(args,'replace_installed',False),getattr(args,'install',False))


if __name__=='__main__':
    try:print(json.dumps(main(),indent=2))
    except (OSError,ValueError,RuntimeError,KeyError) as e:
        print(str(e),file=sys.stderr)
        sys.exit(1)

