"""Launch the verified walking sandbox; optionally diagnose installed Data."""
from pathlib import Path
import argparse,json,shutil,subprocess,threading
from pipeline import ROOT,game_directory
from installation import digest,write
from behavior_ck import RUNTIME_DLLS,archive_preflight
import test_session

def published_metadata(installed):
    """A newer draft project must not replace the installed demo's test binding."""
    candidates=[Path(installed['metadata'])] if installed.get('metadata') else []
    candidates+=sorted((game_directory()/'Tools/FAPBehaviorSandboxes/FAPPathWalk').glob('*/metadata.json'),reverse=True)
    for path in candidates:
        try:record=json.loads(path.read_text())
        except (OSError,ValueError):continue
        if Path(record['plan']).resolve()==Path(installed['plan']).resolve() and record.get('ck_verified'):return path
    raise ValueError('No matching verified sandbox for the published demo; build, test and publish it first')

def prepare_host():
    game=game_directory().resolve();host=game/'Tools/FAPCleanGameHost';host.mkdir(parents=True,exist_ok=True)
    if not host.resolve().is_relative_to(game/'Tools'):raise ValueError('Clean host escaped the game Tools directory')
    manifest=host/'host.json';owned=json.loads(manifest.read_text()).get('files',{}) if manifest.exists() else {}
    names=['Fallout4.exe','Fallout4_Default.ini']+[n for n in RUNTIME_DLLS if (game/n).exists()]
    if any(p.name.lower() not in {n.lower() for n in names} for p in host.glob('*.dll')):raise ValueError('Unexpected DLL in the clean game host')
    for name in names:
        target=host/name;source=game/name
        if target.exists() and digest(target) not in (owned.get(name),digest(source)):raise ValueError('Clean host file was independently edited: '+str(target))
        if not target.exists() or digest(target)!=digest(source):shutil.copyfile(source,target)
    link=host/'Data';data=game/'Data'
    if link.exists():
        if not link.is_junction() or link.resolve()!=data:raise ValueError('Expected the clean host junction to the installed Data folder')
    else:
        # Literal PowerShell arguments; creates a junction without moving/removing Data.
        quote=lambda p:"'"+str(p).replace("'","''")+"'"
        command='New-Item -ItemType Junction -Path '+quote(link)+' -Target '+quote(data)+' -ErrorAction Stop | Out-Null'
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],check=True,capture_output=True,text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    write(manifest,json.dumps({'data':str(data),'files':{n:digest(host/n) for n in names}},indent=2).encode());return host

def run(seconds=120,installed_data=False):
    if not 15<=seconds<=600:raise ValueError('Test duration must be 15 to 600 seconds')
    if test_session.running_games():raise RuntimeError('Close Fallout 4 before starting the walking test')
    game=game_directory();registry=ROOT/'behavior-installs/FAPPathWalk-test.json'
    installed=json.loads(registry.read_text())
    for path,sha in installed['files'].items():
        if digest(path)!=sha:raise ValueError('Published walking-demo file changed: '+path)
    if not installed_data:
        from behavior_probe import run as probe
        return probe(published_metadata(installed),seconds=seconds)
    archive_preflight();host=prepare_host();stop=threading.Event();timer=threading.Timer(seconds,stop.set);timer.start()
    try:session=test_session.run('FAPAnimationLab',['FAPPathWalkTest.esp'],stop,print,game=host)
    finally:timer.cancel()
    from behavior_probe import path_evidence
    plan=json.loads(Path(installed['plan']).read_text());build=json.loads(Path(plan['build']).read_text())
    logfile=Path(session['settings'])/'Logs/Script/Papyrus.0.log';text=logfile.read_text(errors='replace') if logfile.exists() and logfile.stat().st_mtime>=session['started'] else ''
    report={'session':session['journal'],'host':str(host),'installed_data':str(game/'Data'),'profile_restored':session['state']=='restored','path_evidence':path_evidence(text,build),'visual_quality_verified':False}
    write(ROOT/'behavior-projects/FAPPathWalk/installed-data-test.json',json.dumps(report,indent=2).encode());return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--seconds',type=int,default=120)
    parser.add_argument('--installed-data',action='store_true',help='Diagnostic: use the full installed Data folder instead of the verified sandbox')
    args=parser.parse_args();print(json.dumps(run(args.seconds,args.installed_data),indent=2))
