"""Create staged FO4 root/core subgraphs, character/project files and x64 HKX."""
from pathlib import Path,PureWindowsPath
from copy import deepcopy
import argparse,json,math,re,shutil,struct,subprocess,time,uuid,xml.etree.ElementTree as ET
from pipeline import ROOT,load_config,profile_data
from installation import digest,transact,write
from validate_hkx import validate as validate_animation,load_reader
from root_motion import read_root_motion
from behavior_xml import Templates,Document,param,set_value,references,build_graph,save,validate,canonical
from pipeline import game_directory
GAME=game_directory()
DEFAULT_RESOURCES=Path.home()/'Downloads/New Creatures Behavior and Implementation Tutorial-56676-1-00-1639800561/New Creature Tutorial'

def tools_config():
    config=load_config();resources=Path(config.get('behavior_resources',DEFAULT_RESOURCES))
    java=Path(config.get('java',r'C:\Program Files\Java\jdk-24\bin\java.exe'))
    jar=Path(config.get('hkxpack',resources/'Files/HKX Pack/hkxpack-cli.jar'))
    for path in (java,jar,resources/'Samples/ExampleRootBehavior.xml'):
        if not path.is_file():raise FileNotFoundError('Missing behavior tool/resource: '+str(path))
    return {'java':java,'jar':jar,'resources':resources,'reader':config['pynifly_reader']}

def identifier(value):
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,47}',value):raise ValueError('Use letters, digits and underscores, beginning with a letter (48 max)')
    return value

def safe_relative(value):
    path=PureWindowsPath(value)
    if path.is_absolute() or path.drive or '..' in path.parts or ':' in str(path) or not path.parts:raise ValueError('Unsafe asset path: '+str(value))
    return Path(*path.parts)

def pack_header(path):
    raw=Path(path).read_bytes()
    if len(raw)<64 or raw[:8]!=bytes.fromhex('57e0e05710c0c010') or struct.unpack_from('<I',raw,12)[0]!=11 or raw[16:18]!=b'\x08\x01' or raw[40:56].split(b'\0')[0]!=b'hk_2014.1.0-r1':
        raise ValueError('Expected FO4 little-endian x64 Havok 2014 packfile: '+str(path))
    return {'bytes':len(raw),'sha256':digest(path),'pointer_size':8,'version':'hk_2014.1.0-r1'}

