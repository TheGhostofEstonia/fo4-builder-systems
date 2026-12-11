"""Typed donor-compatible creature records and appearance staging outside live Data."""
from pathlib import Path,PureWindowsPath
from dataclasses import asdict
from functools import lru_cache
import hashlib,importlib,json,math,re,struct,sys,tempfile
from installation import digest,write
from game_test.plugin_records import Record,records,sub,packed,group,zstr,replace_subs
from pipeline import game_directory,nifly_directory
from creature_record_data import needed_signatures,normalize_settings,apply_settings,describe_settings,parse_form,replace_group

SCHEMA=Path(__file__).parent/'research/creature-resources/wbDefinitionsFO4.pas'
_KINDS=frozenset((b'RACE',b'NPC_',b'ARMO',b'ARMA',b'AACT',b'MOVT'))|needed_signatures

@lru_cache(maxsize=2)
def _record_snapshot(path,size,mtime):
    return {r.form_id:r for r in records(path,_KINDS)}

def _lookup():
    path=game_directory()/'Data/Fallout4.esm';stamp=path.stat()
    return _record_snapshot(str(path),stamp.st_size,stamp.st_mtime_ns)

def _one(record,sig,required=False):
    values=[v for k,v in record.subs() if k==sig]
    if len(values)>1 or required and len(values)!=1:raise ValueError('Ambiguous/missing '+record.signature.decode()+' '+sig.decode()+' field')
    return values[0] if values else None

def _fid(raw):
    if raw is None:return 0
    if len(raw)!=4:raise ValueError('Expected a four-byte FormID')
    return struct.unpack('<I',raw)[0]

def _typed(lookup,fid,kind):
    fid=parse_form(fid);item=lookup.get(fid)
    if item is None or item.signature!=kind:raise ValueError(f'{fid:08X} must identify a vanilla {kind.decode()} record')
    return item

def _text(raw):
    if not raw or not raw.endswith(b'\0') or b'\0' in raw[:-1]:raise ValueError('Expected a terminated asset path')
    return raw[:-1].decode('utf-8')

def _relative(value):
    p=PureWindowsPath(value)
    if p.drive or p.root or '..' in p.parts or ':' in value or not p.parts:raise ValueError('Unsafe creature asset path')
    return Path(*p.parts)

def _donor(race_id,npc_id):
    lookup=_lookup();race=_typed(lookup,race_id,b'RACE');npc=_typed(lookup,npc_id,b'NPC_')
    if _fid(_one(npc,b'TPLT')) or any(_one(npc,b'TPTA') or b''):raise ValueError('Choose an untemplated donor NPC; actor-template inheritance is unsupported')
    acbs=_one(npc,b'ACBS',True)
    if len(acbs)!=20 or struct.unpack_from('<H',acbs,14)[0]:raise ValueError('Choose a donor with the verified untemplated 20-byte ACBS layout')
    if _fid(_one(npc,b'RNAM',True))!=race.form_id:raise ValueError('Donor NPC uses a different Race')
    skeletons=[_text(v) for k,v in race.subs() if k==b'ANAM' and v.lower().endswith(b'.nif\0')]
    folders={PureWindowsPath(v).parts[1].lower() for v in skeletons if len(PureWindowsPath(v).parts)>2 and PureWindowsPath(v).parts[0].lower()=='actors'}
    if len(folders)!=1:raise ValueError('Race does not expose one unambiguous donor actor folder')
    projects=[];body=False
    for sig,data in race.subs():
        if sig==b'NAM3':body=True
        elif sig==b'NAM4':body=False
        elif body and sig==b'MODL':projects.append(_text(data))
    if not projects or len(projects)>2 or any(not p.lower().endswith('.hkx') for p in projects):raise ValueError('Unsupported donor behavior-project slots')
    skin_id=_fid(_one(npc,b'WNAM')) or _fid(_one(race,b'WNAM'))
    armor=_typed(lookup,skin_id,b'ARMO') if skin_id else None
    addons=[_typed(lookup,_fid(v),b'ARMA') for k,v in armor.subs() if k==b'MODL'] if armor else []
    return lookup,race,npc,armor,addons,folders.pop(),skeletons,projects

def inspect_donor(race_id,npc_id):
    """Read vanilla identities, typed attachments and asset slots for authoring UI."""
    _,race,npc,armor,addons,folder,skeletons,projects=_donor(race_id,npc_id)
    settings=describe_settings(race,npc);source=[race,npc]+([armor] if armor else [])+addons
    info={'race':{'form_id':f'{race.form_id:08X}','editor_id':race.editor_id},'npc':{'form_id':f'{npc.form_id:08X}','editor_id':npc.editor_id},
        'skin':{'form_id':f'{armor.form_id:08X}','editor_id':armor.editor_id} if armor else None,
        'armor_addons':[{'form_id':f'{a.form_id:08X}','editor_id':a.editor_id,'models':{k.decode():_text(v) for k,v in a.subs() if k in (b'MOD2',b'MOD3',b'MOD4',b'MOD5')}} for a in addons],
        'donor':folder,'skeleton_paths':skeletons,'behavior_projects':projects,'settings':settings,
        'source_records':[{'signature':r.signature.decode(),'form_id':f'{r.form_id:08X}','editor_id':r.editor_id,'payload_sha256':hashlib.sha256(r.payload).hexdigest()} for r in source],
        'ai_layout_supported':len(_one(npc,b'AIDT') or b'')==24,'appearance_supported':bool(armor and len(addons)==1),'gameplay_verified':False}
    info['attachments']=[{'field':k,'status':'donor-retained' if v not in (None,[],{}) else 'missing','value':v,'runtime_verified':False} for k,v in settings.items()]
    return info

def validate_settings(settings,donor_info=None):
    values=normalize_settings(settings,_lookup())
    if values.get('ai') and donor_info is not None and not donor_info.get('ai_layout_supported'):raise ValueError('Donor AI schema is unsupported')
    return values

@lru_cache(maxsize=4)
def _archive_index(path,size,mtime):
    from ba2_assets import index
    return index(path)

