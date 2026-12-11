"""Train runtime for staged animated objects: schedule maths, vanilla form lookups, VMAD and generated Papyrus.

The controller FAPTrain_<id> tracks the cyclic FAPObjectLoop with game time (which stops in menus like the NIF does),
fires per-stop events, announces on platforms and plays station sounds plus a compiled sound event track (rolling loop,
horn, crossing bell, flange squeal) at invisible speaker markers. With a `schedule` it plays FAPObjectParked between
game-clock departure slots, and with a manifest `depot` it runs to the depot after the last slot and back before the first.
Commuters fade out at departure and back in on the next platform after arrival. A NIF sequence cannot be seeked, so loading mid-cycle restarts the loop
(continuous) or parks until the next slot (scheduled). The Python schedule functions mirror the generated Papyrus.
"""
from pathlib import Path
import json,math,re,struct,zlib
from game_test.plugin_records import Record

DEFAULT_TIMESCALE=20;SLOT_GRACE_S=2.0;ARRIVING_S=10.0;CLOSING_S=3.0;MAX_STOPS=128;MAX_ARRAY=128
EVENT_ROLES=('rolling','horn','crossing_bell','squeal')
SOUND_ROLES=('doors','departure','arrival')+EVENT_ROLES
# Vanilla SNDRs: elevator ding for doors, boxing-ring bell for departure, subway announcement tone for arrival; for the event
# track the train-movement loop, the Railway Rifle's train whistle as horn, the spotlight's yellow alarm loop as crossing bell
# and the minigun mount's metal squeak as flange squeal (FO4 has no railway horn, crossing bell or wheel-squeal SNDR).
DEFAULT_SOUNDS={'doors':'OBJLoadElevatorUtilityDing','departure':'QSTBoxingRingBell','arrival':'AMBSubwayAnnouncementTone',
    'rolling':'OBJTrainMoveLPM','horn':'WPNRifleRailwayWhistle','crossing_bell':'OBJSpotlightAlarmYellowLP','squeal':'WPNMinigunMountSqueak'}
SOUND_PROPERTIES={'doors':'DoorChime','departure':'DepartureBell','arrival':'ArrivalTone','rolling':'RollingLoop','horn':'Horn','crossing_bell':'CrossingBell','squeal':'FlangeSqueal'}
PLAY,START,STOP=0,1,2;SQUEAL_RADIUS_M=60.0;SQUEAL_SPEED_M_S=3.0;DEPOT_LEAD_S=60.0
# Generic vanilla wastelanders without scripts (WorkshopNPC carries WorkshopNPCScript, which expects a settlement).
DEFAULT_COMMUTER_TEMPLATES=('POIWastelanderMale01','POIWastelanderFemale01');HUMAN_RACE=0x13746
# ACBS "use template" flags: traits, stats, factions, spells, AI data, AI packages, model, base data, inventory, script,
# default package list, attack data, keywords -- everything, so commuters sandbox like the template.
TEMPLATE_FLAGS=0x1FFF;COMMUTER_SPACING_M=3.0
# (mesh under Meshes\, OBND, mount height in units): wall signs hang above head height, the airport sign stands on the floor.
BOARD_MESHES=(('Architecture\\Commercial\\TransitStationSignage01.nif',(-127,-2,0,127,0,53),150),
    ('Architecture\\Commercial\\TransitStationSignage02.nif',(-127,-2,0,127,0,53),150),
    ('Architecture\\Airport\\AirportSign01.nif',(-300,-173,0,300,28,445),0))
XMARKER_HEADING=0x34;XMARKER=0x3B;TIMESCALE_GLOBAL=0x3A
USED_AS_PLATFORM=0x800  # ACTI header flag: Fallout4.esm PowerLiftMiniCart; xEdit FO4 definitions.

# ---- schedule maths (mirrored by the generated Papyrus) -------------------------------------------

def clock_minutes(text):
    match=re.fullmatch(r'(\d{1,2}):(\d{2})',str(text))
    if not match or int(match[1])>23 or int(match[2])>59:raise ValueError(f'Use HH:MM (00:00-23:59) for schedule times, not {text!r}')
    return int(match[1])*60+int(match[2])

def clock_text(minutes):
    m=math.floor(minutes)%1440;return f'{m//60:02d}:{m%60:02d}'

def game_minutes(real_seconds,timescale=DEFAULT_TIMESCALE):return real_seconds*timescale/60

def schedule(config,cycle_seconds):
    """Validate {"first_departure","every_minutes","last_departure"} (game clock) against the cycle at TimeScale 20."""
    if not isinstance(config,dict) or set(config)!={'first_departure','every_minutes','last_departure'}:
        raise ValueError('schedule needs exactly first_departure, every_minutes and last_departure')
    first,last=clock_minutes(config['first_departure']),clock_minutes(config['last_departure'])
    try:every=float(config['every_minutes'])
    except (TypeError,ValueError):every=math.nan
    if not math.isfinite(every) or every<=0:raise ValueError('schedule every_minutes must be a positive number of game minutes')
    if last<first:raise ValueError('schedule last_departure must not be before first_departure (service within one game day)')
    cycle=game_minutes(cycle_seconds)
    if every<cycle:raise ValueError(f'schedule every_minutes {every:g} is shorter than the loop: {cycle_seconds:.1f} s is {cycle:.1f} game minutes at TimeScale {DEFAULT_TIMESCALE}')
    limit=every*60/cycle_seconds
    return {'first':first,'every':every,'last':last,'slots':slots({'first':first,'every':every,'last':last}),
        'warnings':[f'Schedule assumes TimeScale {DEFAULT_TIMESCALE} (read from the TimeScale global at runtime): a {cycle_seconds:.1f} s cycle overruns the next slot, which is then skipped, above TimeScale {limit:.1f}.']}

def slots(plan):
    count=math.floor((plan['last']-plan['first'])/plan['every'])+1;return [plan['first']+k*plan['every'] for k in range(count)]

def next_slot_minutes(plan,now):
    """Game minutes from minute-of-day `now` to the next slot start (0 at a slot); after the last slot, tomorrow's first."""
    k=math.ceil((now-plan['first'])/plan['every']) if now>plan['first'] else 0;slot=plan['first']+k*plan['every']
    return slot-now if slot<=plan['last'] else plan['first']+1440-now

def slot_wait(plan,now,timescale):
    """Like next_slot_minutes but a slot that began under SLOT_GRACE_S real seconds ago is still due (negative wait)."""
    grace=game_minutes(SLOT_GRACE_S,timescale);back=now-grace
    if back<0:back+=1440
    return next_slot_minutes(plan,back)-grace

def minute_of_day(days):return (days-math.floor(days))*1440

