"""Railway operations analysis for train projects: pure Python over object_route timing (no Blender, never game Data).

write_reports(config, manifest, output_dir) writes operations-report.json/.md (headway, signals passed at danger, signal
utilisation, crossing adequacy, platform/door alignment, dwell and schedule slack, grade/curve/leg speeds), route-plan.svg
(plan view coloured by speed cap), timetable-diagram.svg (time-distance string lines) and speed-profile.svg.
Manifest fields read (all optional): cars[] (offset_m, length_m, doors, doors_right, door_sill_m), consist_length_m, trains,
signals {clear_before_departure_s, signals[] with at_m/direction/station/block_m/red_frames}, crossings[] (at_m, warning_s,
road_width_m), platforms[] (station, side, center_units, length_m), platform_settings, platform_left_door_side,
units_per_meter, min_headway_m, depot.path_m. Config keys win; the manifest fills in what the config lacks.
CLI: python train_operations.py PROJECT.json [--manifest PATH] [--out DIR]
"""
from pathlib import Path
import bisect,json,math,re,sys
from object_route import (Route,G,train_phase,timeline,overlaps,runs,signal_layout,signal_states,crossing_layout,
                          crossing_states,boom_motion,BOOM_TRAVEL_S)

TIMESCALE=20  # mirrors train_runtime.DEFAULT_TIMESCALE
CROSSING_MARGIN_S=5.0;DWELL_MARGIN_S=1.0;SILL_TOLERANCE_M=0.3;SCHEDULE_TIGHT_S=10.0
PLATFORM_DEFAULTS={'height_m':1.1,'edge_offset_m':1.6,'width_m':4.0}  # blender_object_export defaults
FILES={'report_json':'operations-report.json','report_md':'operations-report.md','route_plan':'route-plan.svg',
       'timetable_diagram':'timetable-diagram.svg','speed_profile':'speed-profile.svg'}
SPEED_COLOURS=('#d73027','#fc8d59','#e0b000','#91cf60','#1a9850')

# ---- helpers ------------------------------------------------------------------------------------------
def clean(v):
    if isinstance(v,float):return v if math.isfinite(v) else None
    if isinstance(v,dict):return {k:clean(x) for k,x in v.items()}
    if isinstance(v,(list,tuple)):return [clean(x) for x in v]
    return v

def cyclic_runs(states):
    """runs() over one cycle with a run crossing the wrap merged (its start goes negative)."""
    r=runs(states);n=len(states)
    if len(r)>1 and r[0][0]==0 and r[-1][1]==n:r[0]=[r[-1][0]-n,r[0][1]];r.pop()
    return r

def interval_gap(route,a1,b1,a2,b2):
    """Smallest along-route distance between two spans (0 when they touch); loops wrap."""
    shifts=(-route.length,0,route.length) if route.kind=='loop' else (0,)
    return min(max(0.0,a2+s-b1,a1-b2-s) for s in shifts)

def extents(manifest):
    """(front, rear, cars, source): how far the consist reaches ahead of/behind its lead point (car 1 centre)."""
    cars=manifest.get('cars') or []
    if cars:
        return max(c['length_m']/2-c['offset_m'] for c in cars),max(c['offset_m']+c['length_m']/2 for c in cars),cars,'cars'
    length=manifest.get('consist_length_m')
    if length:return length/2,length/2,[{'offset_m':0.0,'length_m':float(length)}],'consist_length_m'
    return 0.0,0.0,[],'none'

def names(config,route):
    given=config.get('station_names')
    return list(given) if isinstance(given,list) and len(given)==len(route.stations) else [f'Station {i+1}' for i in range(len(route.stations))]

def right_of(route,d):
    """Plan unit vector to the right of forward travel at d (car-local +X)."""
    (ax,ay,_),_=route.point(d-.5);(bx,by,_),_=route.point(d+.5);n=math.hypot(bx-ax,by-ay) or 1
    return (by-ay)/n,-(bx-ax)/n

def cap_parts(route,d):
    """Speed caps at route distance d: speed_m_s, curve (max_lateral_m_s2) and zone (speed_limits)."""
    parts={'speed':route.speed}
    if route.lateral is not None:
        pose=route.pose(d);k=abs(pose['curvature'])
        if k>1e-9:parts['curve']=math.sqrt((route.lateral+G*math.tan(abs(pose['bank'])))/k)
    x=d%route.length if route.kind=='loop' else d
    zone=[v for a,b,v in route.zones if a<=x<=b]
    if zone:parts['zone']=min(zone)
    return parts

def clock(minutes):m=math.floor(minutes)%1440;return f'{m//60:02d}:{m%60:02d}'

def schedule_slots(raw):
    def parse(t):
        m=re.fullmatch(r'(\d{1,2}):(\d{2})',str(t));return int(m[1])*60+int(m[2])
    first,last,every=parse(raw['first_departure']),parse(raw['last_departure']),float(raw['every_minutes'])
    return every,[first+k*every for k in range(math.floor((last-first)/every)+1)]

# ---- analysis -----------------------------------------------------------------------------------------
class Context:
    """Route, consist extents and per-frame occupancy shared by the report and the diagrams."""
    def __init__(self,config,manifest,route=None):
        self.config,self.manifest=config,manifest or {};m=self.manifest
        self.route=r=route or Route(config);self.F=r.frames;self.fps=r.fps;self.cycle=r.frames/r.fps;self.L=r.length
        self.count=int(config.get('trains',m.get('trains',1)) or 1)
        self.front,self.rear,self.cars,self.extent_source=extents(m);self.consist=self.front+self.rear
        self.names=names(config,r);self.rows=timeline(r,self.count,self.front,self.rear)
        self.units=float(m.get('units_per_meter',config.get('units_per_meter',70)))
        if 'signals' in config:self.signals,self.clear=signal_layout(r,config['signals'],self.front,self.rear)
        elif isinstance(m.get('signals'),dict):
            self.signals=[dict(s) for s in m['signals']['signals']];self.clear=float(m['signals'].get('clear_before_departure_s',5))
        else:self.signals,self.clear=[],0.0
        self.red=signal_states(r,self.signals,self.rows,self.clear) if self.signals else []
        if 'crossings' in config:self.crossings=crossing_layout(r,config['crossings'])
        else:self.crossings=[{k:c[k] for k in ('name','at_m','warning_s','road_width_m')} for c in m.get('crossings') or []]
        self.lowered=[crossing_states(r,c,self.rows) for c in self.crossings]
        self.samples=[r.sample(f) for f in range(self.F+1)]

    def phase_sample(self,frame,k):return self.route.sample(train_phase(self.route,frame%self.F,k,self.count))

