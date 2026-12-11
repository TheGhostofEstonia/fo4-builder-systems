"""Construct and validate FO4 behavior graphs using shipped schemas/templates."""
from pathlib import Path
from copy import deepcopy
from collections import Counter
import math,re,struct,xml.etree.ElementTree as ET,zipfile

def param(obj,name):
    value=obj.find('./hkparam[@name="'+name+'"]')
    if value is None:value=ET.SubElement(obj,'hkparam',name=name)
    return value

def set_value(obj,name,value):
    item=param(obj,name);item.clear();item.set('name',name)
    if isinstance(value,list):
        item.set('numelements',str(len(value)))
        for child in value:
            if isinstance(child,str):ET.SubElement(item,'hkcstring').text=child
            else:item.append(deepcopy(child))
    elif isinstance(value,ET.Element):item.append(deepcopy(value))
    else:item.text=str(value).lower() if isinstance(value,bool) else str(value)
    return item

def references(obj,name,values):
    item=set_value(obj,name,' '.join(values));item.set('numelements',str(len(values)))

class Templates:
    def __init__(self,resources,jar):
        resources=Path(resources)
        paths=[resources/'Samples/ExampleRootBehavior.xml',
            resources/'Samples/Sample Behavior - Seeker Mine/Export/Behaviors/SeekerMineCoreBehavior.xml',
            resources/'Samples/Sample Behavior - Seeker Mine/Export/Characters/SeekerMineCharacter.xml',
            resources/'Files/CharacterProject.xml']
        self.objects={};self.sources=paths
        for path in paths:
            tree=ET.parse(path)
            for obj in tree.getroot().findall('./hksection/hkobject'):self.objects.setdefault(obj.get('class'),obj)
        self.schemas={}
        with zipfile.ZipFile(jar) as archive:
            for name in archive.namelist():
                if name.startswith('classxml/') and name.endswith('.xml'):
                    schema=ET.fromstring(archive.read(name));self.schemas[schema.get('name')]=schema
        self.controller=ET.parse(resources/'Files/CharacterController.xml').getroot()

class Document:
    def __init__(self,templates):
        self.templates=templates;self.root=ET.Element('hkpackfile',{'classversion':'11','contentsversion':'hk_2014.1.0-r1'})
        self.section=ET.SubElement(self.root,'hksection',name='__data__')
        self.container=self.new('hkRootLevelContainer')
    def new(self,cls,**fields):
        if cls in self.templates.objects:
            obj=deepcopy(self.templates.objects[cls])
        else:
            schema=self.templates.schemas[cls];obj=ET.Element('hkobject',{'class':cls,'signature':schema.get('signature')})
            for key,value in {'variableBindingSet':'null','userData':'0','name':cls}.items():set_value(obj,key,value)
        obj.set('name',f'#{len(self.section):04d}')
        for item in obj.iter():
            if item.text:item.text=item.text.replace('\u2400','')
            if item.tail:item.tail=None
        for item in obj.findall('hkparam'):
            if (item.text or '').strip().startswith('#'):
                if item.get('numelements') is not None:references(obj,item.get('name'),[])
                else:item.text='null'
        for key,value in fields.items():set_value(obj,key,value)
        self.section.append(obj);return obj
    def finish(self,object,kind):
        variant=ET.Element('hkobject')
        for key,value in [('name',kind),('className',kind),('variant',object.get('name'))]:set_value(variant,key,value)
        set_value(self.container,'namedVariants',[variant])
        return self.root

def scalar(value):
    text=' '.join((value or '').split())
    if re.fullmatch(r'[-+]?\d+',text):return int(text)
    if re.fullmatch(r'[-+]?[\d.]+(?:[eE][-+]?\d+)?',text):
        value=float(text)
        if not math.isfinite(value):raise ValueError('Nonfinite XML value')
        return round(value,6)
    if text.startswith('(') and text.endswith(')'):return tuple(scalar(x) for x in re.findall(r'[^()\s]+',text))
    return text

