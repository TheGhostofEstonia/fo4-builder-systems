"""Three-cell/two-segment exterior handoff experiment, staged only.

This experiment moves two static-model references using a shared game-time clock.
It measures reference placement/loading, not visibility of animated NIF nodes or passenger carrying.
"""
from pathlib import Path
import argparse,copy,importlib.util,json,math,re,shutil,struct,sys
from game_test.plugin_records import Record,records,packed,group,sub,zstr,replace_subs
from installation import write,digest

CELL_UNITS=4096
UNITS=70.0


def experiment(speed_m_s=5.0):
    if type(speed_m_s) not in (int,float) or not math.isfinite(speed_m_s) or not 0<speed_m_s<=30:raise ValueError('Speed must be 0-30 m/s')
    start,end,join=512.0,11776.0,6144.0;speed=speed_m_s*UNITS;duration=(end-start)/speed
    return {'cells':[[0,0],[1,0],[2,0]],'start_units':[start,2048.0,128.0],'end_units':[end,2048.0,128.0],
            'join_x_units':join,'speed_units_s':speed,'duration_s':duration,'reset_hold_s':5.0,
            'cycle_s':duration+5.0,'segments':[{'index':0,'owner_cell':[0,0],'from_x':start,'to_x':join},
                                           {'index':1,'owner_cell':[1,0],'from_x':join,'to_x':end}]}


def pose(seconds,speed_m_s=5.0):
    if type(seconds) not in (int,float) or not math.isfinite(seconds):raise ValueError('Time must be finite')
    e=experiment(speed_m_s);phase=seconds%e['cycle_s'];x=e['start_units'][0]+min(phase,e['duration_s'])*e['speed_units_s']
    return {'phase_s':phase,'x':x,'y':2048.0,'z':128.0,'segment':0 if x<e['join_x_units'] else 1,'moving':phase<e['duration_s']}


def handoff_error(speed_m_s,clock_skew_s):
    if not all(type(v) in (int,float) and math.isfinite(v) for v in (speed_m_s,clock_skew_s)) or speed_m_s<0:raise ValueError('Speed/skew must be finite')
    return {'clock_skew_s':clock_skew_s,'gap_m':abs(speed_m_s*clock_skew_s),'gap_units':abs(speed_m_s*UNITS*clock_skew_s)}


def terrain_profile(points_m,sample_height_m,clearance_m=0.0,threshold_m=.5):
    """Sample an existing heightmap/world exporter in metres; classify geometric cut/fill/bridge needs."""
    if not math.isfinite(clearance_m) or not math.isfinite(threshold_m) or threshold_m<=0:raise ValueError('Invalid terrain thresholds')
    result=[]
    for i,p in enumerate(points_m):
        if len(p)!=3 or not all(type(v) in (int,float) and math.isfinite(v) for v in p):raise ValueError('Points need finite XYZ metres')
        ground=float(sample_height_m(p[0],p[1]))
        if not math.isfinite(ground):raise ValueError('Terrain sampler returned a non-finite height')
        gap=p[2]-ground-clearance_m
        result.append({'point':i,'ground_m':ground,'rail_m':p[2],'gap_m':gap,'work':'cutting' if gap<-threshold_m else 'support_or_embankment' if gap>threshold_m else 'at_grade'})
    return result


def conform(points_m,sample_height_m,rail_offset_m=0):
    if not math.isfinite(rail_offset_m):raise ValueError('Rail offset must be finite')
    result=[]
    for point in points_m:
        if len(point)!=3 or not all(type(v) in (int,float) and math.isfinite(v) for v in point):raise ValueError('Points need finite XYZ metres')
        z=float(sample_height_m(point[0],point[1]))+rail_offset_m
        if not math.isfinite(z):raise ValueError('Terrain sampler returned a non-finite height')
        result.append([float(point[0]),float(point[1]),z])
    return result


