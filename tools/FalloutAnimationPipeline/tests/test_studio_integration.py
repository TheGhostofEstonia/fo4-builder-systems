"""Actual Blender, Havok conversion, NIF readback and skinned preview checks."""
from pathlib import Path
import json,math,subprocess,sys,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from pipeline import load_config,game_directory,nifly_directory

class StudioIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out=ROOT/'test-output/studio';cls.config=load_config()
        cls.blender(ROOT/'tests/studio_blender_fixture.py')
    @classmethod
    def blender(cls,script,*args):
        command=[cls.config['blender'],'--background','--factory-startup','--python-exit-code','1','--python',str(script)]
        if args:command+=['--',*map(str,args)]
        result=subprocess.run(command,capture_output=True,text=True,timeout=180)
        if result.returncode:raise AssertionError(result.stdout+'\n'+result.stderr)
    def test_addon_export_converts_and_runs_quality(self):
        from workflow import run_project
        command=json.loads((self.out/'addon-export-command.json').read_text())[0]['command']
        result=run_project(command[3],source=command[5],emit=lambda _:None)
        self.assertEqual(result['conversion']['status'],'validated');self.assertEqual(result['quality']['warnings'],[])
    def test_matching_nif_and_custom_x64_skeleton_can_preview(self):
        self.blender(ROOT/'blender_model_export.py',self.out/'model-project.json')
        report=json.loads((self.out/'custom-model/model-export.json').read_text());self.assertEqual(report['bones'],2)
        self.assertEqual(Path(report['skeleton']).read_bytes()[16],8)
        from validate_hkx import load_reader
        module=load_reader();skeleton=module.load_fo4_skeleton(report['skeleton'])
        self.assertEqual(skeleton.bones,['Root','Tip'])
        from pipeline import convert
        path=self.out/'custom-converted.hkx'
        receipt=convert(self.out/'custom.fbx',path,profile_name=report['profile'],retarget=True,overwrite=True,emit=lambda _:None)
        self.assertTrue(receipt['animation']['valid']);self.assertGreater(receipt['animation']['animated_track_count'],0)
        from preview import build_preview
        preview=build_preview(path,self.out/'custom-preview',emit=lambda _:None,profile=report['profile'],meshes=[Path(report['model'])])
        self.assertTrue(preview.is_file())
        data=json.loads(preview.with_suffix('.json').read_text());self.assertEqual(data['armature_bones'],2)
        self.assertTrue(any('ARMATURE' in m['skin_modifiers'] for m in data['meshes']))

    def test_human_preview_displays_root_trajectory(self):
        from workflow import run_project
        from preview import build_preview
        from root_motion import read_root_motion
        command=json.loads((self.out/'addon-export-command.json').read_text())[1]['command']
        result=run_project(command[3],source=command[5],emit=lambda _:None)
        path=Path(result['conversion']['output'])
        self.assertTrue(read_root_motion(path)['present'])
        preview=build_preview(path,self.out/'root-preview',emit=lambda _:None)
        self.assertTrue(json.loads(preview.with_suffix('.json').read_text())['extracted_root_trajectory_applied'])
        self.blender(ROOT/'tests/studio_preview_readback.py',preview.parent)
    def test_object_export_readback_has_stops_and_synchronized_parts(self):
        from object_project import build,stage
        from object_route import Route
        config={'source':str(game_directory()/'Tools/FAPTrainDemo/UserTrain-original.blend'),'output':str(self.out/'object'),
            'body':['trainbody'],'doors':['door'],'wheels':['wheel'+str(i) for i in range(1,9)],
            'radius_m':8,'station_spacing_m':20,'speed_m_s':5,'units_per_meter':70,'source_units_per_meter':1}
        path=self.out/'object-project.json';path.write_text(json.dumps(config,indent=2));manifest=build(path,emit=lambda _:None);route=Route(config)
        sys.path.insert(0,str(nifly_directory()/'io_scene_nifly'))
        from pyn.pynifly import NifFile
        with NifFile(manifest['model']) as nif:
            sequence=nif.rootNode.controller.sequences['FAPObjectLoop'];self.assertTrue(sequence.is_cyclic)
            blocks={b.node_name:b for b in sequence.controlled_blocks};self.assertEqual(len(blocks),10)
            keys=blocks['FAPObjectMotion'].interpolator.data.translations;positions=[key.value for key in keys]
            self.assertEqual(len(keys),route.frames+1);self.assertLess(math.dist(positions[0],positions[-1]),.001)
            for start in route.starts:
                self.assertTrue(all(math.dist(positions[j],positions[start])<.001 for j in range(start,start+route.dwell_frames)))
            door=blocks['door'].interpolator.data.translations
            for i,key in enumerate(door):
                if route.sample(i)['moving']:self.assertAlmostEqual(key.value[1],door[0].value[1],places=3)
            for name in config['wheels']:
                spin=blocks[name].interpolator.data.xrotations
                self.assertEqual(len(spin),len(positions))
                self.assertLess(max(abs(key.value-route.sample(i)['wheel']) for i,key in enumerate(spin)),.001)
                for start in route.starts:
                    self.assertTrue(all(abs(spin[j].value-spin[start].value)<.001 for j in range(start,start+route.dwell_frames)))
        plan=stage(path,game_directory()/'Data/FAPAnimationLab.esp','FAPtraintest','StudioObjectTest',[-65,5000,0])
        self.assertTrue(Path(plan['plugin']).is_file());self.assertFalse(plan['runtime_verified'])
    def test_curve_export_arc_length(self):
        from object_route import Route
        route=Route(json.loads((self.out/'curve/route-path.json').read_text()))
        self.assertAlmostEqual(route.length,math.tau*8,delta=.02)

if __name__=='__main__':unittest.main()
