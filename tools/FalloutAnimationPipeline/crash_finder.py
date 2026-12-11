"""Resumable two-set delta debugging. Real trials use test_session, with explicit F4SE DLL recovery."""
import argparse,hashlib,json,math,threading,time
from pathlib import Path
from installation import digest,write
import test_session
from production_build import lock

OUTCOMES={'crash','survived','inconclusive'}
def ddmin(items,test):
    """One-minimal reproducer, not a claim to a globally smallest set. Inconclusive aborts."""
    current=list(items)
    def fails(values):
        outcome=test(values)
        if outcome not in OUTCOMES:raise ValueError('Unknown trial outcome')
        if outcome=='inconclusive':raise RuntimeError('Inconclusive trial; journal retained. Do not infer absence of a crash')
        return outcome=='crash'
    if not fails(current):raise ValueError('The full selection did not reproduce the crash')
    if fails([]):return []
    n=2
    while len(current)>=2:
        width=math.ceil(len(current)/n);parts=[current[i:i+width] for i in range(0,len(current),width)];reduced=False
        for subset in parts+[[v for v in current if v not in part] for part in parts]:
            if fails(subset):current=subset;n=max(2,n-1);reduced=True;break
        if reduced:continue
        if n>=len(current):break
        n=min(len(current),n*2)
    # Explicit final one-at-a-time check catches remaining reductions with dependency closure.
    changed=True
    while changed:
        changed=False
        for item in list(current):
            subset=[v for v in current if v!=item]
            if fails(subset):current=subset;changed=True;break
    return current

def read_config(path,game=None):
    game=Path(game or test_session.GAME).resolve();p=Path(path).resolve();c=json.loads(p.read_text(encoding='utf-8-sig'))
    if not isinstance(c,dict):raise ValueError('Crash finder config must be an object')
    c.setdefault('fixed_plugins',[]);c.setdefault('fixed_dlls',[]);c.setdefault('plugins',[]);c.setdefault('dlls',[])
    for key in ('plugins','fixed_plugins'):
        if not isinstance(c[key],list) or not all(isinstance(n,str) for n in c[key]):raise ValueError(key+' must be a list of file names')
        test_session.dependencies(c[key],game)
    available={p.name.lower():p for p in (game/'Data/F4SE/Plugins').glob('*.dll')}
    for key in ('dlls','fixed_dlls'):
        if not isinstance(c[key],list) or not all(isinstance(n,str) and Path(n).name==n and n.lower() in available for n in c[key]):raise ValueError('Unknown/invalid '+key)
    for a,b in (('plugins','fixed_plugins'),('dlls','fixed_dlls')):
        if len({n.lower() for n in c[a]+c[b]})!=len(c[a]+c[b]):raise ValueError('Duplicate/overlapping candidates in '+a)
    if not isinstance(c.get('cell'),str) or not __import__('re').fullmatch('[A-Za-z][A-Za-z0-9_]*',c['cell']):raise ValueError('A valid cell EditorID is required')
    duration=c.setdefault('seconds',300);retries=c.setdefault('retries',2)
    if type(duration) not in (int,float) or not math.isfinite(duration) or duration<240:raise ValueError('Use at least 240 seconds per trial (historical failures took up to 160 seconds)')
    if type(retries)!=int or not 2<=retries<=5:raise ValueError('Use 2-5 repeated runs per selection')
    c['files']={str(game/'Data'/n):digest(game/'Data'/n) for n in test_session.dependencies(c['plugins']+c['fixed_plugins'],game)}
    c['files'].update({str(p):digest(p) for p in available.values()})
    c['files'].update({str(game/n):digest(game/n) for n in ('Fallout4.exe','f4se_loader.exe')})
    return c,game

def classify(exit_code,timed_out,second_chance_fault=False):
    """A short launcher/configuration exit is not evidence of the cell-crash interaction."""
    if second_chance_fault:return 'crash'
    if timed_out:return 'survived'
    # NTSTATUS exception exits are evidence; arbitrary small app-defined exit codes are inconclusive.
    if type(exit_code)==int and (exit_code&0xffffffff)>=0x80000000:return 'crash'
    return 'inconclusive'

