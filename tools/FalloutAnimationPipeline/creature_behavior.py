"""Authored creature animation/behavior bundles for arbitrary native skeletons.

This builds native HKX data; AI remains Fallout's normal Race/Actor/package AI.
The same schema drives the guided editor and the checked project builder.
"""
from __future__ import annotations

from copy import deepcopy
import json
import math
from pathlib import Path
import shutil
import struct
import tempfile
import xml.etree.ElementTree as ET

from installation import digest, write
from behavior_pipeline import identifier, tools_config, pack_verified, descriptors, invoke
from behavior_xml import Templates, creature_graphs, canonical, save, param
from native_rig import profile as read_profile, physics_spec
from pipeline import game_directory

ROLES=('idle','walk','run','turn_left','turn_right','attack','death')
RESERVED_EVENTS={v.casefold() for v in ('MoveStart','MoveStop','startWalk','startRun','TurnLeft','TurnRight','TurnStop',
    'moveForward','weapEquip','weapUnequip','g_weapForceEquip','weaponDraw','weaponSheathe','EnableBumper','DisableBumper',
    'g_InitializeGraph','g_InitializeGraphInstant','Ragdoll','RagdollInstant','Death','DeathDefault',
    'AddRagdollToWorld','RemoveCharacterControllerFromWorld','HitFrame','AttackState','ReadyState')}
VERSION=1
MAX_JSON=4*1024*1024


def _load(path):
    path=Path(path)
    if not 0<path.stat().st_size<=MAX_JSON:raise ValueError('Missing or oversized creature behavior JSON')
    def pairs(rows):
        result={}
        for key,value in rows:
            if key in result:raise ValueError('Duplicate behavior JSON key: '+key)
            result[key]=value
        return result
    return json.loads(path.read_text(encoding='utf-8-sig'),object_pairs_hook=pairs,
        parse_constant=lambda _:(_ for _ in ()).throw(ValueError('Nonfinite behavior value')))


def read_spec(path):
    """Normalize a spec without requiring clip files to exist (editor-safe)."""
    path=Path(path).resolve();raw=_load(path)
    if not isinstance(raw,dict) or set(raw)!={'kind','version','clips'} or raw['kind']!='creature_behavior' or type(raw['version'])is not int or raw['version']!=VERSION:
        raise ValueError('Expected version 1 creature_behavior with a clips list')
    if not isinstance(raw['clips'],list) or not 1<=len(raw['clips'])<=64:raise ValueError('Choose 1..64 creature animation clips')
    ids=set();roles=set();events=set();clips=[];attack_index=0
    for row in raw['clips']:
        if not isinstance(row,dict) or not {'id','role','source'}<=set(row) or set(row)-{'id','role','source','event','hit_time'}:
            raise ValueError('A clip needs id, role and source; optional attack event/hit_time')
        clip=deepcopy(row);name=identifier(clip['id']);role=clip['role']
        if name.casefold() in ids:raise ValueError('Clip IDs must be unique without case')
        if role not in ROLES:raise ValueError('Unknown animation role: '+str(role))
        if role!='attack' and role in roles:raise ValueError('Choose only one '+role+' animation')
        ids.add(name.casefold());roles.add(role)
        source=clip['source']
        if not isinstance(source,str) or not source.strip() or '\0' in source:raise ValueError('Choose an FBX or HKX source for '+name)
        source=Path(source);source=(source if source.is_absolute() else path.parent/source).resolve()
        if source.suffix.lower() not in ('.fbx','.hkx'):raise ValueError('Animation source must be FBX or HKX: '+name)
        clip['source']=str(source)
        if role=='attack':
            attack_index+=1;event=identifier(clip.get('event','meleeStart_'+str(attack_index)))
            if event.casefold() in events or event.casefold() in RESERVED_EVENTS or event.startswith(('FAP_Entered_','_FAP_FINISHED_')):
                raise ValueError('Attack events must be unique and must not replace native control events')
            clip['event']=event;events.add(event.casefold())
            if 'hit_time' in clip and (type(clip['hit_time'])not in (int,float) or not math.isfinite(clip['hit_time']) or clip['hit_time']<0):
                raise ValueError('Attack hit time must be a finite number of seconds >= 0')
        elif 'event' in clip or 'hit_time' in clip:raise ValueError('Only attack clips have event/hit_time settings')
        clips.append(clip)
    if 'idle' not in roles:raise ValueError('Add an idle animation')
    if attack_index>32:raise ValueError('Choose at most 32 attack clips')
    return dict(kind='creature_behavior',version=VERSION,clips=clips)