def normalize_schema(root,schemas):
    root=deepcopy(root)
    def member(cls,key):
        schema=schemas.get(cls)
        if schema is None:return None
        value=schema.find('./members/member[@name="'+key+'"]')
        return value if value is not None else member(schema.get('parent'),key)
    def enum_value(cls,etype,text):
        candidates=[];current=cls
        while current in schemas:
            schema=schemas[current];candidates.append(schema);current=schema.get('parent')
        candidates+=list(schemas.values())
        enum=next((e for s in candidates for e in s.findall('./enums/enum') if e.get('name')==etype),None)
        if enum is None:return text
        table={i.get('name'):int(i.get('value')) for i in enum}
        parts=text.split('|')
        if not all(p in table for p in parts):raise ValueError('Unknown enum token '+text)
        value=0
        for p in parts:value|=table[p]
        return str(value)
    def walk(obj,cls):
        for p in obj.findall('hkparam'):
            field=member(cls,p.get('name'))
            if field is None:continue
            if len(p):
                for child in p:
                    if child.tag=='hkobject':walk(child,field.get('ctype'))
                continue
            text=(p.text or '').strip()
            if field.get('etype') and text and not re.fullmatch(r'-?\d+',text):text=enum_value(cls,field.get('etype'),text)
            kind=field.get('vtype');kind=field.get('vsubtype') if kind in ('TYPE_ENUM','TYPE_FLAGS') else kind
            if kind in ('TYPE_INT8','TYPE_INT16','TYPE_INT32') and re.fullmatch(r'-?\d+',text):
                bits=int(kind[8:]);value=int(text);text=str((value+(1<<(bits-1)))%(1<<bits)-(1<<(bits-1)))
            p.text=text
    for obj in root.findall('./hksection/hkobject'):walk(obj,obj.get('class'))
    return root

def canonical(root,schemas=None):
    """Compare payloads independent of object IDs, whitespace and float spelling."""
    if schemas:root=normalize_schema(root,schemas)
    objects={o.get('name'):o for o in root.findall('./hksection/hkobject')};assigned={};result=[]
    def ref(name):
        if name not in objects:raise ValueError('Unresolved object reference: '+name)
        if name not in assigned:
            assigned[name]=len(assigned);result.append(None);index=assigned[name]
            obj=objects[name];result[index]=(obj.get('class'),tuple((p.get('name'),content(p)) for p in sorted(obj.findall('hkparam'),key=lambda p:p.get('name'))))
        return '@'+str(assigned[name])
    def content(item):
        if len(item):
            if item[0].tag=='hkparam':return tuple((p.get('name'),content(p)) for p in sorted(item,key=lambda p:p.get('name')))
            return tuple(content(child) for child in item)
        text=' '.join((item.text or '').split())
        if re.fullmatch(r'#[\w]+(?:\s+#[\w]+)*',text):return tuple(ref(token) for token in text.split())
        return scalar(text)
    containers=[o for o in objects.values() if o.get('class')=='hkRootLevelContainer']
    if len(containers)!=1:raise ValueError('Expected exactly one root container')
    ref(containers[0].get('name'))
    if len(assigned)!=len(objects):raise ValueError('Unreachable serialized objects: '+str(set(objects)-set(assigned)))
    return result

