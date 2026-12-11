"""Expand a writer's compact investigation or decision brief into Workshop data and ending tests."""
import re
from quest_test import shape


def prose(value, limit=400):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(c)<32 for c in value):
        raise ValueError(f'Expected a single line of 1..{limit} characters')
    return value.strip()


def expand(brief):
    required = ('id', 'title', 'premise', 'speaker', 'question', 'clues', 'endings')
    shape(brief, (*required, 'anchor', 'cell', 'offset'), required)
    name = brief['id']
    if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,20}', name):
        raise ValueError('Choose a unique quest ID of up to 21 letters, digits or underscores')
    title, premise, speaker, question = [prose(brief[k]) for k in ('title','premise','speaker','question')]
    clues, endings = brief['clues'], brief['endings']
    if not isinstance(clues,list) or not 1 <= len(clues) <= 8 or not isinstance(endings,list) or not 1 <= len(endings) <= 9:
        raise ValueError('Use 1..8 world interactions and 1..9 endings')
    anchor = brief.get('anchor',310906)
    origin = brief.get('offset', [260,-96,4])
    if not isinstance(origin,list) or len(origin)!=3 or any(type(v)!=int for v in origin):
        raise ValueError('offset must contain three integers')
    def location(i):
        return [origin[0],origin[1]+i*92,origin[2]]
    b = dict(schema=1, plugin=name+'.esp', masters=['Fallout4.esm'],
             quest=dict(editor_id=name,title=title,priority=75,type=7,start_game_enabled=False,run_once=True),
             aliases=[dict(id=0,name='Player',optional=False,fill=dict(kind='reference',form=20))],
             stages=[],objectives=[],events=[],props=[],properties=[],
             actors=[dict(editor_id=name+'Speaker',name=speaker,local_id=0x810,alias=1,base=202810,
                          anchor=anchor,offset=location(len(clues)),friendly=True)],instructions=premise)
    suite = dict(schema=1,cell=brief.get('cell','SanctuaryExt'),checkpoint=10*len(clues),intro=[],derive='conversations',checks={})
    for i,clue in enumerate(clues):
        shape(clue,('label','finding'),('label','finding'))
        label, finding = prose(clue['label'],120), prose(clue['finding'],240)
        ident = name+'Clue'+str(i+1)
        stage = 10*(i+1)
        local = 0x830+i*2
        prop = dict(editor_id=ident,local_id=local,type='ACTI',name=label,
                    model=r'SetDressing\Construction\Sawhorse01.nif',bounds=[-60,-12,0,60,12,48],
                    placements=[dict(editor_id=ident+'Ref',local_id=local+1,anchor=anchor,offset=location(i),alias=2+i)])
        if i==0:
            prop['start_stage']=stage
        else:
            b['events'].append(dict(alias=2+i,event='OnActivate',player_only=True,requires_stage=stage-10,stage=stage))
        b['props'].append(prop)
        code = ([f'SetObjectiveCompleted({stage-10})'] if i else ['SetActive()'])
        code.append(f'SetObjectiveDisplayed({stage})')
        # The player's finding is presented by the journal; keep writer text out of executable fragments.
        target = 3+i if i+1<len(clues) else 1
        direction = prose(clues[i+1]['label'],120) if i+1<len(clues) else 'Speak to '+speaker
        b['objectives'].append(dict(index=stage,text=finding+' '+direction+'.',targets=[target]))
        b['stages'].append(dict(index=stage,log=finding,code='\n'.join(code)))
        suite['intro'] += [dict(activate=ident+'Ref'),dict(stage=stage)]
    choices=[]
    for i,end in enumerate(endings):
        shape(end,('choice','outcome','keepsake'),('choice','outcome','keepsake'))
        choice, outcome, keepsake = prose(end['choice'],100),prose(end['outcome'],240),prose(end['keepsake'],100)
        terminal=100+i*10
        token=name+'Token'+str(i+1)
        b['props'].append(dict(editor_id=token,local_id=0x880+i,type='MISC',name=keepsake,
                               model=r'Props\Clipboard.nif',bounds=[-6,-10,-1,6,10,2],placements=[]))
        b['properties'].append(dict(name='Token'+str(i+1),type='Form',form=0x01000880+i))
        code=f"SetObjectiveCompleted({suite['checkpoint']})\nGame.GetPlayer().AddItem(Token{i+1}, 1)\nCompleteQuest()"
        b['stages'].append(dict(index=terminal,log=outcome,complete=True,code=code))
        choices.append(dict(text=choice,stage=terminal))
        suite['checks'][str(terminal)]=[dict(item=token,owner='Player',count=1)]
    b['conversations']=[dict(id='Decision',alias=1,nodes=[dict(local_id=0x900,requires_stage=suite['checkpoint'],
                            title=speaker,text=question,choices=choices)])]
    from quest_routes import conversation_routes
    return b,conversation_routes(b,suite)