def next_departure(stops,cycle,station,phase=-1.0,slot_seconds=None):
    """(real seconds, next station) for the next train leaving `station`. phase<0: loop not running;
    slot_seconds: real seconds to the next scheduled slot (None when continuous)."""
    best=None
    for k,stop in enumerate(stops):
        if stop['station']!=station:continue
        d=stop['depart_s']
        if phase>=0 and d>phase:wait=d-phase
        elif slot_seconds is None:wait=d+cycle-phase
        else:wait=slot_seconds+d
        if best is None or wait<best[0]:best=(wait,stops[(k+1)%len(stops)]['station'])
    return best

def wait_text(seconds):
    s=math.ceil(seconds);return f'{s} s' if s<120 else f'{math.ceil(seconds/60)} min'

def board_departures(stops,station,plan,now,timescale,count=3):
    """Next `count` (minute-of-day, next station) departures from `station` after game minute `now`, yesterday's late slots included."""
    found=[];per_day=len(plan['slots'])
    for k,stop in enumerate(stops):
        if stop['station']!=station:continue
        offset=game_minutes(stop['depart_s'],timescale);following=stops[(k+1)%len(stops)]['station'];n=0
        for day in (-1,0,1):
            slot=max(0,math.floor((now-offset-day*1440-plan['first'])/plan['every']))
            while slot<per_day and n<count:
                t=day*1440+plan['first']+slot*plan['every']+offset
                if t>now:found.append((t,following));n+=1
                slot+=1
    return sorted(found,key=lambda item:item[0])[:count]

# ---- project settings -------------------------------------------------------------------------------

def settings(config,route):
    """Validated runtime inputs: stops with door-closing times, station names, radius, schedule and sound EDIDs."""
    table=route.timetable();count=len(route.stations);stops=[]
    if len(table['stops'])>MAX_STOPS or count>MAX_STOPS:raise ValueError(f'The train controller supports at most {MAX_STOPS} stops per cycle (Papyrus array limit)')
    for stop in table['stops']:
        doors=stop['doors']!='none'
        stops.append({'station':stop['station'],'arrive_s':stop['arrive_s'],'depart_s':stop['depart_s'],'doors':doors,
            'door_close_s':stop['arrive_s']+(route.door_time+route.hold if doors else 0)})
    names=config.get('station_names') or [f'Station {i+1}' for i in range(count)]
    if not isinstance(names,list) or len(names)!=count or not all(isinstance(n,str) and re.fullmatch(r'[ -~]{1,48}',n) and not set(n)&set('"\\') for n in names):
        raise ValueError('station_names needs one name per station: 1-48 printable ASCII characters without quotes or backslashes')
    try:radius=float(config.get('announce_radius_m',15))
    except (TypeError,ValueError):radius=math.nan
    if not math.isfinite(radius) or not 0<radius<=200:raise ValueError('announce_radius_m must be between 0 and 200 m')
    sounds=config.get('sounds') or {}
    if not isinstance(sounds,dict) or set(sounds)-set(SOUND_ROLES) or not all(isinstance(v,str) and v for v in sounds.values()):
        raise ValueError('sounds maps '+', '.join(SOUND_ROLES)+' to SNDR editor IDs')
    if not isinstance(config.get('sound_events',True),bool):raise ValueError('sound_events must be true or false')
    plan=schedule(config['schedule'],table['cycle_seconds']) if config.get('schedule') is not None else None
    if 'monitor' in config and not isinstance(config['monitor'],bool):raise ValueError('monitor must be true or false')
    # Features filled by features() from the build manifest; these defaults generate the plain controller.
    return {'cycle_seconds':table['cycle_seconds'],'stops':stops,'units':float(config.get('units_per_meter',70)),'station_names':names,'announce_radius_m':radius,
        'schedule':plan,'sounds':{**DEFAULT_SOUNDS,**sounds},'warnings':plan['warnings'] if plan else [],
        'events':[],'channels':0,'speakers':[],'depot':None,'commuters':[],**({'monitor':True} if config.get('monitor') else {})}

# ---- sound event track ------------------------------------------------------------------------------

def loop_interval(events,start,end,cycle,role,speaker,channel):
    """Start/stop pair for a loop from `start` to `end` (cycle seconds, any offset); a span over the cycle seam is split so
    every pair lies inside one cycle and a loop never outlives the sequence (parking stops it anyway)."""
    length=end-start
    if length<=1e-6:return
    start%=cycle;end=start+length
    if end<=cycle+1e-9:events.extend([(start,START,role,speaker,channel),(min(end,cycle),STOP,role,speaker,channel)]);return
    events.extend([(start,START,role,speaker,channel),(cycle,STOP,role,speaker,channel),(0.0,START,role,speaker,channel),(end-cycle,STOP,role,speaker,channel)])

def squeal_entries(route,radius=SQUEAL_RADIUS_M,speed=SQUEAL_SPEED_M_S):
    """(seconds, distance) where train 1 enters track tighter than `radius` above `speed`, sampled per frame (cyclic)."""
    def tight(frame):
        state=route.sample(frame);return abs(state['velocity'])>speed and abs(route.pose(state['distance'])['curvature'])>1/radius,state['distance']
    found=[];previous=tight(route.frames-1)[0]
    for frame in range(route.frames):
        now,distance=tight(frame)
        if now and not previous:found.append((frame/route.fps,distance%route.length if route.kind=='loop' else distance))
        previous=now
    return found

