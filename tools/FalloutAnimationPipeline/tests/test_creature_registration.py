"""Actual vanilla record/BA2/NIF/HKX creature staging; no CK/game or installation."""
from pathlib import Path
import copy,json,math,os,shutil,struct,sys,tempfile,unittest
from unittest import mock
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import creature_registration as C
from creature_record_data import apply_settings,describe_settings,parse_form
from game_test.plugin_records import Record,records,replace_subs,sub

class CreatureRegistrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lookup=C._lookup();cls.donor=C.inspect_donor(0x1D810,0x1D966)
        cls.original=ROOT/'test-output/production/creature/Data/Meshes/Actors/fapmoleratdemo'
        cls.fixture=Path(os.environ.get('FAP_CREATURE_MODEL_RECEIPT',r'C:\Users\taavi\source\fo4-roadmap-work\creature-authoring-v1\blender-c4f07edc\assets\model-export.json'))
    def setUp(self):
        self.work=tempfile.TemporaryDirectory(prefix='creature-registration-proof-');self.output=Path(self.work.name)
        self.actor=self.output/'Data/Meshes/Actors/registration_fixture';shutil.copytree(self.original,self.actor)
        self.manifest={'donor':'molerat','folder':str(self.actor),'profile':str(ROOT/'profiles/molerat.json'),'results':[]}
    def tearDown(self):self.work.cleanup()
    def stage(self,**kw):return C.stage(self.manifest,'RegistrationProof',self.output,0x1D810,0x1D966,**kw)
    def test_donor_json_and_actual_identity(self):
        text=json.dumps(self.donor);self.assertIn('MoleratWholeAA',text);self.assertTrue(self.donor['ai_layout_supported']);self.assertEqual(self.donor['skin']['form_id'],'0001D813')
        for a,b in [(0x1D966,0x1D810),(0x1D810,0x32)]:
            with self.assertRaises(ValueError):C.inspect_donor(a,b)
    def test_legacy_stage_retains_donor_links_and_ids(self):
        r=self.stage();parsed=list(records(r['plugin']));self.assertEqual([p.signature for p in parsed],[b'TES4',b'RACE',b'NPC_']);self.assertTrue(r['readback_verified']);self.assertFalse(r['gameplay_verified']);self.assertIsNone(r['appearance'])
        self.assertEqual(C._fid(C._one(parsed[1],b'WNAM')),0x1D813);self.assertEqual(C._fid(C._one(parsed[2],b'RNAM')),0x01000800)
        self.assertEqual(struct.unpack('<fII',dict(parsed[0].subs())[b'HEDR'])[2],0x802)
        self.assertEqual(C._fid(C._one(parsed[2],b'ATKR')),0x01000800)
        old=self.lookup[0x1D966];ignored={b'EDID',b'FULL',b'SHRT',b'RNAM',b'VMAD',b'ATKR'};self.assertEqual([(k,v) for k,v in old.subs() if k not in ignored],[(k,v) for k,v in parsed[2].subs() if k not in ignored]);self.assertTrue(r['manualScriptsCKattach']);self.assertGreater(len(r['clone_files']),100)
    def test_four_record_appearance_closure_and_localized_fields(self):
        self.assertTrue(self.fixture.is_file());r=self.stage(model_receipt=self.fixture,display_name='Concrete Beast');by={p.signature:p for p in records(r['plugin'])}
        self.assertIsNone(C._one(by[b'NPC_'],b'DOFT'));self.assertIsNone(C._one(by[b'NPC_'],b'SOFT'))
        self.assertEqual(set(by),{b'TES4',b'RACE',b'NPC_',b'ARMO',b'ARMA'})
        for sig in (b'RACE',b'NPC_'):self.assertEqual(C._fid(C._one(by[sig],b'WNAM')),0x01000802)
        self.assertEqual(C._fid(C._one(by[b'ARMO'],b'MODL')),0x01000803)
        for sig in (b'ARMO',b'ARMA',b'NPC_'):self.assertEqual(C._fid(C._one(by[sig],b'RNAM')),0x01000800)
        for sig in (b'MOD2',b'MOD3'):self.assertEqual(C._text(C._one(by[b'ARMA'],sig)),r'Actors\registration_fixture\CharacterAssets\CreatureBody.nif')
        self.assertEqual(Path(r['model']).read_bytes(),Path(json.loads(self.fixture.read_text())['model']).read_bytes());self.assertIsNone(C._one(by[b'ARMO'],b'DESC'));self.assertEqual(C._text(C._one(by[b'RACE'],b'FULL')),'Concrete Beast');self.assertEqual(C._text(C._one(by[b'NPC_'],b'FULL')),'Concrete Beast');self.assertIsNone(C._one(by[b'NPC_'],b'SHRT'));self.assertNotIn(b'MO2T',dict(by[b'ARMA'].subs()))
        self.assertEqual(struct.unpack('<fII',dict(by[b'TES4'].subs())[b'HEDR'])[2],0x804);self.assertEqual(r['appearance']['bones'],39)
        ignored={b'EDID',b'RNAM',b'MOD2',b'MOD3',b'MO2T',b'MO3T',b'MO2S',b'MO3S',b'NAM0',b'NAM1',b'NAM2',b'NAM3',b'VMAD'};self.assertEqual([(k,v) for k,v in self.lookup[0x1D812].subs() if k not in ignored],[(k,v) for k,v in by[b'ARMA'].subs() if k not in ignored])
    def test_typed_settings_all_supported_slots(self):
        first=lambda kind:next(fid for fid,r in self.lookup.items() if r.signature==kind and 0<fid<0x01000000)
        av=first(b'AVIF');settings={k:first(sig) for k,sig in {'combat_style':b'CSTY','voice_type':b'VTYP','death_item':b'LVLI','body_parts':b'BPTD'}.items()}
        settings.update(packages=[first(b'PACK')],keywords=[first(b'KYWD')],spells=[first(b'SPEL')],factions=[{'form_id':first(b'FACT'),'rank':-1}],actor_values=[{'form_id':av,'value':42.5}],ai={'aggression':2,'confidence':3,'assistance':2})
        r=self.stage(settings=settings);by={p.signature:p for p in records(r['plugin'])};actual=describe_settings(by[b'RACE'],by[b'NPC_'])
        for key in ('combat_style','voice_type','death_item','body_parts'):self.assertEqual(actual[key],f'{settings[key]:08X}')
        self.assertEqual(actual['packages'],[f'{settings["packages"][0]:08X}']);self.assertEqual(actual['factions'][0]['rank'],-1);self.assertEqual(actual['ai'],settings['ai']);self.assertEqual(next(v['value'] for v in actual['actor_values'] if int(v['form_id'],16)==av),42.5)
        self.assertEqual(len(C._one(by[b'NPC_'],b'SNAM')),5)
        self.assertGreaterEqual(len(actual['actor_values']),len(self.donor['settings']['actor_values']));old=C._one(self.lookup[0x1D966],b'AIDT');new=C._one(by[b'NPC_'],b'AIDT');self.assertEqual(old[2:5],new[2:5]);self.assertEqual(old[6:],new[6:])
    def test_invalid_settings_fail_before_writes(self):
        invalid=[{'extra':1},{'combat_style':0x1D810},{'voice_type':True},{'death_item':'01000123'},{'packages':[0x1D810]},{'keywords':[0x1D810]},{'factions':[{'form_id':0x1D810,'rank':0}]},{'actor_values':[{'form_id':0x2DA,'value':float('nan')}]},{'ai':{'mood':1}},{'ai':{'aggression':4}},{'ai':{'assistance':-1}},{'spells':[0x1D810]}]
        for settings in invalid:
            with self.subTest(settings=settings),self.assertRaises(ValueError):C.validate_settings(settings,self.donor)
        for value in (0,-1,True,'',{},'FE001234'):
            with self.assertRaises(ValueError):parse_form(value)
        with self.assertRaises(ValueError):self.stage(settings={'combat_style':0x1D810})
        self.assertFalse((self.output/'Data/FAPCreature_RegistrationProof.esp').exists())
    def test_geometry_and_profile_claims_cannot_bypass_audit(self):
        original=json.loads(self.fixture.read_text());changed=copy.deepcopy(original);changed['model_sha256']='0'*64;self.assertFalse(C.audit_appearance(changed,'molerat')['ok'])
        profile=json.loads(Path(original['profile']).read_text());profile['reference_pose'][1]['translation'][0]+=10;path=self.output/'bad-profile.json';path.write_text(json.dumps(profile));changed=copy.deepcopy(original);changed['profile']=str(path);self.assertIn('disagree',C.audit_appearance(changed,'molerat')['errors'][0])
        other=ROOT/'test-output/studio/custom-model/model-export.json';self.assertIn('donor-compatible',C.audit_appearance(other,'molerat')['errors'][0])
        with self.assertRaises(ValueError):self.stage(model_receipt=changed)
        self.assertFalse((self.actor/'characterassets/CreatureBody.nif').exists())
    def test_clone_integrity_and_source_identity(self):
        skeleton=self.actor/'characterassets/skeleton.nif';skeleton.write_bytes(skeleton.read_bytes()+b'changed')
        with self.assertRaisesRegex(ValueError,'changed'):self.stage()
        self.manifest['donor']='dogmeat'
        with self.assertRaisesRegex(ValueError,'does not match'):self.stage()
    def test_profile_cannot_redirect_conversion_to_another_skeleton(self):
        original=json.loads(self.fixture.read_text());profile=json.loads(Path(original['profile']).read_text());other=self.output/'other-skeleton.hkx';shutil.copyfile(original['skeleton'],other)
        profile['reference_path']=str(other);path=self.output/'redirected-profile.json';path.write_text(json.dumps(profile));changed=copy.deepcopy(original);changed['profile']=str(path)
        audit=C.audit_appearance(changed,'molerat');self.assertFalse(audit['ok']);self.assertIn('reference_path',audit['errors'][0])
        profile['reference_path']=original['skeleton'];profile['reference_sha256']='0'*64;path.write_text(json.dumps(profile));audit=C.audit_appearance(changed,'molerat');self.assertFalse(audit['ok']);self.assertIn('source hash',audit['errors'][0])
    def test_multi_addon_refused_without_corrupt_output(self):
        lookup=dict(self.lookup);armor=lookup[0x1D813];lookup[armor.form_id]=Record(armor.signature,armor.form_id,armor.flags,armor.payload+sub(b'MODL',struct.pack('<I',0x1D812)),armor.tail)
        with mock.patch.object(C,'_lookup',return_value=lookup),self.assertRaisesRegex(ValueError,'multi-addon'):self.stage(model_receipt=self.fixture)
        self.assertFalse((self.output/'Data/FAPCreature_RegistrationProof.esp').exists())
    def test_live_data_and_traversal_refused(self):
        with self.assertRaisesRegex(ValueError,'outside live'):C.stage(self.manifest,'Forbidden',C.game_directory()/'Data',0x1D810,0x1D966)
        self.manifest['folder']=str(self.output.parent/'outside')
        with self.assertRaisesRegex(ValueError,'private direct'):self.stage()

if __name__=='__main__':unittest.main()
