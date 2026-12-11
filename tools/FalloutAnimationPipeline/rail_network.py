"""Validated track graphs, padded common cycles, and conservative resource reservations.

Each service owns one Route and visits an ordered edge path. A shuttle retraces it;
a loop must close. Services run once per common cycle and hold at their origin in
the padding. Reservations cover the whole train, the swept distance between frames,
and an explicit clearance time. Junctions are exclusive resources as well as edges.
"""
from pathlib import Path
import argparse,copy,heapq,json,math,re
from object_route import Route,overlaps,runs

IDENT=re.compile(r'[A-Za-z][A-Za-z0-9_]{0,47}')
FRAME_LIMIT=300000

def number(value,label,minimum=0):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<minimum:
        raise ValueError(label+' must be finite and >= '+str(minimum))
    return float(value)

def point(value,label):
    if not isinstance(value,(list,tuple)) or len(value)!=3:raise ValueError(label+' must be XYZ metres')
    return tuple(number(v,label,-1e12) for v in value)

def merge(spans):
    out=[]
    for a,b in sorted(spans):
        if b<=a:continue
        if out and a<=out[-1][1]:out[-1][1]=max(out[-1][1],b)
        else:out.append([a,b])
    return out

def cyclic(spans,period):
    out=[]
    for a,b in spans:
        if b-a>=period:return [[0,period]]
    for start,end in spans:
        width=end-start
        if width<=0:continue
        a=start%period;b=a+width
        out.append([a,min(b,period)])
        if b>period:out.append([0,b-period])
    return merge(out)

def conflict(a,b):
    return any(x<q and p<y for x,y in a for p,q in b)

def from_legacy(config,name='Main'):
    """A graph view whose service_config is exactly the original project dictionary."""
    if not IDENT.fullmatch(name):raise ValueError('Invalid service identifier')
    config=copy.deepcopy(config);route=Route(config);raw=config.get('path_m')
    if raw:
        pts=[list(p) for p in raw];first=pts[0];last=pts[-1] if route.kind=='shuttle' else first
        edge={'from':'Origin','to':'End' if route.kind=='shuttle' else 'Origin','path_m':pts}
        if route.kind=='loop' and pts[-1]!=first:edge['path_m'].append(first)
    else:
        first=last=[route.radius,0,0];edge={'from':'Origin','to':'Origin','circle_radius_m':route.radius}
    nodes={'Origin':first}
    if route.kind=='shuttle':nodes['End']=last
    return {'version':1,'fps':route.fps,'nodes':nodes,'edges':{'Line':edge},'services':[{'id':name,'edges':['Line'],'route_type':route.kind,
        'config':{k:v for k,v in config.items() if k not in ('path_m','route_type','radius_m')},
        'legacy_geometry':{'keys':[k for k in ('path_m','route_type','radius_m') if k in config],
            'closed_point':bool(raw and raw[0]==raw[-1]),'radius_m':config.get('radius_m')}}]}