def invoke(command,work,label,timeout=90):
    result=subprocess.run([str(v) for v in command],cwd=work,capture_output=True,text=True,errors='replace',timeout=timeout,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    log=Path(work)/(label+'.log');log.write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
    if result.returncode:raise RuntimeError(label+' failed ('+str(result.returncode)+'): '+str(log))
    return log

def pack_verified(source,tools,work):
    source=Path(source);original=ET.parse(source).getroot();original_report=validate(original)
    invoke([tools['java'],'-jar',tools['jar'],'pack',source],work,source.stem+'-pack')
    packed=source.with_suffix('.hkx');header=pack_header(packed)
    check=Path(work)/'readback'/source.stem;check.mkdir(parents=True,exist_ok=True)
    copied=check/packed.name;shutil.copyfile(packed,copied)
    invoke([tools['java'],'-jar',tools['jar'],'unpack',copied],check,'unpack')
    decoded=ET.parse(copied.with_suffix('.xml')).getroot();readback=validate(decoded)
    if canonical(original,tools.get('schemas'))!=canonical(decoded,tools.get('schemas')):raise ValueError('Packed behavior changed during round trip: '+str(source))
    return {**header,**readback,'readback_xml':str(copied.with_suffix('.xml')),'semantic_roundtrip':True}

def descriptors(templates,name,profile,animations,core_name,root_name,explicit_files=False):
    doc=Document(templates)
    mirror=doc.new('hkbMirroredSkeletonInfo');references(mirror,'bonePairMap',[str(i) for i in range(len(profile['bones']))])
    references(mirror,'partitionPairMap',[])
    strings=doc.new('hkbCharacterStringData',name=name+'Character',rigName=r'CharacterAssets\Skeleton.hkx',ragdollName='',
        behaviorFilename='Behaviors\\'+root_name+'.hkx',skinNames=[],boneAttachmentNames=[],retargetingSkeletonMapperFilenames=[],
        animationBundleFilenameData=[],characterPropertyNames=[],lodNames=[],mirroredSyncPointSubstringsA=[],mirroredSyncPointSubstringsB=[])
    bundle=ET.Element('hkobject');set_value(bundle,'bundleName','');set_value(bundle,'assetNames',animations)
    set_value(strings,'animationBundleNameData',[bundle])
    if explicit_files:
        filenames=ET.Element('hkobject');set_value(filenames,'bundleName','');set_value(filenames,'assetNames',animations)
        set_value(strings,'animationBundleFilenameData',[filenames])
    else:set_value(strings,'animationBundleFilenameData',[])
    initial=doc.new('hkbVariableValueSet',wordVariableValues=[],quadVariableValues=[],variantVariableValues=[])
    data=doc.new('hkbCharacterData',modelUpMS='(0 0 1 0)',modelForwardMS='(0 1 0 0)',modelRightMS='(1 0 0 0)',
        characterPropertyInfos=[],characterPropertyValues=initial.get('name'),footIkDriverInfo='null',handIkDriverInfo='null',aiControlDriverInfo='null',
        stringData=strings.get('name'),mirroredSkeletonInfo=mirror.get('name'),boneAttachmentBoneIndices=[],boneAttachmentTransforms=[],numBonesPerLod=[],scale=1)
    controller=param(data,'characterControllerSetup');data.remove(controller);data.insert(0,deepcopy(templates.controller))
    character=doc.finish(data,'hkbCharacterData')
    project=Document(templates)
    names=project.new('hkbProjectStringData',animationFilenames=animations if explicit_files else [],behaviorFilenames=['Behaviors\\'+root_name+'.hkx','Behaviors\\'+core_name+'.hkx'] if explicit_files else [],
        characterFilenames=['Characters\\'+name+'Character.hkx'],eventNames=[])
    root=project.new('hkbProjectData',worldUpWS='(0 0 1 0)',stringData=names.get('name'),defaultEventMode=2)
    return character,project.finish(root,'hkbProjectData')

def read_project(path):
    path=Path(path).resolve();config=json.loads(path.read_text(encoding='utf-8-sig'));identifier(config['id'])
    def resolve(value):
        p=Path(value);return p.resolve() if p.is_absolute() else (path.parent/p).resolve()
    config['output']=str(resolve(config.get('output','../behavior-projects/'+config['id'])))
    profile_name=config.get('profile','human_third')
    if Path(profile_name).suffix.lower()=='.json':profile_name=str(resolve(profile_name))
    config['profile']=profile_name;profile=profile_data(profile_name);states=config.get('states',[])
    facing=config.get('test_yaw_degrees')
    if facing is not None and (isinstance(facing,bool) or not isinstance(facing,(int,float)) or not math.isfinite(facing)):raise ValueError('Test facing must be a finite angle in degrees')
    config['entry_mode']=config.get('entry_mode','subgraph')
    if config['entry_mode'] not in ('subgraph','linked','direct'):raise ValueError('entry_mode must be subgraph, linked or direct')
    for option in ('probe_annotations','probe_triggers','explicit_file_bindings'):
        if not isinstance(config.get(option,False),bool):raise ValueError(option+' must be a boolean')
    seconds=config.get('probe_seconds',75)
    if isinstance(seconds,bool) or not isinstance(seconds,(int,float)) or not math.isfinite(seconds) or not 15<=seconds<=600:raise ValueError('probe_seconds must be 15 to 600 seconds')
    timeout=config.get('ck_timeout_seconds',120)
    if isinstance(timeout,bool) or not isinstance(timeout,(int,float)) or not math.isfinite(timeout) or not 15<=timeout<=900:raise ValueError('ck_timeout_seconds must be 15 to 900 seconds')
    if not 1<=len(states)<=128:raise ValueError('Supply 1 to 128 states, with the default first')
    names=[];events=[]
    for state in states:
        names.append(identifier(state['name']));events.append(identifier(state.get('event','FAP_'+state['name'])))
        state['event']=events[-1];state['animation']=str(resolve(state['animation']))
        if state['event'].startswith(('FAP_Entered_','FAP_Clip_','FAP_Progress_','_FAP_FINISHED_')):raise ValueError('Event uses a reserved generated prefix')
        state['entered_event']='FAP_Entered_'+state['name']
        for flag in ('loop','dynamic_idle','allow_rotation','reset_actor'):
            if flag in state and not isinstance(state[flag],bool):raise ValueError(flag+' must be a boolean')
        state['motion']=state.get('motion','in_place')
        if state.get('root_motion','in_place') not in ('in_place','planar','full'):raise ValueError('root_motion must be in_place, planar or full')
        if state['motion'] not in ('in_place','animation_driven','graph_driven'):raise ValueError('Unknown movement policy')
        if not math.isfinite(float(state.get('speed',1))) or float(state.get('speed',1))<=0:raise ValueError('Playback speed must be finite and positive')
        if state.get('dynamic_idle') and state['motion']!='in_place':raise ValueError('Dynamic Idle fallback must be in place')
    if len(set(n.lower() for n in names))!=len(names) or len(set(e.lower() for e in events))!=len(events):raise ValueError('State names and events must be unique')
    for state in states:
        state['transitions']=[]
        if not isinstance(state.get('external_entry',True),bool):raise ValueError('external_entry must be boolean')
    seen_transitions=set()
    for edge in config.get('transitions',[]):
        if set(edge)!={'from','to','event'} or edge['from'] not in names or edge['to'] not in names:
            raise ValueError('Transitions require existing from/to states and an event')
        identifier(edge['event'])
        if edge['event'].startswith(('FAP_Entered_','FAP_Clip_','FAP_Progress_','_FAP_FINISHED_')):raise ValueError('Transition uses a reserved event')
        signature=(edge['from'],edge['event'])
        if signature in seen_transitions:raise ValueError('A state/event pair has more than one destination')
        seen_transitions.add(signature)
        state=next(s for s in states if s['name']==edge['from']);state['transitions'].append({'to':edge['to'],'event':edge['event']})
        if edge['event'] not in events:events.append(edge['event'])
    for state in states:
        events.append(state['entered_event'])
        if config.get('probe_annotations'):
            state['clip_event']='FAP_Clip_'+state['name'];events.append(state['clip_event'])
        if config.get('probe_triggers'):
            state['progress_event']='FAP_Progress_'+state['name'];events.append(state['progress_event'])
        if state.get('return_to'):
            if state['return_to'] not in names or state.get('loop',True):raise ValueError('A returning state must be single-play and target an existing state')
            state['finished_event']='_FAP_FINISHED_'+state['name'];events.append(state['finished_event'])
        if state.get('reset_actor') and not state.get('return_to'):raise ValueError('Reset actor requires a single-play clip with a return state')
    variables={'bGraphDriven':False,'bAnimationDriven':False,'bAllowRotation':False,'bEquipOk':True,'IsAttackReady':False,
               'Speed':0.0,'SpeedSmoothed':0.0,'TurnDeltaSmoothed':0.0,'iState':0,'weaponSpeedMult':1.0}
    for name,value in config.get('variables',{}).items():
        identifier(name)
        if name in variables and type(value)!=type(variables[name]):raise ValueError('Built-in variable type cannot change: '+name)
        if not isinstance(value,(bool,int,float)) or not math.isfinite(float(value)):raise ValueError('Expected a finite scalar variable')
        if isinstance(value,int) and not -2147483648<=value<=2147483647:raise ValueError('Integer variable exceeds signed 32-bit range')
        if isinstance(value,float) and abs(value)>1e6:raise ValueError('Real variable exceeds configured bounds of +/- 1,000,000')
        variables[name]=value
    blend=float(config.get('blend_seconds',.15))
    if not math.isfinite(blend) or not 0<=blend<=10:raise ValueError('Blend time must be 0 to 10 seconds')
    config.update(events=events,variables=variables,blend_seconds=blend)
    return config,profile

def build(path,emit=print):
    path=Path(path).resolve();config,profile=read_project(path);tools=tools_config();name=config['id']
    output=Path(config['output']);output.mkdir(parents=True,exist_ok=True)
    work=output/'builds'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]);work.mkdir(parents=True)
    bundle=work/'Data/Meshes/Actors'/name
    for folder in ('Animations','Behaviors','Characters','CharacterAssets'):(bundle/folder).mkdir(parents=True)
    receipt={'id':name,'state':'building','config':str(path),'config_sha256':digest(path),'work':str(work),'bundle':str(bundle),
        'profile':config['profile'],'entry_mode':config['entry_mode'],'test_yaw_degrees':config.get('test_yaw_degrees'),'events':config['events'],'states':config['states'],'variables':config['variables'],
        'gameplay_verified':False,'ck_verified':False,'files':{},'packed':{},
        'linkage':{'subgraph':'Native BSBehaviorGraphSwapGenerator (MT slot userData=1); RACE SGNM/SAPT/SRAF selects the generated core. Experimental selector.',
                   'linked':'Root state machine directly references the separate core through hkbBehaviorReferenceGenerator.',
                   'direct':'Diagnostic state machine in the root graph.'}[config['entry_mode']]}
    try:
        reader=load_reader(tools['reader']);skeleton=Path(profile['reference_path']);pack_header(skeleton)
        actual=reader.load_fo4_skeleton(str(skeleton))
        if actual.bones!=profile['bones'] or actual.parents!=profile['parents']:raise ValueError('Profile and source skeleton no longer match')
        shutil.copyfile(skeleton,bundle/'CharacterAssets/Skeleton.hkx')
        for state in config['states']:
            report=validate_animation(state['animation'],profile['bones'],reader_path=tools['reader'],skeleton_name=profile['bones'][0])
            if not report['valid']:raise ValueError(state['name']+': '+ '; '.join(report['errors']))
            motion=read_root_motion(state['animation'],reader_path=tools['reader'])
            moving=motion['present'] and (motion.get('path_length',motion['distance'])>.01 or any(abs(s[3]-motion['samples'][0][3])>.001 for s in motion['samples']))
            if moving and state['motion']=='in_place':raise ValueError('Traveling clip requires an explicit driven policy: '+state['name'])
            state['filename']='Animations\\'+state['name']+'.hkx';shutil.copyfile(state['animation'],bundle/safe_relative(state['filename']))
            if state.get('clip_event'):
                if motion['present'] and any(abs(value)>.001 for sample in motion['samples'] for value in sample):raise ValueError('Probe annotation rewriting does not preserve extracted motion; disable probe_annotations for traveling clips')
                clip=bundle/safe_relative(state['filename']);animation=reader.load_fo4_animation(str(clip))
                animation.annotations.append(reader.Annotation(time=min(.2,animation.duration/2),text=state['clip_event']))
                reader.write_fo4_animation(str(clip),animation)
                checked=validate_animation(clip,profile['bones'],reader_path=tools['reader'],skeleton_name=profile['bones'][0])
                if not checked['valid']:raise ValueError('Annotated clip failed readback: '+state['name'])
                decoded=reader.load_fo4_animation(str(clip))
                for before,after in zip(animation.tracks,decoded.tracks):
                    for channel in ('translations','rotations','scales'):
                        if max(abs(a-b) for x,y in zip(getattr(before,channel),getattr(after,channel)) for a,b in zip(x,y))>.001:
                            raise ValueError('Annotation rewrite changed pose samples: '+state['name'])
            state['duration']=report['duration'];state['source_sha256']=digest(state['animation'])
            state['motion_reference']={key:motion[key] for key in ('present','displacement','distance','path_length','yaw_degrees') if key in motion}
            yaw_deltas=[math.degrees(b[3]-a[3]) for a,b in zip(motion.get('samples',[]),motion.get('samples',[])[1:])]
            state['motion_reference']['turn_magnitudes_degrees']=sorted([sum(max(0,d) for d in yaw_deltas),-sum(min(0,d) for d in yaw_deltas)])
        templates=Templates(tools['resources'],tools['jar']);tools['schemas']=templates.schemas;root_name=name+'Root';core_name=name+'Core'
        core=build_graph(templates,core_name,config['states'],config['events'],config['variables'],blend=config['blend_seconds'])
        if config['entry_mode']=='direct':root=build_graph(templates,root_name,config['states'],config['events'],config['variables'],blend=config['blend_seconds'])
        else:root=build_graph(templates,root_name,[],config['events'],config['variables'],swap_only=True,
            root_reference='Behaviors\\'+core_name+'.hkx' if config['entry_mode']=='linked' else None,reference_only=config['entry_mode']=='linked')
        if config['entry_mode']=='direct':receipt['linkage']='Direct state-machine root, for comparison against native RACE subgraph selection. This mode does not use a subgraph.'
        elif config['entry_mode']=='linked':receipt['linkage']='Explicit hkbBehaviorReferenceGenerator core beneath the root state machine; root events forward into the linked core. Native automatic MT selection is a separate check.'
        character,project=descriptors(templates,name,profile,[s['filename'] for s in config['states']],core_name,root_name,explicit_files=config.get('explicit_file_bindings',False))
        documents={bundle/'Behaviors'/(core_name+'.xml'):core,bundle/'Behaviors'/(root_name+'.xml'):root,
                   bundle/'Characters'/(name+'Character.xml'):character,bundle/(name+'Project.xml'):project}
        for target,tree in documents.items():
            save(tree,target);emit('Packing and checking '+target.name)
            receipt['packed'][str(target.with_suffix('.hkx').relative_to(bundle))]=pack_verified(target,tools,work)
        receipt['tools']={k:{'path':str(v),'sha256':digest(v)} for k,v in tools.items() if k in ('java','jar','reader')}
        receipt['templates']={str(p):digest(p) for p in templates.sources}
        receipt['templates'][str(tools['resources']/'Files/CharacterController.xml')]=digest(tools['resources']/'Files/CharacterController.xml')
        receipt['project_relative']='Actors\\'+name+'\\'+name+'Project.hkx'
        receipt['root_relative']='Actors\\'+name+'\\Behaviors\\'+root_name+'.hkx'
        receipt['core_relative']='Actors\\'+name+'\\Behaviors\\'+core_name+'.hkx'
        for file in bundle.rglob('*.hkx'):receipt['files'][str(file.relative_to(work/'Data'))]=digest(file)
        receipt['state']='validated'
        (output/'latest-build.json').write_text(json.dumps(receipt,indent=2))
        emit('Validated subgraph bundle: '+str(bundle));return receipt
    except BaseException as error:
        receipt.update(state='failed',error=str(error));raise
    finally:write(work/'build.json',json.dumps(receipt,indent=2).encode())

