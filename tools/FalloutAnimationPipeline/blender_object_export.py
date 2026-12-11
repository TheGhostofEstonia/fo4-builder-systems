"""Bake a configurable rigid-part mechanism to a synchronized cyclic FO4 NIF.

A project describes one vehicle (top-level body/doors/wheels, optionally repeated with
car_count) or a consist in `cars`. Each car has its own motion node following the route
behind the lead point; bogies get their own nodes and the car body rides on the chord
between them. Optional moving collision copies the keyframed AnimStatic body layout of
the vanilla Institute PowerLiftMiniCart01 cart.
"""
from pathlib import Path
import argparse,json,math,os,shutil,struct,sys,tempfile
import bpy,addon_utils
from mathutils import Vector,Quaternion
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
from pipeline import nifly_directory
from installation import write
sys.path.insert(0,str(nifly_directory()))
from object_route import Route,timeline,signal_layout,signal_states,crossing_layout,crossing_states,boom_motion,key_frames,runs,BOOM_TRAVEL_S,CROSSING_CLEAR_S
from object_route import light_settings,light_states,flasher_plan,crossing_active,depot_plan,depot_position,journey_pose,FLASHER_KEY_CAP

HAVOK_SCALE=69.99125
# hknpMotionCinfo of PowerLiftMiniCart01.nif's animated Cart01 body: no motion properties,
# zero inverse mass and inertia (keyframed). Only the centre of mass (+0x30) is replaced.
KEYFRAMED_CINFO=bytes.fromhex('ffff0100000000000000803ff0ff7f5ff0ff7f5f00000000000000000000000000000000000000000000000000000000'
    'ca151b359e902f3f36ef20400000000000000000000000002dbdbb33ffff7f3f'
    '0000000000000000000000000000000000000000000000000000000000000000')
assert len(KEYFRAMED_CINFO)==0x70
ANIM_STATIC_LAYER=2
SYNC_ON_UPDATE=128
# Static platform bodies copy the BlenderAutoCollision layout (read back from its exports): collision object flags 0 on the
# BSFadeNode root, body 0, static motion, layer 1 (STATIC), its default material bytes, hknpCompressedMeshShape.
STATIC_LAYER=1
STATIC_FLAGS=0
STATIC_BODY_PROPS=bytes.fromhex('00ff003f003fcc3e01024c3deeff7f7f')
PLATFORM_DEFAULTS={'height_m':1.1,'edge_offset_m':1.6,'width_m':4.0}
SIGNAL_SIDE_M=2.4;LAMP_ON_Y=-.18;LAMP_OFF_Y=0.0;LAMP_Z={'Red':3.75,'Green':3.25}
CROSSING_SIDE_M=3.0;BOOM_HEIGHT_M=1.0;BOOM_UP=math.radians(85)

def car_specs(config,parts):
    """Normalize the project's vehicle description into a list of cars."""
    def bogie_list(entry):
        return [dict(meshes=list(b.get('meshes',[])),wheels=list(b.get('wheels',[])),offset_m=float(b['offset_m'])) for b in entry.get('bogies',[])]
    if config.get('cars'):
        cars=[dict(body=list(c.get('body',[])),doors=list(c.get('doors',[])),doors_right=list(c.get('doors_right',[])),wheels=list(c.get('wheels',[])),
            bogies=bogie_list(c),collision=list(c.get('collision',c.get('body',[]))),offset_m=c.get('offset_m'),pivot_m=c.get('pivot_m')) for c in config['cars']]
    else:
        template=dict(body=list(config.get('body',[])),doors=list(config.get('doors',[])),doors_right=list(config.get('doors_right',[])),
            wheels=list(config.get('wheels',[])),bogies=bogie_list(config),collision=list(config.get('collision',config.get('body',[]))),offset_m=None,pivot_m=config.get('pivot_m'))
        cars=[dict(template) for _ in range(int(config.get('car_count',1)))]
    if not cars or any(not c['body'] for c in cars):raise ValueError('Every car needs at least one body mesh')
    gap=float(config.get('coupler_gap_m',1.0));units=float(config.get('source_units_per_meter',1));offset=0.0
    for index,car in enumerate(cars):
        ys=[v[1]+parts[n]['pivot'][1] for n in car['body'] for v in parts[n]['vertices']]
        car['length_m']=(max(ys)-min(ys))/float(config.get('units_per_meter',70))
        if car['offset_m'] is None:
            spacing=config.get('car_spacing_m')
            car['offset_m']=index*float(spacing) if spacing else offset
        offset=car['offset_m']+car['length_m']+gap
        if car['pivot_m'] is None and len(car['bogies'])>=2:car['pivot_m']=sum(abs(b['offset_m']) for b in car['bogies'])/len(car['bogies'])
        car['pivot_m']=float(car['pivot_m'] or 0)
    return cars

def train_settings(config,route):
    """Opt-in `trains` (several consists evenly spaced in time on one loop) and `min_headway_m`."""
    count=config.get('trains',1)
    if isinstance(count,bool) or not isinstance(count,(int,float)) or count!=int(count) or count<1:raise ValueError('trains must be a whole number >= 1')
    count=int(count);headway=float(config.get('min_headway_m',10))
    if not math.isfinite(headway) or headway<0:raise ValueError('min_headway_m must be finite and >= 0')
    if count>1 and route.kind!='loop':raise ValueError(f'trains={count} needs a loop route; a shuttle runs on single track, so only one train can use it')
    if count>64:raise ValueError('Limit trains to 64')
    return count,headway

def train_phase(route,frame,train,count):
    """Train k runs k/count of a cycle ahead; train 1 samples the exact legacy frame."""
    return frame if train==0 else (frame+train*route.frames/count)%route.frames

def check_headway(route,count,front,rear,limit):
    """Smallest along-route gap from a train's front to the rear of the train ahead, over every frame."""
    worst=(math.inf,0,0)
    for frame in range(route.frames+1):
        d=[route.sample(train_phase(route,frame,k,count))['distance'] for k in range(count)]
        for k in range(count):
            gap=(d[(k+1)%count]-d[k])%route.length-front-rear
            if gap<worst[0]:worst=(gap,frame,k)
    gap,frame,k=worst
    if gap<limit:raise ValueError(f'Train {k+1} comes within {gap:.2f} m of train {(k+1)%count+1} at frame {frame} '
                                  f'({frame/route.fps:.2f} s); min_headway_m is {limit:g}. Use fewer trains, a longer loop or a shorter consist.')
    return gap

TRACK_DEFAULTS={'gauge_m':1.435,'sleeper_spacing_m':.6,'rail_width_m':.07,'rail_height_m':.15,'sleeper_length_m':2.6,
    'sleeper_width_m':.25,'sleeper_height_m':.15,'segment_m':1.0,'uv_repeat_m':2.0}
TRACK_CHUNK=6000

def track_settings(config):
    raw=config['track']
    if not isinstance(raw,dict):raise ValueError('track must be an object such as {"gauge_m": 1.435}')
    unknown=sorted(set(raw)-set(TRACK_DEFAULTS))
    if unknown:raise ValueError('Unknown track settings: '+', '.join(unknown))
    s={k:float(raw.get(k,v)) for k,v in TRACK_DEFAULTS.items()}
    if not all(math.isfinite(v) and v>0 for v in s.values()):raise ValueError('Track dimensions must be finite and positive')
    if s['sleeper_length_m']<s['gauge_m']+s['rail_width_m']:raise ValueError('sleeper_length_m must span both rails (gauge_m + rail_width_m)')
    return s

def track_geometry(route,s,u,base,quaternion_of):
    """Rails and sleepers along the whole route. `base(d)` gives the world rail-top centre (units).
    Returns [(name, vertices, faces, per-face UVs)], chunked to stay inside NIF vertex limits."""
    closed=route.kind=='loop';L=route.length;segments=max(8,math.ceil(L/s['segment_m']));h=L/segments/2
    def frame(d):
        a,_=route.point(d-h);b,_=route.point(d+h);dx,dy,dz=(y-x for x,y in zip(a,b));run=math.hypot(dx,dy)
        yaw=math.atan2(dy,dx)-math.pi/2 if run>1e-9 else route.point(d)[1]
        return base(d),quaternion_of({'yaw':yaw,'pitch':math.atan2(dz,run) if run>1e-9 else 0.0,'bank':route.pose(d)['bank']})
    def place(origin,q,x,y,z):return list(origin+q@Vector((x*u,y*u,z*u)))
    w,t=s['rail_width_m']/2,s['rail_height_m'];ring=[(-w,0),(w,0),(w,-t),(-w,-t)];perimeter=[0,2*w,2*w+t,4*w+t,4*w+2*t]
    rings=segments if closed else segments+1;frames=[frame(L*i/segments) for i in range(rings)];shapes=[]
    for side,label in ((-1,'Rail_L'),(1,'Rail_R')):
        cx=side*s['gauge_m']/2
        for chunk,start in enumerate(range(0,segments,TRACK_CHUNK)):
            stop=min(segments,start+TRACK_CHUNK);lookup={};vertices=[]
            # A loop's last ring reuses the first ring's position, so the rails close without a gap.
            for i in range(start,stop+1):
                lookup[i]=len(vertices);origin,q=frames[i%rings];vertices+=[place(origin,q,cx+x,0,z) for x,z in ring]
            faces=[];uvs=[]
            for i in range(start,stop):
                va,vb=L*i/segments/s['uv_repeat_m'],L*(i+1)/segments/s['uv_repeat_m'];a,b=lookup[i],lookup[i+1]
                for c in range(4):
                    faces.append([a+c,a+(c+1)%4,b+(c+1)%4,b+c])
                    ua,ub=perimeter[c]/perimeter[4],perimeter[c+1]/perimeter[4];uvs.append([(ua,va),(ub,va),(ub,vb),(ua,vb)])
            if not closed:
                if start==0:faces.append([lookup[0]+3,lookup[0]+2,lookup[0]+1,lookup[0]]);uvs.append([(0,0),(1,0),(1,1),(0,1)])
                if stop==segments:e=lookup[stop];faces.append([e,e+1,e+2,e+3]);uvs.append([(0,0),(1,0),(1,1),(0,1)])
            shapes.append((label if chunk==0 else f'{label}_{chunk+1}',vertices,faces,uvs))
    count=max(1,round(L/s['sleeper_spacing_m']));hx,hy,top=s['sleeper_length_m']/2,s['sleeper_width_m']/2,-s['rail_height_m']
    sides=((0,4,6,2),(1,3,7,5),(0,1,5,4),(2,6,7,3),(0,2,3,1),(4,5,7,6))
    for chunk,start in enumerate(range(0,count,TRACK_CHUNK)):
        vertices=[];faces=[];uvs=[]
        for i in range(start,min(count,start+TRACK_CHUNK)):
            origin,q=frame(L*(i+.5)/count);first=len(vertices)
            vertices+=[place(origin,q,(-hx,hx)[c&1],(-hy,hy)[c>>1&1],top-s['sleeper_height_m']*(1-(c>>2&1))) for c in range(8)]
            for f in sides:faces.append([first+c for c in f]);uvs.append([(0,0),(1,0),(1,1),(0,1)])
        shapes.append(('Sleepers' if chunk==0 else f'Sleepers_{chunk+1}',vertices,faces,uvs))
    return shapes,{'segments':segments,'sleepers':count}

