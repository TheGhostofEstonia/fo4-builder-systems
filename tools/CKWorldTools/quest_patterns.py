"""Small playable quest recipes using Bethesda's native Papyrus interfaces.

No installed files are modified here. Alias scripts keep their owning quest as
the native Quest type. MESG layout follows research/wbDefinitionsFO4.pas 8114+.
"""
from __future__ import annotations

import copy
import hashlib
import math
import struct

from quest_native_records import (_shape, _integer, _identifier, _text, _list,
                                  _unique, Record, TAIL, packed, group, sub, zstr)

KINDS = {'delivery': 'deliveries', 'escort': 'escorts', 'defense': 'defenses',
         'conversation': 'conversations', 'investigation': 'investigations'}
ITEM_TYPES = {b'ALCH', b'AMMO', b'ARMO', b'BOOK', b'INGR', b'KEYM', b'MISC', b'WEAP'}


def _number(value, low, high, label):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'{label} must be finite in {low}..{high}')


def _stages(pattern):
    if 'clues' in pattern:
        return {pattern[k] for k in ('requires_stage','stage','insufficient_stage')}
    if 'nodes' in pattern:
        return {n['requires_stage'] for n in pattern['nodes']} | {c['stage'] for n in pattern['nodes'] for c in n['choices']}
    return {pattern[k] for k in ('requires_stage', 'ready_stage', 'stage', 'fail_stage') if k in pattern}