def event_track(config,route,manifest,stops,cycle,stations):
    """(events, speakers, channels). events: sorted (cycle s, PLAY/START/STOP, role index into EVENT_ROLES, speaker, channel);
    speakers: [(label, (x, y, z) metres, or None for a station platform)], one per station first. Loops use channels
    0..trains-1 (rolling, per train) then one per crossing (bell); one-shots use channel -1."""
    trains=max(1,int(manifest.get('trains') or 1));events=[];speakers=[(f'Station{i:02d}',None) for i in range(stations)]
    rolling,horn,bell,squeal=range(4)
    # Train k runs k/trains of a cycle ahead (object_route.train_phase): its route time t happens at cycle time t - k*cycle/trains.
    for k in range(trains):
        shift=k*cycle/trains
        for i,stop in enumerate(stops):
            depart=stop['depart_s'];arrive=stops[i+1]['arrive_s'] if i+1<len(stops) else cycle;middle=(depart+arrive)/2
            here,there=stop['station'],stops[(i+1)%len(stops)]['station']
            # The train ref sits at the route centre, so the loop plays at the station just left, then at the next one.
            loop_interval(events,depart-shift,middle-shift,cycle,rolling,here,k);loop_interval(events,middle-shift,arrive-shift,cycle,rolling,there,k)
    channel=trains
    for n,crossing in enumerate(manifest.get('crossings') or []):
        lowered=[(float(a),float(b)) for a,b in crossing.get('lowered_intervals_s') or []]
        if not lowered:continue
        speaker=len(speakers);speakers.append((f'Crossing{n+1:02d}',route.point(float(crossing['at_m']))[0]))
        warning=float(crossing.get('warning_s',0));occupied=crossing.get('occupied_intervals_s')
        # The horn sounds warning_s before the train reaches the crossing, which is when the barriers start to lower.
        for t in ([float(a)-warning for a,_ in occupied] if occupied else [a for a,_ in lowered]):events.append((t%cycle,PLAY,horn,speaker,-1))
        for a,b in lowered:loop_interval(events,a,b,cycle,bell,speaker,channel)
        channel+=1
    try:radius=float(config.get('squeal_radius_m',SQUEAL_RADIUS_M))
    except (TypeError,ValueError):radius=math.nan
    if not math.isfinite(radius) or radius<=0:raise ValueError('squeal_radius_m must be a positive number of metres')
    places={}
    for t,distance in squeal_entries(route,radius):
        key=round(distance,1)
        if key not in places:places[key]=len(speakers);speakers.append((f'Squeal{len(places):02d}',route.point(distance)[0]))
        for k in range(trains):events.append(((t-k*cycle/trains)%cycle,PLAY,squeal,places[key],-1))
    events.sort(key=lambda e:(round(e[0],6),e[1]!=STOP,e[4],e[2]))
    if len(events)>MAX_ARRAY:raise ValueError(f'The sound event track has {len(events)} events; the controller holds at most {MAX_ARRAY} (Papyrus array limit). Set sound_events to false or use fewer crossings/trains')
    if len(speakers)>MAX_ARRAY:raise ValueError(f'At most {MAX_ARRAY} sound speakers; raise squeal_radius_m or set sound_events to false')
    return events,speakers,channel

# ---- depot and commuters ----------------------------------------------------------------------------

SEQUENCE=re.compile(r'FAP[A-Za-z0-9_]{1,60}')

def depot_settings(manifest,plan):
    """Validated manifest depot block, or None (no depot in the build, or continuous service)."""
    depot=manifest.get('depot')
    if not depot or plan is None:return None
    names={k:depot.get(k) for k in ('to_sequence','from_sequence','stabled_sequence')}
    if not all(isinstance(v,str) and SEQUENCE.fullmatch(v) for v in names.values()):raise ValueError('Manifest depot sequences must be FAP... names')
    try:to,back=float(depot['to_seconds']),float(depot['from_seconds'])
    except (KeyError,TypeError,ValueError):to=back=math.nan
    if not (math.isfinite(to) and math.isfinite(back) and to>0 and back>0):raise ValueError('Manifest depot needs positive to_seconds and from_seconds')
    return {**names,'to_seconds':to,'from_seconds':back}

def depot_state_on_load(plan,now,timescale,from_seconds):
    """'stabled' outside service hours (the next slot is the day's first and the from-depot run has not begun), else 'parked'.
    Mirrors OutOfService() in the generated controller."""
    wait=next_slot_minutes(plan,now);slot=(now+wait)%1440
    return 'stabled' if abs(slot-plan['first'])<0.01 and wait*60/timescale>from_seconds+DEPOT_LEAD_S else 'parked'

def commuter_settings(config):
    """(per platform, [template EDIDs]) from `commuters`, or None."""
    given=config.get('commuters')
    if given is None:return None
    if not isinstance(given,dict) or set(given)-{'per_platform','template'}:raise ValueError('commuters takes per_platform and template')
    count=given.get('per_platform',2);template=given.get('template',list(DEFAULT_COMMUTER_TEMPLATES))
    if isinstance(template,str):template=[template]
    if not isinstance(count,int) or isinstance(count,bool) or not 1<=count<=8:raise ValueError('commuters per_platform must be 1-8')
    if not isinstance(template,list) or not template or not all(isinstance(t,str) and re.fullmatch(r'[A-Za-z0-9_]{1,96}',t) for t in template):
        raise ValueError('commuters template must be an NPC_ editor ID (or a list of them)')
    return count,template

def commuter_layout(places,lengths,count,units):
    """Per commuter {home, boards, position (units), yaw, offsets[station] (dx, dy) from that station's platform speaker}.
    Commuters stand along the platform centre line, facing the track; every second one rides."""
    def along(i,slot):
        yaw=places[i][3];step=min(COMMUTER_SPACING_M,0.7*lengths[i]/max(count-1,1));s=(slot-(count-1)/2)*step*units
        return -math.sin(yaw)*s,math.cos(yaw)*s
    result=[]
    for home,(x,y,z,yaw,side) in enumerate(places):
        # The track is right of a left-hand platform; a yaw of atan2(v) - pi/2 turns local +Y toward v.
        towards=(math.cos(yaw),math.sin(yaw)) if side=='left' else (-math.cos(yaw),-math.sin(yaw))
        for slot in range(count):
            dx,dy=along(home,slot)
            result.append({'home':home,'boards':slot%2==0,'position':(x+dx,y+dy,z),'yaw':math.atan2(towards[1],towards[0])-math.pi/2,
                'offsets':[along(i,slot) for i in range(len(places))]})
    if len(result)*len(places)>MAX_ARRAY:raise ValueError(f'commuters x stations must not exceed {MAX_ARRAY} (Papyrus array limit)')
    return result

def features(runtime,config,route,manifest,places,lengths):
    """Fill the event track, depot and commuter layout into `runtime` (from settings()) using the build manifest."""
    stations=len(places)
    if config.get('sound_events',True):
        runtime['events'],runtime['speakers'],runtime['channels']=event_track(config,route,manifest,runtime['stops'],runtime['cycle_seconds'],stations)
    runtime['depot']=depot_settings(manifest,runtime['schedule'])
    commuters=commuter_settings(config)
    if commuters:
        runtime['commuters']=commuter_layout(places,lengths,commuters[0],runtime['units']);runtime['commuter_templates']=commuters[1]
        if not runtime['speakers']:runtime['speakers']=[(f'Station{i:02d}',None) for i in range(stations)]
    return runtime

def used_sounds(runtime):
    """Roles whose Sound property the controller needs: the station sounds plus each event role that occurs."""
    return {role:edid for role,edid in runtime['sounds'].items() if role not in EVENT_ROLES or any(EVENT_ROLES[e[2]]==role for e in runtime['events'])}

