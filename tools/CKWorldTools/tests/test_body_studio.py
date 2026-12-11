"""Body Studio data layer on a synthetic Data folder: sliders, BodyGen files, plugin NPC scan, tri morphs."""
from pathlib import Path
import json, struct, sys, tempfile, unittest, zlib
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import body_data as bd


def sub(sig, data):
    return sig + struct.pack('<H', len(data)) + data


def record(sig, formid, data, compressed=False):
    flags = 0
    if compressed: data, flags = struct.pack('<I', len(data)) + zlib.compress(data), 0x40000
    return sig + struct.pack('<IIIIHH', len(data), flags, formid, 0, 131, 0) + data


def plugin(masters, npcs, other_group=True):
    header = sub(b'HEDR', struct.pack('<fII', 1.0, len(npcs), 0x800))
    for m in masters: header += sub(b'MAST', m.encode() + b'\0') + sub(b'DATA', b'\0' * 8)
    out = record(b'TES4', 0, header)
    if other_group:
        weapon = record(b'WEAP', 0x01000801, sub(b'EDID', b'Gun\0'))
        out += b'GRUP' + struct.pack('<I', 24 + len(weapon)) + b'WEAP' + b'\0' * 12 + weapon
    body = b''.join(record(b'NPC_', fid, sub(b'EDID', edid.encode() + b'\0') + sub(b'ACBS', struct.pack('<I', flags) + b'\0' * 16) + sub(b'FULL', name.encode() + b'\0'), compressed=i % 2 == 1)
                    for i, (fid, edid, flags, name) in enumerate(npcs))
    return out + b'GRUP' + struct.pack('<I', 24 + len(body)) + b'NPC_' + b'\0' * 12 + body