def prepare(blueprint, plan):
    """Validate pattern ownership, identities, stage gates and native bindings."""
    stages = {s['index']: s for s in plan['stages']}
    aliases = {a['id']: a for a in plan['aliases']}
    contacts = {c['alias']: c for c in blueprint.get('contacts', [])}
    if any(blueprint.get(field) for field in KINDS.values()) and not plan['quest']['run_once']:
        raise ValueError('Native patterns require a Run Once quest; saved guards are per quest instance')
    interactions, active_actors, ids = [], [], []
    from quest_contacts import conversations, allocations
    _, allocated_names = allocations(blueprint.get('contacts', []), plan)
    allocated_names += [name.casefold() for a in blueprint.get('actors', []) for name in (a['editor_id'], a['editor_id']+'Ref')]
    allocated_names += [row['editor_id'].casefold() for model in blueprint.get('props', [])
                        for row in (model, *model['placements'])]
    active_actors.extend((member, g['requires_stage']) for g in blueprint.get('kill_groups', []) for member in g['aliases'])
    active_actors.extend((e['alias'], e['requires_stage']) for e in blueprint.get('events', []) if e['event'] == 'OnDeath')
    for alias, contact in contacts.items():
        interactions.extend((alias, d['requires_stage']) for d in conversations(contact))
    interactions.extend((e['alias'], e['requires_stage']) for e in blueprint.get('events', []) if e['event'] == 'OnActivate')

    bound_speakers={idx for p in blueprint.get('props',[]) for idx in p.get('outcome_start',{}).get('bind_speakers',[])}

    def alias(value, actor=False, player=False, mortal=False, speaker=False):
        _integer(value, 0, 32767, 'pattern alias')
        row = aliases.get(value)
        if not row or (row['optional'] and not (speaker and value in bound_speakers)):
            raise ValueError('Pattern needs an existing required alias')
        if player and row['fill'] != {'kind': 'reference', 'form': 0x14}:
            raise ValueError('Pattern player/controller alias must be PlayerRef')
        if mortal and (not row.get('allow_dead') or value in contacts or row['fill']['form'] == 0x14):
            raise ValueError('Escort/protected actors need mortal non-player aliases with allow_dead; contacts are essential')

    for kind, field in KINDS.items():
        patterns = _list(blueprint.get(field, []), field, 32)
        _unique([p['id'].casefold() for p in patterns], field+' ID')
        for p in patterns:
            _identifier(p['id'], 'pattern ID')
            if len(p['id']) > 40: raise ValueError('Pattern ID exceeds 40 characters')
            if kind == 'delivery':
                _shape(p, ('id', 'player_alias', 'recipient_alias', 'item', 'count', 'requires_stage', 'ready_stage', 'stage'), label='delivery')
                alias(p['player_alias'], player=True); alias(p['recipient_alias'], actor=True)
                if p['player_alias'] == p['recipient_alias']: raise ValueError('Delivery recipient must differ from player')
                _integer(p['item'], 1, 0xFDFFFFFF, 'delivery item')
                _integer(p['count'], 1, 1000000, 'delivery count')
                if not p['requires_stage'] < p['ready_stage'] < p['stage']:
                    raise ValueError('Delivery stages must increase: collect, ready, delivered')
                interactions.append((p['recipient_alias'], p['ready_stage']))
            elif kind == 'escort':
                _shape(p, ('id', 'alias', 'destination', 'requires_stage', 'stage', 'fail_stage',
                           'timeout_seconds', 'arrival_distance', 'speed'), label='escort')
                alias(p['alias'], actor=True, mortal=True)
                _integer(p['destination'], 1, 0xFDFFFFFF, 'escort destination')
                _number(p['timeout_seconds'], 1, 86400, 'escort timeout seconds')
                _number(p['arrival_distance'], 32, 512, 'escort arrival distance')
                _number(p['speed'], 0, 1, 'escort walk/run fraction')
                active_actors.append((p['alias'], p['requires_stage']))
            elif kind == 'defense':
                _shape(p, ('id', 'controller_alias', 'protected_aliases', 'requires_stage', 'stage', 'fail_stage', 'seconds'),
                       ('enemy_aliases',), label='defense')
                alias(p['controller_alias'], player=True)
                members = _list(p['protected_aliases'], 'protected aliases', 32)
                if not members: raise ValueError('Defense needs at least one protected actor')
                enemies = _list(p.get('enemy_aliases', []), 'defense enemies', 32)
                _unique(members + enemies, 'defense actor alias')
                for member in members:
                    alias(member, actor=True, mortal=True)
                    active_actors.append((member, p['requires_stage']))
                for enemy in enemies: alias(enemy, actor=True, mortal=True)
                _number(p['seconds'], 1, 86400, 'defense seconds')
            elif kind == 'investigation':
                from quest_systems import validate_investigation
                validate_investigation(p, blueprint, plan, interactions)
            else:
                _shape(p, ('id', 'alias', 'nodes'), label='conversation')
                alias(p['alias'],speaker=True)
                nodes = _list(p['nodes'], 'conversation nodes', 32)
                if not nodes: raise ValueError('Conversation needs a node')
                _unique([n['requires_stage'] for n in nodes], 'conversation node stage')
                for node in nodes:
                    _shape(node, ('local_id', 'requires_stage', 'title', 'text', 'choices'), label='conversation node')
                    _integer(node['local_id'], 0x801, 0xFFFFFF, 'message local ID')
                    _text(node['title'], 'message title', 100); _text(node['text'], 'message text', 4096)
                    if not node['text'].strip(): raise ValueError('Conversation text cannot be empty')
                    choices = _list(node['choices'], 'conversation choices', 9)
                    if not 1 <= len(choices) <= 9: raise ValueError('Conversation needs 1..9 player choices')
                    for choice in choices:
                        _shape(choice, ('text', 'stage'), label='conversation choice')
                        _text(choice['text'], 'choice text', 100)
                        if not choice['text'].strip(): raise ValueError('Choice text cannot be empty')
                        if choice['stage'] <= node['requires_stage']: raise ValueError('Conversation choices must advance to a later stage')
                    _unique([c['text'].casefold() for c in choices], 'choice text')
                    interactions.append((p['alias'], node['requires_stage']))
                    form = (len(plan['masters']) << 24) | node['local_id']
                    if str(form) in plan.get('local_forms', {}) or node['local_id'] == 0x800:
                        raise ValueError('Conversation message collides with an allocated form ID')
                    ids.append(form)
                    plan.setdefault('local_forms', {})[str(form)] = 'MESG'
                    allocated_names.append(f'CKWTMenu_{node["local_id"]:06X}_{p["id"]}'.casefold())
            for stage in _stages(p):
                _integer(stage, 0, 65534, 'pattern stage')
                if stage not in stages: raise ValueError('Pattern stage does not exist')
            if kind != 'conversation':
                active = p['requires_stage']
                if stages[active]['complete'] or stages[active]['fail']: raise ValueError('Pattern active stage cannot finish the quest')
                if p['stage'] <= active: raise ValueError('Pattern success must follow its active stage')
                if kind == 'delivery' and (stages[p['ready_stage']]['complete'] or stages[p['ready_stage']]['fail']):
                    raise ValueError('Delivery ready stage cannot finish the quest before transfer')
            else:
                if any(stages[n['requires_stage']]['complete'] or stages[n['requires_stage']]['fail'] for n in p['nodes']):
                    raise ValueError('Conversation node stage cannot finish the quest')
            if kind in ('escort', 'defense'):
                if p['fail_stage'] <= p['requires_stage'] or p['fail_stage'] == p['stage']:
                    raise ValueError('Pattern failure must be distinct and follow its active stage')
                if any(r['stage'] == p['fail_stage'] for r in blueprint.get('rewards', [])):
                    raise ValueError('Escort/defense failure stages cannot pay success rewards')
    _unique(interactions, 'activation owner at alias/stage')
    _unique([clue['objective'] for case in blueprint.get('investigations',[]) for clue in case['clues']], 'evidence objective')
    _unique(active_actors, 'active escort/protected actor at stage')
    _unique(ids, 'message form ID')
    _unique(allocated_names, 'generated Editor ID')
    from quest_ai_packages import prepare as prepare_packages
    prepare_packages(blueprint, plan)


