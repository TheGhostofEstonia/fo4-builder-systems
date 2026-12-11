"""Declarative placed enemies, all-dead gates, rewards, and a reusable hunt recipe."""
import copy
import math
from quest_native_records import _shape, _integer, _identifier, _text, _list, _unique


def offset(value):
    if not isinstance(value, list) or len(value) != 3 or any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 512 for v in value):
        raise ValueError('Offset needs finite XYZ values within 512 game units of the anchor')


def prepare(blueprint, plan):
    actors = _list(blueprint.get('actors', []), 'actors', 64)
    if actors and plan['masters'] != ['Fallout4.esm']:
        raise ValueError('Actor donors require Fallout4.esm as the only master')
    from quest_contacts import allocations
    ids, names = allocations(blueprint.get('contacts', []), plan)
    for actor in actors:
        _shape(actor, ('editor_id', 'name', 'local_id', 'alias', 'base', 'anchor', 'offset'), ('friendly',), label='actor')
        if type(actor.get('friendly', False)) is not bool: raise ValueError('Actor friendly must be boolean')
        _identifier(actor['editor_id']+'Ref', 'actor reference ID')
        _text(actor['name'], 'actor name', 100)
        _integer(actor['local_id'], 0x801, 0xFFFFFE, 'actor local ID')
        _integer(actor['alias'], 0, 32767, 'actor alias')
        for key in ('base', 'anchor'):
            _integer(actor[key], 1, 0xFFFFFF, 'Fallout4.esm '+key)
        offset(actor['offset'])
        ids.extend((actor['local_id'], actor['local_id']+1))
        names.extend((actor['editor_id'].lower(), (actor['editor_id']+'Ref').lower()))
        form = 0x01000000 | actor['local_id']
        plan.setdefault('local_forms', {}).update({str(form): 'NPC_', str(form+1): 'ACHR'})
        # Dead targets must still fill on quest start; they never respawn.
        plan['aliases'].append({'id': actor['alias'], 'name': actor['editor_id'], 'optional': False,
                               'allow_dead': True, 'fill': {'kind': 'reference', 'form': form+1}})
    _unique(ids, 'allocated form ID'); _unique(names, 'generated Editor ID')
    stages = {s['index'] for s in plan['stages']}
    aliases = {a['id']: a for a in plan['aliases']}
    groups = _list(blueprint.get('kill_groups', []), 'kill_groups', 64)
    used = []
    for group in groups:
        _shape(group, ('id', 'aliases', 'requires_stage', 'stage'), label='kill group')
        _identifier(group['id'], 'kill group ID')
        if len(group['id']) > 50: raise ValueError('Kill group ID exceeds 50 characters')
        for key in ('requires_stage', 'stage'):
            _integer(group[key], 0, 65534, key)
            if group[key] not in stages: raise ValueError('Kill group stage does not exist')
        if group['stage'] <= group['requires_stage']: raise ValueError('Kill group destination must follow its active stage')
        members = _list(group['aliases'], 'kill group aliases', 64)
        if not members: raise ValueError('Kill group needs at least one actor alias')
        for member in members:
            _integer(member, 0, 32767, 'kill group alias')
            if member not in aliases or aliases[member]['optional'] or not aliases[member].get('allow_dead'):
                raise ValueError('Kill groups need required actor aliases with allow_dead enabled')
        _unique(members, 'kill group alias')
        used.extend(members)
    _unique([g['id'].lower() for g in groups], 'kill group ID')
    _unique(used, 'alias assigned to kill groups')
    for event in blueprint.get('events', []):
        if event.get('alias') in used and event.get('event') in ('OnDeath', 'OnLoad'):
            raise ValueError('Kill group owns its aliases death/load events')
    rewards = _list(blueprint.get('rewards', []), 'rewards', 64)
    for reward in rewards:
        _shape(reward, ('stage', 'requires_stage', 'caps', 'xp'), label='reward')
        for key in ('stage', 'requires_stage'):
            _integer(reward[key], 0, 65534, key)
            if reward[key] not in stages: raise ValueError('Reward stage does not exist')
        if reward['stage'] <= reward['requires_stage']: raise ValueError('Reward must follow its prerequisite stage')
        for key in ('caps', 'xp'): _integer(reward[key], 0, 1000000, key)
        if not reward['caps'] and not reward['xp']: raise ValueError('Reward is empty')
    _unique([r['stage'] for r in rewards], 'reward stage')


