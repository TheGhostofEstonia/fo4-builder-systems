"""Graph semantics and publication guards; no live game files are changed."""
from pathlib import Path
from copy import deepcopy
import json,struct,sys,tempfile,unittest,xml.etree.ElementTree as ET
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import behavior_pipeline as pipeline
from behavior_xml import Templates,build_graph,canonical,param,validate,set_value,save
from behavior_registration import race_payload,checked_plan
from behavior_ck import coverage
from game_test.plugin_records import Record,sub,zstr,subrecords

class GraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools=pipeline.tools_config();cls.templates=Templates(cls.tools['resources'],cls.tools['jar'])
        cls.config,cls.profile=pipeline.read_project(ROOT/'examples/behavior-subgraph.json')
        for state in cls.config['states']:state.update(filename='Animations\\'+state['name']+'.hkx',duration=1.0)
    def graph(self,**kwargs):
        return build_graph(self.templates,'Test',deepcopy(self.config['states']),self.config['events'],self.config['variables'],**kwargs)
    def test_all_states_events_and_completion_transition_are_reachable(self):
        tree=self.graph();report=validate(tree)
        self.assertEqual(report['classes']['hkbClipGenerator'],3)
        self.assertEqual(report['classes']['hkbStateMachineEventPropertyArray'],3)
        clips=tree.findall('.//hkobject[@class="hkbClipGenerator"]')
        self.assertEqual([param(c,'animationName').text for c in clips],['Animations\\Idle.hkx','Animations\\Wave.hkx','Animations\\Dance.hkx'])
        self.assertEqual(len(tree.findall('.//hkobject[@class="hkbClipTriggerArray"]')),3)
    def test_root_uses_swap_generator_and_explicit_core_reference(self):
        tree=self.graph(root_reference='Behaviors\\TestCore.hkx');validate(tree)
        self.assertEqual(param(tree.find('.//hkobject[@class="hkbBehaviorReferenceGenerator"]'),'behaviorName').text,'Behaviors\\TestCore.hkx')
        self.assertEqual(len(tree.findall('.//hkobject[@class="BSBehaviorGraphSwapGenerator"]')),1)
    def test_native_root_defers_selection_to_race_registration(self):
        tree=self.graph(swap_only=True);validate(tree)
        self.assertEqual(param(tree.find('.//hkobject[@class="BSBehaviorGraphSwapGenerator"]'),'pDefaultGenerator').text,'null')
        self.assertIsNone(tree.find('.//hkobject[@class="hkbBehaviorReferenceGenerator"]'))
    def test_linked_core_does_not_depend_on_native_swap_selection(self):
        tree=self.graph(root_reference='Behaviors\\Core.hkx',swap_only=True,reference_only=True);validate(tree)
        self.assertIsNone(tree.find('.//hkobject[@class="BSBehaviorGraphSwapGenerator"]'))
        self.assertIsNotNone(tree.find('.//hkobject[@class="hkbBehaviorReferenceGenerator"]'))
        self.assertEqual(len(tree.findall('.//hkobject[@class="hkbStateMachineStateInfo"]')),1)
    def test_animation_driven_gate_turns_graph_driven_off_and_restores_it(self):
        states=deepcopy(self.config['states']);states[0]['motion']='animation_driven'
        tree=build_graph(self.templates,'Motion',states,self.config['events'],self.config['variables']);validate(tree)
        modifier=tree.find('.//hkobject[@class="BSIsActiveModifier"]')
        self.assertEqual(param(modifier,'bInvertActive0').text,'false')
        self.assertEqual(param(modifier,'bInvertActive1').text,'true')
        strings=tree.find('.//hkobject[@class="hkbBehaviorGraphStringData"]')
        names=[v.text for v in param(strings,'variableNames')]
        indices=[int(v.text) for v in tree.findall('.//hkobject[@class="hkbVariableBindingSet"]//hkparam[@name="variableIndex"]')]
        self.assertEqual([names[i] for i in indices],['bAnimationDriven','bGraphDriven'])
    def test_linked_descriptor_has_matching_names_and_explicit_clip_files(self):
        files=['Animations\\Idle.hkx','Animations\\Wave.hkx']
        character,project=pipeline.descriptors(self.templates,'Test',self.profile,files,'TestCore','TestRoot',explicit_files=True)
        validate(character);validate(project)
        strings=character.find('.//hkobject[@class="hkbCharacterStringData"]')
        names=param(param(strings,'animationBundleNameData')[0],'assetNames')
        paths=param(param(strings,'animationBundleFilenameData')[0],'assetNames')
        self.assertEqual([v.text for v in names],files)
        self.assertEqual([v.text for v in paths],files)
        native,_=pipeline.descriptors(self.templates,'Test',self.profile,files,'TestCore','TestRoot')
        native_strings=native.find('.//hkobject[@class="hkbCharacterStringData"]')
        self.assertEqual(len(param(native_strings,'animationBundleFilenameData')),0)
    def test_object_and_field_order_do_not_change_comparison(self):
        tree=self.graph();altered=deepcopy(tree);section=altered.find('hksection')
        for obj in section:obj[:]=list(reversed(list(obj)))
        section[:]=list(reversed(list(section)))
        self.assertEqual(canonical(tree),canonical(altered))
    def test_invalid_local_return_target_is_rejected(self):
        tree=self.graph();block=tree.find('.//hkobject[@class="hkbStateMachineTransitionInfoArray"]')
        set_value(param(block,'transitions')[0],'toStateId',999)
        with self.assertRaisesRegex(ValueError,'Transition targets'):validate(tree)
    def test_dangling_reference_is_rejected(self):
        tree=self.graph();param(tree.find('.//hkobject[@class="hkbBehaviorGraph"]'),'data').text='#missing'
        with self.assertRaises(ValueError):validate(tree)
    def test_state_notification_index_is_checked(self):
        tree=self.graph();param(tree.find('.//hkobject[@class="hkbStateMachineEventPropertyArray"]/hkparam/hkobject'),'id').text='9999'
        with self.assertRaisesRegex(ValueError,'Out-of-range index'):validate(tree)
    def test_roundtrip_checks_driven_and_dynamic_nodes_with_real_packer(self):
        states=deepcopy(self.config['states']);states[0].update(motion='animation_driven',allow_rotation=True);states[2]['dynamic_idle']=True
        tree=build_graph(self.templates,'Driven',states,self.config['events'],self.config['variables'])
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'Driven.xml';save(tree,path)
            report=pipeline.pack_verified(path,{**self.tools,'schemas':self.templates.schemas},Path(temp))
            self.assertTrue(report['semantic_roundtrip']);self.assertEqual(report['pointer_size'],8)
            self.assertEqual(report['classes']['BSIsActiveModifier'],1)
            self.assertEqual(report['classes']['DynamicAnimationTaggingGenerator'],1)
    def test_numeric_payload_change_is_not_hidden_by_normalization(self):
        tree=self.graph();altered=deepcopy(tree)
        param(altered.find('.//hkobject[@class="hkbClipGenerator"]'),'playbackSpeed').text='2'
        self.assertNotEqual(canonical(tree,self.templates.schemas),canonical(altered,self.templates.schemas))
    def test_progress_triggers_do_not_require_rewriting_root_motion_clips(self):
        states=deepcopy(self.config['states']);events=list(self.config['events'])
        for state in states:
            state.update(progress_event='FAP_Progress_'+state['name'],duration=1.0)
            if state['progress_event'] not in events:events.append(state['progress_event'])
        tree=build_graph(self.templates,'Progress',states,events,self.config['variables']);validate(tree)
        self.assertEqual(len(tree.findall('.//hkobject[@class="hkbClipTriggerArray"]')),3)
        absolute=[p for p in tree.findall('.//hkparam[@name="relativeToEndOfClip"]') if p.text=='false']
        self.assertEqual(len(absolute),4)
    def test_completion_trigger_uses_absolute_clip_end_time(self):
        tree=self.graph();events=self.config['events']
        finished=events.index('_FAP_FINISHED_Wave')
        triggers=tree.findall('.//hkobject[@class="hkbClipTriggerArray"]/hkparam/hkobject')
        trigger=next(t for t in triggers if param(param(t,'event')[0],'id').text==str(finished))
        self.assertEqual(param(trigger,'relativeToEndOfClip').text,'false')
        self.assertAlmostEqual(float(param(trigger,'localTime').text),.99)

