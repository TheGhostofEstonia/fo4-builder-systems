"""Run CK animation metadata generation in its own application/Data directory."""
from pathlib import Path
import argparse,configparser,json,os,shutil,subprocess,time,uuid
from behavior_pipeline import ROOT,GAME,safe_relative
from behavior_registration import checked_plan
from installation import digest,write

RUNTIME_DLLS=('bink2w64.dll','cudart64_75.dll','d3dcompiler_46.dll','flexExtRelease_x64.dll','flexRelease_x64.dll',
    'GFSDK_GodraysLib.x64.dll','GFSDK_SSAO_D3D11.win64.dll','msvcp110.dll','msvcr110.dll','nvToolsExt64_1.dll',
    'steam_api64.dll','ssce5564.dll','flowchartx64.dll')

def sandbox_root(build):
    from pipeline import read_json,CONFIG
    config=read_json(CONFIG);configured=config.get('behavior_sandbox_directory')
    if configured:
        path=Path(configured);path=path if path.is_absolute() else ROOT/path
        return path.resolve()/build['id']
    # CK has native path-length limits even when Python supports long paths.
    # Keep engine working directories short on both same- and cross-volume builds.
    return GAME/'Tools/FAPBehaviorSandboxes'/build['id']

def archive_preflight():
    """Check availability before copying masters or launching an engine process."""
    result=[]
    for path in (GAME/'Data').glob('Fallout4 - *.ba2'):
        with path.open('rb') as stream:header=stream.read(24)
        if header[:4]!=b'BTDX':raise ValueError('Unreadable BA2 header: '+str(path))
        result.append({'name':path.name,'bytes':path.stat().st_size})
    if not result:raise ValueError('No vanilla game archives found in '+str(GAME/'Data'))
    return result

def prepare(plan_path):
    plan,build=checked_plan(plan_path)
    archives=archive_preflight();base=sandbox_root(build)
    if base.drive.lower()!=GAME.drive.lower():raise ValueError('The behavior sandbox must be on the game volume for archive hard links. Change behavior_sandbox_directory in config.json.')
    work=base/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]);work.mkdir(parents=True)
    data=work/'Data';data.mkdir()
    # Copy executable/configuration and mutable plugins. Only BA2 archives are
    # shared via hard links: CK reads archives, and metadata is written loose.
    # Do not copy local injection/audio replacement DLLs. In particular the
    # user's x3daudio shim needs an external hrtf directory and crashes without it.
    # The standard audio dependency resolves through Windows' System32 instead.
    files=[GAME/'CreationKit.exe']+[GAME/name for name in RUNTIME_DLLS if (GAME/name).exists()]
    for p in files:shutil.copyfile(p,work/p.name)
    for name in ('steam_appid.txt','CreationKitCustom.ini'):
        if (GAME/name).exists() and name!='CreationKitCustom.ini':shutil.copyfile(GAME/name,work/name)
    ini=configparser.ConfigParser(interpolation=None,strict=False);ini.optionxform=str
    ini.read(GAME/'CreationKit.ini')
    if not ini.has_section('General'):ini.add_section('General')
    for key,value in [('bUseMyGamesDirectory','0'),('SLocalMasterPath',str(data)+'\\'),('bAllowMultipleEditors','0')]:ini.set('General',key,value)
    with (work/'CreationKit.ini').open('w') as stream:ini.write(stream)
    for master in plan['masters']:shutil.copyfile(GAME/'Data'/master,data/master)
    shutil.copyfile(plan['plugin'],data/Path(plan['plugin']).name)
    for archive in (GAME/'Data').glob('Fallout4 - *.ba2'):os.link(archive,data/archive.name)
    for relative in build['files']:
        rel=safe_relative(relative);target=data/rel;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(Path(build['work'])/'Data'/rel,target)
    script=data/'Scripts/FAPBehaviorProbe.pex';script.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(plan['script'],script)
    report={'plan':str(Path(plan_path).resolve()),'plan_sha256':digest(plan_path),'work':str(work),'state':'prepared',
        'archives':archives,
        'runtime_dlls':{p.name:digest(p) for p in files if p.suffix.lower()=='.dll'},'sandbox_ini_sha256':digest(work/'CreationKit.ini'),
        'executable_sha256':digest(work/'CreationKit.exe'),'command':[str(work/'CreationKit.exe'),'-GenerateAnimInfo:'+Path(plan['plugin']).name,'Data','Data','--speed','--stance'],
        'ck_verified':False,'gameplay_verified':False,'outputs':{}}
    write(work/'metadata.json',json.dumps(report,indent=2).encode());return report

