"""Human-operated CK comparison without a desktop-automation client.

Uses process launches and no-op response pings. Never sends editor commands,
collects UI trees/stacks, saves plugins, changes preferences, or closes CK.
"""
from pathlib import Path
import argparse,csv,datetime,hashlib,json,subprocess,time,uuid

ROOT=Path(__file__).resolve().parent
GAME=ROOT.parents[1]
HIDDEN=getattr(subprocess,'CREATE_NO_WINDOW',0)

def processes():
    command="Get-CimInstance Win32_Process -Filter \"Name = 'CreationKit.exe' OR Name = 'codex-computer-use.exe'\" | Select-Object Name,ProcessId,ExecutablePath | ConvertTo-Json -Compress"
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],capture_output=True,text=True,check=True,creationflags=HIDDEN)
    value=json.loads(result.stdout) if result.stdout.strip() else []
    return value if isinstance(value,list) else [value]

def digest(path):
    with Path(path).open('rb') as source:return hashlib.file_digest(source,'sha256').hexdigest()

def state():
    current=processes()
    return {'computer_use_helpers':[p for p in current if p['Name'].lower()=='codex-computer-use.exe'],
            'editors':[p for p in current if p['Name'].lower()=='creationkit.exe'],
            'sampler_exists':(ROOT/'native/build/perf_probe.exe').is_file()}

def main(check=False):
    initial=state()
    if check:
        print(json.dumps(initial,indent=2));return
    if initial['editors']:raise RuntimeError('Close Creation Kit before starting this comparison. Save any work first.')
    if not initial['sampler_exists']:raise RuntimeError('Build the native diagnostic sampler first.')
    if digest(GAME/'CreationKit.exe')!='222fd0aad949e76721d85c922ae508ada6816ba2f3e1fc11647c7239c24c2e13':raise RuntimeError('Unsupported Creation Kit executable.')
    print('Leave this console open. Fully quit Codex so its computer-use helper exits.\nNo editor or automation process will be killed by this test.',flush=True)
    limit=time.monotonic()+600
    while state()['computer_use_helpers']:
        if time.monotonic()>limit:raise RuntimeError('The desktop helper is still running. No comparison was started.')
        time.sleep(2)
    folder=ROOT/'diagnostics'/('isolated-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]);folder.mkdir()
    report={'started':datetime.datetime.now().astimezone().isoformat(),'status':'running','mode':'pings only; no thread suspension, stacks or UI automation','stages':[],
            'coverage_note':'Response capture lasts at most ten minutes and includes expected startup/plugin loading; failed pings alone do not measure dropdown frame rate.',
            'inputs':{name:digest(GAME/'Data'/name) for name in ('CKWHeightDemo.esp','CKWMeshDemo.esp')}}
    editor=subprocess.Popen([str(GAME/'CreationKit.exe')],cwd=GAME)
    report['editor_pid']=editor.pid
    began=time.monotonic()
    probe=subprocess.Popen([str(ROOT/'native/build/perf_probe.exe'),str(editor.pid),'600',str(folder/'response'),'--pings-only'],cwd=GAME,creationflags=HIDDEN,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def save():
        (folder/'result.json').write_text(json.dumps(report,indent=2)+'\n')
    def phase(name):
        start=time.monotonic()-began
        before=state()
        print('\n'+name,flush=True)
        print('Load CKWHeightDemo.esp and CKWMeshDemo.esp if they are not already loaded.\nWait for loading to finish, then open and scroll the Cell View worldspace dropdown.\nYou can also try typing in Data search. Do not save edits for this test.\nLEAVE CK OPEN. Return to this console to type the result.',flush=True)
        answer=input('Result (smooth / some stutter / severe stutter, plus any notes): ').strip()
        end=time.monotonic()-began
        report['stages'].append({'name':name,'start_s':start,'end_s':end,'user_result':answer,'before':before,'after':state(),'editor_exit_code':editor.poll()})
        save()
    try:
        save();phase('1. CKPE editor, without CK World Tools attached')
        if editor.poll() is not None:
            report['status']='baseline_finished_editor_closed';report['note']='Baseline retained; World Tools phase was not run because CK closed.'
            return
        if state()['computer_use_helpers']:raise RuntimeError('The desktop helper returned. Finish this test before reopening Codex.')
        print('\nAttaching CK World Tools to the same editor; no reload or save is sent.',flush=True)
        launcher=subprocess.Popen([str(GAME/'CKWorldTools.exe'),'--diagnostics'],cwd=GAME)
        try:report['launcher_exit_code']=launcher.wait(timeout=120)
        except subprocess.TimeoutExpired:raise RuntimeError('World Tools is still waiting for CK; baseline retained. CK remains open.')
        if report['launcher_exit_code']!=0:raise RuntimeError('World Tools did not attach successfully; baseline retained.')
        phase('2. The same editor, with CK World Tools attached')
        report['status']='comparison_finished'
    except (Exception,KeyboardInterrupt) as error:
        report['status']='stopped';report['error']=str(error);raise
    finally:
        if probe.poll() is None:probe.terminate();probe.wait(timeout=10)
        response=folder/'response.csv'
        if response.exists():
            rows=list(csv.DictReader(response.open()))
            for stage in report['stages']:
                selected=[r for r in rows if r.get('main_found')=='1' and stage['start_s']<=float(r['elapsed_s'])<=stage['end_s']]
                stage['response_samples']=len(selected);stage['failed_response_pings']=sum(r['responding']=='0' for r in selected)
        report['finished']=datetime.datetime.now().astimezone().isoformat();save()
        editor_state='CK is left open.' if editor.poll() is None else 'CK is closed.'
        print('\nSaved result: '+str(folder/'result.json')+'\n'+editor_state+' You can reopen Codex and say resume.',flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--check',action='store_true');args=parser.parse_args()
    try:main(args.check)
    except (RuntimeError,subprocess.SubprocessError,OSError,KeyboardInterrupt) as error:print('\nTest stopped: '+str(error))
