"""Travel record/link safety and installed vanilla schema evidence."""
import copy
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import quest_ai_packages as ai
import quest_native as native
from quest_native_records import Record, TAIL, sub, packed, group, records, inspect_plugin, validate_plan


def blueprint():
    return native.read_json(ROOT/'projects/QuestGraphExamples/NativePatterns/blueprint-escort.json')


def clean_plan():
    plan = native.record_plan(blueprint())
    plan.pop('travel_packages', None)
    plan['local_forms'] = {k: v for k, v in plan.get('local_forms', {}).items() if v != 'PACK'}
    for alias in plan['aliases']:
        alias.pop('packages', None)
    return plan


def read_raw(raw, plan):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/plan['plugin']
        path.write_bytes(raw)
        return inspect_plugin(path), list(records(path))


def stub_plugin(plan):
    raw = native.build_plugin(plan)
    refs = [Record(b'ACHR', a['fill']['form'], 0x400, sub('EDID', (a['name']+'Ref\0').encode()), TAIL)
            for a in plan['aliases'] if a['fill']['form'] >> 24 == len(plan['masters'])]
    raw = bytearray(raw + group(b'ACHR', 0, b''.join(packed(r) for r in refs)))
    count, next_id = struct.unpack_from('<II', raw, 34)
    struct.pack_into('<II', raw, 34, count+len(refs), max([next_id]+[(r.form_id & 0xFFFFFF)+1 for r in refs]))
    return bytes(raw)