class Network:
    def __init__(self,raw,base=None):
        if not isinstance(raw,dict) or raw.get('version',1)!=1:raise ValueError('Network version must be 1')
        self.raw=copy.deepcopy(raw);self.base={k:v for k,v in (base or {}).items() if k!='network'}
        self.fps=int(raw.get('fps',self.base.get('fps',30)));self.clearance_s=number(raw.get('clearance_s',2),'clearance_s',1/max(1,self.fps))
        if not 1<=self.fps<=120:raise ValueError('Network fps must be 1-120')
        nodes=raw.get('nodes');edges=raw.get('edges');services=raw.get('services')
        if not isinstance(nodes,dict) or not nodes or not isinstance(edges,dict) or not edges:raise ValueError('Network needs nodes and edges')
        if not isinstance(services,list) or not 1<=len(services)<=16:raise ValueError('Network needs 1-16 services')
        self.nodes={name:point(p,'node '+name) for name,p in nodes.items()};self.edges={};self.incident={name:[] for name in nodes}
        if any(not isinstance(n,str) or not IDENT.fullmatch(n) for n in [*nodes,*edges]):raise ValueError('Node and edge names must be identifiers')
        for name,e in edges.items():
            if not isinstance(e,dict) or e.get('from') not in nodes or e.get('to') not in nodes:raise ValueError('Edge '+name+' has an unknown node')
            a,b=e['from'],e['to'];circle=e.get('circle_radius_m')
            if circle is not None:
                radius=number(circle,name+' circle radius',.001)
                if a!=b or math.dist(self.nodes[a],(radius,0,0))>1e-5:raise ValueError('Circle edges must start/end at [radius,0,0]')
                pts=None
            else:
                pts=[point(p,name+' path') for p in e.get('path_m',[nodes[a],nodes[b]])]
                if len(pts)<2 or math.dist(pts[0],self.nodes[a])>1e-5 or math.dist(pts[-1],self.nodes[b])>1e-5:raise ValueError('Edge '+name+' path must meet its nodes')
                if any(math.dist(x,y)<1e-5 for x,y in zip(pts,pts[1:])):raise ValueError('Duplicate points in edge '+name)
            resource=e.get('resource',name)
            if not isinstance(resource,str) or not IDENT.fullmatch(resource):raise ValueError('Invalid edge resource')
            self.edges[name]={**e,'path_m':pts,'resource':resource};self.incident[a].append(name);self.incident[b].append(name)
        self._check_crossings()
        self.junctions={n for n,es in self.incident.items() if len(es)>=3}
        if any(len(set(self.incident[n]))<3 for n in self.junctions):raise ValueError('Split self-loop edges into distinct rail arms before adding a junction')
        self.services=[];ids=set()
        for entry in services:
            if not isinstance(entry,dict) or not isinstance(entry.get('id'),str) or not IDENT.fullmatch(entry['id']) or entry['id'] in ids:raise ValueError('Service identifiers must be unique')
            ids.add(entry['id']);config,path,visits=self._config(entry);route=Route(config)
            if route.fps!=self.fps:raise ValueError('All network services must use the common fps')
            self.services.append({'id':entry['id'],'config':config,'route':route,'path':path,'visits':visits,
                'offset':None if 'offset_s' not in entry else round(number(entry['offset_s'],'offset_s')*self.fps)})
        self.frames=None;self.offsets=None;self.reservations=None;self._basis=None

    def _check_crossings(self):
        """Unmarked centre-line crossings cannot be made safe by independent resource IDs."""
        items=list(self.edges.items());height=number(self.raw.get('vertical_clearance_m',6),'vertical_clearance_m',.1)
        for i,(left,a) in enumerate(items):
            if a['path_m'] is None:
                if len(items)>1:raise ValueError('Mixed circle/polyline graphs are not supported; author the circle as edge polylines')
                continue
            for right,b in items[i+1:]:
                if b['path_m'] is None or a['resource']==b['resource']:continue
                shared={a['from'],a['to']}&{b['from'],b['to']}
                for p,q in zip(a['path_m'],a['path_m'][1:]):
                    for r,s in zip(b['path_m'],b['path_m'][1:]):
                        ux,uy=q[0]-p[0],q[1]-p[1];vx,vy=s[0]-r[0],s[1]-r[1];dx,dy=r[0]-p[0],r[1]-p[1];det=ux*vy-uy*vx
                        if abs(det)<1e-10:
                            if abs(dx*uy-dy*ux)>1e-7:continue
                            den=ux*ux+uy*uy
                            if den<1e-10:continue
                            lo,hi=sorted(((dx*ux+dy*uy)/den,((s[0]-p[0])*ux+(s[1]-p[1])*uy)/den))
                            if min(1,hi)-max(0,lo)<=1e-6:continue
                            t=(max(0,lo)+min(1,hi))/2;cross=(p[0]+t*ux,p[1]+t*uy,p[2]+t*(q[2]-p[2]))
                            vd=vx*vx+vy*vy;v=0 if vd<1e-10 else ((cross[0]-r[0])*vx+(cross[1]-r[1])*vy)/vd
                        else:
                            t=(dx*vy-dy*vx)/det;v=(dx*uy-dy*ux)/det
                            if not -1e-7<=t<=1+1e-7 or not -1e-7<=v<=1+1e-7:continue
                            cross=(p[0]+t*ux,p[1]+t*uy,p[2]+t*(q[2]-p[2]))
                        other_z=r[2]+v*(s[2]-r[2])
                        if abs(cross[2]-other_z)>=height:continue
                        if abs(det)>=1e-10 and any(math.dist(cross,self.nodes[n])<1e-5 for n in shared):continue
                        raise ValueError(f'Unprotected crossing/overlap between {left} and {right}; split at a shared junction or give a truly shared section the same resource')

    def _config(self,service):
        walk=service.get('edges')
        if not isinstance(walk,list) or not walk:raise ValueError('Service needs an ordered edge path')
        config=copy.deepcopy(self.base);config.update(copy.deepcopy(service.get('config') or {}))
        kind=service.get('route_type','loop')
        if kind not in ('loop','shuttle'):raise ValueError('Service route_type must be loop or shuttle')
        points=[];path=[];visits=[];node=None;length=0.0;circle=None
        for item in walk:
            name=item if isinstance(item,str) else item.get('edge') if isinstance(item,dict) else None
            reverse=False if isinstance(item,str) else item.get('reverse',False)
            if type(reverse)!=bool or name not in self.edges:raise ValueError('Unknown service edge or invalid reverse flag')
            edge=self.edges[name];a,b=(edge['to'],edge['from']) if reverse else (edge['from'],edge['to'])
            if node is not None and a!=node:raise ValueError('Service edge path is disconnected at '+name)
            if not points:origin=a
            pts=edge['path_m']
            if pts is None:
                if len(walk)!=1 or kind!='loop':raise ValueError('A circle edge must be the only edge of a loop service')
                circle=edge['circle_radius_m'];points=[self.nodes[a]];length=math.tau*circle
            else:
                pts=list(reversed(pts)) if reverse else pts
                start=length;length+=sum(math.dist(x,y) for x,y in zip(pts,pts[1:]));points.extend(pts if not points else pts[1:])
                visits.append({'edge':name,'resource':'edge:'+edge['resource'],'from':a,'to':b,'start_raw':start,'end_raw':length,'point':self.nodes[b]})
            path.append((name,reverse));node=b
        if kind=='loop' and node!=origin:raise ValueError('Loop service must close at its origin')
        legacy=service.get('legacy_geometry');config.pop('network',None)
        if legacy:
            # Only geometry keys that existed originally are emitted. The graph remains the sole geometry authority.
            keys=legacy['keys']
            if circle is None:
                if points[-1]==points[0] and not legacy.get('closed_point'):points.pop()
                config['path_m']=[list(p) for p in points]
            if circle is not None:
                original=legacy.get('radius_m')
                if 'radius_m' in keys and original is not None and float(original)==circle:config['radius_m']=original
                elif 'radius_m' in keys or circle!=100:config['radius_m']=circle
            implied='shuttle' if config.get('closed') is False and circle is None else 'loop'
            if 'route_type' in keys or kind!=implied:config['route_type']=kind
        else:
            config['route_type']=kind
            if 'fps' not in (service.get('config') or {}):config['fps']=self.fps
            if circle is not None:config.pop('path_m',None);config['radius_m']=circle
            else:config['path_m']=[list(p) for p in points]
        anchors=service.get('station_nodes')
        if anchors is not None:
            if circle is not None or config.get('corner_radius_m',0):raise ValueError('Node stations require authored edge polylines without automatic corner rounding')
            if not isinstance(anchors,list) or not anchors or anchors[0]!=origin or any(not isinstance(n,str) or n not in self.nodes for n in anchors):
                raise ValueError('station_nodes must start at the service origin and name existing nodes')
            distances=[0.0];cursor=0
            for stop in anchors[1:]:
                while cursor<len(visits) and visits[cursor]['to']!=stop:cursor+=1
                if cursor==len(visits):raise ValueError('Station node '+stop+' is not visited in the requested order')
                distances.append(visits[cursor]['end_raw']);cursor+=1
            config['stations_m']=distances
        if config.get('depot') and not legacy:raise ValueError('Network services do not yet support depot journeys; use separate service projects')
        return config,path,visits

    def path_between(self,start,end):
        """Shortest existing rail path by 3D length; explicit reverse edges, stable ties."""
        if start not in self.nodes or end not in self.nodes:raise ValueError('Choose existing start and end nodes')
        if start==end:raise ValueError('Choose different consecutive stops')
        adjacency={n:[] for n in self.nodes}
        for name,edge in sorted(self.edges.items()):
            if edge['path_m'] is None:continue  # a self-loop cannot connect different nodes
            length=sum(math.dist(a,b) for a,b in zip(edge['path_m'],edge['path_m'][1:]))
            adjacency[edge['from']].append((edge['to'],name,False,length))
            adjacency[edge['to']].append((edge['from'],name,True,length))
        queue=[(0.0,start)];distance={start:0.0};previous={}
        while queue:
            total,node=heapq.heappop(queue)
            if total!=distance[node]:continue
            if node==end:break
            for target,name,reverse,length in adjacency[node]:
                value=total+length
                if value<distance.get(target,math.inf):
                    distance[target]=value;previous[target]=(node,name,reverse);heapq.heappush(queue,(value,target))
        if end not in previous:raise ValueError('No connected rail path from '+start+' to '+end)
        path=[];node=end
        while node!=start:
            node,name,reverse=previous[node];path.append({'edge':name,'reverse':True} if reverse else name)
        return list(reversed(path))

    def service_config(self,index):return copy.deepcopy(self.services[index]['config'])

    def _project_boundary(self,route,p,near):
        if not route.points:return near
        candidates=[];window=max(2.0,route.length*.15)
        for i,(a,b) in enumerate(zip(route.points,route.points[1:])):
            lo,hi=route.cumulative[i:i+2]
            if hi<near-window or lo>near+window:continue
            delta=tuple(y-x for x,y in zip(a,b));den=sum(v*v for v in delta)
            t=max(0,min(1,sum((x-y)*d for x,y,d in zip(p,a,delta))/den));q=tuple(x+d*t for x,d in zip(a,delta))
            candidates.append((math.dist(p,q),abs(lo+t*(hi-lo)-near),lo+t*(hi-lo)))
        if not candidates:raise ValueError('Could not project an edge boundary onto its service route')
        return min(candidates)[2]

    def _occupancy(self,service,front,rear):
        route=service['route'];visits=service['visits'];raw_length=visits[-1]['end_raw'] if visits else route.length
        spans=[];start=0.0
        for v in visits:
            end=route.length if v is visits[-1] else self._project_boundary(route,v['point'],v['end_raw']/raw_length*route.length)
            if end<=start:raise ValueError('Edge boundaries are not ordered after corner rounding')
            spans.append((v['resource'],start,end));start=end
        if not spans:spans=[('edge:'+self.edges[service['path'][0][0]]['resource'],0,route.length)]
        junctions=[];margin=max(2.0,float(route.corner or 0))
        for v,(_,a,b) in zip(visits,spans):
            if v['from'] in self.junctions:junctions.append(('node:'+v['from'],a-margin,a+margin))
            if v['to'] in self.junctions:junctions.append(('node:'+v['to'],b-margin,b+margin))
        all_spans=spans+junctions;resources={name:[] for name,_,_ in all_spans};previous=route.sample(0)['distance']
        for f in range(route.frames):
            d=route.sample(f)['distance'];p=previous
            if route.kind=='loop' and d-p<-route.length/2:p-=route.length
            lo,hi=min(p,d)-rear,max(p,d)+front
            for name in resources:resources[name].append(any(n==name and overlaps(route,lo,hi,a,b) for n,a,b in all_spans))
            previous=d
        holding={name for name,a,b in all_spans if overlaps(route,route.stations[0]-rear,route.stations[0]+front,a,b)}
        return {name:runs(values) for name,values in resources.items()},holding

    def schedule(self,front_m=6.0,rear_m=6.0):
        front=number(front_m,'front_m');rear=number(rear_m,'rear_m');padding=math.ceil(self.clearance_s*self.fps)
        basis=(front,rear)
        if self._basis==basis:return self
        occupancy=[self._occupancy(s,front,rear) for s in self.services];natural=max(s['route'].frames for s in self.services)
        requested=self.raw.get('cycle_s');period=round(number(requested,'cycle_s',1/self.fps)*self.fps) if requested is not None else natural
        if period<natural:raise ValueError('Network cycle is shorter than a service round trip')
        maximum=period if requested is not None else min(FRAME_LIMIT,sum(s['route'].frames for s in self.services)+2*padding*len(self.services))
        def windows(k,offset,period):
            spans,holding=occupancy[k];duration=self.services[k]['route'].frames;out={}
            for name,values in spans.items():
                shifted=[[a+offset-padding,b+offset+padding] for a,b in values]
                if name in holding:shifted+=[[-padding,offset+padding],[offset+duration-padding,period+padding]]
                out[name]=cyclic(shifted,period)
            return out
        last_conflict=None
        while period<=maximum and period<=FRAME_LIMIT:
            used={};offsets=[];selected=[];failed=False
            for k,service in enumerate(self.services):
                fixed=service['offset'];candidate=0 if fixed is None else fixed;limit=period-service['route'].frames;accepted=False
                while candidate<=limit:
                    current=windows(k,candidate,period);bad=[name for name,w in current.items() if conflict(w,used.get(name,[]))]
                    if not bad:
                        offsets.append(candidate);selected.append(current)
                        for name,w in current.items():used[name]=merge(used.get(name,[])+w)
                        accepted=True;break
                    last_conflict={'service':service['id'],'resources':bad,'offset_s':candidate/self.fps}
                    if fixed is not None:break
                    candidate+=max(1,self.fps)  # greedy one-second offsets; every accepted window is checked at frame precision
                if not accepted:failed=True;break
            if not failed:
                self.frames=period;self.offsets=offsets;self.reservations=selected;self._basis=basis;return self
            if requested is not None:break
            period+=self.fps
        raise ValueError('No conflict-free network timetable within the frame/cycle limit: '+json.dumps(last_conflict))

    def sample(self,index,frame):
        if self.frames is None:self.schedule()
        service=self.services[index];route=service['route'];phase=float(frame)%self.frames-self.offsets[index]
        if frame==self.frames:phase=self.frames-self.offsets[index]
        local=max(0,min(route.frames,phase));state=route.sample(local)
        if phase<0 or phase>=route.frames:state=dict(state,moving=False,velocity=0,door=0,door_right=0)
        return state

    def report(self):
        if self.frames is None:self.schedule()
        return {'version':1,'fps':self.fps,'frames':self.frames,'cycle_seconds':self.frames/self.fps,'clearance_s':self.clearance_s,'front_m':self._basis[0],'rear_m':self._basis[1],
            'services':[{'id':s['id'],'natural_seconds':s['route'].frames/self.fps,'offset_s':self.offsets[i]/self.fps,
                         'padding_s':(self.frames-s['route'].frames)/self.fps,'reservations':{n:[[a/self.fps,b/self.fps] for a,b in w] for n,w in self.reservations[i].items()}}
                        for i,s in enumerate(self.services)],
            'proof':'Disjoint edge/junction windows, whole-consist swept span between frames plus clearance; assumes graph describes every physical shared section.',
            'runtime_verified':False}