def reference_rules(blueprint, plan):
    aliases = {a['id']: a for a in plan['aliases']}
    def actor(alias):
        fill = aliases[alias]['fill']
        return fill['form'], {b'NPC_'} if fill['kind'] == 'unique_actor' else {b'ACHR', b'PLYR'}
    for p in blueprint.get('deliveries', []):
        yield p['item'], ITEM_TYPES
        yield actor(p['recipient_alias'])
    for p in blueprint.get('escorts', []):
        yield actor(p['alias'])
        yield p['destination'], {b'REFR', b'ACHR'}
    for p in blueprint.get('defenses', []):
        for member in p['protected_aliases'] + p.get('enemy_aliases', []): yield actor(member)


def _form_expression(form, blueprint):
    masters = blueprint.get('masters', ['Fallout4.esm'])
    index = form >> 24
    if index > len(masters): raise ValueError('Pattern form does not resolve in declared masters')
    name = blueprint['plugin'] if index == len(masters) else masters[index]
    # Plugin names have already passed the native writer's basename validation.
    return f'Game.GetFormFromFile({form & 0xFFFFFF}, "{name}")'


def _event(name, params, body):
    return [f'Event {name}({params})', *['    '+line for line in body], 'EndEvent', '']


def _reset_alias(state=(), cleanup=()):
    # Each run owns three timer IDs. Cancellation alone cannot retract a timer
    # event that is already queued when Reset runs.
    return _event('OnAliasReset', '', ['Int oldRun = CKWTRun', 'CKWTRun += 3', *state,
        'CancelTimer(oldRun + 1)', 'CancelTimer(oldRun + 2)', 'CancelTimer(oldRun + 3)',
        'UnregisterForAllEvents()', *cleanup])


def _lifecycle(reset=(), cleanup=(), release=()):
    return (_event('OnAliasInit', '', ['Int run = CKWTRun', 'RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")',
                                     'StartTimer(0.1, run + 2)', 'CKWTCheck(run)']) +
            _event('Quest.OnStageSet', 'Quest akSender, int auiStageID, int auiItemID', ['CKWTCheck(CKWTRun)']) +
            _event('OnAliasShutdown', '', [*release, 'CancelTimer(CKWTRun + 1)', 'CancelTimer(CKWTRun + 2)',
                                           'CancelTimer(CKWTRun + 3)', 'UnregisterForAllEvents()', *cleanup]) +
            _reset_alias([*reset, *release], cleanup))


def _startup_retry():
    # Alias initialization precedes the startup stage. Its stage event can also
    # arrive while IsRunning is false, so finish the callback and retry by timer.
    return ['    If run != CKWTRun', '        Return', '    EndIf',
            '    If q && q.IsStarting()', '        StartTimer(0.1, run + 2)',
            '        Return', '    EndIf']


def _guard(stage, target=None):
    return f'!q || !q.IsRunning() || q.GetStage() != {stage}' + (f' || q.GetStageDone({target})' if target is not None else '')


def _resolve_lines(active, target, failed, validation, before=(), after=(), on_claim=()):
    """One script owns both outcomes; claim saved state before native calls.

Native reads may yield to another event. Therefore the resolution flag is
checked/assigned AFTER all reads, with no native/latent call between those two
operations. Competing callbacks cannot both execute terminal SetStage calls.
"""
    return ['Function CKWTResolve(Bool success, Int run)', '    Quest q = GetOwningQuest()',
            f'    If {_guard(active)}', '        Return', '    EndIf', *before,
            '    If success', *validation, '    EndIf',
            '    If CKWTResolved || run != CKWTRun', '        Return', '    EndIf', '    CKWTResolved = True',
            '    CancelTimer(run + 1)', *on_claim, f'    If q.IsRunning() && q.GetStage() == {active} && run == CKWTRun',
            '        If success', f'            q.SetStage({target})', '        Else',
            f'            q.SetStage({failed})', '        EndIf', '    EndIf', *after,
            'EndFunction', '']


