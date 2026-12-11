"""Export regressions: use scratch projects and a fake game, never live Data."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import workflow,object_project,installation,test_session


class PreflightTests(unittest.TestCase):
    def test_relative_paths_and_annotation_sidecar_without_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'clip.fbx').write_bytes(b'fbx')
            sidecar=root/'clip.annotations.json';sidecar.write_text('{}')
            project=root/'project.json';project.write_text(json.dumps({'source':'clip.fbx','output':'out/clip.hkx'}))
            with patch.object(workflow,'convert') as convert:
                report=workflow.check_project(project)
            convert.assert_not_called()
            self.assertEqual(report['output'],str(root/'out/clip.hkx'))
            self.assertIn(str(sidecar),report['inputs_sha256'])
            self.assertFalse((root/'out').exists())

    def test_bad_publish_target_fails_before_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'clip.fbx').write_bytes(b'fbx')
            project=root/'project.json';project.write_text(json.dumps({'source':'clip.fbx'}))
            with patch.object(workflow,'convert') as convert:
                with self.assertRaisesRegex(ValueError,'no NPC'):workflow.run_project(project,publish=True)
                convert.assert_not_called()

    def test_missing_mapping_and_existing_output_fail_without_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/'clip.fbx').write_bytes(b'fbx');output=root/'clip.hkx';output.write_bytes(b'old')
            project=root/'project.json'
            for options,message in (({},'Output exists'),({'overwrite':True,'mapping':'missing.json'},'Missing mapping')):
                project.write_text(json.dumps({'source':'clip.fbx',**options}))
                with self.assertRaisesRegex(ValueError,message):workflow.check_project(project)
                self.assertEqual(output.read_bytes(),b'old')


class ObjectSafetyTests(unittest.TestCase):
    def fixture(self,root):
        source=root/'source.blend';source.write_bytes(b'blend')
        project=root/'project.json';project.write_text(json.dumps({'source':'source.blend','output':'output'}))
        output=root/'output';output.mkdir()
        for name in ('AnimatedObject.nif','Stations.nif','Demo.esp','FAPObjectMotion.pex'):(output/name).write_bytes(name.encode())
        studio=root/'studio';studio.mkdir();(studio/'FAPObjectMotion.psc').write_bytes(b'script')
        data=root/'game/Data';data.mkdir(parents=True);(data/'Parent.esp').write_bytes(b'parent')
        manifest={'source':str(source),'config_sha256':installation.digest(project),'source_sha256':installation.digest(source),
                  'model':str(output/'AnimatedObject.nif'),'station_model':str(output/'Stations.nif')}
        for key,filename in (('model_sha256','AnimatedObject.nif'),('station_sha256','Stations.nif')):manifest[key]=installation.digest(output/filename)
        plan={'identifier':'Demo','plugin':str(output/'Demo.esp'),'plugin_sha256':installation.digest(output/'Demo.esp'),
              'source_plugin':str(data/'Parent.esp'),'source_sha256':installation.digest(data/'Parent.esp'),
              'manifest':manifest,'config_path':str(project),'masters':[],
              'script_sha256':installation.digest(output/'FAPObjectMotion.pex'),'source_script_sha256':installation.digest(studio/'FAPObjectMotion.psc')}
        plan_path=output/'object-plan.json';plan_path.write_text(json.dumps(plan))
        return source,project,output,studio,data,plan_path

    def test_project_relative_paths_and_source_station_staleness(self):
        with tempfile.TemporaryDirectory() as tmp:
            source,project,output,studio,data,plan_path=self.fixture(Path(tmp))
            self.assertEqual(object_project.project_config(project)['source'],str(source))
            manifest=json.loads(plan_path.read_text())['manifest']
            object_project.verify_build(project,manifest)
            source.write_bytes(b'new mesh')
            with self.assertRaisesRegex(ValueError,'source mesh changed'):object_project.verify_build(project,manifest)
            source.write_bytes(b'blend');(output/'Stations.nif').write_bytes(b'new station')
            with self.assertRaisesRegex(ValueError,'build asset changed'):object_project.verify_build(project,manifest)

    def test_generated_track_is_verified_and_published_with_its_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source,project,output,studio,data,plan_path=self.fixture(root)
            plan=json.loads(plan_path.read_text());track=output/'Track.nif';track.write_bytes(b'track')
            plan['manifest'].update(track_model=str(track),track_sha256=installation.digest(track));plan_path.write_text(json.dumps(plan))
            self.assertEqual([a[0] for a in object_project.build_assets(plan['manifest'])],['AnimatedObject.nif','Stations.nif','Track.nif'])
            with patch.object(object_project,'GAME',data.parent),patch.object(object_project,'ROOT',studio), \
                 patch.object(installation,'ROOT',studio),patch.object(test_session,'running_games',return_value=[]), \
                 patch.object(object_project,'enabled_lists',return_value={}):
                result=object_project.install(plan_path)
                installed=data/'Meshes/FAPObjects/Demo/Track.nif';self.assertEqual(installed.read_bytes(),b'track')
                installed.write_bytes(b'user edit')
                with self.assertRaisesRegex(ValueError,'edited or is unowned'):object_project.install(plan_path)
                installed.write_bytes(b'track');installation.rollback(result['receipt'])
            track.write_bytes(b'rebuilt elsewhere')
            with self.assertRaisesRegex(ValueError,'build asset changed'):object_project.verify_build(project,plan['manifest'])

    def test_publishing_guards_every_asset_and_rolls_back_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source,project,output,studio,data,plan_path=self.fixture(root)
            with patch.object(object_project,'GAME',data.parent),patch.object(object_project,'ROOT',studio), \
                 patch.object(installation,'ROOT',studio),patch.object(test_session,'running_games',return_value=[]), \
                 patch.object(object_project,'enabled_lists',return_value={}):
                result=object_project.install(plan_path)
                original={p:p.read_bytes() for p in data.rglob('*') if p.is_file()}
                for relative in ('Meshes/FAPObjects/Demo/AnimatedObject.nif','Meshes/FAPObjects/Demo/Stations.nif','Scripts/FAPObjectMotion.pex','Scripts/Source/User/FAPObjectMotion.psc'):
                    target=data/relative;previous=target.read_bytes();target.write_bytes(b'user edit')
                    with self.assertRaisesRegex(ValueError,'edited or is unowned'):object_project.install(plan_path)
                    self.assertEqual(target.read_bytes(),b'user edit');target.write_bytes(previous)
                (output/'FAPObjectMotion.pex').write_bytes(b'changed compiled script')
                with self.assertRaisesRegex(ValueError,'playback script changed'):object_project.install(plan_path)
                for p,raw in original.items():self.assertEqual(p.read_bytes(),raw)
                installation.rollback(result['receipt'])
                self.assertFalse((output/'object-installed.json').exists())
                self.assertEqual([p.name for p in data.rglob('*') if p.is_file()],['Parent.esp'])

    def test_cli_check_install_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source,project,output,studio,data,plan_path=self.fixture(root)
            # No object-manifest.json yet: check resolves the project and reports no build.
            report=object_project.cli(['check',str(project)]);self.assertEqual((report['status'],report['manifest']),('ready',None))
            self.assertEqual(report['resolved_project']['source'],str(source));self.assertFalse((data/'Meshes').exists())
            with patch.object(object_project,'GAME',data.parent),patch.object(object_project,'ROOT',studio), \
                 patch.object(installation,'ROOT',studio),patch.object(test_session,'running_games',return_value=[]), \
                 patch.object(object_project,'enabled_lists',return_value={}):
                result=object_project.cli(['install',str(plan_path)])
                self.assertEqual((data/'Meshes/FAPObjects/Demo/AnimatedObject.nif').read_bytes(),b'AnimatedObject.nif')
                self.assertEqual(object_project.cli(['rollback',result['receipt']])['status'],'rolled back')
                self.assertEqual([p.name for p in data.rglob('*') if p.is_file()],['Parent.esp'])
                with self.assertRaisesRegex(ValueError,'not active'):object_project.cli(['rollback',result['receipt']])
            with self.assertRaises(SystemExit),patch('sys.stderr'):object_project.cli(['rollback'])


if __name__=='__main__':unittest.main()
