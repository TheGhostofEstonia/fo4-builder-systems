"""Fallout 4 v15 NAVM/NAVI candidates for flat walking surfaces.

Schema: installed wbDefinitionsFO4.pas NVNM/NAVI and vanilla record roundtrips.
No automatic finalization or claim of CK/game validation. No live Data writes.
"""
from pathlib import Path
import argparse,copy,json,math,re,struct
from collections import defaultdict,deque
from game_test.plugin_records import Record,records,packed,group,sub,zstr
from installation import write

VERSION=15
PATHING_CELL_CRC=0xA5E9A03C
NAVI_ID=0xFF1
MAX_TRIANGLES=32767
TRIANGLE=struct.Struct('<3H3hfBHH')

class Reader:
    def __init__(self,raw):self.raw=memoryview(raw);self.pos=0
    def take(self,fmt):
        size=struct.calcsize(fmt)
        if self.pos+size>len(self.raw):raise ValueError('Truncated navmesh field')
        result=struct.unpack_from(fmt,self.raw,self.pos);self.pos+=size;return result
    def array(self,fmt):
        count,=self.take('<I');size=struct.calcsize(fmt)
        if count>1_000_000 or count*size>len(self.raw)-self.pos:raise ValueError('Invalid navmesh array count')
        return [self.take(fmt) for _ in range(count)]
    def end(self):
        if self.pos!=len(self.raw):raise ValueError('Unsupported trailing navmesh bytes')

def decode_nvnm(raw):
    r=Reader(raw);version,crc,world,parent=r.take('<4I')
    if version!=VERSION:raise ValueError('Only Fallout 4 NVNM version 15 is supported')
    vertices=r.array('<3f');triangles=[]
    for t in r.array('<3H3hfBHH'):
        triangles.append(dict(vertices=list(t[:3]),neighbours=list(t[3:6]),height=t[6],unknown=t[7],flags=t[8],cover_flags=t[9]))
    edge_links=r.array('<IIhB');door_links=r.array('<hII');cover=r.array('<HH4s');cover_map=r.array('<Hh');waypoints=r.array('<3fhI')
    divisor,sx,sy,*bounds=r.take('<I8f')
    if not 1<=divisor<=256:raise ValueError('Invalid navmesh grid divisor')
    cells=[[v[0] for v in r.array('<h')] for _ in range(divisor*divisor)];r.end()
    return dict(version=version,crc=crc,world=world,parent=parent,vertices=[list(v) for v in vertices],triangles=triangles,
                edge_links=edge_links,door_links=door_links,cover=cover,cover_map=cover_map,waypoints=waypoints,
                grid=dict(divisor=divisor,size=[sx,sy],bounds=bounds,cells=cells))

def _array(fmt,values):return struct.pack('<I',len(values))+b''.join(struct.pack(fmt,*v) for v in values)

def encode_nvnm(mesh):
    """Serialize a decoded v15 record exactly; validate() is separate for authored geometry."""
    raw=struct.pack('<4I',VERSION,mesh.get('crc',PATHING_CELL_CRC),mesh.get('world',0),mesh['parent'])
    raw+=_array('<3f',mesh['vertices'])
    raw+=_array('<3H3hfBHH',[tuple(t['vertices'])+tuple(t['neighbours'])+(t['height'],t.get('unknown',0),t.get('flags',0),t.get('cover_flags',0)) for t in mesh['triangles']])
    for field,fmt in [('edge_links','<IIhB'),('door_links','<hII'),('cover','<HH4s'),('cover_map','<Hh'),('waypoints','<3fhI')]:raw+=_array(fmt,mesh.get(field,[]))
    grid=mesh['grid'];raw+=struct.pack('<I8f',grid['divisor'],*grid['size'],*grid['bounds'])
    raw+=b''.join(_array('<h',[(v,) for v in cell]) for cell in grid['cells']);return raw

def decode_nvmi(raw):
    r=Reader(raw);fid,flags,x,y,z,preferred=r.take('<II4f');edge=[v[0] for v in r.array('<I')];prefer=[v[0] for v in r.array('<I')];doors=r.array('<II')
    island,=r.take('<B');geometry=None
    if island:
        bounds=list(r.take('<6f'));triangles=[list(v) for v in r.array('<3H')];vertices=[list(v) for v in r.array('<3f')]
        geometry=dict(bounds=bounds,triangles=triangles,vertices=vertices)
    crc,world,parent=r.take('<3I');r.end()
    return dict(form_id=fid,flags=flags,location=[x,y,z],preferred=preferred,edge_links=edge,preferred_links=prefer,door_links=doors,island=geometry,crc=crc,world=world,parent=parent)