def platforms(route,manifest,units):
    """Per station (x, y, top z, route yaw, side) in NIF-local units: the manifest platform, else 3 m beside the track point
    on the door side (so markers and boards stay out of the train's path), 1 m above it."""
    given={}
    for p in manifest.get('platforms') or []:given.setdefault(int(p['station']),p)
    result=[]
    for i,distance in enumerate(route.stations):
        if i in given:
            p=given[i];x,y,_=p['center_units'];result.append((x,y,p['top_units'],p['yaw_rad'],p['side']));continue
        (x,y,z),yaw=route.point(distance);side='right' if route.station_doors[i]=='right' else 'left';s=1 if side=='left' else -1
        # Travel is local +Y rotated by yaw, so its left is (-cos yaw, -sin yaw).
        result.append(((x-s*3*math.cos(yaw))*units,(y-s*3*math.sin(yaw))*units,(z+1)*units,yaw,side))
    return result

# ---- vanilla forms ----------------------------------------------------------------------------------

def top_records(path,signature):
    """Records of one top-level group, without decompressing the rest of a master."""
    raw=memoryview(Path(path).read_bytes());cursor=24+struct.unpack_from('<I',raw,4)[0]
    while cursor<len(raw):
        size,label=struct.unpack_from('<I4s',raw,cursor+4)
        if label==signature:
            inner=cursor+24
            while inner<cursor+size:
                sig,length,flags,form_id=struct.unpack_from('<4sIII',raw,inner);payload=bytes(raw[inner+24:inner+24+length])
                if sig==b'GRUP':inner+=length;continue
                if flags&0x40000:payload=zlib.decompress(payload[4:])
                yield Record(sig,form_id,flags&~0x40000,payload);inner+=24+length
        cursor+=size

def edid_index(esm,cache,signature=b'SNDR'):
    """EDID -> local FormID of every `signature` record in the master, cached in `cache` keyed by the master's size and mtime."""
    from installation import write
    esm=Path(esm);stat=esm.stat();key={'path':str(esm),'size':stat.st_size,'mtime_ns':stat.st_mtime_ns}
    if signature!=b'SNDR':key['signature']=signature.decode()  # SNDR caches written before NPC_ lookups stay valid
    try:
        saved=json.loads(Path(cache).read_text())
        if saved.get('key')==key:return saved['sounds']
    except (OSError,ValueError):pass
    found={r.editor_id:r.form_id&0xFFFFFF for r in top_records(esm,signature) if r.editor_id}
    write(cache,json.dumps({'key':key,'sounds':found},indent=1).encode());return found

def sndr_index(esm,cache):return edid_index(esm,cache,b'SNDR')

def npc_forms(esm,edids,cache):
    """[(EDID, local FormID)] for commuter templates; unknown editor IDs fail."""
    if not Path(esm).is_file():raise ValueError('Fallout4.esm is required to resolve commuter templates: '+str(esm))
    index=edid_index(esm,cache,b'NPC_');missing=[e for e in edids if e not in index]
    if missing:raise ValueError('Unknown NPC_ editor ID(s) in Fallout4.esm: '+', '.join(missing))
    return [(e,index[e]) for e in edids]

def sound_forms(esm,edids,cache):
    """{role: (EDID, local FormID)}; unknown editor IDs fail with the role named."""
    if not Path(esm).is_file():raise ValueError('Fallout4.esm is required to resolve station sounds: '+str(esm))
    index=sndr_index(esm,cache);missing=[f'{role}={edid}' for role,edid in edids.items() if edid not in index]
    if missing:raise ValueError('Unknown SNDR editor ID(s) in Fallout4.esm: '+', '.join(missing))
    return {role:(edid,index[edid]) for role,edid in edids.items()}

def board_mesh(data):
    """First board candidate present as a loose mesh or in Fallout4 - Meshes.ba2."""
    import ba2_assets
    archive=Path(data)/'Fallout4 - Meshes.ba2';names=ba2_assets.index(archive) if archive.is_file() else {}
    for mesh,bounds,mount in BOARD_MESHES:
        if (Path(data)/'Meshes'/mesh.replace('\\','/')).is_file() or ('meshes/'+mesh.replace('\\','/')).lower() in names:return mesh,bounds,mount
    raise ValueError('No departure board mesh found; looked for '+', '.join(m for m,_,_ in BOARD_MESHES))

# ---- VMAD (version 6, object format 2) ------------------------------------------------------------

KINDS={'object':1,'string':2,'int':3,'float':4,'bool':5,'object[]':11}

def wstring(text):raw=text.encode('utf-8');return struct.pack('<H',len(raw))+raw

def encode_value(kind,value):
    if kind=='object':return struct.pack('<HhI',0,-1,value)
    if kind=='string':return wstring(value)
    if kind=='int':return struct.pack('<i',value)
    if kind=='float':return struct.pack('<f',value)
    if kind=='bool':return bytes((1 if value else 0,))
    if kind=='object[]':return struct.pack('<I',len(value))+b''.join(encode_value('object',v) for v in value)
    raise ValueError('Unsupported VMAD property type: '+kind)

def vmad(scripts):
    """scripts: [(script name, [(property, kind, value)])] with kinds from KINDS."""
    out=struct.pack('<HHH',6,2,len(scripts))
    for name,properties in scripts:
        out+=wstring(name)+b'\0'+struct.pack('<H',len(properties))
        for prop,kind,value in properties:out+=wstring(prop)+bytes((KINDS[kind],1))+encode_value(kind,value)
    return out

def decode_vmad(raw):
    names={v:k for k,v in KINDS.items()};cursor=0
    def take(fmt):
        nonlocal cursor;values=struct.unpack_from(fmt,raw,cursor);cursor+=struct.calcsize(fmt);return values
    def text():
        nonlocal cursor;length,=take('<H');value=bytes(raw[cursor:cursor+length]).decode('utf-8');cursor+=length;return value
    def value(kind):
        if kind=='object':return take('<HhI')[2]
        if kind=='string':return text()
        if kind=='int':return take('<i')[0]
        if kind=='float':return take('<f')[0]
        if kind=='bool':return bool(take('<B')[0])
        return [value('object') for _ in range(take('<I')[0])]
    version,form,count=take('<HHH')
    if (version,form)!=(6,2):raise ValueError('Expected VMAD version 6, object format 2')
    scripts=[]
    for _ in range(count):
        name=text();take('<B');properties=[]
        for _ in range(take('<H')[0]):
            prop=text();kind,_status=take('<BB');properties.append((prop,names[kind],value(names[kind])))
        scripts.append((name,properties))
    return scripts

# ---- generated Papyrus ------------------------------------------------------------------------------

def number(value):return f'{float(value):.4f}'

def array(kind,name,values):
    literal={'Int':str,'Float':number,'Bool':lambda v:'true' if v else 'false','String':lambda v:'"'+v+'"'}[kind]
    return [f'    {name} = new {kind}[{len(values)}]']+[f'    {name}[{i}] = {literal(v)}' for i,v in enumerate(values)]

