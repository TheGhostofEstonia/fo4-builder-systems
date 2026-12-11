"""New-anatomy drafts and plain-language native AI; no game or CK launch."""
from copy import deepcopy
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import creature_authoring as C
import creature_bodyparts as B
import native_rig as N
from game_test.plugin_records import Record,records,packed,sub,zstr


def rig():
    return dict(bones=['Origin','Beast:Body','Beast:Skull','Beast:Foot'],parents=[-1,0,1,1],
        reference_pose=[dict(translation=p,rotation=[0,0,0,1],scale=[1,1,1])
                        for p in ([0,0,0],[0,0,40],[0,15,5],[10,-10,-35])])


def template():
    fields=[(b'EDID',zstr('NativeBodyParts')),(b'MODL',zstr('Actors\\Molerat\\Skeleton.nif'))]
    for role,name in [(0,'OldPelvis'),(1,'OldHead'),(18,'OldRoot')]:
        raw=bytearray(101);struct.pack_into('<f',raw,0,1. if role==0 else 2.)
        raw[64]=255;raw[65]=role;raw[66]=50;raw[71]=50;raw[78]=role+3
        fields.extend([(b'BPTN',struct.pack('<I',123)),(b'BPNN',zstr(name)),(b'BPNT',zstr(name)),
            (b'BPND',bytes(raw)),(b'NAM1',zstr('OldGore.nif')),(b'NAM4',zstr('OldBone')),
            (b'ENAM',zstr(name)),(b'FNAM',zstr(name)),(b'DNAM',zstr('OldSpine'))])
    return Record(b'BPTD',0x2aa8f,0,b''.join(sub(s,v) for s,v in fields))


class AuthoringTests(unittest.TestCase):
    def setUp(self):
        self.lookup={int(v,16):Record(b'AVIF',int(v,16),0,sub('EDID',zstr(k))) for k,v in C.STAT_FIELDS.items()}
        self.lookup[0x106c2f]=Record(b'FACT',0x106c2f,0,sub('EDID',zstr('PlayerEnemyFaction')))
        self.lookup[123]=Record(b'PACK',123,0,sub('EDID',zstr('EditorLocationSandbox')))

    def test_ai_profile_replaces_only_owned_fields_and_preserves_source(self):
        value=dict(ai={'aggression':3},factions=[{'form_id':'00106C2F','rank':1}],
                   packages=['0000007B'],spells=['00000100'],future={'untouched':True})
        before=deepcopy(value)
        actual=C.apply_ai_profile(value,'timid',self.lookup)
        self.assertEqual(actual['factions'],[]);self.assertEqual(actual['ai']['confidence'],0)
        self.assertEqual(actual['packages'],value['packages']);self.assertEqual(actual['future'],value['future'])
        self.assertEqual(value,before)
        hostile=C.apply_ai_profile(value,'hostile',self.lookup)
        self.assertEqual(hostile['factions'],[{'form_id':'00106C2F','rank':0}])
        self.assertEqual(hostile['ai']['aggression'],2)

    def test_ai_profile_requires_actual_typed_hostility_faction(self):
        with self.assertRaisesRegex(ValueError,'FACT'):C.apply_ai_profile({},'hostile',{})
        with self.assertRaises(ValueError):C.apply_ai_profile({},'territorial',self.lookup)
        rows=C.ai_profiles();rows[0]['changed_fields'].clear()
        self.assertEqual(C.ai_profiles()[0]['changed_fields'],['ai','factions'])

    def test_stats_merge_remove_and_inherit_without_dropping_other_data(self):
        value={'actor_values':[{'form_id':'0x2d4','value':30},{'form_id':'000002DF','value':7}], 'spells':[]}
        actual=C.set_actor_stat(value,'health',120,self.lookup)
        self.assertEqual(C.actor_stats(actual),dict(health=120,damage=7,speed=None))
        self.assertEqual(C.actor_stats(value)['health'],30)
        actual=C.set_actor_stat(actual,'health',None,self.lookup)
        self.assertEqual(C.actor_stats(actual),dict(health=None,damage=7,speed=None))
        self.assertEqual(actual['spells'],[])

    def test_ambiguous_or_invalid_stats_refused(self):
        for number in (True,float('nan'),float('inf'),-1,0):
            with self.subTest(number=number),self.assertRaises(ValueError):C.set_actor_stat({},'health',number,self.lookup)
        with self.assertRaises(ValueError):C.actor_stats({'actor_values':[{'form_id':'000002D4','value':1}]*2})
        with self.assertRaises(ValueError):C.set_actor_stat({},'unknown',1,self.lookup)
        self.assertEqual(C.actor_stats(C.set_actor_stat({},'damage',0,self.lookup))['damage'],0)

    def test_record_picker_filters_type_name_and_bounds(self):
        row=C.attachment_catalog('packages','sandbox',lookup=self.lookup)[0]
        self.assertEqual(row['form_id'],'0000007B');self.assertEqual(row['signature'],'PACK')
        self.assertEqual(C.attachment_catalog('FACT','106C2F',lookup=self.lookup)[0]['editor_id'],'PlayerEnemyFaction')
        self.assertEqual(C.attachment_catalog('packages','enemy',lookup=self.lookup),[])
        for args in [('RACE','',100),('packages','x\0',100),('packages','',501)]:
            with self.assertRaises(ValueError):C.attachment_catalog(*args,lookup=self.lookup)

    def test_quickstart_is_an_ordinary_unsaved_document(self):
        with patch.object(C,'_lookup',return_value=self.lookup):
            result=C.quickstart_config('NewBeast','New Beast')
        self.assertEqual(result['behavior'],'behavior/creature-behavior.json')
        self.assertEqual(result['physics'],'physics.json')
        self.assertEqual(result['data']['race_spells'],[]);self.assertIsNone(result['data']['attack_spell'])
        self.assertEqual(result['data']['factions'],[]);self.assertEqual(C.actor_stats(result['data'])['health'],100)
        self.assertEqual(result['donor']['npc'],'0001D966')
        for name in ('','../Beast','4Beast'):
            with self.assertRaises(ValueError):C.quickstart_config(name)


