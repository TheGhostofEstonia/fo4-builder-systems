"""Independent graph registration and its staged-copy trust boundary."""
from pathlib import Path
import json
import struct
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import creature_project as C
import creature_registration as R
from game_test.plugin_records import Record,records,packed,group,sub,zstr
from installation import digest


class AuthoredRaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.race = R._lookup()[0x1D810]

    def graph(self):
        return dict(project_relative=r'Actors\fapc_newanatomy\NewProject.hkx',
                    root_relative=r'Actors\fapc_newanatomy\Behaviors\Root.hkx',
                    core_relative=r'Actors\fapc_newanatomy\Behaviors\Core.hkx',
                    states=[dict(role=role) for role in ('idle','walk','run','attack')],
                    events=['MoveStart','MoveStop','g_InitializeGraph','g_InitializeGraphInstant',
                            'Ragdoll','RagdollInstant','Death','DeathDefault','TurnLeft','TurnRight','TurnStop',
                            'weapEquip','weapUnequip','g_weapForceEquip','moveForward'],
                    attacks=[dict(id='Bite', event='meleeBite'), dict(id='Claw', event='meleeClaw')])

    def test_native_actions_target_core_or_root_without_vanilla_overrides(self):
        lookup=R._lookup();before={fid:item.payload for fid,item in lookup.items() if item.signature==b'AACT'}
        actions,mappings=R._authored_actions('NewAnatomy',self.graph(),self.race.tail,lookup)
        self.assertEqual(len(actions),17)
        self.assertEqual([r.form_id for r in actions],list(range(0x01000900,0x01000911)))
        self.assertTrue(all(r.signature==b'IDLE' and r.flags==0 for r in actions))
        rows={m['editor_id']:m for m in mappings}
        for name in ('MoveStart','MoveStop','CoreInitializeAlive','CoreInstantInitializeAlive'):
            self.assertEqual(rows['NewAnatomy'+name]['graph'],self.graph()['core_relative'])
        for name in ('RagdollInstant','Death','DeathWait'):
            self.assertEqual(rows['NewAnatomy'+name]['graph'],self.graph()['root_relative'])
        self.assertEqual(rows['NewAnatomyDeath']['event'],'Ragdoll')
        self.assertEqual(rows['NewAnatomyDeathWait']['event'],'Ragdoll')
        for suffix,event in (('Draw','weapEquip'),('ForceEquip','g_weapForceEquip'),('Sheath','weapUnequip')):
            self.assertEqual(rows['NewAnatomy'+suffix]['event'],event)
            self.assertEqual(rows['NewAnatomy'+suffix]['graph'],self.graph()['core_relative'])
        self.assertEqual(rows['NewAnatomyMoveForward']['event'],'moveForward')
        self.assertFalse(any('WalkStart' in m['action_editor_id'] or 'RunStart' in m['action_editor_id'] for m in mappings))
        self.assertEqual(before,{fid:item.payload for fid,item in lookup.items() if item.signature==b'AACT'})

    def test_init_trees_route_corpses_to_ragdoll_and_only_living_core_to_default(self):
        actions,mappings=R._authored_actions('Example',self.graph(),self.race.tail,R._lookup())
        by_name={m['editor_id']:m for m in mappings};by_id={r.form_id:r for r in actions}
        for suffix,dead_event in (('Initialize','Ragdoll'),('InstantInitialize','RagdollInstant')):
            parent=by_name['ExampleRoot'+suffix+'Tree'];alive=by_name['ExampleRoot'+suffix+'Alive']
            dead=by_name['ExampleRoot'+suffix+'Dead'];core=by_name['ExampleCore'+suffix+'Alive']
            self.assertIsNone(parent['event']);self.assertEqual(alive['get_dead_equals'],0)
            self.assertEqual(dead['get_dead_equals'],1);self.assertEqual(dead['event'],dead_event)
            self.assertEqual(alive['parent_form'],'01'+parent['form_local'])
            self.assertEqual(dead['parent_form'],alive['parent_form'])
            self.assertEqual(dead['previous_form'],'01'+alive['form_local'])
            self.assertEqual(core['get_dead_equals'],0)
            for mapping,expected in ((alive,0.),(dead,1.),(core,0.)):
                record=by_id[0x01000000|int(mapping['form_local'],16)]
                condition=R._one(record,b'CTDA',True)
                self.assertEqual(struct.unpack('<B3xfH2xIIIII',condition),(0,expected,46,0,0,0,0,0xffffffff))

    def test_authored_death_and_optional_turns_use_only_supported_native_actions(self):
        graph=self.graph();graph['states'] += [dict(role=r) for r in ('death','turn_left','turn_right')]
        _,mappings=R._authored_actions('Example',graph,self.race.tail,R._lookup())
        self.assertEqual(len(mappings),20);by_name={m['editor_id']:m for m in mappings}
        self.assertEqual(by_name['ExampleDeath']['event'],'Death')
        self.assertEqual(by_name['ExampleDeathWait']['event'],'DeathDefault')
        self.assertEqual([by_name['Example'+n]['event'] for n in ('TurnLeft','TurnRight','TurnStop')],['TurnLeft','TurnRight','TurnStop'])

    def test_packed_action_records_and_header_read_back_without_lost_links(self):
        actions,mappings=R._authored_actions('Example',self.graph(),self.race.tail,R._lookup())
        next_id=max(r.form_id&0xffffff for r in actions)+1
        header=Record(b'TES4',0,0,sub('HEDR',struct.pack('<fII',1.,len(actions),next_id))+
            sub('MAST',zstr('Fallout4.esm'))+sub('DATA',bytes(8)),self.race.tail)
        raw=packed(header)+group(b'IDLE',0,b''.join(map(packed,actions)))
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'Actions.esp';path.write_bytes(raw);read=list(records(path))
        self.assertEqual(struct.unpack_from('<II',R._one(read[0],b'HEDR',True),4),(17,0x911))
        R._verify_action_records(read,mappings)
        changed=list(read);record=changed[1];changed[1]=Record(record.signature,record.form_id,record.flags,
            record.payload.replace(b'MoveStart\0',b'MoveStops\0'),record.tail)
        with self.assertRaisesRegex(ValueError,'identity|event'):R._verify_action_records(changed,mappings)

    def test_missing_native_action_unsupported_event_or_escaped_graph_is_rejected(self):
        lookup=R._lookup();filtered={fid:r for fid,r in lookup.items() if r.editor_id!='ActionMoveStart'}
        with self.assertRaisesRegex(ValueError,'native actor action'):
            R._authored_actions('Example',self.graph(),self.race.tail,filtered)
        graph=self.graph();graph['events'].remove('MoveStop')
        with self.assertRaisesRegex(ValueError,'Unsupported'):
            R._authored_actions('Example',graph,self.race.tail,lookup)
        graph=self.graph();graph['root_relative']=r'..\Root.hkx'
        with self.assertRaises(ValueError):R._authored_actions('Example',graph,self.race.tail,lookup)

    def test_authored_ai_clears_only_donor_warning_gate_and_preserves_source(self):
        npc=R._lookup()[0x1D966];before=npc.payload
        original=R._one(npc,b'AIDT',True);self.assertEqual(len(original),24)
        self.assertEqual(original[6],1)
        payload=R._authored_ai(before,npc);after=Record(npc.signature,npc.form_id,npc.flags,payload,npc.tail)
        actual=R._one(after,b'AIDT',True)
        self.assertEqual(actual[:6],original[:6]);self.assertEqual(actual[6],0)
        self.assertEqual(actual[7:],original[7:]);self.assertEqual(npc.payload,before)
        self.assertEqual([(k,v) for k,v in npc.subs() if k!=b'AIDT'],[(k,v) for k,v in after.subs() if k!=b'AIDT'])
        # Retained/legacy graphs keep the complete original payload and warning radii.
        self.assertEqual(R._one(npc,b'AIDT',True),original)
        malformed=Record(npc.signature,npc.form_id,npc.flags,sub('AIDT',bytes(23)),npc.tail)
        with self.assertRaisesRegex(ValueError,'24-byte'):R._authored_ai(malformed.payload,malformed)

    def test_authored_ground_race_has_typed_native_movement_default_and_readback(self):
        before=self.race.payload;lookup=R._lookup()
        self.assertEqual(R._fid(R._one(self.race,b'WKMV')),0)
        payload,info=R._authored_movement(before,self.race,lookup)
        self.assertEqual(info['form_id'],'0002E00D');self.assertEqual(info['name'],'Molerat')
        self.assertEqual(info['source'],'native-ground-default')
        authored=Record(b'RACE',0x01000800,self.race.flags,payload,self.race.tail)
        header=Record(b'TES4',0,0,sub('HEDR',struct.pack('<fII',1.,1,0x801))+
            sub('MAST',zstr('Fallout4.esm'))+sub('DATA',bytes(8)),self.race.tail)
        with tempfile.TemporaryDirectory() as temp:
            target=Path(temp)/'Movement.esp';target.write_bytes(packed(header)+group(b'RACE',0,packed(authored)))
            parsed=next(records(target,{b'RACE'}))
        self.assertEqual(R._fid(R._one(parsed,b'WKMV',True)),0x2e00d)
        signatures=[k for k,v in parsed.subs()]
        boundaries=[signatures.index(k) for k in (b'NAM0',b'SRAC',b'SADD',b'SAKD',b'SGNM',b'PTOP') if k in signatures]
        self.assertEqual(signatures.count(b'WKMV'),1)
        self.assertLess(signatures.index(b'WKMV'),min(boundaries))
        self.assertEqual(self.race.payload,before)
        self.assertEqual([(k,v) for k,v in self.race.subs() if k!=b'WKMV'],[(k,v) for k,v in parsed.subs() if k!=b'WKMV'])

    def test_existing_ground_default_is_preserved_but_wrong_types_are_rejected(self):
        lookup=R._lookup();payload=R.replace_subs(self.race,{b'WKMV':struct.pack('<I',0x2e00d)})
        actual,info=R._authored_movement(payload,self.race,lookup)
        self.assertEqual(actual,payload);self.assertEqual(info['source'],'inherited-default')
        wrong=dict(lookup);wrong[0x2e00d]=self.race
        with self.assertRaisesRegex(ValueError,'MOVT'):R._authored_movement(self.race.payload,self.race,wrong)

    def test_native_project_subgraph_and_attacks_are_coherent(self):
        before = self.race.payload
        graph = self.graph()
        raw, paths = R._authored_race(before, self.race, 'Actors\\fapc_newanatomy\\', 'New anatomy', graph)
        fields = Record(b'RACE', 0x01000800, 0, raw, self.race.tail).subs()
        self.assertEqual([b for s,b in fields if s == b'SGNM'], [graph['core_relative'].encode()+b'\0'])
        self.assertEqual([b for s,b in fields if s == b'SRAF'], [struct.pack('<HH', 1, 0)])
        self.assertFalse(any(s in {b'SRAC', b'SADD', b'STKD', b'SAKD'} for s,b in fields))
        self.assertEqual(paths, [graph['project_relative']]*2)
        self.assertEqual([R._text(b) for s,b in fields if s == b'ATKE'], ['meleeBite', 'meleeClaw'])
        attacks = [struct.unpack('<ffIIffffffi', b) for s,b in fields if s == b'ATKD']
        self.assertEqual(len(attacks), 2)
        self.assertTrue(all(a[0:4] == (1., 1., 0, 0) and a[-2:] == (1., 0) for a in attacks))
        self.assertEqual(self.race.payload, before)

    def test_resource_escape_and_invalid_events_are_rejected(self):
        for key, value in (('project_relative', r'Actors\other\Project.hkx'),
                           ('root_relative', r'..\Root.hkx')):
            graph = self.graph(); graph[key] = value
            with self.assertRaises(ValueError):
                R._authored_race(self.race.payload, self.race, 'Actors\\fapc_newanatomy\\', 'Example', graph)
        graph = self.graph(); graph['attacks'][0]['event'] = 'bad\0event'
        with self.assertRaises(ValueError):
            R._authored_race(self.race.payload, self.race, 'Actors\\fapc_newanatomy\\', 'Example', graph)

    def test_new_project_can_be_saved_before_behavior_assets_exist(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'New.creature.json'
            config = C.new_project(path, 'New')
            config.update(physics='physics.json', behavior='behavior.json')
            path.write_text(json.dumps(config))
            self.assertEqual(C.read_project(path)['behavior'], 'behavior.json')
            config.pop('physics'); path.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, 'physics'):
                C.read_project(path)

    def test_staged_copy_tampering_is_not_authorized_by_a_valid_source_bundle(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp); actor=root/'actor'; assets=actor/'characterassets'; assets.mkdir(parents=True)
            native=root/'native'; native.mkdir()
            for suffix in ('hkx', 'nif'):
                (native/('Skeleton.'+suffix)).write_bytes(('source '+suffix).encode())
                (assets/('skeleton.'+suffix)).write_bytes(('source '+suffix).encode())
            rig=native/'native-rig.json'; profile=root/'profile.json'; physics=root/'physics.json'
            rig.write_text(json.dumps(dict(profile=str(profile), spec=str(physics))))
            graph=dict(profile=str(profile), runtime_files={p.relative_to(actor).as_posix():digest(p) for p in assets.iterdir()})
            backend=types.ModuleType('creature_behavior'); backend.verify=lambda _: graph
            with patch.dict(sys.modules, {'creature_behavior':backend}), patch('native_rig.audit',return_value={'ok':True}):
                checked,_=R._verify_authored(actor, {'profile':str(profile)}, physics, rig, root/'graph.json')
                self.assertEqual(len(checked), 2)
                (assets/'skeleton.hkx').write_bytes(b'changed after staging')
                with self.assertRaisesRegex(ValueError, 'Staged actor files'):
                    R._verify_authored(actor, {'profile':str(profile)}, physics, rig, root/'graph.json')


if __name__ == '__main__':
    unittest.main()
