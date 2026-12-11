"""Recoverable isolated profile; restoration waits until Fallout 4 exits."""
from pathlib import Path
import argparse,csv,ctypes,io,json,os,re,subprocess,time,uuid
from installation import ROOT,digest,write
from pipeline import game_directory
GAME=game_directory()
LOCK=ROOT/'test-sessions/active.json'

def documents():
    if os.name=='nt':
        value=ctypes.create_unicode_buffer(32768)
        if ctypes.windll.shell32.SHGetFolderPathW(None,5,None,0,value)==0:return Path(value.value)
    return Path.home()/'Documents'

def running_games():
    if os.name!='nt':return []
    result=subprocess.run(['tasklist.exe','/FI','IMAGENAME eq Fallout4.exe','/FO','CSV','/NH'],capture_output=True,text=True,
                          creationflags=subprocess.CREATE_NO_WINDOW,check=True)
    return [int(row[1]) for row in csv.reader(io.StringIO(result.stdout)) if row and row[0].lower()=='fallout4.exe']

def owner_alive(pid):
    if not pid:return False
    if pid==os.getpid():return True
    if os.name=='nt':
        result=subprocess.run(['tasklist.exe','/FI','PID eq '+str(int(pid)),'/FO','CSV','/NH'],capture_output=True,text=True,
                              creationflags=subprocess.CREATE_NO_WINDOW,check=True)
        return any(len(row)>1 and row[1]==str(pid) for row in csv.reader(io.StringIO(result.stdout)))
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False

def file_version(path):
    path=Path(path)
    if os.name!='nt' or not path.exists():return None
    version=ctypes.windll.version
    version.GetFileVersionInfoSizeW.argtypes=[ctypes.c_wchar_p,ctypes.c_void_p]
    version.GetFileVersionInfoW.argtypes=[ctypes.c_wchar_p,ctypes.c_uint32,ctypes.c_uint32,ctypes.c_void_p]
    version.VerQueryValueW.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(ctypes.c_uint)]
    size=version.GetFileVersionInfoSizeW(str(path),None)
    if not size:return None
    buffer=ctypes.create_string_buffer(size);pointer=ctypes.c_void_p();length=ctypes.c_uint()
    if not version.GetFileVersionInfoW(str(path),0,size,buffer) or not version.VerQueryValueW(buffer,'\\',ctypes.byref(pointer),ctypes.byref(length)):return None
    fields=ctypes.cast(pointer,ctypes.POINTER(ctypes.c_uint32*13)).contents
    return '.'.join(str(v) for v in (fields[2]>>16,fields[2]&65535,fields[3]>>16,fields[3]&65535))

def preflight(game=GAME):
    game=Path(game);version=file_version(game/'Fallout4.exe');directory=game/'Data/F4SE/Plugins'
    matching=[str(p) for p in directory.glob('*version*.bin') if version and version.replace('.','-') in p.name]
    return {'game':str(game),'executable_exists':(game/'Fallout4.exe').is_file(),'game_version':version,
        'running_game_pids':running_games(),'f4se_loader_installed':(game/'f4se_loader.exe').is_file(),
        'version_named_address_library_files':matching,'test_launch':'Fallout4.exe directly; F4SE loader is not invoked',
        'note':'Version-file inventory is diagnostic, not proof of mod compatibility. The test profile uses only explicitly selected plugins and their masters.'}

def dependencies(plugins,game=GAME,staged=None):
    from game_test.plugin_records import records
    ordered=[];visiting=set()
    def add(name):
        if Path(name).name!=name or not name.lower().endswith(('.esp','.esm','.esl')):raise ValueError('Invalid plugin name: '+name)
        if name.lower() in {p.lower() for p in ordered}:return
        if name.lower() in visiting:raise ValueError('Circular plugin dependencies')
        path=Path((staged or {}).get(name,game/'Data'/name))
        if not path.is_file():raise ValueError('Missing test dependency: '+str(path))
        visiting.add(name.lower())
        for key,value in next(records(path,{b'TES4'})).subs():
            if key==b'MAST':add(value.rstrip(b'\0').decode())
        visiting.remove(name.lower());ordered.append(name)
    for name in plugins:add(name)
    return ordered