class Findings(list):
    def add(self,severity,code,message,m=None,s=None,station=None):
        loc={k:v for k,v in (('m',m),('s',s),('station',station)) if v is not None}
        self.append({'severity':severity,'code':code,'message':message,'location':clean(loc)})

def headway(ctx):
    """Smallest front-to-rear gap between consecutive trains over the cycle (same rule as the exporter's check)."""
    r=ctx.route;n=ctx.count
    if n<2:return None
    best=(math.inf,0,0,0)
    for f,row in enumerate(ctx.rows):
        for k in range(n):
            a,b=row[k],row[(k+1)%n]
            if r.kind=='loop':gap=((b['lo']-a['lo'])%r.length)-ctx.front-ctx.rear
            else:gap=max(b['lo']-a['hi'],a['lo']-b['hi'])
            if gap<best[0]:best=(gap,f,k,a['lo']+ctx.rear)
    gap,f,k,d=best
    return {'min_gap_m':gap,'frame':f,'time_s':f/ctx.fps,'train':k+1,'train_ahead':(k+1)%n+1,'at_m':d%r.length if r.kind=='loop' else d}

def red_for(ctx,sig,row,k):
    """Is the signal red for train k: another train in its block, or another train held at the station behind it."""
    a,b=sig['block_m'];direction=1 if sig['direction']=='forward' else -1
    return any(j!=k and (overlaps(ctx.route,t['lo'],t['hi'],a,b) or (sig['station'] is not None and t['station']==sig['station']
               and t['direction']==direction and t['remaining_s']>ctx.clear+1e-9)) for j,t in enumerate(row))

def spads(ctx):
    """Frames where a train's front passes a signal (in its direction) that was red for that train the frame before."""
    out=[];r=ctx.route
    for sig in ctx.signals:
        p=sig['at_m'];fwd=sig['direction']=='forward'
        for k in range(ctx.count):
            for f in range(1,ctx.F+1):
                a=ctx.rows[f-1][k]['hi' if fwd else 'lo'];b=ctx.rows[f][k]['hi' if fwd else 'lo']
                if r.kind=='loop':
                    delta=(b-a)%r.length;crossed=1e-9<delta<r.length/2 and 0<(p-a)%r.length<=delta
                else:crossed=a<p<=b if fwd else b<=p<a
                if crossed and red_for(ctx,sig,ctx.rows[f-1],k):
                    out.append({'signal':sig['name'],'train':k+1,'frame':f,'time_s':f/ctx.fps,'at_m':p})
    return out

def signal_use(ctx,findings):
    out=[];given={s['name']:s for s in (ctx.manifest.get('signals') or {}).get('signals',[])} if isinstance(ctx.manifest.get('signals'),dict) else {}
    for i,(sig,red) in enumerate(zip(ctx.signals,ctx.red)):
        cyc=red[:ctx.F];spans=cyclic_runs(cyc);longest=max((b-a for a,b in spans),default=0)/ctx.fps
        entry={'name':sig['name'],'number':i+1,'at_m':sig['at_m'],'direction':sig['direction'],'block_m':sig['block_m'],
               'red_fraction':sum(cyc)/ctx.F,'longest_red_s':longest,'always_red':all(cyc),'never_red':not any(cyc),
               'red_intervals_s':[[a/ctx.fps,b/ctx.fps] for a,b in runs(red)]};out.append(entry)
        loc=dict(m=sig['at_m'])
        if entry['always_red']:findings.add('warning','SIGNAL_ALWAYS_RED',f"{sig['name']} is red for the whole cycle: its block is never free, so there are fewer signals than the trains need.",**loc)
        elif entry['never_red']:findings.add('warning','SIGNAL_NEVER_RED',f"{sig['name']} never shows red: it protects nothing; remove or move it.",**loc)
        else:findings.add('info','SIGNAL_UTILISATION',f"{sig['name']} red {entry['red_fraction']*100:.0f}% of the cycle, longest {longest:.1f} s.",**loc)
        old=given.get(sig['name'])
        if old and 'red_frames' in old and old['red_frames']!=runs(red):
            findings.add('warning','SIGNAL_MANIFEST_MISMATCH',f"{sig['name']} red frames differ from the built manifest; rebuild the project.",**loc)
    return out

