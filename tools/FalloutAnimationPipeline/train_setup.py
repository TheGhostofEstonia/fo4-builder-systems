"""One-call train setup from a route plan: project, Blender build, operations report, staging, optional install and playtest.

setup() writes <name>.project.json beside the plan, builds it (object_project.build), reports the operations findings,
stages FAPObj_<identifier>.esp into the plan's cell (source plugin resolved under the game Data folder, `ground` floor
included) and with install=True publishes it (object_project.install). The last result and every active install receipt
are kept in <name>.setup.json beside the plan, so uninstall() can roll the installs back newest first. Only install and
playtest write the console batch <game>/<identifier>.txt (`bat <identifier>` in the console teleports to the first platform).
status() is the cheap state the window polls; setup(playtest=True) installs when needed and then plays; playtest() adds a
report read from the session's Papyrus log (FAP_TRAIN| departures, arrivals, parking moves, script errors, crash).
Expected failures raise SetupError with a plain-language message; anything unexpected propagates.
CLI: python train_setup.py setup PLAN [--install] [--playtest] | playtest PLAN | uninstall PLAN | status PLAN
"""
from pathlib import Path
import json,subprocess,sys
ROOT=Path(__file__).resolve().parent
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
import route_plan,object_project

TELEPORT_LIFT_UNITS=10.0

class SetupError(Exception):
    """An expected failure, with a message the user can act on."""

def state_path(plan_path,plan):return Path(plan_path).resolve().parent/(str(plan.get('name') or 'MyLine')+'.setup.json')

def read_state(plan_path,plan):
    path=state_path(plan_path,plan)
    try:return json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:return {}
    except ValueError:raise SetupError(f'{path.name} is damaged; delete it (installed files then have to be removed by hand or with object_project.py rollback).') from None

def write_state(plan_path,plan,state):
    from installation import write
    write(state_path(plan_path,plan),json.dumps(state,indent=2,default=str).encode('utf-8'))

def load_plan(plan_path):
    try:return route_plan.load(plan_path)
    except FileNotFoundError:raise SetupError(f'The route plan does not exist: {plan_path}') from None
    except ValueError as error:raise SetupError(f'The route plan cannot be read: {error}') from None

def check_stop(stop,step):
    if stop is not None and stop.is_set():raise SetupError(f'Setup stopped before {step}.')

def teleport(plan,config,manifest):
    """Console teleport target: the first station's platform top (manifest platforms + placement centre), else 1 m above
    the station's track point; z gets TELEPORT_LIFT_UNITS so the player lands on the surface."""
    p=plan['placement'];cx,cy,cz=(float(v) for v in p['center']);units=float(config.get('units_per_meter',route_plan.UNITS))
    first=next((q for q in manifest.get('platforms') or [] if int(q.get('station',-1))==0),None)
    if first:x,y=first['center_units'][:2];z=first.get('top_units',first['center_units'][2])
    else:
        from object_route import Route
        r=Route(config);(px,py,pz),_=r.point(r.stations[0]);x,y,z=px*units,py*units,(pz+1)*units
    return {'cell':p['cell'],'x':round(x+cx,1),'y':round(y+cy,1),'z':round(z+cz+TELEPORT_LIFT_UNITS,1),'bat':p['identifier']}

def batch_text(target):
    return f"coc {target['cell']}\r\nplayer.setpos x {target['x']}\r\nplayer.setpos y {target['y']}\r\nplayer.setpos z {target['z']}\r\n"

def write_batch(target,emit):
    """<game>/<identifier>.txt: `bat <identifier>` loads the cell and stands the player on the first platform."""
    from installation import write
    path=object_project.GAME/(target['bat']+'.txt');write(path,batch_text(target).encode('ascii'))
    emit(f"Console batch written: type  bat {target['bat']}  in the game console to stand on the first platform.");return str(path)

def findings(manifest):
    """(errors, warnings) messages from the build's operations report."""
    path=(manifest.get('operations') or {}).get('report_json')
    if not path or not Path(path).is_file():return [],[]
    items=json.loads(Path(path).read_text(encoding='utf-8')).get('findings',[])
    return [f['message'] for f in items if f.get('severity')=='error'],[f['message'] for f in items if f.get('severity')=='warning']

