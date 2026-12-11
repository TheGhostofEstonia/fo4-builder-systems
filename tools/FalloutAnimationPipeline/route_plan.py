"""Route plans (*.routeplan.json) for the visual train planner: pure Python geometry, validation and project conversion.

A plan is a small JSON document in metres (x east, y north, z up): authored corner points, rounded corners, stations,
crossings and signals as arc distances along the ROUNDED path (what object_route.Route uses), the train, speeds, options
and the Creation Kit placement. to_project() turns it into the full object-project config that object_project.build/stage
and train_runtime understand; validate() reports user mistakes in plain language without raising.
Placement `center` is in game units (Creation Kit coordinates), like object_project.stage. Optional plan keys beyond the
documented example: train.car_length_m (12, the default UserTrain car) and train.min_headway_m (20).
v2 plan keys (all optional): bank_max_deg (0-8, optional bank_speed_m_s, default speed_m_s), speed_zones, depot
({"points", "from_station" = index in distance order, optional slot_gap_m/junction_m}) and options.snap_grid_m (window only).
Heights come from the points' z: any difference turns on follow_grade. v2 helpers: signal_positions, straight_spans,
auto_stations, suggest_fix, templates/from_template, import_project, grades, depot_polyline, scan_blend (Blender, cached
under cache/blend-scans), placement_conflicts and free_center (read the installed plugins; the game need not run).
CLI: python route_plan.py new PATH | check PATH
"""
from pathlib import Path
import copy,json,math,re,sys
ROOT=Path(__file__).resolve().parent
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from object_route import Route,SIDES,BOOM_TRAVEL_S

VERSION=1;UNITS=70;FPS=30;DOOR_CYCLE_S=2*1.2+3;CAR_LENGTH_M=12.0;HEADWAY_M=20.0;PLATFORM_EXTRA_M=2.0;TIMESCALE=20
MAX_GRADE_PERCENT=6.0;MAX_BANK_DEG=8.0
DEFAULT_SOURCE=(ROOT.parent/'FAPTrainDemo'/'UserTrain-original.blend').resolve()
IDENTIFIER=re.compile('[A-Za-z][A-Za-z0-9_]{0,47}');CELL=re.compile('[A-Za-z][A-Za-z0-9_]*');NAME=re.compile('[A-Za-z0-9][A-Za-z0-9 _-]{0,47}')
STATION_NAME=re.compile(r'[ -~]{1,48}');PLUGIN=re.compile(r'[^\\/:*?"<>|]+\.(esp|esm|esl)',re.I)
OPTION_DEFAULTS={'track':True,'platforms':True,'lights':True,'flashers':True,'sounds':True,'commuters':0,'moving_collision':False,'ground':True}
GEOMETRY_ERRORS=(ValueError,TypeError,KeyError,IndexError)

def ident(name):
    """A plugin identifier made from a line name (letters, digits and _; starts with a letter)."""
    text=re.sub('[^A-Za-z0-9_]','',str(name)) or 'MyLine'
    return (text if text[0].isalpha() else 'L'+text)[:48]

def new_plan(name='MyLine'):
    """A valid default plan: rounded 200 x 80 m loop, two stations opposite each other, one crossing, one 2-car train."""
    return {'version':VERSION,'name':name,'closed':True,'points':[[0,-40,0],[100,-40,0],[100,40,0],[-100,40,0],[-100,-40,0]],'corner_radius_m':25,
        'stations':[{'at_m':0.0,'name':'Park Street','doors':'left','dwell_s':20},{'at_m':258.5,'name':'Fens','doors':'left','dwell_s':20}],
        'crossings':[{'at_m':140.0,'warning_s':15,'road_width_m':6}],'signals':'auto',
        'train':{'source':str(DEFAULT_SOURCE),'body':['trainbody'],'doors':['door'],'wheels':[f'wheel{i}' for i in range(1,9)],'cars':2,'trains':1,'coupler_gap_m':1.0},
        'speed_m_s':12,'max_accel_m_s2':1.0,'max_lateral_m_s2':0.8,'schedule':None,'options':dict(OPTION_DEFAULTS),
        'placement':{'source_plugin':'FAPAnimationLab.esp','cell':'FAPtraintest','identifier':ident(name),'center':[0,0,0]}}

# ---- files ------------------------------------------------------------------------------------------------
def load(path):
    """The plan dict, with missing top-level, train, options and placement keys filled from the defaults."""
    plan=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    if not isinstance(plan,dict):raise ValueError('A route plan must be a JSON object')
    if plan.get('version',VERSION)!=VERSION:raise ValueError(f'Unsupported route plan version {plan.get("version")!r} (this tool reads version {VERSION})')
    base=new_plan(plan.get('name') if isinstance(plan.get('name'),str) else 'MyLine')
    for key,value in base.items():
        if key not in plan:plan[key]=value
        elif key in ('train','options','placement') and isinstance(plan[key],dict):plan[key]={**value,**plan[key]}
    return plan

def save(plan,path):
    """Atomic write; raises ValueError when the plan is not plain JSON (NaN, sets, objects)."""
    from installation import write
    try:text=json.dumps(plan,indent=2,allow_nan=False)
    except (TypeError,ValueError) as error:raise ValueError('The route plan cannot be saved as JSON: '+str(error)) from None
    write(Path(path),(text+'\n').encode('utf-8'))

# ---- geometry ---------------------------------------------------------------------------------------------
def _num(v):return not isinstance(v,bool) and isinstance(v,(int,float)) and math.isfinite(v)

def _points(plan):return [tuple(float(c) for c in p) for p in plan.get('points') or []]

def _geometry_config(plan):
    """Route config with only the path (no user stations or speeds), so drawing works while stations are incomplete."""
    if len(plan.get('points') or [])<2:raise ValueError('The route needs at least two points')  # Route reads no path as a circle
    config={'path_m':[list(p) for p in _points(plan)],'route_type':'loop' if plan.get('closed',True) else 'shuttle','station_spacing_m':1e9,'fps':FPS}
    radius=plan.get('corner_radius_m')
    if _num(radius) and radius>0:config['corner_radius_m']=float(radius)
    return config

def _geometry(plan):return Route(_geometry_config(plan))

def _sorted_stations(plan):
    return sorted((s for s in plan.get('stations') or [] if isinstance(s,dict)),key=lambda s:float(s['at_m']) if _num(s.get('at_m')) else 0.0)

def _route_config(plan):
    """Path, stations and speed keys of the project config (what Route reads)."""
    config=_geometry_config(plan);config.pop('station_spacing_m');stations=_sorted_stations(plan)
    config.update(stations_m=[s.get('at_m') for s in stations],station_dwell_s=[s.get('dwell_s',20) for s in stations],
        station_doors=[s.get('doors','left') for s in stations],station_names=[s.get('name') or f'Station {i+1}' for i,s in enumerate(stations)],
        speed_m_s=plan.get('speed_m_s',12),max_accel_m_s2=plan.get('max_accel_m_s2',1.0))
    if plan.get('max_lateral_m_s2') not in (None,0,''):config['max_lateral_m_s2']=plan['max_lateral_m_s2']
    if _sloped(plan):config['follow_grade']=True
    bank=plan.get('bank_max_deg',0)
    if _num(bank) and bank>0:config.update(bank_max_deg=float(bank),bank_speed_m_s=plan.get('bank_speed_m_s') or plan.get('speed_m_s',12))
    zones=plan.get('speed_zones')
    if isinstance(zones,list) and zones:config['speed_limits']=[{k:z.get(k) for k in ('from_m','to_m','speed_m_s')} if isinstance(z,dict) else z for z in zones]
    return config

def _sloped(plan):
    """True when any two authored points differ in height: the train then pitches along the grade (follow_grade)."""
    try:zs={round(float(p[2]),6) for p in plan.get('points') or []}
    except (TypeError,ValueError,IndexError):return False
    return len(zs)>1

def route(plan):
    """object_route.Route for the plan. The full route (stations, dwell, speeds) when the plan is consistent; otherwise the
    geometry-only route (one station at 0, plus the far end on a shuttle). Raises ValueError only when the geometry is invalid."""
    try:return Route(_route_config(plan))
    except GEOMETRY_ERRORS:pass
    try:return _geometry(plan)
    except (TypeError,KeyError,IndexError) as error:raise ValueError('Route points must be [x, y, z] numbers') from error

def length(plan):
    try:return float(_geometry(plan).length)
    except GEOMETRY_ERRORS:return 0.0

def polyline(plan,step_m=1.0):
    """(x, y, z) every step_m metres along the rounded path; a loop repeats its first point at the end. [] when invalid."""
    try:r=_geometry(plan)
    except GEOMETRY_ERRORS:return []
    step=max(float(step_m),.01);n=max(2,math.ceil(r.length/step))
    return [tuple(r.point(r.length*i/n)[0]) for i in range(n+1)]

def _project(r,x,y):
    """(arc, distance) of the point of the rounded path closest to (x, y) in plan view."""
    best=None
    for i,(a,b) in enumerate(zip(r.points,r.points[1:])):
        dx,dy=b[0]-a[0],b[1]-a[1];span=dx*dx+dy*dy;t=0.0 if span<1e-12 else max(0.0,min(1.0,((x-a[0])*dx+(y-a[1])*dy)/span))
        d=math.hypot(a[0]+dx*t-x,a[1]+dy*t-y)
        if best is None or d<best[1]-1e-12:best=(r.cumulative[i]+t*(r.cumulative[i+1]-r.cumulative[i]),d)
    return best

def nearest(plan,x,y):
    """(at_m, offset_m): arc distance of the track point closest to (x, y) and how far away the click is. (0.0, inf) when invalid."""
    try:r=_geometry(plan)
    except GEOMETRY_ERRORS:return 0.0,math.inf
    at,d=_project(r,float(x),float(y))
    if r.kind=='loop' and at>=r.length-1e-6:at=0.0
    return at,d