def sources(path):
    """Exact authoring sources for stale-input and output-overlap checks."""
    path=Path(path).resolve();result=[path]
    from hkx_annotations import sidecar_for
    for row in read_spec(path)['clips']:
        source=Path(row['source']);result.append(source)
        sidecar=sidecar_for(source)
        if sidecar and Path(sidecar).is_file():result.append(Path(sidecar).resolve())
    return list(dict.fromkeys(result))


def check(spec_path,profile):
    result=dict(ok=False,errors=[],warnings=[],clips=[],gameplay_verified=False)
    try:
        rig=read_profile(profile);spec=read_spec(spec_path);result['clips']=spec['clips'];result['bones']=len(rig['bones'])
        for clip in spec['clips']:
            source=Path(clip['source'])
            if not source.is_file():result['errors'].append(clip['id']+': source file is missing')
            elif not 0<source.stat().st_size<=256*1024*1024:result['errors'].append(clip['id']+': source exceeds 256 MiB')
        if not any(c['role'] in ('walk','run') for c in spec['clips']):result['warnings'].append('No locomotion clips: this graph is stationary.')
        if not any(c['role']=='attack' for c in spec['clips']):result['warnings'].append('No melee attacks: use a non-combat AI or add attack clips.')
        result['warnings'].append('Native graph generation does not establish navigation, attack damage, appearance or physics in game.')
        result['ok']=not result['errors']
    except (ValueError,OSError,KeyError,TypeError) as error:result['errors'].append(str(error))
    return result


def _cancel(stop):
    if stop is not None and stop.is_set():raise InterruptedError('Creature behavior build cancelled between steps')


def _attack_events(path,clip):
    """Edit only annotation arrays; compressed poses and Root curves stay intact."""
    from hkx_annotations import read_annotations,write_annotations,duration
    events=read_annotations(path);seconds=duration(path)
    if 'hit_time' in clip:
        at=float(clip['hit_time'])
        if not 0<=at<seconds:raise ValueError(clip['id']+': hit time must precede the end of the animation')
        replace={'prehitframe','weaponswing','hitframe','attackstop','attackend'}
        kept=[dict(time=e['time'],text=e['text']) for e in events if e['track']==0 and e['text'].casefold() not in replace]
        kept += [dict(time=max(0.,at-.08),text='preHitFrame'),dict(time=max(0.,at-.04),text='weaponSwing'),
            dict(time=at,text='HitFrame'),dict(time=min(seconds-.001,at+.2),text='attackStop'),dict(time=max(0.,seconds-.01),text='AttackEnd')]
        write_annotations(path,kept);events=read_annotations(path)
    hits=[e['time'] for e in events if e['text'].casefold()=='hitframe']
    if not hits:raise ValueError(clip['id']+': add a hit time or author a HitFrame annotation')
    return hits


