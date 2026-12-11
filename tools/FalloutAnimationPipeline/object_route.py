"""Meter-based route timing shared by the editor, NIF baker and tests.

Routes are a circle (radius_m), a closed path (route_type 'loop') or an open path that
the vehicle runs out and back (route_type 'shuttle'). Stations come from
station_spacing_m or explicit stations_m arc distances. Optional: trapezoidal speed
(max_accel_m_s2), smoothed heading (heading_window_m), pitch along the grade
(follow_grade) and banking into curves (bank_max_deg at bank_speed_m_s).
Opt-in: corner_radius_m rounds path_m corners into arcs; max_lateral_m_s2, speed_limits
and max_decel_m_s2 switch legs to a distance-sampled speed profile (needs max_accel_m_s2).
"""
import bisect,math

G=9.81
SIDES=('left','right','both','none')

def smooth(u):
    u=max(0,min(1,u));return u*u*u*(u*(6*u-15)+10)

class Route:
    def __init__(self,config):
        self.config=config;self.radius=float(config.get('radius_m',100));self.spacing=float(config.get('station_spacing_m',50))
        self.speed=float(config.get('speed_m_s',8));self.fps=int(config.get('fps',30));self.dwell=float(config.get('dwell_s',6))
        self.door_time=float(config.get('door_s',1.2));self.hold=float(config.get('door_hold_s',3))
        self.wheel_radius=float(config.get('wheel_radius_m',.34));self.slide=float(config.get('door_slide_m',-1.05))
        self.accel=config.get('max_accel_m_s2');self.accel=None if self.accel in (None,0,'') else float(self.accel)
        self.window=float(config.get('heading_window_m',0));self.follow_grade=bool(config.get('follow_grade',False))
        self.bank_max=math.radians(float(config.get('bank_max_deg',0)));self.bank_speed=float(config.get('bank_speed_m_s',self.speed))
        values=[self.radius,self.spacing,self.speed,self.fps,self.dwell,self.door_time,self.wheel_radius,self.bank_speed]
        if any(not math.isfinite(v) or v<=0 for v in values) or not math.isfinite(self.slide) or not math.isfinite(self.hold) or self.hold<0:
            raise ValueError('Route dimensions, timing, wheel radius and speed must be finite and positive')
        if self.accel is not None and (not math.isfinite(self.accel) or self.accel<=0):raise ValueError('max_accel_m_s2 must be positive')
        if not all(math.isfinite(v) and v>=0 for v in (self.window,self.bank_max)) or self.bank_max>math.radians(30):raise ValueError('Heading window must be >= 0 and bank_max_deg 0-30')
        # Speed-profile keys: curve and zone caps with separate braking; all need an acceleration limit.
        self.decel,self.lateral,limits=(None if config.get(k) in (None,'',[]) else config.get(k) for k in ('max_decel_m_s2','max_lateral_m_s2','speed_limits'))
        self.profiled=any(v is not None for v in (self.decel,self.lateral,limits))
        if self.profiled:
            if self.accel is None:raise ValueError('max_lateral_m_s2, speed_limits and max_decel_m_s2 need max_accel_m_s2 (the speed profile accelerates at that rate)')
            self.decel=self.accel if self.decel is None else float(self.decel);self.lateral=None if self.lateral is None else float(self.lateral)
            if not all(math.isfinite(v) and v>0 for v in (self.decel,1 if self.lateral is None else self.lateral)):raise ValueError('max_decel_m_s2 and max_lateral_m_s2 must be finite and positive')
        self.corner=config.get('corner_radius_m');self.corner=None if self.corner in (None,'') else float(self.corner);self.corners=[]
        if self.corner is not None and (not math.isfinite(self.corner) or self.corner<=0 or not config.get('path_m')):raise ValueError('corner_radius_m must be finite, positive and used with path_m')
        self.points=config.get('path_m');self.cumulative=[0]
        self.kind=config.get('route_type','shuttle' if self.points and config.get('closed') is False else 'loop')
        if self.kind not in ('loop','shuttle'):raise ValueError('route_type must be loop or shuttle')
        if self.points:
            self.points=[tuple(map(float,p)) for p in self.points];minimum=2 if self.kind=='shuttle' else 3
            if len(self.points)<minimum or any(len(p)!=3 or not all(math.isfinite(v) for v in p) for p in self.points):raise ValueError(f'A {self.kind} route requires at least {minimum} finite XYZ points')
            if self.kind=='loop':
                if self.points[0]==self.points[-1]:self.points.pop()
                self.points.append(self.points[0])
            if self.corner is not None:self.original_length=sum(math.dist(a,b) for a,b in zip(self.points,self.points[1:]));self.points=self.round_corners(self.points)
            for a,b in zip(self.points,self.points[1:]):
                distance=math.dist(a,b)
                if distance<1e-5:raise ValueError('Route has duplicate consecutive points')
                self.cumulative.append(self.cumulative[-1]+distance)
            self.length=self.cumulative[-1]
        elif self.kind=='shuttle':raise ValueError('A shuttle route needs an open path_m')
        else:self.length=math.tau*self.radius
        explicit=config.get('stations_m')
        if explicit:
            stations=sorted(float(v) for v in explicit)
            if any(not math.isfinite(v) or v<0 or v>self.length+1e-6 for v in stations) or len(set(round(v,6) for v in stations))!=len(stations):
                raise ValueError(f'stations_m must be distinct distances between 0 and the route length ({self.length:.2f} m{" after corner rounding" if self.corner else ""})')
            self.stations=stations
        else:
            if self.length/self.spacing>512:raise ValueError('Limit the route to 512 stations')
            self.stations=[i*self.spacing for i in range(math.ceil(self.length/self.spacing))]
            if self.kind=='shuttle' and self.length-self.stations[-1]>1e-6:self.stations.append(self.length)
        if len(self.stations)>512:raise ValueError('Limit the route to 512 stations')
        if self.kind=='shuttle' and len(self.stations)<2:raise ValueError('A shuttle route needs at least two stations')
        count=len(self.stations)
        dwell=config.get('station_dwell_s');self.station_dwell=[float(v) for v in dwell] if dwell else [self.dwell]*count
        sides=config.get('station_doors');self.station_doors=list(sides) if sides else ['left']*count
        if len(self.station_dwell)!=count or len(self.station_doors)!=count:raise ValueError('station_dwell_s and station_doors need one entry per station')
        if any(s not in SIDES for s in self.station_doors):raise ValueError('station_doors entries must be left, right, both or none')
        self.zones=[]
        for zone in limits or []:
            try:a,b,v=(float(zone[k]) for k in ('from_m','to_m','speed_m_s'))
            except (KeyError,TypeError,ValueError):a=b=v=math.nan
            if not all(map(math.isfinite,(a,b,v))) or not 0<=a<b<=self.length+1e-6 or v<=0:
                raise ValueError(f'speed_limits entries need finite from_m < to_m within 0-{self.length:.2f} m and a positive speed_m_s')
            self.zones.append((a,b,v))
        for d,side in zip(self.station_dwell,self.station_doors):
            if not math.isfinite(d) or d<=0:raise ValueError('Station dwell times must be positive')
            if side!='none' and 2*self.door_time+self.hold>d:raise ValueError('Door open + hold + close exceeds station dwell')
        # Visiting order: a loop runs forward around; a shuttle runs out and back.
        order=list(range(count)) if self.kind=='loop' else list(range(count))+list(range(count-2,0,-1))
        self.stops=order;self.legs=[]
        for i,station in enumerate(order):
            following=order[(i+1)%len(order)]
            if self.kind=='loop':self.legs.append((self.stations[following]-self.stations[station])%self.length or self.length)
            else:self.legs.append(self.stations[following]-self.stations[station])
        self.profiles=[self.leg_profile(self.stations[s],d) for s,d in zip(order,self.legs)] if self.profiled else None
        self.travel=[max(2,math.ceil(p['seconds']*self.fps)) for p in self.profiles] if self.profiled else [self.leg_frames(abs(d)) for d in self.legs]
        self.dwell_list=[round(self.station_dwell[s]*self.fps) for s in order]
        self.dwell_frames=self.dwell_list[0];self.starts=[];cursor=0
        for frames,dwell_frames in zip(self.travel,self.dwell_list):self.starts.append(cursor);cursor+=dwell_frames+frames
        self.frames=cursor
        if self.frames>300000:raise ValueError('Route would exceed 300000 frames; increase speed or reduce route/dwell')
        self.turns=max(1,round(self.length/(math.tau*self.wheel_radius)))

    def round_corners(self,points):
        """Replace polyline corners (a loop's wrap vertex too, not a shuttle's ends) with plan-view arcs of corner_radius_m.
        Tangent length R*tan(turn/2) is limited to half of each adjacent segment; Z runs linearly along the arc."""
        if any(math.dist(a,b)<1e-5 for a,b in zip(points,points[1:])):raise ValueError('Route has duplicate consecutive points')
        closed=self.kind=='loop';base=points[:-1] if closed else points;n=len(base);arcs=[]
        for i,v in enumerate(base):
            p,q=base[i-1],base[(i+1)%n];ux,uy=v[0]-p[0],v[1]-p[1];wx,wy=q[0]-v[0],q[1]-v[1];l1,l2=math.hypot(ux,uy),math.hypot(wx,wy)
            turn=math.atan2(ux*wy-uy*wx,ux*wx+uy*wy) if l1>1e-9 and l2>1e-9 and (closed or 0<i<n-1) else 0
            if abs(turn)<1e-4 or abs(turn)>math.pi-1e-3:arcs.append([v]);continue
            half=abs(turn)/2;tangent=min(self.corner*math.tan(half),l1/2,l2/2);radius=tangent/math.tan(half)
            self.corners.append({'vertex':i,'turn_deg':math.degrees(abs(turn)),'radius_m':radius,'shrunk':radius<self.corner*(1-1e-9)})
            a=(v[0]-ux/l1*tangent,v[1]-uy/l1*tangent,v[2]+(p[2]-v[2])*tangent/l1);b=(v[0]+wx/l2*tangent,v[1]+wy/l2*tangent,v[2]+(q[2]-v[2])*tangent/l2)
            side=1 if turn>0 else -1;cx,cy=a[0]-side*uy/l1*radius,a[1]+side*ux/l1*radius;start=math.atan2(a[1]-cy,a[0]-cx)
            # At most 2 degrees and 1 cm per step: pose() counts segment heading changes over 1 m, so coarser steps read
            # curvature up to one step high. Even so a wrap arc has a midpoint.
            steps=2*math.ceil(max(math.degrees(abs(turn))/4,radius*abs(turn)/.02))
            arcs.append([a]+[(cx+radius*math.cos(start+turn*k/steps),cy+radius*math.sin(start+turn*k/steps),a[2]+(b[2]-a[2])*k/steps) for k in range(1,steps)]+[b])
        # A loop starts at the middle of its wrap-vertex arc so distance 0 stays beside the first authored point.
        if closed:first=arcs[0];m=len(first)//2;arcs=[first[m:]]+arcs[1:]+[first[:m+1]]
        out=[]
        for point in (p for arc in arcs for p in arc):
            if not out or math.dist(out[-1],point)>1e-5:out.append(point)
        return out

    def leg_profile(self,origin,leg):
        """Speed over a leg sampled every <=0.25 m: cap=min(speed, curve, zone); accelerate from and brake to standstill."""
        length=abs(leg);sign=1 if leg>=0 else -1;n=max(2,math.ceil(length/.25));ds=length/n;caps=[];why=[]
        for i in range(n+1):
            d=origin+sign*i*ds;limit={'speed':self.speed}
            if self.lateral is not None:
                pose=self.pose(d);k=abs(pose['curvature'])
                if k>1e-9:limit['curve']=math.sqrt((self.lateral+G*math.tan(abs(pose['bank'])))/k)
            here=[d%self.length] if self.kind=='loop' else [d]
            if self.kind=='loop':here+=[here[0]-self.length,here[0]+self.length]
            # A zone caps every sample within one step of it, so interpolated speed never exceeds it inside.
            zone=[v for a,b,v in self.zones if any(a-ds<=x<=b+ds for x in here)]
            if zone:limit['zone']=min(zone)
            name=min(limit,key=limit.get);caps.append(limit[name]);why.append(name)
        # Each step takes the lower cap of its neighbours, so a train leaving a curve does not speed up inside it.
        pairs=[min(zip(caps[max(0,i-1):i+2],why[max(0,i-1):i+2])) for i in range(n+1)];caps,why=[c for c,_ in pairs],[w for _,w in pairs]
        v=[0.0]*(n+1)
        for i in range(1,n):v[i]=min(caps[i],math.sqrt(v[i-1]**2+2*self.accel*ds))
        for i in range(n-1,0,-1):v[i]=min(v[i],math.sqrt(v[i+1]**2+2*self.decel*ds))
        times=[0.0]
        for a,b in zip(v,v[1:]):times.append(times[-1]+2*ds/(a+b))
        return {'step':ds,'length':length,'speeds':v,'times':times,'seconds':times[-1],'peak_m_s':max(v),
                'binding':sorted({w for w,c,s in zip(why,caps,v) if s>=c-1e-9})}

    def leg_frames(self,distance):
        if self.accel is None:return max(2,math.ceil(1.875*distance/self.speed*self.fps))
        ramp=self.speed*self.speed/self.accel
        seconds=distance/self.speed+self.speed/self.accel if distance>=ramp else 2*math.sqrt(distance/self.accel)
        return max(2,math.ceil(seconds*self.fps))

    def progress(self,leg,local):
        """Fraction of a leg covered after `local` travel frames."""
        frames=self.travel[leg];u=local/frames
        if self.profiled:
            # Profile time is stretched uniformly onto the frame-rounded leg; constant acceleration within each sample step.
            p=self.profiles[leg];total=frames/self.fps;t=min(max(local/self.fps,0),total)*p['seconds']/total;times,v=p['times'],p['speeds']
            i=min(len(times)-2,bisect.bisect_right(times,t)-1);tau=t-times[i];accel=(v[i+1]-v[i])/(times[i+1]-times[i])
            return max(0,min(1,(i*p['step']+v[i]*tau+.5*accel*tau*tau)/p['length']))
        if self.accel is None:return smooth(u)
        distance=abs(self.legs[leg]);total=frames/self.fps;t=min(max(local/self.fps,0),total);a=self.accel
        # Accelerate at a to the peak that covers the leg in exactly its frame-rounded time, cruise, brake at a.
        peak=(total-math.sqrt(max(0,total*total-4*distance/a)))*a/2
        ramp=peak/a;cruise=total-2*ramp
        if t<ramp:s=.5*a*t*t
        elif t<ramp+cruise:s=.5*a*ramp*ramp+peak*(t-ramp)
        else:r=total-t;s=distance-.5*a*r*r
        return max(0,min(1,s/distance))

    def raw_point(self,distance):
        if not self.points:
            angle=distance/self.radius
            return (self.radius*math.cos(angle),self.radius*math.sin(angle),0),angle
        if self.kind=='loop':d=distance%self.length
        else:
            # Beyond an open end, continue straight along the end segment.
            end=0 if distance<0 else len(self.points)-2 if distance>self.length else None
            if end is not None:
                a,b=self.points[end:end+2];span=self.cumulative[end+1]-self.cumulative[end];u=(distance-self.cumulative[end])/span
                return tuple(x+(y-x)*u for x,y in zip(a,b)),math.atan2(b[1]-a[1],b[0]-a[0])-math.pi/2
            d=distance
        i=min(len(self.points)-2,bisect.bisect_right(self.cumulative,d)-1)
        a,b=self.points[i:i+2];u=(d-self.cumulative[i])/(self.cumulative[i+1]-self.cumulative[i])
        return tuple(x+(y-x)*u for x,y in zip(a,b)),math.atan2(b[1]-a[1],b[0]-a[0])-math.pi/2

    def point(self,distance):
        point,yaw=self.raw_point(distance)
        if self.window and self.points:
            a,_=self.raw_point(distance-self.window);b,_=self.raw_point(distance+self.window)
            if math.hypot(b[0]-a[0],b[1]-a[1])>1e-9:yaw=math.atan2(b[1]-a[1],b[0]-a[0])-math.pi/2
        return point,yaw

    def pose(self,distance):
        """Point, heading, grade pitch, bank and signed curvature (1/m) at an arc distance."""
        point,yaw=self.point(distance);h=max(self.window,.5)
        a,ya=self.point(distance-h);b,yb=self.point(distance+h)
        run=math.hypot(b[0]-a[0],b[1]-a[1]);pitch=math.atan2(b[2]-a[2],run) if self.follow_grade and run>1e-9 else 0.0
        curvature=math.remainder(yb-ya,math.tau)/(2*h) if self.points else 1/self.radius
        bank=0.0
        if self.bank_max:bank=max(-self.bank_max,min(self.bank_max,math.atan(self.bank_speed**2*curvature/G)))
        return {'point':point,'yaw':yaw,'pitch':pitch,'bank':bank,'curvature':curvature}

    def vehicle_pose(self,distance,offset=0.0,pivot_half=0.0):
        """A car `offset` meters behind the lead point; with bogie pivots it rides on the chord between them."""
        center=distance-offset
        if not pivot_half:return self.pose(center)
        front=self.pose(center+pivot_half);rear=self.pose(center-pivot_half)
        f,r=front['point'],rear['point'];dx,dy,dz=(x-y for x,y in zip(f,r))
        result=self.pose(center);result['point']=tuple((x+y)/2 for x,y in zip(f,r))
        result['yaw']=math.atan2(dy,dx)-math.pi/2
        if self.follow_grade:result['pitch']=math.atan2(dz,math.hypot(dx,dy))
        result['bank']=(front['bank']+rear['bank'])/2;return result

    def sample(self,frame):
        if frame>=self.frames:
            leg=0;distance=self.length if self.kind=='loop' else self.stations[0];door=door_right=0;moving=False;velocity=0.0
        else:
            leg=max(0,bisect.bisect_right(self.starts,max(0,frame))-1);local=max(0,frame)-self.starts[leg]
            dwell=self.dwell_list[leg];moving=local>=dwell;origin=self.stations[self.stops[leg]]
            if moving:
                p=self.progress(leg,local-dwell);distance=origin+self.legs[leg]*p
                velocity=self.legs[leg]*(self.progress(leg,local-dwell+1)-p)*self.fps
            else:distance=origin;velocity=0.0
            t=local/self.fps;opening=0 if moving else smooth(t/self.door_time)*(1-smooth((t-self.door_time-self.hold)/self.door_time))
            side=self.station_doors[self.stops[leg]]
            door=opening if side in ('left','both') else 0;door_right=opening if side in ('right','both') else 0
        point,yaw=self.point(distance)
        wheel=-math.tau*self.turns*distance/self.length if self.kind=='loop' else -distance/self.wheel_radius
        return {'point':point,'yaw':yaw,'distance':distance,'door':door*self.slide,'door_right':door_right*self.slide,'wheel':wheel,
                'station':self.stops[leg] if self.kind=='shuttle' else leg,'moving':moving,'velocity':velocity}

    def report(self,rear_m=0.0,front_m=0.0):
        """rear_m/front_m: how far the consist extends behind/ahead of the lead point (car centres are reference points)."""
        """Design checks: speed, acceleration, lateral acceleration, grade and curve radius."""
        samples=[self.sample(i) for i in range(self.frames+1)];dt=1/self.fps
        speeds=[abs(s['velocity']) for s in samples];accels=[abs(b['velocity']-a['velocity'])/dt for a,b in zip(samples,samples[1:])]
        lateral=[];grades=[];radii=[]
        for s in samples[::max(1,self.fps//10)]:
            pose=self.pose(s['distance']);k=abs(pose['curvature'])
            if k>1e-6:radii.append(1/k)
            lateral.append(abs(s['velocity']**2*pose['curvature']-G*math.tan(pose['bank'])))
        for i in range(201):
            d=self.length*i/200;a,_=self.raw_point(d-1);b,_=self.raw_point(d+1);run=math.hypot(b[0]-a[0],b[1]-a[1])
            if run>1e-9:grades.append(abs(b[2]-a[2])/run*100)
        report={'route_type':self.kind,'length_m':self.length,'stations_m':self.stations,'stops':len(self.stops),
            'cycle_seconds':self.frames/self.fps,'leg_seconds':[f/self.fps for f in self.travel],
            'max_speed_m_s':max(speeds),'max_accel_m_s2':max(accels,default=0),'max_uncompensated_lateral_m_s2':max(lateral,default=0),
            'min_curve_radius_m':min(radii,default=math.inf),'max_grade_percent':max(grades,default=0),
            'max_bank_deg':math.degrees(self.bank_max),'warnings':[]}
        w=report['warnings']
        if report['max_accel_m_s2']>1.5:w.append(f"Peak acceleration {report['max_accel_m_s2']:.2f} m/s2 is above a comfortable 1.5 m/s2 for standing passengers; set max_accel_m_s2 (about 1.0).")
        if report['max_uncompensated_lateral_m_s2']>1.0:w.append(f"Uncompensated lateral acceleration reaches {report['max_uncompensated_lateral_m_s2']:.2f} m/s2 (rail comfort limit about 1.0); widen curves, slow down or add bank_max_deg.")
        if self.profiled:
            # Peak is after the uniform stretch onto whole frames; binding lists the caps the profile actually reaches.
            report['speed_profile']=[{'leg':i,'seconds':f/self.fps,'peak_m_s':p['peak_m_s']*p['seconds']*self.fps/f,'binding':p['binding']} for i,(p,f) in enumerate(zip(self.profiles,self.travel))]
            report.update(max_lateral_limit_m_s2=self.lateral,max_decel_limit_m_s2=self.decel,speed_limits=[{'from_m':a,'to_m':b,'speed_m_s':v} for a,b,v in self.zones])
        if self.corner is not None:
            report['corner_rounding']={'requested_radius_m':self.corner,'original_length_m':self.original_length,'rounded_length_m':self.length,'corners':self.corners}
            shrunk=[c for c in self.corners if c['shrunk']]
            if shrunk:w.append(f"{len(shrunk)} corner(s) are too close together for corner_radius_m {self.corner:g}; smallest effective radius {min(c['radius_m'] for c in shrunk):.2f} m.")
        if report['max_grade_percent']>6:w.append(f"Grade reaches {report['max_grade_percent']:.1f}%; adhesion trains rarely exceed 4-6%.")
        if self.kind=='shuttle':
            if self.stations[0]<rear_m:
                w.append(f"The consist reaches {rear_m:.1f} m behind its lead point but the first station is at {self.stations[0]:.1f} m: trailing cars overhang the start of the path there.")
            if self.length-self.stations[-1]<front_m:
                w.append(f"The lead car reaches {front_m:.1f} m ahead but the last station is {self.length-self.stations[-1]:.1f} m from the path end: it overhangs the end there.")
        return report

    def timetable(self):
        """One row per stop in visiting order, in the same frames sample() uses: stopped from arrive_s, moving from depart_s.
        Stop 0 arrives at 0 s, which is also the end of the previous cycle (cycle_seconds)."""
        stops=[{'order':i,'station':s,'distance_m':self.stations[s],'arrive_s':start/self.fps,'depart_s':(start+dwell)/self.fps,'dwell_s':dwell/self.fps,
                'doors':self.station_doors[s],'next_leg_s':frames/self.fps} for i,(s,start,dwell,frames) in enumerate(zip(self.stops,self.starts,self.dwell_list,self.travel))]
        return {'cycle_seconds':self.frames/self.fps,'fps':self.fps,'stops':stops}

# ---- Opt-in railway features: pure occupancy timing for block signals and level crossings (no Blender). ----
SIGNAL_KEYS=('positions_m','clear_before_departure_s')
SIGNAL_MARGIN_M=5.0
CROSSING_KEYS=('at_m','warning_s','road_width_m','flashers','flash_hz')
BOOM_TRAVEL_S=4.0
CROSSING_CLEAR_S=3.0

def train_phase(route,frame,train,count):
    """Train k runs k/count of a cycle ahead; train 1 samples the exact frame (same rule as the NIF baker)."""
    return frame if train==0 else (frame+train*route.frames/count)%route.frames

def timeline(route,count=1,front=0.0,rear=0.0):
    """Per frame 0..frames, one entry per train: occupied span lo..hi in route metres (the consist reaches `rear` behind and
    `front` ahead of its lead point, whichever way it travels) and, while it stands, the station, the direction (+1/-1) of
    the leg it departs on and the seconds left until departure."""
    rows=[]
    for frame in range(route.frames+1):
        row=[]
        for k in range(count):
            p=train_phase(route,frame,k,count);d=route.sample(p)['distance'];f=p%route.frames
            leg=max(0,bisect.bisect_right(route.starts,f)-1);local=f-route.starts[leg];dwell=route.dwell_list[leg];standing=local<dwell
            row.append({'lo':d-rear,'hi':d+front,'station':route.stops[leg] if standing else None,'direction':1 if route.legs[leg]>=0 else -1,
                        'remaining_s':(dwell-local)/route.fps if standing else 0.0})
        rows.append(row)
    return rows

def overlaps(route,lo,hi,a,b):
    """Does the span lo..hi touch the stretch a..b? On a loop both are measured forward and wrap; b-a >= length is the whole loop."""
    if route.kind=='loop':
        L=route.length
        if b-a>=L or hi-lo>=L:return True
        return (lo-a)%L<b-a or (a-lo)%L<hi-lo
    return lo<b and hi>a

def runs(states):
    """Half-open [start, end) frame runs where states is true."""
    out=[];start=None
    for i,s in enumerate(states):
        if s and start is None:start=i
        elif not s and start is not None:out.append([start,i]);start=None
    if start is not None:out.append([start,len(states)])
    return out

def key_frames(values,eps=1e-9):
    """Indices where a piecewise-linear series changes slope, plus both ends: linear keys there reproduce it exactly."""
    keep=[0]+[i for i in range(1,len(values)-1) if abs(values[i+1]-2*values[i]+values[i-1])>eps]
    return keep+[len(values)-1] if len(values)>1 else keep

def signal_layout(route,raw,front,rear):
    """Block signals from `signals` ({} or {"positions_m": [...], "clear_before_departure_s": 5}).
    Defaults: SIGNAL_MARGIN_M beyond each station's departure end (a shuttle gets one per direction it departs in).
    Explicit positions face the loop's travel direction (a shuttle gets both directions at each position).
    A signal protects the block up to the next signal facing the same way; `station` is the stop just behind it."""
    if not isinstance(raw,dict):raise ValueError('signals must be an object such as {} or {"positions_m": [20, 80]}')
    unknown=sorted(set(raw)-set(SIGNAL_KEYS))
    if unknown:raise ValueError('Unknown signals settings: '+', '.join(unknown))
    clear=raw.get('clear_before_departure_s',5)
    if isinstance(clear,bool) or not isinstance(clear,(int,float)) or not math.isfinite(clear) or clear<0:raise ValueError('clear_before_departure_s must be finite and >= 0')
    loop=route.kind=='loop';L=route.length;n=len(route.stations)
    def front_at(s,direction):return route.stations[s]+front if direction>0 else route.stations[s]-rear
    def departs(s,direction):return loop or (s<n-1 if direction>0 else s>0)
    if raw.get('positions_m') is None:
        entries=[(front_at(s,d)+d*SIGNAL_MARGIN_M,d,s) for d in ((1,) if loop else (1,-1)) for s in range(n) if departs(s,d)]
        if loop:entries=[(p%L,d,s) for p,d,s in entries]
    else:
        positions=raw['positions_m']
        if not isinstance(positions,list) or not positions:raise ValueError('signals.positions_m must be a non-empty list of route distances')
        try:positions=[float(v) for v in positions]
        except (TypeError,ValueError):raise ValueError('signals.positions_m must hold numbers') from None
        if any(not math.isfinite(v) or v<0 or v>L+1e-6 for v in positions):raise ValueError(f'signals.positions_m must lie between 0 and the route length ({L:.2f} m)')
        entries=[(p,d,None) for p in positions for d in ((1,) if loop else (1,-1))]
    signals=[]
    for direction in (1,-1):
        group=sorted((e for e in entries if e[1]==direction),key=lambda e:e[0]*direction)
        if len({round(p,6) for p,_,_ in group})!=len(group):raise ValueError('Two signals share a position; space the stations or positions_m further apart')
        for i,(p,_,station) in enumerate(group):
            if loop:
                nxt=group[(i+1)%len(group)][0];prev=group[i-1][0];block=(p,p+((nxt-p)%L or L));behind=(p-prev)%L or L
            elif direction>0:
                block=(p,group[i+1][0] if i+1<len(group) else math.inf);behind=p-group[i-1][0] if i else math.inf
            else:
                block=(group[i+1][0] if i+1<len(group) else -math.inf,p);behind=group[i-1][0]-p if i else math.inf
            if station is None:
                # The stop whose standing train's departure end lies closest behind the signal, inside the previous block.
                gaps=[(((p-front_at(s,direction))%L) if loop else direction*(p-front_at(s,direction)),s) for s in range(n) if departs(s,direction)]
                gaps=[g for g in gaps if 0<=g[0]<behind]
                station=min(gaps)[1] if gaps else None
            signals.append({'at_m':p,'direction':'forward' if direction>0 else 'reverse','station':station,'block_m':list(block)})
    for i,s in enumerate(signals):s['name']=f'FAPSignal{i+1:02d}'
    return signals,float(clear)

def signal_states(route,signals,rows,clear):
    """Red (True) per frame: any train overlaps the signal's block, or a train stands at the station behind it, about to
    depart in the signal's direction, more than `clear` seconds before departure."""
    out=[]
    for sig in signals:
        a,b=sig['block_m'];direction=1 if sig['direction']=='forward' else -1
        out.append([any(overlaps(route,t['lo'],t['hi'],a,b) or (sig['station'] is not None and t['station']==sig['station']
                        and t['direction']==direction and t['remaining_s']>clear+1e-9) for t in row) for row in rows])
    return out

def crossing_layout(route,raw):
    if not isinstance(raw,list) or not raw:raise ValueError('crossings must be a non-empty list such as [{"at_m": 30}]')
    out=[]
    for i,c in enumerate(raw):
        if not isinstance(c,dict) or 'at_m' not in c:raise ValueError('Each crossing needs at_m')
        unknown=sorted(set(c)-set(CROSSING_KEYS))
        if unknown:raise ValueError('Unknown crossing settings: '+', '.join(unknown))
        try:at,warn,width=float(c['at_m']),float(c.get('warning_s',15)),float(c.get('road_width_m',6))
        except (TypeError,ValueError):raise ValueError('Crossing values must be numbers') from None
        if not all(map(math.isfinite,(at,warn,width))) or not 0<=at<=route.length+1e-6 or width<=0:
            raise ValueError(f'Crossings need at_m within 0-{route.length:.2f} m and a positive road_width_m')
        if warn<BOOM_TRAVEL_S:raise ValueError(f'warning_s must be at least {BOOM_TRAVEL_S:g} s so the booms are down before a train arrives')
        out.append({'name':f'FAPCrossing{i+1:02d}','at_m':at,'warning_s':warn,'road_width_m':width})
        # Opt-in flasher lamps and bell marker; entries without "flashers": true keep exactly their previous fields.
        if 'flashers' in c and not isinstance(c['flashers'],bool):raise ValueError('crossing flashers must be true or false')
        hz=c.get('flash_hz',FLASH_HZ)
        if (c.get('flashers') or 'flash_hz' in c) and (isinstance(hz,bool) or not isinstance(hz,(int,float)) or not math.isfinite(hz) or hz<=0 or hz>route.fps/2):raise ValueError(f'flash_hz must be > 0 and <= fps/2 ({route.fps/2:g})')
        if c.get('flashers'):out[-1].update(flashers=True,flash_hz=float(hz))
    return out

def crossing_states(route,crossing,rows,clear_s=CROSSING_CLEAR_S):
    """(lowered target, occupied) per frame. Occupied: a train covers the road (at_m +- road_width_m/2). Lowered: occupied
    at some frame within the next warning_s or the last clear_s. Cyclic over the route's cycle; any number of trains, both directions."""
    F=route.frames;x=crossing['at_m'];h=crossing['road_width_m']/2
    occupied=[any(overlaps(route,t['lo'],t['hi'],x-h,x+h) for t in row) for row in rows[:F]]
    ahead=math.ceil(crossing['warning_s']*route.fps-1e-9);behind=math.ceil(clear_s*route.fps-1e-9)
    if ahead+behind+1>=F:lowered=[any(occupied)]*F
    else:
        prefix=[0]
        for v in occupied*3:prefix.append(prefix[-1]+v)
        lowered=[prefix[F+i+ahead+1]-prefix[F+i-behind]>0 for i in range(F)]
    return lowered+lowered[:1],occupied+occupied[:1]

def boom_motion(targets,fps,travel_s=BOOM_TRAVEL_S):
    """Lowered fraction per frame (0 up, 1 down) moving toward each frame's target at 1/travel_s per second;
    the last frame repeats frame 0 and the start value is the cyclic steady state."""
    step=1/max(1.0,travel_s*fps);n=len(targets)-1;value=1.0 if targets[0] else 0.0
    for _ in range(3):
        out=[]
        for t in targets[:n]:value=min(1.0,value+step) if t else max(0.0,value-step);out.append(value)
    return out+out[:1]

# ---- Opt-in head/tail lights, crossing flashers and the depot spur: pure geometry and timing (no Blender). ----
LIGHT_KEYS=('headlight_offset_m','lamp_radius_m','height_m')
FLASH_HZ=1.0
FLASHER_KEY_CAP=20000
DEPOT_KEYS=('path_m','from_station','slot_gap_m','junction_m')
DEPOT_RADIUS_M=15.0;DEPOT_SPUR_SPEED_M_S=5.0;DEPOT_CLEAR_M=10.0;DEPOT_TANGENT_M=5.0;DEPOT_MAIN_CLEARANCE_M=4.0;DEPOT_JUNCTION_FREE_M=2.0

def light_settings(raw):
    """`lights` ({} or {"lamp_radius_m": .12, "height_m": 1.6, "headlight_offset_m": .7}); None values mean automatic."""
    if not isinstance(raw,dict):raise ValueError('lights must be an object such as {} or {"lamp_radius_m": 0.12}')
    unknown=sorted(set(raw)-set(LIGHT_KEYS))
    if unknown:raise ValueError('Unknown lights settings: '+', '.join(unknown))
    s={'lamp_radius_m':raw.get('lamp_radius_m',.12),'height_m':raw.get('height_m'),'headlight_offset_m':raw.get('headlight_offset_m')}
    for k,v in s.items():
        if v is not None and (isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0):raise ValueError(f'lights.{k} must be a positive number')
    return {k:None if v is None else float(v) for k,v in s.items()}

def light_states(route):
    """Travel direction (+1 forward along the path, -1 back) per frame 0..frames, and the frames where it flips.
    The lamps swap as the train arrives at the stop it departs from in the other direction (start of that leg's dwell)."""
    out=[]
    for frame in range(route.frames+1):
        f=frame%route.frames;leg=max(0,bisect.bisect_right(route.starts,f)-1);out.append(1 if route.legs[leg]>=0 else -1)
    return out,[i for i in range(1,len(out)) if out[i]!=out[i-1]]

def flasher_series(active,fps,hz):
    """Two alternating flasher lamps (1 lit, 0 dark) per frame 0..F while `active`; the last frame repeats frame 0 (cyclic)."""
    n=len(active)-1;a=[];b=[]
    for i in range(n):
        phase=int(i*2*hz/fps+1e-9)%2;a.append(1.0 if active[i] and phase==0 else 0.0);b.append(1.0 if active[i] and phase==1 else 0.0)
    return a+a[:1],b+b[:1]

def flasher_plan(actives,fps,hzs,cap=FLASHER_KEY_CAP,lamps_per_series=2):
    """Flasher series for each crossing's active (booms lowering/down/raising) frames at its own rate. Each series drives
    `lamps_per_series` lamps (one per post). If all keys (key_frames, as baked) would exceed `cap`, every rate is halved until they fit."""
    if any(isinstance(h,bool) or not isinstance(h,(int,float)) or not math.isfinite(h) or h<=0 or h>fps/2 for h in hzs):raise ValueError(f'flash_hz must be > 0 and <= fps/2 ({fps/2:g})')
    scale=1.0
    while True:
        rates=[h*scale for h in hzs];series=[flasher_series(a,fps,r) for a,r in zip(actives,rates)]
        keys=sum(lamps_per_series*(len(key_frames(x))+len(key_frames(y))) for x,y in series)
        if keys<=cap or scale<1e-3:return {'series':series,'flash_hz':rates,'requested_hz':[float(h) for h in hzs],'keys':keys,'cap':cap,'slowed':scale<1}
        scale/=2

def crossing_active(lowered,motion):
    """Flashers run while the booms are lowering, down or raising: the lowered target is set or the booms are not fully up."""
    return [bool(t) or m>1e-9 for t,m in zip(lowered,motion)]

class Polyline:
    """An open path in metres (a depot spur): point(d) -> ((x, y, z), yaw), continuing straight beyond either end.
    pose() is level and unbanked, so it can stand in for a Route in track_geometry."""
    kind='shuttle'
    def __init__(self,points):
        self.points=[tuple(map(float,p)) for p in points];self.cumulative=[0.0]
        for a,b in zip(self.points,self.points[1:]):
            if math.dist(a,b)<1e-5:raise ValueError('Depot path has duplicate consecutive points')
            self.cumulative.append(self.cumulative[-1]+math.dist(a,b))
        self.length=self.cumulative[-1]
    def point(self,d):
        i=0 if d<0 else len(self.points)-2 if d>=self.length else min(len(self.points)-2,bisect.bisect_right(self.cumulative,d)-1)
        a,b=self.points[i:i+2];u=(d-self.cumulative[i])/(self.cumulative[i+1]-self.cumulative[i])
        return tuple(x+(y-x)*u for x,y in zip(a,b)),math.atan2(b[1]-a[1],b[0]-a[0])-math.pi/2
    def pose(self,d):
        point,yaw=self.point(d);return {'point':point,'yaw':yaw,'pitch':0.0,'bank':0.0,'curvature':0.0}

class _Corners:
    """Just enough of a Route for Route.round_corners on an open path."""
    kind='shuttle'
    def __init__(self,radius):self.corner=radius;self.corners=[]

def depot_spur(route,raw,front):
    """The spur polyline: junction point, a straight tangent along the loop's heading, then the user's path_m, with the
    bends rounded to DEPOT_RADIUS_M arcs. Also how far along it the spur is DEPOT_MAIN_CLEARANCE_M clear of the main line."""
    if not isinstance(raw,dict):raise ValueError('depot must be an object such as {"path_m": [[x, y, z], ...]}')
    unknown=sorted(set(raw)-set(DEPOT_KEYS))
    if unknown:raise ValueError('Unknown depot settings: '+', '.join(unknown))
    if route.kind!='loop':raise ValueError('depot needs a loop route (trains run forward around the loop into the spur)')
    station=raw.get('from_station',0)
    if isinstance(station,bool) or not isinstance(station,int) or not 0<=station<len(route.stations):raise ValueError(f'depot.from_station must be a station index 0-{len(route.stations)-1}')
    gap=raw.get('slot_gap_m',3)
    if isinstance(gap,bool) or not isinstance(gap,(int,float)) or not math.isfinite(gap) or gap<0:raise ValueError('depot.slot_gap_m must be finite and >= 0')
    junction=raw.get('junction_m')
    if junction is None:junction=route.stations[station]+front+5.0
    elif isinstance(junction,bool) or not isinstance(junction,(int,float)) or not math.isfinite(junction):raise ValueError('depot.junction_m must be a route distance')
    junction=float(junction)%route.length
    path=raw.get('path_m')
    try:path=[tuple(float(v) for v in p) for p in path]
    except (TypeError,ValueError):path=None
    if not path or any(len(p)!=3 or not all(map(math.isfinite,p)) for p in path):raise ValueError('depot.path_m must be a list of [x, y, z] points in metres')
    J,yaw=route.point(junction);heading=yaw+math.pi/2;tx,ty=math.cos(heading),math.sin(heading)
    path=[p for p in path if math.hypot(p[0]-J[0],p[1]-J[1])>1.0]
    if not path:raise ValueError('depot.path_m needs a point beyond the junction')
    first=path[0];dx,dy=first[0]-J[0],first[1]-J[1];reach=math.hypot(dx,dy)
    turn=abs(math.atan2(tx*dy-ty*dx,tx*dx+ty*dy))
    if turn>math.radians(100):raise ValueError('depot.path_m must leave the junction forward (along the direction of travel)')
    # round_corners limits each arc's tangent to half a segment: make the lead-in long enough for a full-radius arc.
    lead=min(max(DEPOT_TANGENT_M,2*DEPOT_RADIUS_M*math.tan(turn/2)+.1),reach/2) if turn>1e-4 else min(DEPOT_TANGENT_M,reach/2)
    points=[J,(J[0]+tx*lead,J[1]+ty*lead,J[2]+(first[2]-J[2])*lead/reach)]+path
    corners=_Corners(DEPOT_RADIUS_M);points=Route.round_corners(corners,points);spur=Polyline(points)
    # Clearance to the main line, both sampled every 0.5 m.
    count=max(8,math.ceil(route.length/.5));main=[route.point(route.length*i/count)[0] for i in range(count)]
    n=max(2,math.ceil(spur.length/.5));clear_at=None
    for i in range(n+1):
        s=spur.length*i/n;p=spur.point(s)[0];near=min(math.dist(p,q) for q in main)
        if clear_at is None:
            if near>=DEPOT_MAIN_CLEARANCE_M:clear_at=s
        elif near<DEPOT_MAIN_CLEARANCE_M:
            raise ValueError(f'The depot spur comes back within {near:.2f} m of the main line {s:.1f} m from the junction (needs {DEPOT_MAIN_CLEARANCE_M:g} m away from the junction)')
    if clear_at is None:raise ValueError(f'The depot spur never gets {DEPOT_MAIN_CLEARANCE_M:g} m away from the main line')
    return {'polyline':spur,'points':points,'junction_m':junction,'junction_point':J,'clear_m':clear_at,'slot_gap_m':float(gap),
            'from_station':station,'corners':corners.corners}

def depot_order(route,d0s,junction):
    """Arrival order: ascending forward loop distance from each train's lead point to the junction."""
    return sorted(range(len(d0s)),key=lambda k:((junction-d0s[k])%route.length,k))

def depot_slots(spur_length,clear_m,count,front,rear,gap):
    """Lead-point distances along the spur (from the junction) for arrival positions 0..count-1: the first arrival takes the
    farthest slot at the spur end; each next one consist + gap closer. The nearest consist's rear must stay clear_m out."""
    consist=front+rear;needed=clear_m+count*consist+(count-1)*gap
    if needed>spur_length+1e-6:
        raise ValueError(f'The depot spur is {spur_length:.1f} m long but {count} stabling slot(s) of {consist:.1f} m with {gap:g} m gaps, '
                         f'starting {clear_m:.1f} m out where the spur clears the main line, need {needed:.1f} m; extend depot.path_m')
    return [spur_length-front-j*(consist+gap) for j in range(count)]

def move_profile(length,cap,accel,step=.25):
    """Start and stop at rest over `length` m: accelerate/brake at `accel` under the speed cap(x) sampled every <= step m."""
    if length<1e-9:return {'length':0.0,'step':0.0,'speeds':[0.0],'times':[0.0],'seconds':0.0}
    n=max(2,math.ceil(length/step));ds=length/n;caps=[cap(i*ds) for i in range(n+1)]
    caps=[min(caps[max(0,i-1):i+2]) for i in range(n+1)];v=[0.0]*(n+1)
    for i in range(1,n):v[i]=min(caps[i],math.sqrt(v[i-1]**2+2*accel*ds))
    for i in range(n-1,0,-1):v[i]=min(v[i],math.sqrt(v[i+1]**2+2*accel*ds))
    times=[0.0]
    for a,b in zip(v,v[1:]):times.append(times[-1]+2*ds/(a+b))
    return {'length':length,'step':ds,'speeds':v,'times':times,'seconds':times[-1]}

def profile_distance(p,t):
    """Distance covered t seconds into a move_profile (constant acceleration within each step); exact at both ends."""
    if t<=0 or not p['length']:return 0.0
    if t>=p['seconds']:return p['length']
    times,v=p['times'],p['speeds'];i=min(len(times)-2,bisect.bisect_right(times,t)-1);tau=t-times[i];a=(v[i+1]-v[i])/(times[i+1]-times[i])
    return min(p['length'],i*p['step']+v[i]*tau+.5*a*tau*tau)

def profile_time(p,x):
    """Inverse of profile_distance: seconds until distance x is reached."""
    if x<=0 or not p['length']:return 0.0
    if x>=p['length']:return p['seconds']
    i=min(len(p['times'])-2,int(x/p['step']));v0,v1=p['speeds'][i],p['speeds'][i+1];dt=p['times'][i+1]-p['times'][i];a=(v1-v0)/dt;r=x-i*p['step']
    tau=r/v0 if abs(a)<1e-12 else (-v0+math.sqrt(max(0.0,v0*v0+2*a*r)))/a
    return p['times'][i]+max(0.0,min(dt,tau))

def depot_plan(route,raw,front,rear,d0s):
    """Everything the baker needs for FAPObjectToDepot/FromDepot/Stabled: spur, slots, per-train journeys (loop metres
    to the junction, then spur metres to the slot) and sequential start times. ToDepot runs trains in arrival order, each
    starting once the previous one's rear is DEPOT_CLEAR_M past the junction (or it has stopped); FromDepot retraces the
    journeys backwards in reverse order, each starting once the previous one's front is DEPOT_CLEAR_M back past the junction."""
    spur=depot_spur(route,raw,front);L=route.length;count=len(d0s);junction=spur['junction_m']
    for k,d in enumerate(d0s):
        if overlaps(route,d-rear,d+front,junction-DEPOT_JUNCTION_FREE_M,junction+spur['clear_m']):
            raise ValueError(f'Train {k+1} stands over the depot junction at {junction:.1f} m at frame 0; move depot.junction_m or the stations')
    slots=depot_slots(spur['polyline'].length,spur['clear_m'],count,front,rear,spur['slot_gap_m'])
    order=depot_order(route,d0s,junction);accel=route.accel or 1.0;spur_speed=min(route.speed,DEPOT_SPUR_SPEED_M_S);trains=[None]*count
    for j,k in enumerate(order):
        loop_m=(junction-d0s[k])%L;lead=slots[j];total=loop_m+lead
        def cap(x,loop_m=loop_m):return spur_speed if x+front>=loop_m else route.speed
        trains[k]={'train':k,'d0':d0s[k],'arrival':j,'loop_m':loop_m,'lead_s':lead,'length':total,
                   'to':move_profile(total,cap,accel),'from':move_profile(total,lambda s,total=total,cap=cap:cap(total-s),accel)}
    t=0.0
    for k in order:
        tr=trains[k];tr['to_start']=t;t+=profile_time(tr['to'],min(tr['length'],tr['loop_m']+rear+DEPOT_CLEAR_M))
    t=0.0
    for k in reversed(order):
        tr=trains[k];tr['from_start']=t;t+=profile_time(tr['from'],min(tr['length'],tr['length']-tr['loop_m']+front+DEPOT_CLEAR_M))
    to_s=max(tr['to_start']+tr['to']['seconds'] for tr in trains);from_s=max(tr['from_start']+tr['from']['seconds'] for tr in trains)
    return {'spur':spur,'slots':slots,'order':order,'trains':trains,'to_seconds':to_s,'from_seconds':from_s,'accel':accel,'spur_speed':spur_speed}

def depot_position(plan,k,which,t):
    """Journey distance x of train k's lead point t seconds into 'to' (0 -> length) or 'from' (length -> 0)."""
    tr=plan['trains'][k];s=profile_distance(tr[which],t-tr[which+'_start'])
    return s if which=='to' else tr['length']-s

def journey_point(route,spur,d0,loop_m,x):
    """World metres of journey distance x: loop distance d0+x up to the junction, then spur distance x-loop_m."""
    return route.point(d0+x)[0] if x<=loop_m else spur.point(x-loop_m)[0]

def journey_pose(route,spur,d0,loop_m,x,offset=0.0,pivot=0.0,legacy=False):
    """Vehicle pose `offset` behind the lead at journey distance x. Wholly on the loop it is exactly the loop's pose
    (so the ends of the depot moves match FAPObjectParked and the loop's frame 0); on or across the spur it rides the chord."""
    center=x-offset
    if center+pivot<=loop_m:
        if legacy:point,yaw=route.point(d0+x);return {'point':point,'yaw':yaw,'pitch':0.0,'bank':0.0}
        return route.vehicle_pose(d0+x,offset,pivot)
    if not pivot:
        point,yaw=spur.point(center-loop_m);a=journey_point(route,spur,d0,loop_m,center-.5);b=journey_point(route,spur,d0,loop_m,center+.5)
        run=math.hypot(b[0]-a[0],b[1]-a[1])
        return {'point':point,'yaw':yaw,'pitch':math.atan2(b[2]-a[2],run) if route.follow_grade and not legacy and run>1e-9 else 0.0,'bank':0.0}
    f=journey_point(route,spur,d0,loop_m,center+pivot);r=journey_point(route,spur,d0,loop_m,center-pivot);dx,dy,dz=(a-b for a,b in zip(f,r))
    return {'point':tuple((a+b)/2 for a,b in zip(f,r)),'yaw':math.atan2(dy,dx)-math.pi/2,'pitch':math.atan2(dz,math.hypot(dx,dy)) if route.follow_grade else 0.0,'bank':0.0}