class InputTests(unittest.TestCase):
    def project(self,edit):
        data=json.loads((ROOT/'examples/behavior-subgraph.json').read_text());edit(data)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'project.json';path.write_text(json.dumps(data));return pipeline.read_project(path)
    def test_test_facing_accepts_zero_and_rejects_invalid_angles(self):
        config,_=self.project(lambda p:p.update(test_yaw_degrees=0));self.assertEqual(config['test_yaw_degrees'],0)
        for value in (True,'north',float('inf')):
            with self.assertRaisesRegex(ValueError,'finite angle'):self.project(lambda p:p.update(test_yaw_degrees=value))
    def test_case_colliding_state_names_rejected(self):
        with self.assertRaises(ValueError):self.project(lambda p:p['states'][1].update(name='idle'))
    def test_reserved_event_rejected(self):
        with self.assertRaises(ValueError):self.project(lambda p:p['states'][1].update(event='FAP_Entered_Idle'))
    def test_builtin_type_change_rejected(self):
        with self.assertRaises(ValueError):self.project(lambda p:p.update(variables={'bGraphDriven':1}))
    def test_overflow_variable_rejected(self):
        with self.assertRaises(ValueError):self.project(lambda p:p.update(variables={'counter':2**40}))
    def test_returning_loop_and_string_boolean_rejected(self):
        for change in ({'loop':True,'return_to':'Idle'},{'loop':'false'}):
            with self.subTest(change=change),self.assertRaises(ValueError):self.project(lambda p:p['states'][1].update(change))
    def test_unsafe_paths_rejected(self):
        for path in ('../escape','C:\\escape','Meshes\\a:stream','\\\\host\\share'):
            with self.subTest(path=path),self.assertRaises(ValueError):pipeline.safe_relative(path)

