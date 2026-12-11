import json,math,shutil,struct,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT)]
import exterior_line as el
from game_test.plugin_records import Record,records,packed,sub,group,zstr
from pipeline import game_directory

class ExteriorTests(unittest.TestCase):
 def test_three_cells_continuous_join_and_reset_hold(self):
  e=el.experiment(5);self.assertEqual(e['cells'],[[0,0],[1,0],[2,0]])
  join=(e['join_x_units']-e['start_units'][0])/e['speed_units_s']
  a=el.pose(join-1e-6,5);b=el.pose(join+1e-6,5)
  self.assertEqual((a['segment'],b['segment']),(0,1));self.assertLess(abs(b['x']-a['x']),.001)
  self.assertFalse(el.pose(e['duration_s']+1)['moving']);self.assertEqual(el.pose(e['cycle_s'])['x'],e['start_units'][0])
  self.assertEqual(el.handoff_error(5,.1)['gap_units'],35)
  for speed in (0,-1,math.inf,True):
   with self.assertRaises(ValueError):el.experiment(speed)
 def test_height_conformance_and_cut_fill(self):
  points=[[0,0,0],[1,2,5],[3,4,-4]];sample=lambda x,y:x+y
  self.assertEqual(el.conform(points,sample,.5),[[0.,0.,.5],[1.,2.,3.5],[3.,4.,7.5]])
  self.assertEqual([r['work'] for r in el.terrain_profile(points,sample)],['at_grade','support_or_embankment','cutting'])
  self.assertEqual(points[1],[1,2,5])
  with self.assertRaises(ValueError):el.conform(points,lambda x,y:math.nan)
 def test_analyze_handoff_residual_does_not_assert_rendering(self):
  with tempfile.TemporaryDirectory() as d:
   e=el.experiment();join=(e['join_x_units']-512)/350;p=Path(d)/'log'
   p.write_text(f'FAP_EXTERIOR|Demo|0|100|{join-.1}|6110|2048|128|6109|true\nFAP_EXTERIOR|Demo|1|100.2|{join+.1}|6181|2048|128|6179|true\nFAP_EXTERIOR|Demo|1|100.3|{join+.2}|6215|2048|128|6214|true\n')
   report=el.analyze(p,'Demo');self.assertEqual(report['segments_observed'],[0,1]);self.assertEqual(report['join_residual_difference_units'],1)
   self.assertTrue(report['reference_motion_measured']);self.assertFalse(report['rendered_nif_streaming_verified'])
 @unittest.skipUnless((game_directory()/'Papyrus Compiler/PapyrusCompiler.exe').exists(),'Compiler unavailable')
 def test_staged_world_cells_persistent_refs_and_compiler(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);data=root/'game/Data';data.mkdir(parents=True)
   header=Record(b'TES4',0,1,sub('HEDR',struct.pack('<fII',1,2,0x800)))
   world=Record(b'WRLD',0x3c,0,sub('EDID',zstr('Commonwealth')));ltex=Record(b'LTEX',0x21336,0,sub('EDID',zstr('Dirt')))
   (data/'Fallout4.esm').write_bytes(packed(header)+group(b'WRLD',0,packed(world))+group(b'LTEX',0,packed(ltex)))
   model=root/'Car.nif';shutil.copy2(ROOT.parent/'FAPTrainDemo/assets/TrainCar.nif',model)
   report=el.stage(model,root/'staged','FAPExteriorTest',game=data.parent);rr=list(records(report['plugin']))
   cells=[r for r in rr if r.signature==b'CELL'];self.assertEqual(len(cells),4);self.assertEqual(sum(bool(c.flags&0x400) for c in cells),1)
   coords={struct.unpack('<ii',dict(r.subs())[b'XCLC'][:8]) for r in cells if not r.flags&0x400};self.assertEqual(coords,{(0,0),(1,0),(2,0)})
   refs=[r for r in rr if r.signature==b'REFR'];self.assertEqual(len(refs),2);self.assertTrue(all(r.flags&0x400 and r.groups[-1][1]==8 for r in refs))
   self.assertEqual(report['model_obnd_units'],[-72,-422,9,94,422,229]);self.assertEqual(report['model_height_units'],-9)
   self.assertTrue(all(struct.unpack('<6f',dict(r.subs())[b'DATA'])[2]==-9 for r in refs))
   self.assertIn('SetPosition(plannedX, 2048.0, -9.000000)',Path(report['script']).read_text(encoding='utf-8'))
   self.assertTrue(Path(report['package']).exists());self.assertEqual(Path(report['script']).with_suffix('.psc').read_text().splitlines()[0],'Scriptname FAPExterior_FAPExteriorTest extends ObjectReference')
   self.assertTrue((root/'staged/Data/Scripts/FAPExterior_FAPExteriorTest.pex').read_bytes().startswith(bytes.fromhex('dec057fa')))
   self.assertFalse((data/'FAPExteriorTest.esp').exists());self.assertFalse(report['gameplay_verified'])
   self.assertTrue(Path(report['terrain_stage']).is_relative_to(root/'staged'))
   with self.assertRaises(ValueError):el.stage(model,data/'not-allowed',game=data.parent)
if __name__=='__main__':unittest.main()
