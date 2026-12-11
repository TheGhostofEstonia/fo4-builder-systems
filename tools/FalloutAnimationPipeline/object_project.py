"""Build and optionally publish rigid animated objects without changing the cell master."""
from pathlib import Path
import json,math,re,struct
from pipeline import ROOT,load_config,run
from installation import digest,transact,enabled_lists,write
from game_test.plugin_records import Record,records,packed,group,sub,zstr
from pipeline import game_directory
GAME=game_directory()

def project_config(path):
    """Paths in a saved project always belong to that project's folder."""
    path=Path(path).resolve();config=json.loads(path.read_text(encoding='utf-8-sig'))
    for key in ('source','output'):
        config[key]=str((path.parent/Path(config[key])).resolve())
    if not Path(config['source']).is_file():raise ValueError('Object source is missing: '+config['source'])
    if Path(config['source'])==Path(config['output']):raise ValueError('Choose an output folder separate from the source')
    from object_route import Route
    if config.get('network'):
        from rail_network import Network
        Network(config['network'],config)  # Actual consist bounds are measured during export, before scheduling.
    else:Route(config)
    return config

def verify_build(config_path,manifest):
    if digest(config_path)!=manifest.get('config_sha256'):
        raise ValueError('Object project changed; rebuild before staging')
    source=project_config(config_path)['source']
    if digest(source)!=manifest.get('source_sha256'):
        raise ValueError('Object source mesh changed; rebuild before staging')
    for name,path,expected in build_assets(manifest):
        if digest(path)!=expected:raise ValueError('Object build asset changed; rebuild before staging')

def build_assets(manifest):
    """(published NIF name, built path, sha256) for every mesh a build publishes; Track.nif only when the project has a track."""
    assets=[('AnimatedObject.nif',manifest['model'],manifest['model_sha256']),('Stations.nif',manifest['station_model'],manifest['station_sha256'])]
    if manifest.get('track_model'):assets.append(('Track.nif',manifest['track_model'],manifest['track_sha256']))
    return assets

TIMETABLE_COLUMNS=('order','station','distance_m','arrive_s','depart_s','dwell_s','doors','next_leg_s')

def write_timetable(route,output):
    """Write timetable.json (with cycle_seconds) and timetable.csv (one row per stop) atomically; returns their paths."""
    import csv,io
    table=route.timetable();text=io.StringIO();writer=csv.DictWriter(text,TIMETABLE_COLUMNS,lineterminator='\n')
    writer.writeheader();writer.writerows(table['stops']);paths=(Path(output)/'timetable.json',Path(output)/'timetable.csv')
    write(paths[0],json.dumps(table,indent=2).encode());write(paths[1],text.getvalue().encode())
    return [str(p) for p in paths]

def build(config_path,emit=print):
    config_path=Path(config_path).resolve();config=project_config(config_path);output=Path(config['output'])
    config_hash=digest(config_path);source_hash=digest(config['source']);output.mkdir(parents=True,exist_ok=True)
    snapshot=output/'resolved-object-project.json'
    snapshot.write_text(json.dumps(config,indent=2))
    run([load_config()['blender'],'--background','--factory-startup','--python-exit-code','1','--python',ROOT/'blender_object_export.py','--',snapshot],output,'object-build',emit)
    if digest(config_path)!=config_hash or digest(config['source'])!=source_hash:
        raise ValueError('Object source/project changed during export; rebuild before staging')
    manifest=json.loads((output/'object-manifest.json').read_text());manifest.update(config_sha256=config_hash,source_sha256=source_hash,model_sha256=digest(manifest['model']),station_sha256=digest(manifest['station_model']))
    if manifest.get('track_model'):manifest['track_sha256']=digest(manifest['track_model'])
    from object_route import Route
    manifest['timetable'],manifest['timetable_csv']=write_timetable(__import__('rail_network').route_for_config(config,manifest),output)
    # Operations report and diagrams read the finished manifest; their findings are advice, never a build failure.
    import train_operations
    if manifest.get('network'):
        from rail_network import write_reports
        manifest['operations']={k:str(v) for k,v in write_reports(config,manifest,output).items()}
    else:manifest['operations']={k:str(v) for k,v in train_operations.write_reports(config,manifest,output).items()}
    (output/'object-manifest.json').write_text(json.dumps(manifest,indent=2))
    for finding in json.loads((output/'operations-report.json').read_text()).get('findings',[]):
        if finding.get('severity') in ('error','warning'):emit(f"Operations {finding['severity']}: {finding['message']}")
    emit(f"Built {len(manifest.get('motion_nodes',[1]))} motion node(s), {manifest['duration']:.1f} s cycle. Route report: {manifest.get('route_report')}")
    for warning in manifest.get('route_warnings',[]):emit('Route review: '+warning)
    if manifest.get('moving_collision'):emit('Experimental moving collision on: '+', '.join(c['node'] for c in manifest['moving_collision']))
    return manifest

