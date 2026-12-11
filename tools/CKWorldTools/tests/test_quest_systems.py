from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import quest_native as native
import quest_patch
import quest_patterns
import quest_routes
import quest_workflow


class QuestSystemsTests(unittest.TestCase):
    def setUp(self):
        self.b,self.s=quest_workflow.inputs(native.ROOT/'projects/FloodMark')
        self.case=self.b['investigations'][0]

    def test_threshold_alias_and_objective_validation(self):
        for field,value in [('threshold',0),('threshold',4),('threshold',True),('review_alias',1),
                            ('review_alias',0),('insufficient_stage',20),('requires_stage','10')]:
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                b=deepcopy(self.b)
                b['investigations'][0][field]=value
                native.scripts_for(b)
        for clue in [dict(alias=1,objective=65533),dict(alias=2,objective=11)]:
            with self.subTest(clue=clue),self.assertRaises(ValueError):
                b=deepcopy(self.b)
                b['investigations'][0]['clues'][1]=clue
                native.scripts_for(b)

    def test_clues_cannot_share_activation_with_another_handler(self):
        self.b['events']=[dict(alias=1,event='OnActivate',requires_stage=10,stage=20,player_only=True)]
        with self.assertRaisesRegex(ValueError,'activation owner'):
            native.scripts_for(self.b)

    def test_world_binds_local_refs_once_even_when_reused(self):
        self.b['world_changes'][1]['enable'].append('UPTFMBarrierRef')
        _,fragment,_,sources=native.scripts_for(self.b)
        props=[p for p in fragment['properties'] if p['name'].startswith('CKWTWorld')]
        self.assertEqual(len(props),3)
        source=sources[fragment['name']]
        self.assertLess(source.index('.Disable()'),source.index('SetStage(100)'))
        self.assertLess(source.index('.Enable()'),source.index('SetStage(100)'))

    def test_unknown_conflicting_and_unplaced_targets_are_rejected(self):
        for targets in [['UPTFMReserveRef'],['UPTFMReserve'],['MissingRef']]:
            with self.subTest(targets=targets),self.assertRaises(ValueError):
                b=deepcopy(self.b)
                b['world_changes'][0]['disable']=targets
                native.scripts_for(b)
        self.b['props'][0]['placements'][0]['initially_disabled']=1
        with self.assertRaises(ValueError):native.scripts_for(self.b)

    def test_route_assertions_require_physical_reference(self):
        self.s['intro'].append(dict(world='UPTFMReserve',enabled=False))
        with self.assertRaisesRegex(ValueError,'placement'):quest_routes.validate(self.b,self.s)

    def test_recipe_reordering_keeps_saved_bindings(self):
        revised=deepcopy(self.case)
        revised['clues'].reverse()
        updated=quest_patterns.expand_recipe(self.b,dict(kind='investigation',pattern=revised))
        self.assertEqual(native.scripts_for(self.b)[2],native.scripts_for(updated)[2])
        quest_patch.protect_identities(self.b,updated)
        revised['clues'].pop()
        with self.assertRaisesRegex(ValueError,'stable clue'):
            quest_patterns.expand_recipe(self.b,dict(kind='investigation',pattern=revised))


if __name__=='__main__':unittest.main()