def controller_source(identifier,speed_m_s=5.0,height_units=128.0):
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,39}',identifier):raise ValueError('Invalid experiment identifier')
    if type(height_units) not in (int,float) or not math.isfinite(height_units):raise ValueError('Finite model height required')
    e=experiment(speed_m_s)
    return f"""Scriptname FAPExterior_{identifier} extends ObjectReference
{{Experimental static-reference exterior handoff. Does not establish baked-NIF streaming or passenger support.}}
GlobalVariable Property EpochDays Auto Const
Int Property SegmentIndex Auto Const
Float Property CycleSeconds = {e['cycle_s']:.6f} AutoReadOnly
Float Property TravelSeconds = {e['duration_s']:.6f} AutoReadOnly
Float Property SpeedUnits = {e['speed_units_s']:.6f} AutoReadOnly
Bool visible = false
Bool active = false
Event OnLoad()
    visible = !IsDisabled()
    active = true
    StartTimer(0.1, 1)
EndEvent
Event OnCellAttach()
    visible = !IsDisabled()
    active = true
    StartTimer(0.1, 1)
EndEvent
Event OnCellDetach()
    active = false
    CancelTimer(1)
    StopTranslation()
    Debug.Trace("FAP_EXTERIOR_STATE|{identifier}|" + SegmentIndex + "|detached|" + Utility.GetCurrentRealTime())
EndEvent
Float Function Scale()
    GlobalVariable value = Game.GetFormFromFile(0x3A, "Fallout4.esm") as GlobalVariable
    If value && value.GetValue() > 0.0
        Return value.GetValue()
    EndIf
    Return 20.0
EndFunction
Event OnTimer(Int timerID)
    If timerID != 1 || !active || EpochDays == None
        Return
    EndIf
    Float now = Utility.GetCurrentGameTime()
    If EpochDays.GetValue() <= 0.0
        If SegmentIndex == 0
            EpochDays.SetValue(now)
        Else
            StartTimer(0.1, 1)
            Return
        EndIf
    EndIf
    Float elapsed = (now - EpochDays.GetValue()) * 86400.0 / Scale()
    Float phase = elapsed - Math.Floor(elapsed / CycleSeconds) * CycleSeconds
    Float plannedX = {e['start_units'][0]:.6f} + Math.Min(phase, TravelSeconds) * SpeedUnits
    Bool shouldShow = phase < TravelSeconds && ((SegmentIndex == 0 && plannedX < {e['join_x_units']:.6f}) || (SegmentIndex == 1 && plannedX >= {e['join_x_units']:.6f}))
    If shouldShow
        If !visible
            StopTranslation()
            SetPosition(plannedX, 2048.0, {height_units:.6f})
            EnableNoWait()
            visible = true
            Debug.Trace("FAP_EXTERIOR_STATE|{identifier}|" + SegmentIndex + "|enabled|" + Utility.GetCurrentRealTime())
        EndIf
        Float nextX = Math.Min(plannedX + SpeedUnits * 0.2, {e['join_x_units']:.6f})
        If SegmentIndex == 1
            nextX = Math.Min(plannedX + SpeedUnits * 0.2, {e['end_units'][0]:.6f})
        EndIf
        TranslateTo(nextX, 2048.0, {height_units:.6f}, 0.0, 0.0, 270.0, SpeedUnits)
        Debug.Trace("FAP_EXTERIOR|{identifier}|" + SegmentIndex + "|" + Utility.GetCurrentRealTime() + "|" + phase + "|" + GetPositionX() + "|" + GetPositionY() + "|" + GetPositionZ() + "|" + plannedX + "|" + Is3DLoaded())
    ElseIf visible
        StopTranslation()
        DisableNoWait()
        visible = false
        Debug.Trace("FAP_EXTERIOR_STATE|{identifier}|" + SegmentIndex + "|disabled|" + Utility.GetCurrentRealTime())
    EndIf
    StartTimer(0.1, 1)
EndEvent
"""