def shared(runtime,arrays,extra=None):
    """Constants, timetable arrays and helpers both generated scripts use; `extra` adds {name: (kind, values)} columns."""
    plan=runtime['schedule'] or {'first':0,'every':1,'last':0};stops=runtime['stops']
    columns={'StopStation':('Int',[s['station'] for s in stops]),'StopArrive':('Float',[s['arrive_s'] for s in stops]),
        'StopDepart':('Float',[s['depart_s'] for s in stops]),'StopDoorClose':('Float',[s['door_close_s'] for s in stops]),
        'StopDoors':('Bool',[s['doors'] for s in stops]),'StationNames':('String',runtime['station_names']),**(extra or {})}
    lines=[f"Float Property CycleSeconds = {number(runtime['cycle_seconds'])} AutoReadOnly",
        f"Bool Property Scheduled = {'true' if runtime['schedule'] else 'false'} AutoReadOnly",
        f"Float Property FirstDeparture = {number(plan['first'])} AutoReadOnly  ; game minutes after midnight",
        f"Float Property EveryMinutes = {number(plan['every'])} AutoReadOnly",
        f"Float Property LastDeparture = {number(plan['last'])} AutoReadOnly",'']
    lines+=[f'{columns[name][0]}[] {name}' for name in arrays]+['','; Assigned on every load, so a restaged timetable replaces arrays kept in a save.','Function Setup()']
    for name in arrays:lines+=array(columns[name][0],name,columns[name][1])
    lines+=['EndFunction','',
        'Float Function Scale()','    GlobalVariable value = Game.GetFormFromFile(0x%X, "Fallout4.esm") as GlobalVariable'%TIMESCALE_GLOBAL,
        '    If value && value.GetValue() > 0.0','        Return value.GetValue()','    EndIf',f'    Return {number(DEFAULT_TIMESCALE)}','EndFunction','',
        'Float Function MinuteOfDay(Float days)','    Return (days - Math.Floor(days)) * 1440.0','EndFunction','']
    return lines