def augment_scripts(blueprint, plan, prefix, alias_scripts, sources):
    """Attach independent alias scripts: no generated fragment-type conversions."""
    def attach(alias, suffix, lines):
        name = prefix + suffix
        if len(name) > 38: raise ValueError('Generated pattern script name exceeds Bethesda compiler limit')
        if name in sources: raise ValueError('Generated pattern script identity collision')
        sources[name] = '\n'.join([f'Scriptname {name} extends ReferenceAlias', '', 'Int CKWTRun = 0', '', *lines]) + '\n'
        alias_scripts.setdefault(alias, []).append({'name': name, 'properties': []})

    def suffix(kind, pattern, extra=''):
        # Saved state must stay on the same script when recipes are reordered.
        token = hashlib.sha256((kind+':'+pattern['id'].casefold()+':'+str(extra)).encode()).hexdigest()[:4]
        return '_'+kind+token

    from quest_systems import investigation_scripts
    for pattern in blueprint.get('investigations', []):
        investigation_scripts(pattern, attach, suffix)

    for index, p in enumerate(blueprint.get('deliveries', [])):
        active, ready, target = p['requires_stage'], p['ready_stage'], p['stage']
        item = _form_expression(p['item'], blueprint)
        lines = _lifecycle(cleanup=['RemoveAllInventoryEventFilters()'])
        lines += _event('OnPlayerLoadGame', '', ['Int run = CKWTRun', 'RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")', 'CKWTCheck(run)'])
        lines += _event('OnItemAdded', 'Form akBaseItem, int aiItemCount, ObjectReference akItemReference, ObjectReference akSourceContainer', ['CKWTCheck(CKWTRun)'])
        lines += _event('OnTimer', 'int aiTimerID', ['Int run = CKWTRun', 'If aiTimerID == run + 2', '    CKWTCheck(run)', 'EndIf'])
        lines += ['Function CKWTCheck(Int run)', '    Quest q = GetOwningQuest()', *_startup_retry(), f'    Form item = {item}',
                  '    If !item', '        Return', '    EndIf', f'    If {_guard(active, ready)}',
                  '        If run == CKWTRun', '            RemoveInventoryEventFilter(item)', '        EndIf',
                  '        Return', '    EndIf',
                  '    If run != CKWTRun', '        Return', '    EndIf',
                  '    AddInventoryEventFilter(item)', f'    If Game.GetPlayer().GetItemCount(item) >= {p["count"]}',
                  f'        If q.IsRunning() && q.GetStage() == {active} && run == CKWTRun', f'            q.SetStage({ready})',
                  '        EndIf', '    EndIf', 'EndFunction', '']
        attach(p['player_alias'], suffix('I', p), lines)
        lines = ['Bool CKWTBusy = False', 'Bool CKWTDelivered = False', '']
        lines += _reset_alias(['CKWTBusy = False', 'CKWTDelivered = False'])
        lines += _event('OnActivate', 'ObjectReference akActionRef', [
            'Int run = CKWTRun', 'Quest q = GetOwningQuest()', f'If akActionRef != Game.GetPlayer() || {_guard(ready, target)}',
            '    Return', 'EndIf', 'If CKWTBusy || CKWTDelivered || run != CKWTRun',
            '    Return', 'EndIf', 'CKWTBusy = True', f'Form item = {item}',
            'Actor recipient = GetActorRef()', 'Actor player = Game.GetPlayer()',
            f'If item && recipient && !recipient.IsDead() && player.GetItemCount(item) >= {p["count"]}',
            '    int before = recipient.GetItemCount(item)', '    int playerBefore = player.GetItemCount(item)',
            f'    If q.IsRunning() && q.GetStage() == {ready} && !q.GetStageDone({target}) && run == CKWTRun',
            f'        player.RemoveItem(item, {p["count"]}, True, recipient)',
            f'        If recipient.GetItemCount(item) >= before + {p["count"]} && player.GetItemCount(item) <= playerBefore - {p["count"]} && run == CKWTRun',
            '            CKWTDelivered = True', f'            If q.IsRunning() && q.GetStage() == {ready} && run == CKWTRun',
            f'                q.SetStage({target})', '            EndIf', '        Else',
            '            Debug.Notification("The delivery could not be confirmed. Check your inventory.")',
            '        EndIf', '    EndIf',
            'ElseIf item && player.GetItemCount(item) < '+str(p['count']),
            '    Debug.Notification("You no longer have all the required delivery items.")',
            'EndIf', 'If run == CKWTRun', '    CKWTBusy = False', 'EndIf'])
        attach(p['recipient_alias'], suffix('D', p), lines)

    for index, p in enumerate(blueprint.get('escorts', [])):
        active, target, failed = p['requires_stage'], p['stage'], p['fail_stage']
        destination = _form_expression(p['destination'], blueprint)
        owned_package = next(row['form'] for row in plan['travel_packages']
                             if row['alias'] == p['alias'] and row['requires_stage'] == active)
        package = _form_expression(owned_package, blueprint)
        lines = ['Bool CKWTStarted = False', 'Bool CKWTResolved = False', 'Actor CKWTTraveler', '']
        lines += _lifecycle(reset=['CKWTStarted = False', 'CKWTResolved = False'],
                            release=['Actor traveler = CKWTTraveler', 'CKWTTraveler = None'],
                            cleanup=['If traveler && !traveler.IsDead()', '    traveler.EvaluatePackage(True)', 'EndIf'])
        lines += _event('OnLoad', '', ['CKWTCheck(CKWTRun)'])
        lines += _event('OnDeath', 'Actor akKiller', ['CKWTCheck(CKWTRun)'])
        for event, parameter in (('OnPackageStart', 'akNewPackage'), ('OnPackageEnd', 'akOldPackage')):
            body = ['Int run = CKWTRun', f'Package ownedPackage = {package} as Package',
                    f'If !ownedPackage || {parameter} != ownedPackage', '    Return', 'EndIf',
                    'Quest q = GetOwningQuest()', 'Actor traveler = GetActorRef()',
                    f'ObjectReference destination = {destination} as ObjectReference',
                    'If q && traveler && destination',
                    f'    Debug.Trace("CKWT_ESCORT {p["id"]} {event} package=" + {parameter} + " distance=" + traveler.GetDistance(destination) + " stage=" + q.GetStage())',
                    'EndIf']
            if event == 'OnPackageEnd': body.append('CKWTCheck(run)')
            lines += _event(event, 'Package '+parameter, body)
        lines += _event('OnTimer', 'int aiTimerID', ['Int run = CKWTRun', 'If aiTimerID == run + 2 || aiTimerID == run + 3', '    CKWTCheck(run)',
                                                 'ElseIf aiTimerID == run + 1',
                                                 f'    Debug.Trace("CKWT_ESCORT {p["id"]} timeout stage=" + GetOwningQuest().GetStage())',
                                                 '    CKWTFail(run)', 'EndIf'])
        lines += _resolve_lines(active, target, failed,
            ['        If !traveler || traveler.IsDead() || !destination || !CKWTAtDestination(traveler, destination)',
             '            success = False', '        EndIf'],
            before=['    Actor traveler = GetActorRef()', f'    ObjectReference destination = {destination} as ObjectReference'],
            after=['    If traveler && !traveler.IsDead()', '        traveler.EvaluatePackage(True)', '    EndIf'],
            on_claim=['    CancelTimer(run + 3)', '    If traveler && destination',
                      f'        Debug.Trace("CKWT_ESCORT {p["id"]} resolve success=" + success + " distance=" + traveler.GetDistance(destination) + " dead=" + traveler.IsDead() + " combat=" + traveler.IsInCombat() + " loaded=" + traveler.Is3DLoaded() + " package=" + traveler.GetCurrentPackage() + " stage=" + q.GetStage() + " actor=(" + traveler.GetPositionX() + "," + traveler.GetPositionY() + "," + traveler.GetPositionZ() + ") target=(" + destination.GetPositionX() + "," + destination.GetPositionY() + "," + destination.GetPositionZ() + ")")',
                      '    EndIf'])
        lines += ['Function CKWTFail(Int run)', '    CKWTResolve(False, run)', 'EndFunction', '',
                  'Bool Function CKWTAtDestination(Actor traveler, ObjectReference destination)',
                  '    If traveler.GetWorldSpace() != destination.GetWorldSpace()', '        Return False', '    EndIf',
                  '    If !traveler.GetWorldSpace() && traveler.GetParentCell() != destination.GetParentCell()',
                  '        Return False', '    EndIf', '    Float distance = traveler.GetDistance(destination)',
                  f'    Return distance >= 0.0 && distance <= {float(p["arrival_distance"])}', 'EndFunction', '',
                  'Function CKWTCheck(Int run)', '    Quest q = GetOwningQuest()', *_startup_retry(), f'    If {_guard(active, target)}',
                  '        CancelTimer(run + 1)', '        CancelTimer(run + 3)',
                  '        If CKWTTraveler && !CKWTTraveler.IsDead()', '            CKWTTraveler.EvaluatePackage(True)',
                  '        EndIf', '        Return', '    EndIf',
                  '    Actor traveler = GetActorRef()', f'    ObjectReference destination = {destination} as ObjectReference',
                  '    If !traveler || traveler.IsDead() || !destination', '        CKWTFail(run)', '        Return', '    EndIf',
                  '    If run != CKWTRun', '        Return', '    EndIf',
                  '    CKWTTraveler = traveler',
                  '    If CKWTAtDestination(traveler, destination)',
                  f'        If q.IsRunning() && q.GetStage() == {active} && !traveler.IsDead()',
                  '            CKWTResolve(True, run)', '        EndIf', '        Return', '    EndIf',
                  '    If CKWTResolved || run != CKWTRun', '        Return', '    EndIf',
                  '    If !CKWTStarted', '        CKWTStarted = True', f'        StartTimer({float(p["timeout_seconds"])}, run + 1)',
                  f'        Debug.Trace("CKWT_ESCORT {p["id"]} package_evaluate distance=" + traveler.GetDistance(destination))',
                  '        traveler.EvaluatePackage(True)', '    EndIf',
                  f'    If q.IsRunning() && q.GetStage() == {active} && !CKWTResolved && run == CKWTRun',
                  '        StartTimer(0.5, run + 3)', '    EndIf', 'EndFunction', '']
        attach(p['alias'], suffix('E', p), lines)

    library = prefix + '_P'
    functions = [f'Scriptname {library} Hidden', '']
    for index, p in enumerate(blueprint.get('defenses', [])):
        active, target, failed = p['requires_stage'], p['stage'], p['fail_stage']
        name = 'CKWTDefense_'+p['id']
        functions += [f'Bool Function {name}(Quest q) Global', f'    If {_guard(active, target)}',
                      '        Return False', '    EndIf']
        for member in p['protected_aliases']:
            functions += [f'    ReferenceAlias a{member} = q.GetAlias({member}) as ReferenceAlias',
                          f'    If !a{member}', '        Return False', '    EndIf',
                          f'    Actor actor{member} = a{member}.GetActorRef()', f'    If !actor{member} || actor{member}.IsDead()',
                          '        Return False', '    EndIf']
        functions += [f'    Return q.IsRunning() && q.GetStage() == {active}', 'EndFunction', '']
        lines = ['Bool CKWTStarted = False', 'Bool CKWTResolved = False', '']
        lines += _event('OnAliasInit', '', ['Int run = CKWTRun', 'RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")', 'StartTimer(0.1, run + 2)', 'CKWTRegister()', 'CKWTCheck(run)'])
        lines += _event('OnPlayerLoadGame', '', ['Int run = CKWTRun', 'RegisterForRemoteEvent(GetOwningQuest(), "OnStageSet")', 'CKWTRegister()', 'CKWTCheck(run)'])
        lines += _event('Quest.OnStageSet', 'Quest akSender, int auiStageID, int auiItemID', ['CKWTCheck(CKWTRun)'])
        lines += _event('Actor.OnDeath', 'Actor akSender, Actor akKiller', ['CKWTCheck(CKWTRun)'])
        lines += _event('ObjectReference.OnLoad', 'ObjectReference akSender', ['CKWTCheck(CKWTRun)'])
        lines += _event('OnAliasShutdown', '', ['CancelTimer(CKWTRun + 2)', 'CancelTimer(CKWTRun + 1)', 'UnregisterForAllEvents()'])
        lines += _reset_alias(['CKWTStarted = False', 'CKWTResolved = False'])
        lines += _event('OnTimer', 'int aiTimerID', ['Int run = CKWTRun', 'If aiTimerID == run + 2', '    CKWTCheck(run)',
                                                 'ElseIf aiTimerID == run + 1 && CKWTStarted', '    CKWTResolve(True, run)', 'EndIf'])
        lines += _resolve_lines(active, target, failed, [f'        success = {library}.{name}(q)'])
        lines += ['Function CKWTRegister()', '    Quest q = GetOwningQuest()', '    If !q', '        Return', '    EndIf']
        for member in p['protected_aliases']:
            lines += [f'    ReferenceAlias a{member} = q.GetAlias({member}) as ReferenceAlias', f'    If a{member}',
                      f'        Actor actor{member} = a{member}.GetActorRef()', f'        If actor{member}',
                      f'            RegisterForRemoteEvent(actor{member}, "OnDeath")',
                      f'            RegisterForRemoteEvent(actor{member}, "OnLoad")', '        EndIf', '    EndIf']
        lines += ['EndFunction', '']
        lines += ['Function CKWTCheck(Int run)', '    Quest q = GetOwningQuest()', *_startup_retry(), f'    If {_guard(active, target)}',
                  '        CancelTimer(run + 1)', '        Return', '    EndIf', f'    If !{library}.{name}(q)',
                  '        CKWTResolve(False, run)', '        Return', '    EndIf', '    If CKWTStarted || CKWTResolved || run != CKWTRun',
                  '        Return', '    EndIf', '    CKWTStarted = True', f'    StartTimer({float(p["seconds"])}, run + 1)']
        if p.get('enemy_aliases'):
            member = p['protected_aliases'][0]
            lines += [f'    ReferenceAlias defendedAlias = q.GetAlias({member}) as ReferenceAlias',
                      '    Actor defended = defendedAlias.GetActorRef()']
            for enemy in p['enemy_aliases']:
                lines += [f'    ReferenceAlias enemyAlias{enemy} = q.GetAlias({enemy}) as ReferenceAlias',
                          f'    If enemyAlias{enemy}', f'        Actor enemy{enemy} = enemyAlias{enemy}.GetActorRef()',
                          f'        If enemy{enemy} && !enemy{enemy}.IsDead() && defended && !defended.IsDead() && q.GetStage() == {active} && run == CKWTRun',
                          f'            enemy{enemy}.StartCombat(defended)', '        EndIf', '    EndIf']
        lines += ['EndFunction', '']
        attach(p['controller_alias'], suffix('T', p), lines)
    if blueprint.get('defenses'): sources[library] = '\n'.join(functions)

    for index, p in enumerate(blueprint.get('conversations', [])):
        body = ['Int run = CKWTRun', 'If akActionRef != Game.GetPlayer()', '    Return', 'EndIf',
                'If CKWTBusy || run != CKWTRun', '    Return', 'EndIf', 'CKWTBusy = True',
                'Quest q = GetOwningQuest()', 'If q && q.IsRunning()']
        for node in sorted(p['nodes'], key=lambda n: n['requires_stage']):
            active = node['requires_stage']
            form = (len(plan['masters']) << 24) | node['local_id']
            body += [f'    If q.GetStage() == {active}', f'        Message menu = {_form_expression(form, blueprint)} as Message',
                     '        If menu && run == CKWTRun', '            int selected = menu.Show()',
                     f'            If q.IsRunning() && q.GetStage() == {active} && run == CKWTRun']
            for choice_index, choice in enumerate(node['choices']):
                body += [f'                If selected == {choice_index}', f'                    q.SetStage({choice["stage"]})', '                EndIf']
            body += ['            EndIf', '        EndIf', '    EndIf']
        body += ['EndIf', 'If run == CKWTRun', '    CKWTBusy = False', 'EndIf']
        attach(p['alias'], suffix('C', p), ['Bool CKWTBusy = False', ''] + _reset_alias(['CKWTBusy = False']) +
               _event('OnActivate', 'ObjectReference akActionRef', body))