def encode_nvmi(info):
    raw=struct.pack('<II4f',info['form_id'],info['flags'],*info['location'],info.get('preferred',0))
    raw+=_array('<I',[(v,) for v in info.get('edge_links',[])])+_array('<I',[(v,) for v in info.get('preferred_links',[])])+_array('<II',info.get('door_links',[]))
    island=info.get('island');raw+=struct.pack('<B',bool(island))
    if island:raw+=struct.pack('<6f',*island['bounds'])+_array('<3H',island['triangles'])+_array('<3f',island['vertices'])
    return raw+struct.pack('<3I',info.get('crc',PATHING_CELL_CRC),info.get('world',0),info['parent'])

def _finite(values):return all(type(v) in (int,float) and math.isfinite(v) for v in values)

def make_mesh(vertices,triangles,parent,clearance=128.0):
    if type(parent)!=int or not 0<parent<=0xffffffff:raise ValueError('A parent CELL FormID is required')
    if type(clearance) not in (int,float) or not math.isfinite(clearance) or clearance<=0:raise ValueError('Clearance must be positive game units')
    vertices=[list(v) for v in vertices]
    if not 3<=len(vertices)<=65535 or any(len(v)!=3 or not _finite(v) for v in vertices):raise ValueError('Need 3-65535 finite XYZ vertices')
    if not 1<=len(triangles)<=MAX_TRIANGLES:raise ValueError('Need 1-32767 triangles')
    tris=[dict(vertices=list(t),neighbours=[-1,-1,-1],height=float(clearance),unknown=0,flags=0,cover_flags=0) for t in triangles]
    edges={}
    for i,t in enumerate(tris):
        if len(t['vertices'])!=3 or len(set(t['vertices']))!=3 or any(type(v)!=int or not 0<=v<len(vertices) for v in t['vertices']):raise ValueError('Invalid triangle vertices')
        a,b,c=(vertices[v] for v in t['vertices']);cross=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
        if cross<=1e-8:raise ValueError('Triangles must have nondegenerate upward winding')
        for k,(a,b) in enumerate(zip(t['vertices'],t['vertices'][1:]+t['vertices'][:1])):
            key=tuple(sorted((a,b)))
            if key not in edges:edges[key]=[(i,k,a,b)]
            else:
                if len(edges[key])!=1:raise ValueError('Nonmanifold navmesh edge')
                j,l,aa,bb=edges[key][0]
                if (a,b)!=(bb,aa):raise ValueError('Adjacent triangles have inconsistent winding')
                tris[i]['neighbours'][k]=j;tris[j]['neighbours'][l]=i;edges[key].append((i,k,a,b))
    lo=[min(v[i] for v in vertices) for i in range(3)];hi=[max(v[i] for v in vertices) for i in range(3)];hi[2]+=clearance
    divisor=max(1,min(32,math.ceil(math.sqrt(len(tris)/16))));sx=(hi[0]-lo[0])/divisor;sy=(hi[1]-lo[1])/divisor
    if sx<=0 or sy<=0:raise ValueError('Navmesh has no plan-view area')
    cells=[[] for _ in range(divisor*divisor)]
    for i,t in enumerate(tris):
        vv=[vertices[v] for v in t['vertices']]
        xs=[max(0,min(divisor-1,math.floor((v[0]-lo[0])/sx))) for v in vv];ys=[max(0,min(divisor-1,math.floor((v[1]-lo[1])/sy))) for v in vv]
        for y in range(min(ys),max(ys)+1):
            for x in range(min(xs),max(xs)+1):cells[y*divisor+x].append(i)
    mesh=dict(version=VERSION,crc=PATHING_CELL_CRC,world=0,parent=parent,vertices=vertices,triangles=tris,edge_links=[],door_links=[],cover=[],cover_map=[],waypoints=[],
              grid=dict(divisor=divisor,size=[sx,sy],bounds=lo+hi,cells=cells))
    validate(mesh);return mesh