def validate(root):
    objects=root.findall('./hksection/hkobject');ids=[o.get('name') for o in objects]
    if not objects or objects[0].get('class')!='hkRootLevelContainer':raise ValueError('Root container must be first')
    if len(set(ids))!=len(ids) or not all(re.fullmatch(r'#\w+',s or '') for s in ids):raise ValueError('Duplicate or invalid Havok object IDs')
    if '##' in ET.tostring(root,encoding='unicode') or '\u2400' in ET.tostring(root,encoding='unicode'):raise ValueError('Unresolved placeholder or control-picture terminator')
    for element in root.iter('hkparam'):
        if element.get('numelements') is not None:
            count=len(element) if len(element) else len((element.text or '').split())
            if count!=int(element.get('numelements')):raise ValueError('Array count mismatch: '+element.get('name'))
    canonical(root)
    graph=next((o for o in objects if o.get('class')=='hkbBehaviorGraph'),None)
    if graph is not None:
        by_id={o.get('name'):o for o in objects};data=by_id[param(graph,'data').text];strings=by_id[param(data,'stringData').text]
        values=by_id[param(data,'variableInitialValues').text]
        for key,count_keys in [('variableNames',[(data,'variableInfos'),(data,'variableBounds'),(values,'wordVariableValues')]),
                              ('eventNames',[(data,'eventInfos')])]:
            names=[p.text for p in param(strings,key)]
            if len(names)!=len(set(names)):raise ValueError('Duplicate '+key)
            for node,field in count_keys:
                if len(param(node,field))!=len(names):raise ValueError('Graph table count mismatch: '+field)
        events=len(param(strings,'eventNames'));variables=len(param(strings,'variableNames'))
        for p in root.iter('hkparam'):
            if p.get('name')=='id' or p.get('name').endswith('EventId') or p.get('name') in ('eventId','syncVariableIndex','variableIndex'):
                value=int(p.text);limit=variables if 'Variable' in p.get('name') or p.get('name')=='variableIndex' else events
                if value < -1 or value>=limit:raise ValueError('Out-of-range index: '+p.get('name'))
        for machine in [o for o in objects if o.get('class')=='hkbStateMachine']:
            state_ids=[int(param(by_id[s],'stateId').text) for s in param(machine,'states').text.split()]
            if len(state_ids)!=len(set(state_ids)) or int(param(machine,'startStateId').text) not in state_ids:raise ValueError('Invalid state IDs/start state')
            blocks=[param(machine,'wildcardTransitions').text]+[param(by_id[s],'transitions').text for s in param(machine,'states').text.split()]
            for block in [by_id[s] for s in blocks if s!='null']:
                if any(int(param(t,'toStateId').text) not in state_ids for t in param(block,'transitions')):raise ValueError('Transition targets missing state')
    return {'objects':len(objects),'classes':dict(Counter(o.get('class') for o in objects))}

def save(root,path):
    validate(root);ET.indent(root);ET.ElementTree(root).write(path,encoding='utf-8',xml_declaration=True)

def graph_data(doc,events,variables):
    strings=doc.new('hkbBehaviorGraphStringData',eventNames=events,variableNames=list(variables),attributeNames=[],characterPropertyNames=[])
    values=[];infos=[];bounds=[]
    for name,default in variables.items():
        kind='BOOL' if isinstance(default,bool) else 'INT32' if isinstance(default,int) else 'REAL'
        number=struct.unpack('<i',struct.pack('<f',default))[0] if kind=='REAL' else int(default)
        item=ET.Element('hkobject');set_value(item,'value',number);values.append(item)
        info=ET.Element('hkobject');role=ET.Element('hkobject');set_value(role,'role','ROLE_DEFAULT');set_value(role,'flags',0)
        set_value(info,'role',role);set_value(info,'type','VARIABLE_TYPE_'+kind);infos.append(info)
        bound=ET.Element('hkobject')
        limits=(0,1) if kind=='BOOL' else (-2147483648,2147483647) if kind=='INT32' else tuple(struct.unpack('<i',struct.pack('<f',v))[0] for v in (-1e6,1e6))
        for key,val in zip(('min','max'),limits):
            word=ET.Element('hkobject');set_value(word,'value',val);set_value(bound,key,word)
        bounds.append(bound)
    initial=doc.new('hkbVariableValueSet',wordVariableValues=values,quadVariableValues=[],variantVariableValues=[])
    event_infos=[]
    for name in events:
        info=ET.Element('hkobject');set_value(info,'flags',0);event_infos.append(info)
    data=doc.new('hkbBehaviorGraphData',attributeDefaults=[],variableInfos=infos,characterPropertyInfos=[],eventInfos=event_infos,
        variableBounds=bounds,variableInitialValues=initial.get('name'),stringData=strings.get('name'))
    return data