def point_at(plan,at_m):
    """(x, y, z, yaw_rad) on the rounded path; a loop wraps, a shuttle clamps to its ends. Yaw is CCW, travel = local +Y."""
    r=route(plan);d=float(at_m)
    if r.kind=='shuttle':d=max(0.0,min(r.length,d))
    (x,y,z),yaw=r.point(d);return x,y,z,yaw

def insert_index(plan,x,y):
    """Index in plan['points'] where a point at (x, y) splits the nearest authored segment (a loop's closing segment included);
    on a shuttle a click beyond either end extends it (0 or len(points))."""
    pts=_points(plan);closed=plan.get('closed',True)
    if len(pts)<2:return len(pts)
    pairs=list(zip(pts,pts[1:]))+([(pts[-1],pts[0])] if closed and len(pts)>2 else []);best=None
    for i,(a,b) in enumerate(pairs):
        dx,dy=b[0]-a[0],b[1]-a[1];span=dx*dx+dy*dy;raw=0.0 if span<1e-12 else ((x-a[0])*dx+(y-a[1])*dy)/span;t=max(0.0,min(1.0,raw))
        d=math.hypot(a[0]+dx*t-x,a[1]+dy*t-y)
        if best is None or d<best[0]-1e-9:best=(d,i,raw)
    _,i,raw=best
    if not closed and i==0 and raw<0:return 0
    if not closed and i==len(pairs)-1 and raw>1:return len(pts)
    return i+1

def rescale_marks(old_plan,new_plan):
    """new_plan (a copy) with station, crossing and signal distances moved to the arc distance nearest each mark's old world
    position, so marks stay put when points are moved, added or removed. Stations stay sorted by distance."""
    out=copy.deepcopy(new_plan)
    try:old,new=_geometry(old_plan),_geometry(new_plan)
    except GEOMETRY_ERRORS:return out
    def move(at):
        if not _num(at):return at
        d=at%old.length if old.kind=='loop' else max(0.0,min(old.length,at));(x,y,_),_=old.point(d);m=_project(new,x,y)[0]
        if new.kind=='loop' and m>=new.length-.05:m=0.0
        return round(m,2)
    for key in ('stations','crossings'):
        for mark in out.get(key) or []:
            if isinstance(mark,dict) and 'at_m' in mark:mark['at_m']=move(mark['at_m'])
    if isinstance(out.get('signals'),list):out['signals']=[move(v) for v in out['signals']]
    for zone in out.get('speed_zones') or []:
        if isinstance(zone,dict) and _num(zone.get('from_m')) and _num(zone.get('to_m')):
            a,b=move(zone['from_m']),move(zone['to_m'])
            if new.kind=='loop' and b<=a:b=round(new.length,2)
            zone['from_m'],zone['to_m']=min(a,b),max(a,b)
    if isinstance(out.get('stations'),list):out['stations']=_sorted_stations(out)+[s for s in out['stations'] if not isinstance(s,dict)]
    return out

# ---- train ------------------------------------------------------------------------------------------------
def consist(plan):
    """(front_m, rear_m, cars[]): reach of one consist from its lead point (car 1 centre), as train_operations measures it."""
    t=plan.get('train') if isinstance(plan.get('train'),dict) else {};L=t.get('car_length_m',CAR_LENGTH_M);n=t.get('cars',1);gap=t.get('coupler_gap_m',1.0)
    L=float(L) if _num(L) and L>0 else CAR_LENGTH_M;n=int(n) if _num(n) and n>=1 else 1;gap=float(gap) if _num(gap) and gap>=0 else 1.0
    cars=[{'offset_m':k*(L+gap),'length_m':L} for k in range(n)]
    return L/2,(n-1)*(L+gap)+L/2,cars

def consist_length(plan):
    front,rear,_=consist(plan);return front+rear

# ---- project ----------------------------------------------------------------------------------------------
def scenery_options(options):
    raw=options.get('scenery')
    if raw is None or raw is False:return raw
    overrides={key:options['scenery_'+key] for key in ('fences','supports') if 'scenery_'+key in options}
    return {**(raw if isinstance(raw,dict) else {}),**overrides} if overrides else raw

def to_project(plan,plan_path):
    """The object-project config for this plan: source/output paths (output = <plan folder>/<name>-build) and every route,
    train, feature and runtime key. Stations are sorted by distance with their name, doors and dwell."""
    folder=Path(plan_path).resolve().parent;t=plan.get('train') or {};o={**OPTION_DEFAULTS,**(plan.get('options') or {})}
    source=Path(str(t.get('source') or DEFAULT_SOURCE));source=source if source.is_absolute() else (folder/source).resolve()
    config={'note':f"Generated from {Path(plan_path).name} by route_plan.py; edit the plan, not this file.",
        'source':str(source),'output':str(folder/(str(plan.get('name') or 'MyLine')+'-build')),
        'body':list(t.get('body') or []),'doors':list(t.get('doors') or []),'wheels':list(t.get('wheels') or []),
        'car_count':t.get('cars',1),'coupler_gap_m':t.get('coupler_gap_m',1.0),'units_per_meter':UNITS,'source_units_per_meter':1,'fps':FPS}
    config.update(_route_config(plan))
    config.update(trains=t.get('trains',1),min_headway_m=t.get('min_headway_m',HEADWAY_M),reduce_keys=True)
    for key in ('track','platforms','lights'):
        if o.get(key):config[key]={}
    signals=plan.get('signals','auto')
    if signals=='auto':config['signals']={}
    elif isinstance(signals,list):config['signals']={'positions_m':list(signals)}
    crossings=[]
    for c in plan.get('crossings') or []:
        entry={k:c[k] for k in ('at_m','warning_s','road_width_m') if isinstance(c,dict) and k in c}
        if o.get('flashers'):entry['flashers']=True
        crossings.append(entry)
    if crossings:config['crossings']=crossings
    if plan.get('schedule') is not None:config['schedule']=plan['schedule']
    if 'navmesh' in o and o['navmesh'] is not None and o['navmesh'] is not False:config['navmesh']=o['navmesh']
    if 'leg_sequences' in o and o['leg_sequences']:config['leg_sequences']=o['leg_sequences']
    if 'scenery' in o and o['scenery'] is not None and o['scenery'] is not False:
        config['scenery']=scenery_options(o)
    if 'monitor' in o:config['monitor']=o['monitor']
    config['sound_events']=bool(o.get('sounds'))
    if _num(o.get('commuters')) and o['commuters']>0:config['commuters']={'per_platform':int(o['commuters'])}
    config['moving_collision']=bool(o.get('moving_collision'));config['door_collision']=bool(o.get('moving_collision'))
    ground=o.get('ground')
    if ground:config['ground']=ground if isinstance(ground,dict) else True
    depot=plan.get('depot')
    if isinstance(depot,dict):
        config['depot']={'path_m':[list(p) for p in depot.get('points') or []],'from_station':depot.get('from_station',0)}
        for key in ('slot_gap_m','junction_m'):
            if key in depot:config['depot'][key]=depot[key]
    return config

def project_path(plan,plan_path):return Path(plan_path).resolve().parent/(str(plan.get('name') or 'MyLine')+'.project.json')

def write_project(plan,plan_path):
    """Write <name>.project.json beside the plan (atomically); returns its path as a string."""
    from installation import write
    path=project_path(plan,plan_path);write(path,(json.dumps(to_project(plan,plan_path),indent=2,allow_nan=False)+'\n').encode('utf-8'))
    return str(path)

# ---- validation -------------------------------------------------------------------------------------------
def _span_gap(r,a1,b1,a2,b2):
    shifts=(-r.length,0,r.length) if r.kind=='loop' else (0,)
    return min(max(0.0,a2+s-b1,a1-b2-s) for s in shifts)