def analyze(log,identifier,speed_m_s=5.0):
    rows=[];states=[]
    for line in Path(log).read_text(encoding='utf-8',errors='replace').splitlines():
        if 'FAP_EXTERIOR|' in line:
            p=line.split('FAP_EXTERIOR|',1)[1].strip().split('|')
            if len(p)!=9 or p[0]!=identifier:continue
            try:segment=int(p[1]);real,phase,x,y,z,expected=map(float,p[2:8])
            except ValueError:raise ValueError('Malformed exterior probe sample') from None
            if segment not in (0,1) or not all(math.isfinite(v) for v in (real,phase,x,y,z,expected)):raise ValueError('Invalid exterior probe sample')
            rows.append(dict(segment=segment,real_s=real,phase_s=phase,x=x,y=y,z=z,expected_x=expected,loaded=p[8].lower()=='true',residual_units=x-expected))
        if 'FAP_EXTERIOR_STATE|' in line:
            p=line.split('FAP_EXTERIOR_STATE|',1)[1].strip().split('|')
            if len(p)==4 and p[0]==identifier:states.append(p[1:])
    e=experiment(speed_m_s);join_phase=(e['join_x_units']-e['start_units'][0])/e['speed_units_s'];before=[r for r in rows if r['segment']==0 and 0<=join_phase-r['phase_s']<=1]
    after=[r for r in rows if r['segment']==1 and 0<=r['phase_s']-join_phase<=1];join_error=None
    if before and after:
        a=min(before,key=lambda r:abs(r['phase_s']-join_phase));b=min(after,key=lambda r:abs(r['phase_s']-join_phase));join_error=abs(a['residual_units']-b['residual_units'])
    return {'samples':len(rows),'segments_observed':sorted({r['segment'] for r in rows}),'maximum_reference_error_units':max((abs(r['residual_units']) for r in rows),default=None),
            'join_residual_difference_units':join_error,'unloaded_samples':sum(not r['loaded'] for r in rows),'states':states[-50:],
            'reference_motion_measured':len(rows)>=3 and {r['segment'] for r in rows}=={0,1},'rendered_nif_streaming_verified':False,'passenger_carrying_verified':False,
            'scope':'Reference positions and Is3DLoaded traces only. Observe the join visually; missing/hidden geometry is not disproved by these numbers.'}


def _worldspace():
    directory=Path(__file__).resolve().parent.parent/'CKWorldTools';spec=importlib.util.spec_from_file_location('_fap_exterior_worldspace',directory/'worldspace.py')
    module=importlib.util.module_from_spec(spec);sys.path.insert(0,str(directory))
    try:spec.loader.exec_module(module)
    finally:sys.path.remove(str(directory))
    return module


def _pack_grouped(rows):
    root={'entries':[],'groups':{}}
    for record in rows:
        node=root
        for label,kind in record.groups:
            key=(label,kind)
            if key not in node['groups']:
                child={'entries':[],'groups':{},'key':key};node['groups'][key]=child;node['entries'].append(child)
            node=node['groups'][key]
        node['entries'].append(record)
    def emit(node):
        entries=node['entries']
        if node.get('key',(None,None))[1]==1:
            persistent=next((r for r in entries if isinstance(r,Record) and r.signature==b'CELL' and r.flags&0x400),None)
            if persistent:
                label=struct.pack('<I',persistent.form_id).hex()
                entries=sorted(entries,key=lambda r:0 if r is persistent else 1 if isinstance(r,dict) and r['key']==(label,6) else 2)
        raw=b''.join(packed(r) if isinstance(r,Record) else group(bytes.fromhex(r['key'][0]),r['key'][1],emit(r)) for r in entries)
        return raw
    return emit(root)