def ini_setting(raw,section,key,value):
    encoding='utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig'
    output=[];current='';inserted=False
    for line in raw.decode(encoding).splitlines():
        match=re.match(r'^\s*\[([^]]+)\]',line)
        if match:
            if current.lower()==section.lower() and not inserted:output.append(key+'='+value);inserted=True
            current=match[1]
        if current.lower()==section.lower() and re.match(r'^\s*'+re.escape(key)+r'\s*=',line,re.I):continue
        output.append(line)
    if not inserted:
        if current.lower()!=section.lower():output.extend(('', '['+section+']'))
        output.append(key+'='+value)
    return ('\r\n'.join(output)+'\r\n').encode('utf-16' if encoding=='utf-16' else 'utf-8')

def prepare(cell,plugins,local=None,settings=None,lock=LOCK,history=None,game=GAME,dlls=None,save_subdir=None,pin_test_plugins=False,staged=None):
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]*',cell):raise ValueError('Use a cell EditorID such as FAPAnimationLab')
    if save_subdir is not None and not re.fullmatch(r'QuestQA_[0-9a-f]{32}',save_subdir):
        raise ValueError('Use a unique QA save directory')
    if running_games():raise RuntimeError('Close Fallout 4 before starting an isolated test')
    lock=Path(lock);lock.parent.mkdir(parents=True,exist_ok=True)
    try:
        with lock.open('x') as file:json.dump({'owner_pid':os.getpid()},file)
    except FileExistsError:raise RuntimeError('Unfinished test session: close the game and use Recover test profile')
    local=Path(local or Path.home()/'AppData/Local/Fallout4');settings=Path(settings or documents()/'My Games/Fallout4')
    run=Path(history or ROOT/'test-sessions')/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]);run.mkdir(parents=True)
    journal=run/'session.json';data={'state':'preparing','pid':None,'cell':cell,'files':[],'started':time.time(),'journal':str(journal),'runtime_verified':False}
    try:
        ordered=dependencies(plugins,game,staged) if staged else dependencies(plugins,game)
        data['preflight']=preflight(game)
        changes={local/'Plugins.txt':''.join('*'+p+'\r\n' for p in ordered if p.lower()!='fallout4.esm').encode(),
                 local/'loadorder.txt':('\r\n'.join(ordered)+'\r\n').encode()}
        watched_lists=()
        if pin_test_plugins:
            # Vortex owns these lists. Pin QA dependencies in the temporary INIs.
            # Fallout can still rewrite the lists on exit. Journal their exact
            # prelaunch bytes without writing to either file during preparation.
            watched_lists=tuple(changes)
            changes={}
            data['plugin_selection']='ini-test-files'
        for name in ('Fallout4.ini','Fallout4Custom.ini','Fallout4Prefs.ini'):
            path=settings/name;raw=path.read_bytes() if path.exists() else b''
            if name!='Fallout4Prefs.ini':raw=ini_setting(raw,'General','sStartingConsoleCommand','coc '+cell)
            if save_subdir and name!='Fallout4Prefs.ini':raw=ini_setting(raw,'General','sLocalSavePath',save_subdir+'\\')
            if pin_test_plugins and name!='Fallout4Prefs.ini':
                pinned=[p for p in ordered if p.lower()!='fallout4.esm']
                if len(pinned)>10:raise ValueError('Fallout supports ten test file slots')
                for slot,plugin in enumerate(pinned,1):
                    raw=ini_setting(raw,'General','sTestFile'+str(slot),plugin)
            if name=='Fallout4Custom.ini':
                raw=ini_setting(raw,'General','bAlwaysActive','1')
                for key in ('bEnableLogging','bEnableTrace'):raw=ini_setting(raw,'Papyrus',key,'1')
            changes[path]=raw
        for i,path in enumerate((*changes,*watched_lists)):
            if path.exists() and getattr(path.stat(),'st_file_attributes',0)&1:raise PermissionError('Test settings are read-only: '+str(path))
            old=path.read_bytes() if path.exists() else None;before=run/(str(i)+'.before')
            if old is not None:before.write_bytes(old)
            data['files'].append({'path':str(path),'before':str(before) if old is not None else None,'before_sha256':digest(before) if old is not None else None})
        if dlls is not None:
            selected={str(n).lower() for n in dlls}
            if any(Path(n).name!=n or not n.endswith('.dll') for n in selected):raise ValueError('Use DLL file names only')
            directory=Path(game)/'Data/F4SE/Plugins'
            available={p.name.lower():p for p in directory.glob('*.dll')}
            if selected-set(available):raise ValueError('Unknown F4SE DLL: '+', '.join(sorted(selected-set(available))))
            data['moves']=[{'path':str(path),'disabled':str(run/(str(i)+'.disabled-dll')),'sha256':digest(path)}
                for i,(name,path) in enumerate(sorted(available.items())) if name not in selected]
        data.update(plugins=ordered,settings=str(settings))
        write(journal,json.dumps(data,indent=2).encode());write(lock,json.dumps({'journal':str(journal),'owner_pid':os.getpid()}).encode())
        for item in data.get('moves',[]):
            path=Path(item['path'])
            if digest(path)!=item['sha256']:raise RuntimeError('DLL changed before disabling: '+str(path))
            # Atomic same-volume rename: never copy/delete DLL contents.
            path.rename(item['disabled'])
        for path,raw in changes.items():write(path,raw)
        data['state']='prepared';write(journal,json.dumps(data,indent=2).encode());return data
    except BaseException:
        if journal.exists():restore(journal,lock=lock)
        else:lock.unlink(missing_ok=True)
        raise

