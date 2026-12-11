import json,struct,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import object_project,installation,route_plan,train_runtime,navmesh
import test_train_runtime as fixtures
from game_test.plugin_records import records
class StagingIntegrationTests(unittest.TestCase):
 def compiler(self,source,folder):
  p=folder/(source.stem+'.pex');p.write_bytes(b'pex');return p
 def test_optin_navmesh_ids_counts_parent_and_grid(self):
  with tempfile.TemporaryDirectory() as d:
   data,project,out,_=fixtures.StagingTests().fixture(Path(d),navmesh=True)
   with patch.object(object_project,'GAME',data.parent),patch('production_authoring.compile_script',self.compiler):result=object_project.stage(project,data/'Parent.esp','FAPTestCell','Nav',light=True)
   rr=list(records(result['plugin']));nm=[r for r in rr if r.signature==b'NAVM'];ni=[r for r in rr if r.signature==b'NAVI']
   self.assertEqual(len(nm),1);self.assertEqual(len(ni),1);self.assertEqual(ni[0].form_id,0xff1)
   self.assertEqual(nm[0].groups[-1][1],9);self.assertTrue(nm[0].editor_id.startswith('NavNavmesh'))
   mesh=navmesh.decode_nvnm(dict(nm[0].subs())[b'NVNM']);navmesh.validate(mesh);self.assertEqual(mesh['parent'],0x1000800)
   count,next_id=struct.unpack('<fII',dict(rr[0].subs())[b'HEDR'])[1:];self.assertEqual(count,len(rr)-1)
   self.assertEqual(next_id,max(r.form_id&0xffffff for r in rr if r.form_id>>24==2)+1)
   self.assertFalse(result['navmesh']['ck_finalized']);self.assertFalse(result['navmesh']['pathfinding_verified'])
 def test_leg_mode_has_only_leg_controller_and_no_board_script_bindings(self):
  with tempfile.TemporaryDirectory() as d:
   data,project,out,_=fixtures.StagingTests().fixture(Path(d),manifest_extra={'leg_sequences':[{'name':'FAPDwell00'}]},leg_sequences=True)
   with patch.object(object_project,'GAME',data.parent),patch('production_authoring.compile_script',self.compiler):result=object_project.stage(project,data/'Parent.esp','FAPTestCell','Legs')
   self.assertEqual([s['name'] for s in result['scripts']],['FAPRailLegs_Legs'])
   rr={r.editor_id:r for r in records(result['plugin'])};props=train_runtime.decode_vmad(dict(rr['LegsObject'].subs())[b'VMAD'])
   self.assertEqual(props,[('FAPRailLegs_Legs',[])])
   for i in range(2):self.assertEqual(train_runtime.decode_vmad(dict(rr[f'LegsBoard{i:02d}'].subs())[b'VMAD']),[])
   self.assertTrue(result['leg_control']);self.assertIn('Toggle hold',result['leg_control']['activate'])
 def test_invalid_navmesh_and_leg_combinations_are_explained(self):
  p=route_plan.new_plan();p['options']['navmesh']={'ground':'yes'}
  self.assertTrue(any(e.get('where')=='options.navmesh' for e in route_plan.validate(p,operations=False)))
  p=route_plan.new_plan();p['options']['leg_sequences']=True;p['train']['trains']=2
  self.assertTrue(any(e.get('where')=='options.leg_sequences' for e in route_plan.validate(p,operations=False)))
if __name__=='__main__':unittest.main()
