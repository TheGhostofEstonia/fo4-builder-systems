"""Owned hidden Tk tests. No CK/game launch, build, installation or input injection."""
from pathlib import Path
import copy
import json
import sys
import tempfile
import threading
import time
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from creature_studio import Application,BEHAVIOR_MODES

def raw(identifier='MyCreature'):
    return {'kind':'creature_project','version':1,'id':identifier,'display_name':'My Creature',
        'donor':{'folder':'molerat','race':'0001D810','npc':'0001D966'},'model_receipt':'assets/model-export.json',
        'animations':'animations','data':{},'data_files':[],'output':'build'}

class Backend:
    def __init__(self):self.calls=[];self.started=threading.Event();self.release=threading.Event();self.block=False;self.fail=False;self.metadata_ready=False
    def new_project(self,path,identifier='MyCreature',display_name=None,donor=None):
        result=raw(identifier);Path(path).write_text(json.dumps(result));return result
    def read_project(self,path):return json.loads(Path(path).read_text())
    def latest(self,path):return {'ok':True,'checks':[{'component':'fixture','state':'checked','detail':'Owned test report'}]}
    def operation(self,name,path,emit=print,stop=None):
        self.calls.append((name,str(path)));self.started.set();emit(name+' fixture started')
        if self.block:
            while not self.release.wait(.01):
                if stop and stop.is_set():return {'ok':False,'checks':[],'warnings':['Cancelled'],'errors':[]}
        if self.fail:raise ValueError('Owned fixture failure')
        return {'ok':True,'project':str(path),'checks':[{'component':name,'state':'checked','detail':'Fixture only'}],
            'warnings':[],'errors':[],'attachments':[str(path)],'handoff':'Open native CK and review\nNo native write was performed.'}
    def check(self,*args,**kwargs):return self.operation('check',*args,**kwargs)
    def build(self,*args,**kwargs):return self.operation('build',*args,**kwargs)
    def install(self,*args,**kwargs):return self.operation('install',*args,**kwargs)
    def update_assets(self,*args,**kwargs):return self.operation('update_assets',*args,**kwargs)
    def generate_metadata(self,*args,**kwargs):
        result=self.operation('generate_metadata',*args,**kwargs);self.metadata_ready=True;return result
    def install_metadata(self,*args,**kwargs):return self.operation('install_metadata',*args,**kwargs)
    def metadata_status(self,path):return {'ready':self.metadata_ready,'detail':'Owned metadata fixture'}

class CreatureStudioTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.folder=Path(self.temporary.name);self.path=self.folder/'Creature.json'
        self.path.write_text(json.dumps(raw()));self.backend=Backend();self.root=tk.Tk();self.root.withdraw()
        self.app=Application(self.root,self.path,backend=self.backend);self.root.update_idletasks();self.root.update()
    def tearDown(self):
        self.backend.release.set();self.app.stop.set()
        if self.app.worker:self.app.worker.join(timeout=3)
        try:
            if self.root.winfo_exists():self.root.destroy()
        except tk.TclError:pass
        self.temporary.cleanup()
    def finish(self):
        deadline=time.monotonic()+4
        while self.app.busy and time.monotonic()<deadline:
            self.root.update();self.app.drain_events();time.sleep(.005)
        self.assertFalse(self.app.busy)
    def test_hidden_layout_and_round_trip_typed_settings(self):
        self.assertFalse(self.root.winfo_viewable());self.assertFalse(self.app.dirty)
        self.assertGreater(self.app.data.winfo_reqheight(),0)
        settings={'ai':{'aggression':1,'confidence':3,'assistance':0},'factions':[{'form_id':'00000001','rank':2}],
            'actor_values':[{'form_id':'00000002','value':250.0}],'packages':['00000003']}
        self.app.data.delete('1.0','end');self.app.data.insert('1.0',json.dumps(settings))
        files=[{'source':'assets/Body.bgsm','destination':'Materials/Body.bgsm'}]
        self.app.files.delete('1.0','end');self.app.files.insert('1.0',json.dumps(files));self.root.update()
        self.app.variables['display_name'].set('Creature: äö ü');self.assertTrue(self.app.dirty)
        self.assertTrue(self.app.save_project());saved=json.loads(self.path.read_text(encoding='utf-8'))
        self.assertEqual(saved['data'],settings);self.assertEqual(saved['data_files'],files);self.assertEqual(saved['display_name'],'Creature: äö ü');self.assertFalse(self.app.dirty)
        self.app.open_project(self.path);self.assertEqual(self.app.raw()['data_files'],files)
    def test_external_save_conflict_preserves_edits(self):
        external=raw();external['display_name']='External author edit';self.path.write_text(json.dumps(external));before=self.path.read_bytes()
        self.app.variables['display_name'].set('Local unsaved edit')
        with self.assertRaisesRegex(ValueError,'changed'):self.app.save_project()
        self.assertEqual(self.path.read_bytes(),before);self.assertTrue(self.app.dirty)
    def test_save_as_rebases_asset_sources_without_changing_destinations(self):
        self.app.files.delete('1.0','end');self.app.files.insert('1.0','[{"source":"assets/Body.bgsm","destination":"Materials/Body.bgsm"}]');self.root.update()
        other=self.folder/'nested'/'SavedAs.json';self.app.save_project(other);saved=json.loads(other.read_text())
        self.assertEqual((other.parent/saved['model_receipt']).resolve(),(self.folder/'assets/model-export.json').resolve())
        self.assertEqual((other.parent/saved['data_files'][0]['source']).resolve(),(self.folder/'assets/Body.bgsm').resolve())
        self.assertEqual(saved['data_files'][0]['destination'],'Materials/Body.bgsm');self.assertEqual(self.app.variables['model_receipt'].get(),saved['model_receipt'])
    def test_optional_physics_path_roundtrip_clear_and_save_as(self):
        self.app.variables['physics'].set('authoring/physics.json');self.app.save_project()
        self.assertEqual(json.loads(self.path.read_text())['physics'],'authoring/physics.json')
        other=self.folder/'nested'/'SavedAsPhysics.json';self.app.save_project(other)
        saved=json.loads(other.read_text());self.assertEqual((other.parent/saved['physics']).resolve(),(self.folder/'authoring/physics.json').resolve())
        self.app.variables['physics'].set('');self.app.save_project();self.assertNotIn('physics',json.loads(other.read_text()))
    def test_create_physics_uses_current_profile_preserves_existing_and_marks_dirty(self):
        profile=self.folder/'assets/profile.json';target=self.folder/'authoring/physics.json'
        spec={'kind':'creature_physics','version':1,'bodies':[],'controller':{}}
        with patch('creature_registration._receipt',return_value=({}, {'profile':profile})) as receipt,\
             patch('native_rig.default_spec',return_value=spec) as defaults:
            self.assertEqual(self.app.create_physics_spec(target),spec)
            receipt.assert_called_once_with((self.folder/'assets/model-export.json').resolve())
            defaults.assert_called_once_with(profile,'molerat')
            self.assertEqual(json.loads(target.read_text()),spec);self.assertEqual(self.app.variables['physics'].get(),'authoring/physics.json')
            self.assertTrue(self.app.dirty);self.assertNotIn('physics',json.loads(self.path.read_text()))
            before=target.read_bytes()
            with self.assertRaisesRegex(ValueError,'existing authoring data'):self.app.create_physics_spec(target)
            self.assertEqual(target.read_bytes(),before)
    def test_create_physics_refuses_busy_and_external_project_changes(self):
        target=self.folder/'physics.json';self.app.busy=True
        with self.assertRaisesRegex(ValueError,'current operation'):self.app.create_physics_spec(target)
        self.app.busy=False;self.path.write_text(json.dumps({**raw(),'display_name':'External edit'}))
        with self.assertRaisesRegex(ValueError,'outside this editor'):self.app.create_physics_spec(target)
        self.assertFalse(target.exists())
    def test_invalid_data_and_nonfinite_values_refused(self):
        self.app.data.delete('1.0','end');self.app.data.insert('1.0','[]')
        with self.assertRaisesRegex(ValueError,'JSON object'):self.app.raw()
        self.app.data.delete('1.0','end');self.app.data.insert('1.0','{"actor_values":[{"value":NaN}]}')
        with self.assertRaisesRegex(ValueError,'Nonfinite'):self.app.raw()
    def test_check_and_build_do_not_install(self):
        self.app.run('check');self.finish();self.assertIsNotNone(self.app.report);self.assertEqual([name for name,_ in self.backend.calls],['check'])
        self.app.run('build');self.finish();self.assertEqual([name for name,_ in self.backend.calls],['check','build'])
        self.assertEqual(self.app.attachment_paths,[self.path]);self.assertIn('Open native CK',self.app.report_widgets['handoff'].get('1.0','end'))
        self.app.operation_buttons['install'].invoke();self.finish();self.assertEqual([name for name,_ in self.backend.calls],['check','build','install'])
        self.app.operation_buttons['update_assets'].invoke();self.finish();self.assertEqual([name for name,_ in self.backend.calls],['check','build','install','update_assets'])
    def test_assets_only_update_uses_the_same_stale_snapshot_guard(self):
        self.backend.block=True;self.app.operation_buttons['update_assets'].invoke();self.assertTrue(self.backend.started.wait(1))
        self.app.variables['display_name'].set('Edited after update request');self.backend.release.set();self.finish()
        self.assertEqual([name for name,_ in self.backend.calls],['update_assets']);self.assertIsNone(self.app.report);self.assertIn('older',self.app.status.get())
    def test_editor_changes_discard_stale_result(self):
        self.backend.block=True;self.app.run('check');self.assertTrue(self.backend.started.wait(1));self.app.variables['display_name'].set('New editor snapshot')
        self.backend.release.set();self.finish();self.assertIsNone(self.app.report);self.assertIn('older',self.app.status.get());self.assertTrue(self.app.dirty)
    def test_external_project_changes_discard_stale_result(self):
        self.backend.block=True;self.app.run('build');self.assertTrue(self.backend.started.wait(1));changed=raw();changed['display_name']='External';self.path.write_text(json.dumps(changed))
        self.backend.release.set();self.finish();self.assertIsNone(self.app.report);self.assertIn('externally changed',self.app.status.get())
    def test_opening_another_project_discards_prior_result(self):
        self.backend.block=True;self.app.run('check');self.assertTrue(self.backend.started.wait(1));other=self.folder/'Other.json';other.write_text(json.dumps(raw('OtherCreature')));self.app.open_project(other)
        self.backend.release.set();self.finish();self.assertEqual(self.app.path,other);self.assertIsNone(self.app.report)
    def test_failure_releases_busy_state_and_latest_report_works(self):
        self.backend.fail=True;self.app.run('check');self.finish();self.assertIn('Owned fixture failure',self.app.status.get())
        self.assertEqual(str(self.app.operation_buttons['check']['state']),'normal');self.app.show_latest();self.assertTrue(self.app.report['ok'])
    def test_typed_attachment_statuses_remain_visible_without_file_paths(self):
        attachments=[{'field':'combat_style','status':'donor-retained','value':'0007BB24','runtime_verified':False},
            {'field':'scripts','status':'missing','value':'Attach reviewed scripts in CK','runtime_verified':False}]
        self.app.display_report({'ok':True,'checks':[],'attachments':attachments})
        text=self.app.attachments_text.get('1.0','end');self.assertIn('donor-retained',text);self.assertIn('0007BB24',text);self.assertIn('Attach reviewed scripts',text)
    def test_new_project_preserves_existing_file(self):
        with self.assertRaisesRegex(ValueError,'existing projects'):self.app.new_project(self.path)
        target=self.folder/'New.json';result=self.app.new_project(target);self.assertEqual(result['id'],'MyCreature');self.assertTrue(target.is_file());self.assertEqual(self.app.path,target)
    def test_real_backend_create_read_and_missing_model_check(self):
        import creature_project
        self.app.backend=creature_project;target=self.folder/'RealBackend.json';self.app.new_project(target)
        self.assertEqual(creature_project.read_project(target)['kind'],'creature_project')
        with patch('creature_registration.inspect_donor',return_value={'donor':'molerat','attachments':[]}),\
             patch('creature_registration.validate_settings',return_value={}),\
             patch('creature.coverage',return_value={'covered':[],'unknown_fbx':[]}):
            self.app.run('check');self.finish()
        self.assertFalse(self.app.report['ok']);self.assertTrue(any(item['component']=='Exported skin and rig' and item['state']=='missing' for item in self.app.report['checks']))
        self.assertIn('Blender',self.app.report_widgets['readiness'].get('1.0','end'))

    def test_real_backend_can_create_authored_project_before_export(self):
        import creature_project,creature_authoring
        from game_test.plugin_records import Record,sub,zstr
        lookup={int(fid,16):Record(b'AVIF',int(fid,16),0,sub('EDID',zstr(name))) for name,fid in creature_authoring.STAT_FIELDS.items()}
        self.app.backend=creature_project;self.app.behavior_mode.set(BEHAVIOR_MODES[1]);target=self.folder/'NewAnimal'/'NewAnimal.creature.json'
        with patch('creature_authoring._lookup',return_value=lookup):self.app.new_project(target)
        saved=creature_project.read_project(target)
        self.assertEqual(saved['physics'],'physics.json');self.assertIn('behavior',saved)
        self.assertTrue((target.parent/saved['behavior']).is_file())
        self.assertFalse((target.parent/saved['physics']).exists());self.assertFalse(self.app.dirty)
        self.assertIsNone(self.app.report);self.assertFalse(self.app.metadata_ready)
    def test_close_cancels_owned_worker_before_destroying_ui(self):
        self.backend.block=True;self.app.run('build');self.assertTrue(self.backend.started.wait(1));self.app.close();self.assertTrue(self.app.closing);self.assertTrue(self.app.stop.is_set())
        deadline=time.monotonic()+3
        while not self.app.closed and time.monotonic()<deadline:
            try:self.root.update();self.app.drain_events()
            except tk.TclError:break
            time.sleep(.005)
        self.assertTrue(self.app.closed);self.assertFalse(self.app.busy)

    def test_authored_behavior_save_flushes_clip_form_and_save_as_preserves_sources(self):
        self.app.behavior_mode.set(BEHAVIOR_MODES[1])
        for key,value in {'id':'Idle','role':'idle','source':'animations/idle.fbx'}.items():self.app.clip_fields[key].set(value)
        self.app.save_project()
        first=json.loads(self.path.read_text());recipe=self.folder/first['behavior'];before=recipe.read_bytes()
        self.assertEqual(json.loads(before)['clips'][0]['role'],'idle')
        other=self.folder/'nested'/'NewCreature.json';self.app.save_project(other)
        copied=json.loads(other.read_text());copy_path=other.parent/copied['behavior'];copy_recipe=json.loads(copy_path.read_text())
        self.assertNotEqual(copy_path.resolve(),recipe.resolve());self.assertEqual(recipe.read_bytes(),before)
        self.assertEqual((copy_path.parent/copy_recipe['clips'][0]['source']).resolve(),(self.folder/'animations/idle.fbx').resolve())
        self.assertFalse(self.app.dirty)

    def test_external_behavior_change_preserves_project_and_recipe(self):
        self.app.behavior_mode.set(BEHAVIOR_MODES[1]);self.app.starter_clips();self.app.save_project()
        recipe=self.folder/'behavior.json';foreign=json.loads(recipe.read_text());foreign['clips'][0]['source']='external/idle.fbx';recipe.write_text(json.dumps(foreign))
        original=self.path.read_bytes();external=recipe.read_bytes();self.app.variables['display_name'].set('Unsaved local name')
        with self.assertRaisesRegex(ValueError,'changed outside'):self.app.save_project()
        self.assertEqual(self.path.read_bytes(),original);self.assertEqual(recipe.read_bytes(),external);self.assertTrue(self.app.dirty)

    def test_attack_roles_reject_duplicate_events_and_nonfinite_hit_times(self):
        fields=self.app.clip_fields
        for key,value in {'id':'Bite','role':'attack','source':'bite.fbx','event':'meleeStart_1','hit_time':'.4'}.items():fields[key].set(value)
        self.app.apply_clip();self.app.new_clip()
        for key,value in {'id':'Claw','role':'attack','source':'claw.fbx','event':'meleeStart_1'}.items():fields[key].set(value)
        with self.assertRaisesRegex(ValueError,'unique'):self.app.apply_clip()
        fields['event'].set('meleeStart_2');fields['hit_time'].set('NaN')
        with self.assertRaisesRegex(ValueError,'finite'):self.app.apply_clip()
        self.assertEqual(len(self.app.behavior_document['clips']),1)

    def test_ai_forms_merge_and_inherit_without_erasing_advanced_data(self):
        settings={'ai':{'aggression':3},'race_spells':['00001234'],'actor_values':[{'form_id':'000002D4','value':50.},{'form_id':'000002D5','value':25.}]}
        self.app.set_data(settings);self.app.ai_fields['aggression'].set('Inherit');self.app.ai_fields['confidence'].set('Brave')
        self.app.stat_fields['health'].set('200');self.app.stat_fields['damage'].set('12');self.app.save_project()
        saved=json.loads(self.path.read_text())['data'];self.assertEqual(saved['ai'],{'confidence':3});self.assertEqual(saved['race_spells'],['00001234'])
        self.assertIn({'form_id':'000002D5','value':25.},saved['actor_values'])
        from creature_authoring import actor_stats
        self.assertEqual(actor_stats(saved),{'health':200.,'damage':12.,'speed':None})

    def test_typed_attachment_search_cannot_be_reused_for_another_field(self):
        row={'form_id':'00123456','editor_id':'MyPackage','signature':'PACK','label':'MyPackage [00123456]'}
        self.app.attachment_kind.set('packages')
        with patch('creature_authoring.attachment_catalog',return_value=[row]):self.app.search_attachments()
        self.app.catalog.selection_set('0');self.app.attachment_kind.set('factions')
        with self.assertRaisesRegex(ValueError,'newly selected'):self.app.attach_record()
        self.app.attachment_kind.set('packages');self.app.attach_record();self.app.save_project()
        self.assertEqual(json.loads(self.path.read_text())['data']['packages'],['00123456'])
        self.app.inherit_attachment();self.assertNotIn('packages',self.app.raw()['data'])

    def test_physical_body_edit_preserves_joint_limits_and_saves_with_project(self):
        self.app.physics_rig={'bones':['Origin','Flesh','Head'],'parents':[-1,0,1]}
        joint={'type':'hinge','twist':[-.2,.4],'axis':[0,0,1]}
        spec={'kind':'creature_physics','version':1,'bodies':[
            {'bone':'Origin','parent':None,'end':'Flesh','radius':3,'mass':5,'joint':{'type':'ragdoll','twist':[-.3,.3],'cone':.6,'plane':[-.4,.4]},'body_part':2},
            {'bone':'Flesh','parent':'Origin','end':'Head','radius':2,'mass':2,'joint':joint,'body_part':2}],
            'controller':{'radius':5,'height':20,'center':[0,0,10]}}
        path=self.folder/'physics.json';path.write_text(json.dumps(spec));self.app.variables['physics'].set('physics.json');self.app.load_physics(path)
        self.app.bodies.selection_set('1');self.app.select_body();self.app.body_fields['mass'].set('7');self.app.save_project()
        saved=json.loads(path.read_text());self.assertEqual(saved['bodies'][1]['mass'],7);self.assertEqual(saved['bodies'][1]['joint'],joint)

    def test_authored_physics_uses_generic_rig_defaults(self):
        self.app.behavior_mode.set(BEHAVIOR_MODES[1]);self.app.save_project()
        profile=self.folder/'assets/profile.json';target=self.folder/'authored-physics.json';spec={'kind':'creature_physics','version':1,'bodies':[],'controller':{}}
        with patch('creature_registration._receipt',return_value=({}, {'profile':profile})),patch('native_rig.generic_spec',return_value=spec) as generic,patch('native_rig.default_spec') as legacy:
            self.app.create_physics_spec(target)
        generic.assert_called_once_with(profile,head=None);legacy.assert_not_called();self.assertEqual(json.loads(target.read_text()),spec)

    def test_readiness_links_animation_errors_to_the_animation_page(self):
        self.app.display_report({'ok':False,'checks':[{'component':'Animation roles','state':'invalid','detail':'Walk needs forward Root travel'}],'errors':['Attack has no HitFrame']})
        first=self.app.readiness_tree.get_children()[0];self.app.readiness_tree.selection_set(first);self.app.open_readiness_step()
        self.assertEqual(self.app.notebook.select(),str(self.app.pages['behavior']))

    def test_metadata_buttons_use_owned_worker_and_dirty_changes_disable_install(self):
        self.app.operation_buttons['generate_metadata'].invoke();self.finish()
        deadline=time.monotonic()+2
        while not self.app.metadata_ready and time.monotonic()<deadline:self.root.update();self.app.drain_events();time.sleep(.005)
        self.assertTrue(self.app.metadata_ready);self.assertEqual([name for name,_ in self.backend.calls],['generate_metadata'])
        self.app.operation_buttons['install_metadata'].invoke();self.finish()
        self.assertEqual([name for name,_ in self.backend.calls],['generate_metadata','install_metadata'])
        self.app.variables['display_name'].set('New unsaved creature name')
        self.assertFalse(self.app.metadata_ready);self.assertEqual(str(self.app.operation_buttons['install_metadata']['state']),'disabled')

    def test_new_authored_project_uses_quickstart_and_rebases_starter_sources(self):
        self.app.behavior_mode.set(BEHAVIOR_MODES[1]);target=self.folder/'new'/'MyAnimal.json'
        config={**raw('MyAnimal'),'behavior':'behavior/creature-behavior.json','data':{'ai':{'aggression':0}}}
        with patch('creature_authoring.quickstart_config',return_value=config):self.app.new_project(target)
        saved=json.loads(target.read_text());recipe_path=target.parent/saved['behavior'];recipe=json.loads(recipe_path.read_text())
        self.assertEqual(saved['data'],config['data']);self.assertEqual({row['role'] for row in recipe['clips']},{'idle','walk'})
        for row in recipe['clips']:self.assertEqual((recipe_path.parent/row['source']).resolve(),(target.parent/'animations'/(row['role']+'.fbx')).resolve())

    def test_metadata_status_is_background_and_cannot_reenable_after_an_edit(self):
        entered=threading.Event();release=threading.Event();thread_names=[]
        def status(path):
            thread_names.append(threading.current_thread().name);entered.set();release.wait(2)
            return {'ready':True,'detail':'Old snapshot'}
        self.backend.metadata_status=status;self.app.refresh_metadata_status();self.assertTrue(entered.wait(1))
        self.app.variables['display_name'].set('Changed during metadata lookup');release.set()
        deadline=time.monotonic()+.1
        while time.monotonic()<deadline:self.root.update();self.app.drain_events();time.sleep(.005)
        self.assertTrue(all(name!='MainThread' for name in thread_names));self.assertFalse(self.app.metadata_ready)
        self.assertNotEqual(self.app.metadata_text.get(),'Old snapshot')

    def test_invalid_advanced_stats_can_still_be_opened_and_repaired(self):
        document=raw();document['data']={'actor_values':'unfinished draft'};self.path.write_text(json.dumps(document))
        self.app.open_project(self.path)
        self.assertEqual(self.app.raw()['data'],document['data']);self.assertIn('repair',self.app.ai_summary.get())

    def test_six_primary_tabs_keep_nested_pages_reachable(self):
        self.assertEqual([self.app.notebook.tab(tab,'text') for tab in self.app.notebook.tabs()],['Start','Animations','Physics','AI','Review','Advanced'])
        self.assertIs(self.app.tabs,self.app.pages)
        for page,group in [('project','advanced'),('data','advanced'),('assets','advanced'),('readiness','review'),('attachments','review'),('handoff','review'),('report','review'),('log','review')]:
            self.app.select_page(page)
            self.assertEqual(self.app.notebook.select(),str(self.app.pages[group]))
            self.assertEqual(self.app.subnotebooks[group].select(),str(self.app.pages[page]))
        self.app.display_report({'checks':[{'component':'Exported skin and rig','state':'missing','detail':'Export the Blender model first.'}]})
        self.app.readiness_tree.selection_set(self.app.readiness_tree.get_children()[0]);self.app.open_readiness_step()
        self.assertEqual(self.app.notebook.select(),str(self.app.pages['advanced']))
        self.assertEqual(self.app.subnotebooks['advanced'].select(),str(self.app.pages['project']))

    def test_missing_metadata_details_stay_in_log_not_common_status(self):
        diagnostic='[WinError 2] Missing C:\\LongAuthoringPath\\build\\latest-build.json'
        self.backend.metadata_status=lambda path:{'ready':False,'detail':diagnostic}
        self.app.refresh_metadata_status();deadline=time.monotonic()+2
        while diagnostic not in self.app.report_widgets['log'].get('1.0','end') and time.monotonic()<deadline:self.root.update();self.app.drain_events();time.sleep(.005)
        self.assertEqual(self.app.metadata_text.get(),'Build, then generate CK animation data.')
        self.assertIn(diagnostic,self.app.report_widgets['log'].get('1.0','end'))
        self.assertNotIn('WinError',self.app.status.get())

    def test_role_preview_separates_locomotion_attacks_and_native_ragdoll(self):
        self.app.behavior_mode.set(BEHAVIOR_MODES[1])
        roles=['idle','walk','run','attack','attack','death']
        self.app.behavior_document['clips']=[{'id':'Clip'+str(i),'role':role,'source':'clip'+str(i)+'.fbx','event':'meleeStart_'+str(i)} for i,role in enumerate(roles)]
        self.app.refresh_clips();canvas=self.app.graph_canvas
        for tag in ('locomotion_group','attack_group','native_ragdoll'):self.assertTrue(canvas.find_withtag(tag))
        self.assertEqual(len(canvas.find_withtag('attack_event_route')),1);self.assertEqual(len(canvas.find_withtag('attack_finish_route')),1)
        self.assertEqual(len(canvas.find_withtag('locomotion_route')),2)
        death=next(node for node in self.app.graph_nodes if node[-1]==5)
        for item in canvas.find_all():
            if canvas.type(item)!='line':continue
            coordinates=canvas.coords(item)
            for x,y in [coordinates[:2],coordinates[-2:]]:self.assertFalse(death[0]<=x<=death[2] and death[1]<=y<=death[3])
        self.app.behavior_document['clips']=[];self.app.refresh_clips();self.assertTrue(canvas.find_withtag('native_ragdoll'))

    def test_scrolled_preview_selects_the_actual_attack_clip(self):
        self.app.behavior_mode.set(BEHAVIOR_MODES[1])
        self.app.behavior_document['clips']=[{'id':'Idle','role':'idle','source':'idle.fbx'}]+[
            {'id':'Attack'+str(i),'role':'attack','source':str(i)+'.fbx','event':'meleeStart_'+str(i+1)} for i in range(24)]
        self.app.refresh_clips();canvas=self.app.graph_canvas;self.root.update_idletasks()
        self.assertGreater(float(canvas.cget('scrollregion').split()[-1]),165)
        node=self.app.graph_nodes[-1];x=(node[0]+node[2])/2;y=(node[1]+node[3])/2;canvas.yview_moveto(.8)
        self.app.pick_graph_clip(SimpleNamespace(x=x-canvas.canvasx(0),y=y-canvas.canvasy(0)))
        self.assertEqual(self.app.clips.selection(),(str(node[-1]),));self.assertEqual(self.app.clip_fields['id'].get(),'Attack23')

if __name__=='__main__':unittest.main()
