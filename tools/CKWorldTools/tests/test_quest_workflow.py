import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import quest_brief
import quest_native
import quest_routes
import quest_workflow


ROOT=quest_native.ROOT
BRIEF=quest_native.read_json(ROOT/'projects/SignalLedger/brief.json')


class QuestWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.b,self.s=quest_brief.expand(BRIEF)

    def test_brief_and_delivery_cover_authored_endings(self):
        quest_routes.validate(self.b,self.s)
        b,s=quest_workflow.inputs(ROOT/'projects/TheLastDelivery')
        quest_routes.validate(b,s)
        self.assertEqual(len(s['routes']),2)
        self.assertEqual(len(self.s['routes']),3)

    def test_player_must_inspect_clues_in_order(self):
        self.assertEqual(10,self.b['props'][0]['start_stage'])
        self.assertNotIn('start_stage',self.b['props'][1])
        self.assertEqual([dict(alias=3,event='OnActivate',player_only=True,requires_stage=10,stage=20)],self.b['events'])
        self.assertEqual(self.b['conversations'][0]['nodes'][0]['requires_stage'],20)

    def test_writer_text_and_stable_native_ids(self):
        altered=copy.deepcopy(BRIEF)
        altered['question']='Who wrote "CompleteQuest()" on this receipt?'
        revised,suite=quest_brief.expand(altered)
        self.assertEqual(quest_routes.bindings(self.b),quest_routes.bindings(revised))
        self.assertIn(altered['question'],suite['routes'][0]['steps'][1]['menu'])
        self.assertFalse(any(altered['question'] in row['code'] for row in revised['stages']))

    def test_missing_ending_stops_before_game_changes(self):
        self.s['routes'].pop()
        with self.assertRaisesRegex(ValueError,'coverage'):
            quest_routes.validate(self.b,self.s)

    def test_derivation_enumerates_converging_choices(self):
        graph=copy.deepcopy(self.b)
        node=graph['conversations'][0]['nodes'][0]
        node['choices'].append(dict(text='Have the clerk certify it',stage=70))
        graph['conversations'][0]['nodes'].append(dict(requires_stage=70,text='Which seal?',choices=[
            dict(text='Clinic seal',stage=100),dict(text='Watch seal',stage=110)]))
        s=quest_routes.conversation_routes(graph,dict(schema=1,cell='SanctuaryExt',checkpoint=20,
            intro=self.s['intro'],derive='conversations',checks={'100':[dict(item='UPTSignalLedgerToken1',owner='Player',count=1)]}))
        self.assertEqual([100,110,120,100,110],[r['ending'] for r in s['routes']])
        self.assertEqual('Clinic seal',s['routes'][3]['steps'][-3]['button'])
        self.assertEqual(1,s['routes'][3]['steps'][-1]['count'])

    def test_derivation_rejects_an_unmapped_transition(self):
        graph=copy.deepcopy(self.b)
        graph['conversations'][0]['nodes'][0]['choices'][0]['stage']=75
        with self.assertRaisesRegex(ValueError,'non-dialog action'):
            quest_routes.conversation_routes(graph,dict(schema=1,cell='SanctuaryExt',checkpoint=20,
                intro=self.s['intro'],derive='conversations'))

    def test_invalid_steps_are_rejected(self):
        for step in (dict(activate='Missing'),dict(defeat='Player'),dict(travel='QASmoke\nqqq'),
                     dict(supply='Bogus',count=1),dict(menu='select',button=1),dict(stage=9999)):
            with self.subTest(step=step),self.assertRaises(ValueError):
                suite=copy.deepcopy(self.s)
                suite['intro'].append(step)
                quest_routes.validate(self.b,suite)

    def test_native_recipes_compose_from_project(self):
        p=ROOT/'projects/QuestGraphExamples/NativePatterns'
        for kind in ('conversation','escort','delivery','defense'):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as folder:
                project=Path(folder)
                (project/'blueprint.json').write_bytes((p/('base-'+kind+'.json')).read_bytes())
                (project/'recipes.json').write_text(json.dumps([quest_native.read_json(p/(kind+'-recipe.json'))]))
                (project/'routes.json').write_text('{}')
                blueprint,_=quest_workflow.inputs(project)
                self.assertTrue(blueprint[{'conversation':'conversations','escort':'escorts','delivery':'deliveries','defense':'defenses'}[kind]])
                quest_native.scripts_for(blueprint)

    def test_duplicate_dialog_button_is_rejected(self):
        live=object.__new__(quest_routes.Routes)
        with patch.object(live,'call',return_value={'bodyText':'choice','buttons':['A','A']}):
            with self.assertRaisesRegex(ValueError,'exactly one'):live.dialog('choice',label='A')

    def test_one_failed_assertion_still_exercises_the_remaining_endings(self):
        state={str(r['ending']):False for r in self.s['routes']}
        class FakeQuest:
            instance='fixture'
            def __init__(self,path,blueprint):self.path=path
            def record(self,*args):pass
            def call(self,*args,**kwargs):return {}
            def checkpoint_action(self,*args):pass
            def stage(self,index):
                return dict(stage=index,stages={**state,str(index):True},running=False,completed=index>=100)
            def steps(self,steps):
                if self.path.name=='route-ending-1.json':raise ValueError('Expected item missing')
        with tempfile.TemporaryDirectory() as work,patch.object(quest_routes,'Routes',FakeQuest):
            folder=Path(work)
            with self.assertRaisesRegex(ValueError,'Failed routes'):
                quest_routes.run_routes(self.b,self.s,folder,'temporary','fixture')
            report=json.loads((folder/'endings.json').read_text())
            self.assertEqual(len(report['passed']),2)
            self.assertEqual(report['failed'][0]['route'],'ending-1')

    def test_auto_started_single_ending_accepts_empty_intro(self):
        self.s['initial_stage']=self.s['checkpoint']
        self.s['intro']=[]
        quest_routes.validate(self.b,self.s)


if __name__=='__main__':unittest.main()