class BakeRoute:
    """Legacy route geometry with a common network frame range for the existing baker."""
    def __init__(self,network,index=0):
        self.network=network;self.index=index;self.route=network.services[index]['route'];self.frames=network.frames;self.fps=network.fps
    def __getattr__(self,name):return getattr(self.route,name)
    def sample(self,frame):return self.network.sample(self.index,frame)
    def timetable(self):
        table=copy.deepcopy(self.route.timetable());offset=self.network.offsets[self.index]/self.fps
        for stop in table['stops']:
            stop['arrive_s']+=offset;stop['depart_s']+=offset
        table['cycle_seconds']=self.frames/self.fps;return table
    def report(self,rear_m=0,front_m=0):
        report=self.route.report(rear_m,front_m);report['network_cycle_seconds']=self.frames/self.fps;return report

def route_for_config(config,manifest=None):
    """Shared build/stage hook; source projects without network retain the exact Route path."""
    if not config.get('network'):return Route(config)
    evidence=(manifest or {}).get('network') or {};raw=config['network']
    net=Network(raw,config)
    if len(net.services)==1 and raw['services'][0].get('legacy_geometry'):return net.services[0]['route']
    net.schedule(evidence.get('front_m',raw.get('front_m',6)),evidence.get('rear_m',raw.get('rear_m',6)))
    return BakeRoute(net)

