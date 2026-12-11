"""Create vanilla-mastered heightmap LAND or mesh-only WRLD/CELL projects."""
from pathlib import Path,PureWindowsPath
import argparse,hashlib,json,math,re,struct,sys,time,uuid
ROOT=Path(__file__).resolve().parent;GAME=ROOT.parents[1];PIPELINE=ROOT.parent/'FalloutAnimationPipeline'
sys.path.insert(0,str(PIPELINE))
from game_test.plugin_records import Record,records,sub,packed,group,zstr,replace_subs
from installation import digest,write,transact,enabled_lists
from heightmap import load as load_heightmap,load_rgb,save_png16
TAIL=b'\0\0\0\0\x83\0\0\0'

def identifier(value):
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,39}',value):raise ValueError('Use a name beginning with a letter, with at most 40 letters/digits/underscores')
    return value

def encode_heights(heights):
    if len(heights)!=33 or any(len(row)!=33 for row in heights):raise ValueError('LAND requires 33 by 33 heights')
    values=[[round(float(h)/8) for h in row] for row in heights]
    deltas=[];previous=values[0][0]
    for y,row in enumerate(values):
        delta=row[0]-(values[y-1][0] if y else previous)
        deltas.append(delta);deltas.extend(b-a for a,b in zip(row,row[1:]))
    if any(not -128<=d<=127 for d in deltas):raise ValueError('Heightmap has steps exceeding native LAND delta range. Smooth it or use mesh terrain.')
    return struct.pack('<f',float(previous))+struct.pack('<1089b',*deltas)+b'\0\0\0'

def decode_heights(raw):
    if len(raw)!=1096:raise ValueError('Unexpected VHGT size')
    base,=struct.unpack_from('<f',raw);deltas=struct.unpack_from('<1089b',raw,4);result=[]
    for y in range(33):
        first=(result[y-1][0]/8 if y else base)+deltas[y*33];row=[first*8]
        for x in range(1,33):row.append(row[-1]+deltas[y*33+x]*8)
        result.append(row)
    return result

# ---------------------------------------------------------------------------
# LAND payload
# Heights arrive as a 35 x 35 window: the cell's 33 x 33 samples plus a one-sample
# ring from the neighbouring cells. Normals use centred differences everywhere,
# so two cells compute identical normals on their shared edge (no lighting seam).
# ---------------------------------------------------------------------------

QUADRANTS=((0,0),(16,0),(0,16),(16,16))  # bottom-left, bottom-right, top-left, top-right (sample offsets)
MAX_LAYERS_PER_QUADRANT=8                # Fallout4.esm itself uses up to 8 alpha layers per quadrant
MIN_OPACITY=1/255                        # opacities below this are left out of VTXT


def land_normals(window):
    """VNML bytes for the inner 33 x 33 samples of a quantized 35 x 35 height window."""
    normals=[]
    for y in range(1,34):
        for x in range(1,34):
            dx=(window[y][x+1]-window[y][x-1])/256  # two 128-unit steps
            dy=(window[y+1][x]-window[y-1][x])/256
            size=math.sqrt(dx*dx+dy*dy+1)
            normals.extend(round(v/size*127) for v in (-dx,-dy,1))
    return struct.pack('<3267b',*normals)


def land_layers(base_texture,layers):
    """BTXT for each quadrant, then ATXT/VTXT per used alpha layer.

    layers: [(texture form ID, 33 x 33 opacity grid 0..1)], drawn in list order over the base.
    Each quadrant covers 17 x 17 samples; VTXT position = row * 17 + column.
    """
    out=b''
    for quadrant,(ox,oy) in enumerate(QUADRANTS):
        out+=sub('BTXT',struct.pack('<IBBh',base_texture,quadrant,0,-1))
        used=[]
        for texture,grid in layers:
            cells=[(r*17+c,grid[oy+r][ox+c]) for r in range(17) for c in range(17) if grid[oy+r][ox+c]>=MIN_OPACITY]
            if cells:used.append((texture,cells))
        if len(used)>MAX_LAYERS_PER_QUADRANT:
            raise ValueError(f'Quadrant {quadrant} uses {len(used)} texture layers; the limit here is {MAX_LAYERS_PER_QUADRANT}')
        for layer,(texture,cells) in enumerate(used):
            out+=sub('ATXT',struct.pack('<IBBh',texture,quadrant,0,layer))
            out+=sub('VTXT',b''.join(struct.pack('<HHf',position,0,min(1.0,opacity)) for position,opacity in cells))
    return out


