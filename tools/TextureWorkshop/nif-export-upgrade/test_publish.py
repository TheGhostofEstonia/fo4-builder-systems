"""Exercise the installed publisher against disposable game-folder fixtures."""
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ADDON = Path(r'C:\Users\taavi\AppData\Roaming\Blender Foundation\Blender\5.2\scripts\addons\texture_workshop')
spec = importlib.util.spec_from_file_location('fo4_material_test', ADDON / 'fo4_material.py')
material = importlib.util.module_from_spec(spec)
spec.loader.exec_module(material)
# Isolate the disk publisher from Blender so fault injection cannot touch a live scene.
tree = ast.parse((ADDON / 'fo4_export.py').read_text(encoding='utf-8-sig'))
selected = [node for node in tree.body if isinstance(node, ast.FunctionDef)
            and node.name in {'asset_namespace', 'finish_export', 'file_hash', 'stem'}]
env = dict(hashlib=hashlib, json=json, os=os, re=re, shutil=shutil,
           tempfile=tempfile, Path=Path, fo4_material=material, DEFAULT_NAMESPACE='000UPT')
exec(compile(ast.Module(body=selected, type_ignores=[]), str(ADDON / 'fo4_export.py'), 'exec'), env)


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='tw-publisher-test-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game = self.root / 'Data'
        self.game.mkdir()
        env['GAME_DATA'] = self.game
        self.bundle = self.root / 'asset_v001'
        self.bundle.mkdir()
        self.settings = SimpleNamespace(texture_folder='000UPT', asset_name='asset', last_export='', status='')
        self.mesh = Path('Meshes/000UPT/asset')
        self.nif = self.mesh / 'asset.nif'
        self.texture = Path('Textures/000UPT/asset/asset_d.dds')
        self.bgsm = Path('Materials/000UPT/asset.bgsm')
        for relative, data in ((self.nif, b'new nif'), (self.texture, b'new dds'), (self.bgsm, b'new bgsm')):
            self.write(self.bundle / 'Data' / relative, data)
        self.write(self.bundle / 'asset.fbx', b'new fbx')
        self.write(self.bundle / 'baked_mesh.blend', b'new blend')
        self.manifest({'mesh_object': 'asset'})

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def manifest(self, report):
        (self.bundle / 'manifest.json').write_text(json.dumps(report))

    def snapshot(self):
        return {str(p.relative_to(self.game)): p.read_bytes()
                for p in self.game.rglob('*') if p.is_file()}

    def publish(self):
        return env['finish_export'](self.bundle, self.settings)

    def old_files(self):
        for relative, data in ((self.nif, b'old nif'), (self.texture, b'old dds'), (self.bgsm, b'old bgsm'),
                               (self.mesh / 'asset.fbx', b'old fbx'), (self.mesh / 'baked_mesh.blend', b'old blend')):
            self.write(self.game / relative, data)

    def test_runtime_only_and_verified_retired_sources(self):
        self.old_files()
        self.write(self.game / self.mesh / 'unrelated.blend', b'keep me')
        self.publish()
        self.assertEqual((self.game / self.nif).read_bytes(), b'new nif')
        self.assertEqual((self.game / self.texture).read_bytes(), b'new dds')
        self.assertEqual((self.game / self.bgsm).read_bytes(), b'new bgsm')
        for filename, content in [('asset.fbx', b'old fbx'), ('baked_mesh.blend', b'old blend')]:
            self.assertFalse((self.game / self.mesh / filename).exists())
            self.assertEqual((self.bundle / 'PreviousGameFiles' / self.mesh / filename).read_bytes(), content)
        self.assertEqual((self.game / self.mesh / 'unrelated.blend').read_bytes(), b'keep me')
        self.assertEqual((self.bundle / 'asset.fbx').read_bytes(), b'new fbx')
        self.assertEqual((self.bundle / 'baked_mesh.blend').read_bytes(), b'new blend')
        report = json.loads((self.bundle / 'manifest.json').read_text())
        self.assertEqual(len(report['installed_files']), 3)
        self.assertEqual(len(report['archived_authoring_files']), 2)
        self.assertFalse(list(self.game.rglob('.tw-*')))

    def test_old_mesh_bundle_rejected_without_modifying_game(self):
        self.old_files()
        before = self.snapshot()
        (self.bundle / 'Data' / self.nif).unlink()
        with self.assertRaisesRegex(ValueError, 'no completed Fallout NIF'):
            self.publish()
        self.assertEqual(self.snapshot(), before)

    def test_map_only_export_does_not_retire_sources(self):
        self.old_files()
        (self.bundle / 'Data' / self.nif).unlink()
        self.manifest({'operation': 'SMOOTHSPEC'})
        self.publish()
        self.assertEqual((self.game / self.mesh / 'asset.fbx').read_bytes(), b'old fbx')
        self.assertEqual((self.game / self.mesh / 'baked_mesh.blend').read_bytes(), b'old blend')

    def test_install_replace_failure_restores_overwritten_files(self):
        self.old_files()
        before = self.snapshot()
        original = os.replace
        calls = 0
        def failing_replace(source, target):
            nonlocal calls
            if str(source).find('.tw-') >= 0:
                calls += 1
                if calls == 2:
                    raise OSError('injected install failure')
            return original(source, target)
        with mock.patch.object(os, 'replace', side_effect=failing_replace):
            with self.assertRaisesRegex(OSError, 'rolled back'):
                self.publish()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.settings.last_export, '')

    def test_install_replace_failure_removes_new_files(self):
        original = os.replace
        calls = 0
        def failing_replace(source, target):
            nonlocal calls
            if str(source).find('.tw-') >= 0:
                calls += 1
                if calls == 2:
                    raise OSError('injected install failure')
            return original(source, target)
        with mock.patch.object(os, 'replace', side_effect=failing_replace):
            with self.assertRaisesRegex(OSError, 'rolled back'):
                self.publish()
        self.assertEqual(self.snapshot(), {})

    def test_retirement_failure_restores_retired_and_runtime_files(self):
        self.old_files()
        before = self.snapshot()
        original = Path.unlink
        def failing_unlink(path, *args, **kwargs):
            if path == self.game / self.mesh / 'baked_mesh.blend':
                raise OSError('injected retirement failure')
            return original(path, *args, **kwargs)
        with mock.patch.object(Path, 'unlink', new=failing_unlink):
            with self.assertRaisesRegex(OSError, 'rolled back'):
                self.publish()
        self.assertEqual(self.snapshot(), before)

    def test_manifest_commit_failure_restores_every_game_file(self):
        self.old_files()
        before = self.snapshot()
        manifest_before = (self.bundle / 'manifest.json').read_bytes()
        original = os.replace
        def failing_replace(source, target):
            if Path(target) == self.bundle / 'manifest.json':
                raise OSError('injected manifest commit failure')
            return original(source, target)
        with mock.patch.object(os, 'replace', side_effect=failing_replace):
            with self.assertRaisesRegex(OSError, 'rolled back'):
                self.publish()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual((self.bundle / 'manifest.json').read_bytes(), manifest_before)

    def test_backup_corruption_aborts_before_game_mutation(self):
        self.old_files()
        before = self.snapshot()
        original = shutil.copy2
        def corrupt_backup(source, target, *args, **kwargs):
            result = original(source, target, *args, **kwargs)
            if Path(target).name == 'asset.fbx':
                Path(target).write_bytes(b'corrupted')
            return result
        with mock.patch.object(shutil, 'copy2', side_effect=corrupt_backup):
            with self.assertRaisesRegex(OSError, 'rolled back'):
                self.publish()
        self.assertEqual(self.snapshot(), before)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(PublishTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {'tests_run': result.testsRun, 'successful': result.wasSuccessful(),
              'failures': [str(t) + '\n' + detail for t, detail in result.failures],
              'errors': [str(t) + '\n' + detail for t, detail in result.errors]}
    Path(__file__).with_name('publisher_test_report.json').write_text(json.dumps(report, indent=2))
    raise SystemExit(0 if result.wasSuccessful() else 1)