def validate(mesh):
    """Authored meshes: finite geometry, winding, reciprocal exact-edge neighbours and complete grid coverage."""
    vertices=mesh['vertices'];tris=mesh['triangles'];g=mesh['grid'];n=g['divisor']
    if not 1<=len(tris)<=MAX_TRIANGLES or not 3<=len(vertices)<=65535:raise ValueError('Navmesh geometry exceeds index ranges')
    if any(len(v)!=3 or not _finite(v) for v in vertices):raise ValueError('Non-finite navmesh vertex')
    if len(g['cells'])!=n*n or not 1<=n<=256 or not _finite(g['size']+g['bounds']) or min(g['size'])<=0:raise ValueError('Invalid lookup grid')
    bounds=g['bounds'];epsilon=.01
    if len(bounds)!=6 or any(v[i]<bounds[i]-epsilon or v[i]>bounds[i+3]+epsilon for v in vertices for i in range(3)):raise ValueError('Grid bounds do not contain vertices')
    for entries in g['cells']:
        if len(set(entries))!=len(entries) or any(type(v)!=int or not 0<=v<len(tris) for v in entries):raise ValueError('Invalid triangle in lookup grid')
    for i,t in enumerate(tris):
        ids=t['vertices'];neighbours=t['neighbours']
        if len(ids)!=3 or len(set(ids))!=3 or any(type(v)!=int or not 0<=v<len(vertices) for v in ids) or len(neighbours)!=3:raise ValueError('Invalid triangle indices')
        a,b,c=(vertices[v] for v in ids)
        if (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])<=1e-8:raise ValueError('Degenerate or reversed triangle')
        if not math.isfinite(t['height']) or t['height']<=0:raise ValueError('Invalid triangle clearance')
        for edge,j in enumerate(neighbours):
            if j==-1:continue
            if type(j)!=int or not 0<=j<len(tris) or j==i:raise ValueError('Invalid triangle neighbour')
            a,b=ids[edge],ids[(edge+1)%3];other=tris[j]
            matching=[k for k in range(3) if (other['vertices'][k],other['vertices'][(k+1)%3])==(b,a)]
            if len(matching)!=1 or other['neighbours'][matching[0]]!=i:raise ValueError('Neighbour links are not symmetric shared edges')
        xs=[max(0,min(n-1,math.floor((vertices[v][0]-bounds[0])/g['size'][0]))) for v in ids]
        ys=[max(0,min(n-1,math.floor((vertices[v][1]-bounds[1])/g['size'][1]))) for v in ids]
        if any(i not in g['cells'][y*n+x] for y in range(min(ys),max(ys)+1) for x in range(min(xs),max(xs)+1)):raise ValueError('Lookup grid misses a triangle')
    return {'vertices':len(vertices),'triangles':len(tris),'grid_cells':n*n}

def rectangle(center,width,length,yaw,parent,clearance=128.0):
    if len(center)!=3 or not _finite([*center,width,length,yaw]) or width<=0 or length<=0:raise ValueError('Rectangle needs finite center, positive width/length and yaw')
    x,y,z=center;c,s=math.cos(yaw),math.sin(yaw)
    vertices=[[x+c*dx-s*dy,y+s*dx+c*dy,z] for dx,dy in [(-width/2,-length/2),(width/2,-length/2),(width/2,length/2),(-width/2,length/2)]]
    return make_mesh(vertices,[(0,1,2),(0,2,3)],parent,clearance)

def _distance(point,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1];den=dx*dx+dy*dy;t=max(0,min(1,((point[0]-a[0])*dx+(point[1]-a[1])*dy)/den)) if den else 0
    return math.hypot(point[0]-a[0]-t*dx,point[1]-a[1]-t*dy)

