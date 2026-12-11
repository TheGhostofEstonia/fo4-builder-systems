"""Real arbitrary-bone clips, native graph compilation and fail-closed receipts."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import threading
import unittest

import creature_behavior as C
from behavior_pipeline import tools_config,pack_verified
from behavior_xml import Templates,creature_graphs,param,save,validate
from installation import digest
from root_motion import read_root_motion,replace_reference_samples
from validate_hkx import load_reader


def rig():
    return dict(bones=['CreatureOrigin','Body'],parents=[-1,0],reference_pose=[
        dict(translation=[0.,0.,0.],rotation=[0.,0.,0.,1.],scale=[1.,1.,1.]),
        dict(translation=[0.,0.,10.],rotation=[0.,0.,0.,1.],scale=[1.,1.,1.])])


def animation(path,travel=0.):
    reader=load_reader();profile=rig();tracks=[]
    for pose in profile['reference_pose']:
        tracks.append(reader.TrackData(translations=[list(pose['translation']) for _ in range(31)],rotations=[list(pose['rotation']) for _ in range(31)],scales=[[1.,1.,1.] for _ in range(31)]))
    clip=reader.AnimationData(duration=1.,num_frames=31,num_tracks=2,bone_names=profile['bones'],tracks=tracks,track_to_bone_indices=[0,1],original_skeleton_name='CreatureOrigin')
    reader.write_fo4_animation(str(path),clip)
    if travel:replace_reference_samples(path,[[0.,travel*i/30,0.,0.] for i in range(31)])
    return path


class InputTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.path=self.root/'behavior.json'
        self.spec=dict(kind='creature_behavior',version=1,clips=[dict(id='Idle',role='idle',source='idle.hkx')])
    def put(self,value=None):
        self.path.write_text(json.dumps(self.spec if value is None else value));return self.path
    def test_editor_parser_resolves_missing_sources_without_pretending_check_passed(self):
        self.put();self.assertEqual(C.read_spec(self.path)['clips'][0]['source'],str(self.root/'idle.hkx'))
        report=C.check(self.path,rig());self.assertFalse(report['ok']);self.assertIn('missing',report['errors'][0])
    def test_unknown_duplicate_and_reserved_attack_settings_are_rejected(self):
        cases=[]
        value=deepcopy(self.spec);value['clips'].append(dict(id='idle',role='walk',source='walk.fbx'));cases.append(value)
        value=deepcopy(self.spec);value['clips'].append(dict(id='Bite',role='attack',source='bite.fbx',event='Ragdoll'));cases.append(value)
        value=deepcopy(self.spec);value['clips'][0]['hit_time']=.3;cases.append(value)
        value=deepcopy(self.spec);value['extra']=True;cases.append(value)
        value=deepcopy(self.spec);value['clips'][0]['role']='walk';cases.append(value)
        for value in cases:
            with self.subTest(value=value),self.assertRaises(ValueError):C.read_spec(self.put(value))
    def test_sources_include_event_sidecars_and_no_generated_paths(self):
        self.put();clip=animation(self.root/'idle.hkx');sidecar=clip.with_suffix('.annotations.json');sidecar.write_text('{}')
        self.assertEqual(set(C.sources(self.path)),{self.path,clip,sidecar})
    def test_in_place_walk_is_rejected_by_actual_motion_readback(self):
        bundle=self.root/'actor';(bundle/'Animations').mkdir(parents=True);animation(bundle/'Animations/Idle.hkx');animation(bundle/'Animations/Walk.hkx')
        spec=dict(clips=[dict(id='Idle',role='idle'),dict(id='Walk',role='walk')])
        with self.assertRaisesRegex(ValueError,'Root travel'):C._states(spec,bundle,rig())
    def test_hit_time_rewrites_only_events_and_preserves_root_curve_and_pose(self):
        path=animation(self.root/'bite.hkx',10.);reader=load_reader();before=reader.load_fo4_animation(str(path));motion=read_root_motion(path)
        C._attack_events(path,dict(id='Bite',hit_time=.4));after=reader.load_fo4_animation(str(path))
        self.assertEqual(read_root_motion(path),motion)
        self.assertEqual([t.translations for t in before.tracks],[t.translations for t in after.tracks])
        self.assertEqual([t.rotations for t in before.tracks],[t.rotations for t in after.tracks])
        self.assertEqual([a.time for a in after.annotations if a.text=='HitFrame'],[.4000000059604645])
        with self.assertRaisesRegex(ValueError,'precede'):C._attack_events(path,dict(id='Bite',hit_time=1.))
    def test_cancelled_build_has_no_output_or_native_side_effects(self):
        self.put();animation(self.root/'idle.hkx');profile=self.root/'profile.json';profile.write_text(json.dumps(rig()))
        stop=threading.Event();stop.set();output=self.root/'out'
        with self.assertRaises(InterruptedError):C.build(self.path,profile,self.root/'absent-physics.json',self.root/'absent-native.json','Test',output,stop=stop)
        self.assertFalse(output.exists())


class GraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools=tools_config();cls.templates=Templates(cls.tools['resources'],cls.tools['jar'])
    def states(self):
        return [dict(id=name,role=role,filename='Animations\\'+name+'.hkx',duration=1.,event='meleeStart_1')
            for name,role in [('Idle','idle'),('Walk','walk'),('Run','run'),('Bite','attack'),('Death','death')]]
    def test_native_movement_attack_and_ragdoll_events_with_no_bone_indices(self):
        graphs=creature_graphs(self.templates,'Novel',self.states())
        for name in ('root','core'):validate(graphs[name])
        root=graphs['root'];core=graphs['core']
        swap=root.find('.//hkobject[@class="BSBehaviorGraphSwapGenerator"]')
        self.assertIsNotNone(swap)
        self.assertEqual(param(swap,'userData').text,'1')
        self.assertEqual(param(swap,'pDefaultGenerator').text,'null')
        self.assertIsNone(root.find('.//hkobject[@class="hkbBehaviorReferenceGenerator"]'))
        self.assertIsNotNone(root.find('.//hkobject[@class="hkbPoweredRagdollControlsModifier"]'))
        self.assertEqual(param(root.find('.//hkobject[@class="hkbBoneIndexArray"]'),'boneIndices').text,'')
        for event in ('MoveStart','MoveStop','startWalk','startRun','Ragdoll','RagdollInstant','RemoveCharacterControllerFromWorld','AddRagdollToWorld','meleeStart_1'):
            self.assertIn(event,graphs['events'])
        starts=[p.text for p in core.findall('.//hkparam[@name="memberPath"]')]
        self.assertIn('startStateId',starts);self.assertIn('playbackSpeed',starts)
        native_edges={graphs['events'][int(param(t,'eventId').text)]:int(param(t,'flags').text)
            for t in root.findall('.//hkobject[@class="hkbStateMachineTransitionInfoArray"]/hkparam/hkobject')}
        self.assertEqual(native_edges['Ragdoll'],3584)
        movement_edges=[t for t in core.findall('.//hkobject[@class="hkbStateMachineTransitionInfoArray"]/hkparam/hkobject')
            if graphs['events'][int(param(t,'eventId').text)]=='MoveStart']
        self.assertEqual(int(param(movement_edges[0],'flags').text),2048)
        self.assertTrue(graphs['variables']['bGraphDriven'])
        objects={o.get('name'):o for o in core.findall('./hksection/hkobject')}
        self.assertFalse(graphs['variables']['bAnimationDriven'])
    def test_drive_mode_survives_locomotion_and_combat_crossfade_deactivation(self):
        graphs=creature_graphs(self.templates,'NaturalWeapons',self.states())
        objects={o.get('name'):o for o in graphs['core'].findall('./hksection/hkobject')}
        variables=list(graphs['variables']);writers={}
        for key,item in objects.items():
            if item.get('class')!='BSIsActiveModifier':continue
            binding=objects[param(item,'variableBindingSet').text]
            for row in param(binding,'bindings'):
                variable=variables[int(param(row,'variableIndex').text)]
                inverted=param(item,'bInvertActive'+param(row,'memberPath').text[-1]).text=='true'
                writers.setdefault(key,{})[variable]=not inverted
        # A transition deactivates the previous clip after activating the next
        # during its blend. Neither normal branch may take ownership of drive
        # booleans, so either callback order retains native locomotion defaults.
        def subtree(key):
            if key not in objects:return set()
            item=objects[key];result={key}
            for member in item.findall('hkparam'):
                if member.get('name') in ('generator','modifier','states'):
                    for ref in (member.text or '').split():result.update(subtree(ref))
            return result
        normal=[o for o in objects.values() if o.get('class')=='hkbStateMachine' and param(o,'name').text in ('NonCombatLocomotion','CombatLocomotion')]
        self.assertEqual(len(normal),2)
        drive={'bGraphDriven','bAnimationDriven','bAllowRotation'}
        for branch in normal:
            self.assertFalse({v for key in subtree(branch.get('name')) for v in writers.get(key,{})}&drive)
        self.assertFalse(any('bGraphDriven' in fields for fields in writers.values()))
        special=[fields for fields in writers.values() if 'bAnimationDriven' in fields]
        self.assertEqual(special,[{'bAnimationDriven':True,'bAllowRotation':True}])
        mode={k:graphs['variables'][k] for k in drive}
        active=special[0]
        mode.update({k:v for k,v in active.items() if k in drive})
        self.assertTrue(mode['bAnimationDriven'])
        mode.update({k:not v for k,v in active.items() if k in drive})
        self.assertEqual(mode,{k:graphs['variables'][k] for k in drive})
        # Readiness has one positive owner, active only beneath the Combat
        # Locomotion action. Leaving for attack, sheath or death resets it.
        ready=[key for key,fields in writers.items() if 'IsAttackReady' in fields]
        self.assertEqual(len(ready),1)
        self.assertTrue(writers[ready[0]]['IsAttackReady'])
        action_nodes={param(o,'name').text:o for o in objects.values() if o.get('class')=='hkbStateMachineStateInfo'}
        self.assertIn(ready[0],subtree(param(action_nodes['Locomotion'],'generator').text))
        for name in ('NonCombat','Bite'):
            self.assertNotIn(ready[0],subtree(param(action_nodes[name],'generator').text))
        self.assertFalse(graphs['variables']['IsAttackReady'])
    def test_special_to_special_blends_retain_one_motion_modifier_with_distinct_clips(self):
        states=self.states()+[dict(id='Claw',role='attack',filename='Animations\\Claw.hkx',duration=1.,event='meleeStart_2'),
            dict(id='Pivot',role='turn_left',filename='Animations\\Pivot.hkx',duration=1.,moving=True)]
        graphs=creature_graphs(self.templates,'MultipleSpecials',states);core=graphs['core']
        objects={o.get('name'):o for o in core.findall('./hksection/hkobject')}
        animation_index=list(graphs['variables']).index('bAnimationDriven')
        motion=[]
        for key,item in objects.items():
            if item.get('class')!='BSIsActiveModifier':continue
            rows=param(objects[param(item,'variableBindingSet').text],'bindings')
            if any(int(param(row,'variableIndex').text)==animation_index for row in rows):motion.append(key)
        self.assertEqual(len(motion),1)
        wrappers=[item for item in objects.values() if item.get('class')=='hkbModifierGenerator' and param(item,'modifier').text==motion[0]]
        self.assertEqual(len(wrappers),4)  # Two attacks and separate calm/combat turn clips.
        clips=[param(item,'generator').text for item in wrappers]
        self.assertEqual(len(set(clips)),4)
        self.assertEqual(sorted(param(objects[key],'name').text for key in clips),['BiteClip','ClawClip','CombatPivotClip','NonCombatPivotClip'])
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'shared-special.xml';save(core,path)
            self.assertTrue(pack_verified(path,{**self.tools,'schemas':self.templates.schemas},Path(tmp))['semantic_roundtrip'])
    def test_native_root_and_core_roundtrip_through_actual_packer(self):
        graphs=creature_graphs(self.templates,'Novel',self.states())
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('root','core'):
                path=Path(tmp)/(name+'.xml');save(graphs[name],path)
                self.assertTrue(pack_verified(path,{**self.tools,'schemas':self.templates.schemas},Path(tmp))['semantic_roundtrip'])
    def test_native_draw_sheath_lifecycle_reports_combat_state_and_equipped_notifications(self):
        graphs=creature_graphs(self.templates,'NaturalWeapons',self.states())
        core=graphs['core'];objects={o.get('name'):o for o in core.findall('./hksection/hkobject')}
        lifecycle=next(o for o in objects.values() if o.get('class')=='hkbStateMachine' and param(o,'name').text=='CombatLifecycle')
        self.assertEqual(int(param(lifecycle,'syncVariableIndex').text),list(graphs['variables']).index('iCombatState'))
        states=[objects[key] for key in param(lifecycle,'states').text.split()]
        self.assertEqual([(param(s,'name').text,int(param(s,'stateId').text)) for s in states],[('NonCombat',0),('Combat',1)])
        def notifications(state):
            block=objects[param(state,'enterNotifyEvents').text]
            return [graphs['events'][int(param(row,'id').text)] for row in param(block,'events')]
        self.assertEqual(notifications(states[0]),['weaponSheathe','DisableBumper'])
        self.assertEqual(notifications(states[1]),['weaponDraw','EnableBumper'])
        for state,event,target in ((states[0],'weapEquip',1),(states[1],'weapUnequip',0)):
            edges=param(objects[param(state,'transitions').text],'transitions')
            self.assertEqual([(graphs['events'][int(param(e,'eventId').text)],int(param(e,'toStateId').text)) for e in edges],[(event,target)])
        self.assertIsNotNone(next(o for o in objects.values() if o.get('class')=='BSIsActiveModifier' and param(o,'name').text=='NativeEquipmentGate'))
        forward=next(o for o in objects.values() if o.get('class')=='hkbStateMachine' and param(o,'name').text=='CombatForwardMotion')
        edge=param(objects[param(forward,'wildcardTransitions').text],'transitions')[0]
        self.assertEqual(graphs['events'][int(param(edge,'eventId').text)],'moveForward')
    def test_stationary_non_combat_graph_is_complete_and_reachable(self):
        graphs=creature_graphs(self.templates,'Stationary',self.states()[:1])
        self.assertEqual(validate(graphs['core'])['classes']['hkbClipGenerator'],2)
        self.assertEqual(validate(graphs['root'])['classes']['hkbStateMachineStateInfo'],2)
    def test_combat_blend_branches_do_not_share_live_generators(self):
        graph=creature_graphs(self.templates,'NaturalWeapons',self.states())['core']
        objects={o.get('name'):o for o in graph.findall('./hksection/hkobject')}
        lifecycle=next(o for o in objects.values() if o.get('class')=='hkbStateMachine' and param(o,'name').text=='CombatLifecycle')
        states=[objects[key] for key in param(lifecycle,'states').text.split()]
        def generators(start):
            visited=set();pending=[start];result=set()
            while pending:
                key=pending.pop()
                if key in visited or key not in objects:continue
                visited.add(key);item=objects[key];kind=item.get('class','')
                if kind.endswith('Generator') or kind=='hkbStateMachine':result.add(key)
                pending.extend(token for node in item.iter('hkparam') for token in (node.text or '').split() if token in objects)
            return result
        self.assertFalse(generators(param(states[0],'generator').text)&generators(param(states[1],'generator').text))
        names=[param(o,'name').text for o in objects.values() if o.get('class')=='hkbClipGenerator']
        self.assertEqual(len(names),len(set(names)))


class NativeBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from native_rig import build
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name);root=cls.root
        cls.profile=root/'profile.json';cls.profile.write_text(json.dumps(rig()))
        cls.physics=root/'physics.json';cls.physics.write_text(json.dumps(dict(kind='creature_physics',version=1,
            controller=dict(radius=5.,height=20.,center=[0.,0.,10.]),bodies=[dict(bone='Body',parent=None,end='Body',radius=4.,mass=2.,joint=dict(type='ragdoll',twist=[-.2,.2],cone=.5,plane=[-.2,.2]))])))
        build(cls.profile,cls.physics,root/'native')
        for name,travel in [('Idle',0.),('Walk',80.),('Bite',0.)]:animation(root/(name+'.hkx'),travel)
        cls.spec=root/'behavior.json';cls.spec.write_text(json.dumps(dict(kind='creature_behavior',version=1,clips=[
            dict(id='Idle',role='idle',source='Idle.hkx'),dict(id='Walk',role='walk',source='Walk.hkx'),
            dict(id='Bite',role='attack',source='Bite.hkx',event='meleeStart_1',hit_time=.4)])))
        cls.report=C.build(cls.spec,cls.profile,cls.physics,root/'native/native-rig.json','fapc_novel',root/'authored',emit=lambda _:None)
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_unrelated_two_bone_rig_builds_native_character_core_and_ragdoll_root(self):
        report=C.verify(self.report);self.assertTrue(report['ok']);self.assertFalse(report['gameplay_verified'])
        self.assertEqual(len(report['runtime_files']),9)
        self.assertEqual(report['attacks'][0]['event'],'meleeStart_1')
        self.assertEqual(report['project_relative'],'Actors\\fapc_novel\\fapc_novelProject.hkx')
    def test_re_pinned_event_contract_tamper_is_rejected(self):
        path=Path(self.report['report']);before=path.read_bytes()
        try:
            report=json.loads(before);report['attacks'][0]['event']='meleeGodMode';path.write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError,'attacks contract'):C.verify(path)
        finally:path.write_bytes(before)
    def test_changed_authoring_source_is_rejected(self):
        before=self.spec.read_bytes()
        try:
            self.spec.write_bytes(before+b' ')
            with self.assertRaisesRegex(ValueError,'input changed'):C.verify(self.report)
        finally:self.spec.write_bytes(before)


if __name__=='__main__':unittest.main()