def _asset(name):
    key='meshes/'+str(name).replace('\\','/').lower().removeprefix('meshes/')
    for archive in ('Fallout4 - Animations.ba2','Fallout4 - Meshes.ba2'):
        path=game_directory()/'Data'/archive;stamp=path.stat();entry=_archive_index(str(path),stamp.st_size,stamp.st_mtime_ns).get(key)
        if entry:
            if not 0<entry['size']<=128*1024*1024:raise ValueError('Unsupported donor asset size')
            from ba2_assets import read_asset
            raw=read_asset(path,entry['name'])
            if len(raw)!=entry['size']:raise ValueError('Donor archive asset is truncated')
            return raw
    raise ValueError('Missing archived vanilla donor asset: '+name)

def _verify_clone(actor,donor,manifest,*,physics=None,native_rig_receipt=None):
    """Verify every donor file and every explicitly converted replacement clip."""
    from validate_hkx import load_reader,validate
    from profiles_manager import validate_profile
    prefix='meshes/actors/'+donor+'/'
    source_files={}
    for archive in ('Fallout4 - Animations.ba2','Fallout4 - Meshes.ba2'):
        p=game_directory()/'Data'/archive;s=p.stat()
        for name in _archive_index(str(p),s.st_size,s.st_mtime_ns):
            if name.startswith(prefix):source_files.setdefault(name[len(prefix):],name)
    converted={}
    for row in manifest.get('results',[]):
        if row.get('status')!='converted':raise ValueError('Manifest has unsupported/failed conversion status')
        clip='animations/'+_relative(row['clip']).as_posix().lower()
        if clip not in source_files or not clip.endswith('.hkx') or clip in converted:raise ValueError('Converted clip is duplicated or outside verified donor slots')
        converted[clip]=row
    reader=load_reader();raw=_asset(f'Actors/{donor}/CharacterAssets/Skeleton.hkx')
    with tempfile.TemporaryDirectory(prefix='fap-creature-donor-') as temporary:
        source=Path(temporary)/'skeleton.hkx';source.write_bytes(raw);skeleton=reader.load_fo4_skeleton(str(source))
    if skeleton is None:raise ValueError('Archived donor skeleton is unreadable')
    skeleton=asdict(skeleton)
    profile=skeleton
    if manifest.get('profile'):
        profile=validate_profile(json.loads(Path(manifest['profile']).read_text(encoding='utf-8-sig')))
        if physics:
            from creature_retarget import compatible_prefix
            compatible_prefix(skeleton,profile)
        elif profile['bones']!=skeleton['bones'] or profile['parents']!=skeleton['parents'] or not _pose_equal(profile['reference_pose'],skeleton['reference_pose']):raise ValueError('Manifest conversion profile is not compatible with the actual donor')
    native=None
    if physics:
        if not native_rig_receipt:raise ValueError('Custom physics requires the current native rig build receipt')
        from native_rig import audit as audit_rig
        native=audit_rig(native_rig_receipt)
        if not native.get('ok'):raise ValueError('Native rig readback failed: '+'; '.join(native.get('errors',[])))
        from native_rig import default_spec
        ordered=[b['bone'] for b in default_spec(skeleton,donor)['bodies']]
        if native['physical_order'][:len(ordered)]!=ordered:raise ValueError('Retained graph requires its indexed physical body semantic prefix')
        # Audit verifies the source identities; require this project's exact spec/profile too.
        built=json.loads(Path(native_rig_receipt).read_text(encoding='utf-8-sig'))
        if Path(built['profile']).resolve()!=Path(manifest['profile']).resolve() or Path(built['spec']).resolve()!=Path(physics).resolve() or built['donor']!=donor:raise ValueError('Native rig receipt belongs to a different profile, physics spec or donor')
    checked=[]
    for relative,name in source_files.items():
        path=actor/_relative(relative)
        if not path.is_file() or not path.resolve().is_relative_to(actor):raise ValueError('Incomplete donor clone: missing or escaped '+relative)
        status='donor-retained'
        if relative in converted:
            report=validate(path,profile['bones'],skeleton_name=profile['bones'][0])
            if not report['valid']:raise ValueError('Converted donor clip readback failed: '+relative+': '+'; '.join(report['errors']))
            status='authored'
        elif physics and relative.startswith('animations/') and relative.endswith('.hkx'):
            from creature_retarget import verify_clip
            with tempfile.TemporaryDirectory(prefix='fap-retarget-readback-') as temporary:
                source=Path(temporary)/'source.hkx';source.write_bytes(_asset(name))
                verify_clip(source,path,skeleton,profile)
            status='retargeted'
        elif physics and relative in ('characterassets/skeleton.nif','characterassets/skeleton.hkx'):
            expected=Path(native_rig_receipt).parent/path.name
            if not expected.is_file():expected=expected.with_name('Skeleton'+expected.suffix)
            if digest(path)!=digest(expected):raise ValueError('Actor native skeleton differs from the audited generated rig')
            status='authored'
        elif physics and relative.startswith('characters/') and relative.endswith('.hkx'):
            from creature_retarget import verify_character
            verify_character(path,donor,profile,json.loads(Path(physics).read_text(encoding='utf-8-sig'))['controller'])
            status='authored'
        elif digest(path)!=hashlib.sha256(_asset(name)).hexdigest():raise ValueError('Cloned donor file changed without validated replacement: '+relative)
        checked.append({'path':relative,'sha256':digest(path),'status':status})
    if not source_files:raise ValueError('Donor archive actor folder is empty')
    return checked

def _pose_equal(a,b):
    if len(a)!=len(b):return False
    for x,y in zip(a,b):
        for field in ('translation','scale'):
            if len(x[field])!=len(y[field]) or any(not math.isfinite(v) for v in [*x[field],*y[field]]) or max(abs(v-w) for v,w in zip(x[field],y[field]))>0.001:return False
        q,p=x['rotation'],y['rotation']
        if len(q)!=4 or len(p)!=4 or any(not math.isfinite(v) for v in [*q,*p]):return False
        if min(max(abs(v-w) for v,w in zip(q,p)),max(abs(v+w) for v,w in zip(q,p)))>0.0001:return False
    return True

