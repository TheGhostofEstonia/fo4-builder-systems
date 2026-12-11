"""Locomotion generator: controller logic, clip checks, derived thresholds, event transfer and extra roles."""
from pathlib import Path
import json,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import production_authoring as authoring
from production_authoring import build as author
VANILLA=ROOT/'test-output/production/locomotion-vanilla/clips'
HANDWAVE=str(ROOT/'exports/HandWave.hkx')

def clip(speed=0.0,yaw=0.0,travel=None,feet=2,duration=1.0):
    return {'speed_units_s':speed,'travel_units':speed*duration if travel is None else travel,'yaw_degrees':yaw,'duration_s':duration,'footsteps':feet}

def five(**override):
    measured={'Idle':clip(feet=0),'Walk':clip(100),'Run':clip(400),'TurnLeft':clip(yaw=45,feet=0),'TurnRight':clip(yaw=-45,feet=0)};measured.update(override);return measured

class ControllerTests(unittest.TestCase):
    def test_generated_controller_has_smoothing_hysteresis_hold_and_compiles(self):
        gates={'Walk':{'value':37.0},'Jog':{'value':150.0},'Run':{'value':232.7},'Sprint':{'value':400.0}}
        durations={'TurnLeft':2.0,'TurnRight':2.0,'StartWalk':1.1,'StopWalk':0.9}
        text=authoring.controller('FAPLocoTestMotion',.15,gates,25,5,.3,.25,durations)
        self.assertIn('Math.Pow(2.718282, -dt / 0.3000)',text)
        self.assertIn('smoothSpeed += (speed - smoothSpeed) * alpha',text);self.assertIn('smoothYaw += (angle / dt - smoothYaw) * alpha',text)
        for i,(gate,leave) in enumerate([('37.0000','32.0000'),('150.0000','145.0000'),('232.7000','227.7000'),('400.0000','395.0000')],1):
            self.assertIn(f'If smoothSpeed >= {gate} || (currentLevel >= {i} && smoothSpeed >= {leave})',text)
        self.assertIn('stateTime < 0.2500',text);self.assertIn('ElseIf smoothYaw > 25.0000',text)
        self.assertIn('ElseIf nextState == "Walk" && currentLevel == 0\n        nextState = "StartWalk"',text)
        self.assertIn('ElseIf nextState == "Idle" && settled == "Walk"\n        nextState = "StopWalk"',text)
        self.assertIn('If stateName == "TurnLeft"\n        Return "Idle"',text);self.assertIn('ElseIf stateName == "StartWalk"\n        Return "Walk"',text)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'FAPLocoTestMotion.psc';path.write_text(text)
            self.assertTrue(authoring.compile_script(path,Path(tmp)).is_file())
    def test_zero_smoothing_disables_filter(self):
        text=authoring.controller('X',.15,{'Walk':{'value':15.0},'Run':{'value':250.0}},25,5,0,0,{'TurnLeft':1.0,'TurnRight':1.0})
        self.assertIn('Float alpha = 1.0\n',text);self.assertNotIn('StartWalk',text)

class ThresholdTests(unittest.TestCase):
    def test_derived_from_clip_speeds(self):
        gates,warnings=authoring.derive_thresholds({},five(Walk=clip(92.4),Run=clip(373)))
        self.assertEqual(gates['Walk']['value'],37.0);self.assertEqual(gates['Run']['value'],232.7);self.assertEqual(warnings,[])
        self.assertTrue(gates['Run']['source'].startswith('derived'))
    def test_explicit_values_win_and_defaults_fill_in(self):
        gates,_=authoring.derive_thresholds({'run_threshold':300},five(Walk=clip(0),Run=clip(373)))
        self.assertEqual((gates['Walk']['value'],gates['Walk']['source']),(15.0,'default'));self.assertEqual((gates['Run']['value'],gates['Run']['source']),(300.0,'project'))
        gates,_=authoring.derive_thresholds({},five(Walk=clip(0),Run=clip(0)))
        self.assertEqual([g['value'] for g in gates.values()],[15.0,250.0])
    def test_tiers_use_adjacent_midpoints(self):
        gates,_=authoring.derive_thresholds({},five(Walk=clip(100),Jog=clip(200),Run=clip(400),Sprint=clip(600)))
        self.assertEqual(list(gates),['Walk','Jog','Run','Sprint']);self.assertEqual([g['value'] for g in gates.values()],[40.0,150.0,300.0,500.0])
    def test_out_of_order_gates(self):
        with self.assertRaises(ValueError):authoring.derive_thresholds({'walk_threshold':100,'run_threshold':50},five())
        gates,warnings=authoring.derive_thresholds({'walk_threshold':300},five(),hysteresis=5)
        self.assertEqual(gates['Run']['value'],310.0);self.assertTrue(warnings)