def _states(spec,bundle,rig):
    from validate_hkx import validate
    from root_motion import read_root_motion
    from hkx_annotations import read_annotations
    states=[];events=[];reports={}
    for clip in spec['clips']:
        source=bundle/'Animations'/(clip['id']+'.hkx')
        report=validate(source,rig['bones'],skeleton_name=rig['bones'][0])
        if not report['valid']:raise ValueError(clip['id']+': '+'; '.join(report['errors']))
        motion=read_root_motion(source);moving=motion.get('path_length',motion['distance'])>.01 or abs(motion['yaw_radians'])>.001
        if clip['role'] in ('walk','run') and (not motion['present'] or motion['displacement'][1]<=.01):
            raise ValueError(clip['id']+': walking/running requires forward +Y Root travel; cycling legs in place leaves animation-driven movement stationary')
        if clip['role']=='idle' and moving:raise ValueError('Idle must remain in place; remove its Root travel')
        annotations=read_annotations(source)
        if clip['role']=='attack':
            hits=[e['time'] for e in annotations if e['text'].casefold()=='hitframe']
            if not hits:raise ValueError(clip['id']+': attack has no HitFrame')
            if 'hit_time' in clip and (len(hits)!=1 or abs(hits[0]-clip['hit_time'])>.0001):raise ValueError('Attack hit timing differs from its behavior settings')
        for item in annotations:
            text=item['text']
            if not text or len(text.encode('utf-8'))>255 or any(ord(c)<32 for c in text):raise ValueError('Invalid animation event text')
            if text not in events:events.append(text)
        states.append(dict(clip,filename='Animations\\'+clip['id']+'.hkx',duration=report['duration'],moving=moving))
        reports[clip['id']]=dict(report,motion={k:v for k,v in motion.items() if k!='samples'},annotations=annotations)
    return states,events,reports


def _documents(tools,actor,rig,physics,states,events):
    templates=Templates(tools['resources'],tools['jar']);graphs=creature_graphs(templates,actor,states,events)
    character,project=descriptors(templates,actor,rig,[s['filename'] for s in states],actor+'Core',actor+'Root',explicit_files=True)
    strings=character.find('.//hkobject[@class="hkbCharacterStringData"]')
    param(strings,'ragdollName').text='CharacterAssets\\Skeleton.hkx'
    data=character.find('.//hkobject[@class="hkbCharacterData"]')
    shape=data.find('.//hkobject[@class="hkbShapeSetup"]')
    if shape is None:raise ValueError('Native character controller template is missing')
    def real(value):return str(struct.unpack('<f',struct.pack('<f',value/69.99125))[0])
    param(shape,'capsuleHeight').text=real(physics['controller']['height'])
    param(shape,'capsuleRadius').text=real(physics['controller']['radius'])
    documents={'Behaviors/'+actor+'Root.hkx':graphs['root'],'Behaviors/'+actor+'Core.hkx':graphs['core'],
        'Characters/'+actor+'Character.hkx':character,actor+'Project.hkx':project}
    return templates,graphs,documents


def _native(receipt,profile_path,physics_path):
    from native_rig import audit
    receipt=Path(receipt).resolve();value=_load(receipt)
    if Path(value['profile']).resolve()!=Path(profile_path).resolve() or Path(value['spec']).resolve()!=Path(physics_path).resolve():
        raise ValueError('Native skeleton uses another profile or physics specification')
    result=audit(receipt)
    if not result['ok']:raise ValueError('Native skeleton is not current: '+'; '.join(result['errors']))
    return receipt


def _input_paths(spec_path,profile_path,physics_path,native_path,tools):
    from pipeline import load_config
    config=load_config();root=Path(__file__).resolve().parent
    result=[*sources(spec_path),Path(profile_path).resolve(),Path(physics_path).resolve(),Path(native_path).resolve()]
    rig=read_profile(profile_path)
    if rig.get('reference_path'):
        reference=Path(rig['reference_path'])
        result.append((reference if reference.is_absolute() else Path(profile_path).parent/reference).resolve())
    result += [root/name for name in ('creature_behavior.py','behavior_xml.py','behavior_pipeline.py','pipeline.py','root_motion.py','hkx_annotations.py','validate_hkx.py','config.json')]
    result += [Path(tools[k]) for k in ('java','jar','reader')]
    result += [Path(config[k]) for k in ('hct','fbx_importer','fbx_converter','hko_template')]
    return list(dict.fromkeys(result))