def ground_meshes(bounds,z,parent,path=(),track_half_width=0,step=280.0,clearance=128.0,platforms=()):
    """Conservative flat grid; rejects every quad that could touch a buffered track or platform footprint.

    Disconnected components become separate island NAVMs. This does not add stairs or links to raised platforms.
    """
    if len(bounds)!=4 or not _finite([*bounds,z,step,clearance,track_half_width]) or step<=0 or track_half_width<0:raise ValueError('Invalid ground navmesh settings')
    x0,y0,x1,y1=bounds
    if x1<=x0 or y1<=y0:raise ValueError('Ground bounds need positive area')
    if any(len(p)<2 or not _finite(p[:2]) for p in path):raise ValueError('Track path must contain finite XY points')
    nx,ny=math.ceil((x1-x0)/step),math.ceil((y1-y0)/step)
    if nx*ny>16000:raise ValueError('Ground navmesh would exceed 16000 quads; increase grid spacing')
    xs=[x0+(x1-x0)*i/nx for i in range(nx+1)];ys=[y0+(y1-y0)*i/ny for i in range(ny+1)];quads=[]
    halfdiag=math.hypot((x1-x0)/nx,(y1-y0)/ny)/2
    for j in range(ny):
        for i in range(nx):
            center=((xs[i]+xs[i+1])/2,(ys[j]+ys[j+1])/2)
            if any(_distance(center,a,b)<=track_half_width+halfdiag for a,b in zip(path,path[1:])):continue
            blocked=False
            for p in platforms:
                px,py=p['center_units'][:2];a=p['yaw_rad'];dx=center[0]-px;dy=center[1]-py
                if abs(math.cos(a)*dx+math.sin(a)*dy)<=p.get('width_units',210)/2+halfdiag and abs(-math.sin(a)*dx+math.cos(a)*dy)<=p['length_m']*p.get('units',70)/2+halfdiag:blocked=True;break
            if not blocked:quads.append((i,j))
    remaining=set(quads);meshes=[]
    while remaining:
        pending=[min(remaining)];remaining.remove(pending[0]);component=[]
        while pending:
            q=pending.pop();component.append(q)
            for other in ((q[0]-1,q[1]),(q[0]+1,q[1]),(q[0],q[1]-1),(q[0],q[1]+1)):
                if other in remaining:remaining.remove(other);pending.append(other)
        vertices=[];lookup={};triangles=[]
        def vertex(i,j):
            key=(i,j)
            if key not in lookup:lookup[key]=len(vertices);vertices.append([xs[i],ys[j],z])
            return lookup[key]
        for i,j in sorted(component):
            a,b,c,d=vertex(i,j),vertex(i+1,j),vertex(i+1,j+1),vertex(i,j+1);triangles.extend(((a,b,c),(a,c,d)))
        meshes.append(make_mesh(vertices,triangles,parent,clearance))
    return meshes

def settings(raw):
    """Normalize opt-in settings without needing an exported platform manifest."""
    if raw is None or raw is False:return None
    if raw is True:raw={}
    defaults={'platforms':True,'ground':False,'inset_m':.25,'grid_m':4.0,'track_half_width_m':2.0,'clearance_units':128.0}
    if not isinstance(raw,dict) or set(raw)-set(defaults):raise ValueError('Unknown navmesh setting')
    result={**defaults,**raw}
    if any(type(result[key])!=bool for key in ('platforms','ground')):raise ValueError('Navmesh platforms/ground must be true or false')
    for key in ('inset_m','grid_m','track_half_width_m','clearance_units'):
        value=result[key]
        if type(value) not in (int,float) or not math.isfinite(value) or value<0 or (key in ('grid_m','clearance_units') and value==0):
            raise ValueError('Navmesh '+key+' must be a finite '+('positive' if key in ('grid_m','clearance_units') else 'nonnegative')+' number')
    if not result['platforms'] and not result['ground']:raise ValueError('Enable platform or ground navmesh')
    return result


def surfaces(config,manifest,cell_id,center=(0,0,0),ground=None):
    """Integration hook: platform rectangles plus optional flat ground_layout() result, in CELL coordinates."""
    raw=settings(config.get('navmesh'))
    if raw is None:return []
    units=float(config.get('units_per_meter',70));inset=float(raw['inset_m']);clearance=float(raw['clearance_units']);result=[]
    if not _finite([units,inset,clearance]) or units<=0 or inset<0 or clearance<=0:raise ValueError('Invalid navmesh units/inset/clearance')
    if len(center)!=3 or not _finite(center):raise ValueError('Finite XYZ placement center required')
    platforms=manifest.get('platforms') or []
    if raw.get('platforms',True):
        for p in platforms:
            width=(float(p.get('width_m',3))-2*inset)*units;length=(float(p['length_m'])-2*inset)*units
            c=[float(p['center_units'][0])+center[0],float(p['center_units'][1])+center[1],float(p['top_units'])+center[2]]
            result.append(rectangle(c,width,length,float(p['yaw_rad']),cell_id,clearance))
    if raw.get('ground',False):
        if ground is None:raise ValueError('Ground navmesh requires ground floor enabled')
        from object_route import Route
        route=Route(config);path=[(p[0]*units+center[0],p[1]*units+center[1]) for p in route.points]
        if not path:path=[(route.radius*math.cos(i*math.tau/128)*units+center[0],route.radius*math.sin(i*math.tau/128)*units+center[1]) for i in range(129)]
        size=ground['size_units'];tiles=ground['tiles'];bounds=[min(p[0] for p in tiles)-size/2+center[0],min(p[1] for p in tiles)-size/2+center[1],max(p[0] for p in tiles)+size/2+center[0],max(p[1] for p in tiles)+size/2+center[1]]
        shifted=[{**p,'center_units':[p['center_units'][i]+center[i] for i in range(3)],'units':units,'width_units':float(p.get('width_m',3))*units} for p in platforms]
        result+=ground_meshes(bounds,ground['top_units']+center[2],cell_id,path,float(raw.get('track_half_width_m',2))*units,float(raw.get('grid_m',4))*units,clearance,shifted)
    if not result:raise ValueError('No walkable navmesh surfaces; build platforms or enable ground navmesh')
    return result