class RegistrationTests(unittest.TestCase):
    def test_race_preserves_skeleton_and_replaces_both_project_slots_and_subgraph(self):
        fields=[('EDID',zstr('HumanRace')),('FULL',b'\x01\0\0\0'),('DESC',b'\x02\0\0\0'),
            ('ANAM',zstr('skeleton.nif')),('NAM3',b''),('MNAM',b''),('MODL',zstr('OldProject.hkx')),('FNAM',b''),
            ('MODL',zstr('OldProject.hkx')),('NAM4',b'\x55'*4),('SRAC',b'\x11'*4),('SGNM',zstr('OldCore.hkx')),
            ('SAPT',zstr('OldAnimations')),('SRAF',b'\0'*4),('PTOP',struct.pack('<f',1.0))]
        race=Record(b'RACE',0x13746,0,b''.join(sub(k,v) for k,v in fields))
        payload=race_payload(race,'Example','Actors\\Example\\Project.hkx','Actors\\Example\\Behaviors\\Core.hkx')
        values=list(subrecords(payload));d=dict(values)
        self.assertEqual(d[b'ANAM'],zstr('skeleton.nif'));self.assertNotIn(b'SRAC',d)
        self.assertEqual([v for s,v in values if s==b'MODL'],[zstr('Actors\\Example\\Project.hkx')]*2)
        self.assertEqual(d[b'SGNM'],zstr('Actors\\Example\\Behaviors\\Core.hkx'));self.assertEqual(d[b'SRAF'],b'\0'*4)
        self.assertEqual(d[b'RNAM'],struct.pack('<I',0x13746));self.assertEqual(d[b'FULL'],zstr('Example animation probe'))
    def test_unexpected_race_layout_fails_closed(self):
        with self.assertRaises(ValueError):race_payload(Record(b'RACE',0,0,sub('EDID',zstr('Other'))),'Example','Project.hkx','Core.hkx')
    def test_changed_plan_rejected_before_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);path=root/'plan.json';path.write_text(json.dumps({'build':'build.json','build_sha256':'bad','plugin':'plugin.esp','plugin_sha256':'bad',
                'script':'probe.pex','script_sha256':'bad','source_plugin':'source.esp','source_sha256':'bad','source_script_sha256':'bad'}))
            with patch('behavior_registration.checked_build',return_value=(Path('build.json'),{'id':'Demo'})),patch('behavior_registration.digest',return_value='changed'):
                with self.assertRaisesRegex(ValueError,'input changed'):checked_plan(path)