def build(spec_path,profile_path,physics_spec_path,native_rig_receipt,actor,output,emit=print,stop=None):
    """Build into a fresh private folder. No game files or activation are changed."""
    actor=identifier(actor);output=Path(output).resolve();profile_path=Path(profile_path).resolve();physics_path=Path(physics_spec_path).resolve();spec_path=Path(spec_path).resolve()
    if output.exists():raise FileExistsError('Choose a fresh creature behavior output folder')
    if output.is_relative_to((game_directory()/'Data').resolve()):raise ValueError('Creature behavior output must be outside live Data')
    audit=check(spec_path,profile_path)
    if not audit['ok']:raise ValueError('; '.join(audit['errors']))
    _cancel(stop);rig=read_profile(profile_path);physics=physics_spec(physics_path,rig);native=_native(native_rig_receipt,profile_path,physics_path);tools=tools_config()
    paths=_input_paths(spec_path,profile_path,physics_path,native,tools)
    if any(p.is_relative_to(output) for p in paths):raise ValueError('Behavior output overlaps an authoring source')
    inputs={str(p):digest(p) for p in paths};spec=read_spec(spec_path)
    output.mkdir(parents=True);bundle=output/'Data/Meshes/Actors'/actor;bundle.mkdir(parents=True)
    converted=output/'converted';converted.mkdir();proof=output/'graph-authoring';proof.mkdir()
    results=[]
    for clip in spec['clips']:
        _cancel(stop);emit('Preparing '+clip['role']+': '+clip['id']);target=converted/(clip['id']+'.hkx')
        if Path(clip['source']).suffix.lower()=='.fbx':
            from pipeline import convert
            convert(clip['source'],target,str(profile_path),True,emit,motion='in_place' if clip['role'] in ('idle','death') else 'planar',retarget=True)
        else:shutil.copyfile(clip['source'],target)
        destination=bundle/'Animations'/target.name;write(destination,target.read_bytes())
        if clip['role']=='attack':_attack_events(destination,clip)
        results.append(dict(clip=target.name,path='Animations/'+target.name,status='converted',role=clip['role'],source=clip['source']))
    for name in ('Skeleton.hkx','Skeleton.nif'):write(bundle/'CharacterAssets'/name,(native.parent/name).read_bytes())
    states,event_names,animation_checks=_states(spec,bundle,rig)
    templates,graphs,documents=_documents(tools,actor,rig,physics,states,event_names);tools['schemas']=templates.schemas
    packed={}
    for relative,document in documents.items():
        _cancel(stop);source=proof/(Path(relative).stem+'.xml');save(document,source)
        emit('Packing native creature graph '+Path(relative).name);packed[relative]=pack_verified(source,tools,proof)
        write(bundle/relative,source.with_suffix('.hkx').read_bytes())
    for path in [*templates.sources,Path(tools['resources'])/'Files/CharacterController.xml']:
        inputs[str(path)]=digest(path)
    if any(digest(p)!=sha for p,sha in inputs.items()):raise ValueError('Behavior sources/tools changed while building')
    runtime={p.relative_to(bundle).as_posix():digest(p) for p in bundle.rglob('*') if p.is_file()}
    report=output/'creature-behavior.json'
    result=dict(kind='authored_creature_behavior',version=VERSION,ok=True,report=str(report),actor=actor,folder=str(bundle),profile=str(profile_path),spec=str(spec_path),physics=str(physics_path),native_rig=str(native),
        inputs=inputs,runtime_files=runtime,results=results,states=states,events=graphs['events'],variables=graphs['variables'],
        attacks=[dict(id=s['id'],event=s['event'],clip=s['filename'],hit_time=s.get('hit_time')) for s in states if s['role']=='attack'],
        project_relative='Actors\\'+actor+'\\'+actor+'Project.hkx',root_relative='Actors\\'+actor+'\\Behaviors\\'+actor+'Root.hkx',core_relative='Actors\\'+actor+'\\Behaviors\\'+actor+'Core.hkx',
        packed=packed,animation_checks=animation_checks,files={str(p):digest(p) for p in output.rglob('*') if p.is_file()},gameplay_verified=False,
        scope='Native event-driven walking/turning, melee attacks and ragdoll lifecycle; arbitrary animation bone names. Flying, swimming, furniture, weapons and advanced hit reactions need their own graph features.')
    write(report,(json.dumps(result,indent=2)+'\n').encode());return result