def append_messages(raw, blueprint, plan):
    """Append real message boxes with native quest-stage button conditions."""
    from quest_contacts import condition
    messages = []
    own = len(plan['masters']) << 24
    for p in blueprint.get('conversations', []):
        for node in p['nodes']:
            editor_id = f'CKWTMenu_{node["local_id"]:06X}_{p["id"]}'
            fields = [(b'EDID', zstr(editor_id)), (b'DESC', zstr(node['text'])), (b'FULL', zstr(node['title'])),
                      (b'INAM', struct.pack('<I', 0)), (b'QNAM', struct.pack('<I', own | 0x800)), (b'DNAM', struct.pack('<I', 1))]
            for choice in node['choices']:
                fields += [(b'ITXT', zstr(choice['text'])), (b'CTDA', condition(58, own | 0x800, node['requires_stage']))]
            messages.append(Record(b'MESG', own | node['local_id'], 0, b''.join(sub(k, v) for k, v in fields), TAIL))
    if not messages: return raw
    result = bytearray(raw + group(b'MESG', 0, b''.join(packed(m) for m in messages)))
    # HEDR offsets are fixed by our QUST writer; preserve existing record count.
    count, next_id = struct.unpack_from('<II', result, 34)
    struct.pack_into('<II', result, 34, count + len(messages), max(next_id, max(m.form_id & 0xFFFFFF for m in messages) + 1))
    return bytes(result)