class NewAnatomyTests(unittest.TestCase):
    def test_unrelated_four_bone_draft_has_no_ground_root_body(self):
        value=rig();before=deepcopy(value);result=N.generic_spec(value,head='Beast:Skull',mass=12)
        self.assertEqual(value,before)
        self.assertEqual([row['bone'] for row in result['bodies']],value['bones'][1:])
        self.assertEqual([row['parent'] for row in result['bodies']],[None,'Beast:Body','Beast:Body'])
        self.assertEqual([row['body_part'] for row in result['bodies']],[2,1,2])
        self.assertAlmostEqual(sum(row['mass'] for row in result['bodies']),12)
        self.assertEqual(N.physics_spec(result,N.profile(value)),result)
        self.assertGreaterEqual(result['controller']['height'],2*result['controller']['radius'])

    def test_auto_draft_ignores_separate_root_helper_branch(self):
        value=rig();value['bones'].append('CameraHelper');value['parents'].append(0)
        value['reference_pose'].append(dict(translation=[5000,5000,5000],rotation=[0,0,0,1],scale=[1,1,1]))
        result=N.generic_spec(value,head='Beast:Skull')
        self.assertNotIn('CameraHelper',[row['bone'] for row in result['bodies']])
        self.assertLess(result['controller']['radius'],50)

    def test_explicit_bones_find_nearest_selected_ancestor(self):
        result=N.generic_spec(rig(),['Beast:Body','Beast:Foot'])
        self.assertEqual(result['bodies'][1]['parent'],'Beast:Body')
        for selected in ([],['NotABone'],['Beast:Body']*2,['Beast:Skull','Beast:Body'],['Beast:Skull','Beast:Foot']):
            with self.subTest(selected=selected),self.assertRaises(ValueError):N.generic_spec(rig(),selected)
        with self.assertRaises(ValueError):N.generic_spec(rig(),head='beast:skull')
        with self.assertRaises(ValueError):N.generic_spec(rig(),head='Beast:Body')

    def test_bodyparts_target_current_namespace_and_independent_part_enums(self):
        value=rig();physics=N.generic_spec(value,head='Beast:Skull')
        result=B.author(template(),'NewBeast',r'Actors\newbeast\Skeleton.nif',value,physics)
        parts=B.inspect(result)['parts']
        self.assertEqual([row['bone'] for row in parts],['Beast:Body','Beast:Skull','Origin'])
        self.assertEqual([row['part_type'] for row in parts],[0,1,18])  # Havok tags are2/1.
        self.assertEqual([row['segment'] for row in parts],[0,0,0])
        for sig,raw in result.subs():
            if sig in B.BONE_FIELDS:self.assertIn(B._string(raw),value['bones'])
            if sig==b'DNAM':self.assertEqual(raw,b'\0')
        self.assertNotIn(b'Old',result.payload)

    def test_bodyparts_segments_come_from_export_not_filter_tag(self):
        value=rig();physics=N.generic_spec(value,head='Beast:Skull')
        parts=B.inspect(B.author(template(),'NewBeast',r'Actors\new\Skeleton.nif',value,physics,segments={0,1,2}))['parts']
        self.assertEqual([row['segment'] for row in parts],[0,1,0])
        parts=B.inspect(B.author(template(),'NewBeast',r'Actors\new\Skeleton.nif',value,physics,segments={5}))['parts']
        self.assertEqual([row['segment'] for row in parts],[5,5,5])

    def test_native_root_role_targets_actual_animation_root_without_a_physics_body(self):
        value=rig();value['bones'][0]='Creature:MotionOrigin'
        physics=N.generic_spec(value,head='Beast:Skull')
        self.assertNotIn(value['bones'][0],[body['bone'] for body in physics['bodies']])
        result=B.author(template(),'NewBeast',r'Actors\new\Skeleton.nif',value,physics)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'BodyParts.esp';path.write_bytes(packed(result));readback=list(records(path))
        self.assertEqual(readback[0].payload,result.payload)
        parts=B.inspect(readback[0])['parts'];self.assertEqual([p['part_type'] for p in parts],[0,1,18])
        self.assertEqual(parts[-1]['bone'],'Creature:MotionOrigin')
        self.assertEqual(parts[-1]['vats_target'],'Creature:MotionOrigin')
        fields=readback[0].subs();start=max(i for i,(sig,raw) in enumerate(fields) if sig==b'BPTN')
        self.assertTrue(all(B._string(raw)=='Creature:MotionOrigin' for sig,raw in fields[start:] if sig in B.BONE_FIELDS))
        self.assertEqual(B.inspect(result)['gore'],'disabled; no custom gore assets authored')

    def test_authored_bodyparts_require_a_real_native_root_template(self):
        source=template();fields=source.subs();root_start=max(i for i,(sig,raw) in enumerate(fields) if sig==b'BPTN')
        source=Record(source.signature,source.form_id,source.flags,b''.join(sub(k,v) for k,v in fields[:root_start]),source.tail)
        value=rig();physics=N.generic_spec(value,head='Beast:Skull')
        with self.assertRaisesRegex(ValueError,'native Root'):B.author(source,'NewBeast','Skeleton.nif',value,physics)

    def test_bodyparts_reject_bad_segments_names_and_paths(self):
        value=rig();physics=N.generic_spec(value)
        for segments in ([],[-1],[256],[True],['0']):
            with self.subTest(segments=segments),self.assertRaises(ValueError):B.author(template(),'Beast','Skeleton.nif',value,physics,segments)
        for path in ('../Skeleton.nif','C:\\Skeleton.nif','Skeleton.hkx'):
            with self.assertRaises(ValueError):B.author(template(),'Beast',path,value,physics)
        broken=deepcopy(value);broken['bones'][2]='beast:body'
        with self.assertRaises(ValueError):N.generic_spec(broken)
        changed=deepcopy(physics);changed['bodies'][0]['bone']='WrongBone'
        with self.assertRaises(ValueError):B.author(template(),'Beast','Skeleton.nif',value,changed)


if __name__=='__main__':unittest.main()