def _load_nif():
    path=str(nifly_directory()/'io_scene_nifly')
    if path not in sys.path:sys.path.insert(0,path)
    return importlib.import_module('pyn.pynifly').NifFile

def _receipt(value):
    if isinstance(value,(str,Path)):
        path=Path(value).resolve()
        if path.stat().st_size>1024*1024:raise ValueError('Oversized model export receipt')
        data=json.loads(path.read_text(encoding='utf-8-sig'));base=path.parent
    elif isinstance(value,dict):data=dict(value);base=Path.cwd()
    else:raise ValueError('Choose a model-export.json receipt or its dictionary')
    paths={k:(base/Path(data[k])).resolve() for k in ('model','skeleton','profile')}
    for key in ('model','skeleton'):
        if not paths[key].is_file() or not 0<paths[key].stat().st_size<=512*1024*1024:raise ValueError('Missing/oversized current '+key+' export')
        if not re.fullmatch('[0-9a-fA-F]{64}',str(data.get(key+'_sha256',''))) or digest(paths[key])!=data[key+'_sha256'].lower():raise ValueError('Current '+key+' changed since model export; export again')
    with paths['skeleton'].open('rb') as stream:header=stream.read(64)
    if len(header)<64 or header[:8]!=bytes.fromhex('57e0e05710c0c010') or struct.unpack_from('<I',header,12)[0]!=11 or header[16:18]!=b'\x08\x01' or header[40:56].split(b'\0')[0]!=b'hk_2014.1.0-r1':raise ValueError('Exported skeleton must use FO4 x64 little-endian Havok 2014.1')
    if not paths['profile'].is_file() or paths['profile'].stat().st_size>4*1024*1024:raise ValueError('Missing/oversized skeleton profile')
    return data,paths

def audit_appearance(model_receipt,donorFolder,*,physics=None,authored_behavior=False):
    """Read current skin/skeleton against archived donor; never trusts compatibility flags."""
    report={'ok':False,'errors':[],'warnings':[],'gameplay_verified':False,'physics':'donor-retained; no new rig or ragdoll authored'}
    try:
        donor=PureWindowsPath(str(donorFolder)).name.lower()
        if not re.fullmatch('[a-z][a-z0-9_]{0,47}',donor):raise ValueError('Use the vanilla donor actor folder identifier')
        data,paths=_receipt(model_receipt)
        from validate_hkx import load_reader
        from profiles_manager import validate_profile
        reader=load_reader();exported=reader.load_fo4_skeleton(str(paths['skeleton']))
        if exported is None:raise ValueError('Exported skeleton contains no readable FO4 hkaSkeleton')
        exported=asdict(exported);profile=validate_profile(json.loads(paths['profile'].read_text(encoding='utf-8-sig')))
        if profile['bones']!=exported['bones'] or profile['parents']!=exported['parents'] or not _pose_equal(profile['reference_pose'],exported['reference_pose']):raise ValueError('Profile and current exported skeleton hierarchy/rest pose disagree')
        if profile.get('reference_sha256')!=digest(paths['skeleton']):raise ValueError('Profile source hash does not match the current exported skeleton')
        # Conversion consumes reference_path, so auditing a different receipt
        # skeleton must never authorize that uninspected runtime input.
        reference=profile.get('reference_path')
        if not isinstance(reference,str) or not Path(reference).is_absolute() or Path(reference).resolve(strict=True)!=paths['skeleton']:
            raise ValueError('Profile reference_path must identify the audited exported skeleton; export again')
        if digest(Path(reference))!=profile['reference_sha256']:raise ValueError('Current profile reference skeleton differs from its source hash')
        raw=_asset(f'Actors/{donor}/CharacterAssets/Skeleton.hkx')
        with tempfile.TemporaryDirectory(prefix='fap-creature-audit-') as temporary:
            source=Path(temporary)/'donor.hkx';source.write_bytes(raw);vanilla=reader.load_fo4_skeleton(str(source))
        if vanilla is None:raise ValueError('Vanilla donor skeleton cannot be decoded')
        vanilla=asdict(vanilla)
        if physics:
            from creature_retarget import compatible_prefix
            from native_rig import validate_spec,default_spec
            spec=validate_spec(profile,json.loads(Path(physics).read_text(encoding='utf-8-sig')),donor=donor)
            if not authored_behavior:
                compatible_prefix(vanilla,exported)
                ordered=[b['bone'] for b in default_spec(vanilla,donor)['bodies']]
                if [b['bone'] for b in spec['bodies']][:len(ordered)]!=ordered:raise ValueError('Retained behavior requires its ordered physical body semantics; customize dimensions/joints and append bodies')
            report['physics']='authored native skeleton/ragdoll specification; runtime unverified'
        elif authored_behavior:raise ValueError('An independent behavior requires authored native skeleton physics')
        elif exported['bones']!=vanilla['bones'] or exported['parents']!=vanilla['parents'] or not _pose_equal(exported['reference_pose'],vanilla['reference_pose']):raise ValueError('Model is not donor-compatible: exact bone order, hierarchy and rest pose are required; arbitrary rigs/physics are unsupported without a native physics specification')
        if paths['model'].suffix.lower()!='.nif' or paths['skeleton'].suffix.lower()!='.hkx':raise ValueError('Model receipt must identify NIF geometry and HKX animation skeleton')
        with paths['model'].open('rb') as stream:header=stream.read(60)
        if not header.startswith(b'Gamebryo File Format, Version 20.2.0.7'):raise ValueError('Model has no supported NIF header')
        shapes=[];NifFile=_load_nif()
        with NifFile(str(paths['model'])) as nif:
            if nif.game!='FO4':raise ValueError('Model is not a Fallout 4 NIF')
            if not nif.shapes:raise ValueError('Model has no runtime geometry')
            for shape in nif.shapes:
                vertices=shape.verts;triangles=shape.tris;bones=shape.bone_names
                if not vertices or not triangles or not bones:raise ValueError('Every creature shape must contain geometry and donor skinning')
                if any(len(v)!=3 or any(not math.isfinite(float(x)) for x in v) for v in vertices):raise ValueError('Model contains nonfinite geometry')
                if any(len(tri)!=3 or any(not 0<=int(i)<len(vertices) for i in tri) for tri in triangles):raise ValueError('Model triangle index is outside its vertex array')
                if set(bones)-set(exported['bones']):raise ValueError('Model skin references bones outside the exported skeleton')
                weights=[0.0]*len(vertices)
                for name,entries in shape.bone_weights.items():
                    if name not in exported['bones']:raise ValueError('Unknown skin weight bone')
                    for vertex,weight in entries:
                        if not 0<=vertex<len(vertices) or not math.isfinite(weight) or weight<0 or weight>1.0001:raise ValueError('Invalid skin weight')
                        weights[vertex]+=weight
                if any(abs(v-1)>0.005 for v in weights):raise ValueError('Every vertex requires normalized donor skin weights')
                for bone in bones:
                    bind=shape.get_shape_skin_to_bone(bone)
                    if bind is None:raise ValueError('Missing skin-to-bone bind transform')
                    if not all(math.isfinite(v) for v in [*bind.translation,bind.scale,*[bind.rotation[i][j] for i in range(3) for j in range(3)]]) or abs(bind.scale-1)>0.001:raise ValueError('Invalid or scaled skin-to-bone bind transform')
                parts=shape.partitions
                segments=sorted({getattr(p,'index',p.id) for p in parts})
                if physics:
                    ids={p.id for p in parts}|{s.id for p in parts for s in getattr(p,'subsegments',[])}
                    assigned=shape.partition_tris
                    if not segments or len(assigned)!=len(triangles) or any(i not in ids for i in assigned):raise ValueError('Every custom creature triangle requires an explicit valid FO4 segment')
                shapes.append({'name':shape.name,'vertices':len(vertices),'triangles':len(triangles),'skin_bones':bones,'segments':segments})
        if digest(paths['model'])!=data['model_sha256'].lower() or digest(paths['skeleton'])!=data['skeleton_sha256'].lower():raise ValueError('Model exports changed during appearance audit')
        report.update(ok=True,donor=donor,bones=len(exported['bones']),shapes=shapes,model=str(paths['model']),skeleton=str(paths['skeleton']),profile=str(paths['profile']),reference_path=str(Path(reference).resolve()),
            model_sha256=digest(paths['model']),skeleton_sha256=digest(paths['skeleton']),donor_skeleton_sha256=hashlib.sha256(raw).hexdigest(),
            compatibility='Binary exported skeleton/profile and NIF skin weights read back; native authored rig requested' if physics else 'Binary donor bone order/hierarchy/rest pose and actual NIF skin weights read back')
        report['warnings'].append('Independent graph, native physics and body-part targets require CK/runtime review for this anatomy.' if authored_behavior else 'Retained behavior/body-part assumptions and altered silhouette/contact still require CK/runtime review.' if physics else 'Donor physical skeleton, body parts and behavior remain in use; altered mesh silhouette/contact, damage regions and gameplay require CK/runtime review.')
    except Exception as error:report['errors'].append(str(error))
    return report