def install(receipt_path):
    from test_session import running_games
    if running_games():raise RuntimeError('Close Fallout 4 before publishing behavior files')
    path=Path(receipt_path).resolve();receipt=json.loads(path.read_text());name=identifier(receipt['id'])
    if receipt['state']!='validated':raise ValueError('Build is not validated')
    work=Path(receipt['work']);prefix=Path('Meshes/Actors')/name;changes={}
    registry=ROOT/'behavior-installs'/(name+'.json');old=json.loads(registry.read_text()) if registry.exists() else {'files':{}}
    for relative,expected in receipt['files'].items():
        rel=safe_relative(relative)
        if not rel.is_relative_to(prefix) or rel.suffix.lower()!='.hkx':raise ValueError('File is outside this behavior project')
        source=work/'Data'/rel;target=GAME/'Data'/rel
        if digest(source)!=expected:raise ValueError('Staged asset changed: '+str(source))
        if target.exists() and digest(target)!=old['files'].get(relative):raise ValueError('Existing behavior asset is not an unchanged file owned by this publisher: '+str(target))
        changes[target]=source.read_bytes()
    changes[registry]=json.dumps({'files':receipt['files'],'build':str(path)},indent=2).encode()
    result=transact(changes,label='Publish behavior '+name)
    return {'transaction':result,'project':receipt['project_relative'],'note':'Files published. Race/condition/action registration and AnimTextData are separate steps.','gameplay_verified':False}

def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    create=sub.add_parser('build');create.add_argument('project',type=Path)
    publish=sub.add_parser('publish');publish.add_argument('receipt',type=Path)
    args=parser.parse_args();print(json.dumps(build(args.project) if args.command=='build' else install(args.receipt),indent=2))
if __name__=='__main__':main()
