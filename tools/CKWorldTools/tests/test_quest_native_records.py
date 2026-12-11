"""Native QUST/VMAD schema fixtures, invalid plans, and CK readback boundaries."""
from copy import deepcopy
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import quest_native_records as q


def plan():
    return {'schema': 1, 'plugin': 'TestQuest.esp',
            'quest': {'editor_id': 'TestQuest', 'title': 'A missing courier', 'priority': 50,
                      'type': 7, 'start_game_enabled': False, 'run_once': True},
            'stages': [{'index': 10, 'log': 'Find the courier.', 'start': True, 'complete': False, 'fail': False},
                       {'index': 100, 'log': 'Delivered.', 'start': False, 'complete': True, 'fail': False}],
            'objectives': [{'index': 10, 'text': 'Find the courier', 'targets': [0]}],
            'aliases': [{'id': 0, 'name': 'Player', 'fill': {'kind': 'reference', 'form': 0x14}, 'optional': False}]}


def fragment_script():
    return {'name': 'QF_Test', 'properties': [{'name': 'Alias_Player', 'type': 'object', 'form': q.FORM_ID, 'alias': 0}],
            'fragments': [{'stage': 10, 'index': 0, 'name': 'Frag10'}]}


class QuestRecordsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'TestQuest.esp'

    def write(self, source=None, fragment=None, aliases=None):
        self.path.write_bytes(q.build_plugin(plan() if source is None else source, fragment, aliases))
        return q.inspect_plugin(self.path)

    def test_native_qust_fields_follow_fo4_schema(self):
        actual = self.write()
        for key in ('quest', 'stages', 'objectives', 'aliases'):
            self.assertEqual(actual[key], plan()[key])
        self.assertEqual(actual['form_id'], q.FORM_ID)
        self.assertEqual(actual['masters'], ['Fallout4.esm'])
        header, quest = list(q.records(self.path))
        self.assertEqual(header.signature, b'TES4')
        self.assertEqual(quest.signature, b'QUST')
        self.assertEqual(quest.tail[4:6], b'\x83\x00')
        fields = quest.subs()
        # Literal schema fixtures, not a call to the production field encoder.
        expected = {b'DNAM': bytes.fromhex('000132000000000007000000'),
                    b'ANAM': bytes.fromhex('01000000'), b'QOBJ': bytes.fromhex('0a00'),
                    b'QSTA': bytes.fromhex('000000000000000000000000'),
                    b'ALST': bytes.fromhex('00000000'), b'ALFR': bytes.fromhex('14000000')}
        for sig, raw in expected.items(): self.assertEqual(dict(fields)[sig], raw)
        self.assertEqual([raw for sig, raw in fields if sig == b'INDX'], [b'\x0a\x00\x02\x00', b'\x64\x00\x00\x00'])
        self.assertEqual([raw for sig, raw in fields if sig == b'QSDT'], [b'\0', b'\x01'])
        self.assertNotIn(b'VMAD', dict(fields))
        self.assertEqual(actual['native']['extra_subrecords'], [])

    def test_quest_fragment_and_alias_vmad_literal_fixture(self):
        aliases = {0: [{'name': 'AliasEvent', 'properties': []}]}
        actual = self.write(fragment=fragment_script(), aliases=aliases)
        self.assertEqual(actual['fragment_script'], fragment_script())
        self.assertEqual(actual['alias_scripts'], aliases)
        vmad = dict(list(q.records(self.path))[1].subs())[b'VMAD']
        expected = bytes.fromhex(
            '060002000000'  # Version6, object format2, zero ordinary scripts.
            '030100'        # FO4 bind version3, one stage fragment.
            '070051465f54657374000100'  # QF_Test, local, one property.
            '0c00416c6961735f506c6179657201010000000000080001'
            '0a0000000000000001'  # Stage10, log0, marker1.
            '070051465f546573740600467261673130'
            '01000000000000080001060002000100'  # Alias0 on own quest;6/2;one script.
            '0a00416c6961734576656e74000000')
        self.assertEqual(vmad, expected)
        decoded = q.decode_vmad(expected)
        self.assertEqual(decoded['scripts'], [])
        self.assertEqual(decoded['alias_forms'], {0: q.FORM_ID})

    def test_alias_only_binding_has_empty_fragment_name_without_script_data(self):
        actual = self.write(aliases={0: [{'name': 'OnlyAlias', 'properties': []}]})
        self.assertIsNone(actual['fragment_script'])
        raw = dict(list(q.records(self.path))[1].subs())[b'VMAD']
        self.assertEqual(raw[:13], bytes.fromhex('06000200000003000000000100'))
        self.assertEqual(actual['alias_scripts'][0][0]['name'], 'OnlyAlias')

    def test_custom_master_remaps_own_quest_and_alias_properties(self):
        source = plan()
        source['masters'] = ['Fallout4.esm', 'MyWorld.esp']
        source['aliases'][0]['fill']['form'] = 0x01001234
        fragment = fragment_script()
        fragment['properties'][0]['form'] = 0x02000800
        actual = self.write(source, fragment, {0: [{'name': 'A', 'properties': []}]})
        self.assertEqual(actual['form_id'], 0x02000800)
        self.assertEqual(actual['masters'], source['masters'])
        self.assertEqual(actual['aliases'][0]['fill']['form'], 0x01001234)
        self.assertEqual(actual['fragment_script'], fragment)

    def test_unique_actor_optional_unicode_and_sparse_indices(self):
        source = plan()
        source['aliases'][0].update(id=32767, name='Courier', optional=True, fill={'kind': 'unique_actor', 'form': 0x1234})
        source['objectives'][0].update(index=65535, targets=[32767], text='Find the courier — pääste')
        source['stages'][0]['index'] = 65534
        actual = self.write(source)
        self.assertEqual(actual['native']['next_alias_id'], 32768)
        self.assertEqual(actual['aliases'], source['aliases'])
        self.assertEqual(actual['objectives'], source['objectives'])
        self.assertEqual([s['index'] for s in actual['stages']], [100, 65534])

    def test_bad_shape_types_ranges_and_references_are_rejected(self):
        mutations = [lambda p: p.update(schema=True), lambda p: p.update(typo=1),
                     lambda p: p.update(plugin='../x.esp'), lambda p: p.update(plugin='CON.esp'),
                     lambda p: p.update(masters=[]), lambda p: p.update(masters=['Fallout4.esm', 'fallout4.ESM']),
                     lambda p: p['quest'].update(priority=True), lambda p: p['quest'].update(type=15),
                     lambda p: p['quest'].update(title='bad\0text'), lambda p: p['quest'].update(start_game_enabled=1),
                     lambda p: p['stages'][0].update(index=65535), lambda p: p['stages'][0].update(complete=True, fail=True),
                     lambda p: p['stages'].append(deepcopy(p['stages'][0])),
                     lambda p: p['objectives'][0].update(targets=[5]), lambda p: p['objectives'][0].update(targets=[0, 0]),
                     lambda p: p['aliases'][0].update(id=32768), lambda p: p['aliases'][0]['fill'].update(form=0x01000014),
                     lambda p: p['aliases'][0]['fill'].update(kind='typo'), lambda p: p['aliases'][0]['fill'].update(form=0),
                     lambda p: p['aliases'].append(deepcopy(p['aliases'][0]))]
        for change in mutations:
            source = plan()
            change(source)
            with self.subTest(plan=source), self.assertRaises(ValueError): q.build_plugin(source)

    def test_bad_vmad_bindings_rejected_before_output(self):
        mutations = [lambda f: f['fragments'][0].update(stage=99), lambda f: f['fragments'][0].update(index=1),
                     lambda f: f['fragments'].append(deepcopy(f['fragments'][0])),
                     lambda f: f['properties'][0].update(form=0x14), lambda f: f['properties'][0].update(alias=9),
                     lambda f: f.update(name='..\\Bad'), lambda f: f['properties'][0].update(type='int')]
        for change in mutations:
            fragment = fragment_script()
            change(fragment)
            with self.subTest(fragment=fragment), self.assertRaises(ValueError): q.build_plugin(plan(), fragment)
        for aliases in ({1: [{'name': 'Missing', 'properties': []}]}, {'0': []}, {0: []}, []):
            with self.subTest(aliases=aliases), self.assertRaises(ValueError): q.build_plugin(plan(), alias_scripts=aliases)

    def test_decoder_rejects_truncation_trailing_bytes_and_bad_formats(self):
        self.write(fragment=fragment_script(), aliases={0: [{'name': 'A', 'properties': []}]})
        raw = dict(list(q.records(self.path))[1].subs())[b'VMAD']
        # Six-byte bare VMAD is valid; all partial extra-binding data must fail.
        for length in (0, 1, 5, 7, 9, 12, len(raw)-1):
            with self.subTest(length=length), self.assertRaises(ValueError): q.decode_vmad(raw[:length])
        for bad in (raw+b'\0', b'\x05'+raw[1:], raw[:6]+b'\x02'+raw[7:]):
            with self.assertRaises(ValueError): q.decode_vmad(bad)

    def test_inspect_reads_compressed_ck_record_and_reports_extra_fields(self):
        self.write()
        header, quest = list(q.records(self.path))
        payload = quest.payload + q.sub('NAM2', q.zstr('CK designer note'))
        compressed = struct.pack('<I', len(payload)) + zlib.compress(payload)
        raw_record = struct.pack('<4sIII', b'QUST', len(compressed), 0x40000, quest.form_id) + quest.tail + compressed
        self.path.write_bytes(q.packed(header) + q.group(b'QUST', 0, raw_record))
        actual = q.inspect_plugin(self.path)
        self.assertEqual(actual['quest'], plan()['quest'])
        self.assertEqual(actual['native']['extra_subrecords'], ['NAM2'])

    def test_ck_null_alias_voice_type_is_equivalent_but_nonzero_is_reported(self):
        expected = self.write()
        header, quest = list(q.records(self.path))
        original = quest.payload
        for value in (0, 0x1234):
            quest.payload = original.replace(q.sub('ALED', b''), q.sub('VTCK', struct.pack('<I', value)) + q.sub('ALED', b''))
            self.path.write_bytes(q.packed(header) + q.group(b'QUST', 0, q.packed(quest)))
            actual = q.inspect_plugin(self.path)
            if value == 0: self.assertEqual(actual, expected)
            else: self.assertEqual(actual['native']['extra_subrecords'], ['VTCK'])

    def test_inspect_does_not_hide_duplicate_logs_or_missing_alias_end(self):
        for kind in ('log', 'alias'):
            self.write()
            header, quest = list(q.records(self.path))
            fields = []
            for sig, data in quest.subs():
                if kind == 'alias' and sig == b'ALED': continue
                fields.append(q.sub(sig, data))
                if kind == 'log' and sig == b'QSDT': fields.append(q.sub('QSDT', b'\0'))
            quest.payload = b''.join(fields)
            self.path.write_bytes(q.packed(header) + q.group(b'QUST', 0, q.packed(quest)))
            with self.subTest(kind=kind), self.assertRaises(ValueError): q.inspect_plugin(self.path)

    def test_actual_vanilla_quest_vmad_uses_the_same_fo4_layout(self):
        master = ROOT.parents[1] / 'Data/Fallout4.esm'
        if not master.exists(): self.skipTest('Fallout4.esm not installed')
        quest = next(r for r in q.records(master, {b'QUST'}) if r.form_id == 0x3648)
        decoded = q.decode_vmad(dict(quest.subs())[b'VMAD'])
        self.assertEqual(quest.editor_id, 'DialogueDiamondCity')
        self.assertEqual(decoded['fragment_script']['name'], 'Fragments:Quests:QF_DialogueDiamondCity_00003648')
        self.assertIn({'stage': 70, 'index': 0, 'name': 'Fragment_Stage_0070_Item_00'}, decoded['fragment_script']['fragments'])
        self.assertEqual(set(decoded['alias_forms'].values()), {0x3648})
        self.assertEqual(decoded['alias_scripts'][36][0]['name'], 'DefaultAliasReadWhileSittingScript')


if __name__ == '__main__':
    unittest.main()
