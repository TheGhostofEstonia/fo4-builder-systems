"""Read the player's existing save flags from an earlier quest at the point of discovery."""
from quest_native_records import _identifier, _integer, _list, _plugin_name, _shape, _unique


def sources(spec):
    if 'sources' in spec:
        return spec['sources']
    return [{k:spec[k] for k in ('plugin','quest','local_id')}]


def outcomes(spec):
    for row in spec['branches']:
        yield (row['when_done'] if 'sources' in spec else [row['when_done']]), row['start_stage']


def validate(spec, plan):
    if 'sources' in spec:
        _shape(spec,('sources','branches'),('bind_speakers',),label='outcome_start')
        if not _list(spec['sources'],'earlier quests',8):raise ValueError('Specify at least one source')
    else:
        _shape(spec,('plugin','quest','local_id','branches'),('bind_speakers',),label='outcome_start')
    speakers=_list(spec.get('bind_speakers',[]),'returning speakers',16)
    _unique(speakers,'returning speaker')
    for speaker in speakers:
        _integer(speaker,0,65535,'speaker alias')
        alias=next((a for a in plan['aliases'] if a['id']==speaker),None)
        if not alias or not alias['optional'] or alias['fill']['kind']!='reference' or not 0<alias['fill']['form']>>24<len(plan['masters']):
            raise ValueError('Returning speakers need optional placed actor aliases from an earlier master')
    origins=sources(spec)
    for origin in origins:
        _shape(origin,('plugin','quest','local_id'),label='earlier quest')
        _plugin_name(origin['plugin'],'earlier plugin',('esp','esm','esl'))
        _identifier(origin['quest'],'earlier quest')
        if origin['plugin'].casefold()==plan['plugin'].casefold():raise ValueError('An outcome starter reads a different plugin')
        _integer(origin['local_id'],1,0xFFFFFF,'source quest local form ID')
    _unique([(o['plugin'].casefold(),o['local_id']) for o in origins],'source quest')
    if not _list(spec['branches'],'outcome branches',32):raise ValueError('An outcome starter needs at least one branch')
    for row in spec['branches']:
        _shape(row,('when_done','start_stage'),label='saved outcome')
    for required,stage in outcomes(spec):
        if not isinstance(required,list) or len(required)!=len(origins):raise ValueError('Specify one outcome per source')
        for value in required:_integer(value,1,65534,'source outcome stage')
        _integer(stage,1,65534,'sequel start stage')
        if stage not in {s['index'] for s in plan['stages']}:raise ValueError('Unknown sequel entry stage')
    _unique([tuple(flags) for flags,_ in outcomes(spec)],'source outcome stage combination')


def verify_sources(blueprint,game,records):
    """Check record ownership, EditorID and stage indices without assuming a live load order."""
    verified=[]
    for prop in blueprint.get('props',[]):
        spec=prop.get('outcome_start')
        if not spec:continue
        for i,origin in enumerate(sources(spec)):
            path=game/'Data'/origin['plugin']
            if not path.is_file():raise ValueError('Install the source quest for authoring: '+str(path))
            header=next(records(path,{b'TES4'}))
            owner=sum(key==b'MAST' for key,_ in header.subs())
            expected=(owner<<24)|origin['local_id']
            quest=next((r for r in records(path,{b'QUST'}) if r.form_id==expected),None)
            if not quest or quest.flags&0x20 or (quest.editor_id or '').casefold()!=origin['quest'].casefold():
                raise ValueError('Source quest identity differs: '+str(path))
            stages={int.from_bytes(data[:2],'little') for key,data in quest.subs() if key==b'INDX' and len(data)>=2}
            required={flags[i] for flags,_ in outcomes(spec)}
            if required-stages:raise ValueError('Source quest is missing outcome stages '+str(sorted(required-stages)))
            verified.append(dict(plugin=path.name,local_id=origin['local_id'],quest=quest.editor_id,stages=sorted(required)))
    return verified


def starter_script(name,spec,plan=None):
    origins=sources(spec)
    lines=[f'Scriptname {name} extends ObjectReference','Quest Property Story Auto Const','Bool reading = False','',
           'Event OnActivate(ObjectReference who)',
           '    If who != Game.GetPlayer() || !Story || Story.GetStage() != 0 || Story.IsCompleted() || reading',
           '        Return','    EndIf','    reading = True']
    names=['prior' if len(origins)==1 else f'prior{i}' for i in range(len(origins))]
    for var,origin in zip(names,origins):
        plugin=origin['plugin']
        lines.extend([f'    Quest {var} = None',f'    If Game.IsPluginInstalled("{plugin}")',
                      f'        {var} = Game.GetFormFromFile({origin["local_id"]}, "{plugin}") as Quest','    EndIf'])
    lines.extend(['    Int matches = 0','    Int destination = 0','    If '+' && '.join(names)])
    for flags,dest in outcomes(spec):
        checks=[]
        for i,(var,stage) in enumerate(zip(names,flags)):
            checks.append(f'{var}.GetStageDone({stage})')
            if len(names)>1:
                others=sorted({values[i] for values,_ in outcomes(spec)}-{stage})
                checks.extend(f'!{var}.GetStageDone({other})' for other in others)
        lines.extend(['        If '+' && '.join(checks),'            matches += 1',
                      f'            destination = {dest}','        EndIf'])
    lines.extend(['    EndIf','    If matches == 1 && Story.GetStage() == 0'])
    if spec.get('bind_speakers'):
        ids=spec['bind_speakers']
        for k in ids:
            form=next(a['fill']['form'] for a in plan['aliases'] if a['id']==k)
            master=plan['masters'][form>>24]
            lines.extend([f'        Actor speaker{k} = Game.GetFormFromFile({form & 0xFFFFFF}, "{master}") as Actor',
                          f'        ReferenceAlias role{k} = Story.GetAlias({k}) as ReferenceAlias'])
        resolved=' && '.join(f'speaker{k} && role{k}' for k in ids)
        lines.append('        If '+resolved+' && (Story.IsRunning() || Story.Start())')
        for k in ids:lines.append(f'            role{k}.ForceRefTo(speaker{k})')
        bound=' && '.join(f'role{k}.GetReference() == speaker{k}' for k in ids)
        lines.extend(['            If '+bound,'                Story.SetStage(destination)','            EndIf','        Else',
                      '            Debug.MessageBox("The crew is unavailable. Check the duty board again later.")','        EndIf'])
    else:lines.append('        Story.SetStage(destination)')
    lines.extend(['    ElseIf Story.GetStage() == 0',
                  '        Debug.MessageBox("No confirmed assignment is on file yet.")',
                  '    EndIf','    reading = False','EndEvent',''])
    return '\n'.join(lines)

