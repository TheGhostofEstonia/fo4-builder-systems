"""Optional vanilla station dressing. Static scenery only: lamps have no generated LIGH, benches no furniture."""
import json,math
from pathlib import Path
from train_runtime import top_records

CATALOGUE=Path(__file__).with_name('train_scenery_catalogue.json')
DEFAULTS={'shelters':True,'benches':True,'lamps':True,'signs':True,'lamp_spacing_m':12.0,
          'fences':False,'supports':False,'support_spacing_m':12.0,'support_min_height_m':2.0}
def settings(raw):
    if raw is None or raw is False:return None
    if raw is True:raw={}
    if not isinstance(raw,dict) or set(raw)-set(DEFAULTS):raise ValueError('scenery must be true, false, or a station/support settings object')
    out={**DEFAULTS,**raw}
    if any(type(out[k])!=bool for k in ('shelters','benches','lamps','signs','fences','supports')):raise ValueError('Scenery choices must be on or off')
    v=out['lamp_spacing_m']
    if type(v) not in (int,float) or not math.isfinite(v) or not 4<=v<=100:raise ValueError('Scenery lamp spacing must be 4-100 m')
    for key,low,high in (('support_spacing_m',4,100),('support_min_height_m',.5,20)):
        value=out[key]
        if type(value) not in (int,float) or not math.isfinite(value) or not low<=value<=high:raise ValueError('Scenery '+key+' must be '+str(low)+'-'+str(high)+' m')
    return out

def catalogue(esm=None):
    data=json.loads(CATALOGUE.read_text(encoding='utf-8'))['pieces']
    if esm:
        required={v['editor_id']:v for v in data.values()}
        found={r.editor_id:r for r in top_records(esm,b'STAT') if r.editor_id in required}
        import struct
        for name,p in required.items():
            record=found.get(name);fields=dict(record.subs()) if record else {}
            if not record or record.form_id&0xffffff!=p['form_id'] or list(struct.unpack('<6h',fields.get(b'OBND',b'')))!=p['bounds_units'] or fields.get(b'MODL',b'').rstrip(b'\0').decode()!=p['model']:
                raise ValueError('Installed vanilla scenery differs from the measured catalogue: '+name)
    return data

def layout(config,manifest,pieces=None,ground=None):
    options=settings(config.get('scenery'))
    if options is None:return []
    pieces=pieces or catalogue();units=float(config.get('units_per_meter',70));platforms=manifest.get('platforms') or []
    if not platforms and any(options[k] for k in ('shelters','benches','lamps','signs','fences')):raise ValueError('Scenery needs built platforms')
    result=[]
    for platform in platforms:
        station=int(platform['station']);side=platform['side'];sign=1 if side=='left' else -1
        x,y,_=platform['center_units'];z=float(platform['top_units']);yaw=float(platform['yaw_rad']);length=float(platform['length_m'])*units
        if not all(math.isfinite(v) for v in (x,y,z,yaw,length)) or length<=0 or side not in ('left','right'):raise ValueError('Invalid platform scenery geometry')
        def add(role,index,across,along,height=0,quarter_turn=False):
            p=pieces[role];scale=float(p['scale']);angle=yaw+(sign*math.pi/2 if quarter_turn else 0)
            # OBND, including an asymmetric pivot, supplies the actual local footprint.
            bounds=p['bounds_units'];local_y_extent=max(abs(bounds[1]),abs(bounds[4]))*scale
            local_x_extent=max(abs(bounds[0]),abs(bounds[3]))*scale
            extent=local_x_extent if quarter_turn else local_y_extent
            if abs(along)+extent>length/2-.25*units:return
            dx,dy=-sign*across,along
            result.append({'key':f'Station{station:02d}_{side}_{role}{index:02d}','role':role,'base':p['form_id'],'scale':scale,'bounds_units':bounds,
                'position':(x+math.cos(yaw)*dx-math.sin(yaw)*dy,y+math.sin(yaw)*dx+math.cos(yaw)*dy,z+height-bounds[2]*scale),
                'yaw':angle,'model':p['model']})
        if options['shelters']:add('shelter',0,0,0,quarter_turn=True)
        if options['benches']:add('bench',0,.3*units,0)
        if options['lamps']:
            span=max(0,length-5*units);count=max(1,math.ceil(span/(options['lamp_spacing_m']*units))+1)
            for i in range(count):
                along=-span/2+(span*i/(count-1) if count>1 else 0)
                if options['shelters'] and abs(along)<2.5*units:continue
                add('lamp',i,.8*units,along)
        if options['signs'] and options['lamps']:
            for i,direction in enumerate((-1,1)):add('sign',i,.8*units,direction*(length/2-2.5*units),height=2*units,quarter_turn=True)
        if options['fences']:result.extend(fence_layout(platform,pieces,result,units))
    if options['supports']:result.extend(support_layout(config,manifest,pieces,ground,options))
    if len(result)>256:raise ValueError('Scenery would exceed 256 references; reduce enabled pieces/stations')
    return result