def transition(doc,event_id,state_id,effect,flags=0):
    item=ET.Element('hkobject')
    for key in ('triggerInterval','initiateInterval'):
        interval=ET.Element('hkobject')
        for field,value in [('enterEventId',-1),('exitEventId',-1),('enterTime',0),('exitTime',0)]:set_value(interval,field,value)
        set_value(item,key,interval)
    for key,value in [('transition',effect),('condition','null'),('eventId',event_id),('toStateId',state_id),
                      ('fromNestedStateId',0),('toNestedStateId',0),('priority',0),('flags',flags)]:set_value(item,key,value)
    return item

def build_graph(templates,name,states,events,variables,root_reference=None,blend=.15,swap_only=False,reference_only=False):
    doc=Document(templates);data=graph_data(doc,events,variables)
    if root_reference or swap_only:
        child=doc.new('hkbBehaviorReferenceGenerator',name='DefaultSubgraph',behaviorName=root_reference) if root_reference else None
        if reference_only:
            if child is None:raise ValueError('An explicit core reference is required')
            generator=child
        else:generator=doc.new('BSBehaviorGraphSwapGenerator',name='BSBehaviorGraphSwapGenerator',userData=1,pDefaultGenerator=child.get('name') if child is not None else 'null')
        if swap_only:
            # Match the shipped root hierarchy: the swap node is an active
            # state's child, not the root generator itself.
            alive=doc.new('hkbStateMachineStateInfo',variableBindingSet='null',listeners=[],enterNotifyEvents='null',exitNotifyEvents='null',
                transitions='null',generator=generator.get('name'),name='Alive',stateId=0,probability=1,enable=True)
            generator=doc.new('hkbStateMachine',name=name+'RootStates',variableBindingSet='null',startStateIdSelector='null',startStateId=0,
                syncVariableIndex=-1,wildcardTransitions='null')
            references(generator,'states',[alive.get('name')])
    else:
        effect=doc.new('hkbBlendingTransitionEffect',name='StateBlend',duration=blend,variableBindingSet='null')
        state_nodes=[];wildcards=[]
        for i,state in enumerate(states):
            triggers='null';transitions='null';clip_triggers=[]
            if state.get('progress_event'):
                trigger=ET.Element('hkobject');set_value(trigger,'localTime',min(.2,state['duration']/2))
                event=ET.Element('hkobject');set_value(event,'id',events.index(state['progress_event']));set_value(event,'payload','null')
                set_value(trigger,'event',event)
                for key,value in [('relativeToEndOfClip',False),('acyclic',True),('isAnnotation',False)]:set_value(trigger,key,value)
                clip_triggers.append(trigger)
            if state.get('return_to'):
                # Millisecond trigger timing is sufficient and survives the
                # packer's float32 -> six-decimal XML round trip exactly.
                trigger=ET.Element('hkobject');set_value(trigger,'localTime',round(max(0,state['duration']-.01),3))
                event=ET.Element('hkobject');set_value(event,'id',events.index('_FAP_FINISHED_'+state['name']));set_value(event,'payload','null')
                set_value(trigger,'event',event)
                for key,value in [('relativeToEndOfClip',False),('acyclic',True),('isAnnotation',False)]:set_value(trigger,key,value)
                clip_triggers.append(trigger)
                target=next(j for j,s in enumerate(states) if s['name']==state['return_to'])
                transitions=doc.new('hkbStateMachineTransitionInfoArray',transitions=[transition(doc,events.index('_FAP_FINISHED_'+state['name']),target,effect.get('name'))]).get('name')
            if clip_triggers:triggers=doc.new('hkbClipTriggerArray',triggers=clip_triggers).get('name')
            if state.get('transitions'):
                entries=[transition(doc,events.index(edge['event']),next(j for j,s in enumerate(states) if s['name']==edge['to']),effect.get('name')) for edge in state['transitions']]
                if transitions!='null':
                    previous=next(o for o in doc.section if o.get('name')==transitions)
                    for edge in entries:param(previous,'transitions').append(edge)
                    param(previous,'transitions').set('numelements',str(len(param(previous,'transitions'))))
                else:transitions=doc.new('hkbStateMachineTransitionInfoArray',transitions=entries).get('name')
            clip=doc.new('hkbClipGenerator',name=state['name']+'Clip',variableBindingSet='null',animationName=state['filename'],
                animationBundleName='',triggers=triggers,mode='MODE_LOOPING' if state.get('loop',True) else 'MODE_SINGLE_PLAY',playbackSpeed=state.get('speed',1.0),flags=0)
            generator=clip
            active=[]
            if state.get('motion')=='animation_driven':active.extend([('bAnimationDriven',False),('bGraphDriven',True)])
            elif state.get('motion')=='graph_driven':active.extend([('bGraphDriven',False),('bAnimationDriven',True)])
            if state.get('allow_rotation'):active.append(('bAllowRotation',False))
            if active:
                bindings=[]
                for j,(var,invert) in enumerate(active):
                    binding=ET.Element('hkobject')
                    for key,value in [('memberPath','bIsActive'+str(j)),('variableIndex',list(variables).index(var)),('bitIndex',255),('bindingType','BINDING_TYPE_VARIABLE')]:set_value(binding,key,value)
                    bindings.append(binding)
                binding=doc.new('hkbVariableBindingSet',bindings=bindings,indexOfBindingToEnable=-1)
                fields={k+str(j):False for j in range(5) for k in ('bIsActive','bInvertActive')}
                fields.update({'bInvertActive'+str(j):invert for j,(_,invert) in enumerate(active)})
                modifier=doc.new('BSIsActiveModifier',name=state['name']+'MotionGate',userData=2,variableBindingSet=binding.get('name'),enable=True,**fields)
                generator=doc.new('hkbModifierGenerator',name=state['name']+'Driven',modifier=modifier.get('name'),generator=clip.get('name'),variableBindingSet='null')
            if state.get('dynamic_idle'):
                generator=doc.new('DynamicAnimationTaggingGenerator',name=state['name']+'Dynamic',userData=1,pDefaultGenerator=generator.get('name'))
            notification=ET.Element('hkobject');set_value(notification,'id',events.index(state['entered_event']));set_value(notification,'payload','null')
            entered=doc.new('hkbStateMachineEventPropertyArray',events=[notification])
            node=doc.new('hkbStateMachineStateInfo',variableBindingSet='null',listeners=[],enterNotifyEvents=entered.get('name'),exitNotifyEvents='null',transitions=transitions,
                generator=generator.get('name'),name=state['name'],stateId=i,probability=1,enable=True)
            state_nodes.append(node.get('name'))
            if state.get('external_entry',True):wildcards.append(transition(doc,events.index(state['event']),i,effect.get('name'),2560))
        wildcard=doc.new('hkbStateMachineTransitionInfoArray',transitions=wildcards)
        generator=doc.new('hkbStateMachine',name=name+'States',variableBindingSet='null',startStateIdSelector='null',startStateId=0,
            syncVariableIndex=-1,wildcardTransitions=wildcard.get('name'))
        references(generator,'states',state_nodes)
    graph=doc.new('hkbBehaviorGraph',name=name+'.hkb',rootGenerator=generator.get('name'),data=data.get('name'),variableBindingSet='null')
    root=doc.finish(graph,'hkbBehaviorGraph');validate(root);return root


