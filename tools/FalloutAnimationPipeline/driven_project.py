"""Stage an unoccupied driven-train experiment with real marker/control bindings and an audited package."""
import argparse,json,math,re,shutil,struct
from pathlib import Path
from installation import write,digest
from game_test.plugin_records import Record,records,packed,sub,zstr,group
from pipeline import ROOT,game_directory
from object_route import Route
from object_project import project_config,ground_layout
from train_runtime import vmad,USED_AS_PLATFORM
import train_driving

DEFAULT_CENTER=(12000.0,-20000.0,0.0)

def mesh_bounds(path):
    import sys
    vendor=ROOT.parent/'BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'
    if str(vendor) not in sys.path:sys.path.insert(0,str(vendor))
    from pyn.pynifly import NifFile
    nif=NifFile(str(path))
    try:
        if nif.game!='FO4':raise ValueError('The vehicle mesh must be a Fallout 4 NIF')
        points=[]
        for shape in nif.shapes:
            for vertex in shape.verts:
                point=list(vertex);node=shape
                # Geometry-block global_transform can omit its parent nodes in
                # PyNifly. Compose local transforms through the complete chain.
                while node:
                    transform=node.transform
                    point=[float(transform.translation[i])+float(transform.scale)*sum(float(transform.rotation[i][j])*point[j] for j in range(3)) for i in range(3)]
                    node=node.parent
                points.append(point)
        if not points:raise ValueError('Vehicle mesh has no readable geometry')
        bounds=[math.floor(min(p[i] for p in points))-1 for i in range(3)]+[math.ceil(max(p[i] for p in points))+1 for i in range(3)]
        if any(not -32768<=v<=32767 for v in bounds):raise ValueError('Mesh bounds exceed record int16 limits')
        return bounds
    finally:nif.close()