def generate(plan_path,timeout=120,emit=print,use_cache=True,stop=None):
    # An isolated executable tree avoids deleting or regenerating shared loose
    # AnimTextData. Timeout only terminates the process started by this call.
    from behavior_cache import metadata_key,load_metadata,checked_metadata,checked_sandbox,save_metadata
    plan,build=checked_plan(plan_path)
    signature=metadata_key(plan_path);cached=load_metadata(signature) if use_cache else None
    if cached and checked_metadata(cached,signature,digest(plan_path)):
        if checked_sandbox(cached,plan,build):
            emit('Reusing checked CK metadata and sandbox');return {**cached,'cache_hit':True}
    report=prepare(plan_path);work=Path(report['work']);report.update(cache_key=signature,cache_hit=bool(cached))
    emit('Creation Kit metadata sandbox: '+str(work))
    if cached:
        for relative in cached['outputs']:
            rel=safe_relative(relative);target=work/'Data'/rel;target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(Path(cached['work'])/'Data'/rel,target)
        report.update(exit_code=0,outputs=cached['outputs'],reused_from=str(Path(cached['work'])/'metadata.json'))
        report['coverage']=coverage(work/'Data',build);report['ck_verified']=report['coverage']['complete']
        report['state']='validated-metadata' if report['ck_verified'] else 'generated-unreviewed'
        write(work/'metadata.json',json.dumps(report,indent=2).encode());save_metadata(signature,report)
        emit('Reused CK output for identical graphs, race/action records and tool inputs');return report
    startup=None
    if os.name=='nt':
        startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
    with (work/'stdout.log').open('wb') as out,(work/'stderr.log').open('wb') as err:
        proc=subprocess.Popen(report['command'],cwd=work,stdout=out,stderr=err,startupinfo=startup)
        report.update(state='running',pid=proc.pid);write(work/'metadata.json',json.dumps(report,indent=2).encode())
        deadline=time.monotonic()+timeout
        try:
            while proc.poll() is None:
                if stop and stop.wait(.25):
                    proc.terminate();proc.wait(timeout=30);report['state']='cancelled';break
                if not stop:time.sleep(.25)
                if time.monotonic()>=deadline:
                    proc.kill();proc.wait();report['state']='timed-out';break
            report['exit_code']=proc.returncode
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
    if report['state']=='cancelled':
        write(work/'metadata.json',json.dumps(report,indent=2).encode());raise InterruptedError('CK generation stopped')
    for p in (work/'Data/Meshes/AnimTextData').rglob('*'):
        if p.is_file() and p.stat().st_size:report['outputs'][str(p.relative_to(work/'Data'))]={'sha256':digest(p),'bytes':p.stat().st_size}
    # An exit code alone is not proof. Keep failed/empty output for diagnosis.
    if report['state']!='timed-out':report['state']='generated-unreviewed' if report['exit_code']==0 and report['outputs'] else 'failed-or-empty'
    report['coverage']=coverage(work/'Data',build)
    report['ck_verified']=report['exit_code']==0 and report['coverage']['complete']
    if report['ck_verified']:report['state']='validated-metadata'
    try:
        unchanged=digest(plan_path)==report['plan_sha256'] and all(digest(Path(build['work'])/'Data'/safe_relative(p))==sha for p,sha in build['files'].items())
    except OSError:unchanged=False
    if not unchanged:report.update(state='inputs-changed',ck_verified=False,error='Plan or behavior assets changed during CK generation')
    write(work/'metadata.json',json.dumps(report,indent=2).encode());save_metadata(signature,report);return report

def coverage(data,build):
    """Check clips/bindings and timed commands; loop commands have no finite timing."""
    data=Path(data);base=data/'Meshes/AnimTextData';active=build['root_relative'] if build.get('entry_mode')=='direct' else build['core_relative'];core=active.encode()
    clip_files=[p for p in (base/'ClipGeneratorData').glob('*.txt') if core.lower() in p.read_bytes().lower()]
    event_files=[p for p in (base/'AnimEventInfo').glob('*.txt') if core.lower() in p.read_bytes().lower()]
    clips=b''.join(p.read_bytes() for p in clip_files);events=b''.join(p.read_bytes() for p in event_files)
    found=[s['name'] for s in build['states'] if (s['name']+'Clip\0').encode() in clips]
    missing_clips=[s['name'] for s in build['states'] if s['name'] not in found]
    event_lines=set(events.splitlines())
    missing_events=[s['event'] for s in build['states'] if not s.get('loop',True) and s['event'].encode() not in event_lines]
    untimed=[s['event'] for s in build['states'] if s.get('loop',True) and s['event'].encode() not in event_lines]
    offsets=b''.join(raw for p in (base/'AnimationOffsets').glob('*.txt') if core.lower() in (raw:=p.read_bytes()).lower()).lower()
    files=b'\n'+b''.join(p.read_bytes() for p in (base/'AnimationFileData').glob('*.txt')).lower().replace(b'\r',b'')
    bound=[];mapped=[]
    for state in build['states']:
        if not build.get('id') or not state.get('filename'):continue
        path=('Actors\\'+build['id']+'\\'+state['filename']).lower().encode()
        if path.rsplit(b'.',1)[0]+b'\0' in offsets:bound.append(state['name'])
        if b'\n'+path+b'\n' in files:mapped.append(state['name'])
    missing_bindings=[s['name'] for s in build['states'] if s['name'] not in bound]
    missing_files=[s['name'] for s in build['states'] if s['name'] not in mapped]
    timed=any(not s.get('loop',True) for s in build['states'])
    return {'found_clips':found,'missing_clips':missing_clips,'missing_events':missing_events,'unlisted_loop_events':untimed,
        'missing_bindings':missing_bindings,'missing_files':missing_files,
        'complete':bool(clip_files) and (not timed or bool(event_files)) and not any((missing_clips,missing_events,missing_bindings,missing_files)),
        'note':'Loop commands can be absent from finite-event timing data. Every clip, file and binding must exist; timed commands and runtime state/completion evidence are checked separately.'}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('plan',type=Path);parser.add_argument('--timeout',type=int,default=120)
    args=parser.parse_args();print(json.dumps(generate(args.plan,args.timeout),indent=2))