def script_parts(blueprint, prefix):
    """Use native alias IDs and IsDead; do not keep a fragile kill counter."""
    before, after, helpers, callbacks, libraries = {}, {}, [], {}, {}
    library = prefix + '_G'
    checks = [f'Scriptname {library} Hidden', '']
    for group in blueprint.get('kill_groups', []):
        name = 'CKWTCheck_' + group['id']
        active, target = group['requires_stage'], group['stage']
        lines = [f'Function {name}(Quest q) Global', f'    If !q || !q.IsRunning() || q.GetStage() != {active} || q.GetStageDone({target})',
                 '        Return', '    EndIf']
        for alias in group['aliases']:
            lines += [f'    ReferenceAlias member{alias} = q.GetAlias({alias}) as ReferenceAlias',
                      f'    If !member{alias}', '        Return', '    EndIf',
                      f'    Actor actor{alias} = member{alias}.GetActorRef()',
                      f'    If !actor{alias} || !actor{alias}.IsDead()', '        Return', '    EndIf']
            # Keep alias events independent of the generated fragment-script type.
            # Loading that custom type during OnLoad crashed the runtime's CAST.
            body = [f'    {library}.{name}(GetOwningQuest())']
            callbacks[alias] = {'OnDeath': ('Actor akKiller', body), 'OnLoad': ('', body)}
        # SetStage is native/idempotent. Recheck after the latent/native reads;
        # a per-alias busy flag here could discard the last simultaneous death.
        lines += [f'    If q.IsRunning() && q.GetStage() == {active} && !q.GetStageDone({target})',
                  f'        q.SetStage({target})', '    EndIf', 'EndFunction', '']
        checks.extend(lines)
        after.setdefault(active, []).append(f'{library}.{name}(Self)')
    if blueprint.get('kill_groups'):
        libraries[library] = '\n'.join(checks)
    if blueprint.get('rewards'):
        helpers += ['Int CKWTRewardGeneration = 0', '', 'Event OnReset()',
                    '    CKWTRewardGeneration += 1']
        helpers += [f'    CKWTReward_{r["stage"]}Paid = False' for r in blueprint['rewards']]
        helpers += ['EndEvent', '']
    for reward in blueprint.get('rewards', []):
        stage = reward['stage']; name = f'CKWTReward_{stage}'; flag = name+'Paid'
        helpers += [f'Bool Property {flag} = False Auto Hidden', '', f'Function {name}()',
                    '    Int generation = CKWTRewardGeneration',
                    '    Actor rewardPlayer = Game.GetPlayer()', '    Form caps = Game.GetCaps()',
                    f'    Bool eligible = GetStageDone({reward["requires_stage"]})',
                    # Check and claim after native reads; a reset or another
                    # fragment may have run while those calls yielded.
                    f'    If generation == CKWTRewardGeneration && eligible && !{flag}', f'        {flag} = True']
        if reward['caps']: helpers.append(f'        rewardPlayer.AddItem(caps, {reward["caps"]})')
        if reward['xp']:
            helpers += ['        If generation == CKWTRewardGeneration',
                        f'            Game.RewardPlayerXP({reward["xp"]})', '        EndIf']
        helpers += ['    EndIf', 'EndFunction', '']
        before.setdefault(stage, []).append(name+'()')
    return before, after, helpers, callbacks, libraries


