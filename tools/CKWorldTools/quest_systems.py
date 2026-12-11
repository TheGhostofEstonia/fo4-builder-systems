"""Evidence lives in journal objectives; physical consequences live on placed references."""
from quest_native_records import _identifier, _integer, _list, _shape


def preserve_clues(previous, revised):
    """A saved observation belongs to the same reference and journal objective on revision."""
    known={(c['alias'],c['objective']) for c in previous['clues']}
    if not known.issubset({(c['alias'],c['objective']) for c in revised['clues']}):
        raise ValueError('Keep stable clue aliases and journal objective IDs')


def validate_investigation(case, blueprint, plan, interactions):
    _shape(case, ('id','requires_stage','review_alias','clues','threshold','stage','insufficient_stage'), label='investigation')
    for field in ('requires_stage','stage','insufficient_stage'):
        _integer(case[field],0,65534,field)
    active=case['requires_stage']
    if case['insufficient_stage']<=active or case['insufficient_stage']==case['stage']:
        raise ValueError('Investigation decisions need two distinct stages after the investigation')
    clues=_list(case['clues'],'evidence clues',32)
    _integer(case['threshold'],1,len(clues),'evidence threshold')
    # Only interactive placements can collect evidence or submit a report.
    activators={r['alias'] for p in blueprint.get('props',[]) if p['type']=='ACTI'
                for r in p['placements'] if 'alias' in r}
    actors={a['alias'] for a in blueprint.get('contacts',[])+blueprint.get('actors',[])}
    objectives={r['index'] for r in plan['objectives']}
    for clue in clues:
        _shape(clue,('alias','objective'),label='clue')
        _integer(clue['objective'],0,65535,'evidence objective')
        if clue['objective'] not in objectives:raise ValueError('Each clue needs a declared journal objective')
    for owner in [case['review_alias'],*(c['alias'] for c in clues)]:
        _integer(owner,0,32767,'interaction alias')
        if owner not in activators|actors:raise ValueError('Evidence needs a placed activator or quest actor')
        interactions.append((owner,active))


def investigation_scripts(case,attach,suffix):
    from quest_patterns import _event
    guard=['Quest q = GetOwningQuest()',
           f"If who != Game.GetPlayer() || !q || !q.IsRunning() || q.GetStage() != {case['requires_stage']}",
           '    Return','EndIf']
    for clue in case['clues']:
        objective=clue['objective']
        body=[*guard,f'If !q.IsObjectiveCompleted({objective})',
              f'    q.SetObjectiveDisplayed({objective})',f'    q.SetObjectiveCompleted({objective})','EndIf']
        attach(clue['alias'],suffix('J',case,clue['alias']),_event('OnActivate','ObjectReference who',body))
    body=[*guard,'If filing','    Return','EndIf','filing = True','Int found = 0']
    for clue in case['clues']:
        body.extend([f"If q.IsObjectiveCompleted({clue['objective']})",'    found += 1','EndIf'])
    body.extend([f"If q.IsRunning() && q.GetStage() == {case['requires_stage']}",
                 f"    If found >= {case['threshold']}",f"        q.SetStage({case['stage']})",
                 '    Else',f"        q.SetStage({case['insufficient_stage']})",'    EndIf','EndIf','filing = False'])
    attach(case['review_alias'],suffix('V',case),['Bool filing = False','',*_event('OnActivate','ObjectReference who',body)])


def world_fragments(blueprint,plan,before,properties,declarations):
    """Emit native bound REFR properties once. Apply authored states before the stage body."""
    refs={r['editor_id']:r['local_id'] for p in blueprint.get('props',[]) for r in p['placements']}
    stages={s['index'] for s in plan['stages']}
    bound=set()
    assigned_stages=set()
    for change in _list(blueprint.get('world_changes',[]),'world changes',128):
        _shape(change,('stage','enable','disable'),label='world change')
        stage=_integer(change['stage'],0,65534,'world change stage')
        if stage not in stages:raise ValueError('World change needs an authored stage')
        if stage in assigned_stages:raise ValueError('Use one world change per stage')
        assigned_stages.add(stage)
        assigned=set()
        if not change['enable'] and not change['disable']:raise ValueError('World change has no placements')
        # Remove the old scene before revealing the new objects.
        for mode in ('disable','enable'):
            for ref in _list(change[mode],mode+' placements',128):
                _identifier(ref,'world change reference')
                if ref not in refs:raise ValueError('Unknown quest placement: '+ref)
                if ref in assigned:raise ValueError('Conflicting or repeated world change: '+ref)
                assigned.add(ref)
                local=refs[ref]
                name=f'CKWTWorld{local:06X}'
                if local not in bound:
                    bound.add(local)
                    declarations.append('ObjectReference Property '+name+' Auto Const')
                    properties.append(dict(name=name,type='object',form=len(plan['masters'])<<24|local,alias=-1))
                before.setdefault(stage,[]).append(f'{name}.{mode.capitalize()}()')

