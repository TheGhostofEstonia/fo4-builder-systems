import copy,json,math,struct,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
import navmesh as nm
from game_test.plugin_records import records,Record,sub,packed,group,zstr
import test_route_plan as fixture
GAME=ROOT.parents[1]

class GeometryTests(unittest.TestCase):
 def test_settings_validate_without_manifest(self):
  self.assertIsNone(nm.settings(False));self.assertIsNone(nm.settings(None));self.assertEqual(nm.settings(True),nm.settings({}))
  self.assertTrue(nm.settings({'ground':True})['ground'])
  for raw in ('yes',{'other':True},{'ground':1},{'grid_m':0},{'inset_m':-1},{'clearance_units':math.nan},{'track_half_width_m':True},{'platforms':False,'ground':False}):
   with self.assertRaises(ValueError):nm.settings(raw)

 def test_rectangle_neighbours_grid_roundtrip(self):
  mesh=nm.rectangle([100,200,3],140,700,math.pi/3,0x1000800)
  self.assertEqual(nm.validate(mesh),{'vertices':4,'triangles':2,'grid_cells':1})
  self.assertEqual(mesh['triangles'][0]['neighbours'],[-1,-1,1]);self.assertEqual(mesh['triangles'][1]['neighbours'],[0,-1,-1])
  raw=nm.encode_nvnm(mesh);decoded=nm.decode_nvnm(raw);self.assertEqual(raw,nm.encode_nvnm(decoded));self.assertEqual(decoded['parent'],0x1000800)
  self.assertEqual(nm.validate(decoded)['triangles'],2)
 def test_geometry_failures(self):
  for vertices,triangles in (([[0,0,0],[1,0,0],[2,0,0]],[(0,1,2)]),([[0,0,0],[1,0,0],[0,1,0]],[(0,2,1)]),([[0,0,0],[1,0,0],[0,math.nan,0]],[(0,1,2)])):
   with self.assertRaises(ValueError):nm.make_mesh(vertices,triangles,1)
  mesh=nm.rectangle([0,0,0],100,100,0,1);mesh['triangles'][1]['neighbours'][0]=-1
  with self.assertRaisesRegex(ValueError,'symmetric'):nm.validate(mesh)
  mesh=nm.rectangle([0,0,0],100,100,0,1);mesh['grid']['cells']=[[]]
  with self.assertRaisesRegex(ValueError,'misses'):nm.validate(mesh)
 def test_truncated_counts_and_version_rejected(self):
  raw=nm.encode_nvnm(nm.rectangle([0,0,0],100,100,0,1))
  for bad in (raw[:-1],struct.pack('<I',14)+raw[4:],raw[:16]+struct.pack('<I',0xffffffff)+raw[20:]):
   with self.assertRaises(ValueError):nm.decode_nvnm(bad)
 def test_ground_track_strip_split_into_safe_islands(self):
  meshes=nm.ground_meshes([-500,-500,500,500],0,1,[(-500,0),(500,0)],70,100)
  self.assertEqual(len(meshes),2)
  for mesh in meshes:
   nm.validate(mesh)
   for t in mesh['triangles']:
    yy=[mesh['vertices'][i][1] for i in t['vertices']]
    self.assertTrue(max(yy)<-70 or min(yy)>70)
  with self.assertRaisesRegex(ValueError,'16000'):nm.ground_meshes([0,0,100000,100000],0,1,step=1)
 def test_surface_hook_keeps_center_and_inset(self):
  config={'navmesh':True,'units_per_meter':70};manifest={'platforms':[{'station':0,'center_units':[0,0,0],'top_units':70,'yaw_rad':0,'length_m':20,'side':'left'}]}
  self.assertEqual(nm.surfaces({},manifest,1),[])
  meshes=nm.surfaces(config,manifest,1,[100,200,300]);self.assertEqual(len(meshes),1)
  self.assertEqual({v[2] for v in meshes[0]['vertices']},{370});self.assertEqual(max(v[0] for v in meshes[0]['vertices']),187.5)
  with self.assertRaisesRegex(ValueError,'ground floor'):nm.surfaces({'navmesh':{'ground':True},'units_per_meter':70},manifest,1)
 def test_navi_island_and_template_bytes_preserved(self):
  mesh=nm.rectangle([0,0,0],100,100,0,0x1000800);old=nm.encode_nvmi(dict(form_id=0x1000900,flags=0,location=[0,0,0],preferred=0,parent=0x1000800))
  template=Record(b'NAVI',nm.NAVI_ID,0,sub('NVER',struct.pack('<I',15))+sub('NVMI',old)+sub('NVPP',bytes(8)))
  navms,navi=nm.records_for_meshes([mesh],[0x2000800],template)
  self.assertEqual(navms[0].signature,b'NAVM');self.assertIn(sub('NVMI',old),navi.payload)
  infos=[nm.decode_nvmi(v) for s,v in navi.subs() if s==b'NVMI'];self.assertEqual(len(infos),2);new=infos[1]
  self.assertEqual(new['flags'],0x20);self.assertEqual(new['island']['triangles'],[[0,1,2],[0,2,3]])
  self.assertEqual(nm.encode_nvmi(new),[v for s,v in navi.subs() if s==b'NVMI'][1])
 def test_stage_candidate_is_outside_data_and_not_installed(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);data=fixture.fake_game(root);mesh=nm.rectangle([0,0,100],100,100,0,0x01000800)
   result=nm.stage(data/'FAPAnimationLab.esp','FAPtraintest',[mesh],root/'candidate',game=data.parent)
   rr=list(records(result['plugin']));self.assertEqual([r.signature for r in rr],[b'TES4',b'CELL',b'NAVM',b'NAVI'])
   self.assertEqual(rr[2].groups[-1][1],9);self.assertEqual(rr[3].form_id,nm.NAVI_ID);self.assertFalse(result['ck_finalized'])
   self.assertFalse((data/'FAPNavmesh.esp').exists());self.assertTrue(Path(result['package']).exists())
   with self.assertRaisesRegex(ValueError,'new output'):nm.stage(data/'FAPAnimationLab.esp','FAPtraintest',[mesh],root/'candidate',game=data.parent)
   with self.assertRaisesRegex(ValueError,'outside Data'):nm.stage(data/'FAPAnimationLab.esp','FAPtraintest',[mesh],data/'candidate',game=data.parent)

@unittest.skipUnless((GAME/'Data/Fallout4.esm').exists(),'Installed master unavailable')
class VanillaTests(unittest.TestCase):
 def test_installed_navm_nvmi_read_write_exact(self):
  navms=infos=0
  for r in records(GAME/'Data/Fallout4.esm',{b'NAVM',b'NAVI'}):
   if r.signature==b'NAVM' and navms<150:
    raw=dict(r.subs())[b'NVNM'];self.assertEqual(nm.encode_nvnm(nm.decode_nvnm(raw)),raw);navms+=1
   elif r.signature==b'NAVI':
    for sig,raw in r.subs():
     if sig==b'NVMI' and infos<200:self.assertEqual(nm.encode_nvmi(nm.decode_nvmi(raw)),raw);infos+=1
   if navms>=150 and infos>=200:break
  self.assertEqual((navms,infos),(150,200))

if __name__=='__main__':unittest.main()