def write_project(base_path,network_path,target):
    """Import a graph into a NEW object project, retaining mesh roles and resolving asset paths."""
    from pipeline import game_directory
    from installation import write
    base_path=Path(base_path).resolve();target=Path(target).resolve();network_path=Path(network_path).resolve()
    if target.exists():raise ValueError('Choose a new project path; existing authored projects are never overwritten')
    data=(game_directory()/'Data').resolve()
    if target.is_relative_to(data):raise ValueError('Stage projects outside game Data')
    base=json.loads(base_path.read_text(encoding='utf-8-sig'));raw=json.loads(network_path.read_text(encoding='utf-8-sig'))
    removed=[]
    # These settings belong to each graph service, or to the future separate service runtime.
    for key in ('network','path_m','radius_m','closed','route_type','stations_m','station_spacing_m','station_dwell_s','station_doors','station_names',
                'corner_radius_m','speed_limits','trains','signals','crossings','depot','lights','schedule','leg_sequences','ground','scenery','navmesh','commuters','sounds','sound_events','monitor'):
        if key in base:base.pop(key);removed.append(key)
    source=Path(base['source']);base['source']=str((base_path.parent/source).resolve())
    base['output']=str(target.parent/(target.stem+'-build'));base['network']=raw;base['fps']=raw.get('fps',base.get('fps',30))
    # Parse now, but reserve against measured extents only in the exporter.
    Network(raw,base)
    write(target,(json.dumps(base,indent=2,allow_nan=False)+'\n').encode('utf-8'))
    return {'project':str(target),'output':base['output'],'removed_legacy_options':removed,'note':'Review car count/mesh roles. Each graph service owns its geometry/stops; no game files installed.'}

