"""Stage a multi-service rail network as one synchronized animated reference.

The plan uses the ordinary object_project.install transaction. Staging writes
only to the project output, never to Data or the user's load order.
"""
from contextlib import nullcontext
from pathlib import Path
import json,math,re,struct
from installation import digest,write
from game_test.plugin_records import Record,records,packed,group,sub,zstr
from form_ids import FormIDs
from rail_network import Network

def starter(identifier):
    return f'''Scriptname FAPNetwork_{identifier} extends ObjectReference
{{Starts the one shared NIF cycle; services, switches and signals are already synchronized in it.}}
Int attempts = 0
Event OnInit()
    Restart()
EndEvent
Event OnLoad()
    Restart()
EndEvent
Event OnCellAttach()
    Restart()
EndEvent
Function Restart()
    attempts = 0
    CancelTimer(1)
    StartTimer(0.5, 1)
EndFunction
Event OnUnload()
    CancelTimer(1)
EndEvent
Event OnCellDetach()
    CancelTimer(1)
EndEvent
Event OnTimer(Int timerID)
    If timerID != 1
        Return
    EndIf
    If Is3DLoaded()
        Bool accepted = PlayGamebryoAnimation("FAPObjectLoop", true, 0.0)
        Debug.Trace("FAP_NETWORK|{identifier}|loop|" + accepted + "|" + Utility.GetCurrentRealTime())
        If accepted
            Return
        EndIf
    EndIf
    attempts += 1
    If attempts < 40
        StartTimer(0.5, 1)
    Else
        Debug.Trace("FAP_NETWORK|{identifier}|ERROR|3D/animation unavailable")
    EndIf
EndEvent
'''

def stage(config_path,source_plugin,cell_editor_id,identifier,center=(0,0,0),*,light=False,ledger_path=None,allow_retire=False):
    from production_build import lock
    config_path=Path(config_path).resolve()
    if ledger_path is None and (light or config_path.with_suffix('.formids.json').exists()):ledger_path=config_path.with_suffix('.formids.json')
    with lock(str(ledger_path)+'.lock') if ledger_path else nullcontext():
        return _stage(config_path,source_plugin,cell_editor_id,identifier,center,light=light,ledger_path=ledger_path,allow_retire=allow_retire)