def install_plan(staged,plugin_name):
    """object_project.install with its refusals turned into instructions."""
    try:return object_project.install(staged)
    except RuntimeError as error:
        if 'Close Fallout 4' in str(error):raise SetupError('Fallout 4 is running. Close the game, then install again.') from None
        raise
    except ValueError as error:
        text=str(error)
        if 'changed outside the builder' in text:
            raise SetupError(f'The installed {plugin_name} was changed outside this tool (probably saved in the Creation Kit). Copy it somewhere safe '
                             'if you want to keep those edits, then delete it from the Data folder and install again.') from None
        if 'edited or is unowned' in text:
            raise SetupError('An installed file was edited or belongs to something else: '+text.split(': ',1)[-1]+'. Move it somewhere safe, then install again.') from None
        if 'Enable the required master first' in text:
            raise SetupError(f"Enable {text.split(': ',1)[-1]} in your load order (Plugins.txt) first, then install again.") from None
        raise SetupError('Install refused: '+text) from None

def setup(plan_path,emit=print,install=False,stop=None,playtest=False):
    """plan -> project -> build -> operations -> stage (-> install) (-> playtest). Returns {project, manifest, plan, plugin,
    operations, errors, warnings, installed, receipt, teleport} (+ playtest: playtest()'s result when playtest=True, which
    implies install); operations errors are reported, never fatal."""
    plan_path=Path(plan_path).resolve()
    if playtest:
        now=status(plan_path)
        if now['installed'] and not now['stale']:
            plan=load_plan(plan_path);result={k:v for k,v in read_state(plan_path,plan).items() if k!='receipts'}
            emit('Already installed and up to date: starting the playtest.')
        else:result=setup(plan_path,emit=emit,install=True,stop=stop)
        check_stop(stop,'the playtest');result['playtest']=run_playtest(plan_path,emit=emit,stop=stop);return result
    plan=load_plan(plan_path)
    problems=[p for p in route_plan.validate(plan,operations=False) if p['severity']=='error']
    if problems:raise SetupError('Fix the route plan first:\n'+'\n'.join('- '+p['message'] for p in problems[:8])+(f'\n(and {len(problems)-8} more)' if len(problems)>8 else ''))
    state=read_state(plan_path,plan);p=plan['placement']
    source_plugin=object_project.GAME/'Data'/p['source_plugin']
    if not source_plugin.is_file():raise SetupError(f"The source plugin {p['source_plugin']} is not in the game Data folder ({source_plugin.parent}).")
    check_stop(stop,'writing the project')
    project=route_plan.write_project(plan,plan_path);emit(f'1/5 Project written: {project}')
    check_stop(stop,'the Blender build')
    emit('2/5 Building the train, stations and track in Blender (this takes a minute or more)...')
    try:manifest=object_project.build(project,emit=lambda line:None if str(line).startswith('Operations ') else emit(line))
    except (ValueError,RuntimeError,subprocess.SubprocessError,FileNotFoundError) as error:raise SetupError(f'The Blender build failed: {error}') from None
    config=object_project.project_config(project);output=Path(config['output'])
    errors,warnings=findings(manifest)
    emit(f'3/5 Operations check: {len(errors)} problem(s), {len(warnings)} warning(s)'+(' - see operations-report.md in the build folder.' if errors or warnings else '.'))
    for message in errors:emit('  Problem: '+message)
    for message in warnings:emit('  Warning: '+message)
    check_stop(stop,'staging')
    emit(f"4/5 Staging FAPObj_{p['identifier']}.esp into cell {p['cell']} of {p['source_plugin']}...")
    stage_options={}
    if p.get('light') or p.get('stable_ids') or plan_path.with_suffix('.formids.json').exists():
        stage_options=dict(light=p.get('light',False),ledger_path=plan_path.with_suffix('.formids.json'),allow_retire=p.get('allow_retire',False))
    try:staged=object_project.stage(project,source_plugin,p['cell'],p['identifier'],tuple(float(v) for v in p['center']),**stage_options)
    except (ValueError,RuntimeError,subprocess.SubprocessError,FileNotFoundError) as error:raise SetupError(f'Staging failed: {error}') from None
    for message in staged.get('warnings',[]):emit('  Note: '+message)
    if staged.get('ground'):g=staged['ground'];emit(f"  Ground: {g['tiles']} floor tile(s) at scale {g['scale']:.2f}.")
    staged_path=output/'object-plan.json';target=teleport(plan,config,manifest)
    result={'project':project,'manifest':str(output/'object-manifest.json'),'plan':str(staged_path),'plugin':staged['plugin'],
        'operations':dict(manifest.get('operations') or {}),'errors':errors,'warnings':warnings+list(staged.get('warnings',[])),
        'installed':False,'receipt':None,'teleport':target}
    receipts=[r for r in state.get('receipts',[]) if Path(r).is_file()]
    if install:
        check_stop(stop,'installing')
        emit('5/5 Installing into the game Data folder...')
        installed=install_plan(staged_path,Path(staged['plugin']).name)
        result.update(installed=True,receipt=installed['receipt']);receipts.append(installed['receipt'])
        result['batch']=write_batch(target,emit)
    else:emit('5/5 Not installed: run setup with install to publish it to the game.')
    write_state(plan_path,plan,{**result,'receipts':receipts})
    emit(f"Ready: {Path(staged['plugin']).name}"+(' installed.' if install else ' staged in '+str(output)+'.'));return result

