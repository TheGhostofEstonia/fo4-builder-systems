"""Build, stage, analyze and reversibly run isolated carrying probes."""
import argparse,json,math,re,shutil,struct,subprocess
from pathlib import Path
from installation import write,digest
from pipeline import ROOT,game_directory,load_config
from object_route import Route
from game_test.plugin_records import Record,records,sub,zstr,packed,group
from production_authoring import compile_script
import train_runtime

DEFAULT_CENTER=(12000.0,-10000.0,0.0)
USED_AS_PLATFORM=train_runtime.USED_AS_PLATFORM
ENTRY_CLEARANCE_UNITS=128.0  # Spawn above the support plane; this is not the settled floor height.
PROBE_REVISION=2

def rig_config(source,output):
    return {'source':str(Path(source).resolve()),'output':str(Path(output).resolve()),'body':['CarryFloor'],'doors':[],'wheels':[],
        'car_count':1,'units_per_meter':70,'source_units_per_meter':1,'fps':30,'route_type':'shuttle','path_m':[[0,0,0],[0,30,0]],
        'stations_m':[0,30],'station_dwell_s':[6,6],'station_doors':['none','none'],'speed_m_s':3,'max_accel_m_s2':.5,
        'moving_collision':True,'reduce_keys':True,'schedule':{'first_departure':'06:00','every_minutes':60,'last_departure':'22:00'}}

def samples(config,step_s=.5):
    route=Route(config);n=math.ceil(route.frames/route.fps/step_s)
    if n>126:raise ValueError('Carrying rig exceeds the 128-element script array budget')
    return [{'seconds':i*route.frames/route.fps/n,**route.sample(i*route.frames/n)} for i in range(n+1)]

def script_source(identifier,config):
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}',identifier):raise ValueError('Use a short script identifier')
    ss=samples(config);u=float(config.get('units_per_meter',70));name='FAPCarry_'+identifier;lines=[]
    if any(abs(p['point'][0])+abs(p['point'][2])>1e-6 or abs(p['yaw'])>1e-6 for p in ss):
        raise ValueError('The controlled carrying comparison requires the straight +Y rig')
    for field,values in [('Times',[p['seconds'] for p in ss]),('Positions',[p['point'][1]*u for p in ss])]:
        lines.append(f'    {field} = new Float[{len(values)}]')
        lines += [f'    {field}[{i}] = {v:.6f}' for i,v in enumerate(values)]
    return name,SCRIPT.replace('{name}',name).replace('{setup}','\n'.join(lines))