class BodyStudioData(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(); self.data = Path(self.folder.name)
        sliders = self.data / 'F4SE/Plugins/F4EE/Sliders'
        (sliders / 'CBBE.esp').mkdir(parents=True); (sliders / 'Anatomy.esp').mkdir()
        (sliders / 'CBBE.esp/sliders.json').write_text(json.dumps([
            {'name': '$Breasts', 'morph': 'Breasts', 'minimum': 0, 'maximum': 1, 'gender': 1},
            {'name': '$Butt', 'morph': 'Butt', 'minimum': 0, 'maximum': 1, 'gender': 1}]))
        (sliders / 'Anatomy.esp/sliders.json').write_text(json.dumps([{'name': 'Biceps', 'morph': 'BTBiceps', 'gender': 0}]))
        categories = self.data / 'Tools/BodySlide/SliderCategories'; categories.mkdir(parents=True)
        # Real mods ship this malformed (no space between attributes); BodySlide accepts it.
        (categories / 'CBBE.xml').write_text('<SliderCategories><Category name="Breasts"><Slider name="Breasts"displayname="Size" /></Category>'
                                             '<Category name="Butt &amp; Hips"><Slider name="Butt" displayname="Size" /></Category></SliderCategories>')
        self.loose = self.data / 'F4SE/Plugins/F4EE/BodyGen/Loose'; self.loose.mkdir(parents=True)
        (self.loose / 'Silhouette_templates.ini').write_text('# generated\nSilhouette_Piper=Breasts@0.2, Butt@0.1:0.3, Marker@653667\n')
        (self.loose / 'Silhouette_morphs.ini').write_text('All|Female|HumanRace=Silhouette_Piper\nFallout4.esm|002F1E|Female=Silhouette_Piper\nFallout4.esm|7|Male=Silhouette_Piper\n')

    def tearDown(self):
        self.folder.cleanup()

    def test_sliders_use_bodyslide_categories_per_sex(self):
        female = bd.sliders(1, self.data)
        self.assertEqual([(s.morph, s.label, s.category) for s in female], [('Breasts', 'Size', 'Breasts'), ('Butt', 'Size', 'Butt & Hips')])
        self.assertEqual([(s.morph, s.label, s.category, s.maximum) for s in bd.sliders(0, self.data)], [('BTBiceps', 'Biceps', 'Anatomy', 1.0)])

    def test_bodygen_parsing(self):
        templates, _ = bd.read_templates(self.loose / 'Silhouette_templates.ini')
        self.assertEqual(templates['Silhouette_Piper'], {'Breasts': 0.2, 'Butt': 0.2, 'Marker': 653667})
        morphs = bd.read_morphs(self.loose / 'Silhouette_morphs.ini')
        self.assertEqual(set(morphs), {('fallout4.esm', 0x2F1E, 1), ('fallout4.esm', 7, 0)})  # race rules are not NPC lines
        self.assertEqual(bd.template_library(self.data), {'Silhouette: Silhouette_Piper': templates['Silhouette_Piper']})

    def test_store_roundtrip_rules_and_override_order(self):
        store = bd.Store(self.data)
        self.assertIn('Silhouette', store.validate_name('Silhouette_Piper'))
        self.assertIsNotNone(store.validate_name('has space'))
        self.assertIsNone(store.validate_name('Athletic'))
        store.bodies['Athletic'] = bd.Body('Athletic', 1, {'Breasts': 0.5, 'Butt': 0.0, 'Unknown': 0.25})
        store.bodies['Brute'] = bd.Body('Brute', 0, {'BTBiceps': 1.0})
        piper = bd.NPC('Fallout4.esm', 0x2F1E, 'CompanionPiper', 1)
        player = bd.NPC('Fallout4.esm', 7, 'Player', 0)
        store.assign(piper, 'Athletic')
        with self.assertRaises(ValueError): store.assign(piper, 'Brute')
        store.assign(player, 'Athletic'); store.assign(player, 'Brute')  # the Player may have one body per sex
        store.save()
        morphs = store.morphs_path.read_text()
        self.assertIn('Fallout4.esm|002F1E|Female=Athletic', morphs)
        self.assertIn('Fallout4.esm|000007|Male=Brute', morphs)
        self.assertIn('Athletic=Breasts@0.5, Unknown@0.25\r\n', store.templates_path.read_bytes().decode())
        # LooksMenu reads Loose files alphabetically; ours must come after the other generated files.
        self.assertEqual(sorted(p.name for p in self.loose.glob('*_morphs.ini'))[-1], store.morphs_path.name)
        again = bd.Store(self.data)
        self.assertEqual(again.bodies['Athletic'].values, {'Breasts': 0.5, 'Unknown': 0.25})
        self.assertEqual(again.bodies['Brute'].gender, 0)
        self.assertEqual(again.assigned(player), [(0, 'Brute'), (1, 'Athletic')])
        self.assertEqual(again.assignments[('fallout4.esm', 0x2F1E, 1)].editor_id, 'CompanionPiper')
        self.assertEqual(bd.other_assignments(piper, self.data), [('Silhouette', 1, ['Silhouette_Piper'])])
        again.rename('Athletic', 'Runner'); self.assertEqual(again.assigned(piper), [(1, 'Runner')])
        again.delete('Runner'); self.assertEqual(again.assigned(piper), []); self.assertEqual(again.assigned(player), [(0, 'Brute')])
        self.assertFalse(again.external_change())
        store.save(); self.assertTrue(again.external_change())

    def test_bodyslide_preset_import(self):
        path = self.data / 'preset.xml'
        path.write_text('<SliderPresets><Preset name="Curvy" set="CBBE"><SetSlider name="Breasts" size="small" value="10"/>'
                        '<SetSlider name="Breasts" size="big" value="40"/><SetSlider name="Butt" size="big" value="-20"/></Preset></SliderPresets>')
        self.assertEqual(bd.bodyslide_presets(path), {'Curvy': {'Breasts': 0.4, 'Butt': -0.2}})

    def test_scan_resolves_defining_plugin_and_overrides(self):
        (self.data / 'Fallout4.esm').write_bytes(plugin([], [(0x2F1E, 'CompanionPiper', 1, 'Piper'), (7, 'Player', 0, '')]))
        (self.data / 'Mod.esp').write_bytes(plugin(['Fallout4.esm'], [(0x00002F1E, 'CompanionPiper', 0, 'Piper Changed'), (0x01000800, 'ModNPC', 1, 'New')]))
        npcs = bd.scan_npcs(['Fallout4.esm', 'Missing.esp', 'Mod.esp'], self.data)
        piper = npcs[('fallout4.esm', 0x2F1E)]
        self.assertEqual((piper.plugin, piper.gender, piper.name, piper.source), ('Fallout4.esm', 0, 'Piper Changed', 'Mod.esp'))
        self.assertEqual((npcs[('mod.esp', 0x800)].editor_id, npcs[('mod.esp', 0x800)].plugin), ('ModNPC', 'Mod.esp'))
        self.assertTrue(npcs[('fallout4.esm', 7)].is_player())

    def test_tri_reader(self):
        data = b'PIRT' + struct.pack('<H', 1) + bytes([4]) + b'CBBE' + struct.pack('<H', 1) + bytes([7]) + b'Breasts'
        data += struct.pack('<fH', 0.5, 2) + struct.pack('<H3h', 3, 2, -4, 6) + struct.pack('<H3h', 9, 0, 0, 2)
        path = self.data / 'body.tri'; path.write_bytes(data)
        self.assertEqual(bd.read_tri(path), {'CBBE': {'Breasts': [(3, 1.0, -2.0, 3.0), (9, 0.0, 0.0, 1.0)]}})


if __name__ == '__main__':
    unittest.main()