def playtest(plan_path,emit=print,stop=None):
    """Launch an isolated test (only the installed plugin and its masters; profile restored on exit) after writing the
    teleport batch. Returns test_session.run's session dict."""
    import test_session
    plan_path=Path(plan_path).resolve();plan=load_plan(plan_path);state=read_state(plan_path,plan)
    if not state.get('receipts') or not state.get('plugin'):raise SetupError('Install the line first (setup with install), then playtest.')
    plugin=Path(state['plugin']).name
    if not (object_project.GAME/'Data'/plugin).is_file():raise SetupError(f'{plugin} is not in the game Data folder; run setup with install again.')
    target=state.get('teleport') or teleport(plan,object_project.project_config(state['project']),json.loads(Path(state['manifest']).read_text()))
    write_batch(target,emit);check_stop(stop,'launching the game')
    from route_monitor import LogFollower,Monitor
    monitor=Monitor(plan['placement']['identifier']);follower=None
    def tick(data):
        nonlocal follower
        if follower is None:follower=LogFollower(Path(data['settings'])/'Logs/Script/Papyrus.0.log',data['started'])
        for line in follower.poll():
            event=monitor.feed(line)
            if event:emit({'monitor':event,'identifier':monitor.identifier})
    try:session=test_session.run(target['cell'],[plugin],stop=stop,emit=emit,**({'on_tick':tick} if plan.get('options',{}).get('monitor') else {}))
    except RuntimeError as error:
        text=str(error)
        if 'Close Fallout 4' in text:raise SetupError('Fallout 4 is already running. Close it, then start the playtest again.') from None
        if 'Unfinished test session' in text:raise SetupError('A previous test did not finish cleanly. Close the game and use Recover test profile, then try again.') from None
        raise SetupError('The playtest could not start: '+text) from None
    except (ValueError,PermissionError) as error:raise SetupError('The playtest could not start: '+str(error)) from None
    session=dict(session) if isinstance(session,dict) else {'session':session}
    session['report']=report=session_report(session,plan['placement']['identifier'])
    for line in report_summary(report):emit(line)
    return session

def run_playtest(plan_path,emit=print,stop=None):return playtest(plan_path,emit=emit,stop=stop)

# ---- playtest report ----------------------------------------------------------------------------------------------
ERROR_WORDS=('error:','error ','cannot ','failed')