def records_for_meshes(meshes,ids,navi_template=None,tail=bytes(8)):
    """Return (temporary NAVM records, top-level NAVI override). Caller owns IDs/group placement.

    Preserve a supplied existing NAVI payload. With no template, emit the observed v15 empty precomputed-path structure.
    Independent islands deliberately have no external links. CK finalization remains required before publishing.
    """
    ids=list(ids)
    if len(ids)!=len(meshes) or len(set(ids))!=len(ids) or any(type(i)!=int or not 0<i<=0xffffffff or i==NAVI_ID for i in ids):raise ValueError('One unique NAVM FormID is required per mesh')
    navms=[];infos=[]
    for mesh,fid in zip(meshes,ids):
        validate(mesh);navms.append(Record(b'NAVM',fid,0,sub('NVNM',encode_nvnm(mesh))+sub('MNAM',b''),tail))
        vertices=mesh['vertices'];bounds=[min(v[i] for v in vertices) for i in range(3)]+[max(v[i] for v in vertices) for i in range(3)]
        info=dict(form_id=fid,flags=0x20,location=[sum(v[i] for v in vertices)/len(vertices) for i in range(3)],preferred=0,edge_links=[],preferred_links=[],door_links=[],
                  island=dict(bounds=bounds,triangles=[t['vertices'] for t in mesh['triangles']],vertices=vertices),parent=mesh['parent'],world=mesh.get('world',0),crc=PATHING_CELL_CRC)
        infos.append(sub('NVMI',encode_nvmi(info)))
    existing=[]
    if navi_template:
        if navi_template.signature!=b'NAVI' or navi_template.form_id!=NAVI_ID:raise ValueError('NAVI template must be override 00000FF1')
        for sig,value in navi_template.subs():
            if sig==b'NVER' and value!=struct.pack('<I',VERSION):raise ValueError('Unsupported NAVI template version')
            if sig==b'NVMI' and struct.unpack_from('<I',value)[0] in ids:raise ValueError('New NAVM ID collides with an existing NAVI entry')
            existing.append(sub(sig,value))
        # New NVMI entries precede NVPP; preserve every pre-existing opaque field verbatim.
        at=next((i for i,(sig,_) in enumerate(navi_template.subs()) if sig in (b'NVPP',b'NVSI')),len(existing));existing[at:at]=infos
        payload=b''.join(existing)
    else:payload=sub('NVER',struct.pack('<I',VERSION))+b''.join(infos)+sub('NVPP',bytes(8))
    return navms,Record(b'NAVI',NAVI_ID,0,payload,tail)