def _display(value):
    if not isinstance(value,str) or not value.strip() or len(value)>128 or any(ord(c)<32 for c in value):raise ValueError('Use a nonempty display name of at most 128 characters')
    return value

def _verify_authored(actor,manifest,physics,native_rig_receipt,behavior_receipt):
    """Bind the staged copies to a fully checked independent graph and rig."""
    from creature_behavior import verify as verify_behavior
    from native_rig import audit as audit_rig
    graph=verify_behavior(behavior_receipt)
    if not graph.get('ok',True):raise ValueError('Authored behavior readback failed')
    if not physics or not native_rig_receipt:raise ValueError('Independent behavior requires authored native physics')
    native=audit_rig(native_rig_receipt)
    if not native.get('ok'):raise ValueError('Native rig readback failed: '+'; '.join(native.get('errors',[])))
    built=json.loads(Path(native_rig_receipt).read_text(encoding='utf-8-sig'))
    if Path(graph['profile']).resolve()!=Path(manifest['profile']).resolve() or Path(built['profile']).resolve()!=Path(manifest['profile']).resolve() or Path(built['spec']).resolve()!=Path(physics).resolve():
        raise ValueError('Authored graph, skin and native physics use different source rigs')
    expected=graph['runtime_files']
    actual={p.relative_to(actor).as_posix():digest(p) for p in actor.rglob('*') if p.is_file()}
    normalized={_relative(name).as_posix():sha for name,sha in expected.items()}
    if len(normalized)!=len(expected) or actual!=normalized:raise ValueError('Staged actor files differ from the audited authored graph bundle')
    for name in ('Skeleton.hkx','Skeleton.nif'):
        target=actor/'characterassets'/name.lower()
        if digest(target)!=digest(Path(native_rig_receipt).parent/name):raise ValueError('Graph skeleton differs from this project\'s native rig')
    # Clone inventories use the archive reader's case-normalized path contract.
    return [{'path':name.lower(),'sha256':sha,'status':'authored'} for name,sha in sorted(normalized.items())],graph


