"""Stage a dedicated human demonstration Race, event Idles and test actor.

RACE subgraph fields follow TES5Edit's FO4 definitions. This is an animation
probe, not a combat-ready replacement for the complete human behavior graph.
"""
from pathlib import Path
import argparse,hashlib,json,math,re,struct,subprocess,time,uuid
from behavior_pipeline import GAME,ROOT,identifier,safe_relative
from installation import digest,transact,enabled_lists,write
from game_test.plugin_records import Record,records,sub,packed,group,zstr,replace_subs
from publishing import string,prop

SCHEMA='https://github.com/TES5Edit/TES5Edit/blob/dev-4.1.6/Core/wbDefinitionsFO4.pas'
SUBGRAPH_FIELDS={b'SRAC',b'SADD',b'SAKD',b'SGNM',b'SAPT',b'STKD',b'SRAF'}

def race_payload(source,name,project,core):
    """Keep vanilla physics/appearance; replace both project slots and inheritance."""
    output=[];body=False;projects=0;inserted=False
    for sig,data in source.subs():
        if sig in SUBGRAPH_FIELDS:continue
        if sig==b'EDID':data=zstr(name+'Race')
        elif sig==b'FULL':data=zstr(name+' animation probe')
        elif sig==b'DESC':data=zstr('Dedicated behavior test race')
        elif sig==b'NAM3':body=True
        elif body and sig==b'MODL':data=zstr(project);projects+=1
        elif body and sig==b'NAM4':body=False
        if sig==b'PTOP' and not inserted:
            output.extend(sub(k,v) for k,v in [(b'RNAM',struct.pack('<I',0x13746)),
                (b'SGNM',zstr(core)),(b'SAPT',zstr('Actors\\'+name+'\\Animations')),
                (b'SRAF',struct.pack('<HH',0,0))]);inserted=True
        # Armor Race lets the dedicated race use the original human armor addons.
        if sig==b'RNAM':continue
        output.append(sub(sig,data))
    if projects!=2 or not inserted:raise ValueError('Unexpected HumanRace schema; no plugin was written')
    return b''.join(output)

def checked_build(path):
    path=Path(path).resolve();build=json.loads(path.read_text())
    if build.get('state')!='validated':raise ValueError('Build a validated subgraph first')
    identifier(build['id'])
    for relative,sha in build['files'].items():
        rel=safe_relative(relative)
        if not rel.is_relative_to(Path('Meshes/Actors')/build['id']):raise ValueError('Unexpected behavior asset path')
        if digest(Path(build['work'])/'Data'/rel)!=sha:raise ValueError('Staged behavior changed; rebuild')
    return path,build