def rotation(pose,quaternion):
    if not quaternion:return None
    return Quaternion((0,0,1),pose['yaw'])@Quaternion((1,0,0),pose['pitch'])@Quaternion((0,1,0),-pose['bank'])

def reduce_keys(action,tolerances):
    """Drop keys that linear interpolation of their neighbours reproduces within tolerance (Ramer-Douglas-Peucker).
    Channels of one transform (all of location, all of a rotation) keep identical key frames: NIF stores
    translation and quaternion keys as whole vectors, and PyNifly drops a transform whose channels disagree."""
    removed=kept=0
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                groups={}
                for curve in bag.fcurves:groups.setdefault(curve.data_path,[]).append(curve)
                for path,curves in groups.items():
                    tolerance=tolerances['location' if path.endswith('location') else 'rotation']
                    frames=[k.co[0] for k in curves[0].keyframe_points]
                    if any([k.co[0] for k in c.keyframe_points]!=frames for c in curves):raise RuntimeError('Channels of '+path+' are keyed on different frames')
                    values=[[k.co[1] for k in c.keyframe_points] for c in curves];keep={0,len(frames)-1};stack=[(0,len(frames)-1)]
                    while stack:
                        a,b=stack.pop();worst,index=-1,None
                        for i in range(a+1,b):
                            f=(frames[i]-frames[a])/(frames[b]-frames[a])
                            error=max(abs(v[i]-(v[a]+(v[b]-v[a])*f)) for v in values)
                            if error>worst:worst,index=error,i
                        if index is not None and worst>tolerance:keep.add(index);stack.extend(((a,index),(index,b)))
                    selected=sorted(keep);removed+=(len(frames)-len(selected))*len(curves);kept+=len(selected)*len(curves)
                    for curve,v in zip(curves,values):
                        curve.keyframe_points.clear();curve.keyframe_points.add(len(selected))
                        for key,i in zip(curve.keyframe_points,selected):key.co=(frames[i],v[i]);key.interpolation='LINEAR'
                        curve.update()
    return {'kept':kept,'removed':removed}

def moving_collision_blob(vertices,triangles):
    from io_scene_nifly.pyn.bhk_autopack import pack_compressed_mesh
    from io_scene_nifly.pyn.bhk_autounpack import PhysicsProps
    havok=[tuple(c/HAVOK_SCALE for c in v) for v in vertices];centre=[sum(v[i] for v in havok)/len(havok) for i in range(3)]
    cinfo=bytearray(KEYFRAMED_CINFO);struct.pack_into('<3f',cinfo,0x30,*centre)
    body=PhysicsProps(is_dynamic=True,motion_id=0,collision_filter_info=ANIM_STATIC_LAYER,motion_cinfo_raw=bytes(cinfo))
    return pack_compressed_mesh(havok,triangles,physics=body)

def static_collision_blob(vertices,triangles):
    """Static (non-moving) compressed-mesh body on layer 1, as BlenderAutoCollision writes it."""
    from io_scene_nifly.pyn.bhk_autopack import pack_compressed_mesh
    from io_scene_nifly.pyn.bhk_autounpack import PhysicsProps
    body=PhysicsProps(is_dynamic=False,collision_filter_info=STATIC_LAYER,body_props_raw=STATIC_BODY_PROPS)
    return pack_compressed_mesh([tuple(c/HAVOK_SCALE for c in v) for v in vertices],triangles,physics=body)

def triangulate(faces,base=0):
    return [(base+f[0],base+f[i],base+f[i+1]) for f in faces for i in range(1,len(f)-1)]

def platform_settings(config,consist_m):
    raw=config['platforms']
    if not isinstance(raw,dict):raise ValueError('platforms must be an object such as {} or {"height_m": 1.1}')
    unknown=sorted(set(raw)-set(PLATFORM_DEFAULTS)-{'length_m'})
    if unknown:raise ValueError('Unknown platforms settings: '+', '.join(unknown))
    s={k:float(raw.get(k,v)) for k,v in PLATFORM_DEFAULTS.items()};s['length_m']=float(raw.get('length_m',consist_m+4))
    if not all(math.isfinite(v) and v>0 for v in s.values()):raise ValueError('Platform dimensions must be finite and positive')
    return s

def left_door_side(cars,parts):
    """Car-local X sign (+1/-1) of the left ('doors') meshes from their position against the car body; right doors are
    opposite. Without door meshes, true left (-X: travel is local +Y, Z up)."""
    def xs(names):return [parts[n]['pivot'][0]+v[0] for n in names for v in parts[n]['vertices']]
    for key,sign in (('doors',1),('doors_right',-1)):
        for car in cars:
            if car[key]:
                body,door=xs(car['body']),xs(car[key]);delta=sum(door)/len(door)-(max(body)+min(body))/2
                if abs(delta)>1e-6:return sign*(1 if delta>0 else -1)
    return -1

def chord_yaw(route,d,h=.5):
    """Route heading (Blender yaw, CCW, travel along local +Y) from the chord over d +- h, in -pi..pi."""
    a,_=route.point(d-h);b,_=route.point(d+h)
    return math.remainder(math.atan2(b[1]-a[1],b[0]-a[0])-math.pi/2 if math.hypot(b[0]-a[0],b[1]-a[1])>1e-9 else route.point(d)[1],math.tau)

def platform_geometry(route,mid,side,s,u,rail_top):
    """A slab beside the track from mid-length/2 to mid+length/2, following the route's heading and grade (level across).
    `side` is the car-local X sign; inner edge edge_offset_m from the centreline, top height_m above the rail top."""
    L=s['length_m'];n=max(2,math.ceil(L));e,w=s['edge_offset_m'],s['width_m'];vertices=[]
    for i in range(n+1):
        d=mid-L/2+L*i/n;(x,y,z),_=route.point(d);yaw=chord_yaw(route,d);rx,ry=math.cos(yaw),math.sin(yaw)
        top=z*u+rail_top+s['height_m']*u;bottom=z*u+rail_top-.3*u
        vertices+=[[x*u+side*lat*u*rx,y*u+side*lat*u*ry,h] for lat,h in ((e,top),(e+w,top),(e+w,bottom),(e,bottom))]
    faces=[[4*i+c,4*i+(c+1)%4,4*i+4+(c+1)%4,4*i+4+c] for i in range(n) for c in range(4)]+[[3,2,1,0],[4*n,4*n+1,4*n+2,4*n+3]]
    if side<0:faces=[f[::-1] for f in faces]
    (x,y,z),_=route.point(mid);yaw=chord_yaw(route,mid);c=e+w/2;top=z*u+rail_top+s['height_m']*u
    info={'center_units':[x*u+side*c*u*math.cos(yaw),y*u+side*c*u*math.sin(yaw),top],'yaw_rad':yaw,'length_m':L,'top_units':top}
    return vertices,faces,info

def box(cx,cy,cz,sx,sy,sz):
    """Axis-aligned box (centre, size) as 8 vertices and 6 outward quads."""
    v=[[cx+(i&1 and sx or -sx)/2,cy+(i>>1&1 and sy or -sy)/2,cz+(i>>2&1 and sz or -sz)/2] for i in range(8)]
    return v,[[0,2,3,1],[4,5,7,6],[0,1,5,4],[2,6,7,3],[0,4,6,2],[1,3,7,5]]