CONTROLLER='''
Sound Property DoorChime Auto Const
Sound Property DepartureBell Auto Const
Sound Property ArrivalTone Auto Const
ObjectReference[] Property Boards Auto Const  ; departure board per station: proximity and sound source
Sound Property RollingLoop Auto Const
Sound Property Horn Auto Const
Sound Property CrossingBell Auto Const
Sound Property FlangeSqueal Auto Const
ObjectReference[] Property Speakers Auto Const  ; platform speaker per station, then crossing and curve-entry speakers
Actor[] Property Commuters Auto Const
Float Property AnnounceRadius = {radius} AutoReadOnly  ; game units
Bool Property Depot = {depot} AutoReadOnly
Float Property ToSeconds = {to_seconds} AutoReadOnly
Float Property FromSeconds = {from_seconds} AutoReadOnly
Float Property DepotLead = {lead} AutoReadOnly  ; real seconds parked between the run from the depot and the first slot

Int[] Cursor  ; next event per kind: 0 arrive, 1 arriving soon, 2 doors open, 3 doors closing soon, 4 doors close, 5 depart, 6 sound event
Bool active
Bool running
Float startDays
Float lastDays
Float lastReal
Int nearStation = -1
Int[] LoopInstance  ; playing loop per channel (rolling per train, bell per crossing)
Bool[] LoopOn
Int depotState = 0  ; 0 in service or parked, 1 running to the depot, 2 stabled, 3 running from the depot
Float depotDays
Bool lastSlot
Int[] CommuterAt  ; station each commuter stands at
Int[] CommuterRide  ; station a riding (disabled) commuter alights at, -1 when standing

Event OnLoad()
    Wake()
EndEvent

Event OnCellAttach()
    Wake()
EndEvent

Event OnCellDetach()
    Sleep()
EndEvent

Event OnUnload()
    Sleep()
EndEvent

Function Wake()
    If !active
        active = true
        StartTimer(1.0, 2)
    EndIf
EndFunction

Function Sleep()
    If active
        Debug.Trace("FAP_TRAIN|sleep|{id}|" + Utility.GetCurrentRealTime())
    EndIf
    active = false
    running = false
    nearStation = -1
    CancelTimer(1)
    CancelTimer(2)
    StopLoops()
EndFunction

Event OnTimer(Int aiTimerID)
    If !active
        Return
    ElseIf aiTimerID == 2
        If Is3DLoaded()
            Setup()
            Cursor = new Int[7]
            If LoopInstance == None || LoopInstance.Length != {channels}
                LoopInstance = new Int[{channels}]
                LoopOn = new Bool[{channels}]
            EndIf
            If CommuterAt == None || CommuterAt.Length != CommuterHome.Length
                CommuterAt = new Int[{commuters}]
                CommuterRide = new Int[{commuters}]
                Int c = 0
                While c < CommuterHome.Length
                    CommuterAt[c] = CommuterHome[c]
                    CommuterRide[c] = -1
                    c += 1
                EndWhile
            EndIf
            lastDays = Utility.GetCurrentGameTime()
            lastReal = Utility.GetCurrentRealTime()
            Resync()
            Tick()
        Else
            StartTimer(1.0, 2)
        EndIf
    ElseIf aiTimerID == 1
        Tick()
    EndIf
EndEvent

; The loop cannot be seeked: continuous service restarts it, scheduled service parks (stables outside service hours with a
; depot) until the next slot. Riding commuters step off at their stop.
Function Resync()
    StopLoops()
    SettleCommuters()
    If Scheduled
        If Depot && OutOfService(MinuteOfDay(Utility.GetCurrentGameTime()), Scale())
            Stable()
        Else
            Park()
        EndIf
    Else
        StartLoop()
    EndIf
EndFunction

Function StartLoop()
    Bool accepted = PlayGamebryoAnimation("FAPObjectLoop", true, 0.0)
    Debug.Trace("FAP_TRAIN|loop|{id}|" + accepted + "|" + Utility.GetCurrentRealTime())
    If !accepted
        AnimationFailed("FAPObjectLoop")
        Return
    EndIf
    running = true
    depotState = 0
    startDays = Utility.GetCurrentGameTime()
    ; The slot that just began is the day's last when the next one would fall after LastDeparture.
    lastSlot = Depot && MinuteOfDay(startDays) + EveryMinutes > LastDeparture + {grace} * Scale() / 60.0
    ResetCursors()
EndFunction

Function Park()
    StopLoops()
    Bool accepted = PlayGamebryoAnimation("FAPObjectParked", true, 0.0)
    If !accepted
        AnimationFailed("FAPObjectParked")
        Return
    EndIf
    running = false
    If depotState != 0
        Debug.Trace("FAP_TRAIN|depot|parked|{id}|" + accepted + "|" + Utility.GetCurrentRealTime())
    EndIf
    depotState = 0
    Debug.Trace("FAP_TRAIN|park|{id}|" + accepted + "|" + Utility.GetCurrentRealTime())
EndFunction

Function DepotMove(Int newState, String sequence, String label)
    StopLoops()
    Bool accepted = PlayGamebryoAnimation(sequence, true, 0.0)
    If !accepted
        AnimationFailed(sequence)
        Return
    EndIf
    running = false
    depotState = newState
    depotDays = Utility.GetCurrentGameTime()
    Debug.Trace("FAP_TRAIN|depot|" + label + "|{id}|" + accepted + "|" + Utility.GetCurrentRealTime())
EndFunction

; Rejected motion must not advance sounds, announcements or passenger transfers.
Function AnimationFailed(String sequence)
    Debug.Trace("FAP_TRAIN|error|{id}|animation rejected|" + sequence)
    Sleep()
    SettleCommuters()
EndFunction

Function Stable()
    DepotMove(2, "{stabled_sequence}", "stabled")
EndFunction

; After the day's last slot the train runs to the depot; otherwise it parks for the next slot.
Function EndService()
    If Depot && lastSlot
        lastSlot = false
        DepotMove(1, "{to_sequence}", "to")
    Else
        Park()
    EndIf
EndFunction

; Outside service hours: the next slot is the day's first and the run from the depot has not begun.
Bool Function OutOfService(Float now, Float scale)
    Float wait = NextSlotMinutes(now)
    Float slot = now + wait
    If slot >= 1440.0
        slot -= 1440.0
    EndIf
    Return Math.Abs(slot - FirstDeparture) < 0.01 && wait * 60.0 / scale > FromSeconds + DepotLead
EndFunction

Function ResetCursors()
    Int kind = 0
    While kind < 7
        Cursor[kind] = 0
        kind += 1
    EndWhile
EndFunction

; ---- sound event track -------------------------------------------------------------------------

Sound Function RoleSound(Int role)
    If role == 0
        Return RollingLoop
    ElseIf role == 1
        Return Horn
    ElseIf role == 2
        Return CrossingBell
    EndIf
    Return FlangeSqueal
EndFunction

ObjectReference Function Speaker(Int index)
    If index >= 0 && index < Speakers.Length
        Return Speakers[index]
    EndIf
    Return None
EndFunction

Function StopLoop(Int channel)
    If channel >= 0 && channel < LoopOn.Length && LoopOn[channel]
        Sound.StopInstance(LoopInstance[channel])
        LoopOn[channel] = false
    EndIf
EndFunction

; Loops never outlive the loop sequence: parking, depot moves, skips and cell detach stop them all.
Function StopLoops()
    Int channel = 0
    While channel < LoopOn.Length
        StopLoop(channel)
        channel += 1
    EndWhile
EndFunction

Function FireSound(Int k)
    Int channel = SoundChannel[k]
    If SoundAction[k] == 2
        StopLoop(channel)
        Return
    EndIf
    Sound effect = RoleSound(SoundRole[k])
    ObjectReference source = Speaker(SoundSpeaker[k])
    If !effect || !source
        Return
    EndIf
    If SoundAction[k] == 1 && channel >= 0 && channel < LoopOn.Length
        StopLoop(channel)
        LoopInstance[channel] = effect.Play(source)
        LoopOn[channel] = true
    Else
        effect.Play(source)
    EndIf
EndFunction

; ---- commuters: fade out on departure, fade in on the next platform after arrival ------------------

Function Board(Int station, Int nextStation)
    Int c = 0
    While c < Commuters.Length && c < CommuterAt.Length
        Actor person = Commuters[c]
        If person && CommuterBoards[c] && CommuterRide[c] < 0 && CommuterAt[c] == station && person.Is3DLoaded() && !person.IsDead()
            person.Disable(true)
            CommuterRide[c] = nextStation
        EndIf
        c += 1
    EndWhile
EndFunction

Function Alight(Int station, Bool fade)
    Int c = 0
    While c < Commuters.Length && c < CommuterRide.Length
        If CommuterRide[c] == station || (station < 0 && CommuterRide[c] >= 0)
            Int stop = CommuterRide[c]
            Actor person = Commuters[c]
            ObjectReference platform = Speaker(stop)
            If person && platform
                Int i = c * {stations} + stop
                person.MoveTo(platform, CommuterDX[i], CommuterDY[i], 0.0, false)
                person.Enable(fade)
            EndIf
            CommuterAt[c] = stop
            CommuterRide[c] = -1
        EndIf
        c += 1
    EndWhile
EndFunction

Function SettleCommuters()
    Alight(-1, false)
EndFunction

Function Tick()
    If !active
        Return
    EndIf
    Float days = Utility.GetCurrentGameTime()
    Float real = Utility.GetCurrentRealTime()
    Float scale = Scale()
    ; Waiting or sleeping advances game time faster than the animation plays; menus stop both.
    If (days - lastDays) * 86400.0 / scale > real - lastReal + 5.0
        Debug.Trace("FAP_TRAIN|skip|{id}|" + Utility.GetCurrentRealTime())
        Resync()
    EndIf
    If !active
        Return
    EndIf
    lastDays = days
    lastReal = real
    UpdatePlatform(days, scale)
    Float delay = 1.0
    If running
        Float phase = (days - startDays) * 86400.0 / scale
        FireDue(phase)
        While running && phase >= CycleSeconds
            If Scheduled
                EndService()
            Else
                ; The cyclic sequence wraps by itself: move the loop start on by one cycle.
                startDays += CycleSeconds * scale / 86400.0
                phase -= CycleSeconds
                ResetCursors()
                FireDue(phase)
            EndIf
        EndWhile
        If running
            delay = Math.Min(delay, NextDue(phase))
        EndIf
    EndIf
    If !active
        Return
    EndIf
    If !running && Scheduled
        Float wait = SlotWait(MinuteOfDay(days), scale) * 60.0 / scale
        Float moved = (days - depotDays) * 86400.0 / scale
        If depotState == 1 && moved >= ToSeconds - 0.05
            Stable()
        ElseIf depotState == 3 && moved >= FromSeconds - 0.05
            Park()
        EndIf
        If !active
            Return
        EndIf
        If wait <= 0.05
            StartLoop()
            FireDue(0.0)
            delay = Math.Min(delay, NextDue(0.0))
        ElseIf depotState == 2 && wait <= FromSeconds + DepotLead
            DepotMove(3, "{from_sequence}", "from")
            delay = Math.Min(delay, Math.Min(FromSeconds, wait))
        Else
            delay = Math.Min(delay, wait)
            If depotState == 1
                delay = Math.Min(delay, ToSeconds - moved)
            ElseIf depotState == 3
                delay = Math.Min(delay, FromSeconds - moved)
            ElseIf depotState == 2
                delay = Math.Min(delay, wait - FromSeconds - DepotLead)
            EndIf
        EndIf
    EndIf
    If active
        StartTimer(Math.Max(delay, 0.05), 1)
    EndIf
EndFunction

Float Function NextSlotMinutes(Float now)
    Int k = 0
    If now > FirstDeparture
        k = Math.Ceiling((now - FirstDeparture) / EveryMinutes)
    EndIf
    Float slot = FirstDeparture + k * EveryMinutes
    If slot <= LastDeparture
        Return slot - now
    EndIf
    Return FirstDeparture + 1440.0 - now
EndFunction

; A slot that began under {grace} real seconds ago is still due (negative wait).
Float Function SlotWait(Float now, Float scale)
    Float grace = {grace} * scale / 60.0
    Float back = now - grace
    If back < 0.0
        back += 1440.0
    EndIf
    Return NextSlotMinutes(back) - grace
EndFunction

; Event times within one cycle; stop 0 arrives at the end of the cycle. Kind 6 is the compiled sound event track.
Float Function Due(Int kind, Int k)
    If kind == 6
        Return SoundTime[k]
    ElseIf kind == 0
        If k == StopStation.Length - 1
            Return CycleSeconds
        EndIf
        Return StopArrive[k + 1]
    ElseIf kind == 1
        Return Due(0, k) - {arriving}
    ElseIf kind == 2
        Return StopArrive[k]
    ElseIf kind == 3
        Return StopDoorClose[k] - {closing}
    ElseIf kind == 4
        Return StopDoorClose[k]
    EndIf
    Return StopDepart[k]
EndFunction

Int Function EventStop(Int kind, Int k)
    If kind <= 1
        Return (k + 1) % StopStation.Length
    EndIf
    Return k
EndFunction

Int Function Count(Int kind)
    If kind == 6
        Return SoundTime.Length
    EndIf
    Return StopStation.Length
EndFunction

Function FireDue(Float phase)
    ; Merge the seven ordered tracks by time. A late timer must not process
    ; a later arrival before an earlier departure and strand a faded commuter.
    While running
        Int bestKind = -1
        Float bestTime = 0.0
        Int kind = 0
        While kind < 7
            If Cursor[kind] < Count(kind)
                Float dueTime = Due(kind, Cursor[kind])
                If dueTime <= phase && (bestKind < 0 || dueTime < bestTime)
                    bestKind = kind
                    bestTime = dueTime
                EndIf
            EndIf
            kind += 1
        EndWhile
        If bestKind < 0
            Return
        EndIf
        Int index = Cursor[bestKind]
        Cursor[bestKind] = index + 1
        If bestKind == 6
            FireSound(index)
        Else
            Fire(bestKind, EventStop(bestKind, index))
        EndIf
    EndWhile
EndFunction

Float Function NextDue(Float phase)
    Float best = CycleSeconds - phase
    Int kind = 0
    While kind < 7
        If Cursor[kind] < Count(kind)
            best = Math.Min(best, Due(kind, Cursor[kind]) - phase)
        EndIf
        kind += 1
    EndWhile
    Return best
EndFunction

ObjectReference Function Platform(Int station)
    If Boards.Length > station
        Return Boards[station]
    EndIf
    Return None
EndFunction

Function Fire(Int kind, Int stop)
    Int station = StopStation[stop]
    ObjectReference source = Platform(station)
    Bool here = nearStation == station
    If kind == 0
        Debug.Trace("FAP_TRAIN|arrive|" + stop + "|" + station + "|" + Utility.GetCurrentRealTime())
        If ArrivalTone && source
            ArrivalTone.Play(source)
        EndIf
        Alight(station, true)
        If here
            Debug.Notification("This is " + StationNames[station] + ". Next stop: " + StationNames[StopStation[(stop + 1) % StopStation.Length]])
        EndIf
    ElseIf kind == 1
        If here
            Debug.Notification("Train arriving at " + StationNames[station])
        EndIf
    ElseIf kind == 3
        If here && StopDoors[stop]
            Debug.Notification("Doors closing")
        EndIf
    ElseIf kind == 2 || kind == 4
        If DoorChime && source && StopDoors[stop]
            DoorChime.Play(source)
        EndIf
    Else
        Debug.Trace("FAP_TRAIN|depart|" + stop + "|" + station + "|" + Utility.GetCurrentRealTime())
        If DepartureBell && source
            DepartureBell.Play(source)
        EndIf
        Board(station, StopStation[(stop + 1) % StopStation.Length])
    EndIf
EndFunction

; Announce the next train once each time the player steps onto a platform.
Function UpdatePlatform(Float days, Float scale)
    Actor player = Game.GetPlayer()
    Int found = -1
    Int i = 0
    While found < 0 && i < Boards.Length && i < StationNames.Length
        If Boards[i] && player.GetDistance(Boards[i]) <= AnnounceRadius
            found = i
        EndIf
        i += 1
    EndWhile
    If found != nearStation
        nearStation = found
        If found >= 0
            Debug.Notification(NextTrainText(found, days, scale))
        EndIf
    EndIf
EndFunction

String Function NextTrainText(Int station, Float days, Float scale)
    Float phase = -1.0
    If running
        phase = (days - startDays) * 86400.0 / scale
    EndIf
    Float slotSeconds = 0.0
    If Scheduled
        slotSeconds = NextSlotMinutes(MinuteOfDay(days)) * 60.0 / scale
    EndIf
    Float best = -1.0
    Int destination = 0
    Int k = 0
    While k < StopStation.Length
        If StopStation[k] == station
            Float wait = slotSeconds + StopDepart[k]
            If phase >= 0.0 && StopDepart[k] > phase
                wait = StopDepart[k] - phase
            ElseIf !Scheduled
                wait = StopDepart[k] + CycleSeconds - phase
            EndIf
            If best < 0.0 || wait < best
                best = wait
                destination = StopStation[(k + 1) % StopStation.Length]
            EndIf
        EndIf
        k += 1
    EndWhile
    Return "Next train to " + StationNames[destination] + " in " + WaitText(best)
EndFunction

String Function WaitText(Float seconds)
    Int s = Math.Ceiling(seconds)
    If s < 120
        Return s + " s"
    EndIf
    Return Math.Ceiling(seconds / 60.0) + " min"
EndFunction
'''