def _stage(config_path,source_plugin,cell_editor_id,identifier,center=(0,0,0),*,light=False,ledger_path=None,allow_retire=False):
    import object_project
    from train_runtime import vmad
    from production_authoring import compile_script
    if not isinstance(identifier,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,47}',identifier):raise ValueError('Invalid network identifier')
    if len(center)!=3 or any(isinstance(v,bool) or not math.isfinite(float(v)) for v in center):raise ValueError('Network centre must be finite XYZ game units')
    config_path=Path(config_path).resolve();config=object_project.project_config(config_path);output=Path(config['output'])
    if output.resolve().is_relative_to((object_project.GAME/'Data').resolve()):raise ValueError('Stage network outputs outside game Data')
    manifest=json.loads((output/'object-manifest.json').read_text(encoding='utf-8'));object_project.verify_build(config_path,manifest)
    built=manifest.get('network')
    if not isinstance(built,dict) or len(built.get('service_configs',[]))<1:raise ValueError('Build a graph service before network staging')
    # Empty settings objects enable defaults elsewhere in the pipeline.
    unsupported=[k for k in ('ground','scenery','navmesh','commuters','schedule','depot','monitor','leg_sequences','sound_events','sounds')
                 if config.get(k) is not None and config.get(k) is not False]
    if unsupported:raise ValueError('Network staging does not support these single-route features yet: '+', '.join(unsupported))
    network=Network(config['network'],config).schedule(built['front_m'],built['rear_m'])
    if (network.frames,network.fps)!=(built.get('frames'),built.get('fps')) or network.offsets!=[round(s['offset_s']*network.fps) for s in built['services']]:
        raise ValueError('Built network schedule differs from the source; rebuild')
    source_plugin=Path(source_plugin).resolve()
    if source_plugin.parent!=(object_project.GAME/'Data').resolve():raise ValueError('Choose an installed source plugin')
    source_records=list(records(source_plugin,{b'TES4',b'CELL'}));header=next(r for r in source_records if r.signature==b'TES4')
    if header.flags&(0x80|0x200):raise ValueError('Network placement needs a regular nonlocalized source plugin')
    cell=next((r for r in source_records if r.signature==b'CELL' and r.editor_id==cell_editor_id),None)
    if cell is None or not dict(cell.subs()).get(b'DATA',b'\0')[0]&1:raise ValueError('Choose an interior cell from the source plugin')
    masters=[v.rstrip(b'\0').decode() for k,v in header.subs() if k==b'MAST']+[source_plugin.name]
    if len(masters)>253 or 'fallout4.esm' not in [m.lower() for m in masters]:raise ValueError('Network source must master Fallout4.esm and have fewer than 254 masters')
    own=len(masters)<<24;fo4=[m.lower() for m in masters].index('fallout4.esm')<<24
    target=output/('FAPObj_'+identifier+'.esp')
    ledger=FormIDs(ledger_path,identifier,source_plugin.name,cell_editor_id,light,target) if ledger_path else None
    counter=iter(range(0x800,0x1000000));written=[]
    def new(suffix):
        name=identifier+suffix
        return own|(ledger.allocate(name) if ledger else next(counter))
    acti,station,moving,station_ref=(new(s) for s in ('Object','Stations','ObjectRef','StationsRef'))
    track,track_ref=(new('Track'),new('TrackRef')) if manifest.get('track_model') else (None,None)
    bindings=built.get('station_bindings') or []
    expected=[(k,i) for k,s in enumerate(network.services) for i in range(len(s['route'].stations))]
    if [(b['service'],b['station']) for b in bindings]!=expected or len({b['global_station'] for b in bindings})!=len(bindings):raise ValueError('Built network station bindings differ; rebuild')
    marker_ids=[new(f"Service{b['service']:02d}Station{b['station']:03d}Marker") for b in bindings]
    bound=max(100,math.ceil(float(manifest['extent_units'])))
    if bound>32767:raise ValueError('Network exceeds 32767-unit object bounds; split or reduce it')
    bounds=struct.pack('<6h',-bound,-bound,-bound,bound,bound,bound);script_name='FAPNetwork_'+identifier
    def record(sig,fid,fields,flags=0):
        r=Record(sig.encode(),fid,flags,b''.join(sub(k,v) for k,v in fields),cell.tail);written.append(r);return r
    def ref(fid,suffix,base,pos=(0,0,0),yaw=0,flags=0):
        return record('REFR',fid,[('EDID',zstr(identifier+suffix)),('NAME',struct.pack('<I',base)),
            ('DATA',struct.pack('<6f',*[float(c)+float(p) for c,p in zip(center,pos)],0,0,-yaw))],flags)
    actis=[record('ACTI',acti,[('EDID',zstr(identifier+'Object')),('VMAD',vmad([(script_name,[])])),('OBND',bounds),('FULL',zstr(identifier+' rail network')),
        ('MODL',zstr('FAPObjects\\'+identifier+'\\AnimatedObject.nif')),('FNAM',b'\0\0')])]
    statics=[record('STAT',station,[('EDID',zstr(identifier+'Stations')),('OBND',bounds),('MODL',zstr('FAPObjects\\'+identifier+'\\Stations.nif')),('DNAM',struct.pack('<fIff',90,0,1,1))])]
    persistent=[ref(moving,'ObjectRef',acti,flags=0x400)];temporary=[ref(station_ref,'StationsRef',station)]
    if track:
        statics.append(record('STAT',track,[('EDID',zstr(identifier+'Track')),('OBND',bounds),('MODL',zstr('FAPObjects\\'+identifier+'\\Track.nif')),('DNAM',struct.pack('<fIff',90,0,1,1))]))
        temporary.append(ref(track_ref,'TrackRef',track))
    units=float(config.get('units_per_meter',70));platforms={int(p['station']):p for p in manifest.get('platforms') or []};markers=[]
    for binding,fid in zip(bindings,marker_ids):
        k,i=binding['service'],binding['station'];route=network.services[k]['route'];p=platforms.get(binding['global_station'])
        if p:position=(*p['center_units'][:2],p['top_units']);yaw=p['yaw_rad']
        else:
            point,yaw=route.point(route.stations[i]);position=(point[0]*units+math.cos(yaw)*3*units,point[1]*units+math.sin(yaw)*3*units,(point[2]+1)*units)
        suffix=f'Service{k:02d}Station{i:03d}Marker';temporary.append(ref(fid,suffix,fo4|0x34,position,yaw))
        markers.append({'service':network.services[k]['id'],'station':i,'editor_id':identifier+suffix,'local_form_id':fid&0xffffff,'position':[float(c)+float(v) for c,v in zip(center,position)]})
    warnings=['One shared baked cycle; no route departure boards, sounds, commuters, generated floor or navmesh are staged. Game visuals and passenger carrying remain unverified.']
    if ledger:warnings+=ledger.finish([identifier+'ObjectRef'],allow_retire)
    source=output/'scripts'/(script_name+'.psc');write(source,starter(identifier).encode());compiled=compile_script(source,source.parent)
    scripts=[{'name':script_name,'psc':str(source),'pex':str(compiled),'psc_sha256':digest(source),'pex_sha256':digest(compiled)}]
    label=struct.pack('<I',cell.form_id);children=group(label,6,group(label,8,b''.join(map(packed,persistent)))+group(label,9,b''.join(map(packed,temporary))))
    cells=group(b'CELL',0,group(struct.pack('<I',(cell.form_id&0xffffff)%10),2,group(struct.pack('<I',(cell.form_id&0xffffff)//10%10),3,packed(cell)+children)))
    fields=[('HEDR',struct.pack('<fII',1,len(written)+1,ledger.next_id if ledger else max(r.form_id&0xffffff for r in written)+1)),('CNAM',zstr('Fallout Animation Studio rail network'))]
    for master in masters:fields.extend((('MAST',zstr(master)),('DATA',bytes(8))))
    if ledger:ledger.save()
    write(target,packed(Record(b'TES4',0,0x200 if light else 0,b''.join(sub(k,v) for k,v in fields),cell.tail))+group(b'ACTI',0,b''.join(map(packed,actis)))+group(b'STAT',0,b''.join(map(packed,statics)))+cells)
    plan={'plugin':str(target),'plugin_sha256':digest(target),'source_plugin':str(source_plugin),'source_sha256':digest(source_plugin),'masters':masters,
          'identifier':identifier,'cell':cell_editor_id,'center':list(center),'config_path':str(config_path),'manifest':manifest,'scripts':scripts,
          'network':{'cycle_seconds':network.frames/network.fps,'services':[s['id'] for s in network.services],'markers':markers,'controller':script_name},
          'warnings':warnings,'runtime_verified':False}
    if ledger:plan['form_ids']={'ledger':str(ledger.path),'light':bool(light),'next_id':ledger.next_id}
    write(output/'object-plan.json',json.dumps(plan,indent=2).encode());return plan