def hunt(blueprint, spec):
    """Expand an explicit assignment -> kill group -> return/reward recipe."""
    _shape(spec, ('id', 'contact', 'assignment_stage', 'combat_stage', 'return_stage', 'complete_stage',
                  'assignment_response', 'thanks_response', 'thanks_local_id', 'actors', 'objective', 'caps', 'xp'), label='hunt recipe')
    result = copy.deepcopy(blueprint)
    contact = next((c for c in result.get('contacts', []) if c['editor_id'] == spec['contact']), None)
    if contact is None: raise ValueError('Hunt contact must already exist')
    stages = [spec[k] for k in ('assignment_stage', 'combat_stage', 'return_stage', 'complete_stage')]
    for stage in stages: _integer(stage, 0, 65534, 'hunt stage')
    if stages != sorted(set(stages)): raise ValueError('Hunt stages must be distinct and increasing')
    if stages[0] not in {s['index'] for s in result['stages']}: raise ValueError('Assignment stage must exist')
    _text(spec['objective'], 'hunt objective', 4096)
    _list(spec['actors'], 'hunt actors', 64)
    if not spec['actors']: raise ValueError('Hunt needs enemies')
    from quest_contacts import conversations
    previous = conversations(contact)
    assignment_id = next((d['local_id'] for d in previous if d['requires_stage'] == stages[0]), None)
    if assignment_id is None: raise ValueError('Contact needs an existing conversation at assignment stage')
    contact['dialogues'] = [d for d in previous if d['requires_stage'] not in (stages[0], stages[2])]
    contact['dialogues'] += [dict(local_id=assignment_id, shared_response=spec['assignment_response'], requires_stage=stages[0], stage=stages[1]),
                             dict(local_id=spec['thanks_local_id'], shared_response=spec['thanks_response'], requires_stage=stages[2], stage=stages[3])]
    for key in ('shared_response', 'requires_stage', 'stage'): contact.pop(key, None)
    def upsert(rows, key, value, stable=()):
        for i, old in enumerate(rows):
            if old[key] == value[key]:
                if any(old[k] != value[k] for k in stable): raise ValueError('Keep stable actor record and alias IDs')
                rows[i] = value
                return
        rows.append(value)
    for actor in spec['actors']:
        upsert(result.setdefault('actors', []), 'editor_id', copy.deepcopy(actor), ('local_id', 'alias'))
    upsert(result.setdefault('kill_groups', []), 'id', dict(id=spec['id'], aliases=[a['alias'] for a in spec['actors']], requires_stage=stages[1], stage=stages[2]))
    upsert(result.setdefault('rewards', []), 'stage', dict(stage=stages[3], requires_stage=stages[2], caps=spec['caps'], xp=spec['xp']))
    for stage in [dict(index=stages[1], log=spec['objective'], code=f'SetObjectiveCompleted({stages[0]})\nSetObjectiveDisplayed({stages[1]})'),
                  dict(index=stages[2], log=f'The enemies are dead. Return to {contact["name"]}.', code=f'SetObjectiveCompleted({stages[1]})\nSetObjectiveDisplayed({stages[2]})'),
                  dict(index=stages[3], complete=True, log=f'{contact["name"]} thanked and rewarded you.', code=f'SetObjectiveCompleted({stages[2]})\nCompleteQuest()')]:
        upsert(result['stages'], 'index', stage)
    for objective in [dict(index=stages[1], text=spec['objective'], targets=[a['alias'] for a in spec['actors']]),
                      dict(index=stages[2], text='Return to '+contact['name'], targets=[contact['alias']])]:
        upsert(result['objectives'], 'index', objective)
    result['stages'].sort(key=lambda s: s['index'])
    result['instructions'] = (f"Talk to {contact['name']} at stage {stages[0]}; the response ends at stage {stages[1]}. "
                              f"Kill every marked enemy to advance to {stages[2]}. Return and activate {contact['name']} "
                              f"for stage {stages[3]}, {spec['caps']} caps and {spec['xp']} base XP. "
                              "Completed Run Once quests require a fresh test session or a save from before the quest started.")
    return result