def land_payload(window,texture=0x21336,layers=(),colors=None):
    """LAND subrecords from a 35 x 35 height window (game units), optional layers and 33 x 33 RGB colors."""
    if len(window)!=35 or any(len(row)!=35 for row in window):raise ValueError('LAND needs a 35 by 35 height window')
    heightdata=encode_heights([row[1:34] for row in window[1:34]])
    # Same 8-unit quantization VHGT stores; the ring is quantized the way the neighbour stores it.
    quantized=[[round(float(h)/8)*8 for h in row] for row in window]
    color_bytes=b'\xff'*3267 if colors is None else bytes(max(0,min(255,round(c))) for row in colors for rgb in row for c in rgb)
    return (sub('DATA',struct.pack('<I',0x17))+sub('VNML',land_normals(quantized))+sub('VHGT',heightdata)+
            sub('VCLR',color_bytes)+land_layers(texture,layers))


def landscape_textures(setup,base_dir,inputs):
    """Load texture layer masks and the optional vertex color image named in the landscape setup.

    "textures": {"base": "0x21336", "layers": [{"texture": "0x...", "mask": "grass.png"}, ...]}
    "vertex_colors": "colors.png"
    Masks are grayscale; white is full opacity. All images cover the same area as the heightmap.
    """
    textures=setup.get('textures',{})
    base=int(str(textures.get('base',setup.get('texture_form_id',0x21336))),0)
    layers=[]
    for entry in textures.get('layers',[]):
        path=(base_dir/entry['mask']).resolve();inputs[str(path)]=digest(path)
        layers.append((int(str(entry['texture']),0),load_heightmap(path)))
    colors=None
    if setup.get('vertex_colors'):
        path=(base_dir/setup['vertex_colors']).resolve();inputs[str(path)]=digest(path)
        colors=load_rgb(path)
    check_landscape_textures([base]+[t for t,_ in layers])
    return base,layers,colors


def ltex_form_ids(master):
    """Form IDs in the top-level LTEX group of a plugin, read from record headers only."""
    raw=Path(master).read_bytes();cursor=struct.unpack_from('<I',raw,4)[0]+24  # skip TES4
    while cursor<len(raw):
        size,=struct.unpack_from('<I',raw,cursor+4)
        if raw[cursor+8:cursor+12]==b'LTEX':
            ids=set();inner=cursor+24
            while inner<cursor+size:
                length,flags,form=struct.unpack_from('<III',raw,inner+4);ids.add(form);inner+=24+length
            return ids
        cursor+=size
    return set()


def check_landscape_textures(form_ids):
    """Every texture must be an LTEX record in Fallout4.esm (the only master of generated worlds)."""
    known=ltex_form_ids(GAME/'Data/Fallout4.esm')
    missing=[f'{f:08X}' for f in form_ids if f not in known]
    if missing:raise ValueError('Not landscape textures (LTEX) in Fallout4.esm: '+', '.join(missing))


def _rec(sig,form,fields,flags=0):return Record(sig.encode(),form,flags,b''.join(sub(k,v) for k,v in fields),TAIL)

def validate_world_cells(parsed):
    """Validate the distinction between a world's persistent cell and its grid."""
    parsed=list(parsed);worlds=[r for r in parsed if r.signature==b'WRLD']
    for world in worlds:
        scope=(struct.pack('<I',world.form_id).hex(),1)
        cells=[r for r in parsed if r.signature==b'CELL' and scope in r.groups]
        persistent=[r for r in cells if r.groups[-1]==scope]
        if len(persistent)!=1 or not persistent[0].flags&0x400:
            raise ValueError('Worldspace '+world.editor_id+' needs exactly one world-level CELL with the Persistent record flag (0x400)')
        coordinates=set()
        for cell in cells:
            if cell is persistent[0]:continue
            if cell.flags&0x400:raise ValueError('Grid cell incorrectly marked Persistent')
            raw=dict(cell.subs()).get(b'XCLC',b'')
            if len(raw)!=12:raise ValueError('Exterior grid cell needs native XCLC coordinates')
            xy=struct.unpack('<ii',raw[:8])
            if xy in coordinates:raise ValueError('Duplicate exterior cell coordinates')
            coordinates.add(xy)
    return len(worlds)

