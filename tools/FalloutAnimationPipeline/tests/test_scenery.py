import json,math,struct,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import train_scenery as s,object_project,installation
import test_train_runtime as fixtures
from game_test.plugin_records import Record,packed,group,sub,zstr,records
PLATFORM={'station':0,'side':'left','center_units':[0,0,0],'top_units':70,'length_m':20,'yaw_rad':0}
class SceneryTests(unittest.TestCase):
 def test_optin_settings_and_measured_catalogue(self):
  self.assertEqual(s.layout({},{}),[]);self.assertTrue(s.catalogue()['shelter']['collision_block_names'])
  for raw in ('yes',{'unknown':True},{'benches':1},{'lamp_spacing_m':0}):
   with self.assertRaises(ValueError):s.settings(raw)
 def test_rotated_layout_bounded_and_deterministic(self):
  config={'scenery':True};manifest={'platforms':[PLATFORM]};a=s.layout(config,manifest)
  self.assertEqual(a,s.layout(config,manifest));self.assertEqual({p['role'] for p in a},{'shelter','bench','lamp','sign'})
  p={**PLATFORM,'yaw_rad':math.pi/2};other=s.layout(config,{'platforms':[p]})
  for q,v in zip(a,other):
   self.assertAlmostEqual(v['position'][0],-q['position'][1]);self.assertAlmostEqual(v['position'][1],q['position'][0])
   self.assertGreaterEqual(v['position'][2],70)
  with self.assertRaisesRegex(ValueError,'platforms'):s.layout(config,{})
 def test_real_stage_adds_only_temporary_vanilla_refs(self):
  with tempfile.TemporaryDirectory() as d:
   data,project,out,platform=fixtures.StagingTests().fixture(Path(d),scenery=True)
   pieces=s.catalogue();stats=[]
   for p in pieces.values():
    stats.append(packed(Record(b'STAT',p['form_id'],0,sub('EDID',zstr(p['editor_id']))+sub('OBND',struct.pack('<6h',*p['bounds_units']))+sub('MODL',zstr(p['model'])))))
   with (data/'Fallout4.esm').open('ab') as f:f.write(group(b'STAT',0,b''.join(stats)))
   def compiler(source,folder):
    p=folder/(source.stem+'.pex');p.write_bytes(b'pex');return p
   with patch.object(object_project,'GAME',data.parent),patch('production_authoring.compile_script',compiler):
    plan=object_project.stage(project,data/'Parent.esp','FAPTestCell','Demo')
   refs=[r for r in records(plan['plugin']) if r.editor_id.startswith('DemoScenery_')]
   self.assertEqual(len(refs),plan['scenery']['references']);self.assertTrue(refs)
   for r in refs:
    self.assertEqual(r.signature,b'REFR');self.assertFalse(r.flags&0x400);self.assertEqual(r.groups[-1][1],9)
    self.assertIn(struct.unpack('<I',dict(r.subs())[b'NAME'])[0],{p['form_id'] for p in pieces.values()})
if __name__=='__main__':unittest.main()