def _measured(piece):
    bounds=piece.get('nif_bounds_units')
    if not isinstance(bounds,list) or len(bounds)!=6 or any(type(v) not in (int,float) or not math.isfinite(v) for v in bounds) or any(bounds[i+3]<=bounds[i] for i in range(3)):
        raise ValueError('This scenery piece has no finite measured NIF bounds: '+piece.get('editor_id','unknown'))
    return bounds


def _box_in_platform(item,platform,pieces):
    """Conservative measured-NIF XY bounds in platform coordinates, including source pivots."""
    piece=pieces[item['role']];bounds=_measured(piece);scale=item['scale'];a=item['yaw'];c,s=math.cos(a),math.sin(a)
    pyaw=platform['yaw_rad'];pc,ps=math.cos(pyaw),math.sin(pyaw);ox,oy=platform['center_units'][:2];points=[]
    for x in (bounds[0],bounds[3]):
        for y in (bounds[1],bounds[4]):
            dx=item['position'][0]+(c*x-s*y)*scale-ox;dy=item['position'][1]+(s*x+c*y)*scale-oy
            points.append((pc*dx+ps*dy,-ps*dx+pc*dy))
    return min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points)


def fence_layout(platform,pieces,existing,units=70):
    """Short, self-supporting fence panels along the outer platform edge; no end closure or stretching."""
    p=pieces['fence'];b=_measured(p);scale=float(p['scale']);width=(b[3]-b[0])*scale;length=(b[4]-b[1])*scale
    platform_width=float(platform.get('width_m',3))*units;platform_length=float(platform['length_m'])*units
    if not math.isfinite(platform_width) or platform_width<=width+4:raise ValueError('Platform too narrow for measured fence panels')
    sign=1 if platform['side']=='left' else -1;across=platform_width/2-width/2-.02*units;usable=platform_length-.5*units
    count=max(0,math.floor(usable/length));x,y,_=platform['center_units'];z=float(platform['top_units']);yaw=float(platform['yaw_rad']);c,s=math.cos(yaw),math.sin(yaw)
    station_prefix=f"Station{int(platform['station']):02d}_{platform['side']}_";obstacles=[_box_in_platform(item,platform,pieces) for item in existing if item['key'].startswith(station_prefix) and item['role']!='fence']
    out=[]
    for i in range(count):
        along=(i-(count-1)/2)*length;cx=-sign*across;box=(cx-width/2,along-length/2,cx+width/2,along+length/2)
        if any(min(box[2],o[2])-max(box[0],o[0])>1e-5 and min(box[3],o[3])-max(box[1],o[1])>1e-5 for o in obstacles):continue
        # Account for a noncentral NIF pivot and ground the actual vertices rather than rounded OBND.
        dx=cx-(b[0]+b[3])*scale/2;dy=along-(b[1]+b[4])*scale/2
        out.append({'key':station_prefix+f'fence{i:02d}','role':'fence','base':p['form_id'],'scale':scale,'bounds_units':p['bounds_units'],
                    'position':(x+c*dx-s*dy,y+s*dx+c*dy,z-b[2]*scale),'yaw':yaw,'model':p['model']})
    return out