def _authored_race(payload,race,prefix,display_name,graph,attack_spell=None):
    """Replace inherited subgraphs and attacks using the native FO4 schema."""
    from behavior_registration import SUBGRAPH_FIELDS
    paths=[]
    for key in ('project_relative','core_relative','root_relative'):
        value=graph[key];path=_relative(value)
        if len(path.parts)<3 or path.parts[0].lower()!='actors' or path.parts[1].lower()!=PureWindowsPath(prefix).parts[1].lower() or path.suffix.lower()!='.hkx':
            raise ValueError('Authored graph resource escapes the creature actor folder')
        paths.append(str(PureWindowsPath(value)))
    project,core,_=paths
    attack_fields={b'ATKD',b'ATKE',b'ATKW',b'ATKS',b'ATKT'}
    output=[];body=False;projects=0;inserted=False;attack_inserted=False
    spell=int(attack_spell or '0',16)
    for sig,data in Record(b'RACE',race.form_id,race.flags,payload,race.tail).subs():
        if sig in SUBGRAPH_FIELDS:continue
        if sig in attack_fields:
            if not attack_inserted:
                for attack in graph['attacks']:
                    event=attack['event']
                    if not isinstance(event,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,127}',event):raise ValueError('Invalid native attack event')
                    # xEdit: damage/chance, spell/flags, angle/strike/stagger/
                    # knockdown/recovery/AP multiplier, signed stagger offset.
                    raw=struct.pack('<ffIIffffffi',1.,1.,spell,0,0.,35.,0.,0.,0.,1.,0)
                    output.extend([(b'ATKD',raw),(b'ATKE',zstr(event)),(b'ATKT',zstr(attack['id']))])
                attack_inserted=True
            continue
        if sig==b'NAM3':body=True
        elif sig==b'NAM4':body=False
        if body and sig==b'MODL':data=zstr(project);projects+=1
        if sig==b'DESC':data=zstr('Independent creature: '+display_name)
        if sig==b'PTOP':
            output.extend([(b'SGNM',zstr(core)),(b'SAPT',zstr(prefix+'Animations')),(b'SRAF',struct.pack('<HH',1,0))]);inserted=True
        output.append((sig,data))
    if projects!=2 or not inserted:raise ValueError('Unsupported native Race project/subgraph layout')
    if graph['attacks'] and not attack_inserted:raise ValueError('The record template has no attack insertion point')
    return b''.join(sub(sig,data) for sig,data in output),[project,project]


def _dead_condition(dead):
    # Native CTDA: equal, GetDead(46), Subject, unused parameter3=-1.
    return struct.pack('<B3xfH2xIIIII',0,float(dead),46,0,0,0,0,0xffffffff)


def _authored_ai(payload,npc):
    """The independent graph has no inherited aggro-radius warning actions."""
    record=Record(b'NPC_',npc.form_id,npc.flags,payload,npc.tail)
    ai=bytearray(_one(record,b'AIDT',True))
    if len(ai)!=24:raise ValueError('Independent graph requires the native 24-byte NPC AI layout')
    ai[6]=0
    return replace_subs(record,{b'AIDT':bytes(ai)})


def _authored_movement(payload,race,lookup):
    """Ground graphs without iState need an explicit native movement default."""
    record=Record(b'RACE',race.form_id,race.flags,payload,race.tail)
    existing=_one(record,b'WKMV');inherited=_fid(existing)
    # Molerat's genuine ground MOVT also supplies the quickstart record base.
    movement=_typed(lookup,inherited or 0x0002e00d,b'MOVT')
    value=struct.pack('<I',movement.form_id);fields=[];inserted=False
    boundary={b'NAM0',b'SRAC',b'SADD',b'SAKD',b'SGNM',b'PTOP'}
    for sig,raw in record.subs():
        if sig==b'WKMV':raw=value;inserted=True
        elif existing is None and not inserted and sig in boundary:fields.append((b'WKMV',value));inserted=True
        fields.append((sig,raw))
    if not inserted:fields.append((b'WKMV',value))
    result=b''.join(sub(k,v) for k,v in fields)
    return result,dict(form_id=f'{movement.form_id:08X}',editor_id=movement.editor_id,
        name=_text(_one(movement,b'MNAM',True)),source='inherited-default' if inherited else 'native-ground-default',
        source_sha256=hashlib.sha256(movement.payload).hexdigest())


def _authored_actions(identifier,graph,tail,lookup):
    """Register native actor actions for these exact Root/Core graph paths."""
    roles={state['role'] for state in graph['states']};events=set(graph['events'])
    paths={}
    for label in ('root','core'):
        path=_relative(graph[label+'_relative'])
        if len(path.parts)<4 or path.parts[0].lower()!='actors' or path.suffix.lower()!='.hkx':
            raise ValueError('Invalid authored action graph path')
        paths[label]=str(PureWindowsPath(path))
    if PureWindowsPath(paths['root']).parts[1].lower()!=PureWindowsPath(paths['core']).parts[1].lower():
        raise ValueError('Action Root and Core belong to different actors')
    action_names={}
    for record in lookup.values():
        if record.signature==b'AACT':action_names.setdefault(record.editor_id,[]).append(record)
    output=[];mappings=[]
    def add(suffix,action,label,event=None,dead=None,parent=None,previous=0):
        selected=action_names.get(action,[])
        if len(selected)!=1:raise ValueError('Missing/ambiguous native actor action: '+action)
        source=selected[0];fid=0x01000900+len(output)
        if event is not None and event not in events:raise ValueError('Unsupported authored action event: '+event)
        fields=[(b'EDID',zstr(identifier+suffix))]
        if dead is not None:fields.append((b'CTDA',_dead_condition(dead)))
        fields.append((b'DNAM',zstr(paths[label])))
        if event is not None:fields.append((b'ENAM',zstr(event)))
        fields.extend([(b'ANAM',struct.pack('<II',source.form_id if parent is None else parent,previous)),(b'DATA',bytes(6))])
        output.append(Record(b'IDLE',fid,0,b''.join(sub(k,v) for k,v in fields),tail))
        mappings.append(dict(form_local=f'{fid&0xffffff:06X}',editor_id=identifier+suffix,
            action_form=f'{source.form_id:08X}',action_editor_id=action,graph=paths[label],event=event,
            parent_form=f'{source.form_id if parent is None else parent:08X}',previous_form=f'{previous:08X}',
            get_dead_equals=dead,source_action_sha256=hashlib.sha256(source.payload).hexdigest()))
        return fid
    if roles&{'walk','run'}:
        add('MoveStart','ActionMoveStart','core','MoveStart')
        add('MoveStop','ActionMoveStop','core','MoveStop')
    for suffix,action,event in (
            ('Initialize','ActionInitializeGraphToBaseState','g_InitializeGraph'),
            ('InstantInitialize','ActionInstantInitializeGraphToBaseState','g_InitializeGraphInstant')):
        parent=add('Root'+suffix+'Tree',action,'root')
        alive=add('Root'+suffix+'Alive',action,'root',event,0,parent)
        add('Root'+suffix+'Dead',action,'root','RagdollInstant' if suffix=='InstantInitialize' else 'Ragdoll',1,parent,alive)
        add('Core'+suffix+'Alive',action,'core',event,0)
    add('RagdollInstant','ActionRagdollInstant','root','RagdollInstant')
    add('Death','ActionDeath','root','Death' if 'death' in roles else 'Ragdoll')
    add('DeathWait','ActionDeathWait','root','DeathDefault' if 'death' in roles else 'Ragdoll')
    add('Draw','ActionDraw','core','weapEquip')
    add('ForceEquip','ActionForceEquip','core','g_weapForceEquip')
    add('Sheath','ActionSheath','core','weapUnequip')
    if roles&{'walk','run'}:add('MoveForward','ActionMoveForward','root','moveForward')
    for role,action,event in (('turn_left','ActionTurnLeft','TurnLeft'),('turn_right','ActionTurnRight','TurnRight')):
        if role in roles:add(event,action,'core',event)
    if roles&{'turn_left','turn_right'}:add('TurnStop','ActionTurnStop','core','TurnStop')
    return output,mappings