def _template_world():
    for record in records(GAME/'Data/Fallout4.esm',{b'WRLD'}):
        if record.form_id==0x3c:return record
    raise ValueError('Vanilla worldspace template not found')

def checked_manifest(path):
    path=Path(path).resolve();data=json.loads(path.read_text());name=identifier(data['id']);base=path.parent
    if not data.get('sections'):raise ValueError('Build terrain sections first')
    for relative,info in data['files'].items():
        rel=PureWindowsPath(relative)
        if rel.is_absolute() or rel.drive or '..' in rel.parts:raise ValueError('Unsafe terrain asset destination')
        if not str(rel).lower().startswith(('meshes\\ckworldtools\\'+name+'\\').lower()):raise ValueError('Terrain model is outside its owned mesh folder')
        source=Path(info['source']).resolve()
        if not source.is_relative_to(base) or digest(source)!=info['sha256']:raise ValueError('Terrain asset changed or escaped its build folder')
    for section in data['sections']:
        if not section.get('collision_validated') or section['model'] not in data['files']:raise ValueError('Terrain section has no validated static collision')
    return data

def create(project_path,manifest_path=None):
    project_path=Path(project_path).resolve();project_bytes=project_path.read_bytes();project_digest=hashlib.sha256(project_bytes).hexdigest();config=json.loads(project_bytes);name=identifier(config['id']);mode=config.get('terrain_mode','mesh')
    if mode not in ('mesh','heightmap'):raise ValueError('Choose mesh or heightmap terrain')
    output=ROOT/'projects'/name/'staging'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]);output.mkdir(parents=True)
    cursor=0x01000800;inputs={}
    def new():
        nonlocal cursor
        value=cursor;cursor+=1;return value
    world_id=new();persistent_id=new();statics=[];cells={};assets={};height_sampler=None
    units=float(config.get('units_per_meter',70))
    if not math.isfinite(units) or units<=0:raise ValueError('Units per meter must be positive')
    def cell(x,y):
        key=(x,y)
        if key not in cells:cells[key]={'id':new(),'temporary':[],'persistent':[]}
        return cells[key]
    if mode=='heightmap':
        setup=config.get('landscape',{});nx,ny=map(int,setup.get('cells',[2,2]));sx,sy=map(int,setup.get('start_cell',[0,0]))
        if not 1<=nx<=16 or not 1<=ny<=16:raise ValueError('Build 1..16 cells on each axis')
        lo,hi=map(float,setup.get('height_range_m',[0,40]))
        if not math.isfinite(lo+hi) or hi<lo:raise ValueError('Invalid height range')
        heightfile=setup.get('heightmap')
        image=load_heightmap((project_path.parent/heightfile).resolve(),setup.get('width'),setup.get('height')) if heightfile else None
        if heightfile:inputs[str((project_path.parent/heightfile).resolve())]=digest((project_path.parent/heightfile).resolve())
        def height_sampler(x,y):return (lo+(hi-lo)*(image.sample((x-sx*4096)/(nx*4096),(y-sy*4096)/(ny*4096)) if image else 0))*units
        base_texture,texture_layers,color_image=landscape_textures(setup,project_path.parent,inputs)
        def uv(x,y):return (x-sx*4096)/(nx*4096),(y-sy*4096)/(ny*4096)
        for y in range(sy,sy+ny):
            for x in range(sx,sx+nx):
                # 35 x 35 window: one sample beyond each edge, from the same continuous sampler.
                window=[[height_sampler(x*4096+i*128,y*4096+j*128) for i in range(-1,34)] for j in range(-1,34)]
                points=[[uv(x*4096+i*128,y*4096+j*128) for i in range(33)] for j in range(33)]
                layers=[(texture,[[mask.sample(*p) for p in row] for row in points]) for texture,mask in texture_layers]
                colors=[[color_image.sample(*p) for p in row] for row in points] if color_image else None
                cell(x,y)['temporary'].append(Record(b'LAND',new(),0,land_payload(window,base_texture,layers,colors),TAIL))
    else:
        if not manifest_path:raise ValueError('Build a mesh terrain before staging its worldspace')
        terrain=checked_manifest(manifest_path)
        inputs.update(terrain.get('source_files',{}))
        if terrain['id']!=name:raise ValueError('Mesh terrain and worldspace names differ')
        if float(terrain['units_per_meter'])!=units:raise ValueError('Mesh terrain and project units differ. Rebuild the geometry.')
        assets=terrain['files'];origin=list(map(float,config.get('origin_game_units',[0,0,0])))
        if len(origin)!=3 or not all(math.isfinite(v) for v in origin):raise ValueError('Mesh origin needs three finite game-unit coordinates')
        for index,section in enumerate(terrain['sections']):
            static_id=new();bounds=section['bounds'];minimum=[math.floor(v) for v in bounds['min']];maximum=[math.ceil(v) for v in bounds['max']]
            if any(v< -32768 or v>32767 for v in minimum+maximum):raise ValueError('Section bounds exceed native object bounds; use smaller sections')
            model=PureWindowsPath(section['model']);model=str(PureWindowsPath(*model.parts[1:]))
            statics.append(_rec('STAT',static_id,[('EDID',zstr(name+'S'+str(index))),('OBND',struct.pack('<6h',*(minimum+maximum))),('MODL',zstr(model)),('DNAM',struct.pack('<4f',90,0,1,1))]))
            position=[v+o for v,o in zip(section['position'],origin)];x,y=math.floor(position[0]/4096),math.floor(position[1]/4096)
            reference=_rec('REFR',new(),[('EDID',zstr(name+'Section'+str(index))),('NAME',struct.pack('<I',static_id)),('DATA',struct.pack('<6f',*position,0,0,0))])
            cell(x,y)['temporary'].append(reference)
    if not cells:cell(0,0)
    xs=[p[0] for p in cells];ys=[p[1] for p in cells];minx,maxx,miny,maxy=min(xs),max(xs),min(ys),max(ys)
    if any(not -32760<v<32760 for v in (minx,maxx,miny,maxy)):raise ValueError('Worldspace coordinates exceed native cell ranges')
    allowed={b'CNAM',b'NAM2',b'NAM3',b'ONAM',b'NAMA',b'ZNAM',b'XWEM'}
    fields=[(s,d) for s,d in _template_world().subs() if s in allowed]
    fields=[('EDID',zstr(name)),('FULL',zstr(config.get('name',name)))]+fields
    fields.extend([('NAM4',struct.pack('<f',-2048)),('DNAM',struct.pack('<ff',-2048,-2048)),('DATA',bytes([0x99 if mode=='mesh' else 0x89])),
        ('MNAM',struct.pack('<IIhhhh',1024,1024,minx,maxy,maxx,miny)),('NAM0',struct.pack('<ff',minx*4096,miny*4096)),('NAM9',struct.pack('<ff',(maxx+1)*4096,(maxy+1)*4096))])
    world=_rec('WRLD',world_id,fields);persistent=_rec('CELL',persistent_id,[('EDID',zstr(name+'Persistent')),('DATA',b'\x02\0'),('XCLC',struct.pack('<iii',0,0,0)),('XCLW',struct.pack('<f',-2048))],flags=0x400)
    blocks={};forms=[world,persistent]+statics
    for (x,y),entry in sorted(cells.items()):
        record=_rec('CELL',entry['id'],[('EDID',zstr(name+'Cell_'+str(x).replace('-','m')+'_'+str(y).replace('-','m'))),('DATA',b'\0\0'),('XCLC',struct.pack('<iii',x,y,0)),('XCLW',struct.pack('<f',-2048))])
        forms.append(record);forms.extend(entry['temporary']);forms.extend(entry['persistent'])
        children=group(struct.pack('<I',entry['id']),6,group(struct.pack('<I',entry['id']),9,b''.join(map(packed,entry['temporary']))))
        blocks.setdefault((y//32,x//32),{}).setdefault((y//8,x//8),[]).append(packed(record)+children)
    world_children=packed(persistent)
    for block,subblocks in sorted(blocks.items()):world_children+=group(struct.pack('<hh',*block),4,b''.join(group(struct.pack('<hh',*key),5,b''.join(values)) for key,values in sorted(subblocks.items())))
    header=_rec('TES4',0,[('HEDR',struct.pack('<fII',1.0,len(forms),cursor&0xffffff)),('CNAM',zstr('CK World Tools')),('SNAM',zstr('Terrain mode: '+mode)),('MAST',zstr('Fallout4.esm')),('DATA',b'\0'*8)])
    plugin=output/(name+'.esp');raw=packed(header)
    if statics:raw+=group(b'STAT',0,b''.join(map(packed,statics)))
    palette=config.get('placement','worldspace')=='palette'
    if palette:
        if mode!='mesh':raise ValueError('Palette output requires mesh terrain')
        forms=statics
        header=_rec('TES4',0,[('HEDR',struct.pack('<fII',1.0,len(forms),cursor&0xffffff)),('CNAM',zstr('CK World Tools')),('MAST',zstr('Fallout4.esm')),('DATA',b'\0'*8)])
        raw=packed(header)+group(b'STAT',0,b''.join(map(packed,statics)))
    else:raw+=group(b'WRLD',0,packed(world)+group(struct.pack('<I',world_id),1,world_children))
    write(plugin,raw)
    parsed=list(records(plugin));assert len(parsed)==len(forms)+1
    for record in parsed:record.subs()
    validated_worlds=validate_world_cells(parsed)
    if digest(project_path)!=project_digest:raise ValueError('Project changed during staging; build again')
    report={'id':name,'terrain_mode':mode,'project':str(project_path),'project_sha256':project_digest,'plugin':str(plugin),'plugin_sha256':digest(plugin),'files':assets,'world_form_id':f'{world_id:08X}','cells':len(cells),'records':len(forms),'command':'cow '+name+' '+str((minx+maxx)//2)+' '+str((miny+maxy)//2),'gameplay_verified':False,'navmesh_generated':False}
    report['placement']='palette' if palette else 'worldspace'
    report['persistent_cells_validated']=validated_worlds
    report['inputs']=inputs
    if mode=='mesh' and not palette:report['command']='cow '+name+' '+str(math.floor(origin[0]/4096))+' '+str(math.floor(origin[1]/4096))
    if palette:
        report['command']='Place the STAT sections in the selected existing worldspace using placements.json'
        placements=[{'editor_id':name+'S'+str(i),'position_game_units':[v+o for v,o in zip(s['position'],origin)],'rotation_degrees':[0,0,0],'scale':1} for i,s in enumerate(terrain['sections'])]
        write(output/'placements.json',json.dumps(placements,indent=2).encode());report['placements']=str(output/'placements.json')
    if mode=='heightmap':report['native_land_records']=sum(r.signature==b'LAND' for r in forms)
    report['plan']=str(output/'plan.json');write(output/'plan.json',json.dumps(report,indent=2).encode());write(ROOT/'projects'/name/'latest-stage.json',json.dumps(report,indent=2).encode());return report

def publish(plan_path):
    from test_session import running_games
    if running_games():raise RuntimeError('Close Fallout 4 before publishing terrain')
    import subprocess
    editor=subprocess.run(['tasklist','/FI','IMAGENAME eq CreationKit.exe','/NH'],capture_output=True,text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if 'creationkit.exe' in editor.stdout.lower():raise RuntimeError('Close Creation Kit before publishing; reopen it afterwards to load the new plugin')
    plan=json.loads(Path(plan_path).read_text());name=identifier(plan['id'])
    if digest(plan['project'])!=plan['project_sha256'] or digest(plan['plugin'])!=plan['plugin_sha256']:raise ValueError('Project/plugin changed; stage it again')
    validate_world_cells(records(plan['plugin']))
    for path,expected in plan.get('inputs',{}).items():
        if not Path(path).is_file() or digest(path)!=expected:raise ValueError('A terrain source changed. Build & stage again: '+path)
    changes={GAME/'Data'/Path(plan['plugin']).name:Path(plan['plugin']).read_bytes()};registry=ROOT/'projects'/name/'installed.json';owned=json.loads(registry.read_text()).get('files',{}) if registry.exists() else {}
    for relative,info in plan['files'].items():
        if digest(info['source'])!=info['sha256']:raise ValueError('Staged terrain model changed')
        rel=PureWindowsPath(relative)
        if rel.is_absolute() or rel.drive or '..' in rel.parts or not str(rel).lower().startswith(('meshes\\ckworldtools\\'+name+'\\').lower()):raise ValueError('Unsafe asset destination')
        changes[GAME/'Data'/Path(*rel.parts)]=Path(info['source']).read_bytes()
    for path,raw in changes.items():
        if path.exists() and digest(path) not in (owned.get(str(path)),hashlib.sha256(raw).hexdigest()):raise ValueError('Refusing to replace an unowned or edited file: '+str(path))
    files={str(p):hashlib.sha256(raw).hexdigest() for p,raw in changes.items()};changes.update(enabled_lists(Path.home()/'AppData/Local/Fallout4',Path(plan['plugin']).name))
    changes[registry]=json.dumps({'plan':str(Path(plan_path).resolve()),'files':files},indent=2).encode()
    result=transact(changes,history=ROOT/'install-history',label='Publish terrain '+name);return {'receipt':result['receipt'],'command':plan['command'],'gameplay_verified':False}

def export_landscape(source,world_name,center,bounds_m,output,resolution=129):
    """Capture existing vanilla/mastered LAND for a mesh boundary blend target."""
    source=Path(source).resolve();all_records=list(records(source,{b'TES4',b'WRLD',b'CELL',b'LAND'}));world=next((r for r in all_records if r.signature==b'WRLD' and r.editor_id==world_name),None)
    if not world:raise ValueError('Worldspace is not defined in that plugin/master')
    world_label=struct.pack('<I',world.form_id).hex();cells={};lands={}
    for r in all_records:
        if not any(label==world_label and kind==1 for label,kind in r.groups):continue
        if r.signature==b'CELL' and not r.flags&0x400 and any(kind==4 for label,kind in r.groups) and b'XCLC' in dict(r.subs()):cells[r.form_id]=struct.unpack('<ii',dict(r.subs())[b'XCLC'][:8])
        if r.signature==b'LAND':
            parent=next((int.from_bytes(bytes.fromhex(label),'little') for label,kind in reversed(r.groups) if kind==6),None)
            if parent in cells:lands[cells[parent]]=decode_heights(dict(r.subs())[b'VHGT'])
    width,depth=map(float,bounds_m);cx,cy=map(float,center);samples=[]
    if not 2<=resolution<=513 or not all(math.isfinite(v) for v in (width,depth,cx,cy)) or width<=0 or depth<=0:raise ValueError('Invalid capture dimensions')
    for j in range(resolution):
        for i in range(resolution):
            x=cx-width/2+width*i/(resolution-1);y=cy-depth/2+depth*j/(resolution-1);cell=(math.floor(x/4096),math.floor(y/4096));grid=lands.get(cell)
            if grid is None:raise ValueError('Landscape capture includes a missing LAND cell: '+str(cell))
            a=(x-cell[0]*4096)/128;b=(y-cell[1]*4096)/128;u=min(31,int(a));v=min(31,int(b));a-=u;b-=v
            samples.append((1-b)*((1-a)*grid[v][u]+a*grid[v][u+1])+b*((1-a)*grid[v+1][u]+a*grid[v+1][u+1]))
    low,high=min(samples),max(samples);span=max(1,high-low);save_png16(output,resolution,resolution,((v-low)/span for v in samples))
    report={'source':str(source),'source_sha256':digest(source),'world':world_name,'center_game_units':[cx,cy],'size_game_units':[width,depth],'height_range_game_units':[low,low+span],'image':str(Path(output).resolve()),'row_origin':'lower_left'}
    write(Path(output).with_suffix('.json'),json.dumps(report,indent=2).encode());return report

if __name__=='__main__':
    parser=argparse.ArgumentParser();commands=parser.add_subparsers(dest='command',required=True);stage=commands.add_parser('stage');stage.add_argument('project',type=Path);stage.add_argument('--manifest',type=Path);install=commands.add_parser('publish');install.add_argument('plan',type=Path);args=parser.parse_args()
    print(json.dumps(create(args.project,args.manifest) if args.command=='stage' else publish(args.plan),indent=2))
