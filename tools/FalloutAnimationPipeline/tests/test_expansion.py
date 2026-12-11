"""Expansion proofs use temporary games, recorded logs and the installed compiler."""
import copy,json,struct,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from form_ids import FormIDs
from route_monitor import LogFollower,Monitor,parse
import object_project,route_plan,route_ck,train_runtime,installation
import test_train_runtime as fixture_module
from test_train_runtime import ROUTE
from game_test.plugin_records import records
class StableTests(unittest.TestCase):
 def test_ledger_retirement_and_identity(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'ids.json';a=FormIDs(p,'Demo','Parent.esp','Cell',True)
   self.assertEqual(a.allocate('ObjectRef'),0x800);a.allocate('BoardRef');a.finish(['ObjectRef','BoardRef']);a.save()
   b=FormIDs(p,'Demo','Parent.esp','Cell',True);self.assertEqual(b.allocate('ObjectRef'),0x800)
   with self.assertRaisesRegex(ValueError,'allow_retire'):b.finish(['ObjectRef'])
   self.assertTrue(b.finish(['ObjectRef'],True));b.save()
   c=FormIDs(p,'Demo','Parent.esp','Cell',True);self.assertEqual(c.allocate('NewRef'),0x802)
   with self.assertRaisesRegex(ValueError,'another placement'):FormIDs(p,'Other','Parent.esp','Cell',True)
   with self.assertRaisesRegex(ValueError,'light/regular'):FormIDs(p,'Demo','Parent.esp','Cell',False)
 def test_light_exhaustion_and_duplicates(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'ids.json';a=FormIDs(p,'Demo','P.esp','C',True)
   for i in range(2048):a.allocate(str(i))
   with self.assertRaisesRegex(ValueError,'exhausted'):a.allocate('overflow')
   a.data['ids']['duplicate']=0x800;a.save()
   with self.assertRaisesRegex(ValueError,'duplicate'):FormIDs(p,'Demo','P.esp','C',True)
 def test_stage_keeps_ids_when_track_and_station_added(self):
  helper=fixture_module.StagingTests()
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);data,project,out,_=helper.fixture(root);ledger=root/'demo.formids.json'
   def compiler(source,folder):
    p=folder/(source.stem+'.pex');p.write_bytes(b'compiled');return p
   with patch.object(object_project,'GAME',data.parent),patch('production_authoring.compile_script',compiler):
    first=object_project.stage(project,data/'Parent.esp','FAPTestCell','Demo',ledger_path=ledger,light=True)
    before={r.editor_id:r.form_id for r in records(first['plugin']) if r.signature!=b'TES4'}
    m=json.loads((out/'object-manifest.json').read_text());(out/'Track.nif').write_bytes(b'track')
    m.update(track_model=str(out/'Track.nif'),track_sha256=installation.digest(out/'Track.nif'))
    c=json.loads(project.read_text());c['stations_m']=[0,75,150];c['station_names']=['A','B','C'];c.pop('station_dwell_s',None);c.pop('station_doors',None)
    project.write_text(json.dumps(c));m['config_sha256']=installation.digest(project);(out/'object-manifest.json').write_text(json.dumps(m))
    second=object_project.stage(project,data/'Parent.esp','FAPTestCell','Demo',ledger_path=ledger,light=True)
    rr=list(records(second['plugin']));after={r.editor_id:r.form_id for r in rr[1:]}
    self.assertTrue(rr[0].flags&0x200);self.assertTrue(all(after[n]==v for n,v in before.items()))
    ids=[r.form_id&0xffffff for r in rr[1:] if r.form_id>>24==2]
    self.assertTrue(all(0x800<=i<=0xfff for i in ids));self.assertEqual(len(ids),len(set(ids)))
    self.assertEqual(struct.unpack('<fII',dict(rr[0].subs())[b'HEDR'])[2],max(ids)+1)
 def test_placement_flags(self):
  p=route_plan.new_plan();p['placement']['light']='yes'
  self.assertTrue(any(v.get('where')=='placement.light' for v in route_plan.validate(p,operations=False)))
class MonitorTests(unittest.TestCase):
 def test_partial_append_truncate_rotation(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'log';f=LogFollower(p);self.assertEqual(f.poll(),[])
   p.write_bytes(b'one\ntw');self.assertEqual(f.poll(),['one']);self.assertEqual(f.poll(),[])
   with p.open('ab') as s:s.write(b'o\n')
   self.assertEqual(f.poll(),['two']);p.write_bytes(b'new\n');self.assertEqual(f.poll(),['new'])
   p.rename(p.with_suffix('.old'));p.write_bytes(b'replaced\n');self.assertEqual(f.poll(),['replaced'])
 def test_stale_and_invalid_events(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'log';p.write_text('old\n');self.assertEqual(LogFollower(p,time.time()+10).poll(),[])
  self.assertIsNone(parse('FAP_MONITOR|Other|loop|-1|-1|0|0|60','Mine'))
  self.assertIsNone(parse('FAP_MONITOR|Mine|depart|1|1|nan|0|60','Mine'))
 def test_buffered_phase_wrap_park_reset(self):
  m=Monitor('Mine');m.feed('FAP_MONITOR|Mine|loop|-1|-1|10|0|60',100);self.assertEqual(m.phase(105),5)
  e=m.feed('FAP_MONITOR|Mine|depart|0|0|22|10|60',102);self.assertEqual(e['delay_s'],2)
  e=m.feed('FAP_MONITOR|Mine|arrive|1|1|42|30|60',102);self.assertEqual(e['delay_s'],2);self.assertEqual(m.phase(103),31)
  m.feed('FAP_MONITOR|Mine|park|-1|-1|80|0|60',103);self.assertIsNone(m.phase(200))
  m.feed('FAP_MONITOR|Mine|loop|-1|-1|1|0|60',104);self.assertEqual(m.anchor['delay_s'],0)
 def test_game_dispatch_lag_is_separate_from_paused_real_time(self):
  m=Monitor('Mine')
  e=m.feed('FAP_MONITOR|Mine|depart|0|0|300|10|60|0.25',100)
  self.assertEqual(e['dispatch_lag_s'],.25);self.assertEqual(m.phase(101),11.25)
  self.assertIsNone(parse('FAP_MONITOR|Mine|depart|0|0|300|10|60|-1','Mine'))
 def test_marker_metadata_cannot_change_units(self):
  with tempfile.TemporaryDirectory() as d:
   data,_,_,_=fixture_module.StagingTests().fixture(Path(d));p=route_plan.new_plan('Demo');p['placement'].update(source_plugin='Parent.esp',cell='FAPTestCell')
   result=route_ck.export(p,Path(d)/'p.esp',data.parent);meta=Path(result['metadata']);raw=json.loads(meta.read_text());raw['units']=0;meta.write_text(json.dumps(raw))
   with self.assertRaisesRegex(ValueError,'Invalid route-point metadata'):route_ck.read(p,result['plugin'],meta)
 def test_qualified_monitor_compiles_default_has_no_changes(self):
  from production_authoring import compile_script
  from object_route import Route
  runtime=train_runtime.settings(ROUTE,Route(ROUTE));self.assertNotIn('FAP_MONITOR|',train_runtime.controller_source('Test',runtime))
  runtime['monitor']=True;new=train_runtime.controller_source('Test',runtime)
  self.assertIn('FAP_MONITOR|Test|arrive|',new);self.assertIn('FAP_MONITOR|Test|depart|',new)
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'FAPTrain_Test.psc';p.write_text(new);self.assertEqual(compile_script(p,Path(d)).read_bytes()[:4],bytes.fromhex('dec057fa'))
class CKTests(unittest.TestCase):
 def fixture(self,d):
  data,_,_,_=fixture_module.StagingTests().fixture(Path(d));p=route_plan.new_plan('Demo');p['placement'].update(source_plugin='Parent.esp',cell='FAPTestCell',center=[100,200,-50]);return p,data.parent
 def test_roundtrip_and_undo(self):
  from route_planner import PlanEditor
  with tempfile.TemporaryDirectory() as d:
   plan,game=self.fixture(d);p=Path(d)/'points.esp';result=route_ck.export(plan,p,game);raw=p.read_bytes()
   r=next(r for r in records(p) if r.signature==b'REFR');old=dict(r.subs())[b'DATA'];v=list(struct.unpack('<6f',old));v[0]+=70
   self.assertEqual(raw.count(old),1);p.write_bytes(raw.replace(old,struct.pack('<6f',*v)))
   changed=route_ck.read(plan,p,result['metadata']);self.assertAlmostEqual(changed['points'][0][0],plan['points'][0][0]+1)
   self.assertEqual(changed['points'][1:],plan['points'][1:]);self.assertEqual(changed['train'],plan['train'])
   ed=PlanEditor(route_plan);ed.replace(plan);ed.apply_plan(changed);self.assertTrue(ed.undo());self.assertEqual(ed.plan,plan)
 def test_refuse_overwrite_data_stale_geometry(self):
  with tempfile.TemporaryDirectory() as d:
   plan,game=self.fixture(d);p=Path(d)/'points.esp';result=route_ck.export(plan,p,game)
   with self.assertRaisesRegex(ValueError,'existing CK edits'):route_ck.export(plan,p,game)
   with self.assertRaisesRegex(ValueError,'outside Data'):route_ck.export(plan,game/'Data/P.esp',game)
   changed=copy.deepcopy(plan);changed['points'][0][0]+=1
   with self.assertRaisesRegex(ValueError,'changed after export'):route_ck.read(changed,p,result['metadata'])
 def test_refuse_disabled_point(self):
  with tempfile.TemporaryDirectory() as d:
   plan,game=self.fixture(d);p=Path(d)/'points.esp';result=route_ck.export(plan,p,game);raw=p.read_bytes();pos=raw.index(b'REFR');bad=bytearray(raw);struct.pack_into('<I',bad,pos+8,0x800);p.write_bytes(bad)
   with self.assertRaisesRegex(ValueError,'disabled'):route_ck.read(plan,p,result['metadata'])
if __name__=='__main__':unittest.main()