def _verify_action_records(rows,mappings):
    """Read serialized links, conditions and event targets independently."""
    by_id={record.form_id:record for record in rows}
    for item in mappings:
        fid=0x01000000|int(item['form_local'],16);record=by_id.get(fid)
        if record is None or record.signature!=b'IDLE' or record.flags or record.editor_id!=item['editor_id']:
            raise ValueError('Authored action record identity changed')
        if (_text(_one(record,b'DNAM',True))!=item['graph']
                or _one(record,b'ANAM',True)!=struct.pack('<II',int(item['parent_form'],16),int(item['previous_form'],16))
                or _one(record,b'DATA',True)!=bytes(6)):
            raise ValueError('Authored action graph/link readback failed')
        event=_one(record,b'ENAM')
        if (None if event is None else _text(event))!=item['event']:raise ValueError('Authored action event readback failed')
        conditions=[v for k,v in record.subs() if k==b'CTDA'];dead=item['get_dead_equals']
        if conditions!=([_dead_condition(dead)] if dead is not None else []):raise ValueError('Authored action condition readback failed')
        for key in ('parent_form','previous_form'):
            target=int(item[key],16)
            if target>>24==1 and (target not in by_id or by_id[target].signature!=b'IDLE'):
                raise ValueError('Authored action tree has a missing parent/sibling')