def trial(config,plugins,dlls,folder,game):
    """A bounded run counts only abnormal exit as a crash; clean early exit is inconclusive."""
    from windows_debug import Process as DebugProcess
    from f4se_test import Process as F4SEProcess
    stop=threading.Event();deadline=None;observed_pid=None;timed_out=False
    def tick(data):
        nonlocal deadline,observed_pid,timed_out
        # Loader/broker waits are not observed game survival. A handoff starts
        # a fresh interval; never terminate an unattributed game on a timer.
        pid=data.get('pid') if data.get('state')=='running' else None
        if pid is None:deadline=None;observed_pid=None;return
        now=time.monotonic()
        if deadline is None or pid!=observed_pid:
            deadline=now+config['seconds'];observed_pid=pid
        if now>=deadline:timed_out=True;stop.set()
    def factory(*args,**kwargs):return DebugProcess(*args,log=folder/'debug.json',attach_after=0,process_factory=F4SEProcess,**kwargs)
    session=test_session.run(config['cell'],plugins,stop=stop,game=game,process_factory=factory,on_tick=tick,dlls=dlls)
    debug=json.loads((folder/'debug.json').read_text()) if (folder/'debug.json').exists() else {}
    # A second-chance fault is stronger evidence than the forced timeout exit code.
    fault=any(not e.get('first_chance',True) and 'code' in e for e in debug.get('events',[]))
    fault=fault or any(p.get('game') and type(p.get('exit_code'))==int and (p['exit_code']&0xffffffff)>=0x80000000
                      for p in session.get('owned_processes',[]))
    outcome='inconclusive' if session.get('invalid_reason') else classify(session.get('exit_code'),timed_out,fault)
    return {'outcome':outcome,'session':session['journal'],'debug':str(folder/'debug.json'),'timed_out':timed_out,'exit_code':session.get('exit_code')}

def run(config_path,journal_path,game=None,runner=None,emit=print):
    config,game=read_config(config_path,game);journal_path=Path(journal_path).resolve()
    signature=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()
    with lock(str(journal_path)+'.lock'):
        if test_session.LOCK.exists():test_session.restore()  # guards against live owners and games
        data=json.loads(journal_path.read_text()) if journal_path.exists() else {'version':1,'signature':signature,'trials':{},'state':'ready'}
        if data.get('signature')!=signature:raise ValueError('Config or installed files changed; choose a new journal')
        def save():write(journal_path,(json.dumps(data,indent=2)+'\n').encode())
        def test(tokens):
            plugins=test_session.dependencies(config['fixed_plugins']+[v[2:] for v in tokens if v.startswith('P:')],game)
            dlls=sorted(config['fixed_dlls']+[v[2:] for v in tokens if v.startswith('D:')],key=str.lower)
            key=json.dumps([plugins,dlls],sort_keys=True)
            for path,sha in config['files'].items():
                if not Path(path).exists() or digest(path)!=sha:raise ValueError('Input changed during crash isolation: '+path)
            entry=data['trials'].setdefault(key,{'plugins':plugins,'dlls':dlls,'runs':[]})
            while len(entry['runs'])<config['retries']:
                folder=journal_path.parent/'trials'/hashlib.sha256(key.encode()).hexdigest()[:12]/str(len(entry['runs'])+1);folder.mkdir(parents=True,exist_ok=True)
                data['state']='testing';save();emit(f"Trial: {len(plugins)} plugins, {len(dlls)} DLLs; repeat {len(entry['runs'])+1}/{config['retries']}")
                result=(runner or trial)(config,plugins,dlls,folder,game)
                if result.get('outcome') not in OUTCOMES:raise ValueError('Invalid trial result')
                entry['runs'].append(result);save()
            outcomes={r['outcome'] for r in entry['runs']}
            return next(iter(outcomes)) if len(outcomes)==1 else 'inconclusive'
        try:
            tokens=['P:'+n for n in config['plugins']]+['D:'+n for n in config['dlls']]
            result=ddmin(tokens,test)
            data.update(state='complete',candidates=result,
                plugins=test_session.dependencies(config['fixed_plugins']+[v[2:] for v in result if v.startswith('P:')],game),
                dlls=config['fixed_dlls']+[v[2:] for v in result if v.startswith('D:')],
                conclusion='One-minimal reproducible selection under configured closure, duration and repetitions; survival is not proof of safety.')
        except BaseException as error:data.update(state='stopped',error=str(error));save();raise
        save();emit(data['conclusion']);return data

def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='command',required=True)
    a=s.add_parser('run');a.add_argument('config');a.add_argument('journal')
    a=s.add_parser('check');a.add_argument('config')
    s.add_parser('recover')
    a=p.parse_args()
    if a.command=='recover':result=test_session.restore()
    elif a.command=='check':
        c,g=read_config(a.config);n=len(c['plugins'])+len(c['dlls'])
        result={'candidates':n,'seconds_per_run':c['seconds'],'repeats':c['retries'],'balanced_reduction_minutes':round((2+4*math.ceil(math.log2(max(2,n))))*c['seconds']*c['retries']/60),
            'note':'Estimate only; interactions/nonmonotonic failures and final minimality checks can require many more runs. No game launched.'}
    else:result=run(a.config,a.journal)
    print(json.dumps(result,indent=2))
if __name__=='__main__':main()