def crossing_checks(ctx,findings,platform_spans):
    out=[];r=ctx.route;F=ctx.F
    for c,(lowered,_) in zip(ctx.crossings,ctx.lowered):
        x,h=c['at_m'],c['road_width_m']/2;motion=boom_motion(lowered,ctx.fps);approaches=[]
        for k in range(ctx.count):
            occ=[overlaps(r,row[k]['lo'],row[k]['hi'],x-h,x+h) for row in ctx.rows[:F]]
            for s,e in cyclic_runs(occ):
                j,n=s,0
                while n<F and motion[(j-1)%F]>=1-1e-9:j-=1;n+=1
                down=motion[s%F]>=1-1e-9;margin=(s-j)/ctx.fps if n<F else math.inf
                speeds=[abs(ctx.phase_sample(f,k)['velocity']) for f in range(s,e)]
                a={'train':k+1,'arrive_s':(s%F)/ctx.fps,'clear_s':(e%F)/ctx.fps,'booms_down':down,'down_before_arrival_s':margin if down else 0.0,
                   'approach_speed_m_s':abs(ctx.phase_sample(s,k)['velocity']),'max_speed_m_s':max(speeds,default=0.0)};approaches.append(a)
                loc=dict(m=x,s=a['arrive_s'])
                if not down:findings.add('error','CROSSING_NOT_DOWN',f"{c['name']}: booms are not fully down when train {k+1} reaches the road.",**loc)
                elif margin<CROSSING_MARGIN_S:
                    findings.add('warning','CROSSING_MARGIN_SHORT',f"{c['name']}: booms fully down only {margin:.1f} s before train {k+1} arrives at "
                                 f"{a['approach_speed_m_s']:.1f} m/s (want >= {CROSSING_MARGIN_S:g} s after the {BOOM_TRAVEL_S:g} s lowering); "
                                 f"raise warning_s to at least {BOOM_TRAVEL_S+CROSSING_MARGIN_S:g}.",**loc)
                else:findings.add('info','CROSSING_APPROACH',f"{c['name']}: train {k+1} arrives {margin:.1f} s after booms are down, max {a['max_speed_m_s']:.1f} m/s on the road.",**loc)
        stops=[]
        for i,d in enumerate(r.stations):
            stand=(d-ctx.rear,d+ctx.front);gap=interval_gap(r,x-h,x+h,*stand)
            for side,(a,b) in platform_spans.get(i,{}).items():
                if overlaps(r,a,b,x-h,x+h) or interval_gap(r,x-h,x+h,a,b)==0:
                    findings.add('error','CROSSING_IN_PLATFORM',f"{c['name']} lies inside the {side} platform of {ctx.names[i]}.",m=x,station=ctx.names[i])
            if gap==0:findings.add('error','CROSSING_BLOCKED_AT_STOP',f"{c['name']}: a train standing at {ctx.names[i]} covers the road for its whole dwell.",m=x,station=ctx.names[i])
            elif gap<ctx.consist:findings.add('warning','CROSSING_NEAR_STOP',f"{c['name']} is {gap:.1f} m from a train standing at {ctx.names[i]} (less than the {ctx.consist:.1f} m consist): booms stay down through the stop.",m=x,station=ctx.names[i])
            stops.append({'station':ctx.names[i],'gap_m':gap})
        out.append({**c,'approaches':approaches,'station_gaps':stops,'lowered_intervals_s':[[a/ctx.fps,b/ctx.fps] for a,b in runs(lowered)]})
    return out

def platform_mid(ctx,d,p):
    """Along-route centre of a built platform: project its centre_units onto the route near the station."""
    x,y=p['center_units'][0]/ctx.units,p['center_units'][1]/ctx.units;span=ctx.consist+float(p.get('length_m',0))+5
    best=min((math.hypot(ctx.route.point(d+o)[0][0]-x,ctx.route.point(d+o)[0][1]-y),o) for o in (i*.25-span for i in range(int(8*span)+1)))
    return d+best[1]

def platforms(ctx,findings):
    """Per station and door side: platform span vs car spans while standing, and height vs door sill."""
    r=ctx.route;m=ctx.manifest;built={}
    for p in m.get('platforms') or []:built.setdefault(int(p['station']),{})[p['side']]=p
    configured='platforms' in ctx.config or bool(built)
    settings={**PLATFORM_DEFAULTS,'length_m':ctx.consist+4,**(m.get('platform_settings') or {}),**(ctx.config.get('platforms') or {})}
    out=[];spans={};sills=[c.get('door_sill_m') for c in ctx.cars if c.get('door_sill_m') is not None]
    for i,d in enumerate(r.stations):
        door=r.station_doors[i];sides={'left':['left'],'right':['right'],'both':['left','right'],'none':[]}[door]
        for side in sides:
            if not configured:continue
            p=built.get(i,{}).get(side)
            if p is None and built:
                findings.add('warning','PLATFORM_MISSING',f"{ctx.names[i]} opens {side} doors but the build has no {side} platform.",m=d,station=ctx.names[i]);continue
            length=float(p['length_m']) if p else float(settings['length_m']);mid=platform_mid(ctx,d,p) if p and 'center_units' in p else d+(ctx.front-ctx.rear)/2
            a,b=mid-length/2,mid+length/2;spans.setdefault(i,{})[side]=(a,b)
            key='doors' if side=='left' else 'doors_right';outside=[]
            for n,car in enumerate(ctx.cars):
                if key in car and not car[key]:continue  # this car has no doors on that side
                lo,hi=d-car['offset_m']-car['length_m']/2,d-car['offset_m']+car['length_m']/2
                if lo<a-.05 or hi>b+.05:outside.append({'car':n+1,'from_m':lo,'to_m':hi})
            entry={'station':ctx.names[i],'index':i,'side':side,'platform_m':[a,b],'length_m':length,'cars_outside':outside,'from_manifest':bool(p)}
            loc=dict(m=d,station=ctx.names[i])
            if outside:findings.add('error','PLATFORM_DOORS_OUTSIDE',f"{ctx.names[i]} ({side}): car(s) {', '.join(str(o['car']) for o in outside)} overhang the {length:.1f} m platform; doors there open onto the trackside.",**loc)
            elif ctx.cars:findings.add('info','PLATFORM_DOORS_OK',f"{ctx.names[i]} ({side}): every car with {side} doors stands within the {length:.1f} m platform (checked by car bounds).",**loc)
            height=float(settings['height_m']);entry['height_m']=height
            for sill in sills:
                if abs(sill-height)>SILL_TOLERANCE_M:findings.add('warning','PLATFORM_HEIGHT_MISMATCH',f"{ctx.names[i]}: platform top {height:.2f} m vs door sill {sill:.2f} m above rail.",**loc)
            out.append(entry)
    if out and not sills:findings.add('info','PLATFORM_HEIGHT_UNVERIFIED','Platform height against the door sill is unverified: the manifest has no door sill height (cars[].door_sill_m).')
    return out,spans