def inspect_messages(parsed, quest_form):
    """Independent, strict semantic reader for generated native message records."""
    result = []
    for record in parsed:
        if record.signature != b'MESG': continue
        if record.flags & 0x20 or record.form_id >> 24 != quest_form >> 24:
            raise ValueError('Message must be an undeleted record owned by this plugin')
        row = {'form': record.form_id, 'buttons': []}
        seen = set()
        for sig, value in record.subs():
            if sig in (b'EDID', b'DESC', b'FULL', b'INAM', b'QNAM', b'DNAM'):
                if sig in seen: raise ValueError('Duplicate message '+sig.decode())
                seen.add(sig)
            if sig in (b'EDID', b'DESC', b'FULL'):
                if not value.endswith(b'\0'): raise ValueError('Message text lacks terminator')
                row[{b'EDID':'editor_id', b'DESC':'text', b'FULL':'title'}[sig]] = value[:-1].decode('utf-8')
            elif sig in (b'INAM', b'QNAM', b'DNAM'):
                if len(value) != 4: raise ValueError('Invalid native message field')
                number = struct.unpack('<I', value)[0]
                expected = {b'INAM': 0, b'QNAM': quest_form, b'DNAM': 1}[sig]
                if number != expected: raise ValueError('Unsupported native message owner, icon or flags')
                row[{b'INAM':'icon', b'QNAM':'quest', b'DNAM':'flags'}[sig]] = number
            elif sig == b'ITXT':
                if not value.endswith(b'\0'): raise ValueError('Message button lacks terminator')
                row['buttons'].append({'text': value[:-1].decode('utf-8'), 'conditions': []})
            elif sig == b'CTDA':
                if not row['buttons'] or len(value) != 32: raise ValueError('Invalid message button condition')
                flags, comparison, function, param1, param2, run_on, reference, unknown = struct.unpack('<B3xfH2xIIiIi', value)
                row['buttons'][-1]['conditions'].append(dict(flags=flags, value=comparison, function=function,
                    parameter1=param1, parameter2=param2, run_on=run_on, reference=reference, unknown=unknown))
            else: raise ValueError('Unsupported message subrecord '+sig.decode())
        if seen != {b'EDID', b'DESC', b'FULL', b'INAM', b'QNAM', b'DNAM'} or not 1 <= len(row['buttons']) <= 9:
            raise ValueError('Incomplete native conversation message')
        for button in row['buttons']:
            if len(button['conditions']) != 1: raise ValueError('Message button needs its stage condition')
            c = button['conditions'][0]
            if c['flags'] != 0 or c['function'] != 58 or c['parameter1'] != quest_form or c['parameter2'] or c['run_on'] or c['reference'] or c['unknown'] != -1:
                raise ValueError('Unsupported native message condition')
            if not math.isfinite(c['value']) or c['value'] != int(c['value']) or not 0 <= c['value'] <= 65534:
                raise ValueError('Invalid native message stage comparison')
        result.append(row)
    return sorted(result, key=lambda row: row['form'])