def disc(r,depth):
    """An octagonal lamp disc facing +-Y (centred at the origin) as quads only: 8 sides and two caps of three quads."""
    v=[[r*math.cos((k+.5)*math.pi/4),y,r*math.sin((k+.5)*math.pi/4)] for y in (depth/2,-depth/2) for k in range(8)]
    sides=[[k,(k+1)%8,8+(k+1)%8,8+k] for k in range(8)]
    return v,sides+[[3,2,1,0],[7,4,3,0],[7,6,5,4]]+[[8,9,10,11],[8,11,12,15],[12,13,14,15]]

LIGHT_DEPTH_M=.04;LIGHT_HIDE_M=.3;FLASHER_Z_M=1.5

def export(config_path):
    config=json.loads(Path(config_path).read_text());network=None
    if config.get('network'):
        from rail_network import Network,BakeRoute
        network=Network(config['network'],config);route=network.services[0]['route']
        if len(network.services)==1 and config['network']['services'][0].get('legacy_geometry'):
            outer=config;config=network.service_config(0)
            for key in ('source','output','body','doors','doors_right','wheels','cars','car_count','units_per_meter','source_units_per_meter'):
                if key in outer:config[key]=outer[key]
            network=None;route=Route(config)
        if network and len(network.services)>1 and any(key in config for key in ('signals','crossings','lights','depot')):raise ValueError('Multi-service networks use junction signals; remove single-route signals, crossings, lights and depot options')
        if network and len(network.services)>1 and any(service['route'].corner for service in network.services):raise ValueError('Author curved network edge paths explicitly; multi-service automatic corner rounding is not supported')
    else:route=Route(config)
    output=Path(config['output']);output.mkdir(parents=True,exist_ok=True)
    u=float(config.get('units_per_meter',70));source_units=float(config.get('source_units_per_meter',1))
    if not all(math.isfinite(v) and v>0 for v in (u,source_units)):raise ValueError('Unit scales must be finite and positive')
    train_count,headway_limit=(len(network.services),0.0) if network else train_settings(config,route)
    track_config=track_settings(config) if 'track' in config else None
    bpy.ops.wm.open_mainfile(filepath=config['source']);deps=bpy.context.evaluated_depsgraph_get();parts={}
    def load(name):
        if name in parts:return
        obj=bpy.data.objects.get(name)
        if obj is None or obj.type!='MESH':raise ValueError('Missing mesh role: '+name)
        mesh=bpy.data.meshes.new_from_object(obj.evaluated_get(deps));world=obj.matrix_world;pivot=world.translation.copy()
        # A mirrored (negative-determinant) transform turns faces inside out; reverse each winding with its loops.
        mirrored=world.determinant()<0;order=(lambda s:s[::-1]) if mirrored else (lambda s:s)
        layer=mesh.uv_layers.active;flat=[0.0]*(2*len(mesh.loops))
        if layer:layer.data.foreach_get('uv',flat)
        indices=[0]*len(mesh.polygons);smooth=[False]*len(mesh.polygons)
        mesh.polygons.foreach_get('material_index',indices);mesh.polygons.foreach_get('use_smooth',smooth)
        parts[name]={'name':name,'pivot':list(pivot*u/source_units),'mirrored':mirrored,
            'vertices':[list((world @ v.co-pivot)*u/source_units) for v in mesh.vertices],'faces':[order(list(p.vertices)) for p in mesh.polygons],
            'uv_layer':layer.name if layer else None,'uvs':[[flat[2*i:2*i+2] for i in order(list(p.loop_indices))] for p in mesh.polygons] if layer else None,
            'material_index':list(indices),'smooth':[bool(s) for s in smooth],'materials':[s.material.name if s.material else None for s in obj.material_slots]}
        if not parts[name]['vertices']:raise ValueError('A selected mesh is empty: '+name)
    raw=config.get('cars') or [config]
    for car in raw:
        for name in car.get('body',[])+car.get('doors',[])+car.get('doors_right',[])+car.get('wheels',[])+car.get('collision',[]):load(name)
        for bogie in car.get('bogies',[]):
            for name in bogie.get('meshes',[])+bogie.get('wheels',[]):load(name)
    cars=car_specs(config,parts)
    for car in cars:
        roles=car['body']+car['doors']+car['doors_right']+car['wheels']+[n for b in car['bogies'] for n in b['meshes']+b['wheels']]
        if len(set(roles))!=len(roles):raise ValueError('Assign each mesh to exactly one role within a car')
    rear=max(c['offset_m']+c['length_m']/2 for c in cars);front=max(c['length_m']/2-c['offset_m'] for c in cars)
    if network:network.schedule(front,rear);route=BakeRoute(network)
    headway=check_headway(route,train_count,front,rear,headway_limit) if train_count>1 and not network else None
    # Opt-in railway features; a project without these keys takes none of the branches below.
    signals,clear_s=signal_layout(route,config['signals'],front,rear) if 'signals' in config else (None,None)
    crossings=crossing_layout(route,config['crossings']) if 'crossings' in config else None
    platform_config=platform_settings(config,front+rear) if 'platforms' in config else None
    if 'leg_sequences' in config and not isinstance(config['leg_sequences'],bool):raise ValueError('leg_sequences must be true or false')
    leg_sequences=bool(config.get('leg_sequences'))
    if leg_sequences and (train_count!=1 or network):raise ValueError('Per-leg sequences need one independent train reference; split network services first')
    door_collision=bool(config.get('door_collision'));parked=isinstance(config.get('schedule'),dict) or leg_sequences
    if door_collision and not config.get('moving_collision'):raise ValueError('door_collision needs moving_collision')
    rows=timeline(route,train_count,front,rear) if signals or crossings else None
    # Opt-in lights, crossing flashers and depot spur (validated before Blender is reset).
    light_config=light_settings(config['lights']) if 'lights' in config else None
    flasher_crossings=[c for c in crossings or [] if c.get('flashers')]
    depot=depot_plan(route,config['depot'],front,rear,[route.sample(train_phase(route,0,k,train_count))['distance'] for k in range(train_count)]) if 'depot' in config else None
    legacy=len(cars)==1 and not cars[0]['bogies'] and not config.get('cars')
    low=min(p['pivot'][2]+min(v[2] for v in p['vertices']) for p in parts.values())
    lift=float(config.get('ground_offset_m',0))*u-low
    quaternion=bool(any(s['route'].follow_grade or s['route'].bank_max for s in network.services)) if network else bool(route.follow_grade or route.bank_max)
    for part in parts.values():
        slots=part['materials'];part['used_materials']=sorted({slots[i] for i in part['material_index'] if i<len(slots) and slots[i]})
    used=sorted({n for p in parts.values() for n in p['used_materials']})
    bpy.ops.wm.read_factory_settings(use_empty=True);addon_utils.enable('io_scene_nifly',default_set=False,persistent=False)
    # The factory reset drops the source datablocks: append only the materials the exported faces use.
    materials={}
    if used:
        with bpy.data.libraries.load(str(Path(config['source']).resolve()),link=False) as (source,target):
            names=[n for n in used if n in source.materials];target.materials=list(names)
        materials={n:m for n,m in zip(names,target.materials) if m}
    scene=bpy.context.scene;scene.render.fps=route.fps;scene.unit_settings.scale_length=1
    def empty(name,parent=None):
        obj=bpy.data.objects.new(name,None);scene.collection.objects.link(obj);obj.parent=parent;return obj
    root=empty('FAPObjectRoot');root['pynRoot']=True;root['pynBlockName']='BSFadeNode';objects=[root]
    def attach(name,parent,origin=(0,0,0),label=None):
        part=parts[name];label=label or name
        data=bpy.data.meshes.new(label);data.from_pydata(part['vertices'],[],part['faces']);data.update()
        pivot=empty(label,parent);pivot.location=[p-o for p,o in zip(part['pivot'],origin)];pivot.rotation_mode='XYZ'
        mesh=bpy.data.objects.new(label+'_Geometry',data);scene.collection.objects.link(mesh);mesh.parent=pivot
        uv=data.uv_layers.new(name=part['uv_layer'] or 'UVMap')
        # from_pydata creates loops in face order, so the captured per-face UVs map one to one.
        if part['uvs'] is not None:uv.data.foreach_set('uv',[c for face in part['uvs'] for corner in face for c in corner])
        else:
            for loop in data.loops:uv.data[loop.index].uv=tuple(data.vertices[loop.vertex_index].co[:2])
        for slot in part['materials']:data.materials.append(materials.get(slot))
        if part['materials']:
            data.polygons.foreach_set('material_index',[min(i,len(part['materials'])-1) for i in part['material_index']])
            # PyNifly writes one shader per shape from the active slot: pick the slot most faces use.
            counts=[part['material_index'].count(i) if materials.get(n) else -1 for i,n in enumerate(part['materials'])];mesh.active_material_index=counts.index(max(counts))
        data.polygons.foreach_set('use_smooth',part['smooth']);data.update()
        objects.extend((pivot,mesh));return pivot
    tracks=[];doors_left=[];doors_right=[];wheels=[];owner={};door_part={}
    # Train 1 keeps the legacy names; train k>1 prefixes every node and mesh with Tk_.
    for train in range(train_count):
        t='' if train==0 else f'T{train+1}_';first=len(objects)
        for index,car in enumerate(cars):
            prefix=t+('' if legacy else f'Car{index+1}_')
            node=empty(t+('FAPObjectMotion' if index==0 and legacy else f'FAPCar{index+1}Motion'),root);node.rotation_mode='QUATERNION' if quaternion else 'XYZ'
            objects.append(node);tracks.append(dict(node=node,offset=car['offset_m'],pivot=car['pivot_m'],car=index,train=train))
            for name in car['body']:attach(name,node,label=prefix+name)
            left=[attach(n,node,label=prefix+n) for n in car['doors']];right=[attach(n,node,label=prefix+n) for n in car['doors_right']]
            doors_left+=left;doors_right+=right;door_part.update({p.name:n for p,n in zip(left+right,car['doors']+car['doors_right'])})
            wheels+=[attach(n,node,label=prefix+n) for n in car['wheels']]
            for j,bogie in enumerate(car['bogies']):
                bnode=empty(f'{t}FAPCar{index+1}Bogie{j+1}',root);bnode.rotation_mode='QUATERNION' if quaternion else 'XYZ';objects.append(bnode)
                tracks.append(dict(node=bnode,offset=car['offset_m']-bogie['offset_m'],pivot=0.0,car=index,train=train))
                origin=(0,bogie['offset_m']*u,0)
                for name in bogie['meshes']:attach(name,bnode,origin,label=f'{prefix}B{j+1}_{name}')
                wheels+=[attach(n,bnode,origin,label=f'{prefix}B{j+1}_{n}') for n in bogie['wheels']]
        for obj in objects[first:]:owner[obj.name]=train
    def shape(name,parent,vertices,faces,color=None,collect=objects):
        """A generated mesh (planar per-face UVs, optional vertex colour) under `parent`."""
        data=bpy.data.meshes.new(name);data.from_pydata(vertices,[],faces);data.update()
        data.uv_layers.new(name='UVMap').data.foreach_set('uv',[v for f in faces for corner in ((0,0),(1,0),(1,1),(0,1)) for v in corner])  # quads only
        if color:
            layer=data.color_attributes.new(name='VERTEX_COLOR',type='BYTE_COLOR',domain='CORNER');layer.data.foreach_set('color',list(color)*len(data.loops))
            data.color_attributes.active_color=layer;coloured.append(name)
            # A material makes PyNifly write a BSLightingShaderProperty, which then carries SLSF2_Vertex_Colors.
            data.materials.append(bpy.data.materials.get('FAPVertexColour') or bpy.data.materials.new('FAPVertexColour'))
        obj=bpy.data.objects.new(name,data);scene.collection.objects.link(obj);obj.parent=parent;collect.append(obj);return obj
    # Block signals and level crossings: static masts/posts under the root, animated lamp/boom pivots keyed after the bake.
    lamps=[];booms=[];feature_points=[];coloured=[];rail_top=lift+low
    # Head and tail lights: lamp pivots under each consist's first and last car node. A shuttle carries both sets at each end and
    # hides the unused one inside the body (the signal-lamp trick), switching only when the travel direction flips.
    light_lamps=[];light_info=None
    if light_config:
        directions,reversals=light_states(route) if route.kind=='shuttle' else ([1]*(route.frames+1),[])
        first=min(range(len(cars)),key=lambda i:cars[i]['offset_m']);last=max(range(len(cars)),key=lambda i:cars[i]['offset_m'])
        def bounds(car):
            pts=[[c+p for c,p in zip(v,parts[n]['pivot'])] for n in car['body'] for v in parts[n]['vertices']]
            return [(min(p[i] for p in pts),max(p[i] for p in pts)) for i in range(3)]
        sets=[(first,1,'Head','White',1),(last,-1,'Tail','Red',1)] if route.kind!='shuttle' else \
             [(first,1,'FrontWhite','White',1),(first,1,'FrontRed','Red',-1),(last,-1,'RearRed','Red',1),(last,-1,'RearWhite','White',-1)]
        r=light_config['lamp_radius_m']*u;depth=LIGHT_DEPTH_M*u;light_info={'head':0,'tail':0,'nodes':[]}
        for track in tracks:
            if track['node'].name.find('Bogie')>=0:continue
            t='' if track['train']==0 else f"T{track['train']+1}_"
            for index,face,label,colour,lit in sets:
                if track['car']!=index:continue
                (x0,x1),(y0,y1),(z0,z1)=bounds(cars[index]);y=y1 if face>0 else y0
                z=z0+(light_config['height_m']*u if light_config['height_m'] else .6*(z1-z0))
                lateral=light_config['headlight_offset_m']*u if light_config['headlight_offset_m'] else .35*(x1-x0)
                on_y=y+face*(depth/2+.01*u);off_y=y-face*(depth/2+min(LIGHT_HIDE_M*u,.2*(y1-y0)))
                for side,sx in (('L',-1),('R',1)):
                    pivot=empty(f'{t}FAPLight{label}{side}',track['node']);pivot.rotation_mode='XYZ';objects.append(pivot)
                    x=(x0+x1)/2+sx*lateral;on=[1.0 if d==lit else 0.0 for d in directions]
                    pivot.location=(x,on_y if on[0] else off_y,z)
                    shape(pivot.name+'_Geometry',pivot,*disc(r,depth),color=(1,1,1,1) if colour=='White' else (1,0,0,1))
                    light_lamps.append(dict(pivot=pivot,on=on,x=x,z=z,on_y=on_y,off_y=off_y));light_info['head' if colour=='White' else 'tail']+=1
                    light_info['nodes'].append(pivot.name)
        light_info.update(lamp_radius_m=light_config['lamp_radius_m'],animated=route.kind=='shuttle')
        if route.kind=='shuttle':light_info.update(reversal_frames=reversals,reversal_s=[f/route.fps for f in reversals])
    animated_lights=[l['pivot'] for l in light_lamps] if route.kind=='shuttle' else [];flashers=[];bells=[]
    for sig in signals or []:
        forward=sig['direction']=='forward';(x,y,z),yaw=route.point(sig['at_m'])
        node=empty(sig['name'],root);node.location=(x*u,y*u,z*u+rail_top);node.rotation_euler=(0,0,yaw if forward else yaw+math.pi);objects.append(node)
        feature_points.append(node.location.copy());X=SIGNAL_SIDE_M*u
        shape(sig['name']+'_Mast',node,*box(X,0,1.6*u,.18*u,.18*u,3.2*u),color=(.25,.25,.25,1));shape(sig['name']+'_Head',node,*box(X,0,3.5*u,.5*u,.3*u,1.0*u),color=(.05,.05,.05,1))
        for colour,rgba in (('Red',(1,0,0,1)),('Green',(0,1,0,1))):
            pivot=empty(f"{sig['name']}_{colour}",node);pivot.rotation_mode='XYZ';objects.append(pivot)
            shape(pivot.name+'_Geometry',pivot,*box(0,0,0,.26*u,.06*u,.26*u),color=rgba);lamps.append((pivot,sig,colour))
    for crossing in crossings or []:
        (x,y,z),_=route.point(crossing['at_m']);w=crossing['road_width_m']
        node=empty(crossing['name'],root);node.location=(x*u,y*u,z*u+rail_top);node.rotation_euler=(0,0,chord_yaw(route,crossing['at_m']));objects.append(node)
        feature_points.append(node.location.copy())
        for side,label in ((1,'R'),(-1,'L')):
            px,py=side*CROSSING_SIDE_M*u,-side*(w/2+.4)*u
            shape(f"{crossing['name']}_Post{label}",node,*box(px,py,.6*u,.15*u,.15*u,1.2*u),color=(.9,.9,.9,1))
            pivot=empty(f"{crossing['name']}_Boom{label}",node);pivot.location=(px,py,BOOM_HEIGHT_M*u);pivot.rotation_mode='XYZ';objects.append(pivot)
            shape(pivot.name+'_Geometry',pivot,*box(0,side*(w+.4)*u/2,0,.1*u,(w+.4)*u,.1*u),color=(1,.1,.1,1));booms.append((pivot,crossing,side))
            if crossing.get('flashers'):
                # Two flasher lamps facing the road traffic on this side; a dark lamp slides back into its housing.
                shape(f"{crossing['name']}_Flasher{label}",node,*box(px,py,FLASHER_Z_M*u,.2*u,.8*u,.35*u),color=(.05,.05,.05,1))
                for n,dy in ((1,-.2),(2,.2)):
                    lamp=empty(f"{crossing['name']}_Flasher{label}{n}",node);lamp.rotation_mode='XYZ';objects.append(lamp)
                    on_x,off_x=px+side*(.1+.03)*u,px;lamp.location=(off_x,py+dy*u,FLASHER_Z_M*u)
                    shape(lamp.name+'_Geometry',lamp,*box(0,0,0,.04*u,.22*u,.22*u),color=(1,0,0,1));flashers.append(dict(pivot=lamp,crossing=crossing,n=n,on_x=on_x,off_x=off_x))
        if crossing.get('flashers'):
            bell=empty(f"{crossing['name']}_Bell",node);bell.location=(0,0,2*u);objects.append(bell);bells.append(bell.name)
    network_features=None
    if network and len(network.services)>1:
        from blender_rail_network import create_features
        network_features=create_features(network,u,rail_top,empty,shape,root,objects)
    action=bpy.data.actions.new('FAPObjectLoop');action['pynController']='NiControllerSequence';action.use_frame_range=True
    action.frame_start=1;action.frame_end=route.frames+1;action.use_cyclic=True
    moving=[t['node'] for t in tracks]+doors_left+doors_right+wheels+[p for p,_,_ in lamps+booms];loop_slots={}
    extra_lamps=animated_lights+[f['pivot'] for f in flashers];moving+=extra_lamps
    if network_features:moving+=network_features['nodes']
    for obj in moving:
        obj.animation_data_create();obj.animation_data.action=action;slot=action.slots.new(id_type='OBJECT',name=obj.name)
        obj.animation_data.action_slot=slot;obj['pynActionSlots']=json.dumps({'FAPObjectLoop':slot.name_display});loop_slots[obj.name]=slot
    door_axis='XYZ'.index(config.get('door_axis','Y'));wheel_axis='XYZ'.index(config.get('wheel_axis','X'))
    rest={o.name:o.location.copy() for o in doors_left+doors_right};yaws={};previous={};spin=[0.0]*train_count;last_distance=[None]*train_count
    for frame in range(route.frames+1):
        states=[network.sample(k,frame) for k in range(train_count)] if network else [route.sample(train_phase(route,frame,k,train_count)) for k in range(train_count)]
        for k,state in enumerate(states[1:] if not network else [],1):
            # A later train wraps its phase mid-cycle: keep its wheel angle continuous across the lap seam.
            if last_distance[k] is not None and state['distance']<last_distance[k]-route.length/2:spin[k]-=math.tau*route.turns
            last_distance[k]=state['distance'];state['wheel']+=spin[k]
        for track in tracks:
            node=track['node'];state=states[track['train']]
            if legacy and (not network or len(network.services)==1):pose={'point':state['point'],'yaw':state['yaw'],'pitch':0.0,'bank':0.0}
            else:pose=(network.services[track['train']]['route'] if network else route).vehicle_pose(state['distance'],track['offset'],track['pivot'])
            yaw=pose['yaw'];last=yaws.get(node.name)
            if last is not None:yaw=last+(yaw-last+math.pi)%math.tau-math.pi
            yaws[node.name]=yaw;pose['yaw']=yaw
            node.location=Vector(pose['point'])*u+Vector((0,0,lift))
            q=rotation(pose,quaternion)
            if q is not None:
                if node.name in previous and previous[node.name].dot(q)<0:q.negate()
                previous[node.name]=q.copy();node.rotation_quaternion=q;node.keyframe_insert('rotation_quaternion',frame=frame+1)
            else:node.rotation_euler=(0,0,yaw);node.keyframe_insert('rotation_euler',frame=frame+1)
            node.keyframe_insert('location',frame=frame+1)
        for obj,amount in [(o,states[owner[o.name]]['door']) for o in doors_left]+[(o,states[owner[o.name]]['door_right']) for o in doors_right]:
            obj.location=rest[obj.name].copy();obj.location[door_axis]+=amount*u;obj.keyframe_insert('location',frame=frame+1)
        for obj in wheels:
            obj.rotation_euler[wheel_axis]=states[owner[obj.name]]['wheel'];obj.keyframe_insert('rotation_euler',frame=frame+1)
    # Lamps and booms are keyed only where their piecewise-linear motion changes slope: a lamp swaps over one frame
    # (the off lamp slides into the signal head), a boom turns at a constant rate over BOOM_TRAVEL_S.
    signal_red=signal_states(route,signals,rows,clear_s) if signals else [];expected_keys={}
    for pivot,sig,colour in lamps:
        red=signal_red[signals.index(sig)];on=[1.0 if r==(colour=='Red') else 0.0 for r in red];expected_keys[pivot.name]=('lamp',[])
        for i in key_frames(on):
            pivot.location=(SIGNAL_SIDE_M*u,(LAMP_ON_Y if on[i] else LAMP_OFF_Y)*u,LAMP_Z[colour]*u);pivot.keyframe_insert('location',frame=i+1)
            expected_keys[pivot.name][1].append((i/route.fps,pivot.location[1]))
    crossing_data={}
    for crossing in crossings or []:
        lowered,occupied=crossing_states(route,crossing,rows);crossing_data[crossing['name']]=(lowered,occupied,boom_motion(lowered,route.fps))
    for pivot,crossing,side in booms:
        motion=crossing_data[crossing['name']][2];expected_keys[pivot.name]=('boom',[])
        for i in key_frames(motion):
            pivot.rotation_euler=(side*(1-motion[i])*BOOM_UP,0,0);pivot.keyframe_insert('rotation_euler',frame=i+1)
            expected_keys[pivot.name][1].append((i/route.fps,pivot.rotation_euler[0]))
    for lamp in light_lamps if animated_lights else []:
        pivot=lamp['pivot'];expected_keys[pivot.name]=('lamp',[])
        for i in key_frames(lamp['on']):
            pivot.location=(lamp['x'],lamp['on_y'] if lamp['on'][i] else lamp['off_y'],lamp['z']);pivot.keyframe_insert('location',frame=i+1)
            expected_keys[pivot.name][1].append((i/route.fps,pivot.location[1]))
    flasher_info=None
    if flashers:
        plan=flasher_plan([crossing_active(crossing_data[c['name']][0],crossing_data[c['name']][2]) for c in flasher_crossings],route.fps,[c['flash_hz'] for c in flasher_crossings])
        flasher_info={'crossings':[c['name'] for c in flasher_crossings],'flash_hz':plan['flash_hz'],'requested_hz':plan['requested_hz'],'flasher_keys':plan['keys'],
            'flasher_key_cap':plan['cap'],'slowed':plan['slowed'],'bell_nodes':bells,'lamp_nodes':[f['pivot'].name for f in flashers],
            'active_intervals_s':[[[a/route.fps,b/route.fps] for a,b in runs([x or y for x,y in zip(*s)])] for s in plan['series']]}
        for f in flashers:
            pivot=f['pivot'];series=plan['series'][flasher_crossings.index(f['crossing'])][f['n']-1];expected_keys[pivot.name]=('lampx',[])
            for i in key_frames(series):
                pivot.location=(f['on_x'] if series[i] else f['off_x'],pivot.location[1],pivot.location[2]);pivot.keyframe_insert('location',frame=i+1)
                expected_keys[pivot.name][1].append((i/route.fps,pivot.location[0]))
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for key in curve.keyframe_points:key.interpolation='LINEAR'
    if network_features:
        from blender_rail_network import key_features
        expected_keys.update(key_features(network,network_features))
    reduction=None
    if config.get('reduce_keys'):
        reduction=reduce_keys(action,{'location':float(config.get('key_tolerance_units',.05)),'rotation':float(config.get('key_tolerance_radians',.0005))})
    scene.frame_start=1;scene.frame_end=route.frames+1;scene.frame_set(1)
    if parked:
        # FAPObjectParked: the loop's frame-0 pose held still (doors at rest, wheels not turning) on the same nodes.
        hold=bpy.data.actions.new('FAPObjectParked');hold['pynController']='NiControllerSequence';hold.use_frame_range=True
        hold.frame_start=1;hold.frame_end=2;hold.use_cyclic=True
        channels={t['node'].name:('location','rotation_quaternion' if quaternion else 'rotation_euler') for t in tracks}
        channels.update({o.name:('location',) for o in doors_left+doors_right+[p for p,_,_ in lamps]+extra_lamps})
        channels.update({o.name:('rotation_euler',) for o in wheels+[p for p,_,_ in booms]})
        for obj in moving:
            values={p:tuple(getattr(obj,p)) for p in channels[obj.name]}
            if obj.name in rest:values['location']=tuple(rest[obj.name])
            slot=hold.slots.new(id_type='OBJECT',name=obj.name);obj.animation_data.action=hold;obj.animation_data.action_slot=slot
            for frame in (1,2):
                for path,value in values.items():setattr(obj,path,value);obj.keyframe_insert(path,frame=frame)
            obj['pynActionSlots']=json.dumps({'FAPObjectLoop':loop_slots[obj.name].name_display,'FAPObjectParked':slot.name_display})
            obj.animation_data.action=action;obj.animation_data.action_slot=loop_slots[obj.name]
        for layer in hold.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for key in curve.keyframe_points:key.interpolation='LINEAR'
        scene.frame_set(1)
    depot_info=None
    if depot:
        channels={t['node'].name:('location','rotation_quaternion' if quaternion else 'rotation_euler') for t in tracks}
        channels.update({o.name:('location',) for o in doors_left+doors_right+[p for p,_,_ in lamps]+extra_lamps})
        channels.update({o.name:('rotation_euler',) for o in wheels+[p for p,_,_ in booms]})
        depot_info=bake_depot(depot,route,tracks,moving,wheels,rest,channels,loop_slots,action,u,lift,legacy,quaternion,wheel_axis,train_count,owner,
                              config.get('reduce_keys') and {'location':float(config.get('key_tolerance_units',.05)),'rotation':float(config.get('key_tolerance_radians',.0005))})
        scene.frame_set(1)
    segment_info=None
    if leg_sequences:
        from blender_rail_network import bake_segments
        segment_info=bake_segments(route,moving,tracks,doors_left,doors_right,wheels,lamps,booms,extra_lamps,loop_slots,action,quaternion)
        scene.frame_set(1)
    def save_nif(path,selected,animated=False):
        bpy.ops.object.select_all(action='DESELECT')
        for obj in selected:obj.select_set(True)
        bpy.context.view_layer.objects.active=next(o for o in selected if o.type=='MESH')
        result=bpy.ops.export_scene.pynifly(filepath=str(path),target_game='FO4',intuit_defaults=False,export_modifiers=False,
            export_animations=animated,export_full_precision=True,write_tris=False,blender_xf=False,preserve_hierarchy=True)
        if 'CANCELLED' in result or not path.is_file():raise RuntimeError('NIF export failed')
    # Write and verify everything in a fresh staging folder; final names change only after all checks passed.
    staging=Path(tempfile.mkdtemp(prefix='.fap-staging-',dir=output))
    try:
        model=output/'AnimatedObject.nif';save_nif(staging/model.name,objects,True)
        from io_scene_nifly.pyn.pynifly import NifFile,BSXFlags,BSBound
        from io_scene_nifly.pyn.nifdefs import PynBufferTypes
        from io_scene_nifly.pyn.pynifly import bhkPhysicsSystem
        samples=[route.length*i/256 for i in range(257)]
        if route.kind=='shuttle':samples+=[-max(c['offset_m']+c['length_m'] for c in cars),route.length]
        extent=max(max(abs(v) for v in route.point(d)[0]) for d in samples)*u
        if network:extent=max(extent,max(abs(v) for e in network.edges.values() for p in (e['path_m'] or [(e['circle_radius_m'],e['circle_radius_m'],0),(-e['circle_radius_m'],-e['circle_radius_m'],0)]) for v in p)*u)
        margin=max(max(abs(v) for v in p['pivot'])+max(max(abs(v) for v in point) for point in p['vertices']) for p in parts.values())
        collisions=[];blobs={}
        if config.get('moving_collision'):
            limit=int(config.get('collision_triangle_limit',50000))
            for track in tracks:
                if track['node'].name.find('Bogie')>=0:continue
                if track['car'] in blobs:collisions.append(dict(blobs[track['car']],node=track['node'].name));continue
                car=cars[track['car']];vertices=[];triangles=[]
                for name in car['collision']:
                    part=parts[name];base=len(vertices)
                    vertices+=[[c+p for c,p in zip(v,part['pivot'])] for v in part['vertices']]
                    for face in part['faces']:triangles+=[(base+face[0],base+face[i],base+face[i+1]) for i in range(1,len(face)-1)]
                if len(triangles)>limit:raise ValueError(f"Car {track['car']+1} collision has {len(triangles)} triangles; limit {limit}. Use simpler 'collision' meshes.")
                collisions.append(dict(node=track['node'].name,triangles=len(triangles),blob=moving_collision_blob(vertices,triangles)));blobs[track['car']]=collisions[-1]
            door_blobs={}
            for pivot in (doors_left+doors_right) if door_collision else []:
                # Each door node gets the cars' keyframed body layout from its own mesh (node-local), so it moves with the door.
                name=door_part[pivot.name]
                if name not in door_blobs:
                    triangles=triangulate(parts[name]['faces'])
                    if len(triangles)>limit:raise ValueError(f"Door {name} collision has {len(triangles)} triangles; limit {limit}. Use a simpler door mesh.")
                    door_blobs[name]=dict(triangles=len(triangles),blob=moving_collision_blob(parts[name]['vertices'],triangles))
                collisions.append(dict(door_blobs[name],node=pivot.name,door=True))
        bound=extent+margin
        # Signals and crossings stand up to SIGNAL_SIDE_M/CROSSING_SIDE_M beside the track and about 4 m tall.
        if feature_points:bound=max(bound,max(abs(c) for p in feature_points for c in (p.x,p.y,p.z-lift))+6*u)
        if network_features:bound=max(bound,max(abs(v) for name in network.junctions for v in network.nodes[name])*u+5*u)
        # Trains stable on the depot spur, outside the loop's extent.
        if depot:bound=max(bound,max(abs(c) for p in depot['spur']['points'] for c in p)*u+margin)
        with NifFile(str(staging/model.name)) as nif:
            flags=nif.rootNode.get_extra_data('BSXFlags')
            # BSX: 1 animated, 2 havok, 8 complex (several collision objects).
            bsx=1|(2 if collisions else 0)|(8 if len(collisions)>1 else 0)
            if flags:flags.flags=bsx
            else:BSXFlags.New(nif,flags=bsx,parent=nif.rootNode)
            BSBound.New(nif,name='BBX',center=(0,0,lift),half_extents=(bound,bound,bound),parent=nif.rootNode)
            for item in collisions:
                coll=nif.nodes[item['node']].add_collision(None,flags=SYNC_ON_UPDATE,collision_type=PynBufferTypes.bhkNPCollisionObjectBufType,body_id=0)
                bhkPhysicsSystem.New(nif,data=item['blob'],parent=coll)
            nif.save()
        collision_report=verify_collision(staging/model.name,[c['node'] for c in collisions],[c['node'] for c in collisions if c.get('door')]) if collisions else None
        if depot:feature_readback=verify_animation(staging/model.name,expected_keys,'FAPObjectParked' if parked else None,coloured,DEPOT_SEQUENCES)
        else:feature_readback=verify_animation(staging/model.name,expected_keys,'FAPObjectParked' if parked else None,coloured) if expected_keys or parked else None
        if segment_info:verify_animation(staging/model.name,{},'FAPObjectParked',(),[p['name'] for p in segment_info])
        stations=[];station_root=None;platforms=[]
        if platform_config:
            station_root=empty('FAPStationsRoot');station_root['pynRoot']=True;station_root['pynBlockName']='BSFadeNode';stations.append(station_root)
            left_side=left_door_side(cars,parts);mid_offset=(front-rear)/2
        station_entries=[(route,i,i,d) for i,d in enumerate(route.stations)]
        if network:
            station_entries=[]
            for service in network.services:
                for local_i,d in enumerate(service['route'].stations):station_entries.append((service['route'],len(station_entries),local_i,d))
        for station_route,i,local_i,d in station_entries:
            sides=[] if not platform_config else {'left':['left'],'right':['right'],'both':['left','right'],'none':[]}[station_route.station_doors[local_i]]
            for side in sides:
                # A train stands with its lead point on the station: the platform is centred on the consist beside its doors.
                sign=left_side if side=='left' else -left_side
                vertices,faces,info=platform_geometry(station_route,d+mid_offset,sign,platform_config,u,rail_top)
                shape(f'Platform_{i+1:02d}_{side[0].upper()}',station_root,vertices,faces,color=(.55,.55,.52,1),collect=stations)
                platforms.append(dict(station=i,side=side,**info,vertices=vertices,faces=faces,name=stations[-1].name))
            if sides:continue
            point,yaw=station_route.point(d);p=Vector(point)*u+Vector((math.cos(yaw)*3*u,math.sin(yaw)*3*u,u))
            bpy.ops.mesh.primitive_cube_add(size=1,location=p);obj=bpy.context.object;obj.name=f'Station_{i+1:02d}';obj.dimensions=(u*.5,u*.5,u*2)
            bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);stations.append(obj)
            if station_root:obj.parent=station_root
        save_nif(staging/'Stations.nif',stations)
        platform_report=add_platform_collision(staging/'Stations.nif',platforms,int(config.get('collision_triangle_limit',50000))) if platforms else None
        if track_config and network and len(network.services)>1:
            from blender_rail_network import export_track as export_network_track
            track_report=export_network_track(network,track_config,u,lift+low,staging/'Track.nif',save_nif,empty,track_geometry,rotation)
        elif track_config and depot:track_report=export_track(route,track_config,u,lift+low,staging/'Track.nif',save_nif,empty,depot['spur']['polyline'])
        else:track_report=export_track(route,track_config,u,lift+low,staging/'Track.nif',save_nif,empty) if track_config else None
        bpy.ops.wm.save_as_mainfile(filepath=str(staging/'ObjectDemo.blend'))
        consist=max(c['offset_m']+c['length_m'] for c in cars)
        route_report=route.report(rear,front);(staging/'route-report.json').write_text(json.dumps(route_report,indent=2))
        report={'model':str(model),'station_model':str(output/'Stations.nif'),'blend':str(output/'ObjectDemo.blend'),
            'source':config['source'],'parts':sorted(parts),'parts_without_uvs':sorted(n for n,p in parts.items() if p['uvs'] is None),
            'part_sources':{n:{'uv_source':'uv_layer:'+p['uv_layer'] if p['uvs'] is not None else 'planar_fallback','materials':[m for m in p['used_materials'] if m in materials],
                'missing_materials':[m for m in p['used_materials'] if m not in materials],'mirrored':p['mirrored']} for n,p in sorted(parts.items())},
            'material_warnings':[f"{n} uses {len(p['used_materials'])} materials but a NIF shape carries one shader (the slot most faces use); split the part by material"
                for n,p in sorted(parts.items()) if len(p['used_materials'])>1],'station_arcs_m':route.stations,'duration':route.frames/route.fps,'frames':route.frames+1,
            'route_type':route.kind,'cars':[{k:v for k,v in c.items() if k not in ('collision',)} for c in cars],'motion_nodes':[t['node'].name for t in tracks],
            'consist_length_m':consist,'key_reduction':reduction,'route_report':str(output/'route-report.json'),'route_warnings':route_report['warnings'],
            'units_per_meter':u,'source_units_per_meter':source_units,'extent_units':bound,
            'wheel_slip_fraction':route.turns*math.tau*route.wheel_radius/route.length-1 if route.kind=='loop' else 0.0,
            'animation':'FAPObjectLoop',
            'moving_collision':collision_report,
            'collision':('Experimental keyframed AnimStatic collision on each car node, matching the vanilla PowerLiftMiniCart01 layout; not yet tested in game'
                         if collisions else 'Visual mechanism only; no moving passenger collision or automatic navmesh'),
            'custom_route':'Sampled paths preserve height; heading smoothing, grade pitch and banking are optional; wheel axes stay vehicle local','runtime_verified':False}
        def seconds(spans):return [[a/route.fps,b/route.fps] for a,b in spans]
        def finite(v):return v if math.isfinite(v) else None
        if signals:
            report['signals']={'clear_before_departure_s':clear_s,'lamp_switch_s':1/route.fps,'lamp_material':'vertex colour (red/green), no BGSM',
                'signals':[dict(s,block_m=[finite(v) for v in s['block_m']],red_frames=runs(r),red_intervals_s=seconds(runs(r)),red_fraction=sum(r[:-1])/route.frames)
                           for s,r in zip(signals,signal_red)]}
        if crossings:
            report['crossings']=[dict(c,boom_travel_s=BOOM_TRAVEL_S,clear_after_s=CROSSING_CLEAR_S,lowered_frames=runs(crossing_data[c['name']][0]),
                lowered_intervals_s=seconds(runs(crossing_data[c['name']][0])),occupied_intervals_s=seconds(runs(crossing_data[c['name']][1])),
                fully_down_intervals_s=seconds(runs([m>=1-1e-9 for m in crossing_data[c['name']][2]])),collision=None) for c in crossings]
        if platform_config is not None:
            report.update(platforms=[{k:p[k] for k in ('station','side','center_units','yaw_rad','length_m','top_units')} for p in platforms],
                platform_settings=platform_config,platform_left_door_side='+X' if left_side>0 else '-X',platform_collision=platform_report)
        if door_collision:report['door_collision_nodes']=[c['node'] for c in collisions if c.get('door')]
        if parked:report['parked_animation']='FAPObjectParked'
        if feature_readback is not None:report['feature_readback']=feature_readback
        if network:
            report['network']=network.report();report['network']['junction_features']=network_features['report'] if network_features else []
            report['network']['service_configs']=[network.service_config(i) for i in range(train_count)]
            report['network']['station_bindings']=[{'service':k,'station':i,'global_station':sum(len(s['route'].stations) for s in network.services[:k])+i} for k,service in enumerate(network.services) for i in range(len(service['route'].stations))]
            report['trains']=train_count;report['train_node_prefixes']=['']+[f'T{k+1}_' for k in range(1,train_count)]
        if segment_info:report['leg_sequences']=segment_info
        if 'trains' in config and not network:
            report.update(trains=train_count,train_offset_frames=route.frames/train_count,train_offset_s=route.frames/train_count/route.fps,
                min_headway_m=headway_limit,min_headway_observed_m=headway,train_node_prefixes=['']+[f'T{k+1}_' for k in range(1,train_count)])
        if track_config:report.update(track_model=str(output/'Track.nif'),track_sha256=track_report.pop('sha256'),track=track_report)
        if light_info:report['lights']=light_info
        if flasher_info:report['crossing_flashers']=flasher_info
        if depot_info:report['depot']=depot_info
        for name in ('AnimatedObject.nif','Stations.nif','ObjectDemo.blend','route-report.json')+(('Track.nif',) if track_config else ()):os.replace(staging/name,output/name)
        write(output/'object-manifest.json',json.dumps(report,indent=2).encode());return report
    finally:shutil.rmtree(staging,ignore_errors=True)