def stage(receipt_path,source_plugin=None,cell_name='FAPAnimationLab'):
    receipt_path,build=checked_build(receipt_path)
    if build['profile']!='human_third':raise ValueError('The test Race reuses human physics and only accepts human_third')
    name=build['id'];source=Path(source_plugin or GAME/'Data/FAPAnimationLab.esp').resolve()
    if source.parent!=GAME/'Data':raise ValueError('Select an installed source plugin')
    selected=list(records(source,{b'TES4',b'CELL',b'NPC_',b'ACHR'}));header=next(r for r in selected if r.signature==b'TES4')
    masters=[v.rstrip(b'\0').decode() for s,v in header.subs() if s==b'MAST']
    if masters!=['Fallout4.esm'] or header.flags&(0x80|0x200):raise ValueError('Test staging requires a regular nonlocalized Fallout4.esm-only source plugin')
    cell=next((r for r in selected if r.signature==b'CELL' and r.editor_id==cell_name),None)
    if not cell or cell.form_id>>24!=1:raise ValueError('Choose a cell defined by the source plugin')
    vanilla=list(records(GAME/'Data/Fallout4.esm',{b'RACE',b'NPC_',b'AACT'}))
    templates={r.form_id:r for r in vanilla if r.form_id in (0x13746,0x1BF0AE)}
    action_forms={r.editor_id:r.form_id for r in vanilla if r.signature==b'AACT'}
    action_ids=[]
    for i,state in enumerate(build['states']):
        if state.get('action') and state['action'] not in action_forms:raise ValueError('Unknown built-in actor action: '+state['action'])
        action_ids.append(action_forms[state['action']] if state.get('action') else 0x02000900+i)
    if len(set(action_ids))!=len(action_ids):raise ValueError('Use a different actor action for each state')
    race_source=templates[0x13746];npc_source=templates[0x1BF0AE]
    race_id,npc_id,ref_id=0x02000800,0x02000801,0x02000802
    race=Record(b'RACE',race_id,0,race_payload(race_source,name,build['project_relative'],build['core_relative']),race_source.tail)
    # A new NPC base owns the probe script. No existing base or reference is overridden.
    props=[prop('ReportTag',2,name),prop('UseSubgraphs',5,build.get('entry_mode','subgraph')=='subgraph')]
    for key,values in [('Commands',[s['event'] for s in build['states']]),('ResetAfterEvents',[s['finished_event'] for s in build['states'] if s.get('reset_actor')]),('EnteredEvents',[s[k] for s in build['states'] for k in ('entered_event','clip_event','progress_event','finished_event') if s.get(k)])]:
        raw=struct.pack('<I',len(values))+b''.join(string(v) for v in values)
        props.append(string(key)+bytes((12,1))+raw)
    props.append(prop('StepSeconds',4,max(s['duration']/float(s.get('speed',1)) for s in build['states'])+2))
    props.append(prop('TrackPathMotion',5,any(s.get('reset_actor') for s in build['states'])))
    props.append(string('EventIdles')+bytes((11,1))+struct.pack('<I',len(build['states']))+
        b''.join(struct.pack('<HhI',0,-1,0x02000A00+i) for i in range(len(build['states']))))
    props.append(string('EventActions')+bytes((11,1))+struct.pack('<I',len(build['states']))+
        b''.join(struct.pack('<HhI',0,-1,value) for value in action_ids))
    script=string('FAPBehaviorProbe')+b'\0'+struct.pack('<H',len(props))+b''.join(props)
    vmad=struct.pack('<HHH',6,2,1)+script
    acbs=bytearray(dict(npc_source.subs())[b'ACBS']);struct.pack_into('<I',acbs,0,0x12);struct.pack_into('<H',acbs,14,0)
    npc=Record(b'NPC_',npc_id,0,replace_subs(npc_source,{b'EDID':zstr(name+'Actor'),b'FULL':zstr('Subgraph Test Actor'),
        b'RNAM':struct.pack('<I',race_id),b'VMAD':vmad,b'ACBS':bytes(acbs),
        b'AIDT':b'\0'+dict(npc_source.subs())[b'AIDT'][1:]},remove=(b'PKID',b'SNAM',b'COCT',b'CNTO')),npc_source.tail)
    # Reuse an existing actor's safe floor position, shifted aside by 250 units.
    location=next((dict(r.subs())[b'DATA'] for r in selected if r.signature==b'ACHR' and any(
        kind==6 and int.from_bytes(bytes.fromhex(label),'little')==cell.form_id for label,kind in r.groups)),None)
    if location is None:raise ValueError('Selected cell needs an existing actor to establish a safe floor position')
    pose=list(struct.unpack('<6f',location));pose[0]-=250
    if build.get('test_yaw_degrees') is not None:pose[5]=math.radians(build['test_yaw_degrees']%360)
    actor=Record(b'ACHR',ref_id,0x400,sub('EDID',zstr(name+'ActorRef'))+sub('NAME',struct.pack('<I',npc_id))+sub('DATA',struct.pack('<6f',*pose)),cell.tail)
    children=group(struct.pack('<I',cell.form_id),6,group(struct.pack('<I',cell.form_id),8,packed(actor)))
    block=group(struct.pack('<I',(cell.form_id&0xffffff)%10),2,group(struct.pack('<I',(cell.form_id&0xffffff)//10%10),3,packed(cell)+children))
    idles=[];actions=[]
    for i,state in enumerate(build['states']):
        action_id=action_ids[i]
        if not state.get('action'):actions.append(Record(b'AACT',action_id,0,sub('EDID',zstr(name+state['name']+'Action'))+sub('CNAM',b'\0'*4)+sub('TNAM',b'\0'*4),cell.tail))
        idles.append(Record(b'IDLE',0x02000810+i,0,b''.join(sub(k,v) for k,v in [
            ('EDID',zstr(name+state['name']+'Event')),('DNAM',zstr(build['root_relative'] if build.get('entry_mode')=='direct' else build['core_relative'])),('ENAM',zstr(state['event'])),
            ('ANAM',struct.pack('<II',action_id,0)),('DATA',b'\0'*6)]),cell.tail))
        idles.append(Record(b'IDLE',0x02000A00+i,0,b''.join(sub(k,v) for k,v in [
            ('EDID',zstr(name+state['name']+'Manual')),('DNAM',zstr(build['root_relative'])),('ENAM',zstr(state['event'])),
            ('ANAM',b'\0'*8),('DATA',bytes.fromhex('ffff01000000')),
            ('GNAM',zstr('Actors\\'+name+'\\'+state['filename']))]),cell.tail))
    for i,action_id in enumerate((0x2ffa9,0x5704c)):
        idles.append(Record(b'IDLE',0x020008F0+i,0,b''.join(sub(k,v) for k,v in [
            ('EDID',zstr(name+'Initialize'+str(i))),('DNAM',zstr(build['root_relative'] if build.get('entry_mode')=='direct' else build['core_relative'])),('ENAM',zstr(build['states'][0]['event'])),
            ('ANAM',struct.pack('<II',action_id,0)),('DATA',b'\0'*6)]),cell.tail))
    fields=[('HEDR',struct.pack('<fII',1.0,4+len(idles)+len(actions),0xA00+len(build['states']))),('CNAM',zstr('Fallout Animation Pipeline'))]
    masters.append(source.name)
    for master in masters:fields.extend([('MAST',zstr(master)),('DATA',b'\0'*8)])
    out_header=Record(b'TES4',0,0,b''.join(sub(k,v) for k,v in fields),cell.tail)
    output=Path(build['work'])/'registration'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]);output.mkdir(parents=True);plugin=output/(name+'Test.esp')
    plugin.write_bytes(packed(out_header)+group(b'AACT',0,b''.join(packed(r) for r in actions))+group(b'RACE',0,packed(race))+group(b'NPC_',0,packed(npc))+
        group(b'IDLE',0,b''.join(packed(r) for r in idles))+group(b'CELL',0,block))
    readback=list(records(plugin));assert len(readback)==5+len(idles)+len(actions)
    if struct.unpack('<fII',dict(readback[0].subs())[b'HEDR'])[2]<=max(r.form_id&0xffffff for r in readback if r.form_id>>24==2):
        raise ValueError('Plugin next object ID overlaps a generated record')
    for item in readback:item.subs()
    base=GAME/'Data/Scripts/Source/Base';compiler=GAME/'Papyrus Compiler/PapyrusCompiler.exe'
    compiled=subprocess.run([str(compiler),str(ROOT/'FAPBehaviorProbe.psc'),'-f=Institute_Papyrus_Flags.flg','-i='+str(base),'-o='+str(output)],
        cwd=base,capture_output=True,text=True,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    (output/'papyrus.log').write_text(compiled.stdout+'\n'+compiled.stderr)
    if compiled.returncode or not (output/'FAPBehaviorProbe.pex').exists():raise RuntimeError('Probe script failed to compile: '+str(output/'papyrus.log'))
    plan={'build':str(receipt_path),'build_sha256':digest(receipt_path),'id':name,'plugin':str(plugin),'plugin_sha256':digest(plugin),
        'script':str(output/'FAPBehaviorProbe.pex'),'script_sha256':digest(output/'FAPBehaviorProbe.pex'),
        'source_script_sha256':digest(ROOT/'FAPBehaviorProbe.psc'),'source_plugin':str(source),'source_sha256':digest(source),
        'masters':masters,'cell':cell_name,'race':f'{race_id:08X}','actor':f'{npc_id:08X}','reference':f'{ref_id:08X}',
        'position':pose[:3],'schema_source':SCHEMA,'ck_verified':False,'gameplay_verified':False,
        'scope':'Dedicated human test race; no combat, weapon, furniture or full human locomotion support'}
    write(output/'plan.json',json.dumps(plan,indent=2).encode())
    result={**plan,'plan':str(output/'plan.json')};write(Path(build['work']).parents[1]/'latest-test.json',json.dumps(result,indent=2).encode());return result

def checked_plan(path):
    plan=json.loads(Path(path).read_text());_,build=checked_build(plan['build'])
    for file,sha in [(plan['build'],plan['build_sha256']),(plan['plugin'],plan['plugin_sha256']),
        (plan['script'],plan['script_sha256']),(plan['source_plugin'],plan['source_sha256']),
        (ROOT/'FAPBehaviorProbe.psc',plan['source_script_sha256'])]:
        if digest(file)!=sha:raise ValueError('Test plan input changed: '+str(file))
    if plan['id']!=build['id']:raise ValueError('Test plan and build identifier differ')
    return plan,build

def install(path,metadata_path=None):
    from test_session import running_games
    if running_games():raise RuntimeError('Close Fallout 4 before publishing')
    plan,build=checked_plan(path);name=identifier(plan['id']);changes={}
    if not metadata_path:raise ValueError('Select validated CK metadata before publication. Use the sandbox probe for experimental builds.')
    from behavior_ck import coverage
    metadata=json.loads(Path(metadata_path).read_text());meta_root=Path(metadata['work'])/'Data'
    if metadata.get('exit_code')!=0 or digest(path)!=metadata['plan_sha256'] or not coverage(meta_root,build)['complete']:
        raise ValueError('CK metadata is stale or has incomplete state/event coverage. The test remains staged; inspect the metadata report and sandbox probe.')
    evidence=Path(metadata_path).parent/'runtime-probe.json'
    runtime=json.loads(evidence.read_text()) if evidence.is_file() else {}
    if (runtime.get('metadata_sha256')!=digest(metadata_path) or runtime.get('plan_sha256')!=digest(path)
        or not runtime.get('profile_restored') or not runtime.get('state_transitions_verified')
        or not runtime.get('automatic_returns_verified')
        or (any(s.get('reset_actor') for s in build['states']) and not runtime.get('path_evidence',{}).get('verified'))
        or not (runtime.get('all_clips_observed') or runtime.get('all_clip_clocks_observed'))):
        raise ValueError('Run Build & test with this exact bundle first. Publication requires fresh state and clip-playback evidence; visual review is still separate.')
    offset_names=[]
    for relative,info in metadata['outputs'].items():
        rel=safe_relative(relative)
        if not rel.is_relative_to(Path('Meshes/AnimTextData')):raise ValueError('Unexpected metadata destination')
        source=meta_root/rel
        if digest(source)!=info['sha256']:raise ValueError('Generated metadata changed')
        raw=source.read_bytes()
        if ('Actors\\'+name+'\\').encode().lower() in raw.lower() or rel.name=='ResolvedSyncAnimData'+Path(plan['plugin']).stem+'.txt':
            changes[GAME/'Data'/rel]=raw
            if rel.parent.name=='AnimationOffsets':offset_names.append(rel.name)
    for rel in build['files']:
        relative=safe_relative(rel);changes[GAME/'Data'/relative]=(Path(build['work'])/'Data'/relative).read_bytes()
    changes[GAME/'Data'/Path(plan['plugin']).name]=Path(plan['plugin']).read_bytes()
    changes[GAME/'Data/Scripts/FAPBehaviorProbe.pex']=Path(plan['script']).read_bytes()
    changes[GAME/'Data/Scripts/Source/User/FAPBehaviorProbe.psc']=(ROOT/'FAPBehaviorProbe.psc').read_bytes()
    registry=ROOT/'behavior-installs'/(name+'-test.json');old=json.loads(registry.read_text()) if registry.exists() else {'files':{}}
    for target,raw in changes.items():
        if target.exists() and target.read_bytes()!=raw and digest(target)!=old['files'].get(str(target)):
            raise ValueError('Refusing to replace an unowned or edited file: '+str(target))
    # Merge the shared index; never replace it with CK's clean-sandbox index.
    index=GAME/'Data/Meshes/AnimTextData/AnimationOffsets/PersistantSubgraphInfoAndOffsetData.txt'
    inherited_index=index if index.exists() else meta_root/'Meshes/AnimTextData/AnimationOffsets/PersistantSubgraphInfoAndOffsetData.txt'
    if not inherited_index.exists():raise ValueError('Missing shared subgraph index; refusing to create an index containing only this project')
    lines=inherited_index.read_text(encoding='utf-8-sig').splitlines()
    if any(not re.fullmatch(r'\d+\.txt',line) for line in lines if line):raise ValueError('Unexpected shared subgraph index format')
    changes[index]=('\r\n'.join(dict.fromkeys([line for line in lines if line]+offset_names))+'\r\n').encode()
    changes.update(enabled_lists(Path.home()/'AppData/Local/Fallout4',Path(plan['plugin']).name,plan['masters']))
    registry_data={'plan':str(Path(path).resolve()),'metadata':str(Path(metadata_path).resolve()),'files':{str(p):hashlib.sha256(v).hexdigest() for p,v in changes.items() if p.is_relative_to(GAME/'Data')}}
    changes[registry]=json.dumps(registry_data,indent=2).encode()
    result=transact(changes,label='Publish subgraph test '+name)
    return {'transaction':result,'coc':'coc '+plan['cell'],'actor':'Subgraph Test Actor','gameplay_verified':False}

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=('stage','publish'));parser.add_argument('path',type=Path)
    parser.add_argument('--cell',default='FAPAnimationLab');parser.add_argument('--metadata',type=Path);args=parser.parse_args()
    print(json.dumps(stage(args.path,cell_name=args.cell) if args.command=='stage' else install(args.path,args.metadata),indent=2))