class MetadataTests(unittest.TestCase):
    def test_empty_metadata_does_not_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=coverage(tmp,{'core_relative':'Actors\\Test\\Core.hkx','states':[{'name':'Idle','event':'IdleStart'}]})
            self.assertFalse(result['complete']);self.assertEqual(result['missing_clips'],['Idle'])
    def test_default_clip_only_does_not_pass_multistate_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'Meshes/AnimTextData';(root/'ClipGeneratorData').mkdir(parents=True);(root/'AnimEventInfo').mkdir()
            core='Actors\\Test\\Core.hkx';(root/'ClipGeneratorData/1.txt').write_bytes(b'V4\r\n'+core.encode()+b'\0IdleClip\0')
            (root/'AnimEventInfo/1.txt').write_text('V2\n'+core+'\n0\n')
            result=coverage(tmp,{'core_relative':core,'states':[{'name':'Idle','event':'IdleStart','loop':True},{'name':'Wave','event':'WaveStart','loop':False}]})
            self.assertFalse(result['complete']);self.assertEqual(result['found_clips'],['Idle']);self.assertEqual(result['missing_events'],['WaveStart'])
            self.assertEqual(result['unlisted_loop_events'],['IdleStart'])
    def test_loop_timing_is_optional_but_file_and_binding_are_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'Meshes/AnimTextData'
            for folder in ('ClipGeneratorData','AnimEventInfo','AnimationOffsets','AnimationFileData'):(root/folder).mkdir(parents=True)
            core='Actors\\Test\\Core.hkx';clip='Actors\\Test\\Animations\\Idle.hkx'
            (root/'ClipGeneratorData/1.txt').write_bytes(core.encode()+b'\0IdleClip\0')
            (root/'AnimationOffsets/1.txt').write_bytes(core.encode()+b'\0'+clip[:-4].encode()+b'\0')
            files=root/'AnimationFileData/1.txt';files.write_text(clip+'\n')
            build={'id':'Test','core_relative':core,'states':[{'name':'Idle','event':'IdleStart','filename':'Animations\\Idle.hkx','loop':True}]}
            self.assertTrue(coverage(tmp,build)['complete'])
            files.write_text('Actors\\Test\\Animations\\IdleLong.hkx\n')
            result=coverage(tmp,build);self.assertFalse(result['complete']);self.assertEqual(result['missing_files'],['Idle'])
            files.write_text(clip+'\n');(root/'AnimationOffsets/1.txt').write_bytes(core.encode()+b'\0')
            self.assertEqual(coverage(tmp,build)['missing_bindings'],['Idle'])
    def test_publication_requires_metadata_before_any_writes(self):
        from behavior_registration import install
        with patch('test_session.running_games',return_value=[]),patch('behavior_registration.checked_plan',return_value=({'id':'Demo'},{})),patch('behavior_registration.transact') as transaction:
            with self.assertRaisesRegex(ValueError,'metadata'):install('plan.json')
            transaction.assert_not_called()
    def test_probe_logs_keep_notification_evidence_separate(self):
        from test_session import parse_evidence
        result=parse_evidence('FAPBehaviorProbe[Demo]: accepted = True\nFAPBehaviorProbe[Demo]: ENTERED FAP_Entered_Wave')
        self.assertEqual(len(result['subgraph_events']),2);self.assertFalse(result['visual_playback_verified'])

if __name__=='__main__':unittest.main()