def stage(manifest,identifier,output,race_id,npc_id,*,model_receipt=None,settings=None,display_name=None,physics=None,native_rig_receipt=None,behavior_receipt=None):
    if not isinstance(identifier,str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,39}',identifier):raise ValueError('Invalid creature identifier')
    output=Path(output).resolve();live=(game_directory()/'Data').resolve()
    if output==live or output.is_relative_to(live):raise ValueError('Stage creatures outside live game Data')
    actor=Path(manifest['folder']).resolve();assets=(output/'Data/Meshes/Actors').resolve()
    if not assets.is_relative_to(output) or assets.is_relative_to(live) or not actor.is_relative_to(assets) or actor.parent!=assets or not re.fullmatch('[a-z][a-z0-9_]{0,47}',actor.name):raise ValueError('Manifest actor folder must be a private direct Data/Meshes/Actors clone')
    lookup,race,npc,armor,addons,donor,skeletons,projects=_donor(race_id,npc_id)
    if str(manifest.get('donor','')).lower()!=donor:raise ValueError('Manifest donor folder does not match the actual donor Race skeleton')
    if any(r.get('status')=='failed' for r in manifest.get('results',[])):raise ValueError('Creature manifest contains failed animation conversions')
    for key,expected in (('donor_race',race.form_id),('donor_npc',npc.form_id)):
        if key in manifest and parse_form(manifest[key])!=expected:raise ValueError('Manifest '+key+' identity mismatch')
    display_name=_display(display_name if display_name is not None else identifier)
    donor_info=inspect_donor(race_id,npc_id)
    if behavior_receipt:
        # Species-specific abilities are explicit choices for a new anatomy.
        settings={'race_spells':[],'spells':[],'attack_spell':None,**dict(settings or {})}
        if 'body_parts' in settings:raise ValueError('Independent anatomy uses generated body-part targets; edit those native records in CK after installation')
    values=validate_settings(settings,donor_info)
    rp,np,attachments=apply_settings(race,npc,values,lookup)
    if behavior_receipt:
        np=_authored_ai(np,npc)
        attachments.append({'field':'aggro_radius_warning_behavior','status':'disabled-for-authored-graph',
            'value':'Inherited Aggro Radius Behavior is disabled because this independent graph has no warning-action states.',
            'runtime_verified':False})
    if bool(physics)!=bool(native_rig_receipt):raise ValueError('Native physics spec and audited build receipt must be supplied together')
    if physics and model_receipt is None:raise ValueError('Custom native physics requires the current exported skin and animation skeleton receipt')
    graph=None
    if behavior_receipt:
        clone_files,graph=_verify_authored(actor,manifest,physics,native_rig_receipt,behavior_receipt)
    else:
        clone_files=_verify_clone(actor,donor,manifest,physics=physics,native_rig_receipt=native_rig_receipt)
    prefix='Actors\\'+actor.name+'\\';old=re.compile(r'(?i)Actors[\\/]'+re.escape(donor)+r'[\\/]')
    body=False;rewritten=[];project_paths=[]
    for sig,data in Record(b'RACE',race.form_id,race.flags,rp,race.tail).subs():
        if sig==b'NAM3':body=True
        elif sig==b'NAM4':body=False
        if sig==b'EDID':data=zstr(identifier+'Race')
        elif sig==b'FULL':data=zstr(display_name)
        elif sig==b'DESC':data=zstr('Donor-compatible creature: '+display_name)
        elif data.endswith(b'\0') and all(32<=c<127 for c in data[:-1]):data=zstr(old.sub(lambda _:prefix,data[:-1].decode('ascii')))
        if body and sig==b'MODL':project_paths.append(_text(data))
        rewritten.append((sig,data))
    rp=b''.join(sub(sig,data) for sig,data in rewritten)
    movement_default=None
    if graph:
        rp,project_paths=_authored_race(rp,race,prefix,display_name,graph,values.get('attack_spell'))
        rp,movement_default=_authored_movement(rp,race,lookup)
        attachments.append({'field':'base_movement_default','status':'authored','value':movement_default,'runtime_verified':False})
    for name in project_paths:
        path=output/'Data/Meshes'/_relative(name)
        if not path.is_file() or not path.resolve().is_relative_to(actor):raise ValueError('Cloned behavior project is missing or escapes the actor folder')
    for name in skeletons:
        cloned=output/'Data/Meshes'/_relative(old.sub(lambda _:prefix,name))
        if not cloned.is_file() or not physics and digest(cloned)!=hashlib.sha256(_asset(name)).hexdigest():raise ValueError('Physical donor skeleton.nif is missing/changed in the clone')
    animation_skeleton=actor/'characterassets/skeleton.hkx'
    if not animation_skeleton.is_file() or not physics and digest(animation_skeleton)!=hashlib.sha256(_asset(f'Actors/{donor}/CharacterAssets/Skeleton.hkx')).hexdigest():raise ValueError('Cloned animation skeleton differs from the actual donor')
    np=replace_subs(Record(b'NPC_',npc.form_id,npc.flags,np,npc.tail),{b'EDID':zstr(identifier+'Actor'),b'FULL':zstr(display_name),b'RNAM':struct.pack('<I',0x01000800)},remove=(b'VMAD',b'SHRT'))
    # An explicit donor attack-race override must follow the independent Race.
    if graph or _fid(_one(npc,b'ATKR'))==race.form_id:
        np=replace_subs(Record(b'NPC_',npc.form_id,npc.flags,np,npc.tail),{b'ATKR':struct.pack('<I',0x01000800)})
    rp=replace_group(rp,{b'VMAD'},[]);extra=[];appearance=None;model_bytes=None;model_target=None
    if model_receipt is not None:
        if not armor or len(addons)!=1:raise ValueError('Custom appearance currently requires one verified donor skin ARMO with exactly one ARMA; multi-addon donors need an explicit mapping')
        addon=addons[0];ad=_one(addon,b'DNAM',True)
        if len(ad)!=12 or ad[2]&2 or ad[3]&2:raise ValueError('Weighted/morph-slider armor-addon models require explicit multiple-model support')
        if any(k in (b'MOD4',b'MOD5') and v not in (b'',b'\0') for k,v in addon.subs()):raise ValueError('First-person creature armor models require explicit model mappings')
        if _fid(_one(armor,b'TNAM')):raise ValueError('Templated skin armor requires explicit template resolution')
        # Donor outfits can equip a vanilla body over the independent new skin.
        np=replace_subs(Record(b'NPC_',npc.form_id,npc.flags,np,npc.tail),{},remove=(b'DOFT',b'SOFT'))
        appearance=audit_appearance(model_receipt,donor,physics=physics,**({'authored_behavior':True} if graph else {}))
        if not appearance['ok']:raise ValueError('Appearance audit failed: '+'; '.join(appearance['errors']))
        if physics and Path(appearance['profile']).resolve()!=Path(manifest['profile']).resolve():raise ValueError('Skin receipt and native rig must use the same audited exported profile')
        model_target=actor/'characterassets/CreatureBody.nif';model_path=prefix+'CharacterAssets\\CreatureBody.nif'
        if not model_target.resolve().is_relative_to(output):raise ValueError('Appearance destination escapes the private project')
        model_bytes=Path(appearance['model']).read_bytes()
        if hashlib.sha256(model_bytes).hexdigest()!=appearance['model_sha256']:raise ValueError('Model changed before appearance staging')
        rp=replace_subs(Record(b'RACE',race.form_id,race.flags,rp,race.tail),{b'WNAM':struct.pack('<I',0x01000802)})
        np=replace_group(np,{b'WNAM'},[(b'WNAM',struct.pack('<I',0x01000802))],b'WNAM')
        armor_changes={b'EDID':zstr(identifier+'Skin'),b'RNAM':struct.pack('<I',0x01000800),b'MODL':struct.pack('<I',0x01000803)}
        if _one(armor,b'FULL') is not None:armor_changes[b'FULL']=zstr(display_name+' Skin')
        ar=replace_subs(armor,armor_changes,remove=(b'VMAD',b'DESC'))
        # Old model-specific hashes/material overrides must not override new NIF materials.
        aa=replace_subs(addon,{b'EDID':zstr(identifier+'BodyAA'),b'RNAM':struct.pack('<I',0x01000800),b'MOD2':zstr(model_path),b'MOD3':zstr(model_path)},
            remove=(b'VMAD',b'MO2T',b'MO3T',b'MO2S',b'MO3S',b'NAM0',b'NAM1',b'NAM2',b'NAM3'))
        extra=[Record(b'ARMO',0x01000802,armor.flags,ar,armor.tail),Record(b'ARMA',0x01000803,addon.flags,aa,addon.tail)]
        attachments.append({'field':'appearance','status':'authored','record':'RACE/ARMO/ARMA/NPC_','value':model_path,'runtime_verified':False})
    body_parts=None
    if physics and 'body_parts' not in values:
        from creature_bodyparts import clone as clone_body_parts,inspect as inspect_body_parts
        source_parts=_typed(lookup,_fid(_one(race,b'GNAM',True)),b'BPTD')
        available={segment for shape in appearance['shapes'] for segment in shape['segments']}
        old_segments={raw[78] for sig,raw in source_parts.subs() if sig==b'BPND' and len(raw)==101}
        segment_map={i:0 for i in old_segments} if available=={0} else None
        if not graph and segment_map is None and not old_segments.issubset(available):raise ValueError('Exported segments do not cover inherited body parts; attach explicitly authored body_parts data')
        if graph:
            from creature_bodyparts import author as author_body_parts
            custom=author_body_parts(source_parts,identifier,prefix+'CharacterAssets\\Skeleton.nif',
                                     json.loads(Path(manifest['profile']).read_text(encoding='utf-8-sig')),
                                     json.loads(Path(physics).read_text(encoding='utf-8-sig')),segments=tuple(sorted(available)))
        else:
            custom=clone_body_parts(source_parts,identifier,prefix+'CharacterAssets\\Skeleton.nif',
                                    bones=json.loads(Path(manifest['profile']).read_text(encoding='utf-8-sig'))['bones'],segment_map=segment_map)
        extra.append(custom);body_parts=inspect_body_parts(custom)
        rp=replace_subs(Record(b'RACE',race.form_id,race.flags,rp,race.tail),{b'GNAM':struct.pack('<I',custom.form_id)})
        attachments.append({'field':'body_parts','status':'authored','value':body_parts,'runtime_verified':False})
    new_race=Record(b'RACE',0x01000800,race.flags,rp,race.tail);new_npc=Record(b'NPC_',0x01000801,npc.flags,np,npc.tail)
    authored=[new_race,new_npc]+extra;next_id=0x805 if body_parts else 0x804 if extra else 0x802
    action_mappings=[]
    if graph:
        actions,action_mappings=_authored_actions(identifier,graph,race.tail,lookup)
        authored.extend(actions);next_id=max(r.form_id&0xffffff for r in authored)+1
    header=Record(b'TES4',0,0,sub('HEDR',struct.pack('<fII',1,len(authored),next_id))+sub('CNAM',zstr('Fallout Animation Pipeline'))+sub('MAST',zstr('Fallout4.esm'))+sub('DATA',b'\0'*8),race.tail)
    grouped={}
    for record in authored:grouped.setdefault(record.signature,[]).append(packed(record))
    raw=packed(header)+b''.join(group(signature,0,b''.join(items)) for signature,items in grouped.items())
    with tempfile.TemporaryDirectory(prefix='fap-creature-records-') as temporary:
        check=Path(temporary)/'Creature.esp';check.write_bytes(raw);parsed=list(records(check));by_id={r.form_id:r for r in parsed}
        if len(parsed)!=len(authored)+1 or len(by_id)!=len(parsed) or any(by_id[r.form_id].payload!=r.payload for r in authored):raise ValueError('Creature plugin round-trip did not preserve every staged field')
        count,next_form=struct.unpack_from('<II',_one(by_id[0],b'HEDR',True),4)
        if count!=len(authored) or next_form!=next_id:raise ValueError('Creature plugin header count/next ID readback failed')
        if action_mappings:_verify_action_records(parsed,action_mappings)
        if _fid(_one(by_id[0x01000801],b'RNAM',True))!=0x01000800:raise ValueError('NPC to Race link readback failed')
        if movement_default and _fid(_one(by_id[0x01000800],b'WKMV',True))!=int(movement_default['form_id'],16):
            raise ValueError('Independent ground movement default readback failed')
        if extra:
            if any(_fid(_one(by_id[r],b'WNAM',True))!=0x01000802 for r in (0x01000800,0x01000801)):raise ValueError('Skin armor link readback failed')
            if _fid(_one(by_id[0x01000802],b'MODL',True))!=0x01000803 or any(_fid(_one(by_id[r],b'RNAM',True))!=0x01000800 for r in (0x01000802,0x01000803)):raise ValueError('Armor/addon Race linkage readback failed')
            if any(_text(_one(by_id[0x01000803],sig,True))!=model_path for sig in (b'MOD2',b'MOD3')):raise ValueError('Custom model path readback failed')
        if body_parts:
            if _fid(_one(by_id[0x01000800],b'GNAM',True))!=0x01000804:raise ValueError('Independent body-part link readback failed')
            inspect_body_parts(by_id[0x01000804])
    if model_target is not None:write(model_target,model_bytes)
    target=output/'Data'/('FAPCreature_'+identifier+'.esp')
    if not target.resolve().is_relative_to(output):raise ValueError('Plugin destination escapes the private project')
    write(target,raw)
    current=describe_settings(new_race,new_npc);authored_keys=set(values)
    attachments.extend({'field':k,'status':'donor-retained' if v not in (None,[],{}) else 'missing','value':v,'runtime_verified':False} for k,v in current.items() if k not in authored_keys)
    attachments.extend([{'field':'physical_skeleton_and_behavior','status':'authored' if physics else 'donor-retained','value':{'skeletons':skeletons,'projects':project_paths,'native_rig_receipt':str(native_rig_receipt) if native_rig_receipt else None},'runtime_verified':False},
        {'field':'scripts','status':'missing','value':'Donor scripts stripped intentionally. Attach reviewed scripts/properties in CK.','runtime_verified':False},
        {'field':'CK_metadata_and_gameplay','status':'runtime-unverified','value':'Native CK metadata, collision, AI, attacks and playback require separate review.','runtime_verified':False}])
    report={'plugin':str(target),'plugin_sha256':digest(target),'race_form_local':'000800','npc_form_local':'000801','armor_form_local':'000802' if extra else None,'armor_addon_forms_local':['000803'] if extra else [],
        'donor_race':f'{race.form_id:08X}','donor_npc':f'{npc.form_id:08X}','donor':donor,'display_name':display_name,'behavior_project':project_paths[0],
        'appearance':appearance,'body_parts':body_parts,'model':str(model_target) if model_target else None,'model_sha256':digest(model_target) if model_target else None,'settings':current,'attachments':attachments,'clone_files':clone_files,
        'source_records':donor_info['source_records'],'source_pins':{str(p):digest(p) for p in (Path(__file__),Path(__file__).with_name('creature_record_data.py'))},'schema':str(SCHEMA),'schema_sha256':digest(SCHEMA),'manualScriptsCKattach':True,
        'behavior_receipt':str(behavior_receipt) if behavior_receipt else None,
        'action_mappings':action_mappings,
        'movement_default':movement_default,
        'scope':'Independent Race/NPC/skin, anatomy, native skeleton/ragdoll, event-driven behavior graph, attacks and body-part targets.' if graph else 'Independent Race/NPC/skin with authored native skeleton/ragdoll and retargeted retained animations; graph semantic bone prefix retained.' if physics else 'Independent donor-compatible Race/NPC and optional complete custom skin ARMO/ARMA appearance. Donor physics/body data/behavior retained.',
        'readback_verified':True,'gameplay_verified':False,'ck_verified':False}
    write(output/'creature-registration.json',json.dumps(report,indent=2).encode());return report