class TravelPackageTests(unittest.TestCase):
    def test_package_alias_footer_matches_vanilla_and_legacy_readback(self):
        plan = clean_plan()
        self.assertNotIn(sub('VTCK', b'\0'*4), native.build_plugin(plan))
        ai.prepare(blueprint(), plan)
        actual, parsed = read_raw(ai.append_packages(stub_plugin(plan), plan), plan)
        quest = next(r for r in parsed if r.signature == b'QUST')
        footer = sub('ALPC', struct.pack('<I', plan['travel_packages'][0]['form'])) + sub('VTCK', b'\0'*4) + sub('ALED', b'')
        self.assertTrue(quest.payload.endswith(footer))
        # Older generated bundles omit this native NONE field. Their semantic
        # reader output remains equivalent, so archived verification still works.
        legacy = Record(b'QUST', quest.form_id, quest.flags, quest.payload.replace(sub('VTCK', b'\0'*4), b''), quest.tail)
        old_raw = packed(parsed[0]) + b''.join(group(r.signature, 0, packed(legacy if r is quest else r)) for r in parsed[1:])
        self.assertEqual(read_raw(old_raw, plan)[0], actual)
        master = ROOT.parents[1]/'Data/Fallout4.esm'
        if not master.exists():
            self.skipTest('Fallout4.esm not installed')
        # MS14 / Yefim has stage-gated Travel 0019CBAD in its alias package stack.
        donor = next(r for r in records(master, {b'QUST'}) if r.form_id == 0x22A05)
        vanilla_footer = sub('ALPC', struct.pack('<I', 0x19CBAD)) + sub('VTCK', b'\0'*4) + sub('ALED', b'')
        self.assertIn(vanilla_footer, donor.payload)

    def test_native_stage_destination_alias_and_header_roundtrip(self):
        b, plan = blueprint(), clean_plan()
        ai.prepare(b, plan)
        raw = stub_plugin(plan)
        count, next_id = struct.unpack_from('<II', raw, 34)
        result = ai.append_packages(raw, plan)
        actual, parsed = read_raw(result, plan)
        self.assertEqual(actual['travel_packages'], plan['travel_packages'])
        self.assertEqual(actual['aliases'], plan['aliases'])
        self.assertEqual(actual['native']['extra_subrecords'], [])
        package = next(r for r in parsed if r.signature == b'PACK')
        self.assertEqual(struct.unpack_from('<II', result, 34), (count+1, (package.form_id & 0xFFFFFF)+1))
        fields = dict(package.subs())
        self.assertEqual(struct.unpack('<iIiI', fields[b'PLDT']), (0, b['escorts'][0]['destination'], 64, 0))
        condition = struct.unpack('<B3xfH2xIIiIi', fields[b'CTDA'])
        self.assertEqual(condition, (0, 10.0, 58, 0x01000800, 0, 0, 0, -1))
        self.assertEqual(fields[b'PKDT'][6], 1)  # .5 is native Jog.
        self.assertIn((ai.TRAVEL_TEMPLATE, {b'PACK'}), list(ai.reference_rules(plan)))
        with self.assertRaisesRegex(ValueError, 'collides'):
            ai.append_packages(result, plan)

    def test_ids_survive_additions_reordering_and_unrelated_records(self):
        b, plan = blueprint(), clean_plan()
        ai.prepare(b, plan)
        original = plan['travel_packages'][0]
        extended = copy.deepcopy(b)
        other = dict(extended['escorts'][0], id='AAAAFirstEscort', requires_stage=20)
        extended['escorts'].insert(0, other)
        extended['stages'].append({'index': 20})
        second = clean_plan()
        second['stages'].append(dict(index=20, log='', start=False, complete=False, fail=False))
        # Allocation of any ordinary actor/message record must not move PACKs.
        second['local_forms'][str(0x01000900)] = 'MESG'
        second['local_forms'][str(0x01000A00)] = 'NPC_'
        ai.prepare(extended, second)
        self.assertIn(original, second['travel_packages'])
        extended['escorts'].reverse()
        third = clean_plan()
        third['stages'] = copy.deepcopy(second['stages'])
        ai.prepare(extended, third)
        self.assertEqual(second['travel_packages'], third['travel_packages'])

    def test_modern_schedule_uses_any_month_and_marks_old_defect_for_repair(self):
        plan = native.record_plan(blueprint())
        package = ai.package_record(plan['travel_packages'][0], 0x01000800)
        self.assertGreaterEqual(struct.unpack_from('<H', package.tail, 4)[0], 122)
        schedule = dict(package.subs())[b'PSDT']
        # xEdit wbPACKPSDTMonth: form version >=122 stores enum+1. Any=-1
        # therefore stores zero; the runtime selector rejects signed -1.
        self.assertEqual(schedule[:5], bytes.fromhex('00ff00ffff'))
        legacy = Record(b'PACK', package.form_id, 0,
            b''.join(sub(k, b'\xff'+v[1:] if k == b'PSDT' else v) for k, v in package.subs()), TAIL)
        good = ai.inspect_packages([package], 0x01000800, plan['aliases'])[0]
        bad = ai.inspect_packages([legacy], 0x01000800, plan['aliases'])[0]
        self.assertNotIn('schedule_error', good)
        self.assertIn('Any=0', bad['schedule_error'])
        self.assertEqual(bad['form'], good['form'])  # Existing bundles remain replaceable.
        raw = ai.append_packages(stub_plugin(plan), plan)
        old_raw = raw.replace(sub('PSDT', schedule), sub('PSDT', b'\xff'+schedule[1:]))
        self.assertIn('schedule_error', read_raw(old_raw, plan)[0]['travel_packages'][0])

    def test_explicit_and_hash_collisions_are_rejected_without_probing(self):
        b, plan = blueprint(), clean_plan()
        local_id = ai.package_local_id(b['escorts'][0]['id'])
        plan['local_forms'][str(0x01000000 | local_id)] = 'MESG'
        with self.assertRaisesRegex(ValueError, 'ID collision'):
            ai.prepare(b, plan)
        b['escorts'].append(dict(b['escorts'][0], id='Other', requires_stage=20))
        with patch.object(ai, 'package_local_id', return_value=0xE00123), self.assertRaisesRegex(ValueError, 'ID collision'):
            ai.prepare(b, clean_plan())

    def test_speed_endpoints_and_hard_radius_stay_within_arrival_gate(self):
        for speed, native_speed in ((0, 0), (0.25, 1), (0.5, 1), (1, 2)):
            with self.subTest(speed=speed):
                b, plan = blueprint(), clean_plan()
                b['escorts'][0].update(speed=speed, arrival_distance=33)
                ai.prepare(b, plan)
                self.assertEqual(plan['travel_packages'][0]['preferred_speed'], native_speed)
                self.assertEqual(plan['travel_packages'][0]['radius'], 16)

    def test_reader_rejects_changed_condition_destination_template_and_hooks(self):
        plan = clean_plan()
        ai.prepare(blueprint(), plan)
        package = ai.package_record(plan['travel_packages'][0], 0x01000800)
        replacements = [(b'CTDA', b'bad'), (b'QNAM', struct.pack('<I', 0x01000801)),
                        (b'PKCU', struct.pack('<III', 4, 0x1D415, 1)),
                        (b'PLDT', struct.pack('<iIiI', 6, 0, 64, 0)),
                        (b'PLDT', struct.pack('<iIiI', 0, 0x14, 513, 0)),
                        (b'PLDT', struct.pack('<iIiI', 0, package.form_id, 64, 0)),
                        (b'INAM', struct.pack('<I', 0x1234)), (b'CNAM', b'\x01')]
        for sig, value in replacements:
            bad = Record(b'PACK', package.form_id, 0, b''.join(sub(k, value if k == sig else v) for k, v in package.subs()), TAIL)
            with self.subTest(sig=sig, value=value.hex()), self.assertRaises(ValueError):
                ai.inspect_packages([bad], 0x01000800, plan['aliases'])

    def test_links_and_required_stages_fail_closed(self):
        plan = clean_plan()
        ai.prepare(blueprint(), plan)
        for mutation in (
            lambda p: p.pop('travel_packages'),
            lambda p: p['travel_packages'][0].update(requires_stage=123),
            lambda p: p['travel_packages'][0].update(destination=0x01000800),
            lambda p: p['travel_packages'][0].update(destination=p['travel_packages'][0]['form']),
            lambda p: p['travel_packages'][0].update(alias=0),
            lambda p: p['aliases'][1]['packages'].append(p['aliases'][1]['packages'][0]),
            lambda p: p['local_forms'].update({str(p['travel_packages'][0]['form']): 'MESG'}),
        ):
            bad = copy.deepcopy(plan)
            mutation(bad)
            with self.subTest(plan=bad), self.assertRaises(ValueError):
                validate_plan(bad)
        with self.assertRaisesRegex(ValueError, 'generated PACK'):
            read_raw(stub_plugin(plan), plan)  # Missing companion PACK.

    def test_record_ownership_duplicates_and_malformed_assembly_fail_closed(self):
        plan = clean_plan()
        ai.prepare(blueprint(), plan)
        package = ai.package_record(plan['travel_packages'][0], 0x01000800)
        for form, flags in ((package.form_id, 0x20), (0x00000800, 0)):
            bad = Record(b'PACK', form, flags, package.payload, TAIL)
            with self.subTest(form=form, flags=flags), self.assertRaises(ValueError):
                ai.inspect_packages([bad], 0x01000800, plan['aliases'])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            ai.inspect_packages([package, package], 0x01000800, plan['aliases'])
        aliases = copy.deepcopy(plan['aliases'])
        aliases[0]['packages'] = [package.form_id]
        with self.assertRaisesRegex(ValueError, 'multiple aliases'):
            ai.inspect_packages([package], 0x01000800, aliases)
        raw = stub_plugin(plan)
        for bad in (b'', raw[:-1], raw[:24]+b'BAD!'+raw[28:], raw+b'bad'):
            with self.subTest(length=len(bad)), self.assertRaises(ValueError):
                ai.append_packages(bad, plan)

    def test_no_escort_does_not_change_existing_plan_or_bytes(self):
        plan = clean_plan()
        before = copy.deepcopy(plan)
        ai.prepare({}, plan)
        self.assertEqual(plan, before)
        raw = native.build_plugin(plan)
        self.assertIs(ai.append_packages(raw, plan), raw)

    def test_installed_vanilla_donor_and_template_prove_input_contract(self):
        master = ROOT.parents[1]/'Data/Fallout4.esm'
        if not master.exists():
            self.skipTest('Fallout4.esm not installed')
        wanted = {ai.TRAVEL_TEMPLATE, ai.TRAVEL_DONOR}
        found = {r.form_id: r for r in records(master, {b'PACK'}) if r.form_id in wanted}
        template, donor = found[ai.TRAVEL_TEMPLATE], found[ai.TRAVEL_DONOR]
        self.assertEqual(template.editor_id, 'Travel')
        self.assertEqual(donor.editor_id, 'CIS_TravelToPlayer')
        template_fields, donor_fields = list(template.subs()), list(donor.subs())
        self.assertIn((b'PNAM', b'Travel\0'), template_fields)
        self.assertEqual([v for k, v in template_fields if k == b'PKC2'], [b'\x01', b'\xff', b'\x03', b'\x05', b'\x07'])
        self.assertEqual(dict(donor_fields)[b'PKCU'], struct.pack('<III', 4, ai.TRAVEL_TEMPLATE, 1))
        self.assertEqual(struct.unpack('<iIiI', dict(donor_fields)[b'PLDT']), (0, 0x14, 150, 0))
        self.assertEqual([v for k, v in donor_fields if k == b'UNAM'], [b'\x01', b'\x03', b'\x05', b'\x07'])
        self.assertEqual([v for k, v in donor_fields if k == b'CNAM'], [b'\0']*3)
        self.assertEqual(dict(donor_fields)[b'PKDT'], bytes.fromhex('0000000012000200fcfc0000'))
        bad = blueprint()
        bad['escorts'][0]['destination'] = ai.TRAVEL_TEMPLATE
        with self.assertRaisesRegex(ValueError, 'Wrong or deleted native record'):
            native.check_references(native.record_plan(bad), bad)


if __name__ == '__main__':
    unittest.main()