def parse_papyrus(text,identifier=None,exit_code=None,seconds=None):
    """{seconds, departures, arrivals, parked, errors, crashed, lines} from Papyrus log text: FAP_TRAIN|... trace lines
    (their last field is the real time), script errors that mention FAP (every generated script and plugin) within the error and
    its stack lines, and crashed = a non-zero exit code or a log that was never closed."""
    rows=text.splitlines();lines=[r[r.index('FAP_TRAIN|'):].strip() for r in rows if 'FAP_TRAIN|' in r];times=[]
    for line in lines:
        try:times.append(float(line.rsplit('|',1)[1]))
        except (ValueError,IndexError):pass
    def kind(line):return line.split('|')[1] if line.count('|')>=1 else ''
    errors=[]
    for i,row in enumerate(rows):
        low=row.lower()
        if 'FAP_TRAIN|' in row or not any(w in low for w in ERROR_WORDS):continue
        context=' '.join(rows[i:i+4])
        if 'FAP' in context:errors.append(row.strip())
    closed=any('log closed' in r.lower() for r in rows[-5:])
    crashed=bool(exit_code not in (None,0)) or bool(rows and not closed)
    if seconds is None:seconds=max(times)-min(times) if len(times)>1 else 0.0
    return {'seconds':round(float(seconds),1),'departures':sum(kind(l)=='depart' for l in lines),'arrivals':sum(kind(l)=='arrive' for l in lines),
        'parked':sum(kind(l)=='park' or l.startswith('FAP_TRAIN|depot|parked') for l in lines),'errors':errors[:50],'crashed':crashed,'lines':lines[-200:]}

def session_report(session,identifier=None):
    """parse_papyrus on the session's fresh Papyrus.0.log (written since the session started); empty counts without one."""
    started=session.get('started');ended=session.get('restored_at');seconds=ended-started if isinstance(started,(int,float)) and isinstance(ended,(int,float)) else None
    log=Path(session['settings'])/'Logs/Script/Papyrus.0.log' if session.get('settings') else None
    text=''
    if log and log.is_file() and (not isinstance(started,(int,float)) or log.stat().st_mtime>=started):text=log.read_text(errors='replace')
    report=parse_papyrus(text,identifier,session.get('exit_code'),seconds)
    if not text:report['crashed']=session.get('exit_code') not in (None,0)
    return report

def report_summary(report):
    """Two plain lines for the window's log."""
    first=f"Playtest: {report['seconds']:.0f} s, {report['departures']} departure(s), {report['arrivals']} arrival(s), {report['parked']} parking move(s)."
    if report['crashed']:second='The game closed unexpectedly (crash or forced exit)'+(f"; {len(report['errors'])} script error(s)." if report['errors'] else '.')
    elif report['errors']:second=f"{len(report['errors'])} script error(s); first: {report['errors'][0]}"
    elif not report['lines']:second='No train messages were logged: did the train run? (Papyrus logging is switched on for test sessions.)'
    else:second='No script errors.'
    return [first,second]

# ---- status (cheap: no Blender, hashes only the plan's project text) -----------------------------------------------
_GAME_CHECK={'at':-1e9,'running':False}

def game_running(max_age=3.0):
    """test_session.running_games(), remembered for max_age seconds."""
    import time
    from test_session import running_games
    if time.monotonic()-_GAME_CHECK['at']>max_age:
        try:_GAME_CHECK['running']=bool(running_games())
        except (OSError,subprocess.SubprocessError):_GAME_CHECK['running']=False
        _GAME_CHECK['at']=time.monotonic()
    return _GAME_CHECK['running']

