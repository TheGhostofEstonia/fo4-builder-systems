from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import quest_native as native
import quest_workflow as workflow
import quest_routes
import quest_outcomes
from game_test.plugin_records import records


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        self.b,self.s=workflow.inputs(native.ROOT/'projects/ReturnRun')
        self.prop=self.b['props'][0]

    def test_bad_address_and_overlapping_branches(self):
        for field,value in [('plugin','../other.esp'),('plugin',self.b['plugin']),('local_id',0x01000800),
                            ('branches',[]),('branches',[dict(when_done=100,start_stage=10)]*2),
                            ('branches',[dict(when_done=110,start_stage=999)])]:
            with self.subTest(field=field),self.assertRaises(ValueError):
                b=deepcopy(self.b)
                b['props'][0]['outcome_start'][field]=value
                native.scripts_for(b)

    def test_starter_cannot_bypass_decision(self):
        self.prop['start_stage']=10
        with self.assertRaisesRegex(ValueError,'own activator'):native.scripts_for(self.b)

    def test_reads_real_source_with_owned_quest_and_stages(self):
        old=native.ROOT/'projects/TheLastDelivery/build-v3/UPTLastDelivery.esp'
        with tempfile.TemporaryDirectory() as folder:
            game=Path(folder)
            (game/'Data').mkdir()
            (game/'Data'/old.name).write_bytes(old.read_bytes())
            proof=quest_outcomes.verify_sources(self.b,game,records)
            self.assertEqual(proof[0]['stages'],[100,110])
            self.prop['outcome_start']['branches'][0]['when_done']=1234
            with self.assertRaisesRegex(ValueError,'missing outcome stages'):quest_outcomes.verify_sources(self.b,game,records)
            self.prop['outcome_start']['quest']='WrongQuest'
            with self.assertRaisesRegex(ValueError,'identity differs'):quest_outcomes.verify_sources(self.b,game,records)

    def test_source_never_written_and_unresolved_history_never_starts_quest(self):
        scripts=native.scripts_for(self.b)[3]
        generated=scripts['Start_UPTRRDispatch']
        self.assertIn('Game.GetFormFromFile(2048, "UPTLastDelivery.esp") as Quest',generated)
        self.assertIn('If matches == 1 && Story.GetStage() == 0',generated)
        self.assertNotIn('prior.Set',generated)

    def test_history_suite_refuses_missing_or_foreign_route(self):
        del self.s['history']['routes']['ward-seal-audit']
        with self.assertRaisesRegex(ValueError,'predecessor history'):quest_routes.validate(self.b,self.s)
        self.s['history']['routes']['ward-seal-audit']='unknown'
        source=workflow.inputs(native.ROOT/'projects/TheLastDelivery')
        with patch.object(workflow,'inputs',side_effect=[(self.b,self.s),source]):
            with self.assertRaisesRegex(ValueError,'unbound predecessor'):
                workflow.workflow(native.ROOT/'projects/ReturnRun',None,'check')

    def test_legacy_starter_has_identical_bytecode_source(self):
        p=native.ROOT/'projects/TheLastDelivery/build-v3'
        b=native.read_json(p/'blueprint.json')
        source=native.scripts_for(b)[3]['Start_UPTLDManifest']
        self.assertEqual(source,(p/'source/Start_UPTLDManifest.psc').read_text(encoding='utf-8'))

    def test_replay_covers_every_bound_source_outcome(self):
        self.s['history']['routes']['ivo-return-freight']='manifest'
        prior=workflow.inputs(native.ROOT/'projects/TheLastDelivery')
        with patch.object(workflow,'inputs',side_effect=[(self.b,self.s),prior]):
            with self.assertRaisesRegex(ValueError,'cover every bound'):
                workflow.workflow(native.ROOT/'projects/ReturnRun',None,'check')

class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.project=native.ROOT/'projects/TwoOnTheBill'
        self.b,self.s=workflow.inputs(self.project)
        self.gate=self.b['props'][0]['outcome_start']

    def test_campaign_addresses_original_actors_and_owns_new_props(self):
        plan,_,_,scripts=native.scripts_for(self.b)
        bindings={a['name']:a['fill']['form'] for a in plan['aliases']}
        self.assertEqual((bindings['Ward'],bindings['Ivo']),(0x01000815,0x01000811))
        self.assertEqual(bindings['UPTTBRosterRef'],0x02000841)
        from quest_props import base_record
        prop=base_record(self.b['props'][0],len(plan['masters'])<<24)
        self.assertEqual(prop.form_id,0x02000840)
        text=scripts['Start_UPTTBRoster']
        self.assertIn('Game.GetFormFromFile(2069, "UPTLastDelivery.esp") as Actor',text)
        self.assertIn('role1.ForceRefTo(speaker1)',text)
        self.assertIn('role2.GetReference() == speaker2',text)
        self.assertIn('prior0.GetStageDone(100) && !prior0.GetStageDone(110) && prior1.GetStageDone(100) && !prior1.GetStageDone(110)',text)
        self.assertIn('prior0.GetStageDone(110) && !prior0.GetStageDone(100) && prior1.GetStageDone(110) && !prior1.GetStageDone(100)',text)

    def test_chain_order_and_coverage(self):
        chain=workflow.history_chain(self.project,self.b,self.s)
        history=quest_routes.history_routes(self.s,self.s['routes'][0],chain)
        self.assertEqual([r['name'] for _,_,r in history],['manifest','ward-seal-audit'])
        self.gate['branches'][0]['when_done']=[110,100]
        with self.assertRaisesRegex(ValueError,'source combinations'):
            workflow.history_chain(self.project,self.b,self.s)

    def test_invalid_multisource_gate(self):
        for field,value in [('sources',[]),('sources',[self.gate['sources'][0]]*2),
                            ('branches',[dict(when_done=[100],start_stage=10)])]:
            gate=deepcopy(self.gate)
            gate[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                quest_outcomes.validate(gate,self.b)

    def test_talk_requires_a_conversation_alias(self):
        self.s['routes'][0]['steps'][2]={'talk':'Player'}
        with self.assertRaisesRegex(ValueError,'conversation alias'):
            quest_routes.validate(self.b,self.s)



if __name__=='__main__':unittest.main()