BOARD='''
Int Property StationIndex Auto Const

Event OnActivate(ObjectReference akActionRef)
    If akActionRef == Game.GetPlayer()
        Setup()
        Debug.MessageBox(BoardText())
    EndIf
EndEvent

String Function BoardText()
    String text = StationNames[StationIndex] + " departures"
    Int k = 0
    If !Scheduled
        While k < StopStation.Length
            If StopStation[k] == StationIndex
                text += "\\nTo " + StationNames[StopStation[(k + 1) % StopStation.Length]] + ": every " + Math.Ceiling(CycleSeconds) + " s"
            EndIf
            k += 1
        EndWhile
        Return text
    EndIf
    Float scale = Scale()
    Float now = MinuteOfDay(Utility.GetCurrentGameTime())
    Int perDay = Math.Floor((LastDeparture - FirstDeparture) / EveryMinutes) + 1
    Float[] times = new Float[0]
    Int[] dest = new Int[0]
    While k < StopStation.Length
        If StopStation[k] == StationIndex
            Float offset = StopDepart[k] * scale / 60.0
            Int found = 0
            Int day = -1
            While day <= 1
                Int slot = Math.Floor((now - offset - day * 1440.0 - FirstDeparture) / EveryMinutes)
                If slot < 0
                    slot = 0
                EndIf
                While slot < perDay && found < 3
                    Float t = day * 1440.0 + FirstDeparture + slot * EveryMinutes + offset
                    If t > now
                        times.Add(t)
                        dest.Add(StopStation[(k + 1) % StopStation.Length])
                        found += 1
                    EndIf
                    slot += 1
                EndWhile
                day += 1
            EndWhile
        EndIf
        k += 1
    EndWhile
    Int shown = 0
    While shown < 3 && times.Length > 0
        Int best = 0
        Int i = 1
        While i < times.Length
            If times[i] < times[best]
                best = i
            EndIf
            i += 1
        EndWhile
        text += "\\n" + Clock(times[best]) + " to " + StationNames[dest[best]]
        times.Remove(best)
        dest.Remove(best)
        shown += 1
    EndWhile
    Return text
EndFunction

String Function Clock(Float minutes)
    Int m = Math.Floor(minutes) % 1440
    Return Pad(m / 60) + ":" + Pad(m % 60)
EndFunction

String Function Pad(Int value)
    If value < 10
        Return "0" + value
    EndIf
    Return "" + value
EndFunction
'''