def restore(journal=None,lock=LOCK):
    lock=Path(lock)
    if lock.exists():
        info=json.loads(lock.read_text());owner=info.get('owner_pid')
        if owner!=os.getpid() and owner_alive(owner):raise RuntimeError('Another pipeline process owns this test profile')
    if journal is None:
        if not lock.exists():return {'state':'no-active-session'}
        info=json.loads(lock.read_text())
        if 'journal' not in info:
            if running_games():raise RuntimeError('Close Fallout 4 before recovering the profile')
            lock.unlink();return {'state':'recovered-before-mutation'}
        journal=info['journal']
    if running_games():raise RuntimeError('Close Fallout 4 first; its isolated profile must remain active until exit')
    journal=Path(journal);data=json.loads(journal.read_text())
    if data['state']=='restored':
        if lock.exists() and json.loads(lock.read_text()).get('journal')==str(journal):lock.unlink()
        return data
    for item in data['files']:
        if item['before'] and digest(item['before'])!=item['before_sha256']:raise RuntimeError('Test backup integrity check failed')
    # Validate every moved DLL before restoring anything. Conflicts retain both copies for review.
    for item in data.get('moves',[]):
        target=Path(item['path']);disabled=Path(item['disabled'])
        if disabled.exists() and digest(disabled)!=item['sha256']:raise RuntimeError('Disabled DLL backup changed: '+str(disabled))
        if target.exists() and digest(target)!=item['sha256']:raise RuntimeError('DLL restore conflict; original retained at '+str(disabled))
        if not disabled.exists() and not target.exists():raise RuntimeError('Missing DLL and recovery copy: '+str(target))
    for item in data.get('moves',[]):
        target=Path(item['path']);disabled=Path(item['disabled'])
        if not target.exists():disabled.rename(target)
        if digest(target)!=item['sha256']:raise RuntimeError('DLL restoration hash mismatch')
    for i,item in enumerate(data['files']):
        path=Path(item['path'])
        if path.exists():write(journal.parent/(str(i)+'.after'),path.read_bytes())
        if item['before']:
            write(path,Path(item['before']).read_bytes())
            if digest(path)!=item['before_sha256']:raise RuntimeError('Restoration hash mismatch: '+str(path))
        else:path.unlink(missing_ok=True)
    data['state']='restored';data['restored_at']=time.time();write(journal,json.dumps(data,indent=2).encode())
    if lock.exists() and json.loads(lock.read_text()).get('journal')==str(journal):lock.unlink()
    return data