def expand_recipe(blueprint, spec):
    """Idempotent explicit recipe expansion; reject unrelated row replacement."""
    _shape(spec, ('kind', 'pattern'), ('stages', 'objectives', 'aliases', 'actors', 'contacts', 'rewards'), 'pattern recipe')
    if spec['kind'] not in KINDS: raise ValueError('Unknown recipe kind: '+str(spec['kind']))
    result = copy.deepcopy(blueprint)
    field, pattern = KINDS[spec['kind']], copy.deepcopy(spec['pattern'])
    _identifier(pattern.get('id'), 'pattern ID')
    rows = result.setdefault(field, [])
    previous = next((p for p in rows if p['id'].casefold() == pattern['id'].casefold()), None)
    if previous:
        stable = ('id', 'alias', 'player_alias', 'recipient_alias', 'controller_alias', 'requires_stage', 'ready_stage', 'stage', 'fail_stage','review_alias','insufficient_stage')
        if any(previous.get(k) != pattern.get(k) for k in stable): raise ValueError('Keep stable pattern identity, aliases and stage IDs')
        if spec['kind'] == 'conversation':
            old_nodes = {n['requires_stage']: n['local_id'] for n in previous['nodes']}
            new_nodes = {n['requires_stage']: n['local_id'] for n in pattern['nodes']}
            if any(new_nodes.get(k) != v for k, v in old_nodes.items()): raise ValueError('Keep stable conversation node stages and message IDs')
        if spec['kind'] == 'investigation':
            from quest_systems import preserve_clues
            preserve_clues(previous,pattern)
        rows[rows.index(previous)] = pattern
    else: rows.append(pattern)
    owned_stages = _stages(previous) if previous else set()
    for key, identity in (('stages', 'index'), ('objectives', 'index'), ('aliases', 'id'),
                          ('actors', 'editor_id'), ('contacts', 'editor_id'), ('rewards', 'stage')):
        incoming = _list(spec.get(key, []), 'recipe '+key, 128)
        for row in incoming:
            destination = result.setdefault(key, [])
            old = next((r for r in destination if r[identity] == row[identity]), None)
            if old == row: continue
            if old:
                if key not in ('stages', 'objectives', 'rewards') or row[identity] not in owned_stages:
                    raise ValueError('Recipe would overwrite unrelated '+key+' identity; use an explicit blueprint patch')
                destination[destination.index(old)] = copy.deepcopy(row)
            else: destination.append(copy.deepcopy(row))
    from quest_native import scripts_for
    scripts_for(result)
    return result