def write_reports(config,manifest,output):
    """Network-specific build report. Never apply single-route traffic assumptions to a graph."""
    from installation import write
    from pipeline import game_directory
    import html
    output=Path(output).resolve()
    if output.is_relative_to((game_directory()/'Data').resolve()):raise ValueError('Write network reports outside game Data')
    built=manifest.get('network') or {};network=Network(config['network'],config).schedule(built['front_m'],built['rear_m']);report=network.report()
    if (built.get('frames'),built.get('fps'))!=(report['frames'],report['fps']) or len(built.get('services',[]))!=len(report['services']):raise ValueError('Network report differs from built schedule')
    for a,service in enumerate(report['services']):
        if service['offset_s']!=built['services'][a]['offset_s'] or service['reservations']!=built['services'][a]['reservations']:raise ValueError('Network report resource/timing windows differ from the bake')
    report.update(findings=[],report_kind='rail_network',build_proof='Reservations recomputed against the measured build extents; baked NIF visuals require separate read-back/runtime checks.')
    path=output/'operations-report.json';write(path,json.dumps(report,indent=2).encode())
    text=['# Network operations report','',f"Common cycle: {report['cycle_seconds']:.3f} s at {report['fps']} fps ({report['frames']} frames).",
        f"Measured lead extents: {report['front_m']:.3f} m front, {report['rear_m']:.3f} m rear. Clearance: {report['clearance_s']:.3f} s.",'',report['proof'],'',
        'This report checks resources and timing. It does not verify game collision, carrying, sounds, passengers, doors or rendered switch geometry.','',
        '| Service | Start offset (s) | Natural cycle (s) | Terminal padding (s) |','|---|---:|---:|---:|']
    for s in report['services']:text.append(f"| {s['id']} | {s['offset_s']:.3f} | {s['natural_seconds']:.3f} | {s['padding_s']:.3f} |")
    md=output/'operations-report.md';write(md,('\n'.join(text)+'\n').encode())
    points=[p for edge in network.edges.values() for p in (edge['path_m'] or [(edge['circle_radius_m']*math.cos(i*math.tau/64),edge['circle_radius_m']*math.sin(i*math.tau/64),0) for i in range(65)])]
    xmin,xmax=min(p[0] for p in points),max(p[0] for p in points);ymin,ymax=min(p[1] for p in points),max(p[1] for p in points)
    scale=min(900/max(1,xmax-xmin),580/max(1,ymax-ymin))
    def xy(p):return 50+(p[0]-xmin)*scale,630-(p[1]-ymin)*scale
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="700" viewBox="0 0 1000 700">','<rect width="1000" height="700" fill="#f5f4ef"/>']
    for name,edge in network.edges.items():
        pp=edge['path_m']
        if pp is None:
            r=edge['circle_radius_m'];pp=[(r*math.cos(i*math.tau/64),r*math.sin(i*math.tau/64),0) for i in range(65)]
        svg.append('<polyline points="'+' '.join('%.2f,%.2f'%xy(p) for p in pp)+'" fill="none" stroke="#3b4650" stroke-width="4"/>')
    for name,p in network.nodes.items():
        x,y=xy(p);svg.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="6" fill="'+('#be5e16' if name in network.junctions else '#2e6bb2')+'"/>')
        svg.append(f'<text x="{x+9:.2f}" y="{y-9:.2f}" font-family="sans-serif" font-size="14">{html.escape(name)}</text>')
    svg.extend(('<text x="30" y="30" font-family="sans-serif" font-size="18">Authored network graph; resource/timing proof in operations-report.json</text>','</svg>'))
    diagram=output/'network-track.svg';write(diagram,'\n'.join(svg).encode())
    return {'report_json':str(path),'report_md':str(md),'route_plan':str(diagram)}

def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='command',required=True)
    a=s.add_parser('from-project');a.add_argument('project');a.add_argument('output')
    a=s.add_parser('check');a.add_argument('network');a.add_argument('--front',type=float,default=6);a.add_argument('--rear',type=float,default=6)
    a=s.add_parser('project');a.add_argument('base');a.add_argument('network');a.add_argument('output')
    a=p.parse_args()
    if a.command=='from-project':
        out=Path(a.output)
        if out.exists():raise ValueError('Choose a new network output')
        out.write_text(json.dumps(from_legacy(json.loads(Path(a.project).read_text(encoding='utf-8-sig'))),indent=2)+'\n',encoding='utf-8');print(out)
    elif a.command=='project':print(json.dumps(write_project(a.base,a.network,a.output),indent=2))
    else:print(json.dumps(Network(json.loads(Path(a.network).read_text(encoding='utf-8-sig'))).schedule(a.front,a.rear).report(),indent=2))
if __name__=='__main__':main()