def dwell_checks(ctx,findings):
    r=ctx.route;out=[];cycle_door=2*r.door_time+r.hold
    for i,(dwell,door) in enumerate(zip(r.station_dwell,r.station_doors)):
        need=cycle_door+DWELL_MARGIN_S if door!='none' else 0.0;slack=dwell-need
        out.append({'station':ctx.names[i],'dwell_s':dwell,'doors':door,'needed_s':need,'slack_s':slack})
        if door!='none' and slack<0:findings.add('warning','DWELL_MARGIN_SHORT',f"{ctx.names[i]}: dwell {dwell:g} s leaves {dwell-cycle_door:.1f} s after the door cycle (open {r.door_time:g} + hold {r.hold:g} + close {r.door_time:g} s); want >= {DWELL_MARGIN_S:g} s.",m=r.stations[i],station=ctx.names[i])
    raw=ctx.config.get('schedule');plan=None
    if isinstance(raw,dict):
        every,slots=schedule_slots(raw);slot_s=every*60/TIMESCALE;slack=slot_s-ctx.cycle
        plan={'every_minutes':every,'slot_seconds':slot_s,'cycle_seconds':ctx.cycle,'slack_s':slack,'timescale':TIMESCALE,'slots':[clock(s) for s in slots]}
        if slack<0:findings.add('error','SCHEDULE_OVERRUN',f"Slots every {every:g} game min are {slot_s:.1f} s at TimeScale {TIMESCALE}, shorter than the {ctx.cycle:.1f} s cycle.")
        elif slack<SCHEDULE_TIGHT_S:findings.add('warning','SCHEDULE_SLACK_TIGHT',f"Only {slack:.1f} s between the end of a cycle and the next slot at TimeScale {TIMESCALE}.")
        else:findings.add('info','SCHEDULE_SLACK',f"{slack:.1f} s slack per {slot_s:.1f} s slot ({every:g} game min at TimeScale {TIMESCALE}); {len(slots)} slots a day.")
    return out,plan

def leg_speeds(ctx):
    r=ctx.route;peak=[0.0]*len(r.legs)
    for f,s in enumerate(ctx.samples[:ctx.F]):peak[max(0,bisect.bisect_right(r.starts,f)-1)]=max(peak[max(0,bisect.bisect_right(r.starts,f)-1)],abs(s['velocity']))
    order=r.stops;out=[]
    for i,(s,frames) in enumerate(zip(order,r.travel)):
        e={'leg':i,'from':ctx.names[s],'to':ctx.names[order[(i+1)%len(order)]],'length_m':abs(r.legs[i]),'seconds':frames/ctx.fps,'peak_m_s':peak[i]}
        if r.profiled:e['binding']=r.profiles[i]['binding']
        out.append(e)
    return out

def analyse(config,manifest=None,route=None):
    """The operations report as a dict (no files)."""
    ctx=Context(config,manifest or {},route);return report(ctx),ctx

def report(ctx):
    f=Findings();r=ctx.route
    if ctx.extent_source!='cars':f.add('info','EXTENTS_ASSUMED',f"Consist extents from {ctx.extent_source}: front {ctx.front:.1f} m, rear {ctx.rear:.1f} m.")
    hw=headway(ctx)
    if hw:
        limit=float(ctx.config.get('min_headway_m',ctx.manifest.get('min_headway_m',0)) or 0)
        sev,code=('error','HEADWAY_BELOW_LIMIT') if hw['min_gap_m']<limit else ('info','HEADWAY_MIN')
        f.add(sev,code,f"Minimum headway {hw['min_gap_m']:.1f} m (train {hw['train']} behind train {hw['train_ahead']}) at {hw['time_s']:.1f} s"+(f"; limit {limit:g} m." if limit else '.'),m=hw['at_m'],s=hw['time_s'])
    spad=spads(ctx)
    for e in spad:f.add('error','SPAD',f"Train {e['train']} passes {e['signal']} at danger at {e['time_s']:.1f} s.",m=e['at_m'],s=e['time_s'])
    sig=signal_use(ctx,f);plats,spans=platforms(ctx,f);cross=crossing_checks(ctx,f,spans);dwell,plan=dwell_checks(ctx,f)
    rep=r.report(ctx.rear,ctx.front)
    for w in rep['warnings']:f.add('warning','ROUTE_WARNING',w)
    legs=leg_speeds(ctx)
    for e in legs:f.add('info','LEG_PEAK_SPEED',f"{e['from']} -> {e['to']}: peak {e['peak_m_s']:.1f} m/s over {e['length_m']:.1f} m in {e['seconds']:.1f} s"+(f" (binding: {', '.join(e['binding'])})" if e.get('binding') else '')+'.',s=None)
    keys=('route_type','length_m','cycle_seconds','max_speed_m_s','max_accel_m_s2','max_uncompensated_lateral_m_s2','min_curve_radius_m','max_grade_percent','max_bank_deg')
    summary={s:sum(1 for x in f if x['severity']==s) for s in ('error','warning','info')}
    return clean({'route':{'kind':r.kind,'length_m':r.length,'cycle_seconds':ctx.cycle,'fps':ctx.fps,'trains':ctx.count,'stations':ctx.names,
            'front_m':ctx.front,'rear_m':ctx.rear,'consist_length_m':ctx.consist,'extents_from':ctx.extent_source},
        'summary':summary,'spad_count':len(spad),'spads':spad,'headway':hw,'signals':sig,'crossings':cross,'platforms':plats,
        'dwell':dwell,'schedule':plan,'route_report':{k:rep[k] for k in keys},'legs':legs,'findings':list(f)})

# ---- SVG ------------------------------------------------------------------------------------------------
def esc(t):return str(t).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('"','&quot;')
def num(v):return f'{v:.1f}'.rstrip('0').rstrip('.') if abs(v)<1e7 else '0'
def pts(seq):return ' '.join(f'{num(x)},{num(y)}' for x,y in seq)
def svg(w,h,body,title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {num(w)} {num(h)}" width="{num(w)}" height="{num(h)}" '
            f'font-family="Segoe UI, Arial, sans-serif" font-size="12">\n<title>{esc(title)}</title>\n<rect width="100%" height="100%" fill="#ffffff"/>\n'
            +'\n'.join(body)+'\n</svg>\n')
