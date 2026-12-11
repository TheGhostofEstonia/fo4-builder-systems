"""Project boundaries/staleness only; real exports and native records have separate proofs."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
import creature_project as C


class CreatureProjects(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root/'Creature.creature.json'
        self.config = C.new_project(self.path, 'TestCreature')

    def tearDown(self):
        self.temp.cleanup()

    def save(self, value=None):
        self.path.write_text(json.dumps(value or self.config), encoding='utf-8')

    def assets(self):
        assets = self.root/'assets'
        files = {'model': assets/'model.nif', 'skeleton': assets/'skeleton.hkx', 'profile': assets/'profile.json'}
        for key, path in files.items():
            path.write_bytes(key.encode())
        files['profile'].write_text(json.dumps({'reference_path': str(files['skeleton'])}))
        receipt = {key: str(path) for key, path in files.items()}
        receipt.update(model_sha256=C.digest(files['model']), skeleton_sha256=C.digest(files['skeleton']))
        (assets/'model-export.json').write_text(json.dumps(receipt))
        return files

    def test_draft_is_safe_and_never_overwrites(self):
        self.assertEqual(C.read_project(self.path), self.config)
        self.assertTrue((self.root/'assets').is_dir())
        self.assertTrue((self.root/'animations').is_dir())
        before = self.path.read_bytes()
        with self.assertRaises(FileExistsError):
            C.new_project(self.path, 'Other')
        self.assertEqual(self.path.read_bytes(), before)

    def test_schema_rejects_ambiguous_and_unsafe_values(self):
        for key, value in (('version', True), ('id', '../Other'), ('id', 'Bad-Name'),
                           ('display_name', 'nul\0name'), ('data', [])):
            with self.subTest(key=key, value=value):
                config = {**self.config, key: value}
                self.save(config)
                with self.assertRaises(ValueError):
                    C.read_project(self.path)
        self.path.write_text('{"kind":"creature_project","kind":"other"}')
        with self.assertRaises(ValueError):
            C.read_project(self.path)
        self.config['notes'] = 'First line\nSecond line'
        self.save()
        self.assertIn('\n', C.read_project(self.path)['notes'])

    def test_extra_assets_and_live_data_outputs_are_guarded(self):
        for destination in ('../bad.pex', r'C:\bad.pex', 'MyOverride.esp'):
            self.config['data_files'] = [dict(source='some.pex', destination=destination)]
            self.save()
            with self.assertRaises(ValueError):
                C.read_project(self.path)
        self.config['data_files'] = []
        self.config['output'] = str(self.root/'Game/Data/CreatureBuild')
        self.save()
        with patch.object(C, 'game_directory', return_value=self.root/'Game'):
            with self.assertRaises(ValueError):
                C.read_project(self.path)
        self.config['output'] = 'animations/build'
        self.save()
        with self.assertRaises(ValueError):
            C.read_project(self.path)

    def test_check_reports_missing_model_as_missing(self):
        import creature_registration as R
        import creature
        with patch.object(R, 'inspect_donor', return_value={'donor': 'molerat', 'attachments': []}, create=True), \
             patch.object(R, 'validate_settings', return_value={}, create=True), \
             patch.object(creature, 'coverage', return_value={'covered': [], 'unknown_fbx': []}):
            result = C.check(self.path, emit=lambda _: None)
        self.assertFalse(result['ok'])
        checks = {row['component']: row for row in result['checks']}
        self.assertEqual(checks['Exported skin and rig']['state'], 'missing')
        self.assertEqual(checks['AI and gameplay attachments']['state'], 'donor-retained')

    def test_latest_refuses_input_and_staged_changes(self):
        files = self.assets()
        import creature
        import creature_registration as R

        def clone(donor, animations, data, **options):
            actor = Path(data)/'Meshes/Actors/fapc_testcreature'
            actor.mkdir(parents=True)
            (actor/'skeleton.hkx').write_bytes(b'unit fixture, not Havok')
            return {'folder': str(actor), 'donor': donor, 'results': []}

        def stage(manifest, identifier, output, *args, **kwargs):
            target = Path(output)/'Data'/('FAPCreature_'+identifier+'.esp')
            target.write_bytes(b'unit fixture, not an ESP')
            return dict(plugin=str(target), race_form_local='000800', npc_form_local='000801')

        def package(work, output):
            output.mkdir()
            report = output/'package.json'
            report.write_text('{}')
            return dict(report=str(report))

        audit = dict(ok=True, errors=[], checks=[], attachments=[], warnings=[], donor_sources={})
        with patch.object(C, 'check', return_value=audit), patch.object(creature, 'build', side_effect=clone), \
             patch.object(R, 'stage', side_effect=stage), patch.object(C, '_package', side_effect=package), \
             patch.object(C, '_donor_sources', return_value={}):
            result = C.build(self.path, emit=lambda _: None)
            self.assertEqual(C.latest(self.path)['plugin'], result['plugin'])
        pointer = self.root/'build/latest-build.json'
        original_pointer = pointer.read_bytes()
        files['model'].write_bytes(b'changed exported model')
        with self.assertRaisesRegex(ValueError, 'inputs changed'):
            C.latest(self.path)
        self.assertEqual(pointer.read_bytes(), original_pointer)

    def test_cancel_precedes_staging(self):
        from threading import Event
        stopped = Event()
        stopped.set()
        with self.assertRaises(InterruptedError):
            C.check(self.path, emit=lambda _: None, stop=stopped)

    def test_generated_output_never_contains_input_files(self):
        self.assets()
        output = self.root/'build'
        output.mkdir()
        for name in ('latest-build.json', 'installation-package.json', 'latest-install.json'):
            config = {**self.config, 'output': str(output)}
            target = output/name
            target.write_text(json.dumps(config))
            before = target.read_bytes()
            with self.assertRaisesRegex(ValueError, 'separate'):
                C.build(target, emit=lambda _: None)
            self.assertEqual(target.read_bytes(), before)
            self.assertFalse((output/'creature.lock').exists())
        receipt = self.root/'assets/model-export.json'
        exported = json.loads(receipt.read_text())
        protected = output/'latest-install.json'
        protected.write_text('{"reference_path":"irrelevant"}')
        exported['profile'] = str(protected)
        receipt.write_text(json.dumps(exported))
        with self.assertRaisesRegex(ValueError, 'separate'):
            C.build(self.path, emit=lambda _: None)
        self.assertFalse((output/'creature.lock').exists())

    def test_cancel_after_final_validation_never_installs(self):
        from threading import Event
        import asset_package
        stopped = Event()
        def validate(_):
            stopped.set()
            return {'package': 'must not be opened'}
        with patch.object(C, 'latest', side_effect=validate), patch.object(asset_package, 'install') as install:
            with self.assertRaises(InterruptedError):
                C.install(self.path, emit=lambda _: None, stop=stopped)
            install.assert_not_called()

    def test_asset_updates_use_stable_owner_and_preserve_native_plugin(self):
        import asset_package
        game = self.root/'Game'
        (game/'Data').mkdir(parents=True)
        plugin = game/'Data/FAPCreature_TestCreature.esp'
        plugin.write_bytes(b'native CK edits')
        package = self.root/'package.json'
        package.write_text(json.dumps({'files': [{'relative': plugin.name}, {'relative': 'Meshes/Actors/body.nif'}]}))
        report = dict(report='build-report.json', plugin=str(plugin), package=str(package))
        plans = []
        def install(plan):
            plans.append((Path(plan), json.loads(Path(plan).read_text())))
            return {'receipt': 'private unit fixture'}
        with patch.object(C, 'latest', return_value=report), patch.object(C, 'game_directory', return_value=game), \
             patch.object(asset_package, 'install', side_effect=install):
            full = C.install(self.path, emit=lambda _: None)
            assets = C.update_assets(self.path, emit=lambda _: None)
        self.assertEqual(plans[0][0], plans[1][0])
        self.assertEqual(len(plans[0][1]['files']), 2)
        self.assertEqual(plans[1][1]['files'], [{'relative': 'Meshes/Actors/body.nif'}])
        self.assertFalse(full['activation_changed'])
        self.assertTrue(assets['assets_only'])
        self.assertEqual(plugin.read_bytes(), b'native CK edits')

    def test_existing_native_plugin_is_protected_while_ck_is_open(self):
        import asset_package
        game = self.root/'Game'
        (game/'Data').mkdir(parents=True)
        plugin = game/'Data/Creature.esp'
        plugin.write_bytes(b'saved native project')
        package = self.root/'package.json'
        package.write_text('{"files":[]}')
        report = dict(plugin=str(plugin), package=str(package))
        with patch.object(C, 'latest', return_value=report), patch.object(C, 'game_directory', return_value=game), \
             patch.object(C, '_editor_running', return_value=True), patch.object(asset_package, 'install') as install:
            with self.assertRaisesRegex(RuntimeError, 'Close Creation Kit'):
                C.install(self.path, emit=lambda _: None)
            install.assert_not_called()
        self.assertEqual(plugin.read_bytes(), b'saved native project')


if __name__ == '__main__':
    unittest.main()