def parse_evidence(text):
    plays=[];motion=[];failures=[];subgraphs=[]
    for line in text.splitlines():
        if 'FAPBehaviorProbe[' in line:subgraphs.append(line[line.index('FAPBehaviorProbe['):])
        if 'FAP_PLAY|' in line:plays.append(line[line.index('FAP_PLAY|'):])
        if 'FAP_NAV_FAILED|' in line:failures.append(line[line.index('FAP_NAV_FAILED|'):])
        if 'FAP_MOTION|' in line:
            parts=line[line.index('FAP_MOTION|'):].split('|')
            try:
                values=list(map(float,parts[2:8]));delta=[values[i+3]-values[i] for i in range(3)]
                motion.append({'tag':parts[1],'delta_units':delta,'distance_units':sum(v*v for v in delta)**.5})
            except (ValueError,IndexError):continue
    return {'play_requests':plays,'actor_displacements':motion,'navigation_failures':failures,'subgraph_events':subgraphs,'visual_playback_verified':False,
            'note':'Idle acceptance and actor displacement do not establish visual quality or isolate root motion from AI movement.'}

def audit_root_motion(evidence,plugins,game=GAME):
    from root_motion import read_root_motion
    results=[]
    for registry in (ROOT/'published').glob('*/installed.json'):
        plan=json.loads(registry.read_text())['plan']
        if Path(plan['plugin']).name.lower() not in {p.lower() for p in plugins}:continue
        path=Path(game)/'Data/Meshes'/plan['animation_path'].replace('\\','/')
        if not path.exists():continue
        motion=read_root_motion(path)
        if not motion['present'] or motion['distance']<1:continue
        observed=[m['distance_units'] for m in evidence.get('actor_displacements',[]) if m['tag']==plan['identifier']]
        status='No matching displacement sample was recorded'
        if observed:status='Actor displacement observed; review AI interference and rendered motion' if max(observed)>motion['distance']*.1 else 'Little actor displacement: inspect behavior support for extracted root motion'
        results.append({'identifier':plan['identifier'],'expected_endpoint_distance_units':motion['distance'],'observed_actor_distances_units':observed,'review':status,'verified':False})
    return results