# Optional floor under the route (`ground`: true or {"margin_m": 10}): vanilla AirportFloor01 (Fallout4.esm), a flat 512x512-unit
# plane at its origin (OBND -256,-256,0 .. 256,256,0), scaled up to the Creation Kit's 10x so tiles abut in a grid.
GROUND_BASE=0x12DC30;GROUND_EDID='AirportFloor01';GROUND_TILE_UNITS=512;GROUND_MAX_SCALE=10.0;GROUND_MAX_TILES=196;GROUND_MARGIN_M=10.0;GROUND_GAP_UNITS=1.0

def ground_layout(config,route,manifest):
    """None without `ground`, else {'tiles': [(x, y, z)] NIF-local units, 'scale', 'size_units', 'top_units', 'margin_m', 'grid'}.
    Covers the plan-view box of the route (depot path and manifest platforms included) plus margin_m with the fewest tiles at
    up to GROUND_MAX_SCALE, then shrinks the scale so that grid just covers it. The floor top sits GROUND_GAP_UNITS below the
    sleeper bottoms (rail top minus rail and sleeper heights; without a track, below the rail-top line) at the route's lowest point."""
    raw=config.get('ground')
    if raw is None or raw is False:return None
    if raw is True:raw={}
    if not isinstance(raw,dict) or set(raw)-{'margin_m'}:raise ValueError('ground must be true or an object such as {"margin_m": 10}')
    margin=raw.get('margin_m',GROUND_MARGIN_M)
    if isinstance(margin,bool) or not isinstance(margin,(int,float)) or not math.isfinite(margin) or not 0<=margin<=500:raise ValueError('ground.margin_m must be 0-500 m')
    units=float(config.get('units_per_meter',70))
    points=[p[:2] for p in route.points] if route.points else [(route.radius*math.cos(a*math.tau/64),route.radius*math.sin(a*math.tau/64)) for a in range(64)]
    points+=[tuple(p[:2]) for p in ((config.get('depot') or {}).get('path_m') or [])]
    points=[(x*units,y*units) for x,y in points]
    for p in manifest.get('platforms') or []:
        x,y=p['center_units'][:2];reach=(float(p.get('length_m',20))/2+4)*units;points+=[(x-reach,y-reach),(x+reach,y+reach)]
    xs,ys=[p[0] for p in points],[p[1] for p in points];pad=margin*units
    width,height=max(xs)-min(xs)+2*pad,max(ys)-min(ys)+2*pad;biggest=GROUND_TILE_UNITS*GROUND_MAX_SCALE
    nx,ny=max(1,math.ceil(width/biggest-1e-9)),max(1,math.ceil(height/biggest-1e-9))
    if nx*ny>GROUND_MAX_TILES:raise ValueError(f'The ground would need {nx*ny} floor tiles (limit {GROUND_MAX_TILES}); reduce ground.margin_m or turn ground off')
    scale=max(width/(nx*GROUND_TILE_UNITS),height/(ny*GROUND_TILE_UNITS),0.1);size=GROUND_TILE_UNITS*scale
    track=manifest.get('track') or {};settings=track.get('settings') or {}
    depth=(float(settings.get('rail_height_m',0))+float(settings.get('sleeper_height_m',0)))*units if manifest.get('track_model') else 0.0
    low=min(p[2] for p in route.points)*units if route.points else 0.0
    top=low+float(track.get('rail_top_offset_units',0) or 0)-depth-GROUND_GAP_UNITS
    cx,cy=(max(xs)+min(xs))/2,(max(ys)+min(ys))/2
    tiles=[(cx+(i-(nx-1)/2)*size,cy+(j-(ny-1)/2)*size,top) for j in range(ny) for i in range(nx)]
    return {'tiles':tiles,'scale':scale,'size_units':size,'top_units':top,'margin_m':float(margin),'grid':[nx,ny]}

