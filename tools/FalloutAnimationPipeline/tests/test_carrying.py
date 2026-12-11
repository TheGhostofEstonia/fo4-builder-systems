"""Carrying comparisons use synthetic measurements only; staging/compilation are real."""
import copy,json,math,struct,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import carrying,passenger_probe
import test_train_runtime as fixture
from object_route import Route
from game_test.plugin_records import records
from production_authoring import compile_script

class CarryingTests(unittest.TestCase):
    def config(self,root):return carrying.rig_config(root/'source.blend',root/'output')
    def test_samples_are_bounded_and_ends_close(self):
        with tempfile.TemporaryDirectory() as d:
            ss=carrying.samples(self.config(Path(d)))
            self.assertLessEqual(len(ss),128);self.assertEqual(ss[0]['distance'],ss[-1]['distance'])
            self.assertGreater(max(p['distance'] for p in ss),29.9)
            self.assertTrue(any(p['velocity']>1 for p in ss));self.assertTrue(any(p['velocity']<-1 for p in ss))
    def test_generated_comparison_script_compiles(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);name,text=carrying.script_source('Compile',self.config(root));source=root/(name+'.psc');source.write_text(text,encoding='utf-8')
            self.assertEqual(compile_script(source,root).read_bytes()[:4],bytes.fromhex('dec057fa'))
            # An unsupported starting pose must exit before starting any motion or measurement.
            begin=text.split('Function BeginStudy()',1)[1].split('Function StopStudy()',1)[0]
            guard=begin.index('If riderZ < minimumStandZ')
            end=begin.index('EndIf',guard)
            self.assertIn('FAP_CARRY_UNSUPPORTED',begin[guard:end])
            self.assertIn('StopStudy()\n        Return',begin[guard:end])
            self.assertNotIn('SetPosition(',text)
            self.assertNotIn('SetMotionType(',text)
            self.assertLess(end,begin.index('PlayGamebryoAnimation("FAPObjectLoop"'))
            self.assertLess(end,begin.index('RecordSample()'))
            self.assertIn('Float minimumStandZ = expectedStandZ - 10.0',begin)
            self.assertIn('Float expectedStandZ = OriginZ + StandHeight',begin)
            self.assertNotIn('.MoveTo(',text)
            self.assertIn('refusing to snap an occupied platform',text)
            self.assertIn('Float Property StandHeight = 20.0 Auto Const',text)
            with self.assertRaises(ValueError):carrying.script_source('../invalid',self.config(root))
    def log(self,root,stationary=False,seconds=35,fall=False):
        c=self.config(root);p=root/'project.json';p.write_text(json.dumps(c));r=Route(c);lines=[]
        for i in range(int(seconds*2)+1):
            t=i*.5;state=r.sample((t*r.fps)%r.frames);x,y,z=[v*70 for v in state['point']]
            rider=(x+10,5 if stationary else y+5,z+20-(100 if fall and i>10 else 0))
            lines.append('FAP_CARRY|Test|reference|'+ '|'.join(str(v) for v in [t,t,*rider,x,y,z,0]))
        log=root/'log.txt';log.write_text('\n'.join(lines));return log,p
    def test_perfect_moving_reference_drift_and_attestation(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);log,p=self.log(root);report=passenger_probe.analyze_ride(log,p,'Test',no_movement_input=True)
            self.assertEqual(report['maximum_relative_drift_units'],0);self.assertTrue(report['candidate_consistent_motion'])
            self.assertEqual(report['phase_maximum_drift_units']['reversing'],0)
            self.assertTrue(report['no_movement_input_attested']);self.assertFalse(report['collision_verified'])
    def test_stationary_fall_and_short_run_do_not_pass(self):
        for args in ({'stationary':True},{'fall':True},{'seconds':10}):
            with tempfile.TemporaryDirectory() as d:
                log,p=self.log(Path(d),**args);report=passenger_probe.analyze_ride(log,p,'Test')
                self.assertFalse(report['candidate_consistent_motion'])
    def test_stage_is_readable_and_does_not_touch_game_data(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);config=self.config(root);data,project,out,_=fixture.StagingTests().fixture(root,**config)
            before={str(p):p.read_bytes() for p in data.rglob('*') if p.is_file()}
            result=carrying.stage(project,data/'Parent.esp','FAPTestCell','Unit',(100,200,0),data.parent)
            rr=list(records(result['plugin']));refs=[r for r in rr if r.signature==b'REFR'];self.assertEqual(len(refs),3)
            self.assertTrue(all(r.flags&0x400 for r in refs if r.editor_id.endswith('Ref')))
            self.assertEqual({str(p):p.read_bytes() for p in data.rglob('*') if p.is_file()},before)
            self.assertFalse(result['runtime_verified']);self.assertTrue(Path(result['package']).is_file())
            with self.assertRaisesRegex(ValueError,'Preserve'):carrying.stage(project,data/'Parent.esp','FAPTestCell','Unit',(100,200,0),data.parent)
    def test_autostart_is_assigned_to_one_case_only(self):
        from train_runtime import decode_vmad
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);config=self.config(root);data,project,out,_=fixture.StagingTests().fixture(root,**config)
            result=carrying.stage(project,data/'Parent.esp','FAPTestCell','Auto',(0,0,0),data.parent,auto_case='reference')
            flags={r.editor_id:dict((name,value) for name,kind,value in decode_vmad(dict(r.subs())[b'VMAD'])[0][1])['AutoStart']
                for r in records(result['plugin']) if r.signature==b'ACTI'}
            self.assertEqual(flags,{'AutoBakedBase':False,'AutoReferenceBase':True})
            self.assertEqual(result['auto_case'],'reference')
            self.assertIn('never teleports',result['instructions'][1])
    def test_custom_reference_requires_measured_height_and_binds_all_placements(self):
        from train_runtime import decode_vmad
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);data,project,out,_=fixture.StagingTests().fixture(root,**self.config(root))
            model=ROOT.parent/'FAPTrainDemo/assets/TrainCar.nif';height=82.313720703125
            for invalid in (None,float('nan'),True):
                with self.assertRaisesRegex(ValueError,'measured reference stand height'):
                    carrying.stage(project,data/'Parent.esp','FAPTestCell','Height',(100,200,10),data.parent,
                        auto_case='reference',startup_quest=True,reference_model=model,reference_stand_height=invalid)
                self.assertFalse((out/'carry-package-Height').exists())
            result=carrying.stage(project,data/'Parent.esp','FAPTestCell','Height',(100,200,10),data.parent,
                auto_case='reference',startup_quest=True,reference_model=model,reference_stand_height=height)
            self.assertEqual(result['cases'][0]['stand'],[100,200,30])
            self.assertFalse(result['cases'][0]['enabled']);self.assertTrue(result['cases'][1]['enabled'])
            baked=next(r for r in records(result['plugin']) if r.editor_id=='HeightBakedRef')
            self.assertTrue(baked.flags&0x800)
            self.assertEqual(result['cases'][1]['stand'],[940,200,10+height])
            props={r.editor_id:dict((n,v) for n,k,v in decode_vmad(dict(r.subs())[b'VMAD'])[0][1])
                for r in records(result['plugin']) if r.signature in (b'ACTI',b'QUST')}
            self.assertEqual(props['HeightBakedBase']['StandHeight'],20)
            self.assertAlmostEqual(props['HeightReferenceBase']['StandHeight'],height,places=4)
            self.assertAlmostEqual(props['HeightStartup']['OffsetZ'],height,places=4)
            self.assertEqual(result['cases'][1]['spawn'],[940,200,10+height])
            self.assertEqual(result['cases'][0]['spawn'],[100,200,30+carrying.ENTRY_CLEARANCE_UNITS])
            self.assertEqual(props['HeightStartup']['Target'],int(result['cases'][1]['ref_form_id'],16))
            pex=out/'carry-package-Height/Data/Scripts/FAPCarry_Height.pex'
            self.assertEqual(pex.read_bytes()[:4],bytes.fromhex('dec057fa'))
    def test_real_papyrus_mode_case_and_initial_below_floor(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);log,project=self.log(root);log.write_text(log.read_text().replace('|reference|','|Reference|'))
            self.assertTrue(passenger_probe.analyze_ride(log,project,'Test')['candidate_consistent_motion'])
            lines=log.read_text().splitlines();changed=[]
            for line in lines:
                f=line.split('|');f[7]='-100';changed.append('|'.join(f))
            log.write_text('\n'.join(changed))
            report=passenger_probe.analyze_ride(log,project,'Test')
            self.assertFalse(report['candidate_consistent_motion']);self.assertTrue(report['initial_below_platform_origin'])
    def test_study_analysis_carries_packaged_model_identity(self):
        import installation
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);data,project,out,_=fixture.StagingTests().fixture(root,**self.config(root))
            study=carrying.stage(project,data/'Parent.esp','FAPTestCell','Study',(0,0,0),data.parent)
            samples=root/'samples';samples.mkdir();log,_=self.log(samples);log.write_text(log.read_text().replace('|Test|','|StudyReference|'))
            report=carrying.analyze_study(log,study['report'],'StudyReference',True)
            self.assertEqual(report['platform_model_sha256'],installation.digest(out/'AnimatedObject.nif'))
            self.assertFalse(report['installed_model_matches'])
    def test_malformed_sample_is_not_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);log,p=self.log(root);s=log.read_text();log.write_text(s.replace('|0.0|0.0|','|nan|0.0|',1))
            with self.assertRaises(ValueError):passenger_probe.analyze_ride(log,p,'Test')

if __name__=='__main__':unittest.main()