DEPOT_SEQUENCES=('FAPObjectToDepot','FAPObjectFromDepot','FAPObjectStabled')

def bake_depot(plan,route,tracks,moving,wheels,rest,channels,loop_slots,loop_action,u,lift,legacy,quaternion,wheel_axis,count,owner,tolerances):
    """FAPObjectToDepot (one-shot), FAPObjectStabled (2-frame hold) and FAPObjectFromDepot (one-shot) on the loop's nodes.
    Car and bogie nodes follow depot_plan's journeys (loop pose wholly on the loop, so both ends meet the loop's frame 0);
    wheels roll with distance; doors rest; every other node (lamps, booms, flashers) holds its loop frame-0 value."""
    scene=bpy.context.scene;scene.frame_set(1);fps=route.fps;spur=plan['spur']['polyline']
    rot='rotation_quaternion' if quaternion else 'rotation_euler'
    base={o.name:{p:tuple(rest[o.name]) if p=='location' and o.name in rest else tuple(getattr(o,p)) for p in channels[o.name]} for o in moving}
    def values_for(xs,frames,start):
        values={}
        for track in tracks:
            node=track['node'];k=track['train'];tr=plan['trains'][k];yaw_prev,q_prev=start.get(node.name,(None,None));locs=[];rots=[]
            for f in range(frames+1):
                pose=journey_pose(route,spur,tr['d0'],tr['loop_m'],xs[k][f],track['offset'],track['pivot'],legacy);yaw=pose['yaw']
                if yaw_prev is not None:yaw=yaw_prev+(yaw-yaw_prev+math.pi)%math.tau-math.pi
                yaw_prev=pose['yaw']=yaw;locs.append(tuple(Vector(pose['point'])*u+Vector((0,0,lift))));q=rotation(pose,quaternion)
                if q is not None:
                    if q_prev is not None and q_prev.dot(q)<0:q.negate()
                    q_prev=q.copy();rots.append(tuple(q))
                else:rots.append((0.0,0.0,yaw))
            values[node.name]={'location':locs,rot:rots};start[node.name]=(yaw_prev,q_prev)
        for obj in wheels:
            k=owner[obj.name];w=base[obj.name]['rotation_euler']
            values[obj.name]={'rotation_euler':[tuple(w[i]-xs[k][f]/route.wheel_radius if i==wheel_axis else w[i] for i in range(3)) for f in range(frames+1)]}
        return values
    def bake(name,frames,cyclic,values):
        act=bpy.data.actions.new(name);act['pynController']='NiControllerSequence';act.use_frame_range=True
        act.frame_start=1;act.frame_end=frames+1;act.use_cyclic=cyclic
        for obj in moving:
            slot=act.slots.new(id_type='OBJECT',name=obj.name);obj.animation_data.action=act;obj.animation_data.action_slot=slot
            for path in channels[obj.name]:
                series=values.get(obj.name,{}).get(path) or [base[obj.name][path]]*(frames+1)
                # Keys only where a component changes slope: held channels get two keys, standing trains collapse.
                for i in sorted({i for c in range(len(series[0])) for i in key_frames([v[c] for v in series])}):
                    setattr(obj,path,series[i]);obj.keyframe_insert(path,frame=i+1)
            slots=json.loads(obj.get('pynActionSlots') or '{}');slots[name]=slot.name_display;obj['pynActionSlots']=json.dumps(slots)
            obj.animation_data.action=loop_action;obj.animation_data.action_slot=loop_slots[obj.name]
        for layer in act.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for key in curve.keyframe_points:key.interpolation='LINEAR'
        return reduce_keys(act,tolerances) if tolerances else None
    to_frames=max(1,math.ceil(plan['to_seconds']*fps-1e-9));from_frames=max(1,math.ceil(plan['from_seconds']*fps-1e-9));start={}
    to_values=values_for([[depot_position(plan,k,'to',f/fps) for f in range(to_frames+1)] for k in range(count)],to_frames,start)
    stabled={n:{p:[s[-1]]*2 for p,s in v.items()} for n,v in to_values.items()}
    from_values=values_for([[depot_position(plan,k,'from',f/fps) for f in range(from_frames+1)] for k in range(count)],from_frames,start)
    reduction={name:bake(name,frames,cyclic,values) for name,frames,cyclic,values in
               (('FAPObjectToDepot',to_frames,False,to_values),('FAPObjectStabled',1,True,stabled),('FAPObjectFromDepot',from_frames,False,from_values))}
    spur_info=plan['spur'];trains=plan['trains']
    return {'path_m':[[round(c,3) for c in p] for p in spur_info['points']],
        'slots':[{'train':k,'offset_m':round(trains[k]['lead_s'],3),'from_end_m':round(spur.length-trains[k]['lead_s'],3),'arrival':trains[k]['arrival'],
                  'node_prefix':'' if k==0 else f'T{k+1}_'} for k in range(count)],
        'to_sequence':'FAPObjectToDepot','from_sequence':'FAPObjectFromDepot','stabled_sequence':'FAPObjectStabled',
        'to_seconds':to_frames/fps,'from_seconds':from_frames/fps,'junction_m':round(spur_info['junction_m'],3),
        'junction_point_m':[round(c,3) for c in spur_info['junction_point']],'spur_length_m':spur.length,'main_line_clear_m':spur_info['clear_m'],
        'from_station':spur_info['from_station'],'slot_gap_m':spur_info['slot_gap_m'],'arrival_order':plan['order'],'accel_m_s2':plan['accel'],
        'spur_speed_m_s':plan['spur_speed'],'to_start_s':[trains[k]['to_start'] for k in range(count)],'from_start_s':[trains[k]['from_start'] for k in range(count)],
        'to_motion_seconds':plan['to_seconds'],'from_motion_seconds':plan['from_seconds'],'frames':{'to':to_frames+1,'from':from_frames+1,'stabled':2},
        'spur_corners':spur_info['corners'],'key_reduction':reduction if tolerances else None,
        'from_depot_route':'retraces the ToDepot journey backwards (reversing out of the spur and back along the loop)'}