def status(plan_path):
    """{saved, built, staged, installed, stale, game_running, plugin, teleport, build_folder}. stale: the plan changed
    since the last build (its project differs from the built one, or its placement from the staged one). Never raises."""
    import hashlib
    out={'saved':False,'built':False,'staged':False,'installed':False,'stale':False,'game_running':False,'plugin':None,'teleport':None,'build_folder':None}
    try:out['game_running']=game_running()
    except Exception:pass
    try:
        plan_path=Path(plan_path).resolve();plan=route_plan.load(plan_path)
        if not isinstance(plan.get('placement'),dict):return out
        out['saved']=True
        try:state=read_state(plan_path,plan)
        except SetupError:state={}
        output=route_plan.project_path(plan,plan_path).parent/(str(plan.get('name') or 'MyLine')+'-build')
        out['build_folder']=str(output) if output.is_dir() else None
        manifest=output/'object-manifest.json';staged=output/'object-plan.json'
        if manifest.is_file():
            out['built']=True;built=json.loads(manifest.read_text(encoding='utf-8'))
            text=(json.dumps(route_plan.to_project(plan,plan_path),indent=2,allow_nan=False)+'\n').encode('utf-8')
            out['stale']=hashlib.sha256(text).hexdigest()!=built.get('config_sha256')
        if staged.is_file():
            info=json.loads(staged.read_text(encoding='utf-8'));out['plugin']=info.get('plugin')
            out['staged']=bool(info.get('plugin')) and Path(info['plugin']).is_file()
            p=plan['placement'];want=(p.get('identifier'),p.get('cell'),[float(v) for v in p.get('center') or []],str(p.get('source_plugin','')).lower())
            have=(info.get('identifier'),info.get('cell'),[float(v) for v in info.get('center') or []],Path(str(info.get('source_plugin',''))).name.lower())
            if out['built'] and want!=have:out['stale']=True
            ids=info.get('form_ids',{})
            if bool(p.get('light'))!=bool(ids.get('light')) or (p.get('stable_ids') and not ids):out['stale']=True
        out['plugin']=out['plugin'] or state.get('plugin')
        receipts=[r for r in state.get('receipts',[]) if Path(r).is_file()]
        name=f"FAPObj_{plan['placement'].get('identifier')}.esp"
        out['installed']=bool(receipts) and (object_project.GAME/'Data'/name).is_file()
        out['teleport']=state.get('teleport')
    except Exception:pass  # a damaged plan, state or build file reads as "not there yet"
    return out

def uninstall(plan_path,emit=print):
    """Roll back every active install receipt of this plan, newest first, and remove its console batch."""
    from installation import rollback
    from test_session import running_games
    plan_path=Path(plan_path).resolve();plan=load_plan(plan_path);state=read_state(plan_path,plan)
    receipts=[r for r in state.get('receipts',[]) if Path(r).is_file()]
    if not receipts:raise SetupError('Nothing to uninstall: setup has not installed this plan.')
    if running_games():raise SetupError('Fallout 4 is running. Close the game, then uninstall again.')
    done=[]
    for receipt in reversed(receipts):
        if json.loads(Path(receipt).read_text()).get('state')!='installed':continue
        try:rollback(receipt)
        except ValueError as error:
            write_state(plan_path,plan,{**state,'receipts':[r for r in receipts if r not in done]})
            raise SetupError('Uninstall stopped: '+str(error)+'. Restore or move that file, then uninstall again.') from None
        done.append(receipt);emit('Rolled back '+receipt)
    target=state.get('teleport');removed=None
    if target:
        path=object_project.GAME/(target['bat']+'.txt')
        if path.is_file() and path.read_bytes()==batch_text(target).encode('ascii'):path.unlink();removed=str(path);emit('Removed console batch '+path.name)
    write_state(plan_path,plan,{**state,'installed':False,'receipt':None,'receipts':[]})
    emit('Uninstalled.');return {'rolled_back':done,'batch_removed':removed}

def cli(argv=None):
    import argparse
    parser=argparse.ArgumentParser(prog='train_setup.py',description=__doc__.split('\n')[0]);commands=parser.add_subparsers(dest='command',required=True)
    one=commands.add_parser('setup');one.add_argument('plan',type=Path);one.add_argument('--install',action='store_true');one.add_argument('--playtest',action='store_true')
    commands.add_parser('playtest').add_argument('plan',type=Path);commands.add_parser('uninstall').add_argument('plan',type=Path)
    commands.add_parser('status').add_argument('plan',type=Path)
    args=parser.parse_args(argv)
    if args.command=='setup':return setup(args.plan,install=args.install,playtest=args.playtest)
    if args.command=='status':return status(args.plan)
    return playtest(args.plan) if args.command=='playtest' else uninstall(args.plan)

if __name__=='__main__':
    try:print(json.dumps(cli(),indent=2,default=str))
    except SetupError as error:print(error,file=sys.stderr);sys.exit(1)
