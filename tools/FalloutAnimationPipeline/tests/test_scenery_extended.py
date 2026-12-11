import copy,hashlib,importlib.util,json,math,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import train_scenery as scenery
PLATFORM={'station':0,'side':'left','center_units':[0,0,0],'top_units':70,'length_m':20,'yaw_rad':0,'width_m':3}

class ExtendedSceneryTests(unittest.TestCase):
 def test_default_output_is_identical_to_pre_extension(self):
  path=ROOT/'backups/pre-codex-remaining-20261111/train_scenery.py';spec=importlib.util.spec_from_file_location('_scenery_before_remaining',path);legacy=importlib.util.module_from_spec(spec);spec.loader.exec_module(legacy)
  manifest={'platforms':[PLATFORM,{**PLATFORM,'station':1,'side':'right','center_units':[100,200,0],'yaw_rad':1.1}]};config={'scenery':True}
  self.assertEqual(scenery.layout(config,manifest),legacy.layout(config,manifest))
  self.assertEqual(scenery.layout({'scenery':{'fences':False,'supports':False}},manifest),scenery.layout(config,manifest))
 def test_catalogue_has_thirty_unique_measured_models(self):
  data=json.loads(scenery.CATALOGUE.read_text(encoding='utf-8'));candidates=data['candidates']
  self.assertEqual(len(candidates),30);self.assertEqual(len({c['model'].lower() for c in candidates}),30);self.assertEqual(len({c['form_id'] for c in candidates}),30)
  for c in candidates:
   self.assertTrue(c['collision_objects']);self.assertTrue(c['nif_pivots']);self.assertGreater(c['nif_vertices'],0)
   model=ROOT/'research/scenery-measurements/nifs'/Path(c['model'].replace('\\','/'))
   self.assertEqual(hashlib.sha256(model.read_bytes()).hexdigest(),c['nif_sha256'])
   self.assertTrue(all(v>0 for v in c['nif_dimensions_m']))
  bench=data['pieces']['bench'];expected=[-56.280215,-29.138869,.649975,56.280215,29.138869,71.061886]
  for actual,value in zip(bench['nif_bounds_units'],expected):self.assertAlmostEqual(actual,value,places=5)
 def test_measurements_match_native_geometry_with_full_parent_composition(self):
  path=ROOT/'research/scenery-measurements/measure_catalogue.py';spec=importlib.util.spec_from_file_location('_measure_composed_scenery',path);measure=importlib.util.module_from_spec(spec);spec.loader.exec_module(measure)
  data=json.loads(scenery.CATALOGUE.read_text(encoding='utf-8'))
  for candidate in data['candidates']:
   path=ROOT/'research/scenery-measurements/nifs'/Path(candidate['model'].replace('\\','/'));nif=measure.NifFile(str(path))
   try:
    vertices=[v for shape in nif.shapes for v in measure.vertices_in_root(shape)]
    bounds=[min(v[i] for v in vertices) for i in range(3)]+[max(v[i] for v in vertices) for i in range(3)]
    for actual,stored in zip(bounds,candidate['nif_bounds_units']):self.assertAlmostEqual(actual,stored,delta=.001,msg=candidate['editor_id'])
   finally:nif.close()
 def test_optional_fences_are_grounded_in_bounds_and_clear_of_props(self):
  manifest={'platforms':[PLATFORM]};pieces=scenery.catalogue();items=scenery.layout({'scenery':{'fences':True}},manifest);fences=[i for i in items if i['role']=='fence'];old=[i for i in items if i['role']!='fence']
  self.assertTrue(fences);self.assertEqual(old,scenery.layout({'scenery':True},manifest));b=pieces['fence']['nif_bounds_units'];last=None
  obstacles=[scenery._box_in_platform(i,PLATFORM,pieces) for i in old]
  for item in fences:
   box=scenery._box_in_platform(item,PLATFORM,pieces)
   self.assertGreaterEqual(box[0],-105);self.assertLessEqual(box[2],105);self.assertGreaterEqual(box[1],-700);self.assertLessEqual(box[3],700)
   self.assertAlmostEqual(item['position'][2]+b[2]*item['scale'],70)
   self.assertTrue(all(min(box[2],o[2])-max(box[0],o[0])<=1e-5 or min(box[3],o[3])-max(box[1],o[1])<=1e-5 for o in obstacles))
   if last is not None:self.assertGreaterEqual(box[1]+1e-6,last)
   last=box[3]
 def setup_supports(self):
  config={'route_type':'shuttle','path_m':[[0,0,0],[0,30,5],[0,60,5]],'stations_m':[0,60],'station_dwell_s':[10,10],'station_doors':['none','none'],'speed_m_s':6,'max_accel_m_s2':1,
          'track':{},'units_per_meter':70,'scenery':{'supports':True,'shelters':False,'benches':False,'lamps':False,'signs':False,'support_spacing_m':10}}
  manifest={'track_model':'Track.nif','track':{'settings':{'rail_height_m':.15,'sleeper_height_m':.15,'sleeper_length_m':2.6}},'platforms':[]}
  ground={'top_units':0,'size_units':10000,'tiles':[(0,0,0)]}
  return config,manifest,ground
 def test_supports_fit_measured_floor_and_track_contacts(self):
  config,manifest,ground=self.setup_supports();pieces=scenery.catalogue();items=scenery.layout(config,manifest,pieces,ground);self.assertTrue(items);b=pieces['support']['nif_bounds_units']
  for item in items:
   self.assertEqual(item['role'],'support');self.assertGreaterEqual(item['scale'],.25);self.assertLessEqual(item['scale'],10)
   self.assertAlmostEqual(item['position'][2]+b[2]*item['scale'],item['contact_bottom_units'])
   self.assertAlmostEqual(item['position'][2]+b[5]*item['scale'],item['contact_top_units'])
   self.assertGreaterEqual(item['contact_top_units']-item['contact_bottom_units'],140)
 def test_supports_require_real_ground_and_track_and_skip_crossings(self):
  config,manifest,ground=self.setup_supports()
  with self.assertRaisesRegex(ValueError,'ground_layout'):scenery.layout(config,manifest)
  with self.assertRaisesRegex(ValueError,'built track'):scenery.layout(config,{'platforms':[]},ground=ground)
  config['crossings']=[{'at_m':40,'road_width_m':10}];items=scenery.layout(config,manifest,ground=ground)
  for item in items:self.assertGreaterEqual(abs(item['at_m']-40),5)
  with self.assertRaisesRegex(ValueError,'scale/footprint'):scenery.layout(config,manifest,ground={**ground,'top_units':-3000})
 def test_new_settings_and_measurement_guards(self):
  for raw in ({'fences':1},{'supports':'yes'},{'support_spacing_m':0},{'support_min_height_m':math.nan}):
   with self.assertRaises(ValueError):scenery.settings(raw)
  pieces=scenery.catalogue();pieces['fence'].pop('nif_bounds_units')
  with self.assertRaisesRegex(ValueError,'measured NIF'):scenery.layout({'scenery':{'fences':True}},{'platforms':[PLATFORM]},pieces)

if __name__=='__main__':unittest.main()