def export_track(route,settings,u,rail_top,path,save_nif,empty,spur=None):
    """Static Track.nif: rails and sleepers along the route, rail tops where the vehicle's lowest point runs.
    With a depot `spur` (object_route.Polyline) its open track is added as Spur_* shapes from the junction to the spur end."""
    import hashlib
    from io_scene_nifly.pyn.pynifly import NifFile
    scene=bpy.context.scene;root=empty('FAPTrackRoot');root['pynRoot']=True;root['pynBlockName']='BSFadeNode';selected=[root]
    shapes,counts=track_geometry(route,settings,u,lambda d:Vector(route.point(d)[0])*u+Vector((0,0,rail_top)),lambda pose:rotation(pose,True))
    if spur is not None:
        extra,spur_counts=track_geometry(spur,settings,u,lambda d:Vector(spur.point(d)[0])*u+Vector((0,0,rail_top)),lambda pose:rotation(pose,True))
        shapes=shapes+[('Spur_'+name,v,f,uv) for name,v,f,uv in extra]
        spur_counts.update(length_m=spur.length,triangles=sum(len(f)-2 for _,_,faces,_ in extra for f in faces))
    for name,vertices,faces,uvs in shapes:
        data=bpy.data.meshes.new(name);data.from_pydata(vertices,[],faces);data.update()
        layer=data.uv_layers.new(name='UVMap');layer.data.foreach_set('uv',[c for face in uvs for corner in face for c in corner])
        obj=bpy.data.objects.new(name,data);scene.collection.objects.link(obj);obj.parent=root;selected.append(obj)
    save_nif(path,selected)
    with NifFile(str(path)) as nif:
        read={s.name:len(s.tris) for s in nif.shapes};block=nif.rootNode.blockname
    expected={name:sum(len(f)-2 for f in faces) for name,_,faces,_ in shapes}
    if block!='BSFadeNode' or read!=expected or not sum(read.values()):raise RuntimeError(f'Track.nif read-back differs: root {block}, shapes {read}, expected {expected}')
    report={'settings':settings,'segments':counts['segments'],'sleepers':counts['sleepers'],'shapes':read,'triangles':sum(read.values()),
        'rail_top_offset_units':rail_top,'route_length_m':route.length,'closed':route.kind=='loop','collision':None,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    if spur is not None:report['spur']=spur_counts
    return report

def add_platform_collision(path,platforms,limit):
    """One static body for every platform on the Stations.nif BSFadeNode root, then read the file back: AutoCollision's
    static layout, every triangle decoded, and each slab's top and bottom where they were built."""
    from io_scene_nifly.pyn.pynifly import NifFile,BSXFlags,bhkPhysicsSystem
    from io_scene_nifly.pyn.nifdefs import PynBufferTypes
    from io_scene_nifly.pyn import bhk_autounpack as U
    vertices=[];triangles=[]
    for p in platforms:triangles+=triangulate(p['faces'],len(vertices));vertices+=p['vertices']
    if len(triangles)>limit:raise ValueError(f'Platform collision has {len(triangles)} triangles; limit {limit}. Shorten the platforms.')
    with NifFile(str(path)) as nif:
        flags=nif.rootNode.get_extra_data('BSXFlags')
        if flags:flags.flags=flags.flags|2
        else:BSXFlags.New(nif,flags=2,parent=nif.rootNode)
        coll=nif.rootNode.add_collision(None,flags=STATIC_FLAGS,collision_type=PynBufferTypes.bhkNPCollisionObjectBufType,body_id=0)
        bhkPhysicsSystem.New(nif,data=static_collision_blob(vertices,triangles),parent=coll);nif.save()
    with NifFile(str(path)) as nif:
        root=nif.rootNode;coll=root.collision_object;shapes=U.parse_bytes(bytes(coll.physics_system.data))
        read={s.name:[v[2] for v in s.verts] for s in nif.shapes}
        item=dict(node=root.name,root_block=root.blockname,collision_block=coll.blockname,collision_flags=coll.flags,body_id=coll.body_id,
                  bsx=root.get_extra_data('BSXFlags').flags,layer=shapes[0].physics.collision_filter_info&0x7F if shapes else None,
                  dynamic_motion=any(s.physics.is_dynamic for s in shapes),shape_types=sorted({s.shape_type for s in shapes}),
                  decoded_faces=sum(len(s.faces) for s in shapes),triangles=len(triangles))
        item['heights_ok']=all(p['name'] in read and abs(max(read[p['name']])-max(v[2] for v in p['vertices']))<.01
                               and abs(min(read[p['name']])-min(v[2] for v in p['vertices']))<.01 for p in platforms)
        item['static_ok']=bool(item['root_block']=='BSFadeNode' and item['collision_block']=='bhkNPCollisionObject' and item['collision_flags']==STATIC_FLAGS
            and item['body_id']==0 and item['bsx']&2 and item['layer']==STATIC_LAYER and not item['dynamic_motion']
            and item['shape_types']==['compressed_mesh'] and item['decoded_faces']==len(triangles))
    if not (item['static_ok'] and item['heights_ok']):raise RuntimeError('Platform collision read-back differs: '+json.dumps(item))
    return item

def verify_animation(model,expected,parked=None,coloured=(),extra=()):
    """Read the NIF back: every lamp (Y translation; flasher lamps 'lampx': X) and boom (X rotation) key in FAPObjectLoop
    as baked, and the parked (and `extra` depot) sequences controlling exactly FAPObjectLoop's nodes."""
    from io_scene_nifly.pyn.pynifly import NifFile
    result={'checked_nodes':0,'keys':0}
    with NifFile(str(model)) as nif:
        sequences=nif.rootNode.controller.sequences;loop={b.node_name:b for b in sequences['FAPObjectLoop'].controlled_blocks}
        for node,(kind,keys) in expected.items():
            data=loop[node].interpolator.data
            if kind=='lamp':got=[(k.time,k.value[1]) for k in data.translations]
            elif kind=='lampx':got=[(k.time,k.value[0]) for k in data.translations]
            elif kind=='blade':got=[(k.time,k.value) for k in data.zrotations]
            elif data.xrotations:got=[(k.time,k.value) for k in data.xrotations]
            else:got=[(k.time,2*math.atan2(k.value[1],k.value[0])) for k in data.qrotations]
            if len(got)!=len(keys) or any(abs(a[0]-b[0])>1e-4 or abs(a[1]-b[1])>1e-3 for a,b in zip(got,keys)):
                raise RuntimeError(f'{node} keys read back differ: {got[:6]} vs {keys[:6]} ({len(got)}/{len(keys)})')
            result['checked_nodes']+=1;result['keys']+=len(got)
        if coloured:
            from io_scene_nifly.pyn.nifconstants import ShaderFlags2
            flagged=sorted(s.name for s in nif.shapes if s.name in coloured and s.colors and s.shader.properties.shaderflags2_test(ShaderFlags2.VERTEX_COLORS))
            if flagged!=sorted(coloured):raise RuntimeError('Vertex colours missing on '+', '.join(sorted(set(coloured)-set(flagged))))
            result['vertex_colour_shapes']=len(flagged)
        if parked:
            blocks={b.node_name for b in sequences[parked].controlled_blocks}
            if blocks!=set(loop):raise RuntimeError(f'{parked} controls {sorted(blocks^set(loop))} differently from FAPObjectLoop')
            result.update(parked_sequence=parked,parked_nodes=len(blocks),sequences=sorted(sequences))
        for name in extra:
            if name not in sequences:raise RuntimeError(f'{name} is missing from the NIF')
            blocks={b.node_name for b in sequences[name].controlled_blocks}
            if blocks!=set(loop):raise RuntimeError(f'{name} controls {sorted(blocks^set(loop))} differently from FAPObjectLoop')
            result.setdefault('depot_sequences',{})[name]=len(blocks)
        if extra:result['sequences']=sorted(sequences)
    return result

def verify_collision(model,nodes,doors=()):
    """Read the written NIF back: each car (and, with door_collision, door) node carries an AnimStatic keyframed body."""
    from io_scene_nifly.pyn.pynifly import NifFile
    from io_scene_nifly.pyn import bhk_autounpack as U
    result=[]
    with NifFile(str(model)) as nif:
        for name in nodes:
            coll=nif.nodes[name].collision_object;data=bytes(coll.physics_system.data)
            hdrs=U.parse_section_headers(data);h=hdrs['__data__']
            fix=U.parse_local_fixups(data,h);objs=U.parse_virtual_fixups(data,h,hdrs['__classnames__'].abs_start)
            body=U.parse_physics_props(data,h.abs_start,fix,objs)[0];inverse_mass=struct.unpack_from('<f',body.motion_cinfo_raw,4)[0]
            shapes=U.parse_bytes(data);triangles=sum(len(s.faces) for s in shapes)
            item=dict(node=name,collision_flags=coll.flags,layer=body.collision_filter_info&0x7F,dynamic_motion=body.is_dynamic,inverse_mass=inverse_mass,
                      shape_classes=sorted({c for _,c in objs}),decoded_faces=triangles)
            item['matches_vanilla_cart']=(item['collision_flags']==SYNC_ON_UPDATE and item['layer']==ANIM_STATIC_LAYER and item['dynamic_motion'] and inverse_mass==0
                                           and 'hknpCompressedMeshShape' in item['shape_classes'])
            if name in doors:
                # A door body must sit on the door node itself, below its car's motion node, so it follows the door slide.
                parent=nif.nodes[name].parent;item.update(door=True,parent=parent.name if parent else None)
                if not parent or parent.name==nif.rootNode.name:raise RuntimeError('Door collision is not below a car node: '+name)
            if not item['matches_vanilla_cart']:raise RuntimeError('Moving collision read-back differs from the vanilla cart layout: '+json.dumps(item))
            result.append(item)
    return result

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('config');args=p.parse_args(sys.argv[sys.argv.index('--')+1:]);print(json.dumps(export(args.config),indent=2))