def text(x,y,t,anchor='start',size=12,fill='#222',extra=''):
    return f'<text x="{num(x)}" y="{num(y)}" text-anchor="{anchor}" font-size="{size}" fill="{fill}"{extra}>{esc(t)}</text>'
def nice(span,target=6):
    raw=span/max(1,target);mag=10**math.floor(math.log10(raw)) if raw>0 else 1
    return next(m*mag for m in (1,2,2.5,5,10) if m*mag>=raw)

def route_plan_svg(ctx):
    r=ctx.route;m=ctx.manifest;n=max(2,math.ceil(r.length));ds=r.length/n
    track=[r.point(i*ds)[0][:2] for i in range(n+1)];caps=[min(cap_parts(r,(i+.5)*ds).values()) for i in range(n)]
    lo,hi=min(caps),max(caps);step=(hi-lo)/len(SPEED_COLOURS) if hi>lo+1e-6 else 0
    def band(v):return 0 if not step else min(len(SPEED_COLOURS)-1,int((v-lo)/step))
    left=1 if m.get('platform_left_door_side')=='+X' else -1
    _,report_spans=platforms(ctx,Findings());polys=[]
    for i,sides in report_spans.items():
        for side,(a,b) in sides.items():
            p=next((p for p in m.get('platforms') or [] if int(p['station'])==i and p['side']==side),None)
            if p and 'center_units' in p:
                mid=(a+b)/2;(x,y,_),_=r.point(mid);rx,ry=right_of(r,mid);sign=1 if (p['center_units'][0]/ctx.units-x)*rx+(p['center_units'][1]/ctx.units-y)*ry>0 else -1
            else:sign=left if side=='left' else -left
            s={**PLATFORM_DEFAULTS,**(m.get('platform_settings') or {})};e,w=float(s['edge_offset_m']),float(s['width_m']);inner=[];outer=[]
            for j in range(11):
                d=a+(b-a)*j/10;(x,y,_),_=r.point(d);rx,ry=right_of(r,d)
                inner.append((x+sign*e*rx,y+sign*e*ry));outer.append((x+sign*(e+w)*rx,y+sign*(e+w)*ry))
            polys.append(inner+outer[::-1])
    depot=[tuple(p[:2]) for p in (m.get('depot') or {}).get('path_m') or []]
    allp=track+[q for p in polys for q in p]+depot;minx,maxx=min(p[0] for p in allp),max(p[0] for p in allp);miny,maxy=min(p[1] for p in allp),max(p[1] for p in allp)
    span=max(maxx-minx,maxy-miny,1);margin=span*.08+12;S=760/span;W=(maxx-minx+2*margin)*S+230;H=max((maxy-miny+2*margin)*S,420)
    def P(x,y):return ((x-minx+margin)*S,(maxy-y+margin)*S)
    body=[text(12,20,'Route plan (north up)',size=15,extra=' font-weight="bold"')]
    for poly in polys:body.append(f'<polygon class="platform" points="{pts(P(*q) for q in poly)}" fill="#c9c6bd" stroke="#8a867a" stroke-width="1"/>')
    if depot:body.append(f'<polyline class="depot" points="{pts(P(*q) for q in depot)}" fill="none" stroke="#777" stroke-width="2" stroke-dasharray="6 4"/>')
    i=0
    while i<n:
        j=i
        while j+1<n and band(caps[j+1])==band(caps[i]):j+=1
        body.append(f'<polyline class="track" points="{pts(P(*q) for q in track[i:j+2])}" fill="none" stroke="{SPEED_COLOURS[band(caps[i])]}" stroke-width="4" stroke-linejoin="round"/>');i=j+1
    for c in ctx.crossings:
        (x,y,_),_=r.point(c['at_m']);rx,ry=right_of(r,c['at_m']);tx,ty=-ry,rx;h=c['road_width_m']/2;g=[]
        for off in (-h,h):g.append(f'<line x1="{num(P(x+off*tx-9*rx,y+off*ty-9*ry)[0])}" y1="{num(P(x+off*tx-9*rx,y+off*ty-9*ry)[1])}" x2="{num(P(x+off*tx+9*rx,y+off*ty+9*ry)[0])}" y2="{num(P(x+off*tx+9*rx,y+off*ty+9*ry)[1])}" stroke="#333" stroke-width="1.5"/>')
        X,Y=P(x,y);g.append(f'<path d="M{num(X-5)},{num(Y-5)} L{num(X+5)},{num(Y+5)} M{num(X-5)},{num(Y+5)} L{num(X+5)},{num(Y-5)}" stroke="#b00" stroke-width="2"/>')
        body.append(f'<g class="crossing">{"".join(g)}{text(X+8,Y-8,c["name"].replace("FAP",""),size=10)}</g>')
    for k,sig in enumerate(ctx.signals):
        d=sig['at_m'];(x,y,_),_=r.point(d);rx,ry=right_of(r,d);s=3 if sig['direction']=='forward' else -3;X,Y=P(x+s*rx,y+s*ry)
        body.append(f'<g class="signal"><circle cx="{num(X)}" cy="{num(Y)}" r="5" fill="#222" stroke="#fff" stroke-width="1"/>{text(X,Y+3.5,k+1,"middle",8,"#fff")}</g>')
    for i,d in enumerate(r.stations):
        (x,y,_),_=r.point(d);X,Y=P(x,y)
        body.append(f'<g class="station"><circle cx="{num(X)}" cy="{num(Y)}" r="6" fill="#fff" stroke="#000" stroke-width="2"/>{text(X+9,Y-9,ctx.names[i],size=12,extra=" font-weight=\"bold\"")}</g>')
    for d in ([r.length*.15] if r.kind=='loop' else [r.length*.3,r.length*.7]):
        (x,y,_),_=r.point(d);(bx,by,_),_=r.point(d+1);ux,uy=bx-x,by-y;L=math.hypot(ux,uy) or 1;ux,uy=ux/L,uy/L
        a=8/S;tip=P(x+ux*a*1.5,y+uy*a*1.5);b1=P(x-uy*a,y+ux*a);b2=P(x+uy*a,y-ux*a)
        body.append(f'<polygon class="direction" points="{pts([tip,b1,b2])}" fill="#000"/>')
        if r.kind=='shuttle':tip=P(x-ux*a*1.5,y-uy*a*1.5);body.append(f'<polygon class="direction" points="{pts([tip,b1,b2])}" fill="#000"/>')
    bar=nice(span/4,1);x0,y0=20,H-24
    body+= [f'<line x1="{x0}" y1="{num(y0)}" x2="{num(x0+bar*S)}" y2="{num(y0)}" stroke="#000" stroke-width="3"/>',text(x0+bar*S/2,y0-6,f'{num(bar)} m','middle')]
    nx=W-215;body+=[f'<path d="M{num(nx+20)},36 l-8,22 l8,-6 l8,6 z" fill="#000"/>',text(nx+20,32,'N','middle',13,extra=' font-weight="bold"')]
    ly=80;body.append(text(nx,ly,'Speed cap (m/s)',size=12,extra=' font-weight="bold"'))
    for k,colour in enumerate(SPEED_COLOURS if step else SPEED_COLOURS[:1]):
        a=lo+k*step;b=a+step if step else hi;y=ly+12+k*18
        body+=[f'<rect x="{num(nx)}" y="{num(y)}" width="22" height="8" fill="{colour}"/>',text(nx+30,y+8,f'{a:.1f} - {b:.1f}' if step else f'{a:.1f}')]
    y=ly+30+len(SPEED_COLOURS)*18
    for label,shape in (('Station','<circle cx="{x}" cy="{y}" r="5" fill="#fff" stroke="#000" stroke-width="2"/>'),('Signal (number)','<circle cx="{x}" cy="{y}" r="5" fill="#222"/>'),
                        ('Level crossing','<path d="M{a},{b} l8,8 M{a},{c} l8,-8" stroke="#b00" stroke-width="2"/>'),('Platform','<rect x="{a}" y="{b}" width="12" height="8" fill="#c9c6bd"/>')):
        body+=[shape.format(x=nx+8,y=y,a=nx+4,b=y-4,c=y+4),text(nx+24,y+4,label)];y+=20
    body.append(text(nx,y+6,f'Length {r.length:.0f} m, {r.kind}',size=11,fill='#555'))
    return svg(W,H,body,'Route plan')