def stage(config_path,source_plugin,cell_editor_id,identifier,center=(0,0,0),*,light=False,ledger_path=None,allow_retire=False):
    from contextlib import nullcontext
    from production_build import lock
    config_path=Path(config_path).resolve()
    if ledger_path is None and (light or config_path.with_suffix('.formids.json').exists()):ledger_path=config_path.with_suffix('.formids.json')
    with lock(Path(str(ledger_path)+'.lock')) if ledger_path else nullcontext():
        return _stage(config_path,source_plugin,cell_editor_id,identifier,center,light=light,ledger_path=ledger_path,allow_retire=allow_retire)

def _stage(config_path,source_plugin,cell_editor_id,identifier,center,*,light,ledger_path,allow_retire):
    """Write FAPObj_<identifier>.esp (train ACTI with its generated controller, stations/track statics, a departure board
    and an XMarkerHeading per station, then sound speakers, commuter NPC_s and their placed actors, then `ground` floor tiles) and compile the
    generated scripts; form IDs and HEDR follow the records written."""
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,47}',identifier):raise ValueError('Use letters, numbers and underscores for the identifier')
    config_path=Path(config_path).resolve();config=project_config(config_path);output=Path(config['output']);manifest=json.loads((output/'object-manifest.json').read_text())
    verify_build(config_path,manifest)
    if output.resolve().is_relative_to((GAME/'Data').resolve()):raise ValueError('Stage output outside game Data; use Install to publish transactionally')
    if manifest.get('network'):
        from network_project import _stage as stage_network
        return stage_network(config_path,source_plugin,cell_editor_id,identifier,center,light=light,ledger_path=ledger_path,allow_retire=allow_retire)
    source_plugin=Path(source_plugin).resolve()
    if source_plugin.parent!=GAME/'Data':raise ValueError('Choose an installed source ESP')
    requested={b'TES4',b'CELL',b'NAVI'} if config.get('navmesh') is not None and config.get('navmesh') is not False else {b'TES4',b'CELL'}
    items=list(records(source_plugin,requested));header=next(r for r in items if r.signature==b'TES4')
    if header.flags & (0x80|0x200):raise ValueError('Use a nonlocalized regular ESP for cell placement')
    cell=next((r for r in items if r.signature==b'CELL' and r.editor_id==cell_editor_id),None)
    if cell is None or not (dict(cell.subs()).get(b'DATA',b'\0')[0]&1):raise ValueError('Choose an interior cell defined in the source plugin')
    masters=[v.rstrip(b'\0').decode() for k,v in header.subs() if k==b'MAST']+[source_plugin.name];own=len(masters)<<24
    if len(masters)>253:raise ValueError('Too many masters')
    if len(center)!=3 or not all(math.isfinite(float(v)) for v in center):raise ValueError('Placement center requires finite XYZ coordinates')
    lowered=[m.lower() for m in masters]
    if 'fallout4.esm' not in lowered:raise ValueError('The source plugin must master Fallout4.esm (station sounds and markers are vanilla forms)')
    if config.get('navmesh') is not None and config.get('navmesh') is not False and lowered[0]!='fallout4.esm':raise ValueError('Generated NAVI requires Fallout4.esm as the first master; template FormIDs must retain that index')
    fo4=lowered.index('fallout4.esm')<<24
    import train_runtime
    from object_route import Route
    route=Route(config);units=config.get('units_per_meter',70);runtime=train_runtime.settings(config,route)
    leg_mode=bool(manifest.get('leg_sequences'))
    if leg_mode and (config.get('trains',1)!=1 or config.get('schedule') or config.get('depot')):raise ValueError('Per-leg staging needs one independent train without schedule/depot')
    places=train_runtime.platforms(route,manifest,units);given={int(p['station']):p for p in manifest.get('platforms') or []}
    lengths=[float(given[i].get('length_m',20)) if i in given else 20.0 for i in range(len(places))]
    if not leg_mode:train_runtime.features(runtime,config,route,manifest,places,lengths)
    if leg_mode:
        runtime.update(events=[],speakers=[],commuters=[],depot=None,channels=0)
        runtime['warnings'].append('Per-leg hold/release replaces the cyclic controller; route sounds, departure-board schedules and commuter fading are not active. Save/load restarts at stop zero.')
    sounds={} if leg_mode else train_runtime.sound_forms(GAME/'Data/Fallout4.esm',train_runtime.used_sounds(runtime),output/'vanilla-sounds.json')
    templates=train_runtime.npc_forms(GAME/'Data/Fallout4.esm',runtime['commuter_templates'],output/'vanilla-npcs.json') if runtime['commuters'] else []
    mesh,mesh_bounds,mount=train_runtime.board_mesh(GAME/'Data')
    # Bounds use the same route envelope as the authored NIF, capped at the record's int16 limit.
    envelope=manifest.get('extent_units',(route.radius+25)*units)
    if envelope>32767:raise ValueError(f'Route envelope {envelope:.0f} units exceeds the 32767-unit object bound; split the route or place it nearer the origin')
    bound=max(100,round(envelope))
    bounds=struct.pack('<6h',-bound,-bound,-bound,bound,bound,bound)
    # Form IDs keep the order earlier stages used (ACTI, STAT, REFR, REFR, track STAT/REFR), then boards and markers, then
    # the records added later: speakers, commuter NPC_s and commuter actors.
    from form_ids import FormIDs
    ledger=FormIDs(ledger_path,identifier,source_plugin.name,cell_editor_id,light,output/('FAPObj_'+identifier+'.esp')) if ledger_path else None
    counter=iter(range(0x800,0x1000000))
    def new(name):return own|(ledger.allocate(name) if ledger else next(counter))
    acti,station,moving,markers=(new(identifier+s) for s in ('Object','Stations','ObjectRef','StationsRef'))
    track,track_ref=(new(identifier+'Track'),new(identifier+'TrackRef')) if manifest.get('track_model') else (None,None)
    boards=[new(f'{identifier}Board{i:02d}') for i in range(len(places))]
    board_refs=[new(f'{identifier}Board{i:02d}Ref') for i in range(len(places))]
    marker_refs=[new(f'{identifier}Station{i:02d}Marker') for i in range(len(places))]
    speaker_refs=[new(f'{identifier}{label}Speaker') for label,_ in runtime['speakers']];commuters=runtime['commuters']
    npcs=[new(f'{identifier}Commuter{i:02d}') for i in range(len(commuters))]
    commuter_refs=[new(f'{identifier}Commuter{i:02d}Ref') for i in range(len(commuters))]
    ground=ground_layout(config,route,manifest);ground_refs=[new(f'{identifier}Ground{i:03d}') for i in range(len(ground['tiles']))] if ground else []
    import train_scenery
    scenery=train_scenery.layout(config,manifest,train_scenery.catalogue(GAME/'Data/Fallout4.esm'),ground=ground) if config.get('scenery') is not None and config.get('scenery') is not False else []
    scenery_refs=[new(identifier+'Scenery_'+p['key']) for p in scenery]
    import navmesh
    nav_surfaces=navmesh.surfaces(config,manifest,cell.form_id,center,ground)
    nav_ids=[new(identifier+'Navmesh'+str(i)) for i in range(len(nav_surfaces))]
    ledger_warnings=ledger.finish([name for name in ledger.used if name.endswith(('Ref','Speaker'))],allow_retire) if ledger else []
    written=[]
    def record(sig,fid,fields,flags=0):
        result=Record(sig.encode(),fid,flags,b''.join(sub(k,v) for k,v in fields),cell.tail);written.append(result);return result
    def ref(fid,name,base,position=(0,0,0),yaw=0.0,flags=0,signature='REFR'):
        # FO4 rotates REFRs clockwise about Z; route yaw is counter-clockwise.
        place=[float(c)+float(p) for c,p in zip(center,position)]
        return record(signature,fid,[('EDID',zstr(name)),('NAME',struct.pack('<I',base)),('DATA',struct.pack('<6f',*place,0,0,-yaw))],flags)
    controller,board_script='FAPTrain_'+identifier,'FAPTrainBoard_'+identifier
    properties=[(train_runtime.SOUND_PROPERTIES[role],'object',fo4|fid) for role,(_,fid) in sorted(sounds.items())]+[('Boards','object[]',board_refs)]
    if speaker_refs:properties.append(('Speakers','object[]',speaker_refs))
    if commuter_refs:properties.append(('Commuters','object[]',commuter_refs))
    if leg_mode:controller='FAPRailLegs_'+identifier;properties=[]
    actis=[record('ACTI',acti,[('EDID',zstr(identifier+'Object')),('VMAD',train_runtime.vmad([(controller,properties)])),('OBND',bounds),
        ('FULL',zstr(identifier)),('MODL',zstr('FAPObjects\\'+identifier+'\\AnimatedObject.nif')),('FNAM',b'\0\0')])]
    statics=[record('STAT',station,[('EDID',zstr(identifier+'Stations')),('OBND',bounds),
        ('MODL',zstr('FAPObjects\\'+identifier+'\\Stations.nif')),('DNAM',struct.pack('<fIff',90,0,1,1))])]
    persistent=[ref(moving,identifier+'ObjectRef',acti,flags=0x400)];temporary=[ref(markers,identifier+'StationsRef',station)]
    if track:
        # The generated track shares the route's origin, so it sits at the same center as the moving object.
        statics.append(record('STAT',track,[('EDID',zstr(identifier+'Track')),('OBND',bounds),
            ('MODL',zstr('FAPObjects\\'+identifier+'\\Track.nif')),('DNAM',struct.pack('<fIff',90,0,1,1))]))
        temporary.append(ref(track_ref,identifier+'TrackRef',track))
    for i,(x,y,z,yaw,side) in enumerate(places):
        actis.append(record('ACTI',boards[i],[('EDID',zstr(f'{identifier}Board{i:02d}')),('VMAD',train_runtime.vmad([] if leg_mode else [(board_script,[('StationIndex','int',i)])])),
            ('OBND',struct.pack('<6h',*mesh_bounds)),('FULL',zstr(runtime['station_names'][i]+('' if leg_mode else ' departures'))),('MODL',zstr(mesh)),('FNAM',b'\0\0')]))
        # The board's -Y face turns toward the rails; persistent so the controller's Boards property resolves.
        persistent.append(ref(board_refs[i],f'{identifier}Board{i:02d}Ref',boards[i],(x,y,z+mount),yaw+(math.pi/2 if side=='left' else -math.pi/2),0x400))
        temporary.append(ref(marker_refs[i],f'{identifier}Station{i:02d}Marker',fo4|train_runtime.XMARKER_HEADING,(x,y,z),yaw))
    # Invisible XMarker speakers: platform centres, then crossings and curve entries (route metres); persistent for Speakers.
    for k,(label,metres) in enumerate(runtime['speakers']):
        position=places[k][:3] if metres is None else tuple(v*units for v in metres)
        persistent.append(ref(speaker_refs[k],f'{identifier}{label}Speaker',fo4|train_runtime.XMARKER,position,flags=0x400))
    npc_records=[]
    for c,person in enumerate(commuters):
        # TPLT inherits every ACBS template part (AI packages included), so each commuter sandboxes where it is placed.
        template=fo4|templates[c%len(templates)][1]
        npc_records.append(record('NPC_',npcs[c],[('EDID',zstr(f'{identifier}Commuter{c:02d}')),('OBND',struct.pack('<6h',-22,-14,0,22,14,128)),
            ('ACBS',struct.pack('<IhhHHhHhH',0,0,1,1,0,35,train_runtime.TEMPLATE_FLAGS,0,0)),('RNAM',struct.pack('<I',fo4|train_runtime.HUMAN_RACE)),
            ('TPLT',struct.pack('<I',template))]))
        persistent.append(ref(commuter_refs[c],f'{identifier}Commuter{c:02d}Ref',npcs[c],person['position'],person['yaw'],0x400,'ACHR'))
    # Floor tiles come last, as temporary REFRs, so every earlier form ID is unchanged; XSCL scales the vanilla floor.
    for k,(x,y,z) in enumerate(ground['tiles'] if ground else []):
        place=[float(c)+float(p) for c,p in zip(center,(x,y,z))]
        temporary.append(record('REFR',ground_refs[k],[('EDID',zstr(f'{identifier}Ground{k:03d}')),('NAME',struct.pack('<I',fo4|GROUND_BASE)),
            ('XSCL',struct.pack('<f',ground['scale'])),('DATA',struct.pack('<6f',*place,0,0,0))]))
    for item,fid in zip(scenery,scenery_refs):
        pos=[float(c)+v for c,v in zip(center,item['position'])]
        temporary.append(record('REFR',fid,[('EDID',zstr(identifier+'Scenery_'+item['key'])),('NAME',struct.pack('<I',fo4|item['base'])),
            ('XSCL',struct.pack('<f',item['scale'])),('DATA',struct.pack('<6f',*pos,0,0,-item['yaw']))]))
    navi=None
    if nav_surfaces:
        template=next((r for r in items if r.signature==b'NAVI'),None)
        if template is None:template=next(records(GAME/'Data/Fallout4.esm',{b'NAVI'}),None)
        navms,navi=navmesh.records_for_meshes(nav_surfaces,nav_ids,template,cell.tail)
        for i,record_ in enumerate(navms):record_.payload=sub('EDID',zstr(identifier+'Navmesh'+str(i)))+record_.payload
        written.extend(navms);written.append(navi);temporary.extend(navms)
    fid=cell.form_id;label=struct.pack('<I',fid)
    children=group(label,6,group(label,8,b''.join(map(packed,persistent)))+group(label,9,b''.join(map(packed,temporary))))
    cells=group(b'CELL',0,group(struct.pack('<I',(fid&0xffffff)%10),2,
        group(struct.pack('<I',(fid&0xffffff)//10%10),3,packed(cell)+children)))
    # HEDR counts every record after TES4, the CELL override included; the next object ID follows the last one allocated.
    fields=[('HEDR',struct.pack('<fII',1,len(written)+1,(ledger.next_id if ledger else max(r.form_id&0xFFFFFF for r in written if r.form_id>>24==len(masters))+1))),('CNAM',zstr('Fallout Animation Studio'))]
    for master in masters:fields.extend((('MAST',zstr(master)),('DATA',b'\0'*8)))
    from production_authoring import compile_script
    folder=output/'scripts';scripts=[]
    if leg_mode:
        from rail_consequences import source as leg_source
        script_sources=[(controller,leg_source(identifier,route))]
    else:script_sources=train_runtime.sources(identifier,runtime)
    for name,text in script_sources:
        source=folder/(name+'.psc');write(source,text.encode());compiled=compile_script(source,folder)
        scripts.append({'name':name,'psc':str(source),'pex':str(compiled),'psc_sha256':digest(source),'pex_sha256':digest(compiled)})
    target=output/('FAPObj_'+identifier+'.esp')
    if ledger:ledger.save()
    target.write_bytes(packed(Record(b'TES4',0,0x200 if light else 0,b''.join(sub(k,v) for k,v in fields),cell.tail))+group(b'ACTI',0,b''.join(map(packed,actis)))+group(b'STAT',0,b''.join(map(packed,statics)))
        +(group(b'NPC_',0,b''.join(map(packed,npc_records))) if npc_records else b'')+cells+(group(b'NAVI',0,packed(navi)) if navi else b''))
    plan={'plugin':str(target),'plugin_sha256':digest(target),'source_plugin':str(source_plugin),'source_sha256':digest(source_plugin),
        'identifier':identifier,'masters':masters,'cell':cell_editor_id,'center':center,'manifest':manifest,'runtime_verified':False,
        'config_path':str(config_path),'scripts':scripts,
        'train':{'cycle_seconds':runtime['cycle_seconds'],'schedule':runtime['schedule'],'station_names':runtime['station_names'],
            'sounds':{role:{'editor_id':edid,'form_id':f'{fo4|fid:08X}'} for role,(edid,fid) in sounds.items()},'board_mesh':mesh,
            'sound_events':len(runtime['events']),'speakers':[f'{identifier}{label}Speaker' for label,_ in runtime['speakers']],'depot':runtime['depot'],
            'commuters':{'count':len(commuters),'templates':[{'editor_id':e,'form_id':f'{fo4|fid:08X}'} for e,fid in templates]}},
        'ground':{'tiles':len(ground['tiles']),'scale':ground['scale'],'base':f'{fo4|GROUND_BASE:08X}','editor_id':GROUND_EDID,'grid':ground['grid'],
            'size_units':ground['size_units'],'top_units':ground['top_units']+float(center[2]),'margin_m':ground['margin_m']} if ground else None,
        'warnings':ledger_warnings+runtime['warnings']+(['Commuters walk on the navmesh: navmesh the platforms (keeping it off the track) in the Creation Kit; nothing here generates navmesh.'] if commuters else [])}
    if leg_mode:plan['leg_control']={'script':controller,'activate':'Toggle hold/release at next departure','save_load':'Restart at stop zero','runtime_verified':False}
    if nav_surfaces:plan['navmesh']={'meshes':len(nav_surfaces),'triangles':sum(len(m['triangles']) for m in nav_surfaces),'ck_finalized':False,'pathfinding_verified':False,'requires_isolated_test':True};plan['warnings'].append('Generated NAVM/NAVI islands require CK finalization and isolated pathfinding/compatibility review before normal-load-order use.')
    if ledger:plan['form_ids']={'ledger':str(ledger.path),'light':bool(light),'next_id':ledger.next_id}
    if scenery:plan['scenery']={'references':len(scenery),'catalogue':str(train_scenery.CATALOGUE),'note':'Static decorations; no generated light sources, furniture, or navmesh'}
    (output/'object-plan.json').write_text(json.dumps(plan,indent=2));return plan

def plan_scripts(plan,output):
    """(name, compiled path, sha256, source path, sha256) per published script; plans staged before generated train scripts publish FAPObjectMotion."""
    if 'scripts' in plan:return [(s['name'],s['pex'],s['pex_sha256'],s['psc'],s['psc_sha256']) for s in plan['scripts']]
    return [('FAPObjectMotion',output/'FAPObjectMotion.pex',plan['script_sha256'],ROOT/'FAPObjectMotion.psc',plan['source_script_sha256'])]

def install(plan_path):
    from test_session import running_games
    if running_games():raise RuntimeError('Close Fallout 4 before publishing object files')
    plan_path=Path(plan_path);plan=json.loads(plan_path.read_text());output=plan_path.parent;manifest=plan['manifest']
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,47}',plan['identifier']):raise ValueError('Invalid object identifier')
    if 'config_path' not in plan or not ('scripts' in plan or all(k in plan for k in ('script_sha256','source_script_sha256'))):
        raise ValueError('Older object plan: rebuild and stage it again before publishing')
    verify_build(plan['config_path'],manifest)
    for path,expected in [(plan['plugin'],plan['plugin_sha256']),(plan['source_plugin'],plan['source_sha256'])]+[(p,h) for _,p,h in build_assets(manifest)]:
        if digest(path)!=expected:raise ValueError('Staged object inputs changed; rebuild the plan')
    scripts=plan_scripts(plan,output)
    for name,compiled,compiled_hash,source,source_hash in scripts:
        if not re.fullmatch('FAP[A-Za-z0-9_]{1,60}',name):raise ValueError('Invalid object script name: '+name)
        if digest(compiled)!=compiled_hash or digest(source)!=source_hash:raise ValueError('Object playback script changed; stage the project again')
    target=GAME/'Data'/Path(plan['plugin']).name;registry=output/'object-installed.json'
    if target.exists() and (not registry.exists() or digest(target)!=json.loads(registry.read_text())['plugin_sha256']):raise ValueError('Installed plugin was changed outside the builder; preserve it before updating')
    changes={target:Path(plan['plugin']).read_bytes(),
        **{GAME/'Data/Meshes/FAPObjects'/plan['identifier']/name:Path(path).read_bytes() for name,path,_ in build_assets(manifest)},
        **{GAME/'Data/Scripts'/(name+'.pex'):Path(compiled).read_bytes() for name,compiled,_,_,_ in scripts},
        **{GAME/'Data/Scripts/Source/User'/(name+'.psc'):Path(source).read_bytes() for name,_,_,source,_ in scripts}}
    previous=json.loads(registry.read_text()).get('files',{}) if registry.exists() else {}
    # Old registries retain the transaction's full file identities. Honor those
    # for migration, but never use a plugin hash to authorize mesh overwrites.
    if isinstance(previous,list):previous={item['path']:item['after_sha256'] for item in previous}
    import hashlib
    for path,raw in changes.items():
        if path.exists() and digest(path) not in (previous.get(str(path)),hashlib.sha256(raw).hexdigest()):
            raise ValueError('Installed object asset was edited or is unowned; preserve it before updating: '+str(path))
    changes.update(enabled_lists(Path.home()/'AppData/Local/Fallout4',target.name,plan['masters']))
    # Commit the ownership record with the assets so interrupted publishes do
    # not leave an installed plugin without its matching registry.
    identity={'plugin_sha256':plan['plugin_sha256'],'files':{str(p):hashlib.sha256(raw).hexdigest() for p,raw in changes.items()}}
    changes[registry]=json.dumps(identity,indent=2).encode()
    result=transact(changes,label='Publish object '+plan['identifier']);result['plugin_sha256']=digest(target)
    return result

def check(config_path):
    """Resolved project plus a summary of its built manifest (None before the first build); exports nothing."""
    config=project_config(config_path);path=Path(config['output'])/'object-manifest.json'
    if not path.is_file():return {'status':'ready','resolved_project':config,'manifest':None}
    m=json.loads(path.read_text())
    summary={'path':str(path),'duration_s':m.get('duration'),'frames':m.get('frames'),'route_type':m.get('route_type'),'trains':m.get('trains',1),
        'stations_m':m.get('station_arcs_m'),'platforms':len(m.get('platforms') or []),'signals':len((m.get('signals') or {}).get('signals') or []),
        'crossings':[{'name':c.get('name'),'at_m':c.get('at_m'),'lowered_intervals_s':c.get('lowered_intervals_s')} for c in m.get('crossings') or []],
        'depot':{k:m['depot'].get(k) for k in ('to_sequence','from_sequence','stabled_sequence','to_seconds','from_seconds','junction_m')} if m.get('depot') else None,
        'track':bool(m.get('track_model')),'route_warnings':m.get('route_warnings',[]),
        'up_to_date':m.get('config_sha256')==digest(config_path) and m.get('source_sha256')==digest(config['source'])}
    return {'status':'ready','resolved_project':config,'manifest':summary}

def cli(argv=None):
    """`build PROJECT`, `check PROJECT`, `stage PROJECT SOURCE_ESP CELL IDENTIFIER [--center X Y Z]`, `install PLAN` (alias
    `publish`) and `rollback RECEIPT`; returns the JSON-ready result."""
    import argparse
    parser=argparse.ArgumentParser(prog='object_project.py',description=__doc__);commands=parser.add_subparsers(dest='command',required=True)
    commands.add_parser('build').add_argument('project',type=Path)
    commands.add_parser('check',help='Check source paths and route and summarise the built manifest, without exporting').add_argument('project',type=Path)
    prepare=commands.add_parser('stage');prepare.add_argument('project',type=Path);prepare.add_argument('plugin',type=Path);prepare.add_argument('cell');prepare.add_argument('identifier');prepare.add_argument('--center',nargs=3,type=float,default=[0.0,0.0,0.0],metavar=('X','Y','Z'))
    prepare.add_argument('--light',action='store_true');prepare.add_argument('--ledger',type=Path);prepare.add_argument('--allow-retire',action='store_true')
    for name in ('install','publish'):commands.add_parser(name).add_argument('plan',type=Path)
    commands.add_parser('rollback',help='Undo a publish from its receipt').add_argument('receipt',type=Path)
    args=parser.parse_args(argv)
    if args.command=='check':return check(args.project)
    if args.command=='build':return build(args.project)
    if args.command=='stage':return stage(args.project,args.plugin,args.cell,args.identifier,args.center,**(dict(light=args.light,ledger_path=args.ledger,allow_retire=args.allow_retire) if args.light or args.ledger or args.allow_retire else {}))
    if args.command=='rollback':
        from installation import rollback
        return {'status':'rolled back','receipt':str(args.receipt),'result':rollback(args.receipt)}
    return install(args.plan)

if __name__=='__main__':print(json.dumps(cli(),indent=2,default=str))