def stage(model,output,identifier='FAPExteriorLine',speed_m_s=5.0,external_assets=(),game=None):
    """Stage exactly three native LAND cells and two persistent, shared-clock model references. No install/launch."""
    from pipeline import game_directory
    import asset_package,train_runtime
    from production_authoring import compile_script
    from driven_project import mesh_bounds
    game=Path(game or game_directory()).resolve();output=Path(output).resolve();model=Path(model).resolve();e=experiment(speed_m_s)
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,39}',identifier):raise ValueError('Invalid experiment identifier')
    if output.is_relative_to((game/'Data').resolve()) or output.exists():raise ValueError('Choose a new staging directory outside Data')
    if not model.is_file() or model.suffix.lower()!='.nif' or not model.read_bytes()[:64].startswith((b'Gamebryo File Format',b'NetImmerse File Format')):raise ValueError('A static car NIF near its local origin is required')
    bounds=mesh_bounds(model);height=-bounds[2]
    e['start_units'][2]=e['end_units'][2]=height
    model_hash=digest(model);output.mkdir(parents=True);config=output/'world-project.json'
    write(config,json.dumps({'id':identifier,'name':identifier+' exterior handoff experiment','terrain_mode':'heightmap','units_per_meter':70,'landscape':{'cells':[3,1],'start_cell':[0,0],'height_range_m':[0,0]}},indent=2).encode())
    ws=_worldspace();ws.GAME=game;ws.ROOT=output/'terrain-work';terrain=ws.create(config);rows=list(records(terrain['plugin']));header=rows[0]
    world=next(r for r in rows if r.signature==b'WRLD');persistent=next(r for r in rows if r.signature==b'CELL' and r.flags&0x400)
    cursor=max(r.form_id&0xffffff for r in rows if r.form_id>>24==1)+1
    def new():
        nonlocal cursor
        value=0x01000000|cursor;cursor+=1;return value
    global_id=new();bases=[new(),new()];refs=[new(),new()];script='FAPExterior_'+identifier
    global_record=Record(b'GLOB',global_id,0,sub('EDID',zstr(identifier+'EpochDays'))+sub('FNAM',b'f')+sub('FLTV',struct.pack('<f',0)),world.tail,((b'GLOB'.hex(),0),))
    rows.append(global_record);model_path='FAPExterior\\'+identifier+'\\Car.nif'
    for i in range(2):
        vmad=train_runtime.vmad([(script,[('EpochDays','object',global_id),('SegmentIndex','int',i)])])
        rows.append(Record(b'ACTI',bases[i],0,sub('EDID',zstr(identifier+'Segment'+str(i)))+sub('VMAD',vmad)+sub('OBND',struct.pack('<6h',*bounds))+sub('FULL',zstr('Exterior test segment '+str(i+1)))+sub('MODL',zstr(model_path))+sub('FNAM',bytes(2)),world.tail,((b'ACTI'.hex(),0),)))
        x=e['segments'][i]['from_x'];groups=persistent.groups+((struct.pack('<I',persistent.form_id).hex(),6),(struct.pack('<I',persistent.form_id).hex(),8))
        rows.append(Record(b'REFR',refs[i],0x400,sub('EDID',zstr(identifier+'Segment'+str(i)+'Ref'))+sub('NAME',struct.pack('<I',bases[i]))+sub('DATA',struct.pack('<6f',x,2048,height,0,0,math.pi*1.5)),world.tail,groups))
    header.payload=replace_subs(header,{b'HEDR':struct.pack('<fII',1,len(rows)-1,cursor)})
    data=output/'Data';data.mkdir();plugin=data/(identifier+'.esp');write(plugin,_pack_grouped(rows));ws.validate_world_cells(records(plugin))
    path=data/'Meshes/FAPExterior'/identifier/'Car.nif';path.parent.mkdir(parents=True);shutil.copy2(model,path)
    source=data/'Scripts/Source/User'/(script+'.psc');source.parent.mkdir(parents=True);write(source,controller_source(identifier,speed_m_s,height).encode())
    compiled_folder=data/'Scripts';compile_script(source,compiled_folder)
    if digest(model)!=model_hash:raise ValueError('Static car input changed during staging')
    files=[str(p.relative_to(data)).replace('\\','/') for p in data.rglob('*') if p.is_file() and p.suffix.lower() in ('.esp','.nif','.psc','.pex')]
    spec=output/'spec.json';write(spec,json.dumps({'data_root':'Data','files':files,'external_dependencies':['Fallout4.esm',*external_assets]},indent=2).encode());package=asset_package.stage(spec,output/'package')
    report={'plugin':str(plugin),'package':package['report'],'terrain_stage':terrain['plan'],'experiment':e,'script':str(source),'model_obnd_units':bounds,'model_height_units':height,
            'console':['cow '+identifier+' 0 0','player.setpos x 512','player.setpos y 1700','player.setpos z 300'],
            'gameplay_verified':False,'rendered_nif_streaming_verified':False,'passenger_carrying_verified':False,
            'warnings':['Experimental reference-driven handoff, not baked-NIF segmentation. Inspect model origin/bounds and geometry at the join.',
                        'A shared game-time clock cannot atomically change two references in one rendered frame; measure the overlap/gap.',
                        'Three cells can all remain loaded at the default uGridsToLoad. This experiment cannot establish long-distance streaming limits.',
                        'No distant LOD generated; CK object LOD and a visual game run remain required.']}
    write(output/'exterior-report.json',(json.dumps(report,indent=2)+'\n').encode());return report


def cli(argv=None):
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='command',required=True)
    a=s.add_parser('stage');a.add_argument('model');a.add_argument('output');a.add_argument('--identifier',default='FAPExteriorLine');a.add_argument('--speed',type=float,default=5);a.add_argument('--external-asset',action='append',default=[])
    a=s.add_parser('analyze');a.add_argument('log');a.add_argument('identifier');a.add_argument('--speed',type=float,default=5)
    a=s.add_parser('plan');a.add_argument('--speed',type=float,default=5)
    a=p.parse_args(argv)
    if a.command=='plan':return experiment(a.speed)
    if a.command=='analyze':return analyze(a.log,a.identifier,a.speed)
    return stage(a.model,a.output,a.identifier,a.speed,a.external_asset)
if __name__=='__main__':print(json.dumps(cli(),indent=2))