SCRIPT="""Scriptname {name} extends ObjectReference
Bool Property Baked = true Auto Const
Bool Property AutoStart = false Auto Const
Bool Property ChangeMotionType = false Auto Const
String Property ParkedSequence = "FAPObjectParked" Auto Const
Bool queued = false
Bool starting = false
Bool ownsMotion = false
Int generation = 0
Int loadAttempts = 0
String Property CaseName Auto Const
Float Property OriginX Auto Const
Float Property OriginY Auto Const
Float Property OriginZ Auto Const
Float Property StandHeight = 20.0 Auto Const
Float Property SpawnHeight = 148.0 Auto Const
Float Property TestSeconds = 60.0 Auto Const
Float[] Times
Float[] Positions
Float epochDays
Float epochReal
Int target = 1
Bool running = false
Function Setup()
{setup}
EndFunction
Float Function Scale()
    GlobalVariable value = Game.GetFormFromFile(0x3A, "Fallout4.esm") as GlobalVariable
    If value && value.GetValue() > 0.0
        Return value.GetValue()
    EndIf
    Return 20.0
EndFunction
Event OnLoad()
    Debug.Trace("FAP_CARRY_STATUS|" + CaseName + "|OnLoad|3D=" + Is3DLoaded())
    If AutoStart
        QueueStudy(3.0)
    EndIf
EndEvent
Event OnInit()
    Debug.Trace("FAP_CARRY_STATUS|" + CaseName + "|OnInit|3D=" + Is3DLoaded())
    If AutoStart
        QueueStudy(8.0)
    EndIf
EndEvent
Function QueueStudy(Float delaySeconds)
    If !running && !starting && !queued
        queued = true
        StartTimer(delaySeconds, 2)
    EndIf
EndFunction
Event OnActivate(ObjectReference actionRef)
    If actionRef != Game.GetPlayer()
        Return
    EndIf
    If running
        StopStudy()
        Return
    EndIf
    Debug.Notification("Carrying study: stand still on the deck; starting in 3 seconds")
    QueueStudy(3.0)
EndEvent
Function BeginStudy()
    If running || starting
        Return
    EndIf
    starting = true
    generation += 1
    Int attempt = generation
    Debug.Trace("FAP_CARRY_STATUS|" + CaseName + "|begin attempt|3D=" + Is3DLoaded())
    If !Is3DLoaded()
        loadAttempts += 1
        starting = false
        If loadAttempts < 15 && AutoStart
            QueueStudy(1.0)
        Else
            Debug.Trace("FAP_CARRY_ERROR|" + CaseName + "|3D unavailable")
        EndIf
        Return
    EndIf
    Float riderZ = Game.GetPlayer().GetPositionZ()
    Debug.Trace("FAP_CARRY_STATUS|" + CaseName + "|preflight|rider=" + Game.GetPlayer().GetPositionX() + "," + Game.GetPlayer().GetPositionY() + "," + riderZ + "|platform=" + GetPositionX() + "," + GetPositionY() + "," + GetPositionZ() + "|stand=" + StandHeight + "|spawn=" + SpawnHeight)
    Float expectedStandZ = OriginZ + StandHeight
    Float minimumStandZ = expectedStandZ - 10.0
    If riderZ < minimumStandZ
        Debug.Trace("FAP_CARRY_UNSUPPORTED|" + CaseName + "|rider below deck before start|riderZ=" + riderZ + "|minimumZ=" + minimumStandZ + "|expectedZ=" + expectedStandZ)
        Debug.Notification("Carrying study stopped: the rider is below the deck")
        StopStudy()
        Return
    EndIf
    If Math.Abs(GetPositionX() - OriginX) > 1.0 || Math.Abs(GetPositionY() - OriginY) > 1.0 || Math.Abs(GetPositionZ() - OriginZ) > 1.0
        Debug.Trace("FAP_CARRY_ERROR|" + CaseName + "|platform is away from its staged origin; refusing to snap an occupied platform")
        StopStudy()
        Return
    EndIf
    Setup()
    If generation != attempt || !starting
        Return
    EndIf
    ownsMotion = true
    Bool accepted = true
    If Baked
        accepted = PlayGamebryoAnimation("FAPObjectLoop", true, 0.0)
    ElseIf ParkedSequence != ""
        accepted = PlayGamebryoAnimation(ParkedSequence, true, 0.0)
    EndIf
    If generation != attempt || !starting
        Return
    EndIf
    Debug.Trace("FAP_CARRY_STATUS|" + CaseName + "|animation accepted=" + accepted)
    If !accepted
        Debug.Trace("FAP_CARRY_ERROR|" + CaseName + "|animation rejected")
        StopStudy()
        Return
    EndIf
    epochDays = Utility.GetCurrentGameTime()
    epochReal = Utility.GetCurrentRealTime()
    running = true
    starting = false
    target = 1
    RecordSample()
    If !Baked
        Travel()
    EndIf
    If running && generation == attempt
        StartTimer(0.1, 1)
    EndIf
EndFunction
Function StopStudy()
    generation += 1
    Bool hadMotion = ownsMotion
    ownsMotion = false
    running = false
    starting = false
    queued = false
    CancelTimer(1)
    CancelTimer(2)
    CancelTimer(3)
    If hadMotion
        If !Baked
            StopTranslation()
        EndIf
        If ParkedSequence != ""
            PlayGamebryoAnimation(ParkedSequence, true, 0.0)
        EndIf
    EndIf
    Debug.Trace("FAP_CARRY_END|" + CaseName)
EndFunction
Function RecordSample()
    Actor rider = Game.GetPlayer()
    Float elapsed = (Utility.GetCurrentGameTime() - epochDays) * 86400.0 / Scale()
    String mode = "reference"
    If Baked
        mode = "baked"
    EndIf
    Debug.Trace("FAP_CARRY|" + CaseName + "|" + mode + "|" + elapsed + "|" + (Utility.GetCurrentRealTime() - epochReal) + "|" + rider.GetPositionX() + "|" + rider.GetPositionY() + "|" + rider.GetPositionZ() + "|" + GetPositionX() + "|" + GetPositionY() + "|" + GetPositionZ() + "|" + GetAngleZ())
EndFunction
Function Travel()
    Float span = Times[target] - Times[target - 1]
    Float distance = Math.Abs(Positions[target] - Positions[target - 1])
    If distance < 0.01
        StartTimer(span, 3)
    Else
        TranslateTo(OriginX, OriginY + Positions[target], OriginZ, 0, 0, 0, distance / span)
    EndIf
EndFunction
Function Advance()
    If !running || Baked
        Return
    EndIf
    target += 1
    If target >= Times.Length
        target = 1
    EndIf
    Travel()
EndFunction
Event OnTimer(Int timerID)
    If timerID == 2
        queued = false
        BeginStudy()
    ElseIf timerID == 3
        Advance()
    ElseIf timerID == 1 && running
        RecordSample()
        If (Utility.GetCurrentGameTime() - epochDays) * 86400.0 / Scale() >= TestSeconds
            StopStudy()
        Else
            StartTimer(0.1, 1)
        EndIf
    EndIf
EndEvent
Event OnTranslationComplete()
    Advance()
EndEvent
Event OnTranslationFailed()
    If running
        Debug.Trace("FAP_CARRY_ERROR|" + CaseName + "|translation failed")
        StopStudy()
    EndIf
EndEvent
Event OnCellDetach()
    StopStudy()
EndEvent
"""

