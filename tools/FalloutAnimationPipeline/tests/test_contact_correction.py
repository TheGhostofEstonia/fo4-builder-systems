"""Contact planning and real Blender FK/bake/readback checks."""
import json
import math
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from contact_correction import settings,detect_ranges,plan,blend_weight
from retarget_fbx import calibrate_proportions


class PlannerTests(unittest.TestCase):
    def test_batch_rebuilds_when_correction_settings_change(self):
        import tempfile
        import pipeline
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'in';source.mkdir();(source/'clip.fbx').write_bytes(b'fbx')
            config=root/'correction.json';config.write_text(json.dumps({'auto_feet':True}))
            def convert(src,target,*args,**kwargs):
                target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b'hkx')
                receipt={'status':'validated','source_sha256':pipeline.digest(src),'output_sha256':pipeline.digest(target),
                         'annotation_inputs':pipeline.annotation_signature(src),'correction_inputs':pipeline.correction_signature(config),
                         'motion_mode':'in_place','animation':{'duration':1}}
                target.with_suffix('.hkx.receipt.json').write_text(json.dumps(receipt));return receipt
            with patch.object(pipeline,'convert',side_effect=convert) as converter:
                first=pipeline.batch(source,root/'out','human_third',overwrite=True,emit=lambda _:None,corrections=config)
                second=pipeline.batch(source,root/'out','human_third',overwrite=True,emit=lambda _:None,corrections=config)
                config.write_text(json.dumps({'auto_feet':True,'max_correction_units':3}))
                third=pipeline.batch(source,root/'out','human_third',overwrite=True,emit=lambda _:None,corrections=config)
                self.assertEqual(converter.call_count,2)
                self.assertEqual([r['counts']['converted'] for r in (first,second,third)],[1,0,1])

    def test_detect_plant_excludes_airborne_and_fast_motion(self):
        points=[(i*.01,0,0) for i in range(12)]+[(.2,0,3),(.3,0,5),(.4,0,3)]+[(10+i,0,0) for i in range(12)]
        ranges=detect_ranges(points,30,settings({'auto_feet':True}))
        self.assertEqual(ranges,[(0,10)])
    def test_short_contacts_and_excessive_correction_fail(self):
        points={'LLeg_Foot':[(i,0,0) for i in range(20)]}
        for end,message in ((3,'too short'),(19,'above max')):
            with self.assertRaisesRegex(ValueError,message):
                plan(points,30,1,settings({'contacts':[{'bone':'LLeg_Foot','start':1,'end':end}]}))
    def test_weights_ease_in_out_and_preserve_boundaries(self):
        values=[blend_weight(i,0,20,3) for i in range(21)]
        self.assertEqual(values[0],0);self.assertEqual(values[-1],0)
        self.assertEqual(values[3:18],[1]*15);self.assertEqual(values,list(reversed(values)))
    def test_invalid_settings_fail(self):
        for config in ({'max_correction_units':float('nan')},{'auto_feet':'yes'},{'rotation_offsets_degrees':{'Hand':[0,1]}},{'blend_frames':1.2}):
            with self.assertRaises(ValueError):settings(config)
    def test_calibration_uses_robust_segment_median(self):
        target={};source={};mapping={}
        for side,x in (('L',-1),('R',1)):
            for suffix,z in (('Leg_Thigh',10),('Leg_Calf',5),('Leg_Foot',0),('Arm_UpperArm',15),('Arm_ForeArm1',12),('Arm_Hand',9)):
                name=side+suffix;source[name]=(x,0,z);target[name]=(x*2,0,z*2);mapping[name]=name
        target['LArm_Hand']=(-2,0,10)  # One outlier must not distort overall scale.
        report=calibrate_proportions(source,target,mapping)
        self.assertEqual(report['suggested_translation_scale'],2)
        self.assertTrue(report['review'])


class BlenderTests(unittest.TestCase):
    def test_havok_conversion_with_optional_correction_keeps_native_path_and_timing(self):
        from pipeline import convert
        from validate_hkx import load_reader
        out=ROOT/'test-output/contact-wave';out.mkdir(parents=True,exist_ok=True)
        config=out/'settings.json';config.write_text(json.dumps({'auto_feet':True,'rotation_offsets_degrees':{'RArm_Hand':[0,0,15]}}))
        before=convert(ROOT/'examples/HandWave.fbx',out/'before.hkx',overwrite=True,retarget=True,emit=lambda _:None)
        after=convert(ROOT/'examples/HandWave.fbx',out/'after.hkx',overwrite=True,retarget=True,corrections=config,emit=lambda _:None)
        self.assertEqual(after['retarget_report']['strategy'],'native_absolute')
        correction=after['contact_correction'];self.assertTrue(correction['valid']);self.assertEqual(len(correction['contacts']),2)
        reader=load_reader();a=reader.load_fo4_animation(out/'before.hkx');b=reader.load_fo4_animation(out/'after.hkx')
        self.assertEqual(a.num_frames,b.num_frames);self.assertAlmostEqual(a.duration,b.duration,places=4)
        index=a.bone_names.index('RArm_Hand');q1=a.tracks[index].rotations[0];q2=b.tracks[index].rotations[0]
        dot=min(1,abs(sum(x*y for x,y in zip(q1,q2))))
        self.assertAlmostEqual(math.degrees(2*math.acos(dot)),15,delta=.3)
        for x,y in zip(a.tracks[0].translations,b.tracks[0].translations):self.assertLess(math.dist(x,y),.01)
        from quality import compare
        comparison=compare(out/'before.hkx',out/'after.hkx',loop=True)
        self.assertLess(comparison['maximum_joint_change_units']['Root'],.01)
        self.assertAlmostEqual(comparison['maximum_local_rotation_change_degrees']['RArm_Hand'],15,delta=.3)
        (out/'comparison.json').write_text(json.dumps(comparison,indent=2))

    def test_real_fk_correction_export_and_independent_reimport(self):
        from pipeline import load_config
        out=ROOT/'test-output/contact-correction';out.mkdir(parents=True,exist_ok=True)
        result=subprocess.run([load_config()['blender'],'--background','--factory-startup','--python-exit-code','1',
            '--python',str(ROOT/'tests/contact_fixture.py'),'--',str(out)],capture_output=True,text=True,timeout=120)
        (out/'blender.log').write_text(result.stdout+'\n'+result.stderr)
        self.assertEqual(result.returncode,0,(result.stdout+result.stderr)[-5000:])
        report=json.loads((out/'readback.json').read_text())
        self.assertLess(report['after_maximum_drift_units'],.02)
        self.assertGreater(report['before_maximum_drift_units'],.5)
        self.assertLess(report['root_error_units'],.001)
        self.assertLess(report['maximum_segment_length_change'],.001)
        self.assertGreater(report['wrist_adjustment_degrees'],14.9)


if __name__=='__main__':unittest.main()