def profile_changes(data):
    """Check effective enabled plugins/order; tolerate comments and discovered disabled entries."""
    expected=[p.lower() for p in data['plugins']];paths={Path(i['path']).name.lower():Path(i['path']) for i in data['files']};changed=[]
    if data.get('plugin_selection')=='ini-test-files':
        import configparser
        wanted=[p for p in expected if p!='fallout4.esm']
        for name in ('fallout4.ini','fallout4custom.ini'):
            path=paths[name]
            try:
                raw=path.read_bytes()
                ini=configparser.RawConfigParser(strict=False,allow_no_value=True)
                ini.read_string(raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig'))
                section=next(s for s in ini.sections() if s.lower()=='general')
                actual=[ini.get(section,'sTestFile'+str(i),fallback='').lower() for i in range(1,len(wanted)+1)]
            except (OSError,ValueError,UnicodeError,configparser.Error,StopIteration) as error:actual=[str(error)]
            if actual!=wanted:changed.append({'path':str(path),'expected':wanted,'observed':actual})
        return changed
    for name in ('plugins.txt','loadorder.txt'):
        path=paths[name]
        try:
            # Fallout replaces this file while discovering disabled content.
            # A brief missing/sharing window is not an activation change.
            for attempt in range(4):
                try:
                    text=path.read_text(encoding='utf-8-sig');break
                except (FileNotFoundError,PermissionError):
                    if attempt==3:raise
                    time.sleep(.025)
            lines=[line.strip() for line in text.splitlines()]
            if name=='plugins.txt':
                actual=[line[1:].lower() for line in lines if line.startswith('*') and line[1:].lower()!='fallout4.esm']
                wanted=[p for p in expected if p!='fallout4.esm']
            else:
                actual=[line.lstrip('*').lower() for line in lines if line and not line.startswith('#') and line.lstrip('*').lower() in expected];wanted=expected
        except (OSError,UnicodeError) as error:actual=[str(error)];wanted=expected
        if actual!=wanted:changed.append({'path':str(path),'expected':wanted,'observed':actual})
    return changed

def _sync_process(data,process,journal,emit):
    info=getattr(process,'lifecycle_info',None)
    if not callable(info):return
    current=info();changed=any(data.get(k)!=v for k,v in current.items())
    if changed:
        entering=bool(current.get('unattributed_game_pids')) and current.get('unattributed_game_pids')!=data.get('unattributed_game_pids')
        data.update(current);write(journal,json.dumps(data,indent=2).encode())
        if entering:emit('A Fallout process has no proven launch ancestry. Its profile remains active; close that game manually. Stop will not terminate it.')


def run(cell='FAPAnimationLab',plugins=('FAPAnimationLab.esp',),stop=None,emit=print,game=GAME,process_factory=None,on_tick=None,dlls=None):
    game=Path(game)
    data=prepare(cell,list(plugins),game=game,**({'dlls':dlls} if dlls is not None else {}));journal=Path(data['journal']);process=None
    try:
        changed=profile_changes(data)
        if changed:
            data.update(invalid_reason='test_profile_changed',profile_conflicts=changed)
            raise RuntimeError('Test plugin lists changed before launch; close the mod manager and retry')
        env=dict(os.environ,SteamAppId='377160',SteamGameId='377160')
        process=(process_factory or subprocess.Popen)([str(game/'Fallout4.exe'),'-len'],cwd=game,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        data['preflight']['test_launch']=getattr(process,'launch_method',
            'Custom process factory; see owned process paths' if process_factory else 'Fallout4.exe directly; F4SE loader is not invoked')
        from owned_process import track
        process=track(process,game)
        data.update(state='running',pid=process.pid);write(journal,json.dumps(data,indent=2).encode())
        emit('Test running. Exit Fallout 4 to restore all INIs and plugin lists. Stop closes only launch-owned processes.')
        stop_sent=False;next_profile_check=0.0
        while process.poll() is None:
            _sync_process(data,process,journal,emit)
            now=time.monotonic()
            if not data.get('invalid_reason') and now>=next_profile_check:
                next_profile_check=now+.5
                changed=profile_changes(data)
                if changed:
                    data.update(invalid_reason='test_profile_changed',profile_conflicts=changed)
                    for i,item in enumerate(changed):
                        path=Path(item['path'])
                        if path.exists():write(journal.parent/('profile-conflict-'+str(i)+'.txt'),path.read_bytes())
                    write(journal,json.dumps(data,indent=2).encode())
                    emit('Test profile changed externally. Stopping only launch-owned processes; this run is inconclusive. Close the mod manager before retrying.')
                    process.terminate();stop_sent=True
            if on_tick:on_tick(data)
            interval=.01 if process_factory else .5
            if stop and stop.wait(interval):
                if not stop_sent:process.terminate();stop_sent=True
                else:time.sleep(interval)
            elif not stop:time.sleep(interval)
        _sync_process(data,process,journal,emit)
        data['exit_code']=process.returncode
        logfile=Path(data['settings'])/'Logs/Script/Papyrus.0.log'
        evidence=parse_evidence(logfile.read_text(errors='replace')) if logfile.exists() and logfile.stat().st_mtime>=data['started'] else {'note':'No fresh Papyrus log','visual_playback_verified':False}
        evidence['root_motion_review']=audit_root_motion(evidence,data['plugins'],game)
        write(journal.parent/'evidence.json',json.dumps(evidence,indent=2).encode())
    finally:
        try:
            if process and process.poll() is None:process.terminate();process.wait(timeout=30)
        finally:
            if process:_sync_process(data,process,journal,emit)
            write(journal,json.dumps(data,indent=2).encode())
            if running_games():
                data['state']='awaiting-game-exit';write(journal,json.dumps(data,indent=2).encode())
                emit('Profile retained: a Fallout process is still running. Close it and recover the test profile; no unrelated process was terminated.')
            else:
                restore(journal)
                close=getattr(process,'close',None)
                if callable(close):close()
    result=json.loads(journal.read_text())
    if result['state']!='restored':raise RuntimeError('Fallout is still running; isolated profile retained for recovery after exit')
    emit('Original profile restored and hashes verified: '+str(journal));return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--cell',default='FAPAnimationLab')
    parser.add_argument('--plugins',nargs='+',default=['FAPAnimationLab.esp']);parser.add_argument('--recover',action='store_true');args=parser.parse_args()
    print(json.dumps(restore() if args.recover else run(args.cell,args.plugins),indent=2))