def creature_graphs(templates, name, states, annotation_events=(), blend=.12):
    """Build an anatomy-independent native creature core and ragdoll root.

    Movement/turn and ragdoll events follow the installed New Creatures tutorial.
    No bone indices, donor state machines or per-frame Papyrus driver are used.
    ``states`` contains checked clip IDs/roles, filenames and actual durations.
    """
    events=list(dict.fromkeys(['MoveStart','MoveStop','startWalk','startRun','TurnLeft','TurnRight','TurnStop',
        'moveForward','weapEquip','weapUnequip','g_weapForceEquip','weaponDraw','weaponSheathe','EnableBumper','DisableBumper',
        'g_InitializeGraph','g_InitializeGraphInstant','Ragdoll','RagdollInstant','Death','DeathDefault',
        'AddRagdollToWorld','RemoveCharacterControllerFromWorld','AttackState','ReadyState','HitFrame',
        'preHitFrame','weaponSwing','attackStop','AttackEnd',*annotation_events,
        *(s['event'] for s in states if s['role']=='attack'),
        *('FAP_Entered_'+s['id'] for s in states),
        *('_FAP_FINISHED_'+s['id'] for s in states if s['role'] in ('attack','death'))]))
    variables={'bGraphDriven':True,'bAnimationDriven':False,'bAllowRotation':False,'bEquipOk':True,
        'IsAttackReady':False,'Speed':0.,'SpeedSmoothed':0.,'Direction':0.,'TurnDeltaSmoothed':0.,
        'fWalkPlaybackSpeedMult':1.,'fRunPlaybackSpeedMult':1.,'weaponSpeedMult':1.,
        'iSyncIdleLocomotion':0,'iSyncLocomotionState':0,'iSyncForwardState':0,'iCombatState':0}

    def document(label):
        doc=Document(templates);data=graph_data(doc,events,variables)
        effect=doc.new('hkbBlendingTransitionEffect',name='StateBlend',duration=blend,variableBindingSet='null')
        special_modifier=None
        def notify(names):
            rows=[]
            for event_name in names:
                row=ET.Element('hkobject');set_value(row,'id',events.index(event_name));set_value(row,'payload','null');rows.append(row)
            return doc.new('hkbStateMachineEventPropertyArray',events=rows).get('name') if rows else 'null'
        def binding(member,variable):
            row=ET.Element('hkobject')
            for key,value in [('memberPath',member),('variableIndex',list(variables).index(variable)),('bitIndex',255 if isinstance(variables[variable],bool) else -1),('bindingType','BINDING_TYPE_VARIABLE')]:set_value(row,key,value)
            return doc.new('hkbVariableBindingSet',bindings=[row],indexOfBindingToEnable=-1).get('name')
        def gate(generator,title,values,special=False):
            nonlocal special_modifier
            modifier=special_modifier if special else None
            if modifier is None:
                rows=[];fields={k+str(i):False for i in range(5) for k in ('bIsActive','bInvertActive')}
                for i,(variable,value) in enumerate(values.items()):
                    row=ET.Element('hkobject')
                    for key,val in [('memberPath','bIsActive'+str(i)),('variableIndex',list(variables).index(variable)),('bitIndex',255),('bindingType','BINDING_TYPE_VARIABLE')]:set_value(row,key,val)
                    rows.append(row);fields['bInvertActive'+str(i)]=not value
                bind=doc.new('hkbVariableBindingSet',bindings=rows,indexOfBindingToEnable=-1)
                modifier=doc.new('BSIsActiveModifier',name='SpecialMotionGate' if special else title+'Gate',userData=2,enable=True,variableBindingSet=bind.get('name'),**fields)
                if special:special_modifier=modifier
            return doc.new('hkbModifierGenerator',name=title+'Driven',variableBindingSet='null',modifier=modifier.get('name'),generator=generator).get('name')
        def node(title,generator,index,enter=(),exit=(),edges=()):
            block='null'
            if edges:block=doc.new('hkbStateMachineTransitionInfoArray',transitions=[transition(doc,events.index(event),target,effect.get('name')) for event,target in edges]).get('name')
            return doc.new('hkbStateMachineStateInfo',variableBindingSet='null',listeners=[],enterNotifyEvents=notify(enter),exitNotifyEvents=notify(exit),
                transitions=block,generator=generator,name=title,stateId=index,probability=1,enable=True).get('name')
        def machine(title,nodes,start=0,edges=(),initial=None,sync=None):
            block=doc.new('hkbStateMachineTransitionInfoArray',transitions=[transition(doc,events.index(edge[0]),edge[1],effect.get('name'),edge[2] if len(edge)==3 else 2048) for edge in edges]).get('name') if edges else 'null'
            obj=doc.new('hkbStateMachine',name=title,variableBindingSet=binding('startStateId',initial) if initial else 'null',
                startStateIdSelector='null',startStateId=start,syncVariableIndex=list(variables).index(sync) if sync else -1,wildcardTransitions=block)
            references(obj,'states',nodes);return obj.get('name')
        def clip(state,prefix=''):
            triggers='null'
            if state['role'] in ('attack','death'):
                row=ET.Element('hkobject');set_value(row,'localTime',round(max(0,state['duration']-.01),3))
                event=ET.Element('hkobject');set_value(event,'id',events.index('_FAP_FINISHED_'+state['id']));set_value(event,'payload','null');set_value(row,'event',event)
                for key,value in [('relativeToEndOfClip',False),('acyclic',True),('isAnnotation',False)]:set_value(row,key,value)
                triggers=doc.new('hkbClipTriggerArray',triggers=[row]).get('name')
            speed={'walk':'fWalkPlaybackSpeedMult','run':'fRunPlaybackSpeedMult','attack':'weaponSpeedMult'}.get(state['role'])
            obj=doc.new('hkbClipGenerator',name=prefix+state['id']+'Clip',variableBindingSet=binding('playbackSpeed',speed) if speed else 'null',
                animationName=state['filename'],animationBundleName='',triggers=triggers,mode='MODE_SINGLE_PLAY' if state['role'] in ('attack','death') else 'MODE_LOOPING',playbackSpeed=1.,flags=0)
            if state['role']=='death':return obj.get('name')
            # Normal locomotion keeps the native default drive mode. Giving
            # each idle/walk/run an inverted gate makes the outgoing clip set
            # AnimationDriven=true when a crossfade deactivates it.
            driven=state['role']=='attack' or (state['role'].startswith('turn_') and state.get('moving',False))
            if not driven:return obj.get('name')
            values={'bAnimationDriven':True,'bAllowRotation':True}
            # Shipped SharedCore also shares one modifier across distinct
            # special generators, keeping its lifetime through their blends.
            return gate(obj.get('name'),prefix+state['id'],values,special=True)
        def finish(generator):
            graph=doc.new('hkbBehaviorGraph',name=label+'.hkb',rootGenerator=generator,data=data.get('name'),variableBindingSet='null')
            tree=doc.finish(graph,'hkbBehaviorGraph');validate(tree);return tree
        return doc,notify,gate,node,machine,clip,finish

    roles={s['role']:s for s in states if s['role']!='attack'}
    doc,notify,gate,node,machine,clip,finish=document(name+'Core')
    def locomotion_branch(label):
        idle=roles['idle'];idle_nodes=[node(label+'Idle',clip(idle,label),0,enter=['FAP_Entered_'+idle['id']])];turn_edges=[('TurnStop',0)]
        for role,event in [('turn_left','TurnLeft'),('turn_right','TurnRight')]:
            if role in roles:
                state=roles[role];index=len(idle_nodes);idle_nodes.append(node(label+role,clip(state,label),index,enter=['FAP_Entered_'+state['id']]));turn_edges.append((event,index))
        idle_generator=machine(label+'IdleAndTurn',idle_nodes,edges=turn_edges)
        movement=[roles[role] for role in ('run','walk') if role in roles]
        if not movement:return idle_generator
        move_nodes=[node(label+s['role'],clip(s,label),i,enter=['FAP_Entered_'+s['id']]) for i,s in enumerate(movement)]
        # The native tutorial uses Run=0/Walk=1 for iSyncLocomotionState.
        move=machine(label+'WalkRun',move_nodes,edges=[('start'+s['role'].capitalize(),i) for i,s in enumerate(movement)],initial='iSyncLocomotionState' if len(movement)==2 else None)
        move=machine(label+'ForwardMotion',[node(label+'Forward',move,0)],edges=[('moveForward',0)],initial='iSyncForwardState')
        return machine(label+'Locomotion',[node(label+'Standing',idle_generator,0),node(label+'Moving',move,1)],edges=[('MoveStart',1),('MoveStop',0)],initial='iSyncIdleLocomotion')
    calm_locomotion=locomotion_branch('NonCombat')
    combat_locomotion=locomotion_branch('Combat')
    ready=gate(combat_locomotion,'CombatReady',{'IsAttackReady':True}) if any(s['role']=='attack' for s in states) else combat_locomotion
    nodes=[node('Locomotion',ready,0,enter=['ReadyState'],exit=['ReadyState'])];entries=[]
    for state in [s for s in states if s['role']=='attack']:
        index=len(nodes);nodes.append(node(state['id'],clip(state),index,enter=['AttackState','FAP_Entered_'+state['id']],exit=['AttackState'],edges=[('_FAP_FINISHED_'+state['id'],0)]));entries.append((state['event'],index))
    actions=machine('CreatureActions',nodes,edges=entries)
    # Natural weapons still require the native draw/equip handshake. This
    # mirrors Molerat's NonCombat/Combat lifecycle without requiring extra art.
    equipment=[node('NonCombat',calm_locomotion,0,enter=['weaponSheathe','DisableBumper'],edges=[('weapEquip',1)]),
        node('Combat',actions,1,enter=['weaponDraw','EnableBumper'],edges=[('weapUnequip',0)])]
    lifecycle=machine('CombatLifecycle',equipment,edges=[('g_weapForceEquip',1,3584),
        ('g_InitializeGraph',0,3584),('g_InitializeGraphInstant',0,1536)],sync='iCombatState')
    core=finish(gate(lifecycle,'NativeEquipment',{'bEquipOk':True}))

    doc,notify,gate,node,machine,clip,finish=document(name+'Root')
    # RACE SGNM selects the core at this native swap slot.
    alive=doc.new('BSBehaviorGraphSwapGenerator',name='CreatureCore',userData=1,pDefaultGenerator='null',variableBindingSet='null')
    pose=doc.new('hkbReferencePoseGenerator',name='RagdollPose',variableBindingSet='null')
    indices=doc.new('hkbBoneIndexArray');references(indices,'boneIndices',[])
    weights=doc.new('hkbBoneWeightArray');references(weights,'boneWeights',[])
    ragdoll=doc.new('hkbPoweredRagdollControlsModifier',name='NativeRagdoll',enable=True,variableBindingSet='null',bones=indices.get('name'),boneWeights=weights.get('name'),animationBlendFraction=0.)
    physical=doc.new('hkbModifierGenerator',name='Ragdoll',variableBindingSet='null',modifier=ragdoll.get('name'),generator=pose.get('name'))
    nodes=[node('Alive',alive.get('name'),0),node('Ragdoll',physical.get('name'),1,enter=['AddRagdollToWorld','RemoveCharacterControllerFromWorld'])]
    entries=[('Ragdoll',1,3584),('RagdollInstant',1,3584),('g_InitializeGraph',0,3584),('g_InitializeGraphInstant',0,1536)]
    if 'death' in roles:
        state=roles['death'];nodes.append(node('DeathAnimation',clip(state),2,enter=['FAP_Entered_'+state['id']],edges=[('_FAP_FINISHED_'+state['id'],1)]));entries += [('Death',2,3584),('DeathDefault',2,3584)]
    root=finish(machine('CreatureLifecycle',nodes,edges=entries))
    return dict(core=core,root=root,events=events,variables=variables)