def build(output,emit=print):
    from object_project import build as build_object
    output=Path(output).resolve();game=game_directory()
    if output.is_relative_to((game/'Data').resolve()):raise ValueError('Build carrying probes outside game Data')
    output.mkdir(parents=True,exist_ok=True);source=output/'CarryFloor.blend';project=output/'carry.project.json'
    if source.exists() or project.exists():raise ValueError('Choose a new folder to preserve prior experiments')
    result=subprocess.run([load_config()['blender'],'--background','--factory-startup','--python-exit-code','1','--python',str(ROOT/'blender_carry_rig.py'),'--',str(source)],capture_output=True,text=True,timeout=180)
    write(output/'source-build.log',(result.stdout+'\n'+result.stderr).encode())
    if result.returncode:raise RuntimeError('Carrying source build failed: '+str(output/'source-build.log'))
    config=rig_config(source,output/'build');write(project,json.dumps(config,indent=2).encode());manifest=build_object(project,emit=emit)
    return {'project':str(project),'manifest':str(Path(config['output'])/'object-manifest.json'),'duration_s':manifest['duration'],'runtime_verified':False}

def stage(project,source_plugin,cell_id='FAPtraintest',identifier='CarryStudy',center=DEFAULT_CENTER,game=None,auto_case=None,startup_quest=False,reference_model=None,reference_stand_height=None,preserve_reference_motion=False,external_assets=(),reference_spawn_height=None):
    if reference_model is not None and auto_case=='baked':raise ValueError('A native reference control disables the generated baked deck; choose the reference case')
    if type(preserve_reference_motion)!=bool or (preserve_reference_motion and auto_case!='reference'):raise ValueError('Preserving motion type requires the explicit reference auto case')
    if reference_model is not None and auto_case!='reference':raise ValueError('A reference model override requires the explicit reference auto case')
    if reference_model is not None and (type(reference_stand_height) not in (int,float) or not math.isfinite(reference_stand_height)):raise ValueError('A custom reference model requires an explicit finite measured reference stand height')
    if reference_model is None and reference_stand_height is not None:raise ValueError('A reference stand height requires a custom reference model')
    if reference_spawn_height is not None and (reference_model is None or type(reference_spawn_height) not in (int,float) or not math.isfinite(reference_spawn_height)):raise ValueError('A reference spawn height needs a custom reference model and a finite measured value')
    if startup_quest and not auto_case:raise ValueError('Startup quest requires an explicit auto case')
    if auto_case not in (None,'baked','reference'):raise ValueError('Choose baked or reference auto case')
    from object_project import project_config,verify_build
    import asset_package
    game=Path(game or game_directory()).resolve();project=Path(project).resolve();config=project_config(project)
    out=Path(config['output'])
    if out.resolve().is_relative_to((game/'Data').resolve()):raise ValueError('Stage carrying probes outside game Data')
    manifest=json.loads((out/'object-manifest.json').read_text(encoding='utf-8'));verify_build(project,manifest)
    source_plugin=Path(source_plugin).resolve()
    if source_plugin.parent!=(game/'Data').resolve():raise ValueError('Source plugin must be installed in Data')
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}',identifier):raise ValueError('Use a short identifier')
    if len(center)!=3 or not all(math.isfinite(float(v)) for v in center):raise ValueError('Finite XYZ center required')
    items=list(records(source_plugin,{b'TES4',b'CELL'}));h=items[0]
    if h.flags&(0x80|0x200):raise ValueError('Use a regular nonlocalized source plugin')
    cell=next((r for r in items if r.signature==b'CELL' and r.editor_id==cell_id),None)
    if cell is None or not dict(cell.subs()).get(b'DATA',b'\0')[0]&1:raise ValueError('Choose an interior cell defined by the source plugin')
    masters=[v.rstrip(b'\0').decode() for k,v in h.subs() if k==b'MAST']+[source_plugin.name];own=len(masters)<<24
    if len(masters)>253 or 'fallout4.esm' not in [m.lower() for m in masters]:raise ValueError('Source must master Fallout4.esm')
    fo4=[m.lower() for m in masters].index('fallout4.esm')<<24;stage_root=out/('carry-package-'+identifier if auto_case else 'carry-package')
    if stage_root.exists():raise ValueError('Preserve the existing carrying package; use a new build folder')
    stage_root.mkdir();data=stage_root/'Data';scripts=data/'Scripts';sources=scripts/'Source/User';sources.mkdir(parents=True)
    mesh=data/'Meshes/FAPObjects'/identifier/'AnimatedObject.nif';mesh.parent.mkdir(parents=True);shutil.copy2(manifest['model'],mesh)
    reference_bounds=None
    if reference_model is not None:
        from driven_project import mesh_bounds
        reference_model=Path(reference_model).resolve();reference_bounds=mesh_bounds(reference_model)
        shutil.copy2(reference_model,mesh.with_name('ReferenceCar.nif'))
    name,text=script_source(identifier,config);psc=sources/(name+'.psc');write(psc,text.encode())
    compiled=stage_root/'compiled';compiled.mkdir();pex=compile_script(psc,compiled);shutil.copy2(pex,scripts/pex.name)
    def rec(sig,fid,fields,flags=0):return Record(sig.encode(),fid,flags,b''.join(sub(k,v) for k,v in fields),cell.tail)
    actis=[];refs=[];cases=[];counter=0x800
    for i,mode in enumerate(('baked','reference')):
        base=own|counter;fid=own|(counter+1);counter+=2
        position=[float(center[0])+i*840,float(center[1]),float(center[2])];case=identifier+('Baked' if i==0 else 'Reference')
        stand_height=float(reference_stand_height) if i==1 and reference_model is not None else 20.0
        # Closed custom models need a deliberate entry point inside their headroom.
        # Preserve their existing explicit height unless a separate spawn height is supplied.
        spawn_height=(stand_height if reference_spawn_height is None else float(reference_spawn_height)) if i==1 and reference_model is not None else stand_height+ENTRY_CLEARANCE_UNITS
        props=[('Baked','bool',i==0),('CaseName','string',case),('StandHeight','float',stand_height)]+([('AutoStart','bool',mode==auto_case and not startup_quest)] if auto_case else [])+[(key,'float',value) for key,value in zip(('OriginX','OriginY','OriginZ'),position)]
        props.append(('SpawnHeight','float',spawn_height))
        if i==1 and preserve_reference_motion:props.append(('ChangeMotionType','bool',False))
        if i==1 and reference_model is not None:props.append(('ParkedSequence','string',''))
        model_name='ReferenceCar.nif' if i==1 and reference_model is not None else 'AnimatedObject.nif'
        bounds=reference_bounds if i==1 and reference_bounds is not None else (-120,-250,0,120,250,40)
        actis.append(rec('ACTI',base,[('EDID',zstr(case+'Base')),('FULL',zstr('Carry study: '+mode)),('VMAD',train_runtime.vmad([(name,props)])),('OBND',struct.pack('<6h',*bounds)),('MODL',zstr('FAPObjects\\'+identifier+'\\'+model_name)),('FNAM',b'\0\0')],flags=USED_AS_PLATFORM))
        enabled=not(reference_model is not None and mode=='baked')
        refs.append(rec('REFR',fid,[('EDID',zstr(case+'Ref')),('NAME',struct.pack('<I',base)),('DATA',struct.pack('<6f',*position,0,0,0))],0x400|(0 if enabled else 0x800)))
        cases.append({'case':case,'mode':mode,'ref_form_id':f'{fid:08X}','origin':position,'stand':[position[0],position[1],position[2]+stand_height],
                      'spawn':[position[0],position[1],position[2]+spawn_height],
                      'stand_height':stand_height,'spawn_height':spawn_height,'entry_clearance_units':spawn_height-stand_height,'changes_motion_type':False,'used_as_platform':True,'enabled':enabled,'motion_source':'nif'})
    ground=rec('REFR',own|counter,[('EDID',zstr(identifier+'CatchFloor')),('NAME',struct.pack('<I',fo4|0x12DC30)),('XSCL',struct.pack('<f',10)),('DATA',struct.pack('<6f',float(center[0])+420,float(center[1])+1050,float(center[2])-100,0,0,0))]);counter+=1
    quest=None
    if startup_quest:
        from experiment_startup import build as build_startup
        selected=refs[0 if auto_case=='baked' else 1]
        quest,script=build_startup(identifier,own|counter,selected.form_id,compiled,cell.tail,activate=True,offset=(0,0,cases[0 if auto_case=='baked' else 1]['spawn_height']));counter+=1
        shutil.copy2(script['psc'],sources/Path(script['psc']).name);shutil.copy2(script['pex'],scripts/Path(script['pex']).name)
    label=struct.pack('<I',cell.form_id);children=group(label,6,group(label,8,b''.join(packed(r) for r in refs))+group(label,9,packed(ground)))
    cells=group(b'CELL',0,group(struct.pack('<I',(cell.form_id&0xffffff)%10),2,group(struct.pack('<I',(cell.form_id&0xffffff)//10%10),3,packed(cell)+children)))
    fields=[('HEDR',struct.pack('<fII',1,len(actis)+len(refs)+2+(1 if quest else 0),counter)),('CNAM',zstr('Fallout carrying study'))]
    for m in masters:fields.extend([('MAST',zstr(m)),('DATA',b'\0'*8)])
    plugin=data/('FAPCarry_'+identifier+'.esp');write(plugin,packed(rec('TES4',0,fields))+group(b'ACTI',0,b''.join(packed(r) for r in actis))+(group(b'QUST',0,packed(quest)) if quest else b'')+cells)
    spec=stage_root/'package-spec.json';write(spec,json.dumps({'data_root':'Data','files':[str(p.relative_to(data)) for p in data.rglob('*') if p.is_file()],'external_dependencies':masters+list(external_assets)},indent=2).encode())
    package=asset_package.stage(spec,stage_root/'package')
    report={'version':1,'controller_revision':PROBE_REVISION,'project':str(project),'project_sha256':digest(project),'source_plugin':str(source_plugin),'source_sha256':digest(source_plugin),'cell':cell_id,'identifier':identifier,'plugin':str(plugin),'package':package['report'],
        'cases':cases,'auto_case':auto_case,'startup_quest':bool(startup_quest),'reference_model':str(reference_model) if reference_model else None,'reference_stand_height':reference_stand_height,'cycle_s':Route(config).frames/Route(config).fps,'human_participation_required':True,'runtime_verified':False,
        'instructions':['Install with asset_package.py and test only this plugin and its masters using test_session.',
            'Choose one case per fresh session; coc '+cell_id+'; set player XYZ to the case spawn coordinates and let the player settle.',
            'Look down and activate the deck. Stand still for at least 35 game seconds; the study begins after 3 seconds. Do not move or open menus.',
            'Wait for the 60-second run to finish, quit, then analyze the fresh Papyrus log before trying the other case.',
            'A compile or predicted NIF pose does not prove passenger carrying.']}
    if auto_case:report['instructions'][1:4]=[('The startup quest requests one entry placement after target and player 3D load.' if startup_quest else 'Place the player on the selected deck before its automatic start; the controller never teleports the player.'), 'Stand still without movement or menus for 60 game seconds. Status traces record 3D loading and animation acceptance.']
    path=stage_root/'study.json';write(path,json.dumps(report,indent=2).encode());return {**report,'report':str(path)}


def analyze_study(log,study_path,case,no_movement_input=False):
    """Analyze one case and preserve the exact packaged model identity for downstream evidence gates."""
    import hashlib,zipfile
    from passenger_probe import analyze_ride
    study_path=Path(study_path).resolve();study=json.loads(study_path.read_text(encoding='utf-8'))
    selected=next((entry for entry in study.get('cases',[]) if entry.get('case')==case),None)
    if selected is None:raise ValueError('Case is not in this carrying study')
    project=Path(study['project'])
    if study.get('project_sha256') and digest(project)!=study['project_sha256']:raise ValueError('Carrying project changed since staging')
    report=analyze_ride(log,project,case,selected['origin'],no_movement_input)
    package=json.loads(Path(study['package']).read_text(encoding='utf-8'))
    if digest(package['archive'])!=package['archive_sha256']:raise ValueError('Carrying package changed since staging')
    model='ReferenceCar.nif' if selected['mode']=='reference' and study.get('reference_model') else 'AnimatedObject.nif'
    relative=f"Meshes/FAPObjects/{study['identifier']}/{model}"
    item=next((entry for entry in package['files'] if entry['relative'].lower()==relative.lower()),None)
    if item is None:raise ValueError('Carrying package does not contain its platform model')
    with zipfile.ZipFile(package['archive']) as archive:raw=archive.read('Data/'+item['relative'])
    if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise ValueError('Carrying model archive hash mismatch')
    installed=game_directory()/'Data'/Path(item['relative'])
    report.update(platform_model_sha256=item['sha256'],study=str(study_path),study_sha256=digest(study_path),
        installed_model_matches=installed.is_file() and digest(installed)==item['sha256'],
        changes_motion_type=selected.get('changes_motion_type',True),used_as_platform=selected.get('used_as_platform',False))
    return report

def playtest(study_path,output=None,stop=None,emit=print,physics_fix=None,manual_retry=False):
    """Run one automatic case, archive fresh evidence and revert temporary assets after exit.

    Human participation must be arranged by the caller. No-input attestation is
    deliberately left false; an observed ride can be reanalyzed after the rider confirms it.
    """
    import threading,time,uuid
    import asset_package,installation,test_session
    from production_build import lock
    launch={}
    if physics_fix is not False:
        from f4se_test import Process
        game=game_directory();version=test_session.file_version(game/'Fallout4.exe')
        required=[game/'f4se_loader.exe',game/'Data/F4SE/Plugins/HighFPSPhysicsFix.dll',
            game/('f4se_'+'_'.join(str(version).split('.')[:3])+'.dll'),
            game/'Data/F4SE/Plugins'/('version-'+str(version).replace('.','-')+'.bin')]
        available=bool(version) and all(path.is_file() for path in required)
        if physics_fix is True and not available:raise ValueError('Physics-fix test needs the installed matching F4SE runtime, HighFPSPhysicsFix and Address Library')
        physics_fix=available
        if physics_fix:launch={'process_factory':Process,'dlls':['HighFPSPhysicsFix.dll']}
    study_path=Path(study_path).resolve();study=json.loads(study_path.read_text(encoding='utf-8'))
    if study.get('controller_revision')!=PROBE_REVISION:raise ValueError('Restage this study: its controller predates the physics-control repair')
    if study.get('auto_case') not in ('baked','reference'):raise ValueError('Playtest needs an automatically started study')
    selected=next((c for c in study['cases'] if c['mode']==study['auto_case']),None)
    if selected is None:raise ValueError('Study does not contain its automatic case')
    if study.get('project_sha256') and digest(study['project'])!=study['project_sha256']:raise ValueError('Study project changed; stage a fresh case')
    if study.get('source_sha256') and digest(study['source_plugin'])!=study['source_sha256']:raise ValueError('Source plugin changed; stage a fresh case')
    output=Path(output).resolve() if output else ROOT/'test-output/carry-runtime'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8])
    if output.exists() or output.is_relative_to((game_directory()/'Data').resolve()):raise ValueError('Choose a new test output directory outside Data')
    case=selected['case'];stop=stop or threading.Event();reason=None;session=None;problem=None;probe_stop_requested=False
    with lock(ROOT/'test-sessions/carrying.lock'):
        if test_session.running_games() or test_session.LOCK.exists():raise RuntimeError('Close Fallout 4 and recover any active test session before testing')
        output.mkdir(parents=True);started=time.time();logfile=test_session.documents()/'My Games/Fallout4/Logs/Script/Papyrus.0.log'
        receipt=asset_package.install(study['package'])
        try:write(output/'install.json',json.dumps({'receipt':receipt['receipt'],'study':str(study_path)},indent=2).encode('utf-8'))
        except BaseException:installation.rollback(receipt['receipt']);raise
        owned_pid=None;owned_since=None;terminal_at=None;last_progress=None
        def tick(data):
            nonlocal reason,owned_pid,owned_since,terminal_at,last_progress,probe_stop_requested
            now=time.monotonic();pid=data.get('pid') if data.get('state')=='running' else None
            if pid!=owned_pid:owned_pid=pid;owned_since=now if pid else None
            text=logfile.read_text(errors='replace') if logfile.exists() and logfile.stat().st_mtime>=started else ''
            if data.get('invalid_reason'):reason=data['invalid_reason']
            elif 'FAP_CARRY_UNSUPPORTED|'+case+'|' in text:reason='unsupported_initial_floor'
            elif 'FAP_CARRY_ERROR|'+case+'|' in text:reason='probe_error'
            elif 'FAP_CARRY_END|'+case in text and ('FAP_CARRY|'+case+'|' in text or 'FAP_CARRY_STATUS|'+case+'|begin attempt' in text):reason='study_ended'
            elif owned_since is not None and now-owned_since>=240:reason='owned_game_watchdog'
            retry=manual_retry and reason=='unsupported_initial_floor'
            if reason and terminal_at is None:
                terminal_at=now
                if retry:emit('Automatic support failed. The game stays open for two minutes for manual E activation. This mixed run cannot certify carrying.')
            if terminal_at is not None and now-terminal_at>=(120 if retry else 3):probe_stop_requested=True;stop.set()
            progress={'pid':pid,'state':data.get('state'),'terminal_reason':reason,'stop_requested':stop.is_set(),'manual_retry_available':retry and not stop.is_set()}
            if progress!=last_progress:write(output/'progress.json',json.dumps(progress,indent=2).encode('utf-8'));last_progress=progress
        try:
            session=test_session.run(study['cell'],[Path(study['plugin']).name],stop=stop,on_tick=tick,emit=emit,**launch)
            write(output/'session.json',json.dumps(session,indent=2).encode('utf-8'))
        except BaseException as error:
            problem=str(error)
            raise
        finally:
            fresh=logfile.exists() and logfile.stat().st_mtime>=started
            if fresh:shutil.copy2(logfile,output/'Papyrus.log')
            if physics_fix:
                for name in ('f4se.log','HighFPSPhysicsFix.log'):
                    path=test_session.documents()/'My Games/Fallout4/F4SE'/name
                    if path.is_file() and path.stat().st_mtime>=started:shutil.copy2(path,output/name)
            cleanup={'profile_retained':test_session.LOCK.exists(),'game_running':bool(test_session.running_games()),'receipt':receipt['receipt']}
            try:
                if fresh:
                    try:
                        if session and session.get('invalid_reason'):raise ValueError(session['invalid_reason'])
                        analysis=analyze_study(output/'Papyrus.log',study_path,case)
                    except ValueError as error:analysis={'status':'inconclusive','reason':str(error),'candidate_consistent_motion':False,'reliable_passenger_transport_verified':False}
                    write(output/'analysis.json',json.dumps(analysis,indent=2).encode('utf-8'))
            finally:
                # Leave both profile and assets recoverable if an unrelated game is still live.
                if not cleanup['profile_retained'] and not cleanup['game_running']:
                    reverted=installation.rollback(receipt['receipt']);cleanup['assets_reverted']=reverted['state']=='rolled-back'
                else:cleanup['assets_reverted']=False
                write(output/'cleanup.json',json.dumps(cleanup,indent=2).encode('utf-8'))
                result={'study':str(study_path),'case':case,'output':str(output),'terminal_reason':reason,
                    'planned_harness_stop':probe_stop_requested,'error':problem,'cleanup':cleanup,'runtime_verified':False,'no_movement_input_attested':False,
                    'requested_runtime':'f4se_physics_fix_only' if physics_fix else 'vanilla','manual_retry':manual_retry}
                write(output/'result.json',json.dumps(result,indent=2).encode('utf-8'))
        return result

def cli(argv=None):
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='command',required=True)
    a=s.add_parser('build');a.add_argument('output')
    a=s.add_parser('stage');a.add_argument('project');a.add_argument('source_plugin');a.add_argument('--cell',default='FAPtraintest');a.add_argument('--identifier',default='CarryStudy');a.add_argument('--center',nargs=3,type=float,default=DEFAULT_CENTER);a.add_argument('--auto-case',choices=['baked','reference']);a.add_argument('--startup-quest',action='store_true');a.add_argument('--reference-model');a.add_argument('--reference-stand-height',type=float);a.add_argument('--preserve-reference-motion',action='store_true');a.add_argument('--external-asset',action='append',default=[])
    a.add_argument('--reference-spawn-height',type=float)
    a=s.add_parser('analyze');a.add_argument('log');a.add_argument('project');a.add_argument('case');a.add_argument('--center',nargs=3,type=float,default=[0,0,0]);a.add_argument('--no-movement-input',action='store_true');a.add_argument('--study')
    a=s.add_parser('playtest');a.add_argument('study');a.add_argument('--output')
    a.add_argument('--manual-retry',action='store_true',help='Leave the game open for two minutes after unsupported automatic entry, allowing manual E activation')
    runtime=a.add_mutually_exclusive_group()
    runtime.add_argument('--physics-fix',dest='physics_fix',action='store_true',help='Require installed F4SE with only HighFPSPhysicsFix; automatically used when available')
    runtime.add_argument('--vanilla',dest='physics_fix',action='store_false',help='Bypass F4SE for a deliberate vanilla baseline; loading acceleration is unavailable')
    a.set_defaults(physics_fix=None)
    args=p.parse_args(argv)
    if args.command=='build':return build(args.output)
    if args.command=='playtest':return playtest(args.study,args.output,physics_fix=args.physics_fix,manual_retry=args.manual_retry)
    if args.command=='stage':return stage(args.project,args.source_plugin,args.cell,args.identifier,args.center,auto_case=args.auto_case,startup_quest=args.startup_quest,reference_model=args.reference_model,reference_stand_height=args.reference_stand_height,preserve_reference_motion=args.preserve_reference_motion,external_assets=args.external_asset,reference_spawn_height=args.reference_spawn_height)
    if args.study:return analyze_study(args.log,args.study,args.case,args.no_movement_input)
    from passenger_probe import analyze_ride
    return analyze_ride(args.log,args.project,args.case,args.center,args.no_movement_input)
if __name__=='__main__':print(json.dumps(cli(),indent=2))