class WarningTests(unittest.TestCase):
    def test_clean_clips_have_no_warnings(self):
        self.assertEqual(authoring.clip_warnings(five()),[])
    def test_problems_are_reported(self):
        warnings=' | '.join(authoring.clip_warnings(five(Idle=clip(travel=20,feet=0),Walk=clip(0),Run=clip(400,feet=0),TurnLeft=clip(yaw=-45,feet=0),TurnRight=clip(yaw=-3,feet=0))))
        for text in ('Idle moves','Walk has no forward root motion','Run has no Foot','TurnLeft turns the wrong way','TurnRight barely turns'):self.assertIn(text,warnings)
        self.assertIn('Run (90 units/s) is not faster than Walk',' '.join(authoring.clip_warnings(five(Run=clip(90)))))
    def test_vanilla_clips_measure_cleanly(self):
        files={'Idle':'posea_idle1.hkx','Walk':'walkforward.hkx','Run':'runforward.hkx','TurnLeft':'turninplaceleft45.hkx','TurnRight':'turninplaceright45.hkx'}
        if not all((VANILLA/f).is_file() for f in files.values()):self.skipTest('Build examples/production-locomotion-vanilla.json to extract vanilla clips')
        measured={role:authoring.measure(VANILLA/f) for role,f in files.items()}
        self.assertGreater(measured['TurnLeft']['yaw_degrees'],40);self.assertLess(measured['TurnRight']['yaw_degrees'],-40)
        self.assertGreater(measured['Run']['speed_units_s'],measured['Walk']['speed_units_s']);self.assertEqual(authoring.clip_warnings(measured),[])
        gates,_=authoring.derive_thresholds({},measured);self.assertTrue(all(g['source'].startswith('derived') for g in gates.values()))

class EventTests(unittest.TestCase):
    def test_track_zero_events_scale_to_new_duration(self):
        events=[{'time':.5,'text':'FootLeft','track':0},{'time':.25,'text':'Other','track':1},{'time':1.0,'text':'FootRight','track':0}]
        self.assertEqual(authoring.clip_events(events,1.0,2.0),[{'time':1.0,'text':'FootLeft'},{'time':2.0,'text':'FootRight'}])
        self.assertEqual(authoring.clip_events(events,1.0,1.0)[0],{'time':.5,'text':'FootLeft'})

class RoleTests(unittest.TestCase):
    def project(self,tmp,clips,**extra):
        path=Path(tmp)/'loco.json';path.write_text(json.dumps({'kind':'locomotion','id':'FAPLocoRoles','output':str(Path(tmp)/'out'),'clips':clips,**extra}));return path
    def test_extra_roles_build_states_and_branches(self):
        roles=['Idle','Walk','Run','TurnLeft','TurnRight','Jog','Sprint','StartWalk','StopWalk']
        with tempfile.TemporaryDirectory() as tmp:
            result=author(self.project(tmp,{r:HANDWAVE for r in roles}))['result']
            states={s['name']:s for s in json.loads(Path(result['behavior_project']).read_text())['states']}
            self.assertEqual(set(states),set(roles))
            self.assertEqual({n:s.get('return_to') for n,s in states.items() if not s['loop']},{'TurnLeft':'Idle','TurnRight':'Idle','StartWalk':'Walk','StopWalk':'Idle'})
            self.assertTrue(all(states[r]['loop'] for r in ('Idle','Walk','Jog','Run','Sprint')))
            text=Path(result['script']).read_text()
            self.assertIn('nextState = "StartWalk"',text);self.assertIn('nextState = "StopWalk"',text);self.assertIn('nextState = "Sprint"',text)
            self.assertEqual(list(result['thresholds']),['Walk','Jog','Run','Sprint']);self.assertTrue(result['warnings'])
            report=json.loads(Path(result['report']).read_text());self.assertEqual(report['thresholds']['Walk']['source'],'default')
            self.assertTrue(Path(result['compiled']).is_file())
    def test_unknown_and_missing_roles_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'out';out.mkdir()
            base={r:HANDWAVE for r in ('Idle','Walk','Run','TurnLeft','TurnRight')}
            with self.assertRaisesRegex(ValueError,'Unknown locomotion role'):authoring.locomotion({'id':'X','clips':{**base,'Crawl':HANDWAVE}},Path(tmp),out)
            with self.assertRaisesRegex(ValueError,'needs Idle'):authoring.locomotion({'id':'X','clips':{'Idle':HANDWAVE}},Path(tmp),out)
            with self.assertRaisesRegex(ValueError,'extra_roles may list only'):authoring.locomotion({'id':'X','vanilla_clips':True,'extra_roles':['Crawl']},Path(tmp),out)
            with self.assertRaisesRegex(ValueError,'extra_roles applies'):authoring.locomotion({'id':'X','clips':base,'extra_roles':['Jog']},Path(tmp),out)

if __name__=='__main__':unittest.main()