def verify(receipt):
    """Re-decode current runtime graphs against current spec; do not trust flags."""
    path=Path(receipt['report'] if isinstance(receipt,dict) else receipt).resolve();value=_load(path)
    if value.get('kind')!='authored_creature_behavior' or value.get('version')!=VERSION:raise ValueError('Unsupported creature behavior receipt')
    actor=identifier(value['actor']);bundle=path.parent/'Data/Meshes/Actors'/actor
    if bundle.resolve()!=Path(value['folder']).resolve():raise ValueError('Behavior bundle was redirected')
    for filename,sha in value['inputs'].items():
        if digest(filename)!=sha:raise ValueError('Creature behavior input changed: '+filename)
    for filename,sha in value['files'].items():
        source=Path(filename).resolve()
        if not source.is_relative_to(path.parent) or source==path or digest(source)!=sha:raise ValueError('Creature behavior output changed or escaped its bundle')
    runtime={p.relative_to(bundle).as_posix():digest(p) for p in bundle.rglob('*') if p.is_file()}
    if runtime!=value['runtime_files']:raise ValueError('Creature behavior runtime inventory changed')
    profile_path=Path(value['profile']);physics_path=Path(value['physics']);rig=read_profile(profile_path);physics=physics_spec(physics_path,rig)
    native=_native(value['native_rig'],profile_path,physics_path)
    for name in ('Skeleton.hkx','Skeleton.nif'):
        if digest(bundle/'CharacterAssets'/name)!=digest(native.parent/name):raise ValueError('Behavior uses a different native skeleton')
    spec=read_spec(value['spec']);states,events,_=_states(spec,bundle,rig);tools=tools_config();templates,graphs,documents=_documents(tools,actor,rig,physics,states,events)
    required=[str(p) for p in _input_paths(value['spec'],profile_path,physics_path,native,tools)]
    required += [str(p) for p in [*templates.sources,Path(tools['resources'])/'Files/CharacterController.xml']]
    if set(required)!=set(value['inputs']):raise ValueError('Behavior receipt omits required source identities')
    attacks=[dict(id=s['id'],event=s['event'],clip=s['filename'],hit_time=s.get('hit_time')) for s in states if s['role']=='attack']
    expected_runtime={*documents,'CharacterAssets/Skeleton.hkx','CharacterAssets/Skeleton.nif',*('Animations/'+s['id']+'.hkx' for s in states)}
    if set(runtime)!=expected_runtime:raise ValueError('Behavior runtime bundle has missing or unexpected assets')
    for key,expected in {'project_relative':'Actors\\'+actor+'\\'+actor+'Project.hkx',
        'root_relative':'Actors\\'+actor+'\\Behaviors\\'+actor+'Root.hkx','core_relative':'Actors\\'+actor+'\\Behaviors\\'+actor+'Core.hkx',
        'events':graphs['events'],'variables':graphs['variables'],'states':states,'attacks':attacks}.items():
        if value.get(key)!=expected:raise ValueError('Behavior '+key+' contract differs from source')
    with tempfile.TemporaryDirectory(prefix='fap-creature-graph-audit-') as tmp:
        scratch=Path(tmp)
        for i,(relative,expected) in enumerate(documents.items()):
            source=scratch/(str(i)+'.hkx');write(source,(bundle/relative).read_bytes());invoke([tools['java'],'-jar',tools['jar'],'unpack',source],scratch,'unpack-'+str(i))
            current=ET.parse(source.with_suffix('.xml')).getroot()
            if canonical(current,templates.schemas)!=canonical(expected,templates.schemas):raise ValueError('Native creature graph no longer matches its authored behavior: '+relative)
    return value