def fill(template,**values):
    for key,value in values.items():template=template.replace('{'+key+'}',str(value))
    return template

def controller_source(identifier,runtime):
    head=[f'Scriptname FAPTrain_{identifier} extends ObjectReference',
        f'{{Generated by train_runtime.py for {identifier}: restage the project instead of editing. Tracks FAPObjectLoop with game time,',
        'traces FAP_TRAIN|arrive and |depart per stop, announces on platforms and plays station sounds and the sound event track',
        '(rolling, horn, crossing bell, flange squeal), runs the depot moves and fades commuters in and out. FAPObjectLoop cannot be',
        'seeked: loading mid-cycle restarts it (continuous) or parks/stables until the next departure slot (scheduled).}','']
    events=runtime.get('events') or [];commuters=runtime.get('commuters') or [];depot=runtime.get('depot');stations=len(runtime['station_names'])
    extra={'SoundTime':('Float',[e[0] for e in events]),'SoundAction':('Int',[e[1] for e in events]),'SoundRole':('Int',[e[2] for e in events]),
        'SoundSpeaker':('Int',[e[3] for e in events]),'SoundChannel':('Int',[e[4] for e in events]),
        'CommuterHome':('Int',[c['home'] for c in commuters]),'CommuterBoards':('Bool',[c['boards'] for c in commuters]),
        'CommuterDX':('Float',[c['offsets'][s][0] for c in commuters for s in range(stations)]),
        'CommuterDY':('Float',[c['offsets'][s][1] for c in commuters for s in range(stations)])}
    body=fill(CONTROLLER,id=identifier,radius=number(runtime['announce_radius_m']*runtime['units']),grace=number(SLOT_GRACE_S),arriving=number(ARRIVING_S),closing=number(CLOSING_S),
        channels=max(1,runtime.get('channels') or 0),commuters=max(1,len(commuters)),stations=stations,lead=number(DEPOT_LEAD_S),
        depot='true' if depot else 'false',to_seconds=number(depot['to_seconds'] if depot else 1),from_seconds=number(depot['from_seconds'] if depot else 1),
        to_sequence=depot['to_sequence'] if depot else 'FAPObjectToDepot',from_sequence=depot['from_sequence'] if depot else 'FAPObjectFromDepot',
        stabled_sequence=depot['stabled_sequence'] if depot else 'FAPObjectStabled')
    if runtime.get('monitor'):
        # Qualified events coexist with the old traces for older log consumers. No heartbeat timer.
        for kind,phase in (('arrive','StopArrive[stop]'),('depart','StopDepart[stop]')):
            old=f'Debug.Trace("FAP_TRAIN|{kind}|" + stop + "|" + station + "|" + Utility.GetCurrentRealTime())'
            body=body.replace(old,old+f'\n        Debug.Trace("FAP_MONITOR|{identifier}|{kind}|" + stop + "|" + station + "|" + Utility.GetCurrentRealTime() + "|" + {phase} + "|" + CycleSeconds + "|" + Math.Max(0.0, (Utility.GetCurrentGameTime() - startDays) * 86400.0 / Scale() - {phase}))')
        for kind in ('loop','park','sleep'):
            prefix=f'Debug.Trace("FAP_TRAIN|{kind}|{identifier}|'
            lines=body.splitlines()
            for i,line in reversed(list(enumerate(lines))):
                if prefix in line:
                    trace=f'    Debug.Trace("FAP_MONITOR|{identifier}|{kind}|-1|-1|" + Utility.GetCurrentRealTime() + "|0|" + CycleSeconds)'
                    lines.insert(i+1,('    If accepted\n    '+trace+'\n    EndIf') if kind!='sleep' else trace)
            body='\n'.join(lines)+'\n'
        body=body.replace('Debug.Trace("FAP_TRAIN|depot|" + label + "|'+identifier+'|" + accepted + "|" + Utility.GetCurrentRealTime())',
            'Debug.Trace("FAP_TRAIN|depot|" + label + "|'+identifier+'|" + accepted + "|" + Utility.GetCurrentRealTime())\n    Debug.Trace("FAP_MONITOR|'+identifier+'|depot|-1|-1|" + Utility.GetCurrentRealTime() + "|0|" + CycleSeconds)')
    return '\n'.join(head+shared(runtime,('StopStation','StopArrive','StopDepart','StopDoorClose','StopDoors','StationNames')+tuple(extra),extra))+body

def board_source(identifier,runtime):
    head=[f'Scriptname FAPTrainBoard_{identifier} extends ObjectReference',
        f'{{Generated departure board for {identifier}: shows the station and its next three departures (game clock) or service interval.}}','']
    return '\n'.join(head+shared(runtime,('StopStation','StopDepart','StationNames')))+BOARD

def sources(identifier,runtime):return [('FAPTrain_'+identifier,controller_source(identifier,runtime)),('FAPTrainBoard_'+identifier,board_source(identifier,runtime))]
