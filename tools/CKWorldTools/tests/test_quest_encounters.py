import copy
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import quest_native as q
import quest_contacts as c
from quest_encounters import hunt
from quest_native_records import Record, TAIL, sub, records, inspect_plugin


class EncounterTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/'projects/QuestGraphExamples/NativeWorkflow'
        self.old=q.read_json(root/'blueprint-v2.json')
        self.spec=q.read_json(root/'hunt-bridge-raiders.json')
        self.b=hunt(self.old,self.spec)

    def test_recipe_is_repeatable_and_keeps_old_identities(self):
        self.assertEqual(self.b,hunt(self.b,self.spec))
        self.assertEqual(self.old['aliases'],self.b['aliases'])
        self.assertEqual(self.b['contacts'][0]['local_id'],self.old['contacts'][0]['local_id'])
        self.assertEqual([d['local_id'] for d in self.b['contacts'][0]['dialogues']],[0x813,0x814])
        changed=copy.deepcopy(self.spec);changed['actors'][0]['local_id']=0x890
        with self.assertRaisesRegex(ValueError,'stable'):hunt(self.b,changed)

    def test_native_stage_objective_alias_and_script_links(self):
        plan,fragment,aliases,sources=q.scripts_for(self.b)
        self.assertEqual(set(aliases),{0,2,3,4})
        self.assertEqual({f['stage'] for f in fragment['fragments']},{10,20,30,40,100})
        self.assertEqual(next(o for o in plan['objectives'] if o['index']==30)['targets'],[2,3,4])
        for alias in plan['aliases'][2:]:self.assertTrue(alias['allow_dead'])
        for alias in (2,3,4):
            script=sources[aliases[alias][0]['name']]
            self.assertIn('Event OnDeath(Actor akKiller)',script)
            self.assertIn('Event OnLoad()',script)
            library = fragment['name'][:-2] + '_G'
            self.assertIn(library+'.CKWTCheck_BridgeRaiders(GetOwningQuest())',script)
            self.assertNotIn(fragment['name'],script)
        self.assertIn('Function CKWTCheck_BridgeRaiders(Quest q) Global',sources[library])
        self.assertIn(library+'.CKWTCheck_BridgeRaiders(Self)',sources[fragment['name']])
        for alias in (2,3,4):
            self.assertIn(f'q.GetAlias({alias}) as ReferenceAlias',sources[library])
            self.assertIn(f'!actor{alias}.IsDead()',sources[library])
        with tempfile.TemporaryDirectory() as d:
            # Native VMAD is independently decoded, including all event aliases.
            p=Path(d)/plan['plugin'];raw=q.build_plugin(plan,fragment,aliases)
            # Add the placed records needed by strict readback of local aliases.
            from quest_native_records import packed,group
            extra=b''.join(packed(Record(b'ACHR',a['fill']['form'],0x400,sub('EDID',(a['name']+'Ref\0').encode()),TAIL)) for a in plan['aliases'] if a['id']!=0)
            p.write_bytes(raw+group(b'ACHR',0,extra));actual=inspect_plugin(p)
            self.assertEqual(set(actual['alias_scripts']),{0,2,3,4})
            for alias in (2,3,4):self.assertEqual(actual['native']['alias_flags'][alias],16)

    def test_reset_clears_reward_claim_and_stale_calls_cannot_claim_again(self):
        _, fragment, _, sources = q.scripts_for(self.b)
        source = sources[fragment['name']]
        reset = source.split('Event OnReset()', 1)[1].split('EndEvent', 1)[0]
        self.assertIn('CKWTRewardGeneration += 1', reset)
        self.assertIn('CKWTReward_100Paid = False', reset)
        reward = source.split('Function CKWTReward_100()', 1)[1].split('EndFunction', 1)[0]
        self.assertLess(reward.index('GetStageDone(40)'), reward.index('If generation == CKWTRewardGeneration'))
        claim = reward.split('If generation == CKWTRewardGeneration', 1)[1].split('CKWTReward_100Paid = True', 1)[0]
        self.assertIn('!CKWTReward_100Paid', claim)
        self.assertNotIn('(', claim)  # No native call may separate the guard and claim.
        self.assertEqual(reward.count('If generation == CKWTRewardGeneration'), 2)

    def test_validation_blocks_collisions_missing_members_and_bad_rewards(self):
        mutations=[lambda b:b['actors'][0].update(local_id=0x814),
                   lambda b:b['actors'][0].update(alias=1),
                   lambda b:b['actors'][0].update(offset=[float('inf'),0,0]),
                   lambda b:b['kill_groups'][0].update(aliases=[]),
                   lambda b:b['kill_groups'][0].update(aliases=[2,2]),
                   lambda b:b['kill_groups'][0].update(aliases=[1]),
                   lambda b:b['kill_groups'][0].update(stage=30),
                   lambda b:b['rewards'][0].update(caps=-1),
                   lambda b:b['rewards'][0].update(xp=True),
                   lambda b:b['events'].append(dict(alias=2,event='OnDeath',requires_stage=30,stage=40)),
                   lambda b:b['contacts'][0]['dialogues'][1].update(requires_stage=20)]
        for mutate in mutations:
            b=copy.deepcopy(self.b);mutate(b)
            with self.subTest(mutation=mutate),self.assertRaises(ValueError):q.scripts_for(b)

    def test_multiple_infos_and_enemies_share_one_world_cell(self):
        def rec(sig,fid,fields,flags=0,groups=()):return Record(sig,fid,flags,b''.join(sub(k,v) for k,v in fields),TAIL,groups)
        face=rec(b'NPC_',0x24A030,[(b'EDID',b'Donor\0'),(b'ACBS',struct.pack('<I',1)+b'\0'*16),(b'OBND',b'\0'*12),(b'VTCK',c.u(5)),(b'RNAM',c.u(6)),(b'CNAM',c.u(7))])
        enemy=rec(b'NPC_',0x3183A,[(b'EDID',b'Enemy\0'),(b'ACBS',struct.pack('<I',24)+b'\0'*16),(b'VTCK',c.u(5)),(b'FULL',c.u(100)),(b'SNAM',c.u(22)+b'\0'),(b'CNTO',c.u(23)+c.u(1))])
        groups=((c.u(60).hex(),1),(c.u(4).hex(),6),(c.u(4).hex(),8))
        anchors=[rec(b'REFR',fid,[(b'EDID',b'Anchor\0'),(b'DATA',struct.pack('<6f',-74784,81694,7572,0,0,1))],0x400,groups) for fid in (0x4BE7A,0x118097)]
        responses=[rec(b'INFO',fid,[(b'TRDA',b'\0'*20)]) for fid in (0x76AB0,0x52209)]
        found=[face,enemy,*anchors,*responses,rec(b'VTYP',5,[(b'EDID',b'FemaleEvenToned\0')]),rec(b'WRLD',60,[(b'EDID',b'Commonwealth\0')]),rec(b'CELL',4,[(b'DATA',b'\2\0')],0x400)]
        voices={f'sound/voice/fallout4.esm/femaleeventoned/{r.form_id:08x}_0.fuz' for r in responses}
        plan,f,a,_=q.scripts_for(self.b)
        with patch.object(c,'records',return_value=iter(found)),patch.object(c,'voice_files',return_value=voices):raw,_=q.assembled(self.b,plan,f,a)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/plan['plugin'];p.write_bytes(raw);rr=list(records(p));actual=inspect_plugin(p)
        self.assertEqual(len([r for r in rr if r.signature==b'WRLD']),1)
        self.assertEqual(len([r for r in rr if r.signature==b'CELL']),1)
        self.assertEqual(len([r for r in rr if r.signature==b'ACHR']),4)
        header=struct.unpack('<fII',dict(rr[0].subs())[b'HEDR'])
        self.assertEqual(header[1:],(len(rr)-1,0x826))
        quest_index=next(i for i,r in enumerate(rr) if r.signature==b'QUST')
        self.assertTrue(all(i<quest_index for i,r in enumerate(rr) if r.signature in (b'NPC_',b'ACHR')))
        infos={r.form_id:dict(r.subs()) for r in rr if r.signature==b'INFO'}
        self.assertEqual(infos[0x01000813][b'TIQS'],struct.pack('<HH',65535,30))
        self.assertEqual(infos[0x01000814][b'TIQS'],struct.pack('<HH',65535,100))
        self.assertEqual(dict(next(r for r in rr if r.signature==b'DIAL').subs())[b'TIFC'],c.u(2))
        for r in rr:
            if r.signature==b'NPC_' and r.form_id>=0x01000820:
                fields=dict(r.subs());flags=struct.unpack_from('<I',fields[b'ACBS'])[0]
                self.assertEqual(flags & (8|2|0x800),0)
                self.assertEqual(fields[b'TPLT'],c.u(0x3183A))
                self.assertEqual(fields[b'FULL'],b'Raider\0')
                self.assertIn(b'SNAM',fields);self.assertIn(b'CNTO',fields)
        self.assertEqual(actual['native']['alias_flags'][2],16)

    def test_enemy_rejects_immortal_scripted_and_template_donors(self):
        for fields in ([(b'ACBS',struct.pack('<I',2)+b'\0'*16)],
                       [(b'ACBS',b'\0'*14+b'\1\0'+b'\0'*4)],
                       [(b'ACBS',b'\0'*20),(b'VMAD',b'')]):
            donor=Record(b'NPC_',1,0,b''.join(sub(k,v) for k,v in fields),TAIL)
            with self.assertRaises(ValueError):c.enemy_base(self.b['actors'][0],donor)


if __name__=='__main__':unittest.main()