def validate(plan,operations=True):
    """[{severity, message, where}] in plain language; never raises for user mistakes. With operations=True and no errors,
    train_operations.analyse (consist from the plan, no manifest) adds its findings as warnings: they never block a build."""
    out=[]
    def err(message,where=None):out.append({'severity':'error','message':message,**({'where':where} if where else {})})
    def warn(message,where=None):out.append({'severity':'warning','message':message,**({'where':where} if where else {})})
    def failed(prefix=None):return any(e['severity']=='error' and (prefix is None or e.get('where','').startswith(prefix)) for e in out)
    if not isinstance(plan,dict):return [{'severity':'error','message':'The route plan is not a JSON object.'}]
    name=plan.get('name')
    if not isinstance(name,str) or not NAME.fullmatch(name):err('Give the line a name of 1-48 letters, numbers, spaces, - or _ (it names the project files).','name')
    closed=plan.get('closed',True);kind='loop' if closed else 'shuttle'
    if not isinstance(closed,bool):err('closed must be true (loop) or false (shuttle).','closed')
    # Points
    raw=plan.get('points');pts=[];geometry=None
    if not isinstance(raw,list):err('The route needs a list of points.','points')
    else:
        for i,p in enumerate(raw):
            if not isinstance(p,(list,tuple)) or len(p)!=3 or not all(_num(v) for v in p):err(f'Point {i+1} must be three numbers [x, y, z] in metres.',f'points[{i}]')
            else:pts.append(tuple(float(v) for v in p))
        need=3 if closed else 2
        if len(pts)==len(raw) and len(pts)<need:err(f'A {kind} needs at least {need} points; it has {len(pts)}. Click on the plan to add points.','points')
        if len(pts)==len(raw) and len(pts)>=2:
            pairs=list(enumerate(zip(pts,pts[1:])))
            if closed and len(pts)>3:pairs.append((len(pts)-1,(pts[-1],pts[0])))
            for i,(a,b) in pairs:
                if math.dist(a,b)<1e-3:err(f'Points {i+1} and {(i+1)%len(pts)+1} are in the same place; delete one of them.',f'points[{(i+1)%len(pts)}]')
    radius=plan.get('corner_radius_m')
    if radius not in (None,0) and (not _num(radius) or radius<0):err('Corner radius must be a positive number of metres (0 for sharp corners).','corner_radius_m')
    if not failed(('points','closed','corner')):
        try:geometry=_geometry(plan)
        except GEOMETRY_ERRORS as error:err('The route shape is invalid: '+str(error),'points')
    L=geometry.length if geometry else None
    # Train
    t=plan.get('train')
    if not isinstance(t,dict):err('The plan has no train settings.','train');t={}
    source=t.get('source')
    if not isinstance(source,str) or not source:err('Choose the .blend file that holds the train.','train.source')
    elif not Path(source).is_file():err(f'The train file does not exist: {source}','train.source')
    for role,required in (('body',True),('doors',False),('wheels',False)):
        names=t.get(role,[])
        if not isinstance(names,list) or not all(isinstance(n,str) and n.strip() for n in names) or (required and not names):
            err(f'Train {role} must be a list of mesh names from the .blend'+(' (at least one).' if required else ' (no blank names).'),f'train.{role}')
    for key,label in (('cars','cars per train'),('trains','trains')):
        v=t.get(key,1)
        if isinstance(v,bool) or not isinstance(v,int) or not 1<=v<=16:err(f'Number of {label} must be a whole number from 1 to 16.',f'train.{key}')
    for key in ('coupler_gap_m','car_length_m','min_headway_m'):
        v=t.get(key)
        if v is not None and (not _num(v) or v<0 or (key=='car_length_m' and v<=0)):err(f'train.{key} must be a positive number of metres.',f'train.{key}')
    front,rear,cars=consist(plan);length_m=front+rear;trains=t.get('trains',1) if isinstance(t.get('trains',1),int) else 1
    if not closed and trains>1:err('A shuttle runs on single track, so it can only have one train; make the route a loop for more.','train.trains')
    # Speeds
    for key,label in (('speed_m_s','Top speed'),('max_accel_m_s2','Acceleration')):
        if not _num(plan.get(key)) or plan.get(key)<=0:err(f'{label} must be a positive number.',key)
    lateral=plan.get('max_lateral_m_s2')
    if lateral not in (None,0) and (not _num(lateral) or lateral<0):err('Curve comfort limit (max_lateral_m_s2) must be a positive number.','max_lateral_m_s2')
    # Stations
    stations=plan.get('stations')
    if not isinstance(stations,list):err('The plan needs a list of stations.','stations');stations=[]
    if len(stations)<(1 if closed else 2):err('A loop needs at least one station.' if closed else 'A shuttle needs at least two stations, one near each end.','stations')
    good=[]
    for i,s in enumerate(stations):
        where=f'stations[{i}]'
        if not isinstance(s,dict):err(f'Station {i+1} is not an object.',where);continue
        label=s['name'] if isinstance(s.get('name'),str) and s['name'] else f'Station {i+1}'
        if not isinstance(s.get('name'),str) or not STATION_NAME.fullmatch(s['name']) or set(s['name'])&set('"\\'):
            err(f'Station {i+1} needs a name of 1-48 plain characters (no quotes or backslashes).',where)
        doors=s.get('doors','left')
        if doors not in SIDES:err(f'{label}: doors must be left, right, both or none.',where)
        dwell=s.get('dwell_s',20)
        if not _num(dwell) or dwell<=0:err(f'{label}: dwell time must be a positive number of seconds.',where)
        elif doors!='none' and dwell<DOOR_CYCLE_S:err(f'{label}: a {dwell:g} s stop is too short for the doors to open, hold and close ({DOOR_CYCLE_S:.1f} s).',where)
        at=s.get('at_m')
        if not _num(at):err(f'{label} has no position along the track.',where);continue
        if L is not None and not 0<=at<=L+1e-6:err(f'{label} is at {at:.1f} m but the route is only {L:.1f} m long.',where);continue
        good.append((float(at),label,i))
    good.sort()
    for (a,la,_),(b,lb,j) in zip(good,good[1:]):
        if abs(b-a)<1e-6:err(f'{la} and {lb} are at the same place.',f'stations[{j}]')
        elif geometry and b-a<length_m:err(f'{la} and {lb} are only {b-a:.1f} m apart, less than the {length_m:.1f} m train.',f'stations[{j}]')
    if geometry and closed and len(good)>1:
        gap=good[0][0]+L-good[-1][0]
        if gap<length_m:err(f'{good[-1][1]} and {good[0][1]} are only {gap:.1f} m apart around the loop, less than the {length_m:.1f} m train.',f'stations[{good[0][2]}]')
    # Platforms are straight slabs: a train stopped on a bend does not line up with one.
    if geometry:
        for at,label,i in good:
            yaws=[geometry.point(at-rear+(front+rear)*k/8)[1] for k in range(9)]
            bend=max(abs(math.degrees(math.remainder(y-yaws[4],math.tau))) for y in yaws)
            if bend>3:warn(f'{label} is on a bend: the stopped train turns {bend:.0f} degrees along its length, but platforms are straight. Slide the station onto straight track.',f'stations[{i}]')
    # Crossings
    crossings=plan.get('crossings') or []
    if not isinstance(crossings,list):err('crossings must be a list.','crossings');crossings=[]
    platforms=(plan.get('options') or {}).get('platforms',True) if isinstance(plan.get('options'),dict) else True
    for i,c in enumerate(crossings):
        where=f'crossings[{i}]'
        if not isinstance(c,dict) or not _num(c.get('at_m')):err(f'Crossing {i+1} needs a position along the track.',where);continue
        at=float(c['at_m']);width=c.get('road_width_m',6);warning=c.get('warning_s',15)
        if not _num(width) or width<=0:err(f'Crossing {i+1}: road width must be a positive number of metres.',where);continue
        if not _num(warning) or warning<BOOM_TRAVEL_S:err(f'Crossing {i+1}: warning time must be at least {BOOM_TRAVEL_S:g} s so the barriers are down before the train arrives.',where)
        if L is not None and not 0<=at<=L+1e-6:err(f'Crossing {i+1} is at {at:.1f} m but the route is only {L:.1f} m long.',where);continue
        if not geometry:continue
        h=width/2
        for d,label,_ in good:
            if _span_gap(geometry,at-h,at+h,d-rear,d+front)==0:err(f'Crossing {i+1} is under the train while it stands at {label}; the road would stay closed. Move the crossing or the station.',where)
            elif platforms and _span_gap(geometry,at-h,at+h,d-rear-PLATFORM_EXTRA_M,d+front+PLATFORM_EXTRA_M)==0:
                err(f'Crossing {i+1} is inside the platform at {label}. Move it at least {PLATFORM_EXTRA_M:g} m past the platform end.',where)
    # Signals
    signals=plan.get('signals','auto')
    if signals not in ('auto','none') and not isinstance(signals,list):err('Signals must be "auto", "none" or a list of positions.','signals')
    elif isinstance(signals,list):
        if not signals:err('The signal list is empty; use "none" for no signals.','signals')
        for i,v in enumerate(signals):
            if not _num(v):err(f'Signal {i+1} needs a position along the track.',f'signals[{i}]')
            elif L is not None and not 0<=v<=L+1e-6:err(f'Signal {i+1} is at {v:.1f} m but the route is only {L:.1f} m long.',f'signals[{i}]')
    # Grade, banking and slow zones
    if geometry and _sloped(plan):
        steep=max((abs(g) for _,g in grades(plan)),default=0)
        if steep>MAX_GRADE_PERCENT:warn(f'The track climbs {steep:.1f}% at its steepest; real trains rarely manage more than {MAX_GRADE_PERCENT:g}%. Spread the height change over a longer stretch.','points')
    bank=plan.get('bank_max_deg',0)
    if bank is not None and (not _num(bank) or not 0<=bank<=MAX_BANK_DEG):err(f'Lean into curves (bank_max_deg) must be 0-{MAX_BANK_DEG:g} degrees.','bank_max_deg')
    zones=plan.get('speed_zones') or []
    if not isinstance(zones,list):err('speed_zones must be a list.','speed_zones');zones=[]
    for i,z in enumerate(zones):
        where=f'speed_zones[{i}]'
        if not isinstance(z,dict) or not all(_num(z.get(k)) for k in ('from_m','to_m','speed_m_s')):err(f'Slow zone {i+1} needs from_m, to_m and speed_m_s numbers.',where);continue
        if z['speed_m_s']<=0:err(f'Slow zone {i+1}: the speed must be a positive number.',where)
        if z['from_m']>=z['to_m']:err(f'Slow zone {i+1} must start before it ends (from {z["from_m"]:.1f} m to {z["to_m"]:.1f} m).',where)
        elif L is not None and not (0<=z['from_m'] and z['to_m']<=L+1e-6):err(f'Slow zone {i+1} runs from {z["from_m"]:.1f} to {z["to_m"]:.1f} m but the route is only {L:.1f} m long.',where)
    # Depot spur (shape here; whether every train fits is checked with the timed route below)
    depot=plan.get('depot')
    if depot is not None:
        if not isinstance(depot,dict):err('The depot must be empty or have points and from_station.','depot')
        elif not closed:err('A depot spur needs a loop: trains run forward around the loop into it. Remove the depot or close the route.','depot')
        else:
            dp=depot.get('points')
            if not isinstance(dp,list) or not dp or not all(isinstance(p,(list,tuple)) and len(p)==3 and all(_num(v) for v in p) for p in dp):err('The depot needs at least one corner point [x, y, z] after the junction.','depot')
            fs=depot.get('from_station',0)
            if isinstance(fs,bool) or not isinstance(fs,int) or not 0<=fs<max(1,len(stations)):err(f'The depot must branch off after station 1-{max(1,len(stations))} (from_station is a 0-based index).','depot')
    # Capacity: every train plus the headway behind it must fit around the loop.
    headway=t.get('min_headway_m',HEADWAY_M) if _num(t.get('min_headway_m',HEADWAY_M)) else HEADWAY_M
    if geometry and closed and trains>1 and trains*(length_m+headway)>L:
        fit=max(1,int(L//(length_m+headway)))
        err(f'{trains} trains of {length_m:.1f} m with {headway:g} m between them need {trains*(length_m+headway):.0f} m of track; this {L:.0f} m loop holds {fit}.','train.trains')
    # Options
    o=plan.get('options',{})
    if not isinstance(o,dict):err('options must be an object.','options');o={}
    for key in ('track','platforms','lights','flashers','sounds','moving_collision'):
        if key in o and not isinstance(o[key],bool):err(f'Option {key} must be on or off (true/false).',f'options.{key}')
    c=o.get('commuters',0)
    if isinstance(c,bool) or not isinstance(c,int) or not 0<=c<=8:err('Commuters per platform must be 0-8.','options.commuters')
    g=o.get('ground',True)
    if not isinstance(g,bool) and not (isinstance(g,dict) and set(g)<={'margin_m'} and _num(g.get('margin_m',10)) and 0<=g.get('margin_m',10)<=500):
        err('Ground must be on, off, or {"margin_m": 0-500}.','options.ground')
    if 'navmesh' in o:
        import navmesh
        try:navmesh.settings(o['navmesh'])
        except ValueError as error:err(str(error),'options.navmesh')
    if 'leg_sequences' in o and not isinstance(o['leg_sequences'],bool):err('Per-leg control must be on or off.','options.leg_sequences')
    if o.get('leg_sequences') and (trains!=1 or plan.get('schedule') is not None or plan.get('depot')):err('Per-leg control currently requires one train without a timetable/depot.','options.leg_sequences')
    for key in ('scenery_fences','scenery_supports'):
        if key in o and not isinstance(o[key],bool):err(key+' must be on or off.','options.'+key)
        if o.get(key) and (o.get('scenery') is None or o.get('scenery') is False):err('Enable vanilla scenery before its fences/supports.','options.'+key)
    if 'scenery' in o:
        import train_scenery
        try:
            resolved=train_scenery.settings(scenery_options(o))
            if resolved:
                if any(resolved.get(k) for k in ('shelters','benches','lamps','signs','fences')) and not o.get('platforms',True):err('Station scenery needs platforms enabled.','options.scenery')
                if resolved.get('supports') and not o.get('ground',True):err('Track supports need an explicit ground floor.','options.scenery')
                if resolved.get('supports') and not o.get('track',True):err('Track supports need built track.','options.scenery')
        except ValueError as error:err(str(error),'options.scenery')
    if 'monitor' in o and not isinstance(o['monitor'],bool):err('Monitor must be on or off.','options.monitor')
    snap=o.get('snap_grid_m',0)
    if snap is not None and (not _num(snap) or snap<0):err('Snap grid must be 0 (off) or a positive number of metres.','options.snap_grid_m')
    # Placement
    p=plan.get('placement')
    if not isinstance(p,dict):err('The plan has no Creation Kit placement.','placement');p={}
    if not isinstance(p.get('identifier'),str) or not IDENTIFIER.fullmatch(p['identifier']):
        err('The plugin identifier must start with a letter and use only letters, numbers and _ (up to 48).','placement.identifier')
    if not isinstance(p.get('cell'),str) or not CELL.fullmatch(p['cell']):err('The cell must be an interior cell EditorID such as FAPtraintest (letters, numbers, _).','placement.cell')
    if not isinstance(p.get('source_plugin'),str) or not PLUGIN.fullmatch(p['source_plugin']):
        err('The source plugin must be a plugin file name in the game Data folder, such as FAPAnimationLab.esp.','placement.source_plugin')
    for key in ('light','stable_ids','allow_retire'):
        if key in p and not isinstance(p[key],bool):err('placement.'+key+' must be true or false.','placement.'+key)
    center=p.get('center',[0,0,0])
    if not isinstance(center,(list,tuple)) or len(center)!=3 or not all(_num(v) for v in center):err('The placement centre must be three numbers (game units).','placement.center')
    if geometry and not failed('placement'):
        try:conflicts=placement_conflicts(plan)
        except Exception:conflicts=[]  # a damaged plugin must never break validation
        if conflicts:
            warn('This line overlaps something already placed in '+p['cell']+': '+'; '.join(f"{c['plugin']} ({c['reason']})" for c in conflicts)
                 +'. Use the suggested fix to move it to a free spot.','placement')
    schedule=plan.get('schedule')
    if schedule is not None and not isinstance(schedule,dict):err('The timetable must be empty or have first_departure, every_minutes and last_departure.','schedule')
    if failed():return out
    # Everything Route and the runtime check themselves, converted to error entries.
    import train_runtime
    from object_route import signal_layout,crossing_layout
    config=to_project(plan,Path('plan.routeplan.json'))
    try:r=Route(config)
    except (ValueError,TypeError) as error:err('The route cannot be timed: '+str(error));return out
    cycle=r.frames/r.fps
    if schedule is not None:
        try:train_runtime.schedule(schedule,cycle)
        except ValueError as error:
            if 'shorter than the loop' in str(error):
                err(f"The timetable sends a train every {schedule.get('every_minutes')} game minutes, but one round trip takes {cycle:.0f} s "
                    f"({cycle*TIMESCALE/60:.1f} game minutes at TimeScale {TIMESCALE}). Use every_minutes {math.ceil(cycle*TIMESCALE/60)} or more.",'schedule')
            else:err('Timetable: '+str(error),'schedule')
    try:
        train_runtime.settings({k:v for k,v in config.items() if k!='schedule'},r)
        commuters=train_runtime.commuter_settings(config)
        if 'signals' in config:signal_layout(r,config['signals'],front,rear)
        if 'crossings' in config:crossing_layout(r,config['crossings'])
        if commuters and commuters[0]*len(r.stations)**2>train_runtime.MAX_ARRAY:
            err(f'Too many commuters: {commuters[0]} per platform at {len(r.stations)} stations exceeds the script array limit of {train_runtime.MAX_ARRAY}.','options.commuters')
    except (ValueError,TypeError) as error:text=str(error);err(text[:1].upper()+text[1:])
    if 'depot' in config:
        try:_depot_plan(r,config,plan)
        except (ValueError,TypeError,ZeroDivisionError) as error:text=str(error);err('Depot: '+text[:1].upper()+text[1:],'depot')
        else:
            if schedule is None:warn('Trains only go to the depot outside timetable hours: add a timetable or the depot is never used.','depot')
    if failed() or not operations:return out
    import train_operations
    try:report,_=train_operations.analyse(config,{'cars':cars,'units_per_meter':UNITS},r)
    except (ValueError,TypeError,ZeroDivisionError) as error:warn('The operations check could not run: '+str(error));return out
    for f in report.get('findings',[]):
        if f.get('severity') in ('error','warning'):
            loc=f.get('location') or {}
            warn(('Operations problem: ' if f['severity']=='error' else 'Operations: ')+f['message'],f"m={loc['m']:.1f}" if _num(loc.get('m')) else None)
    return out

def summary(plan):
    """{length_m, cycle_s, consist_length_m, stations, crossings, signals (counts), problems}; numbers None when the plan cannot say."""
    result={'length_m':None,'cycle_s':None,'consist_length_m':None,'stations':None,'crossings':None,'signals':None,'problems':[]}
    if not isinstance(plan,dict):result['problems']=validate(plan);return result
    result['problems']=validate(plan,operations=False)
    result['length_m']=length(plan) or None;result['consist_length_m']=consist_length(plan)
    result['stations']=len(plan['stations']) if isinstance(plan.get('stations'),list) else None
    result['crossings']=len(plan['crossings']) if isinstance(plan.get('crossings'),list) else (0 if plan.get('crossings') is None else None)
    signals=plan.get('signals','auto')
    if signals=='none':result['signals']=0
    elif isinstance(signals,list):result['signals']=len(signals)
    try:
        r=Route(_route_config(plan));result['cycle_s']=r.frames/r.fps
        if signals=='auto':
            from object_route import signal_layout
            front,rear,_=consist(plan);result['signals']=len(signal_layout(r,{},front,rear)[0])
    except (*GEOMETRY_ERRORS,ZeroDivisionError):pass
    return result

# ---- v2: signals, straights, automatic stations ---------------------------------------------------------------
def _opt(plan,key):
    o=plan.get('options') if isinstance(plan.get('options'),dict) else {};return o.get(key,OPTION_DEFAULTS.get(key))

def _depot_plan(r,config,plan):
    from object_route import depot_plan,train_phase
    front,rear,_=consist(plan);count=int(config.get('trains',1))
    return depot_plan(r,config['depot'],front,rear,[r.sample(train_phase(r,0,k,count))['distance'] for k in range(count)])

def signal_positions(plan):
    """[{at_m, auto, station}] where the block signals will stand (automatic ones included); [] when off or invalid."""
    signals=plan.get('signals','auto') if isinstance(plan,dict) else None
    if not (signals=='auto' or isinstance(signals,list) and signals):return []
    from object_route import signal_layout
    try:
        r=Route(_route_config(plan));front,rear,_=consist(plan)
        laid,_=signal_layout(r,{} if signals=='auto' else {'positions_m':list(signals)},front,rear)
    except (*GEOMETRY_ERRORS,ZeroDivisionError):return []
    out=[];seen=set()
    for s in laid:
        key=round(s['at_m'],3)
        if key not in seen:seen.add(key);out.append({'at_m':float(s['at_m']),'auto':signals=='auto','station':s['station']})
    return out

def _straight_runs(r,tol=math.radians(.05)):
    """(start, end) arc distances of straight stretches: segments whose plan-view heading stays within tol of the stretch's
    first segment (rounded-corner arcs drift out within a few cm). A loop's stretch through distance 0 ends beyond length."""
    pts,cum=r.points,r.cumulative
    if not pts:return []
    head=[math.atan2(b[1]-a[1],b[0]-a[0]) if math.hypot(b[0]-a[0],b[1]-a[1])>1e-9 else None for a,b in zip(pts,pts[1:])];n=len(head);runs=[];i=0
    while i<n:
        h0=head[i];j=i+1
        if h0 is not None:
            while j<n and head[j] is not None and abs(math.remainder(head[j]-h0,math.tau))<tol:j+=1
        runs.append((cum[i],cum[j],h0));i=j
    if r.kind=='loop' and len(runs)>1 and None not in (runs[0][2],runs[-1][2]) and abs(math.remainder(runs[0][2]-runs[-1][2],math.tau))<tol:
        first=runs.pop(0);last=runs.pop();runs.append((last[0],first[1]+r.length,first[2]))
    return [(a,b) for a,b,h in runs if h is not None]

def straight_spans(plan,min_length_m=None):
    """[(start_m, end_m)] straight stretches at least min_length_m long (default: consist length + 4 m, what a platform
    needs). On a loop a stretch through distance 0 has end_m > length (point_at wraps). [] when the geometry is invalid."""
    try:r=_geometry(plan)
    except GEOMETRY_ERRORS:return []
    need=consist_length(plan)+2*PLATFORM_EXTRA_M if min_length_m is None else float(min_length_m)
    return [(a,b) for a,b in _straight_runs(r) if b-a>=need-1e-9]

def _crossing_clear(plan,r,at,front,rear,margin=.25):
    """No crossing lies under a train standing with its lead point at `at`, or inside its platform."""
    extra=PLATFORM_EXTRA_M if _opt(plan,'platforms') else 0.0
    for c in plan.get('crossings') or []:
        if not isinstance(c,dict) or not _num(c.get('at_m')):continue
        w=c.get('road_width_m',6);h=(w if _num(w) and w>0 else 6)/2
        if _span_gap(r,c['at_m']-h,c['at_m']+h,at-rear-extra,at+front+extra)<=margin:return False
    return True

def _station_candidates(plan,r,step,margin=.25):
    """[(at, room)]: lead-point positions every `step` m where the whole stopped train and its platform ends stand on one
    straight and no crossing is in the way; room = distance to the nearer end of that window. Sorted, wrapped into the loop."""
    front,rear,_=consist(plan);out={}
    for a,b in _straight_runs(r):
        lo,hi=a+rear+PLATFORM_EXTRA_M,b-front-PLATFORM_EXTRA_M
        if hi<lo-1e-9:continue
        n=max(1,math.floor((hi-lo)/step));spots=[lo+(hi-lo)*k/n for k in range(n+1)] if hi>lo else [lo]
        for at in spots:
            pos=at%r.length if r.kind=='loop' else at
            if r.kind=='loop' and pos>=r.length-1e-6:pos=0.0
            if _crossing_clear(plan,r,pos,front,rear,margin):out[round(pos,3)]=min(at-lo,hi-at)
    return sorted(out.items())

def _cyclic(r,a,b):
    d=abs(a-b);return min(d,r.length-d) if r.kind=='loop' else d

def _spread(C,n,g,L,loop):
    """n positions from candidates C [(at, room)] at least g apart (cyclically on a loop) as close as possible to evenly
    spaced targets, preferring the middle of straights; None when they do not fit. Dynamic programme per target phase."""
    if len(C)<n:return None
    def solve(targets):
        m=len(C);cost=lambda k,j:abs(C[j][0]-targets[k])+.05*max(0.0,30-C[j][1])
        prev=[cost(0,j) for j in range(m)];back=[]
        for k in range(1,n):
            cur=[math.inf]*m;ptr=[-1]*m;best=math.inf;bi=-1;i=0
            for j in range(m):
                while i<m and C[i][0]<=C[j][0]-g+1e-9:
                    if prev[i]<best:best,bi=prev[i],i
                    i+=1
                if bi>=0:cur[j]=best+cost(k,j);ptr[j]=bi
            back.append(ptr);prev=cur
        j=min(range(m),key=prev.__getitem__)
        if prev[j]==math.inf:return None,math.inf
        total=prev[j];picks=[j]
        for ptr in reversed(back):j=ptr[j];picks.append(j)
        out=[C[j][0] for j in reversed(picks)]
        if loop and n>1 and out[-1]-out[0]>L-g+1e-9:return None,math.inf
        return out,total
    if not loop:
        if n==1:return [max(C,key=lambda c:c[1])[0]]
        a,b=C[0][0],C[-1][0];return solve([a+(b-a)*k/(n-1) for k in range(n)])[0]
    best=(None,math.inf)
    for q in range(24):
        phi=L/n*q/24;found=solve([phi+k*L/n for k in range(n)])
        if found[1]<best[1]:best=found
    if best[0] is None:
        count,picks=_max_fit(C,g,L,loop)
        if count>=n:return picks[:n]
    return best[0]

def _max_fit(C,g,L,loop):
    """(count, picks): the most positions at least g apart, greedily from several starts."""
    best=(0,[])
    for s in (C[::max(1,len(C)//60)] if loop else C[:1]):
        picks=[s[0]]
        for c,_ in C:
            if c>=picks[-1]+g-1e-9 and (not loop or c<=s[0]+L-g+1e-9):picks.append(c)
        if len(picks)>best[0]:best=(len(picks),picks)
    return best

def auto_stations(plan,count):
    """A new plan with exactly `count` stations spread as evenly as the straights allow, each placed so the whole stopped
    train and its platform ends stand on straight track clear of crossings. Existing names, doors and dwell are reused in
    distance order; new stations are named "Station N". Raises ValueError with a plain message when they cannot fit."""
    if isinstance(count,bool) or not isinstance(count,int) or count<1:raise ValueError('Ask for at least one station.')
    try:r=_geometry(plan)
    except GEOMETRY_ERRORS as error:raise ValueError('Draw a valid route first: '+str(error)) from None
    loop=r.kind=='loop'
    if not loop and count<2:raise ValueError('A shuttle needs at least two stations, one near each end.')
    t=plan.get('train') if isinstance(plan.get('train'),dict) else {};cars=t.get('cars',1);g=consist_length(plan)+1.0
    step=max(1.0,r.length/400);picks=None
    if plan.get('crossings'):  # first keep a train length from every crossing, so the booms are not down through the stop
        C=_station_candidates(plan,r,step,g);picks=_spread(C,count,g,r.length,loop)
    if picks is None:C=_station_candidates(plan,r,step);picks=_spread(C,count,g,r.length,loop)
    if picks is None:
        fit=_max_fit(C,g,r.length,loop)[0] if C else 0
        if not loop and fit<2:fit=0
        head='No station fits' if fit==0 else f"Only {fit} station{'s fit' if fit!=1 else ' fits'}"
        raise ValueError(f'{head} on straight track with a {cars}-car train; shorten the train or add longer straights.')
    old=_sorted_stations(plan);out=copy.deepcopy(plan);stations=[]
    used={s.get('name') for s in old[:count]};number=0
    for k,at in enumerate(picks):
        if k<len(old):s=dict(old[k])
        else:
            number=max(number,k)+1
            while f'Station {number}' in used:number+=1
            s={'name':f'Station {number}','doors':'left','dwell_s':20};used.add(s['name'])
        s['at_m']=round(at,1);stations.append(s)
    out['stations']=stations;return out

# ---- v2: one-click repairs ---------------------------------------------------------------------------------------
def _move_station(plan,idx,prefer):
    """Nearest position to `prefer` for station idx: straight track first, anywhere else on the track second; at least a
    train length plus 0.5 m from every other station and clear of crossings. None when there is none."""
    r=_geometry(plan);front,rear,_=consist(plan);g=front+rear+.5;L=r.length;loop=r.kind=='loop'
    others=[float(s['at_m']) for i,s in enumerate(plan.get('stations') or []) if i!=idx and isinstance(s,dict) and _num(s.get('at_m'))]
    def ok(at):return all(_cyclic(r,at,o)>=g for o in others) and _crossing_clear(plan,r,at,front,rear)
    near=lambda at:_cyclic(r,at,prefer)
    spots=[c for c,_ in _station_candidates(plan,r,.5) if ok(c)]
    if not spots:
        n=max(2,math.ceil(L/.5));spots=[L*i/n for i in range(n if loop else n+1)]
        spots=[c for c in spots if (loop or rear<=c<=L-front) and ok(c)]
    return round(min(spots,key=near),1) if spots else None

def _move_crossing(plan,idx,start):
    """Nearest position to `start` (0.5 m steps) where the crossing is clear of every stopped train and its platform."""
    r=_geometry(plan);front,rear,_=consist(plan);L=r.length;loop=r.kind=='loop';c=plan['crossings'][idx]
    w=c.get('road_width_m',6);h=(w if _num(w) and w>0 else 6)/2;extra=PLATFORM_EXTRA_M if _opt(plan,'platforms') else 0.0
    stations=[float(s['at_m']) for s in plan.get('stations') or [] if isinstance(s,dict) and _num(s.get('at_m'))]
    def clear(x):return all(_span_gap(r,x-h,x+h,d-rear-extra,d+front+extra)>.5 for d in stations)
    start=min(max(float(start),0.0),L)
    for k in range(math.ceil(L/.5)+1):
        for x in ((start+k*.5,start-k*.5) if k else (start,)):
            if loop:x%=L
            elif not h<=x<=L-h:continue
            if clear(x):return round(x,1)
    return None

def suggest_fix(plan,problem):
    """None, or (label, new_plan): a one-click repair for one validate() entry that makes that problem go away.
    Covers stations on bends or too close, crossings under a stopped train or in a platform, marks past the route end,
    too many trains, too short dwell or warning times, a timetable faster than the round trip and placement overlaps."""
    try:return _suggest(plan,problem)
    except (*GEOMETRY_ERRORS,ZeroDivisionError,AttributeError):return None

def _suggest(plan,problem):
    if not isinstance(plan,dict) or not isinstance(problem,dict):return None
    msg=str(problem.get('message',''));where=str(problem.get('where') or '');m=re.fullmatch(r'(\w+)\[(\d+)\]',where)
    key,idx=(m[1],int(m[2])) if m else (where,None);out=copy.deepcopy(plan)
    if key=='placement':
        found=free_center(plan)
        if not found['moved'] or found['conflicts']:return None
        out['placement']['center']=found['center'];x,y,_=found['center'];return f'Move the line to a free spot ({x:.0f}, {y:.0f})',out
    if key=='train.trains':
        if 'only have one train' in msg:out['train']['trains']=1;return 'Run one train (a shuttle has only one track)',out
        if 'loop holds' in msg:
            r=_geometry(plan);t=plan['train'];headway=t.get('min_headway_m',HEADWAY_M) if _num(t.get('min_headway_m',HEADWAY_M)) else HEADWAY_M
            fit=max(1,int(r.length//(consist_length(plan)+headway)));out['train']['trains']=fit
            return f"Run {fit} train{'s' if fit!=1 else ''}, as many as fit around the loop",out
        return None
    if key=='schedule' and 'one round trip takes' in msg:
        r=Route(to_project(plan,Path('plan.routeplan.json')));minutes=r.frames/r.fps*TIMESCALE/60;every=5*max(1,math.ceil(minutes/5-1e-9))
        out['schedule']['every_minutes']=every;return f'Send a train every {every} game minutes (one round trip takes {minutes:.1f})',out
    if key=='stations' and idx is not None:
        s=out['stations'][idx];label=s.get('name') or f'Station {idx+1}'
        if 'too short for the doors' in msg:
            s['dwell_s']=math.ceil(DOOR_CYCLE_S);return f"Stop {s['dwell_s']} s at {label} so the doors can open and close",out
        if any(t in msg for t in ('is on a bend','apart','same place','route is only')):
            L=length(plan);at=float(s['at_m']) if _num(s.get('at_m')) else 0.0;at=min(max(at,0.0),L)
            new=_move_station(plan,idx,at)
            if new is None:return None
            s['at_m']=new;out['stations']=_sorted_stations(out)
            verb='Slide' if 'bend' in msg else 'Move'
            return f"{verb} {label} to {new:.1f} m"+(' (straight track)' if 'bend' in msg else ''),out
        return None
    if key=='crossings' and idx is not None:
        c=out['crossings'][idx]
        if 'warning time' in msg:c['warning_s']=max(15,BOOM_TRAVEL_S);return f"Warn {c['warning_s']:g} s before trains reach crossing {idx+1}",out
        if any(t in msg for t in ('under the train','inside the platform','route is only')):
            new=_move_crossing(plan,idx,c['at_m'])
            if new is None:return None
            c['at_m']=new;return f'Move crossing {idx+1} to {new:.1f} m, clear of the stopped trains',out
        return None
    if key=='signals' and idx is not None and 'route is only' in msg:
        L=length(plan);v=round(min(max(float(out['signals'][idx]),0.0),max(0.0,L-1)),1);out['signals'][idx]=v
        return f'Move signal {idx+1} to {v:.1f} m, inside the route',out
    if key=='speed_zones' and idx is not None and 'route is only' in msg:
        L=math.floor(length(plan)*10)/10;z=out['speed_zones'][idx];z['to_m']=round(min(z['to_m'],L),1);z['from_m']=round(min(max(z['from_m'],0.0),z['to_m']-1),1)
        return f'Trim slow zone {idx+1} to end at {z["to_m"]:.1f} m',out
    return None

# ---- v2: templates and project import ------------------------------------------------------------------------------
TEMPLATES=(('oval','Oval','Two long straights joined by half circles: the simplest loop, room for stations on both sides.'),
    ('rounded_rectangle','Rounded rectangle','A wide loop with four rounded corners, like the default plan.'),
    ('l_shape','L-shape','A loop bent round a corner block, with straights of different lengths.'),
    ('long_straight','Long straight','A D-shaped loop with one very long straight for several stations in a row.'),
    ('shuttle','Shuttle line','A single track the train runs out and back on, with a gentle bend; stations at both ends.'))

def _template_shape(tid,s):
    """(closed, points, corner radius) of a template at scale s."""
    def P(*xy):return [[round(x*s,2),round(y*s,2),0] for x,y in xy]
    if tid=='oval':return True,P((-90,-35),(90,-35),(90,35),(-90,35)),round(35*s,2)
    if tid=='rounded_rectangle':return True,P((-100,-40),(100,-40),(100,40),(-100,40)),round(25*s,2)
    if tid=='l_shape':return True,P((0,0),(240,0),(240,90),(110,90),(110,200),(0,200)),round(20*s,2)
    if tid=='long_straight':return True,P((-160,0),(160,0),(160,70),(80,120),(-80,120),(-160,70)),round(30*s,2)
    if tid=='shuttle':return False,P((0,0),(220,0),(340,60)),round(40*s,2)
    raise ValueError(f'Unknown template {tid!r}; choose one of: '+', '.join(t[0] for t in TEMPLATES))

def templates():
    """[{id, name, description}] of the starting shapes from_template() can make."""
    return [{'id':i,'name':n,'description':d} for i,n,d in TEMPLATES]

def from_template(template_id,name='MyLine',cars=2,stations=2,trains=1):
    """A valid plan (no validate errors) of the template, scaled up until the train fits every station on straight track
    and every train fits around the loop. A shuttle gets at least two stations and always one train."""
    if not isinstance(name,str) or not NAME.fullmatch(name):raise ValueError('Give the line a name of 1-48 letters, numbers, spaces, - or _.')
    for value,label in ((cars,'cars per train'),(stations,'stations'),(trains,'trains')):
        if isinstance(value,bool) or not isinstance(value,int) or not 1<=value<=16:raise ValueError(f'Number of {label} must be a whole number from 1 to 16.')
    closed,_,_=_template_shape(template_id,1.0)
    if not closed:stations,trains=max(2,stations),1
    last=None
    for attempt in range(16):
        closed,points,radius=_template_shape(template_id,1.25**attempt);plan=new_plan(name)
        plan.update(closed=closed,points=points,corner_radius_m=radius,crossings=[],stations=[]);plan['train'].update(cars=cars,trains=trains)
        try:plan=auto_stations(plan,stations)
        except ValueError as error:last=str(error);continue
        errors=[p['message'] for p in validate(plan,operations=False) if p['severity']=='error']
        if not errors:return plan
        last=errors[0]
    raise ValueError(f'The {template_id} template cannot fit {stations} stations and {trains} train(s) of {cars} cars: {last}')

def import_project(path_or_config):
    """A best-effort plan from an object-project JSON (path or dict): route, stations, crossings, signals, train, speeds,
    timetable, options, depot, slow zones and banking; placement from the build's object-plan.json when there is one.
    Unknown keys are ignored. Raises ValueError when it is not an object project."""
    base=None
    if isinstance(path_or_config,dict):config=copy.deepcopy(path_or_config)
    else:
        base=Path(path_or_config).resolve()
        try:config=json.loads(base.read_text(encoding='utf-8-sig'))
        except FileNotFoundError:raise ValueError(f'The project file does not exist: {base}') from None
        except (ValueError,UnicodeDecodeError):raise ValueError(f'{base.name} is not a JSON file.') from None
    if not isinstance(config,dict) or not any(k in config for k in ('path_m','radius_m','route_type')) or not ('source' in config and 'body' in config):
        raise ValueError('This is not an object project: it needs a route (path_m) and a train (source and body).')
    folder=base.parent if base else Path.cwd()
    try:r=Route(config)
    except (ValueError,TypeError,KeyError) as error:raise ValueError('The project route is invalid: '+str(error)) from None
    stem=re.sub(r'(\.project)?\.json$','',base.name,flags=re.I) if base else 'Imported'
    name=re.sub('[^A-Za-z0-9 _-]','',str(config.get('name') or stem)).strip()[:48];name=name if name and name[0].isalnum() else 'Imported'
    plan=new_plan(name);closed=r.kind=='loop'
    if r.points and config.get('path_m'):
        points=[[float(v) for v in p] for p in config['path_m']]
        if closed and len(points)>1 and points[0]==points[-1]:points.pop()
        scale=1.0
    else:
        points=[[round(r.radius*math.cos(math.tau*k/32),3),round(r.radius*math.sin(math.tau*k/32),3),0.0] for k in range(32)]
        scale=Route({'path_m':points,'route_type':'loop'}).length/r.length
    names=config.get('station_names') or []
    stations=[{'at_m':round(a*scale,2),'name':names[i] if i<len(names) and isinstance(names[i],str) else f'Station {i+1}','doors':r.station_doors[i],'dwell_s':r.station_dwell[i]}
              for i,a in enumerate(r.stations)]
    crossings=[{k:c[k] for k in ('at_m','warning_s','road_width_m') if k in c} for c in config.get('crossings') or [] if isinstance(c,dict)]
    raw=config.get('signals');signals='none' if raw is None else list(raw['positions_m']) if isinstance(raw,dict) and raw.get('positions_m') else 'auto'
    source=Path(str(config['source']));source=source if source.is_absolute() else (folder/source).resolve()
    train={'source':str(source),'body':list(config.get('body') or []),'doors':list(config.get('doors') or []),'wheels':list(config.get('wheels') or []),
        'cars':int(config.get('car_count',1)),'trains':int(config.get('trains',1)) if closed else 1,'coupler_gap_m':config.get('coupler_gap_m',1.0)}
    if 'min_headway_m' in config:train['min_headway_m']=config['min_headway_m']
    commuters=config.get('commuters') if isinstance(config.get('commuters'),dict) else {}
    options={**OPTION_DEFAULTS,'track':'track' in config,'platforms':'platforms' in config,'lights':'lights' in config,
        'flashers':any(c.get('flashers') for c in config.get('crossings') or [] if isinstance(c,dict)) if crossings else True,
        'sounds':bool(config.get('sound_events',True)),'commuters':int(commuters.get('per_platform',0)),'moving_collision':bool(config.get('moving_collision')),
        'ground':config['ground'] if isinstance(config.get('ground'),dict) else bool(config.get('ground'))}
    plan.update(closed=closed,points=points,corner_radius_m=config.get('corner_radius_m') if r.points else 0,stations=stations,crossings=crossings,signals=signals,
        train=train,speed_m_s=config.get('speed_m_s',8),max_accel_m_s2=config.get('max_accel_m_s2') or 1.0,max_lateral_m_s2=config.get('max_lateral_m_s2'),
        schedule=config.get('schedule'),options=options)
    if config.get('bank_max_deg'):
        plan['bank_max_deg']=min(MAX_BANK_DEG,float(config['bank_max_deg']))
        if 'bank_speed_m_s' in config:plan['bank_speed_m_s']=config['bank_speed_m_s']
    if config.get('speed_limits'):plan['speed_zones']=[{k:z[k] for k in ('from_m','to_m','speed_m_s') if k in z} for z in config['speed_limits'] if isinstance(z,dict)]
    depot=config.get('depot')
    if isinstance(depot,dict) and closed:
        plan['depot']={'points':[[float(v) for v in p] for p in depot.get('path_m') or []],'from_station':depot.get('from_station',0),
            **{k:depot[k] for k in ('slot_gap_m','junction_m') if k in depot}}
    else:plan['depot']=None
    staged=(folder/str(config.get('output') or '')).resolve()/'object-plan.json' if config.get('output') else None
    try:
        info=json.loads(staged.read_text(encoding='utf-8')) if staged and staged.is_file() else None
        if info:plan['placement'].update(identifier=info['identifier'],cell=info['cell'],center=[float(v) for v in info['center']],source_plugin=Path(info['source_plugin']).name)
    except (ValueError,KeyError,TypeError):pass
    return plan

# ---- v2: heights and the depot spur -----------------------------------------------------------------------------
def grades(plan,step_m=5.0):
    """[(at_m, grade_percent)] every step_m metres, signed (positive climbs in the travel direction); [] when flat or invalid."""
    if not isinstance(plan,dict) or not _sloped(plan):return []
    try:r=_geometry(plan)
    except GEOMETRY_ERRORS:return []
    n=max(1,math.ceil(r.length/max(float(step_m),.1)));out=[]
    for i in range(n+1):
        d=r.length*i/n;a,_=r.raw_point(d-1.0);b,_=r.raw_point(d+1.0);run=math.hypot(b[0]-a[0],b[1]-a[1])
        out.append((round(d,2),round((b[2]-a[2])/run*100,3) if run>1e-9 else 0.0))
    return out

def depot_polyline(plan):
    """(x, y, z) along the rounded depot spur, junction point first; [] when there is no valid depot."""
    depot=plan.get('depot') if isinstance(plan,dict) else None
    if not isinstance(depot,dict) or not plan.get('closed',True):return []
    from object_route import depot_spur
    try:
        r=Route(_route_config(plan));front,_,_=consist(plan)
        raw={'path_m':[[float(v) for v in p] for p in depot.get('points') or []],'from_station':depot.get('from_station',0),**{k:depot[k] for k in ('slot_gap_m','junction_m') if k in depot}}
        return [tuple(float(v) for v in p) for p in depot_spur(r,raw,front)['points']]
    except (*GEOMETRY_ERRORS,ZeroDivisionError):return []

# ---- v2: reading a train .blend ------------------------------------------------------------------------------------
SCAN_VERSION=1;SCAN_CACHE=ROOT/'cache'/'blend-scans'

def _natural(name):return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)',name)]

def guess_roles(meshes):
    """scan_blend's result from [{name, size_m, center_m}]: names with wheel/bogie, door or body decide first; otherwise
    wheels are two or more similar small round meshes low down, doors thin flat meshes on a side, the body the rest."""
    items=[{'name':str(m['name']),'size_m':[round(float(v),4) for v in m['size_m']],'center_m':[round(float(v),4) for v in m['center_m']]} for m in meshes]
    roles={'body':[],'doors':[],'wheels':[]};left=[]
    for m in items:
        n=m['name'].lower()
        if 'wheel' in n or 'bogie' in n:roles['wheels'].append(m)
        elif 'door' in n:roles['doors'].append(m)
        elif 'body' in n:roles['body'].append(m)
        else:left.append(m)
    volume=lambda m:max(m['size_m'][0],1e-3)*max(m['size_m'][1],1e-3)*max(m['size_m'][2],1e-3)
    if not roles['body'] and left:big=max(left,key=volume);roles['body'].append(big);left.remove(big)
    def box(ms):
        if not ms:return [0,0,0],[0,0,0]
        return ([min(m['center_m'][i]-m['size_m'][i]/2 for m in ms) for i in range(3)],[max(m['center_m'][i]+m['size_m'][i]/2 for m in ms) for i in range(3)])
    lo,hi=box(roles['body']);size=[b-a for a,b in zip(lo,hi)];blen=max(size[0],size[1]) or 1.0
    roundish=[m for m in left if sorted(m['size_m'])[1]>=.8*sorted(m['size_m'])[2]>0 and max(m['size_m'])<=.25*blen and m['center_m'][2]<=lo[2]+.3*(hi[2]-lo[2])]
    def similar(a,b):return all(abs(x-y)<=.1*max(x,y,1e-6) for x,y in zip(sorted(a['size_m']),sorted(b['size_m'])))
    for m in roundish:
        if sum(similar(m,o) for o in roundish)>=2:roles['wheels'].append(m);left.remove(m)
    axis=0 if size[0]<size[1] else 1;mid=(lo[axis]+hi[axis])/2;half=max(size[axis]/2,1e-3)
    for m in list(left):
        s=sorted(m['size_m'])
        if s[0]<=.5*s[2] and s[2]<=.5*blen and abs(m['center_m'][axis]-mid)>=.3*half:roles['doors'].append(m);left.remove(m)
    roles['body']+=left;lo,hi=box(roles['body'])
    return {'meshes':items,'roles':{k:sorted((m['name'] for m in v),key=_natural) for k,v in roles.items()},'car_length_m':round(max(hi[0]-lo[0],hi[1]-lo[1]),3)}

def scan_blend(path,emit=None):
    """Mesh objects of a .blend (world-space size and centre in metres, 1 Blender unit = 1 m) and guessed train roles:
    {meshes, roles: {body, doors, wheels}, car_length_m}. Runs Blender headless once per file content; results are cached
    under cache/blend-scans by file hash. Raises ValueError with a plain message."""
    emit=emit or (lambda line:None);path=Path(str(path)) if path else None
    if path is None or not path.is_file():raise ValueError(f'The train file does not exist: {path}')
    if path.suffix.lower()!='.blend':raise ValueError(f'{path.name} is not a .blend file.')
    from pipeline import read_json,CONFIG,digest,run,PipelineError
    from installation import write
    key=digest(path);hit=SCAN_CACHE/f'{key}-v{SCAN_VERSION}.json'
    if hit.is_file():
        try:return json.loads(hit.read_text(encoding='utf-8'))
        except ValueError:pass
    blender=(read_json(CONFIG) if CONFIG.is_file() else {}).get('blender')
    if not blender or not Path(blender).is_file():raise ValueError('Blender is not configured: set "blender" in config.json (python pipeline.py doctor shows what is missing).')
    work=SCAN_CACHE/'work';work.mkdir(parents=True,exist_ok=True);out=work/f'{key}.json';out.unlink(missing_ok=True)
    emit(f'Reading the meshes in {path.name} with Blender...')
    try:run([blender,'--background','--factory-startup','--python-exit-code','1','--python',ROOT/'blender_scan_meshes.py','--',path.resolve(),out],work,'scan-'+key[:12],emit,timeout=180)
    except PipelineError as error:raise ValueError(f'Blender could not read {path.name}: {error}') from None
    try:meshes=json.loads(out.read_text(encoding='utf-8'))['meshes']
    except (OSError,ValueError,KeyError):raise ValueError(f'Blender did not report the meshes of {path.name}; see {work}.') from None
    if not meshes:raise ValueError(f'{path.name} has no mesh objects.')
    result=guess_roles(meshes);write(hit,json.dumps(result,indent=2).encode('utf-8'));out.unlink(missing_ok=True)
    return result

# ---- v2: placement against what is already in the cell ---------------------------------------------------------------
FOOTPRINT_MARGIN_M=8.0;DEMO_PLUGIN='FAPTrainDemo.esp';GROUND_BASE=0x12DC30;DEMO_MARGIN_UNITS=140.0;SEARCH_STEP_UNITS=1000;SEARCH_RINGS=120
_CACHE={}

def _game_root(game=None):
    if game is not None:return Path(game)
    from pipeline import game_directory
    return game_directory()

def _cached(path,make):
    """make(path), remembered until the file's size or modification time changes."""
    st=Path(path).stat();stamp=(st.st_mtime_ns,st.st_size);hit=_CACHE.get(str(path))
    if hit and hit[0]==stamp:return hit[1]
    value=make(Path(path));_CACHE[str(path)]=(stamp,value);return value

def _plugin_info(path):
    """{'cells': {editor id: (file, object id)}, 'refs': [{cell, kind, box, point, edid}]}; form IDs resolved to the defining
    file so cells match across plugins. Boxes are plan-view game units: base OBND rotated and scaled, vanilla floor tiles
    512 x XSCL, markers and actors without bounds a point."""
    import struct
    from game_test.plugin_records import records
    items=list(records(path));header=items[0] if items and items[0].signature==b'TES4' else None
    masters=[v.rstrip(b'\0').decode('utf-8','replace').lower() for k,v in header.subs() if k==b'MAST'] if header else [];own=path.name.lower()
    def resolve(fid):i=fid>>24;return (masters[i] if i<len(masters) else own,fid&0xFFFFFF)
    bounds={};cells={};refs=[]
    for r in items:
        if r.signature==b'CELL':cells[r.editor_id.lower()]=resolve(r.form_id)
        elif r.signature not in (b'REFR',b'ACHR',b'TES4'):
            obnd=dict(r.subs()).get(b'OBND',b'')
            if len(obnd)==12:bounds[resolve(r.form_id)]=(r.signature.decode().lower(),struct.unpack('<6h',obnd))
    for r in items:
        if r.signature not in (b'REFR',b'ACHR'):continue
        f=dict(r.subs());data=f.get(b'DATA',b'')
        if len(data)<24:continue
        x,y,z,_,_,rz=struct.unpack('<6f',data[:24])
        cell=next((resolve(int.from_bytes(bytes.fromhex(label),'little')) for label,kind in reversed(r.groups) if kind in (6,8,9)),None)
        base=resolve(struct.unpack('<I',f[b'NAME'])[0]) if len(f.get(b'NAME',b''))==4 else None
        scale=struct.unpack('<f',f[b'XSCL'])[0] if len(f.get(b'XSCL',b''))==4 else 1.0;kind='point';box=(x,y,x,y)
        if base==('fallout4.esm',GROUND_BASE):kind='ground';h=256*scale;box=(x-h,y-h,x+h,y+h)
        elif base in bounds:
            kind,(a,b,_,c,d,_)=bounds[base];co,si=math.cos(-rz),math.sin(-rz)
            pts=[(x+u*scale*co-v*scale*si,y+u*scale*si+v*scale*co) for u in (a,c) for v in (b,d)]
            box=(min(p[0] for p in pts),min(p[1] for p in pts),max(p[0] for p in pts),max(p[1] for p in pts))
        refs.append({'cell':cell,'kind':kind,'box':box,'point':(x,y,z),'edid':r.editor_id})
    return {'cells':cells,'refs':refs}

def _box_of(points_m,center,margin_m):
    xs=[p[0] for p in points_m];ys=[p[1] for p in points_m];cx,cy=float(center[0]),float(center[1])
    return ('box',((min(xs)-margin_m)*UNITS+cx,(min(ys)-margin_m)*UNITS+cy,(max(xs)+margin_m)*UNITS+cx,(max(ys)+margin_m)*UNITS+cy))

def _margin(ground):
    if isinstance(ground,dict):return max(FOOTPRINT_MARGIN_M,float(ground.get('margin_m',10)))
    return max(FOOTPRINT_MARGIN_M,10.0) if ground else FOOTPRINT_MARGIN_M

def _own_box(plan):
    """The line's plan-view box in game units relative to its centre: rounded route and depot corners plus the platform /
    ground margin. None when the geometry is invalid."""
    pts=[(x,y) for x,y,_ in polyline(plan,2.0)]
    if not pts:return None
    depot=plan.get('depot')
    if isinstance(depot,dict):pts+=[(float(p[0]),float(p[1])) for p in depot.get('points') or [] if isinstance(p,(list,tuple)) and len(p)>=2 and all(_num(v) for v in p[:2])]
    return _box_of(pts,(0,0),_margin(_opt(plan,'ground')))[1]

_BUILDS={'at':-1e9,'paths':[]}
def _known_build_shape(plugin):
    """Footprint of an installed FAPObj plugin from the build that staged it (object-plan.json whose plugin hash matches
    the installed file): its route and depot corners plus margin around its centre. None when no build is known."""
    import time
    from pipeline import digest
    if time.monotonic()-_BUILDS['at']>60:
        found=[]
        for base in (ROOT/'object-projects',ROOT/'route-plans',ROOT/'test-output'):
            if base.is_dir():found+=list(base.glob('*/object-plan.json'))+list(base.glob('*/*/object-plan.json'))
        _BUILDS.update(at=time.monotonic(),paths=found)
    installed=None
    for path in _BUILDS['paths']:
        try:
            info=_cached(path,lambda p:{k:v for k,v in json.loads(p.read_text(encoding='utf-8')).items() if k in ('plugin','plugin_sha256','config_path','center','ground')})
            if Path(info['plugin']).name.lower()!=plugin.name.lower():continue
            installed=installed or digest(plugin)
            if info.get('plugin_sha256')!=installed:continue
            config=json.loads(Path(info['config_path']).read_text(encoding='utf-8-sig'))
            pts=[p[:2] for p in config.get('path_m') or []]+[p[:2] for p in (config.get('depot') or {}).get('path_m') or []]
            if not pts:r=float(config.get('radius_m',100));pts=[(-r,-r),(r,r)]
            return _box_of(pts,info['center'],_margin(info.get('ground') or config.get('ground')))
        except (OSError,ValueError,KeyError,TypeError,IndexError):continue
    return None

def _union(boxes):
    return ('box',(min(b[0] for b in boxes),min(b[1] for b in boxes),max(b[2] for b in boxes),max(b[3] for b in boxes))) if boxes else None

def _others(plan,game=None):
    """[(plugin, shape, label)] for what else stands in the plan's cell: installed FAPObj_*.esp routes other than this one
    (known build, else their placed references), FAPTrainDemo.esp (a circle around its markers) and the source plugin's
    own references (its floor tiles only when this line brings its own ground). Missing plugins are skipped."""
    p=plan['placement'];data=_game_root(game)/'Data'
    try:src=_cached(data/p['source_plugin'],_plugin_info)
    except (OSError,ValueError,KeyError,IndexError):return []
    cell=src['cells'].get(str(p['cell']).lower())
    if cell is None:return []
    out=[];own=f"fapobj_{p['identifier']}.esp".lower()
    names=sorted(q.name for q in data.glob('FAPObj_*.esp') if q.name.lower()!=own)+([DEMO_PLUGIN] if (data/DEMO_PLUGIN).is_file() else [])
    for name in names:
        try:refs=[r for r in _cached(data/name,_plugin_info)['refs'] if r['cell']==cell]
        except (OSError,ValueError,KeyError,IndexError):continue
        if not refs:continue
        if name==DEMO_PLUGIN:
            xs=[r['point'][0] for r in refs];ys=[r['point'][1] for r in refs];cx,cy=(min(xs)+max(xs))/2,(min(ys)+max(ys))/2
            radius=max(math.hypot(r['point'][0]-cx,r['point'][1]-cy) for r in refs)+DEMO_MARGIN_UNITS
            out.append((name,('circle',(cx,cy,radius)),'the demo train circle'));continue
        shape=_known_build_shape(data/name)
        if shape is None:
            solid=[r['box'] for r in refs if r['kind'] in ('stat','ground')] or [r['box'] for r in refs if r['kind']!='point'] or [r['box'] for r in refs]
            shape=_union(solid)
        out.append((name,shape,f'the {name[7:-4]} line'))
    ground=bool(_opt(plan,'ground'))
    for r in src['refs']:
        if r['cell']==cell and (ground or r['kind']!='ground'):out.append((p['source_plugin'],('box',r['box']),'floor tile' if r['kind']=='ground' else (r['edid'] or 'an object')))
    return out

def _hits(box,shape):
    x0,y0,x1,y1=box
    if shape[0]=='box':a,b,c,d=shape[1];return a<x1 and c>x0 and b<y1 and d>y0
    cx,cy,r=shape[1];dx=max(x0-cx,0,cx-x1);dy=max(y0-cy,0,cy-y1);return dx*dx+dy*dy<r*r

def _conflicts(box,others):
    found={}
    for plugin,shape,label in others:
        if _hits(box,shape):found.setdefault(plugin,[]).append(label)
    out=[]
    for plugin,labels in found.items():
        if len(labels)==1:reason=f'{labels[0]} overlaps this line'
        else:
            tiles=labels.count('floor tile');reason=f'{len(labels)} of its placed objects overlap this line'
            if tiles:reason+=f' ({tiles} floor tiles: turn Ground off to build on that floor)'
        if labels==['floor tile']:reason+=' (turn Ground off to build on that floor)'
        out.append({'plugin':plugin,'reason':reason})
    return out

def placement_conflicts(plan,game=None):
    """[{plugin, reason}]: things already placed in the plan's cell whose footprint overlaps this line at its current
    centre. Reads the installed plugins under <game>/Data (default: the configured game); tolerates missing ones."""
    try:
        box=_own_box(plan);cx,cy,_=(float(v) for v in plan['placement']['center'])
        if box is None:return []
        return _conflicts((box[0]+cx,box[1]+cy,box[2]+cx,box[3]+cy),_others(plan,game))
    except (*GEOMETRY_ERRORS,AttributeError):return []

def free_center(plan,game=None):
    """{center, moved, conflicts}: the current centre when nothing overlaps there, else the nearest free centre on a
    SEARCH_STEP_UNITS grid searched outward (same z). moved is False (with the conflicts) when nothing nearby is free."""
    try:center=[float(v) for v in plan['placement']['center']];box=_own_box(plan);others=_others(plan,game) if box else []
    except (*GEOMETRY_ERRORS,AttributeError):return {'center':list((plan.get('placement') or {}).get('center') or [0,0,0]),'moved':False,'conflicts':[]}
    cx,cy,cz=center
    def shifted(x,y):return (box[0]+x,box[1]+y,box[2]+x,box[3]+y)
    now=_conflicts(shifted(cx,cy),others) if box else []
    if not now:return {'center':center,'moved':False,'conflicts':[]}
    R=SEARCH_RINGS;spots=sorted(((i,j) for i in range(-R,R+1) for j in range(-R,R+1)),key=lambda q:(q[0]*q[0]+q[1]*q[1],q))
    for i,j in spots:
        x,y=cx+i*SEARCH_STEP_UNITS,cy+j*SEARCH_STEP_UNITS;b=shifted(x,y)
        if not any(_hits(b,shape) for _,shape,_ in others):return {'center':[float(round(x)),float(round(y)),cz],'moved':True,'conflicts':[]}
    return {'center':center,'moved':False,'conflicts':now}

def cli(argv=None):
    """`new PATH` writes a default plan (never overwrites); `check PATH` validates and summarises one."""
    import argparse
    parser=argparse.ArgumentParser(prog='route_plan.py',description='Create or check a train route plan.');commands=parser.add_subparsers(dest='command',required=True)
    commands.add_parser('new',help='Write a default plan (refuses to overwrite)').add_argument('path',type=Path)
    commands.add_parser('check',help='Validate a plan and summarise it').add_argument('path',type=Path)
    args=parser.parse_args(argv)
    if args.command=='new':
        if args.path.exists():raise SystemExit(f'{args.path} already exists')
        stem=args.path.name.split('.')[0];plan=new_plan(stem if NAME.fullmatch(stem) else 'MyLine');save(plan,args.path)
        return {'status':'created','path':str(args.path),'problems':validate(plan)}
    plan=load(args.path);result=summary(plan);result['problems']=validate(plan)
    result['status']='errors' if any(p['severity']=='error' for p in result['problems']) else 'ok';return result

if __name__=='__main__':
    result=cli();print(json.dumps(result,indent=2,default=str));sys.exit(1 if result.get('status')=='errors' else 0)
