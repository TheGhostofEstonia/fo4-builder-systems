"""Quest Workshop native authoring: explicit blueprints -> compiled, native QUST plugins.

No live editor memory writes. Publication is new-file-only and CK save/reopen is
verified semantically, because CK may compress and reorder native data.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
GAME = ROOT.parents[1]
sys.path.insert(0, str(ROOT.parent / 'FalloutAnimationPipeline'))
from game_test.plugin_records import records
from installation import digest, transact
from quest_native_records import build_plugin, inspect_plugin

EVENTS = {
    'OnActivate': ('ObjectReference akActionRef', 'akActionRef'),
    'OnTriggerEnter': ('ObjectReference akActionRef', 'akActionRef'),
    'OnDeath': ('Actor akKiller', 'akKiller'),
    'OnContainerChanged': ('ObjectReference akNewContainer, ObjectReference akOldContainer', 'akNewContainer'),
    'OnLocationChange': ('Location akOldLoc, Location akNewLoc', None),
}
RECORD_KEYS = ('schema', 'plugin', 'masters', 'quest', 'stages', 'objectives', 'aliases')
REFERENCE_TYPES = {b'REFR', b'ACHR', b'PLYR', b'PARW', b'PBAR', b'PCON', b'PFLA', b'PGRE', b'PHZD', b'PMIS'}


def read_json(path):
    raw = Path(path).read_bytes()
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError('Blueprint/report exceeds 8 MiB')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate JSON key: ' + key)
            result[key] = value
        return result
    return json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def keys(value, allowed, label):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ValueError('Unknown fields or invalid object in ' + label)


def integer(value, label, maximum=65534):
    if type(value) is not int or not 0 <= value <= maximum:
        raise ValueError(label + ' must be an integer from 0 to ' + str(maximum))
    return value


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,100}', value):
        raise ValueError('Expected a Papyrus identifier of at most 101 characters')
    return value


def record_plan(blueprint):
    keys(blueprint, (*RECORD_KEYS, 'properties', 'events', 'instructions', 'contacts', 'actors', 'kill_groups', 'rewards',
                     'deliveries', 'escorts', 'defenses', 'conversations', 'investigations','world_changes','props','fx_cues'), 'blueprint')
    plan = {key: copy.deepcopy(blueprint[key]) for key in RECORD_KEYS if key in blueprint}
    plan.setdefault('masters', ['Fallout4.esm'])
    for stage in plan.get('stages', []):
        stage.pop('code', None)
        stage.setdefault('log', '')
        for flag in ('start', 'complete', 'fail'):
            stage.setdefault(flag, False)
    from quest_contacts import prepare
    prepare(blueprint.get('contacts', []), plan)
    from quest_encounters import prepare as prepare_encounters
    prepare_encounters(blueprint, plan)
    from quest_props import prepare as prepare_props
    prepare_props(blueprint, plan)
    from quest_patterns import prepare as prepare_patterns
    prepare_patterns(blueprint, plan)
    return plan


def scripts_for(blueprint):
    """Produce ordinary CK fragment source and alias scripts with exact VMAD links."""
    plan = record_plan(blueprint)
    # Validate native data before it can enter source or filenames.
    build_plugin(plan)
    quest = identifier(plan['quest']['editor_id'])
    own_form = (len(plan['masters']) << 24) | 0x800
    # Include the plugin identity to avoid script collisions between separate quests.
    tag = hashlib.sha256((plan['plugin'].lower() + ':' + quest.lower()).encode()).hexdigest()[:8]
    # Bethesda's installed compiler caps an unqualified script name at 38 chars.
    prefix = 'CKWT_' + quest[:17] + '_' + tag
    from quest_encounters import script_parts
    before, after, helpers, callbacks, libraries = script_parts(blueprint, prefix)
    stage_ids = {stage['index'] for stage in plan['stages']}
    alias_ids = {alias['id'] for alias in plan['aliases']}
    fx_scripts={}
    for binding in blueprint.get('fx_cues', []):
        keys(binding, ('alias','requires_stage','shutoff_stage','uninterrupted_stage'), 'FX cue')
        alias=integer(binding['alias'],'FX cue alias',32767)
        gate,stopped,finished=[integer(binding[k],k) for k in ('requires_stage','shutoff_stage','uninterrupted_stage')]
        if alias not in alias_ids or len({gate,stopped,finished})!=3 or not {gate,stopped,finished}<=stage_ids:
            raise ValueError('FX cues require a bound cue alias and distinct declared decision and outcome stages.')
        if next(a for a in plan['aliases'] if a['id']==alias)['fill']['kind']!='reference':
            raise ValueError('The FX cue alias must point to a placed reference.')
        gates=fx_scripts.setdefault(alias,{})
        if gate in gates:raise ValueError('Duplicate FX decision for the same cue alias and stage')
        gates[gate]=(stopped,finished)
        before.setdefault(gate,[]).append(f'(GetAlias({alias}) as {prefix}_FX{alias}).Watch()')
    declarations, properties, seen = [], [], set()
    for prop in blueprint.get('properties', []):
        keys(prop, ('name', 'type', 'form', 'alias'), 'property')
        name = identifier(prop['name'])
        if name.lower().startswith('ckwt'): raise ValueError('CKWT property names are reserved for generated helpers')
        if name.lower() in seen:
            raise ValueError('Duplicate property: ' + name)
        seen.add(name.lower())
        kind = prop['type']
        if kind == 'ReferenceAlias':
            if set(prop) != {'name', 'type', 'alias'} or type(prop['alias']) is not int or prop['alias'] not in alias_ids:
                raise ValueError('ReferenceAlias property needs an existing alias ID')
            value = {'name': name, 'type': 'object', 'form': own_form, 'alias': prop['alias']}
        elif kind in ('Scene', 'ObjectReference', 'Quest', 'Actor', 'Form', 'GlobalVariable', 'Message', 'Location'):
            if set(prop) != {'name', 'type', 'form'}:
                raise ValueError(kind + ' property needs a resolved form ID')
            value = {'name': name, 'type': 'object', 'form': integer(prop['form'], name, 0xFDFFFFFF), 'alias': -1}
        else:
            raise ValueError('Unsupported native property type: ' + str(kind))
        declarations.append(f'{kind} Property {name} Auto Const')
        properties.append(value)
    sources, fragments = dict(libraries), []
    from quest_props import sources as prop_sources
    sources.update(prop_sources(blueprint.get('props', []),plan))
    from quest_systems import world_fragments
    world_fragments(blueprint, plan, before, properties, declarations)
    source = [';BEGIN FRAGMENT CODE - Do not edit anything between this and the end comment',
              f'Scriptname {prefix}_Q extends Quest Hidden' + ('' if helpers else ' Const'), '']
    for stage in blueprint['stages']:
        keys(stage, ('index', 'log', 'start', 'complete', 'fail', 'code'), 'stage')
        code = stage.get('code', '')
        if not isinstance(code, str) or '\0' in code or len(code) > 65536:
            raise ValueError('Stage code must be bounded Papyrus text')
        code = code.replace('\r\n', '\n').replace('\r', '\n')
        code = '\n'.join([*before.get(stage['index'], []), code, *after.get(stage['index'], [])]).strip()
        if not code.strip():
            continue
        name = f"Fragment_Stage_{stage['index']:04d}_Item_00"
        fragments.append({'stage': stage['index'], 'index': 0, 'name': name})
        source.extend([f';BEGIN FRAGMENT {name}', f'Function {name}()', ';BEGIN CODE',
                       code, ';END CODE', 'EndFunction', ';END FRAGMENT', ''])
    source.extend([';END FRAGMENT CODE - Do not edit anything between this and the begin comment', '', *declarations, '', *helpers])
    fragment_script = None
    if fragments:
        name = prefix + '_Q'
        sources[name] = '\n'.join(source) + '\n'
        fragment_script = {'name': name, 'properties': properties, 'fragments': fragments}
    elif properties:
        raise ValueError('Properties were supplied but no stage uses a fragment')
    grouped = {}
    for event in blueprint.get('events', []):
        keys(event, ('alias', 'event', 'stage', 'requires_stage', 'player_only', 'location'), 'event')
        alias = integer(event['alias'], 'Event alias', 32767)
        event_name = event['event']
        if alias not in alias_ids or event_name not in EVENTS:
            raise ValueError('Event needs an existing alias and supported event name')
        for key in ('stage', 'requires_stage'):
            if integer(event[key], key) not in stage_ids:
                raise ValueError('Event ' + key + ' does not exist')
        if event['stage'] == event['requires_stage']:
            raise ValueError('Event source and destination stages must differ')
        if type(event.get('player_only', False)) is not bool:
            raise ValueError('player_only must be boolean')
        if event.get('player_only') and EVENTS[event_name][1] is None:
            raise ValueError('This event has no actor parameter to filter')
        if 'location' in event:
            if event_name != 'OnLocationChange' or not integer(event['location'], 'Event location', 0xFDFFFFFF):
                raise ValueError('A location filter needs OnLocationChange and a nonzero Location form')
        rows = grouped.setdefault(alias, {})
        if event_name in rows:
            raise ValueError('Use one binding for each event on an alias')
        rows[event_name] = event
    alias_scripts = {}
    for alias in sorted(set(grouped) | set(callbacks)):
        events = grouped.get(alias, {})
        name = prefix + '_A' + str(alias)
        lines = [f'Scriptname {name} extends ReferenceAlias', '', 'Bool Property Busy = False Auto Hidden', '']
        event_properties = []
        for event_name, event in events.items():
            params, player_param = EVENTS[event_name]
            condition = f"!Busy && q && q.IsRunning() && q.GetStage() == {event['requires_stage']} && !q.GetStageDone({event['stage']})"
            if event.get('player_only'):
                condition += f' && {player_param} == Game.GetPlayer()'
            if 'location' in event:
                lines.extend(['Location Property CKWTDestination Auto Const', ''])
                event_properties.append({'name': 'CKWTDestination', 'type': 'object', 'form': event['location'], 'alias': -1})
                condition += ' && akNewLoc && CKWTDestination && (akNewLoc == CKWTDestination || CKWTDestination.IsChild(akNewLoc))'
            lines.extend([f'Event {event_name}({params})', '    Quest q = GetOwningQuest()',
                          '    If ' + condition, '        Busy = True',
                          f"        q.SetStage({event['stage']})", '        Busy = False', '    EndIf', 'EndEvent', ''])
        for event_name, (params, body) in callbacks.get(alias, {}).items():
            lines.extend([f'Event {event_name}({params})', *body, 'EndEvent', ''])
        sources[name] = '\n'.join(lines)
        alias_scripts[alias] = [{'name': name, 'properties': event_properties}]
    from quest_patterns import augment_scripts
    augment_scripts(blueprint, plan, prefix, alias_scripts, sources)
    for alias,gates in fx_scripts.items():
        name=f'{prefix}_FX{alias}'
        # A QUST stage fragment can retire after it returns. A bound alias
        # owns the subscription across frames and game saves.
        lines=[f'Scriptname {name} extends ReferenceAlias', '', 'Function Watch()',
               '    UPTFXTimedCue cue = GetReference() as UPTFXTimedCue',
               '    If cue', '        RegisterForCustomEvent(cue, "BranchFinished")', '    EndIf','EndFunction','',
               'Event UPTFXTimedCue.BranchFinished(UPTFXTimedCue cue, Var[] result)',
               '    Quest q = GetOwningQuest()',
               '    If !q || !q.IsRunning() || cue != GetReference() || !result || result.Length != 1',
               '        Return','    EndIf']
        for gate,(stopped,finished) in gates.items():
            lines.extend([f'    If q.GetStage() == {gate}', '        UnregisterForCustomEvent(cue, "BranchFinished")',
                          '        If result[0] as Bool',f'            q.SetStage({stopped})','        Else',
                          f'            q.SetStage({finished})','        EndIf','        Return','    EndIf'])
        sources[name]='\n'.join([*lines,'EndEvent',''])
        alias_scripts.setdefault(alias,[]).append({'name':name,'properties':[]})
    build_plugin(plan, fragment_script, alias_scripts)
    return plan, fragment_script, alias_scripts, sources


def check_references(plan, blueprint, game=GAME):
    """Check file-relative master IDs and native types, never current load-order IDs."""
    needed = {}
    speakers={idx for p in blueprint.get('props',[]) for idx in p.get('outcome_start',{}).get('bind_speakers',[])}
    for alias in plan['aliases']:
        fill = alias['fill']
        if alias['id'] in speakers:needed.setdefault(fill['form'], []).append({b'ACHR'})
        needed.setdefault(fill['form'], []).append(REFERENCE_TYPES if fill['kind'] == 'reference' else {b'NPC_'})
    types = {'Scene': {b'SCEN'}, 'ObjectReference': REFERENCE_TYPES, 'Actor': {b'ACHR', b'PLYR'},
             'Quest': {b'QUST'}, 'GlobalVariable': {b'GLOB'}, 'Message': {b'MESG'}, 'Location': {b'LCTN'}, 'Form': None}
    for prop in blueprint.get('properties', []):
        if prop['type'] != 'ReferenceAlias':
            needed.setdefault(prop['form'], []).append(types[prop['type']])
    aliases = {alias['id']: alias for alias in plan['aliases']}
    for event in blueprint.get('events', []):
        if 'location' in event:
            needed.setdefault(event['location'], []).append({b'LCTN'})
        if event['event'] in ('OnDeath', 'OnLocationChange'):
            fill = aliases[event['alias']]['fill']
            needed.setdefault(fill['form'], []).append({b'NPC_'} if fill['kind'] == 'unique_actor' else {b'ACHR', b'PLYR'})
    for group in blueprint.get('kill_groups', []):
        for alias in group['aliases']:
            fill = aliases[alias]['fill']
            needed.setdefault(fill['form'], []).append({b'NPC_'} if fill['kind'] == 'unique_actor' else {b'ACHR', b'PLYR'})
    from quest_patterns import reference_rules
    for form, rule in reference_rules(blueprint, plan):
        needed.setdefault(form, []).append(rule)
    from quest_ai_packages import reference_rules as package_reference_rules
    for form, rule in package_reference_rules(plan):
        needed.setdefault(form, []).append(rule)
    from quest_outcomes import verify_sources
    evidence = verify_sources(blueprint,game,records)
    masters = plan['masters']
    own = (len(masters) << 24) | 0x800
    for form in list(needed):
        if form >> 24 < len(masters): continue
        signature = plan.get('local_forms', {}).get(str(form), 'QUST' if form == own else '')
        if not signature or any(rule is not None and signature.encode() not in rule for rule in needed[form]):
            raise ValueError('Property does not resolve to a compatible master record or this quest')
        needed.pop(form)
        evidence.append({'master': plan['plugin'], 'local_id': f'{form & 0xFFFFFF:06X}', 'signature': signature})
    # PlayerRef is an engine-owned PLYR singleton, not a physical ESM record.
    if 0x14 in needed:
        if any(rule is not None and b'PLYR' not in rule for rule in needed[0x14]):
            raise ValueError('PlayerRef cannot fill this native record type')
        needed.pop(0x14)
        evidence.append({'master': 'Fallout4.esm', 'local_id': '000014', 'signature': 'PLYR', 'editor_id': 'PlayerRef', 'engine_singleton': True})
    for index, name in enumerate(masters):
        path = game / 'Data' / name
        if not path.is_file():
            raise ValueError('Required master missing: ' + name)
        header = next(records(path, {b'TES4'}))
        dependencies = [v.rstrip(b'\0').decode('utf-8') for s, v in header.subs() if s == b'MAST']
        # A light master (ESL flag or .esl file) is still addressed by its master
        # index inside this plugin; only its object IDs are limited to 12 bits.
        light = bool(header.flags & 0x200) or path.suffix.lower() == '.esl'
        if any(dependency.lower() not in [n.lower() for n in masters[:index]] for dependency in dependencies):
            raise ValueError('List every dependency before master ' + name)
        wanted = {form & 0xFFFFFF: rules for form, rules in needed.items() if form >> 24 == index}
        if light and any(local > 0xFFF for local in wanted):
            raise ValueError('Light master ' + name + ' only owns object IDs 000-FFF: ' +
                             ', '.join(f'{v:06X}' for v in sorted(wanted) if v > 0xFFF))
        found = set()
        signatures = {b'QUST'}
        for rules in wanted.values():
            for rule in rules:
                if rule is not None:
                    signatures.update(rule)
        all_types = any(rule is None for rules in wanted.values() for rule in rules)
        for record in records(path, None if all_types else signatures):
            # Only records owned by this master; overridden IDs belong to an earlier master.
            if record.form_id >> 24 != len(dependencies):
                continue
            local = record.form_id & 0xFFFFFF
            if record.signature == b'QUST' and record.editor_id.lower() == plan['quest']['editor_id'].lower():
                raise ValueError('Quest Editor ID already exists in master: ' + name)
            if local not in wanted:
                continue
            if record.flags & 0x20 or any(rule is not None and record.signature not in rule for rule in wanted[local]):
                raise ValueError(f'Wrong or deleted native record for {name}:{local:06X}')
            found.add(local)
            evidence.append({'master': name, 'local_id': f'{local:06X}', 'signature': record.signature.decode(), 'editor_id': record.editor_id})
        if set(wanted) - found:
            raise ValueError('Unresolved forms in ' + name + ': ' + ', '.join(f'{v:06X}' for v in set(wanted) - found))
    return evidence


def assembled(blueprint, plan, fragment, aliases, game=GAME):
    from quest_contacts import assemble
    from quest_patterns import append_messages
    from quest_ai_packages import append_packages
    raw, evidence = assemble(build_plugin(plan, fragment, aliases), blueprint.get('contacts', []), plan, game,
                             blueprint.get('actors', []), blueprint.get('props', []))
    return append_packages(append_messages(raw, blueprint, plan), plan), evidence


def build(blueprint_path, destination, game=GAME, replace_installed=False):
    blueprint = read_json(blueprint_path)
    plan, fragment, aliases, sources = scripts_for(blueprint)
    evidence = check_references(plan, blueprint, game)
    plugin_bytes, contacts = assembled(blueprint, plan, fragment, aliases, game)
    destination = Path(destination).resolve()
    if destination.exists() or not destination.parent.is_dir():
        raise ValueError('Build output must be a NEW directory in an existing parent')
    temporary = Path(tempfile.mkdtemp(prefix=destination.name + '.pending-', dir=destination.parent))
    try:
        source_dir, compiled = temporary / 'source', temporary / 'compiled'
        source_dir.mkdir(); compiled.mkdir()
        base = game / 'Data/Scripts/Source/Base'
        compiler = game / 'Papyrus Compiler/PapyrusCompiler.exe'
        assets = {}
        # Materialize the entire source graph first: imports must never resolve to
        # an old installed helper merely because its new source was written later.
        for name, source in sources.items():
            (source_dir / (name + '.psc')).write_text(source, encoding='utf-8', newline='\n')
        for name in sources:
            script = source_dir / (name + '.psc')
            command = [str(compiler), str(script), '-f=' + str(base / 'Institute_Papyrus_Flags.flg'),
                       '-i=' + str(source_dir) + ';' + str(base) + ';' + str(game / 'Data/Scripts/Source/User'), '-o=' + str(compiled)]
            result = subprocess.run(command, cwd=base, capture_output=True, timeout=120,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            (temporary / (name + '.compiler.log')).write_bytes(result.stdout + result.stderr)
            pex = compiled / (name + '.pex')
            if result.returncode or not pex.exists() or pex.read_bytes()[:4] != b'\xde\xc0\x57\xfa':
                raise ValueError('Papyrus compile failed: ' + name + '\n' + (result.stdout + result.stderr).decode('utf-8', 'replace'))
            assets['Scripts/' + name + '.pex'] = 'compiled/' + name + '.pex'
            assets['Scripts/Source/User/' + name + '.psc'] = 'source/' + name + '.psc'
        plugin = temporary / plan['plugin']
        plugin.write_bytes(plugin_bytes)
        assets[plan['plugin']] = plan['plugin']
        (temporary / 'blueprint.json').write_bytes(json_bytes(blueprint))
        expected = inspect_plugin(plugin)
        (temporary / 'expected-native.json').write_bytes(json_bytes(expected))
        manifest = {'schema': 1, 'plugin': plan['plugin'], 'quest': plan['quest']['editor_id'],
                    'compiler_run': bool(sources), 'native_records_created': True, 'gameplay_verified': False,
                    'references': evidence, 'contacts': contacts, 'events': blueprint.get('events', []),
                    'kill_groups': blueprint.get('kill_groups', []), 'rewards': blueprint.get('rewards', []),
                    'patterns': {key: blueprint.get(key, []) for key in ('deliveries', 'escorts', 'defenses', 'conversations','investigations','world_changes','fx_cues')},
                    'files': {target: {'source': relative, 'sha256': digest(temporary / relative)} for target, relative in assets.items()}}
        if plan.get('travel_packages'):
            manifest['travel_packages'] = plan['travel_packages']
        if replace_installed:
            installed = game / 'Data' / plan['plugin']
            current = inspect_plugin(installed)
            if current['form_id'] != (len(plan['masters']) << 24)|0x800 or current['quest']['editor_id'] != plan['quest']['editor_id'] or current['masters'] != plan['masters']:
                raise ValueError('Installed quest identity differs; refusing replacement')
            expected_ids = {(r['signature'],r['form']) for r in expected.get('companion_records', [])}
            if any((r['signature'],r['form']) not in expected_ids for r in current.get('companion_records', [])):
                raise ValueError('Replacement would remove existing records; preserve them in the blueprint first')
            before = {target: digest(game/'Data'/target) if (game/'Data'/target).exists() else None for target in assets}
            manifest['replace_installed'] = before
            (temporary/'before-native.json').write_bytes(json_bytes(current))
        (temporary / 'manifest.json').write_bytes(json_bytes(manifest))
        (temporary / 'OPEN-IN-CK.txt').write_text(
            f"Publish this bundle with quest_native.py publish. Open Creation Kit > File > Data.\n"
            f"Select {plan['plugin']} and Set as Active File, then OK.\n"
            f"Character > Quest: search {plan['quest']['editor_id']}.\n"
            "Review stages, objectives, aliases and script properties. Save and reopen.\n"
            "Use quest_native.py verify to compare the saved plugin with expected-native.json.\n"
            "The test quest does not start automatically unless start_game_enabled is true.\n", encoding='utf-8')
        temporary.rename(destination)
        return {'ok': True, 'bundle': str(destination), 'plugin': plan['plugin'], 'scripts_compiled': len(sources), 'native_records_created': True}
    except BaseException:
        # Preserve failed compiler evidence as a uniquely named build directory.
        (temporary / 'BUILD-FAILED.txt').write_text('Build failed. Nothing was published to Data.', encoding='utf-8')
        raise


def publish(bundle, game=GAME, replace_installed=False, *, history=None):
    from lighting_lab.session import require_closed
    require_closed()
    bundle = Path(bundle).resolve()
    manifest = read_json(bundle / 'manifest.json')
    blueprint = read_json(bundle / 'blueprint.json')
    plan, fragment, alias_scripts, sources = scripts_for(blueprint)
    if manifest.get('schema') != 1 or manifest.get('plugin') != plan['plugin'] or manifest.get('quest') != plan['quest']['editor_id']:
        raise ValueError('Bundle manifest does not match the native blueprint')
    allowed = {plan['plugin']}
    for name in sources:
        allowed.update(('Scripts/' + name + '.pex', 'Scripts/Source/User/' + name + '.psc'))
    if set(manifest['files']) != allowed:
        raise ValueError('Bundle must contain exactly the plugin and its bound scripts')
    expected = read_json(bundle / 'expected-native.json')
    actual = inspect_plugin(bundle / manifest['plugin'])
    if json_bytes(actual) != json_bytes(expected):
        raise ValueError('Bundle native records changed after build')
    if (bundle / plan['plugin']).read_bytes() != assembled(blueprint, plan, fragment, alias_scripts, game)[0]:
        raise ValueError('Native plugin no longer matches its blueprint')
    baseline = manifest.get('replace_installed')
    if bool(baseline) != replace_installed:
        raise ValueError('Replacement needs --replace-installed on both build and publish')
    if baseline is not None and set(baseline) != allowed:
        raise ValueError('Replacement baseline must cover exactly the installed assets')
    changes = {}
    for target, info in manifest['files'].items():
        relative = Path(target)
        source = (bundle / info['source']).resolve()
        destination = (game / 'Data' / relative).resolve()
        if relative.is_absolute() or '..' in relative.parts or not source.is_relative_to(bundle) or not destination.is_relative_to((game / 'Data').resolve()):
            raise ValueError('Bundle path escapes its publication folder')
        if digest(source) != info['sha256']:
            raise ValueError('Bundle asset changed: ' + target)
        if target.endswith('.psc') and source.read_text(encoding='utf-8') != sources[relative.stem]:
            raise ValueError('Script source no longer matches its blueprint')
        if target.endswith('.pex') and source.read_bytes()[:4] != b'\xde\xc0\x57\xfa':
            raise ValueError('Expected compiled Papyrus bytecode')
        # Existing assets require an explicit replacement build and unchanged baseline.
        if baseline is not None:
            if (digest(destination) if destination.exists() else None) != baseline[target]:
                raise ValueError('Installed asset changed since build: ' + target)
        elif destination.exists():
            raise ValueError('Destination already exists; choose a new plugin/quest revision: ' + str(destination))
        changes[destination] = source.read_bytes()
    if manifest['plugin'] not in manifest['files']:
        raise ValueError('Bundle has no plugin asset')
    check_references(plan, blueprint, game)
    # Narrow the close check to immediately before the recoverable transaction.
    require_closed()
    if baseline is not None:
        for target, expected_hash in baseline.items():
            path = game/'Data'/target
            if (digest(path) if path.exists() else None) != expected_hash:
                raise ValueError('Installed files changed before publication')
    result = transact(changes, history=history or ROOT / 'install-history', label='Quest Workshop native quest ' + manifest['quest'])
    return {'ok': True, 'plugin': str(game / 'Data' / manifest['plugin']), 'receipt': result['receipt'], 'load_order_changed': False}


def verify(bundle, plugin):
    expected = read_json(Path(bundle) / 'expected-native.json')
    actual = json.loads(json_bytes(inspect_plugin(plugin)))
    def comparable(value):
        value = copy.deepcopy(value)
        if value.get('fragment_script'):
            # VMAD binds by stage/log index. CK recompilation reorders this map.
            value['fragment_script']['fragments'].sort(key=lambda f: (f['stage'], f['index']))
        return value
    left, right = comparable(expected), comparable(actual)
    differences = [key for key in set(left) | set(right) if right.get(key) != left.get(key)]
    differences.sort()
    return {'ok': not differences, 'plugin': str(Path(plugin).resolve()), 'differences': differences,
            'native_records_preserved': not differences, 'gameplay_verified': False, 'actual': actual}


def from_graph(graph, plugin):
    result = subprocess.run([str(ROOT / 'QuestAuthor.exe'), 'inspect', '--input', str(Path(graph).resolve())],
                            capture_output=True, timeout=30, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    report = json.loads(result.stdout)
    if result.returncode or not report.get('valid'):
        raise ValueError('Graph validation failed: ' + str(report.get('diagnostics')))
    fragments = {entry['stage']: entry for entry in report['fragments']}
    blueprint = {'schema': 1, 'plugin': plugin, 'masters': ['Fallout4.esm'],
                 'quest': {'editor_id': report['quest'], 'title': report['quest'], 'priority': 50, 'type': 7, 'start_game_enabled': False, 'run_once': True},
                 'stages': [], 'objectives': [], 'aliases': [], 'properties': [], 'events': []}
    for node in report['nodes']:
        if node['kind'] == 'Stage':
            fragment = fragments.get(node['index'], {})
            blueprint['stages'].append({'index': node['index'], 'log': node['title'], 'start': node['entry'], 'code': fragment.get('code', '')})
        elif node['kind'] == 'Objective':
            blueprint['objectives'].append({'index': node['index'], 'text': node['title'], 'targets': []})
        elif node['kind'] == 'Alias':
            blueprint['aliases'].append({'id': len(blueprint['aliases']), 'name': node['binding'], 'fill': {'kind': 'reference', 'form': None}, 'optional': False})
    seen = set()
    for fragment in fragments.values():
        for prop in fragment['properties']:
            if prop['name'].lower() in seen:
                continue
            seen.add(prop['name'].lower())
            item = {'name': prop['name'], 'type': prop['type']}
            if prop['native_alias']:
                match = next((alias['id'] for alias in blueprint['aliases'] if 'Alias_' + alias['name'] == prop['name']), None)
                item['alias'] = match
            else:
                item['form'] = None
            blueprint['properties'].append(item)
    blueprint['instructions'] = 'Resolve every null binding, add objective target alias IDs and events. Review custom Papyrus dependencies. This is a draft until native build succeeds.'
    return blueprint


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'ck':
        from quest_ck import main as ck_main
        return ck_main(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    p = commands.add_parser('lookup', help='Find vanilla appearance, anchor, voice, color and response records')
    p.add_argument('--signature', required=True, choices=('NPC_', 'REFR', 'CELL', 'LCTN', 'CLFM', 'VTYP', 'INFO'))
    p.add_argument('--query', required=True); p.add_argument('--limit',type=int,default=20); p.add_argument('--voice')
    p = commands.add_parser('contact', help='Add or revise a contact from a JSON spec, preserving a new blueprint revision')
    p.add_argument('--input',required=True); p.add_argument('--spec',required=True); p.add_argument('--out',required=True)
    p = commands.add_parser('hunt', help='Add assignment, enemies, all-dead objective, return dialogue and rewards from one recipe')
    p.add_argument('--input',required=True); p.add_argument('--spec',required=True); p.add_argument('--out',required=True)
    p = commands.add_parser('recipe', help='Expand a delivery, escort, defense, conversation or evidence investigation')
    p.add_argument('--input',required=True); p.add_argument('--spec',required=True); p.add_argument('--out',required=True)
    p = commands.add_parser('from-graph', help='Create a native blueprint from a saved Workshop graph')
    p.add_argument('--input', required=True); p.add_argument('--plugin', required=True); p.add_argument('--out', required=True)
    p = commands.add_parser('build', help='Validate records and compile a new native quest bundle')
    p.add_argument('--input', required=True); p.add_argument('--out', required=True)
    p.add_argument('--replace-installed', action='store_true')
    p = commands.add_parser('publish', help='Install a new bundle while CK and the game are closed')
    p.add_argument('--bundle', required=True)
    p.add_argument('--replace-installed', action='store_true')
    p = commands.add_parser('verify', help='Check CK save/reopen preserved native authoring data')
    p.add_argument('--bundle', required=True); p.add_argument('--plugin', required=True)
    p = commands.add_parser('inspect', help='Read actual native QUST records and script bindings')
    p.add_argument('--plugin', required=True)
    commands.add_parser('ck', help='Control the exact running CK quest editor; ck --help for commands')
    args = parser.parse_args(argv)
    try:
        if args.command == 'lookup':
            from quest_contacts import lookup
            result = {'ok':True, 'records':lookup(GAME,args.signature,args.query,args.limit,args.voice)}
        elif args.command == 'recipe':
            from quest_patterns import expand_recipe
            value = expand_recipe(read_json(args.input), read_json(args.spec))
            scripts_for(value)
            with Path(args.out).open('xb') as stream: stream.write(json_bytes(value))
            result = {'ok': True, 'blueprint': str(Path(args.out).resolve())}
        elif args.command == 'hunt':
            from quest_encounters import hunt
            value=hunt(read_json(args.input),read_json(args.spec))
            scripts_for(value)
            with Path(args.out).open('xb') as stream:stream.write(json_bytes(value))
            result={'ok':True,'blueprint':str(Path(args.out).resolve())}
        elif args.command == 'contact':
            value=read_json(args.input); contact=read_json(args.spec)
            rows=value.setdefault('contacts',[])
            found=[i for i,c in enumerate(rows) if c['editor_id'].casefold()==contact['editor_id'].casefold()]
            if len(found)>1:raise ValueError('Ambiguous contact identity')
            if found:
                old=rows[found[0]]
                if (old['local_id'],old['alias'])!=(contact['local_id'],contact['alias']):raise ValueError('Keep stable record and alias IDs when revising a contact')
                rows[found[0]]=contact
            else:rows.append(contact)
            scripts_for(value)
            with Path(args.out).open('xb') as stream:stream.write(json_bytes(value))
            result={'ok':True,'blueprint':str(Path(args.out).resolve())}
        elif args.command == 'build': result = build(args.input, args.out, replace_installed=args.replace_installed)
        elif args.command == 'publish': result = publish(args.bundle, replace_installed=args.replace_installed)
        elif args.command == 'verify': result = verify(args.bundle, args.plugin)
        elif args.command == 'inspect': result = {'ok': True, 'native': inspect_plugin(args.plugin)}
        else:
            value = from_graph(args.input, args.plugin)
            with Path(args.out).open('xb') as stream: stream.write(json_bytes(value))
            result = {'ok': True, 'blueprint': str(Path(args.out).resolve()), 'bindings_required': True}
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result['ok'] else 2
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