def timetable_svg(ctx):
    r=ctx.route;C=ctx.cycle;T=1.5*C
    left,top,pw,ph=70,40,900,460;maxd=r.length;W=left+pw+140
    def X(t):return left+t/T*pw
    def Y(d):return top+ph-d/maxd*ph
    body=[text(12,22,'Time-distance diagram (one and a half cycles)',size=15,extra=' font-weight="bold"')]
    ts=nice(T,10);t=0
    while t<=T+1e-9:body+=[f'<line x1="{num(X(t))}" y1="{top}" x2="{num(X(t))}" y2="{top+ph}" stroke="#e4e4e4"/>',text(X(t),top+ph+16,f'{num(t)} s','middle',10)];t+=ts
    dsx=nice(maxd,8);d=0
    while d<=maxd+1e-9:body+=[f'<line x1="{left}" y1="{num(Y(d))}" x2="{left+pw}" y2="{num(Y(d))}" stroke="#eeeeee"/>',text(left-6,Y(d)+4,f'{num(d)} m','end',10)];d+=dsx
    body.append(f'<line x1="{num(X(C))}" y1="{top}" x2="{num(X(C))}" y2="{top+ph}" stroke="#999" stroke-dasharray="4 3"/>')
    def periodic(a,b):
        for n in (-1,0,1,2):
            lo,hi=max(0,a+n*C),min(T,b+n*C)
            if hi>lo:yield lo,hi
    for i,d in enumerate(r.stations):body+=[f'<line class="station-line" x1="{left}" y1="{num(Y(d))}" x2="{left+pw}" y2="{num(Y(d))}" stroke="#555" stroke-dasharray="2 3"/>',text(left+pw+6,Y(d)+4,ctx.names[i],size=11,extra=' class="station-label"')]
    stops=r.timetable()['stops']
    for k in range(ctx.count):
        off=train_phase(r,0,k,ctx.count)/ctx.fps
        for s in stops:
            for a,b in periodic(s['arrive_s']-off,s['depart_s']-off):body.append(f'<rect class="dwell" x="{num(X(a))}" y="{num(Y(s["distance_m"])-3)}" width="{num(X(b)-X(a))}" height="6" fill="#9ecae1" opacity="0.8"/>')
    for i,(sig,red) in enumerate(zip(ctx.signals,ctx.red)):
        for a,b in runs(red[:ctx.F]):
            for lo,hi in periodic(a/ctx.fps,b/ctx.fps):body.append(f'<rect class="signal-red" x="{num(X(lo))}" y="{num(Y(sig["at_m"])-1.5)}" width="{num(X(hi)-X(lo))}" height="3" fill="#d62728" opacity="0.75"/>')
        body.append(text(left+pw+6,Y(sig['at_m'])+3,f'S{i+1}',size=9,fill='#d62728'))
    for c,(lowered,_) in zip(ctx.crossings,ctx.lowered):
        h=max(4,c['road_width_m']/maxd*ph)
        for a,b in runs(lowered[:ctx.F]):
            for lo,hi in periodic(a/ctx.fps,b/ctx.fps):body.append(f'<rect class="crossing-band" x="{num(X(lo))}" y="{num(Y(c["at_m"])-h/2)}" width="{num(X(hi)-X(lo))}" height="{num(h)}" fill="#ff9f1c" opacity="0.45"/>')
        body.append(text(left+pw+6,Y(c['at_m'])+3,c['name'].replace('FAP',''),size=9,fill='#b86e00'))
    colours=('#1f3a93','#2ca02c','#9467bd','#8c564b','#e377c2','#17becf');step=max(1,round(ctx.fps/5))
    for k in range(ctx.count):
        segs=[[]];last=None
        for f in range(0,int(1.5*ctx.F)+1,step):
            d=ctx.phase_sample(f,k)['distance'];d=d%r.length if r.kind=='loop' else d
            if last is not None and abs(d-last)>maxd/2:segs.append([])
            segs[-1].append((X(f/ctx.fps),Y(d)));last=d
        lines=''.join(f'<polyline points="{pts(s)}" fill="none" stroke="{colours[k%6]}" stroke-width="1.8"/>' for s in segs if len(s)>1)
        body.append(f'<g class="train" data-train="{k+1}">{lines}</g>')
    ly=top+ph+36;x=left
    for k in range(ctx.count):body+=[f'<line x1="{x}" y1="{ly}" x2="{x+22}" y2="{ly}" stroke="{colours[k%6]}" stroke-width="2"/>',text(x+26,ly+4,f'Train {k+1}')];x+=90
    for label,colour in (('Dwell','#9ecae1'),('Signal red','#d62728'),('Crossing lowered','#ff9f1c')):body+=[f'<rect x="{x}" y="{ly-4}" width="22" height="8" fill="{colour}"/>',text(x+26,ly+4,label)];x+=130
    H=ly+20;raw=ctx.config.get('schedule')
    if isinstance(raw,dict):
        every,slots=schedule_slots(raw);y0=H+20;body.append(f'<g class="schedule">{text(left,y0,f"Game-clock departures (every {every:g} min, TimeScale {TIMESCALE})",size=13,extra=" font-weight=\"bold\"")}')
        rows=[]
        for s in slots[:30]:
            parts=[f"{ctx.names[st['station']]} {clock(s+st['depart_s']*TIMESCALE/60)}" for st in stops]
            rows.append(f"{clock(s)}  slot: "+', '.join(parts))
        if len(slots)>30:rows.append(f'... {len(slots)-30} more slots')
        for j,line in enumerate(rows):body.append(text(left+(j//16)*450,y0+20+(j%16)*16,line,size=11))
        body.append('</g>');H=y0+30+min(16,len(rows))*16
    return svg(W,H,body,'Time-distance diagram')

def speed_svg(ctx):
    r=ctx.route;left,top,pw,ph=70,40,900,360;W=left+pw+80;H=top+ph+70;xs=[0.0];pos=[s['distance'] for s in ctx.samples]
    for a,b in zip(pos,pos[1:]):xs.append(xs[-1]+abs(b-a))
    total=xs[-1] or 1;v=[abs(s['velocity']) for s in ctx.samples]
    capv=[];lat=[]
    for d,s in zip(pos,ctx.samples):
        caps=cap_parts(r,d);capv.append(min(caps.values()));pose=r.pose(d);lat.append(s['velocity']**2*pose['curvature']-G*math.tan(pose['bank']))
    vmax=max(max(v),r.speed)*1.15;amax=max(max(abs(a) for a in lat),.5)*1.15
    def X(x):return left+x/total*pw
    def Y(s):return top+ph-min(s,vmax)/vmax*ph
    def A(a):return top+ph/2-a/amax*ph/2
    body=[text(12,22,'Speed profile, train 1, one cycle',size=15,extra=' font-weight="bold"')]
    st=nice(vmax,6);s=0
    while s<=vmax:body+=[f'<line x1="{left}" y1="{num(Y(s))}" x2="{left+pw}" y2="{num(Y(s))}" stroke="#eee"/>',text(left-6,Y(s)+4,f'{num(s)} m/s','end',10)];s+=st
    dx=nice(total,8);x=0
    while x<=total+1e-9:body.append(text(X(x),top+ph+16,f'{num(x)} m','middle',10));x+=dx
    at=nice(amax,3);a=-at*math.floor(amax/at)
    while a<=amax:body.append(text(left+pw+6,A(a)+4,f'{a:.1f}',size=10,fill='#1f77b4'));a+=at
    body.append(text(left+pw+6,top-8,'lateral m/s²',size=10,fill='#1f77b4'))
    for st_ in r.timetable()['stops']:
        f=round(st_['arrive_s']*ctx.fps);x=X(xs[min(f,len(xs)-1)])
        body+=[f'<line class="station-mark" x1="{num(x)}" y1="{top}" x2="{num(x)}" y2="{top+ph}" stroke="#555" stroke-dasharray="3 3"/>',text(x+3,top+12,ctx.names[st_['station']],size=10)]
    body.append(f'<line class="speed-limit" x1="{left}" y1="{num(Y(r.speed))}" x2="{left+pw}" y2="{num(Y(r.speed))}" stroke="#999" stroke-dasharray="6 3"/>')
    step=[];prev=None
    for x,c,s in zip(xs,capv,ctx.samples):
        if not s['moving']:prev=None;continue
        if prev is not None and abs(c-prev)>1e-6:step.append((X(x),Y(prev)))
        step.append((X(x),Y(c)));prev=c
    body.append(f'<polyline class="cap" points="{pts(step)}" fill="none" stroke="#d62728" stroke-width="1.5"/>')
    body.append(f'<polyline class="lateral" points="{pts((X(x),A(a)) for x,a in zip(xs,lat))}" fill="none" stroke="#1f77b4" stroke-width="1" opacity="0.8"/>')
    body.append(f'<polyline class="speed" points="{pts((X(x),Y(s)) for x,s in zip(xs,v))}" fill="none" stroke="#111" stroke-width="2"/>')
    ly=top+ph+40;x=left
    for label,colour,dash in (('Speed','#111',''),('Speed cap (min of speed, curve, zone)','#d62728',''),('speed_m_s','#999','6 3'),('Lateral acceleration','#1f77b4','')):
        body+=[f'<line x1="{x}" y1="{ly}" x2="{x+22}" y2="{ly}" stroke="{colour}" stroke-width="2" stroke-dasharray="{dash}"/>',text(x+26,ly+4,label)];x+=60+7*len(label)
    return svg(W,H,body,'Speed profile')

# ---- markdown and files ---------------------------------------------------------------------------------
def markdown(rep,title):
    r=rep['route'];s=rep['summary'];L=[f'# Operations report: {title}','',f"{r['kind'].title()} route, {r['length_m']:.1f} m, cycle {r['cycle_seconds']:.1f} s, "
       f"{r['trains']} train(s), consist {r['consist_length_m']:.1f} m (front {r['front_m']:.1f} m, rear {r['rear_m']:.1f} m from {r['extents_from']}).",'',
       '| Errors | Warnings | Info |','|---|---|---|',f"| {s['error']} | {s['warning']} | {s['info']} |",'']
    def loc(l):return ', '.join(f"{v:.1f} {k}" if isinstance(v,(int,float)) else str(v) for k,v in l.items())
    L+=['## Issues','']
    issues=[x for x in rep['findings'] if x['severity']!='info']
    L+=[f"- **{x['severity']}** `{x['code']}` {x['message']}"+(f" ({loc(x['location'])})" if x['location'] else '') for x in issues] or ['No errors or warnings.']
    hw=rep['headway'];L+=['','## Headway','',f"Minimum {hw['min_gap_m']:.1f} m, train {hw['train']} behind train {hw['train_ahead']} at {hw['time_s']:.1f} s ({hw['at_m']:.1f} m)." if hw else 'Single train.']
    L+=['',f"## Signals (SPAD count: {rep['spad_count']})",'']
    if rep['signals']:
        L+=['| # | Name | At m | Red % | Longest red s | Flag |','|---|---|---|---|---|---|']
        L+=[f"| {g['number']} | {g['name']} | {g['at_m']:.1f} | {g['red_fraction']*100:.0f} | {g['longest_red_s']:.1f} | {'always red' if g['always_red'] else 'never red' if g['never_red'] else ''} |" for g in rep['signals']]
    else:L.append('No signals.')
    L+=['','## Level crossings','']
    for c in rep['crossings']:
        L.append(f"**{c['name']}** at {c['at_m']:.1f} m, warning {c['warning_s']:g} s:")
        L+=[f"- train {a['train']} arrives {a['arrive_s']:.1f} s, booms down "+('all cycle' if a['down_before_arrival_s'] is None else f"{a['down_before_arrival_s']:.1f} s before")
            +f", approach {a['approach_speed_m_s']:.1f} m/s, max {a['max_speed_m_s']:.1f} m/s" for a in c['approaches']]
    if not rep['crossings']:L.append('No crossings.')
    L+=['','## Platforms','']
    L+=[f"- {p['station']} ({p['side']}): platform {p['platform_m'][0]:.1f} to {p['platform_m'][1]:.1f} m, "+('all doors on the platform' if not p['cars_outside'] else 'cars outside: '+', '.join(str(o['car']) for o in p['cars_outside'])) for p in rep['platforms']] or ['No platforms.']
    L+=['','## Dwell and schedule','','| Station | Dwell s | Doors | Needed s | Slack s |','|---|---|---|---|---|']
    L+=[f"| {d['station']} | {d['dwell_s']:g} | {d['doors']} | {d['needed_s']:.1f} | {d['slack_s']:.1f} |" for d in rep['dwell']]
    p=rep['schedule']
    if p:L+=['',f"Slots every {p['every_minutes']:g} game min = {p['slot_seconds']:.1f} s at TimeScale {p['timescale']}; slack {p['slack_s']:.1f} s; {len(p['slots'])} slots ({p['slots'][0]}-{p['slots'][-1]})."]
    rr=rep['route_report'];L+=['','## Route limits','',f"Max speed {rr['max_speed_m_s']:.1f} m/s, accel {rr['max_accel_m_s2']:.2f} m/s², uncompensated lateral {rr['max_uncompensated_lateral_m_s2']:.2f} m/s², "
        f"min curve radius {rr['min_curve_radius_m'] if rr['min_curve_radius_m'] is None else round(rr['min_curve_radius_m'],1)} m, max grade {rr['max_grade_percent']:.1f}%.",'',
        '| Leg | Length m | Seconds | Peak m/s |','|---|---|---|---|']
    L+=[f"| {g['from']} -> {g['to']} | {g['length_m']:.1f} | {g['seconds']:.1f} | {g['peak_m_s']:.1f} |" for g in rep['legs']]
    return '\n'.join(L)+'\n'

def write_reports(config,manifest,output_dir):
    """Analyse and write the report and diagrams into output_dir; returns {role: path} of every file written."""
    from installation import write
    rep,ctx=analyse(config,manifest);out=Path(output_dir);title=Path(str(config.get('output') or 'project')).name
    content={'report_json':json.dumps(rep,indent=2),'report_md':markdown(rep,title),'route_plan':route_plan_svg(ctx),
             'timetable_diagram':timetable_svg(ctx),'speed_profile':speed_svg(ctx)};paths={}
    for key,data in content.items():path=out/FILES[key];write(path,data.encode('utf-8'));paths[key]=str(path)
    return paths

def main(argv=None):
    import argparse
    parser=argparse.ArgumentParser(description='Railway operations analysis for a train object project.')
    parser.add_argument('project');parser.add_argument('--manifest');parser.add_argument('--out')
    args=parser.parse_args(argv);project=Path(args.project).resolve();config=json.loads(project.read_text(encoding='utf-8-sig'))
    if config.get('output'):config['output']=str((project.parent/config['output']).resolve())
    manifest_path=Path(args.manifest).resolve() if args.manifest else Path(config.get('output') or project.parent)/'object-manifest.json'
    manifest=json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.is_file() else {}
    if not manifest:print(f'No manifest at {manifest_path}: analysing from the project alone (consist extents unknown).')
    paths=write_reports(config,manifest,Path(args.out).resolve() if args.out else manifest_path.parent)
    rep=json.loads(Path(paths['report_json']).read_text(encoding='utf-8'));s=rep['summary']
    for f in rep['findings']:
        if f['severity']!='info':print(f"[{f['severity']}] {f['code']}: {f['message']}")
    print(f"{s['error']} error(s), {s['warning']} warning(s), {s['info']} info; SPAD count {rep['spad_count']}.")
    for p in paths.values():print('Wrote',p)
    return 0

if __name__=='__main__':sys.exit(main())