def stage(project,source_plugin,output,cell='FAPtraintest',identifier='DrivenDemo',center=DEFAULT_CENTER,
          experimental=False,carrying_report=None,game=None,model=None,control_model=None,startup_quest=False,boarding_binding=None):
    import asset_package
    if boarding_binding is not None:
        raise ValueError('Boarding staging is gated: no measured moving-seat pass exists. No passenger will be bound to an unverified vehicle.')
    game=Path(game or game_directory()).resolve();project=Path(project).resolve();config=project_config(project);output=Path(output).resolve()
    if output.is_relative_to((game/'Data').resolve()):raise ValueError('Stage driven experiments outside game Data')
    if output.exists():raise ValueError('Choose a new driver staging directory; prior experiments are preserved')
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}',identifier):raise ValueError('Use a short identifier')
    if len(center)!=3 or not all(type(v) in (int,float) and math.isfinite(v) for v in center):raise ValueError('Finite XYZ center required')
    source_plugin=Path(source_plugin).resolve()
    if source_plugin.parent!=(game/'Data').resolve():raise ValueError('Source plugin must be installed in Data')
    model=Path(model or ROOT.parent/'FAPTrainDemo/assets/TrainCar.nif').resolve()
    control_model=Path(control_model or ROOT.parent/'FAPTrainDemo/assets/RestartControl.nif').resolve()
    if not experimental:
        report=json.loads(Path(carrying_report).read_text(encoding='utf-8')) if carrying_report else None
        train_driving.require_carrying(report)
        if report.get('platform_model_sha256')!=digest(model):raise ValueError('Carrying pass must identify this exact vehicle NIF; use experimental mode for an unoccupied test')
    marks=train_driving.markers(config,(config.get('driving') or {}).get('marker_spacing_m',2))
    model_raw=model.read_bytes()
    required=('DoorOpen','DoorClose','WheelsStop','WheelsSlow','WheelsMedium','WheelsFast')
    missing=[v for v in required if v.encode() not in model_raw]
    if missing:raise ValueError('Driven NIF lacks required sequences: '+', '.join(missing))
    body_bounds=mesh_bounds(model);button_bounds=mesh_bounds(control_model)
    items=list(records(source_plugin,{b'TES4',b'CELL'}));header=items[0]
    if header.flags&(0x80|0x200):raise ValueError('Choose a regular nonlocalized source plugin')
    cell_record=next((r for r in items if r.signature==b'CELL' and r.editor_id==cell),None)
    if cell_record is None or not dict(cell_record.subs()).get(b'DATA',b'\0')[0]&1:raise ValueError('Choose an interior cell defined by the source plugin')
    masters=[v.rstrip(b'\0').decode() for k,v in header.subs() if k==b'MAST']+[source_plugin.name]
    if len(masters)>253 or 'fallout4.esm' not in [m.lower() for m in masters]:raise ValueError('Source must master Fallout4.esm and fit master limits')
    own=len(masters)<<24;fo4=[m.lower() for m in masters].index('fallout4.esm')<<24;counter=0x800
    def new():
        nonlocal counter
        value=own|counter;counter+=1;return value
    car_base,car_ref=new(),new();control_bases=[new() for _ in range(4)];control_refs=[new() for _ in range(4)];marker_refs=[new() for _ in marks]
    route=Route(config);ground=ground_layout({**config,'ground':True},route,{})
    ground_refs=[new() for _ in ground['tiles']];quest_id=new() if startup_quest else None
    output.mkdir(parents=True);data=output/'Data';scripts=data/'Scripts';sources=scripts/'Source/User';sources.mkdir(parents=True)
    meshes=data/'Meshes/FAPDriven'/identifier;meshes.mkdir(parents=True);shutil.copy2(model,meshes/'Train.nif');shutil.copy2(control_model,meshes/'Control.nif')
    build=train_driving.build(project,output/'compiled',identifier,carrying_report,experimental)
    for path in build['scripts']:
        p=Path(path);shutil.copy2(p,(sources if p.suffix.lower()=='.psc' else scripts)/p.name)
    def record(sig,fid,fields,flags=0):return Record(sig.encode(),fid,flags,b''.join(sub(k,v) for k,v in fields),cell_record.tail)
    def ref(fid,name,base,position,angle=0,flags=0x400,scale=None):
        fields=[('EDID',zstr(name)),('NAME',struct.pack('<I',base))]
        if scale is not None:fields.append(('XSCL',struct.pack('<f',scale)))
        fields.append(('DATA',struct.pack('<6f',*position,0,0,angle)))
        return record('REFR',fid,fields,flags)
    def world(point):return [float(c)+float(v) for c,v in zip(center,point)]
    properties=[(k,'float',float(v)) for k,v in zip(('OriginX','OriginY','OriginZ'),center)]
    properties += [('ParkedSequence','string','FAPObjectParked' if b'FAPObjectParked' in model_raw else ''),('RouteMarkers','object[]',marker_refs)]
    properties += [(k,'object',v) for k,v in zip(('ThrottleControlBase','CoastControlBase','BrakeControlBase','StopControlBase'),control_bases)]
    actis=[record('ACTI',car_base,[('EDID',zstr(identifier+'CarBase')),('FULL',zstr('Driven train: '+identifier)),('VMAD',vmad([(build['driver_script'],properties)])),
        ('OBND',struct.pack('<6h',*body_bounds)),('MODL',zstr('FAPDriven\\'+identifier+'\\Train.nif')),('FNAM',b'\0\0')],flags=USED_AS_PLATFORM)]
    persistent=[ref(car_ref,identifier+'CarRef',car_base,world((0,0,0)))]
    controls=[]
    for i,(label,base,fid) in enumerate(zip(('Power','Coast','Brake','NextStop'),control_bases,control_refs)):
        actis.append(record('ACTI',base,[('EDID',zstr(identifier+label+'Base')),('FULL',zstr('Train: '+label)),('VMAD',vmad([(build['lever_script'],[('Vehicle','object',car_ref),('Command','int',i+1)])])),
            ('OBND',struct.pack('<6h',*button_bounds)),('MODL',zstr('FAPDriven\\'+identifier+'\\Control.nif')),('FNAM',b'\0\0')]))
        position=world((-210,(i-1.5)*140,ground['top_units']-button_bounds[2]))
        persistent.append(ref(fid,identifier+label+'Ref',base,position))
        controls.append({'command':label,'reference':f'{fid:08X}','position':position})
    marker_info=[];units=float(config.get('units_per_meter',70))
    for marker,fid in zip(marks,marker_refs):
        position=world([v*units for v in marker['point_m']]);name=f"{identifier}RouteMarker{len(marker_info):03d}"
        persistent.append(ref(fid,name,fo4|0x34,position,math.radians(marker['yaw_deg'])))
        marker_info.append({'reference':f'{fid:08X}','position':position,'at_m':marker['at_m'],'station':marker['station']})
    temporary=[]
    for i,(fid,position) in enumerate(zip(ground_refs,ground['tiles'])):
        temporary.append(ref(fid,f'{identifier}Floor{i:03d}',fo4|0x12DC30,world(position),flags=0,scale=ground['scale']))
    quest=None;startup=None
    if startup_quest:
        from experiment_startup import build as start
        quest,startup=start(identifier,quest_id,car_ref,output/'startup',cell_record.tail,activate=False,offset=(-320,-300,100))
        shutil.copy2(startup['psc'],sources/Path(startup['psc']).name);shutil.copy2(startup['pex'],scripts/Path(startup['pex']).name)
    label=struct.pack('<I',cell_record.form_id);children=group(label,6,group(label,8,b''.join(map(packed,persistent)))+group(label,9,b''.join(map(packed,temporary))))
    cells=group(b'CELL',0,group(struct.pack('<I',(cell_record.form_id&0xffffff)%10),2,group(struct.pack('<I',(cell_record.form_id&0xffffff)//10%10),3,packed(cell_record)+children)))
    count=len(actis)+len(persistent)+len(temporary)+1+(1 if quest else 0)
    fields=[('HEDR',struct.pack('<fII',1,count,counter)),('CNAM',zstr('Fallout driven train experiment'))]
    for master in masters:fields.extend([('MAST',zstr(master)),('DATA',b'\0'*8)])
    plugin=data/('FAPDriven_'+identifier+'.esp')
    write(plugin,packed(record('TES4',0,fields))+group(b'ACTI',0,b''.join(map(packed,actis)))+(group(b'QUST',0,packed(quest)) if quest else b'')+cells)
    spec=output/'package-spec.json';write(spec,json.dumps({'data_root':'Data','files':[str(p.relative_to(data)) for p in data.rglob('*') if p.is_file()],'external_dependencies':masters},indent=2).encode())
    package=asset_package.stage(spec,output/'package')
    result={'version':1,'project':str(project),'project_sha256':digest(project),'source_plugin':str(source_plugin),'source_sha256':digest(source_plugin),'cell':cell,'plugin':str(plugin),'package':package['report'],
        'model_sha256':digest(model),'driver':build['driver_script'],'lever':build['lever_script'],'car_reference':f'{car_ref:08X}','markers':marker_info,'controls':controls,
        'experimental':bool(experimental),'unoccupied_test_only':bool(experimental),'runtime_verified':False,'boarding_bound':False,'startup_quest':startup is not None,
        'stand':world((-320,-300,100)),'instructions':['Install through asset_package; launch through test_session with this plugin and its masters.',
            'Experimental package is an unoccupied train test. Stand beside the four controls, not inside the car.',
            'Power raises power one notch up to three; Coast selects zero; Brake selects -1; NextStop requests the next station.',
            'Marker references are bound to RouteMarkers. The script uses their positions and the compiled route arc coordinates.',
            'The car stops at the route end. The wheel sequences are quantized to slow/medium/fast.',
            'With signal windows, SetScheduleEpoch(days) must be called by a synchronized timetable controller; otherwise signals fail closed.',
            'No passengers are added. A model-specific carrying and seated-transport experiment is still required.']}
    path=output/'driven-plan.json';write(path,json.dumps(result,indent=2).encode());return {**result,'report':str(path)}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('project');p.add_argument('source_plugin');p.add_argument('output');p.add_argument('--cell',default='FAPtraintest');p.add_argument('--identifier',default='DrivenDemo')
    p.add_argument('--center',nargs=3,type=float,default=DEFAULT_CENTER);p.add_argument('--experimental',action='store_true');p.add_argument('--carrying-report');p.add_argument('--startup-quest',action='store_true');a=p.parse_args()
    result=stage(a.project,a.source_plugin,a.output,a.cell,a.identifier,a.center,a.experimental,a.carrying_report,startup_quest=a.startup_quest)
    print(json.dumps({k:v for k,v in result.items() if k not in ('markers','instructions')},indent=2))