def support_layout(config,manifest,pieces,ground,options=None):
    """Pillars from a flat ground_layout() floor to track undersides. No terrain or structure is guessed.

    Requires an explicit floor and built track metadata. Columns are uniformly scaled within 0.25..10;
    unusually tall/wide columns fail with an actionable error instead of floating above the floor.
    """
    options=options or settings(config.get('scenery'))
    if not options or not options['supports']:return []
    if not isinstance(ground,dict) or not ground.get('tiles') or not isinstance(ground.get('size_units'),(int,float)) or not math.isfinite(ground.get('top_units',math.nan)):
        raise ValueError('Track supports need an explicit built ground_layout floor')
    track=manifest.get('track') or {};track_settings=track.get('settings') or {}
    if not manifest.get('track_model') or not all(k in track_settings for k in ('rail_height_m','sleeper_height_m','sleeper_length_m')):
        raise ValueError('Track supports need built track settings and a track model')
    from object_route import Route
    route=Route(config);units=float(config.get('units_per_meter',70));p=pieces['support'];b=_measured(p)
    height=b[5]-b[2];width=max(b[3]-b[0],b[4]-b[1]);floor=float(ground['top_units']);size=float(ground['size_units'])
    if not math.isfinite(size) or size<=0:raise ValueError('Ground floor tiles need a positive size')
    floor_box=(min(t[0] for t in ground['tiles'])-size/2,min(t[1] for t in ground['tiles'])-size/2,max(t[0] for t in ground['tiles'])+size/2,max(t[1] for t in ground['tiles'])+size/2)
    depth=(float(track_settings['rail_height_m'])+float(track_settings['sleeper_height_m']))*units;offset=float(track.get('rail_top_offset_units',0) or 0)
    if not math.isfinite(depth+offset) or depth<0:raise ValueError('Invalid track underside metadata')
    count=max(1,math.ceil(route.length/options['support_spacing_m']));distances=[i*route.length/count for i in range(count+(0 if route.kind=='loop' else 1))];out=[]
    for i,distance in enumerate(distances):
        pose=route.pose(distance);x,y,z=(float(v)*units for v in pose['point']);top=z+offset-depth;gap=top-floor
        if gap<options['support_min_height_m']*units:continue
        scale=gap/height
        if not .25<=scale<=10 or width*scale>float(track_settings['sleeper_length_m'])*units:
            raise ValueError(f'Track support at {distance:.1f} m exceeds the measured column scale/footprint; use a bridge kit or lower the route')
        half=math.hypot(b[3]-b[0],b[4]-b[1])*scale/2
        if not (floor_box[0]+half<=x<=floor_box[2]-half and floor_box[1]+half<=y<=floor_box[3]-half):raise ValueError('A support footprint is outside the built ground floor')
        crossing=False
        for entry in config.get('crossings') or []:
            delta=abs(distance-float(entry['at_m']))
            if route.kind=='loop':delta=min(delta,route.length-delta)
            if delta<float(entry.get('road_width_m',6))/2+half/units:crossing=True;break
        if crossing:continue
        yaw=pose['yaw'];c,s=math.cos(yaw),math.sin(yaw);dx=-(b[0]+b[3])*scale/2;dy=-(b[1]+b[4])*scale/2
        out.append({'key':f'TrackSupport{i:03d}','role':'support','base':p['form_id'],'scale':scale,'bounds_units':p['bounds_units'],
                    'position':(x+c*dx-s*dy,y+s*dx+c*dy,floor-b[2]*scale),'yaw':yaw,'model':p['model'],
                    'contact_bottom_units':floor,'contact_top_units':top,'at_m':distance})
    return out