def stage(source_plugin,cell_editor_id,meshes,output,identifier='FAPNavmesh',game=None):
    """Stage a dependent interior-cell plugin and package; never install or launch CK automatically."""
    import asset_package
    from pipeline import game_directory
    game=Path(game or game_directory()).resolve();source=Path(source_plugin).resolve();output=Path(output).resolve()
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,47}',identifier):raise ValueError('Invalid navmesh identifier')
    if source.parent!=(game/'Data').resolve() or output.is_relative_to((game/'Data').resolve()):raise ValueError('Choose an installed source and stage outside Data')
    if output.exists():raise ValueError('Choose a new output directory; CK-edited candidates are not overwritten')
    rows=list(records(source,{b'TES4',b'CELL',b'NAVI'}));header=rows[0]
    if header.flags&(0x80|0x200):raise ValueError('Choose a regular nonlocalized source plugin')
    masters=[v.rstrip(b'\0').decode() for sig,v in header.subs() if sig==b'MAST']+[source.name]
    if not masters or masters[0].lower()!='fallout4.esm' or len(masters)>253:raise ValueError('Source must master Fallout4.esm first')
    cell=next((r for r in rows if r.signature==b'CELL' and r.editor_id==cell_editor_id),None)
    if cell is None or not dict(cell.subs()).get(b'DATA',b'\0')[0]&1:raise ValueError('Interior cell not found')
    if any(mesh['parent']!=cell.form_id or mesh.get('world',0) for mesh in meshes):raise ValueError('Every surface must belong to the selected interior cell')
    template=next((r for r in rows if r.signature==b'NAVI'),None)
    if template is None:template=next(records(game/'Data/Fallout4.esm',{b'NAVI'}),None)
    own=len(masters)<<24;navms,navi=records_for_meshes(meshes,[own|0x800+i for i in range(len(meshes))],template,cell.tail)
    label=struct.pack('<I',cell.form_id);children=group(label,6,group(label,9,b''.join(map(packed,navms))))
    cells=group(b'CELL',0,group(struct.pack('<I',(cell.form_id&0xffffff)%10),2,group(struct.pack('<I',(cell.form_id&0xffffff)//10%10),3,packed(cell)+children)))
    fields=sub('HEDR',struct.pack('<fII',1,len(navms)+2,0x800+len(navms)))+sub('CNAM',zstr('Fallout Animation Pipeline experimental navmesh'))
    for master in masters:fields+=sub('MAST',zstr(master))+sub('DATA',bytes(8))
    output.mkdir(parents=True);data=output/'Data';data.mkdir();plugin=data/(identifier+'.esp')
    write(plugin,packed(Record(b'TES4',0,0,fields,cell.tail))+cells+group(b'NAVI',0,packed(navi)))
    spec=output/'spec.json';write(spec,json.dumps({'data_root':'Data','files':[plugin.name],'external_dependencies':masters},indent=2).encode())
    package=asset_package.stage(spec,output/'package')
    report=dict(plugin=str(plugin),package=package['report'],meshes=len(meshes),triangles=sum(len(m['triangles']) for m in meshes),
                offline_validated=True,ck_finalized=False,pathfinding_verified=False,gameplay_verified=False,
                warnings=['Experimental NAVM/NAVI candidate: open, inspect and finalize in CK before game testing.',
                          'Independent platform/ground islands have no stairs or external links; automatic boarding across them is not provided.',
                          'Flat authoring does not perform collision clearance raycasts; verify headroom and obstacles in CK.'])
    write(output/'navmesh-report.json',(json.dumps(report,indent=2)+'\n').encode());return report

def cli(argv=None):
    p=argparse.ArgumentParser(description=__doc__);commands=p.add_subparsers(dest='command',required=True)
    d=commands.add_parser('decode');d.add_argument('plugin');d.add_argument('form_id',type=lambda v:int(v,0))
    s=commands.add_parser('stage');s.add_argument('project');s.add_argument('manifest');s.add_argument('source_plugin');s.add_argument('cell');s.add_argument('output');s.add_argument('--identifier',default='FAPNavmesh');s.add_argument('--center',nargs=3,type=float,default=[0,0,0])
    a=p.parse_args(argv)
    if a.command=='decode':
        record=next((r for r in records(a.plugin,{b'NAVM'}) if r.form_id==a.form_id),None)
        if record is None:raise ValueError('NAVM not found')
        return decode_nvnm(dict(record.subs())[b'NVNM'])
    config=json.loads(Path(a.project).read_text(encoding='utf-8-sig'));manifest=json.loads(Path(a.manifest).read_text(encoding='utf-8-sig'))
    from object_project import ground_layout
    from object_route import Route
    cell=next(r for r in records(a.source_plugin,{b'CELL'}) if r.editor_id==a.cell)
    meshes=surfaces(config,manifest,cell.form_id,a.center,ground_layout(config,Route(config),manifest))
    return stage(a.source_plugin,a.cell,meshes,a.output,a.identifier)
if __name__=='__main__':print(json.dumps(cli(),indent=2,default=lambda v:v.hex() if isinstance(v,bytes) else str(v)))
