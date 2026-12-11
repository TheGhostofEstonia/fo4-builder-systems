"""Content-tracked build graph, process lock, and local file-change iteration."""
from contextlib import contextmanager
from pathlib import Path
import argparse,hashlib,json,os,subprocess,sys,time
from installation import digest,write
from pipeline import ROOT

@contextmanager
def lock(path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as stream:
        stream.seek(0);stream.write(b'0');stream.flush();stream.seek(0)
        try:
            if os.name=='nt':
                import msvcrt;msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl;fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as error:raise RuntimeError('Another build owns this project') from error
        try:yield
        finally:
            stream.seek(0)
            if os.name=='nt':msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(stream,fcntl.LOCK_UN)

def order(tasks):
    names=[t['id'] for t in tasks]
    if len(set(names))!=len(names):raise ValueError('Task IDs must be unique')
    result=[];visiting=set();done=set();lookup={t['id']:t for t in tasks}
    def visit(name):
        if name not in lookup:raise ValueError('Missing dependency: '+name)
        if name in visiting:raise ValueError('Build graph has a cycle')
        if name in done:return
        visiting.add(name)
        for dependency in lookup[name].get('depends',[]):visit(dependency)
        visiting.remove(name);done.add(name);result.append(lookup[name])
    for name in names:visit(name)
    return result

def identity(task,base,results):
    files=[]
    for value in task.get('inputs',[]):
        path=(base/value).resolve()
        if path.is_file():files.append(path)
        elif path.is_dir():files.extend(p for p in path.rglob('*') if p.is_file())
        else:raise ValueError('Missing build input: '+str(path))
    if task.get('project'):files.append((base/task['project']).resolve())
    # Backends, configured tools and skeleton references participate in reuse.
    files+=list(ROOT.glob('*.py'))+[ROOT/'config.json']
    for profile in (ROOT/'profiles').glob('*.json'):
        files.append(profile)
        reference=json.loads(profile.read_text()).get('reference_path')
        if reference and Path(reference).is_file():files.append(Path(reference))
    config=json.loads((ROOT/'config.json').read_text())
    files.extend(Path(v) for v in config.values() if isinstance(v,str) and Path(v).is_file())
    payload={'task':task,'files':{str(p):digest(p) for p in sorted(set(files))},
             'dependencies':{d:results[d]['outputs'] for d in task.get('depends',[])}}
    return hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()

def execute(task,base,emit):
    project=(base/task['project']).resolve() if task.get('project') else None
    kind=task['kind'];options=task.get('options',{})
    if kind=='animation':
        from workflow import run_project
        return run_project(project,emit=emit)
    if kind=='object':
        from object_project import build
        return build(project,emit=emit)
    if kind=='behavior':
        from behavior_workflow import materialize
        from behavior_pipeline import build
        work=(base/task['work']).resolve();work.mkdir(parents=True,exist_ok=True)
        resolved,_=materialize(project,work,emit);return build(resolved,emit)
    if kind=='author':
        from production_authoring import build
        return build(project)
    if kind=='package':
        from asset_package import stage
        return stage(project,(base/task['work']).resolve())
    if kind=='physics':
        config=json.loads((ROOT/'config.json').read_text())
        result=subprocess.run([config['blender'],'--background','--factory-startup','--python-exit-code','1',
            '--python',str(ROOT/'blender_physics_fit.py'),'--',str(project)],capture_output=True,text=True,timeout=600)
        if result.returncode:raise RuntimeError(result.stdout+'\n'+result.stderr)
        return {'exit_code':0}
    if kind=='visual':
        from visual_regression import compare
        config=json.loads(project.read_text());b=project.parent
        return compare(b/config['before'],b/config['after'],b/config['output'],config.get('frames',[1,30,60]),config.get('threshold',.02))
    if kind=='events':
        from event_audit import audit
        config=json.loads(project.read_text());report=audit(project.parent/config['clip'],config.get('required',[]),config.get('rules'))
        write(project.parent/config['report'],json.dumps(report,indent=2).encode())
        if not report['valid']:raise ValueError('; '.join(report['errors']))
        return report
    if kind=='command':
        # Explicit argv only. No shell interpretation of project text.
        result=subprocess.run(task['argv'],cwd=base,capture_output=True,text=True,timeout=options.get('timeout',600))
        emit(result.stdout)
        if result.returncode:raise RuntimeError(result.stderr or 'Build command failed')
        return {'exit_code':0}
    raise ValueError('Unsupported task kind: '+kind)

def run(path,emit=print):
    path=Path(path).resolve();config=json.loads(path.read_text(encoding='utf-8-sig'));base=path.parent
    work=(base/config.get('work','build-cache')).resolve();work.mkdir(parents=True,exist_ok=True)
    report={'project':str(path),'state':'running','tasks':{},'gameplay_verified':False}
    with lock(work/'build.lock'):
        try:
            for task in order(config['tasks']):
                if not __import__('re').fullmatch('[A-Za-z][A-Za-z0-9_-]{0,63}',task['id']):raise ValueError('Invalid task id')
                targets=[(base/v).resolve() for v in task['outputs']]
                if not targets:raise ValueError('Declare at least one output per task')
                for item in task.get('inputs',[]):
                    p=(base/item).resolve()
                    if any(t==p or p.is_dir() and t.is_relative_to(p) for t in targets):raise ValueError('Build outputs must not overwrite or sit inside input sources')
                signature=identity(task,base,report['tasks']);cache=work/(task['id']+'.json')
                old=json.loads(cache.read_text()) if cache.exists() else {}
                old_outputs=old.get('outputs',{})
                reused=old.get('signature')==signature and all(str(p) in old_outputs for p in targets) and all(Path(p).is_file() and digest(p)==sha for p,sha in old_outputs.items())
                if reused:emit('Reusing '+task['id']);result=old.get('result',{})
                else:
                    emit('Building '+task['id']);result=execute(task,base,emit)
                    if identity(task,base,report['tasks'])!=signature:raise ValueError('Build input changed during task: '+task['id'])
                    if any(not p.is_file() for p in targets):raise ValueError('Task did not produce all declared outputs: '+task['id'])
                # Authoring backends also return their complete staged-file
                # inventory; validate those products even when omitted in JSON.
                if isinstance(result.get('files'),dict):
                    for value in result['files']:
                        p=Path(value)
                        if not p.is_absolute() and result.get('work'):p=Path(result['work'])/'Data'/p
                        if p.is_absolute() and p.is_file():targets.append(p)
                for key in ('model','station_model'):
                    if result.get(key) and Path(result[key]).is_file():targets.append(Path(result[key]))
                entry={'signature':signature,'reused':reused,'outputs':{str(p):digest(p) for p in targets},'result':result}
                write(cache,json.dumps(entry,indent=2,default=str).encode());report['tasks'][task['id']]=entry
            report['state']='complete'
        except BaseException as error:report.update(state='failed',error=str(error));raise
        finally:write(work/'latest-run.json',json.dumps(report,indent=2,default=str).encode())
    return report

def main():
    p=argparse.ArgumentParser();p.add_argument('project');p.add_argument('--watch',action='store_true')
    p.add_argument('--interval',type=float,default=2);p.add_argument('--iterations',type=int,default=0);a=p.parse_args()
    if a.interval<.2:raise ValueError('Watch interval must be at least 0.2 seconds')
    count=0
    while True:
        try:result=run(a.project);print('Build '+result['state'])
        except Exception as error:
            if not a.watch:raise
            print('Build failed; waiting for an edit: '+str(error))
        count+=1
        if not a.watch or a.iterations and count>=a.iterations:break
        time.sleep(a.interval)

if __name__=='__main__':main()
