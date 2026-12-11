"""Generator/record regressions. These are not an in-game Papyrus interpreter."""
import copy
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import quest_native as q
import quest_patterns as p
import quest_contacts as contacts
from quest_native_records import Record, TAIL, packed, group, sub, records, inspect_plugin

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / 'projects/QuestGraphExamples/NativePatterns'


def load(name):
    if name in ('base-investigation.json','investigation-recipe.json','blueprint-investigation.json'):
        project=ROOT/'projects/FloodMark'
        base=q.read_json(project/'blueprint.json')
        recipe=q.read_json(project/'recipes.json')[0]
        if name.startswith('base-'):return base
        if name.endswith('-recipe.json'):return recipe
        return {**base,'investigations':[recipe['pattern']]}
    return q.read_json(EXAMPLES / name)


class PatternTests(unittest.TestCase):
    def script(self, blueprint, marker):
        return next(source for name, source in q.scripts_for(blueprint)[3].items() if name.rsplit('_', 1)[-1].startswith(marker))

    def test_examples_are_real_repeatable_recipe_expansions(self):
        for kind in p.KINDS:
            with self.subTest(kind=kind):
                base, recipe = load('base-'+kind+'.json'), load(kind+'-recipe.json')
                built = p.expand_recipe(base, recipe)
                self.assertEqual(built, load('blueprint-'+kind+'.json'))
                self.assertEqual(built, p.expand_recipe(built, recipe))
                self.assertEqual(base, load('base-'+kind+'.json'))

    def test_existing_elise_v4_alias_sources_and_archived_readback_are_unchanged(self):
        project = ROOT / 'projects/QuestGraphExamples/NativeWorkflow'
        blueprint = q.read_json(project / 'blueprint-v4.json')
        bundle = project / 'build-v4'
        sources = q.scripts_for(blueprint)[3]
        archived = {path.stem: path.read_text(encoding='utf-8') for path in (bundle/'source').glob('*.psc')}
        self.assertEqual(sources.keys(), archived.keys())
        for name, source in sources.items():
            if name.endswith('_Q'):
                # The reward owner now resets its saved claim on Quest.Reset.
                self.assertIn('Event OnReset()', source)
            else:
                self.assertEqual(source, archived[name])
        result = q.verify(bundle, bundle / blueprint['plugin'])
        self.assertTrue(result['ok'], result['differences'])
        self.assertNotIn('messages', result['actual'])

    def test_revisions_reject_unrelated_changes_and_identity_drift(self):
        b, recipe = load('blueprint-delivery.json'), load('delivery-recipe.json')
        changed = copy.deepcopy(recipe); changed['pattern']['recipient_alias'] = 0
        with self.assertRaisesRegex(ValueError, 'stable'): p.expand_recipe(b, changed)
        b = load('base-delivery.json'); b['stages'] = [{'index': 10, 'code': 'Debug.Trace("custom")'}]
        with self.assertRaisesRegex(ValueError, 'unrelated'): p.expand_recipe(b, recipe)
        b, recipe = load('blueprint-conversation.json'), load('conversation-recipe.json')
        recipe['pattern']['nodes'][0]['local_id'] += 9
        with self.assertRaisesRegex(ValueError, 'stable'): p.expand_recipe(b, recipe)

    def test_native_bindings_and_message_conditions_roundtrip(self):
        for kind in p.KINDS:
            b = load('blueprint-'+kind+'.json')
            plan, fragment, aliases, sources = q.scripts_for(b)
            raw = q.build_plugin(plan, fragment, aliases)
            # Stand-in references permit isolated reader checks without loading a
            # multi-gigabyte master. Real donor/reference validation is in build.
            refs = [Record(b'ACHR', a['fill']['form'], 0x400, sub('EDID', (a['name']+'Ref\0').encode()), TAIL)
                    for a in plan['aliases'] if a['id'] != 0]
            raw += group(b'ACHR', 0, b''.join(packed(r) for r in refs))
            physical=[Record(b'REFR',prop['form'],0x400,sub('EDID',prop['name'].encode()+b'\0'),TAIL)
                      for prop in (fragment or {}).get('properties',[]) if prop['name'].startswith('CKWTWorld')]
            if physical:raw+=group(b'REFR',0,b''.join(packed(r) for r in physical))
            raw = p.append_messages(raw, b, plan)
            from quest_ai_packages import append_packages
            raw = append_packages(raw, plan)
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / plan['plugin']; path.write_bytes(raw)
                actual = inspect_plugin(path)
                parsed = list(records(path))
            with self.subTest(kind=kind):
                self.assertEqual(actual['alias_scripts'], aliases)
                self.assertEqual(len(actual['stages']), len(b['stages']))
                if kind == 'conversation':
                    self.assertEqual(len(actual['messages']), 3)
                    for node, message in zip(b['conversations'][0]['nodes'], actual['messages']):
                        self.assertEqual(message['form'], 0x01000000 | node['local_id'])
                        self.assertEqual([x['text'] for x in message['buttons']], [x['text'] for x in node['choices']])
                        for button in message['buttons']:
                            condition = button['conditions'][0]
                            self.assertEqual((condition['function'], condition['parameter1'], condition['value']),
                                             (58, 0x01000800, node['requires_stage']))
                    header = struct.unpack('<fII', dict(parsed[0].subs())[b'HEDR'])
                    self.assertEqual(header[2], 0x903)
                for source in sources.values():
                    self.assertNotIn(' as '+fragment['name'], source)

    def test_delivery_transfer_has_saved_guard_and_actual_receipt_gate(self):
        b = load('blueprint-delivery.json'); source = self.script(b, 'D')
        self.assertIn('Bool CKWTDelivered = False', source)
        self.assertIn('q.GetStage() != 20', source)
        self.assertIn('player.GetItemCount(item) >= 3', source)
        self.assertIn('player.RemoveItem(item, 3, True, recipient)', source)
        self.assertLess(source.index('recipient.GetItemCount(item) >= before + 3'), source.index('q.SetStage(100)'))
        self.assertLess(source.index('CKWTDelivered = True'), source.index('q.SetStage(100)'))
        self.assertIn('!recipient.IsDead()', source)
        self.assertIn('You no longer have all the required delivery items.', source)
        inventory = self.script(b, 'I')
        self.assertIn('Event OnItemAdded(', inventory)
        self.assertIn('Event OnPlayerLoadGame()', inventory)
        self.assertIn('AddInventoryEventFilter(item)', inventory)
        self.assertIn('q.GetStage() != 10', inventory)

    def test_startup_checks_retry_before_discarding_early_alias_events(self):
        # OnAliasInit precedes the startup stage. A running/stage guard must not
        # leave an early callback as the last chance to arm inventory or timers.
        for kind, marker in (('delivery', 'I'), ('escort', 'E'), ('defense', 'T')):
            source = self.script(load('blueprint-'+kind+'.json'), marker)
            with self.subTest(kind=kind):
                init = source.split('Event OnAliasInit()', 1)[1].split('EndEvent', 1)[0]
                self.assertIn('StartTimer(0.1, run + 2)', init)
                check = source.split('Function CKWTCheck(Int run)', 1)[1].split('EndFunction', 1)[0]
                retry = check.split('If q && q.IsStarting()', 1)[1].split('EndIf', 1)[0]
                self.assertIn('StartTimer(0.1, run + 2)', retry)
                self.assertIn('Return', retry)
                self.assertLess(check.index('q.IsStarting()'), check.index('!q.IsRunning()'))
                timer = source.split('Event OnTimer(', 1)[1].split('EndEvent', 1)[0]
                self.assertIn('If aiTimerID == run + 2', timer)
                self.assertIn('CKWTCheck(run)', timer)
                shutdown = source.split('Event OnAliasShutdown()', 1)[1].split('EndEvent', 1)[0]
                self.assertIn('CancelTimer(CKWTRun + 2)', shutdown)

    def test_escort_uses_native_pathing_with_death_timeout_and_world_guard(self):
        source = self.script(load('blueprint-escort.json'), 'E')
        for required in ('StartTimer(0.5, run + 3)', 'Event OnDeath(', 'StartTimer(60.0, run + 1)',
                         'CancelTimer(run + 1)', 'CancelTimer(run + 3)', 'q.GetStage() != 10',
                         'Bool CKWTStarted = False', 'If !CKWTStarted',
                         'If !traveler || traveler.IsDead() || !destination',
                         'traveler.EvaluatePackage(True)', 'traveler.GetWorldSpace() != destination.GetWorldSpace()',
                         'traveler.GetParentCell() != destination.GetParentCell()',
                         '!CKWTAtDestination(traveler, destination)'):
            self.assertIn(required, source)
        self.assertNotIn('PathToReference(', source)
        # Capture before Stop() can clear aliases; OnAliasShutdown keeps a saved
        # actor reference so an in-flight walk can return to normal package AI.
        fail = source.split('Function CKWTResolve(', 1)[1].split('EndFunction', 1)[0]
        self.assertLess(fail.index('Actor traveler = GetActorRef()'), fail.index('q.SetStage(200)'))
        self.assertIn('CKWTTraveler.EvaluatePackage(True)', source)

    def test_escort_package_resolution_is_logged_before_clearing_aliases(self):
        source = self.script(load('blueprint-escort.json'), 'E')
        resolve = source.split('Function CKWTResolve(', 1)[1].split('EndFunction', 1)[0]
        self.assertLess(resolve.index('CKWTResolved = True'), resolve.index('CKWT_ESCORT ShortWalk resolve'))
        self.assertLess(resolve.index('CKWT_ESCORT ShortWalk resolve'), resolve.index('q.SetStage('))
        for observed in ('success', 'GetDistance(destination)', 'IsDead()', 'IsInCombat()', 'Is3DLoaded()', 'GetCurrentPackage()',
                         'q.GetStage()', 'traveler.GetPositionX()', 'destination.GetPositionX()'):
            self.assertIn(observed, resolve)
        timer = source.split('Event OnTimer(', 1)[1].split('EndEvent', 1)[0]
        self.assertLess(timer.index('CKWT_ESCORT ShortWalk timeout'), timer.index('CKWTFail(run)'))
        self.assertIn('distance <= 128.0', source)

    def test_escort_arrival_poll_preserves_deadline_and_releases_package(self):
        source = self.script(load('blueprint-escort.json'), 'E')
        check = source.split('Function CKWTCheck(Int run)', 1)[1].split('EndFunction', 1)[0]
        start = check.split('If !CKWTStarted', 1)[1].split('EndIf', 1)[0]
        self.assertEqual(source.count('StartTimer(60.0, run + 1)'), 1)
        self.assertLess(start.index('CKWTStarted = True'), start.index('StartTimer(60.0, run + 1)'))
        self.assertIn('traveler.EvaluatePackage(True)', start)
        self.assertIn('If q.IsRunning() && q.GetStage() == 10 && !CKWTResolved && run == CKWTRun\n        StartTimer(0.5, run + 3)', check)
        resolve = source.split('Function CKWTResolve(', 1)[1].split('EndFunction', 1)[0]
        self.assertLess(resolve.index('CancelTimer(run + 3)'), resolve.index('q.SetStage('))
        self.assertGreater(resolve.index('traveler.EvaluatePackage(True)'), resolve.index('q.SetStage(200)'))
        shutdown = source.split('Event OnAliasShutdown()', 1)[1].split('EndEvent', 1)[0]
        self.assertIn('CancelTimer(CKWTRun + 3)', shutdown)

    def test_escort_package_events_ignore_other_packages_and_recheck_arrival(self):
        blueprint = load('blueprint-escort.json')
        plan = q.scripts_for(blueprint)[0]
        source = self.script(blueprint, 'E')
        package = p._form_expression(plan['travel_packages'][0]['form'], blueprint)
        for event, parameter in (('OnPackageStart', 'akNewPackage'), ('OnPackageEnd', 'akOldPackage')):
            body = source.split(f'Event {event}(Package {parameter})', 1)[1].split('EndEvent', 1)[0]
            with self.subTest(event=event):
                self.assertIn(f'Package ownedPackage = {package} as Package', body)
                self.assertIn(f'If !ownedPackage || {parameter} != ownedPackage\n        Return\n    EndIf', body)
                self.assertLess(body.index('Return'), body.index('Debug.Trace('))
                self.assertIn('traveler.GetDistance(destination)', body)
                self.assertIn('q.GetStage()', body)
                self.assertNotIn('CKWTResolve(', body)
                self.assertNotIn('SetStage(', body)
                if event == 'OnPackageEnd':
                    self.assertLess(body.index('Debug.Trace('), body.index('CKWTCheck(run)'))
                else:
                    self.assertNotIn('CKWTCheck(', body)

    def test_defense_saved_timer_does_not_restart_or_win_after_failure(self):
        b = load('blueprint-defense.json'); source = self.script(b, 'T')
        guard = self.script(b, 'P')
        for required in ('Bool CKWTStarted = False', 'Event OnPlayerLoadGame()', 'If CKWTStarted || CKWTResolved',
                         'CKWTStarted = True', 'StartTimer(15.0, run + 1)', 'CancelTimer(run + 1)',
                         'q.GetStage() == 10', 'enemy2.StartCombat(defended)', 'enemy3.StartCombat(defended)'):
            self.assertIn(required, source)
        self.assertLess(source.index('CKWTStarted = True'), source.index('StartTimer(15.0, run + 1)'))
        self.assertIn('If !a1', guard); self.assertIn('If !actor1 || actor1.IsDead()', guard)
        self.assertNotIn('q.SetStage(', guard)
        self.assertIn('Event Actor.OnDeath(Actor akSender, Actor akKiller)', source)
        self.assertIn('RegisterForRemoteEvent(actor1, "OnDeath")', source)
        self.assertIn('Return q.IsRunning() && q.GetStage() == 10', guard)
        timer = source.split('Event OnTimer(', 1)[1].split('EndEvent', 1)[0]
        self.assertIn('CKWTResolve(True, run)', timer)
        resolve = source.split('Function CKWTResolve(', 1)[1].split('EndFunction', 1)[0]
        self.assertIn('CKWTDefense_HoldPosition(q)', resolve)
        self.assertIn('If q.IsRunning() && q.GetStage() == 10', resolve)
        self.assertIn('q.SetStage(100)', resolve)

    def test_timed_patterns_have_one_saved_terminal_decision_owner(self):
        for kind, marker in (('escort', 'E'), ('defense', 'T')):
            source = self.script(load('blueprint-'+kind+'.json'), marker)
            with self.subTest(kind=kind):
                self.assertIn('Bool CKWTResolved = False', source)
                self.assertEqual(source.count('q.SetStage(100)'), 1)
                self.assertEqual(source.count('q.SetStage(200)'), 1)
                resolve = source.split('Function CKWTResolve(', 1)[1].split('EndFunction', 1)[0]
                claim = resolve.split('If CKWTResolved || run != CKWTRun', 1)[1].split('CKWTResolved = True', 1)[0]
                self.assertEqual(claim.strip(), 'Return\n    EndIf')
                self.assertLess(resolve.index('CKWTResolved = True'), resolve.index('CancelTimer(run + 1)'))
                self.assertLess(resolve.index('CKWTResolved = True'), resolve.index('q.SetStage(100)'))

    def test_alias_reset_clears_owned_state_and_releases_native_resources(self):
        cases = [('delivery', 'I', ()), ('delivery', 'D', ('CKWTBusy', 'CKWTDelivered')),
                 ('escort', 'E', ('CKWTStarted', 'CKWTResolved')),
                 ('defense', 'T', ('CKWTStarted', 'CKWTResolved')), ('conversation', 'C', ('CKWTBusy',))]
        for kind, marker, flags in cases:
            source = self.script(load('blueprint-'+kind+'.json'), marker)
            reset = source.split('Event OnAliasReset()', 1)[1].split('EndEvent', 1)[0]
            with self.subTest(kind=kind, script=marker):
                self.assertNotIn('Event OnReset()', source)  # Reference reset is a different event.
                self.assertLess(reset.index('CKWTRun += 3'), reset.index('CancelTimer('))
                for flag in flags:
                    self.assertLess(reset.index(flag+' = False'), reset.index('CancelTimer('))
                for slot in (1, 2, 3): self.assertIn(f'CancelTimer(oldRun + {slot})', reset)
                self.assertIn('UnregisterForAllEvents()', reset)
                self.assertNotIn('StartTimer(', reset)
                self.assertNotIn('CKWTCheck(', reset)
                if marker == 'I': self.assertIn('RemoveAllInventoryEventFilters()', reset)
                if marker == 'E':
                    self.assertLess(reset.index('Actor traveler = CKWTTraveler'), reset.index('CKWTTraveler = None'))
                    self.assertLess(reset.index('CKWTTraveler = None'), reset.index('CancelTimer('))
                    self.assertIn('traveler.EvaluatePackage(True)', reset)

    def test_reset_discards_old_timer_callbacks_and_terminal_continuations(self):
        for kind, marker in (('delivery', 'I'), ('escort', 'E'), ('defense', 'T')):
            source = self.script(load('blueprint-'+kind+'.json'), marker)
            timer = source.split('Event OnTimer(', 1)[1].split('EndEvent', 1)[0]
            with self.subTest(kind=kind):
                self.assertLess(timer.index('Int run = CKWTRun'), timer.index('If aiTimerID'))
                self.assertIn('aiTimerID == run + 2', timer)
                self.assertIn('CKWTCheck(run)', timer)
                self.assertNotIn('CKWTCheck(CKWTRun)', timer)
                if kind != 'delivery':
                    self.assertIn('aiTimerID == run + 1', timer)
                    resolve = source.split('Function CKWTResolve(', 1)[1].split('EndFunction', 1)[0]
                    self.assertLess(resolve.index('If CKWTResolved || run != CKWTRun'), resolve.index('CKWTResolved = True'))
                    self.assertIn('q.GetStage() == 10 && run == CKWTRun', resolve)
                    self.assertLess(resolve.index('q.GetStage() == 10 && run == CKWTRun'), resolve.index('q.SetStage('))

    def test_reset_cannot_apply_old_menu_choice_or_unlock_new_activation(self):
        for kind, marker in (('conversation', 'C'), ('delivery', 'D')):
            source = self.script(load('blueprint-'+kind+'.json'), marker)
            activate = source.split('Event OnActivate(', 1)[1].split('EndEvent', 1)[0]
            with self.subTest(kind=kind):
                self.assertLess(activate.index('Int run = CKWTRun'), activate.index('GetOwningQuest()'))
                self.assertIn('If run == CKWTRun\n        CKWTBusy = False', activate)
                self.assertIn('q.GetStage() == 20 && run == CKWTRun', activate)
                if kind == 'conversation':
                    self.assertLess(activate.index('menu.Show()'), activate.index('q.GetStage() == 10 && run == CKWTRun'))
                else:
                    self.assertLess(activate.index('playerBefore - 3 && run == CKWTRun'), activate.index('CKWTDelivered = True'))

    def test_pattern_saved_script_names_survive_array_reordering(self):
        b = load('blueprint-delivery.json')
        other = copy.deepcopy(b['deliveries'][0]); other.update(id='SecondDelivery', requires_stage=30, ready_stage=40, stage=200)
        b['deliveries'].append(other)
        b['stages'] += [{'index': n} for n in (30, 40, 200)]
        first = q.scripts_for(b)[3]
        b['deliveries'].reverse()
        self.assertEqual(first, q.scripts_for(b)[3])

    def test_bounds_collisions_and_terminal_guards_fail_closed(self):
        changes = [
            ('delivery', lambda b: b['deliveries'][0].update(count=0)),
            ('delivery', lambda b: b['deliveries'][0].update(count=True)),
            ('delivery', lambda b: b['deliveries'][0].update(count=1000001)),
            ('delivery', lambda b: b['deliveries'][0].update(player_alias=1)),
            ('delivery', lambda b: b['stages'][1].update(complete=True)),
            ('escort', lambda b: b['escorts'][0].update(timeout_seconds=float('nan'))),
            ('escort', lambda b: b['escorts'][0].update(alias=0)),
            ('escort', lambda b: b['escorts'][0].update(stage=200)),
            ('escort', lambda b: b['rewards'][0].update(stage=200)),
            ('defense', lambda b: b['defenses'][0].update(protected_aliases=[])),
            ('defense', lambda b: b['defenses'][0].update(protected_aliases=[1, 1])),
            ('defense', lambda b: b['defenses'][0].update(enemy_aliases=[1])),
            ('conversation', lambda b: b['conversations'][0]['nodes'][0].update(local_id=0x810)),
            ('conversation', lambda b: b['conversations'][0]['nodes'][0]['choices'][0].update(stage=10)),
            ('conversation', lambda b: b['conversations'][0]['nodes'][0].update(choices=[])),
            ('conversation', lambda b: b['stages'][0].update(complete=True)),
            ('conversation', lambda b: b.update(events=[dict(alias=1, event='OnActivate', requires_stage=10, stage=20)])),
        ]
        for kind, change in changes:
            with self.subTest(kind=kind, mutation=change):
                b = load('blueprint-'+kind+'.json'); change(b)
                with self.assertRaises(ValueError): q.scripts_for(b)
        b = load('blueprint-defense.json'); b['quest']['run_once'] = False
        with self.assertRaisesRegex(ValueError, 'Run Once'): q.scripts_for(b)

    def test_reference_rules_enforce_inventory_and_actor_types(self):
        b = load('blueprint-delivery.json'); plan = q.record_plan(b)
        rules = dict(p.reference_rules(b, plan))
        self.assertEqual(rules[0x23736], p.ITEM_TYPES)
        self.assertEqual(rules[0x01000811], {b'ACHR', b'PLYR'})
        b['deliveries'][0]['item'] = 0x01000811
        with self.assertRaisesRegex(ValueError, 'compatible'): q.check_references(q.record_plan(b), b)

    def test_message_reader_rejects_malformed_native_owner_and_condition(self):
        b = load('blueprint-conversation.json'); plan = q.record_plan(b)
        raw = p.append_messages(q.build_plugin(plan), b, plan)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / plan['plugin']; path.write_bytes(raw); parsed = list(records(path))
        message = next(r for r in parsed if r.signature == b'MESG')
        for field, value in ((b'QNAM', struct.pack('<I', 0x01000801)), (b'CTDA', b'bad')):
            altered = Record(message.signature, message.form_id, 0,
                b''.join(sub(sig, value if sig == field else data) for sig, data in message.subs()), TAIL)
            with self.subTest(field=field), self.assertRaises(ValueError): p.inspect_messages([altered], 0x01000800)

    def test_friendly_actor_is_mortal_and_does_not_inherit_raider_factions(self):
        actor = load('blueprint-escort.json')['actors'][0]
        donor = Record(b'NPC_', actor['base'], 0, b''.join(sub(sig, value) for sig, value in [
            (b'EDID', b'Donor\0'), (b'ACBS', struct.pack('<I', 24)+b'\0'*16), (b'VTCK', struct.pack('<I', 5)),
            (b'FULL', b'Raider\0'), (b'SNAM', struct.pack('<I', 22)+b'\0'), (b'AIDT', b'\x02'*24)]), TAIL)
        fields = dict(contacts.enemy_base(actor, donor).subs())
        self.assertNotIn(b'SNAM', fields)
        self.assertEqual(fields[b'AIDT'][0], 0)
        self.assertFalse(struct.unpack_from('<I', fields[b'ACBS'])[0] & (2|8|0x800))


if __name__ == '__main__': unittest.main()
