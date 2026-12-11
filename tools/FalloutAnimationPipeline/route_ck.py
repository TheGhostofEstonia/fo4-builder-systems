"""File-based CK route-point roundtrip. Never modifies the source plugin or publishes automatically."""
import copy,hashlib,json,math,struct
from pathlib import Path
import route_plan
from installation import write,digest
from game_test.plugin_records import records,Record,sub,zstr,packed,group

def geometry_key(plan):
    return hashlib.sha256(json.dumps([plan['points'],plan['closed'],plan.get('corner_radius_m'),plan['placement']],sort_keys=True,allow_nan=False).encode()).hexdigest()

def export(plan,path,game=None):
    import object_project
    game=Path(game or object_project.GAME);path=Path(path).resolve();p=plan['placement']
    if path.is_relative_to((game/'Data').resolve()):raise ValueError('Stage route markers outside Data; install a reviewed copy using the package tool')
    if path.suffix.lower()!='.esp' or path.exists() or path.with_suffix('.routepoints.json').exists():raise ValueError('Choose a new .esp path; existing CK edits will not be overwritten')
    if not route_plan.IDENTIFIER.fullmatch(p['identifier']):raise ValueError('Invalid route identifier')
    if not route_plan.PLUGIN.fullmatch(p['source_plugin']):raise ValueError('Invalid source plugin')
    rr=list(records(game/'Data'/p['source_plugin'],{b'TES4',b'CELL'}));h=rr[0]
    if h.flags&(0x80|0x200):raise ValueError('Choose a regular, nonlocalized source plugin')
    cell=next((r for r in rr if r.signature==b'CELL' and r.editor_id==p['cell']),None)
    if not cell or not dict(cell.subs()).get(b'DATA',b'\0')[0]&1:raise ValueError('Choose an interior cell in the source plugin')
    masters=[v.rstrip(b'\0').decode() for k,v in h.subs() if k==b'MAST']+[p['source_plugin']]
    if len(masters)>253:raise ValueError('Too many masters')
    fo4=next((i for i,v in enumerate(masters) if v.lower()=='fallout4.esm'),None)
    if fo4 is None:raise ValueError('Source must master Fallout4.esm')
    route_plan._geometry(plan)  # rejects invalid/degenerate geometry before any write
    if len(plan['points'])>2048:raise ValueError('At most 2048 control points')
    center=p['center']
    if len(center)!=3 or not all(route_plan._num(v) for v in center):raise ValueError('Finite XYZ placement center required')
    own=len(masters)<<24;refs=[];names=[]
    for i,point in enumerate(plan['points']):
        name=f"FAPRoute_{p['identifier']}_Point{i:04d}";names.append(name)
        pos=[float(c)+float(v)*route_plan.UNITS for c,v in zip(center,point)]
        fields=sub('EDID',zstr(name))+sub('NAME',struct.pack('<I',fo4<<24|0x34))+sub('DATA',struct.pack('<6f',*pos,0,0,0))
        refs.append(packed(Record(b'REFR',own|0x800+i,0,fields,cell.tail)))
    label=struct.pack('<I',cell.form_id)
    children=group(label,6,group(label,9,b''.join(refs)))
    cells=group(b'CELL',0,group(struct.pack('<I',(cell.form_id&0xffffff)%10),2,group(struct.pack('<I',(cell.form_id&0xffffff)//10%10),3,packed(cell)+children)))
    fields=sub('HEDR',struct.pack('<fII',1,len(refs)+1,0x800+len(refs)))+sub('CNAM',zstr('Fallout Animation Pipeline route markers'))
    for m in masters:fields+=sub('MAST',zstr(m))+sub('DATA',b'\0'*8)
    meta={'version':1,'geometry_key':geometry_key(plan),'center':center,'units':route_plan.UNITS,'names':names,'cell':p['cell'],'source_plugin':p['source_plugin'],
        'cell_local_id':cell.form_id&0xffffff,'source_sha256':digest(game/'Data'/p['source_plugin'])}
    # No replacement of an existing hand-edited ESP, even if another process races the initial check.
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('xb') as f:f.write(packed(Record(b'TES4',0,0,fields,cell.tail))+cells)
    write(path.with_suffix('.routepoints.json'),(json.dumps(meta,indent=2)+'\n').encode())
    import asset_package,shutil
    work=path.parent/(path.stem+'-package');data_root=work/'Data';data_root.mkdir(parents=True,exist_ok=True)
    shutil.copy2(path,data_root/path.name)
    spec=work/'spec.json';write(spec,json.dumps({'data_root':'Data','files':[path.name],'external_dependencies':masters},indent=2).encode())
    package=asset_package.stage(spec,work/'build')
    return {'plugin':str(path),'metadata':str(path.with_suffix('.routepoints.json')),'package':package['report'],'points':len(refs)}

def read(plan,plugin,metadata):
    meta=json.loads(Path(metadata).read_text(encoding='utf-8'))
    if meta.get('version')!=1 or geometry_key(plan)!=meta['geometry_key']:raise ValueError('Plan geometry/placement changed after export; export new points before importing')
    p=plan['placement'];names=[f"FAPRoute_{p['identifier']}_Point{i:04d}" for i in range(len(plan['points']))]
    if (meta.get('names')!=names or meta.get('center')!=p['center'] or meta.get('units')!=route_plan.UNITS or
        meta.get('source_plugin')!=p['source_plugin'] or meta.get('cell')!=p['cell'] or type(meta.get('cell_local_id'))!=int or not 0<meta['cell_local_id']<=0xffffff):
        raise ValueError('Invalid route-point metadata')
    rows=list(records(plugin));masters=[v.rstrip(b'\0').decode().lower() for k,v in rows[0].subs() if k==b'MAST']
    if meta['source_plugin'].lower() not in masters:raise ValueError('Returned plugin is missing the source master')
    parent=masters.index(meta['source_plugin'].lower())<<24|meta['cell_local_id'];expected=set(meta['names']);found={}
    for r in rows:
        if r.editor_id not in expected:continue
        if r.editor_id in found or r.signature!=b'REFR' or r.flags&(0x20|0x800):raise ValueError('Duplicate, deleted or disabled route marker: '+r.editor_id)
        if not any(kind==6 and int.from_bytes(bytes.fromhex(label),'little')==parent for label,kind in r.groups):raise ValueError('Route point moved to another cell')
        fields=dict(r.subs())
        fo4=masters.index('fallout4.esm') if 'fallout4.esm' in masters else -1
        if fo4<0 or fields.get(b'NAME')!=struct.pack('<I',fo4<<24|0x34):raise ValueError('Route point base is no longer XMarkerHeading')
        raw=fields.get(b'DATA',b'')
        if len(raw)!=24:raise ValueError('Invalid route marker transform')
        xyz=struct.unpack('<6f',raw)[:3]
        if not all(math.isfinite(v) for v in xyz):raise ValueError('Non-finite route marker position')
        found[r.editor_id]=[(v-c)/meta['units'] for v,c in zip(xyz,meta['center'])]
    if set(found)!=expected:raise ValueError('Missing route markers; restore them in CK or export new points')
    out=copy.deepcopy(plan);out['points']=[found[n] for n in meta['names']];route_plan._geometry(out)
    return route_plan.rescale_marks(plan,out)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='command',required=True)
    e=s.add_parser('export');e.add_argument('plan');e.add_argument('plugin')
    i=s.add_parser('read');i.add_argument('plan');i.add_argument('plugin');i.add_argument('metadata');i.add_argument('output')
    a=p.parse_args();plan=route_plan.load(a.plan)
    if a.command=='export':print(json.dumps(export(plan,a.plugin),indent=2))
    else:
        output=Path(a.output)
        if output.exists():p.error('Choose a new output plan; source plans are not overwritten')
        route_plan.save(read(plan,a.plugin,a.metadata),output);print(output)
