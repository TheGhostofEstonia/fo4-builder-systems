import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import quest_test as t


class Backend:
    def __init__(self,states): self.states=iter(states); self.calls=[]
    def capabilities(self,timeout=5): return {'ok':True,'service_ready':True,'actions':['begin_test','end_test','set_stage','reset_quest','activate_alias','evaluate_alias']}
    def inspect(self,quest,timeout=5): return dict(ok=True,**next(self.states))
    def action(self,quest,kind,**args):
        self.calls.append((quest,kind,args))
        return {'ok':True,'session':'synthetic-session'} if kind=='begin_test' else {'ok':True}


class RunnerTests(unittest.TestCase):
    def execute(self,steps,states,requires=None,allow=True,backend=None):
        backend=backend or Backend(states)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'spec.json'
            spec=dict(schema=1,name='Fixture',quest='CKWTTest',steps=steps)
            if requires is not None: spec['requires']=requires
            path.write_text(json.dumps(spec))
            result=t.run(path,Path(folder)/'report',allow,backend)
            saved=json.loads((Path(folder)/'report/report.json').read_text())
            self.assertEqual(result,saved)
            observations=Path(folder)/'report/observations.jsonl'
            self.observations=[json.loads(line) for line in observations.read_text().splitlines()] if observations.exists() else []
            return result,backend

    def test_submitted_action_does_not_count_as_observed_success(self):
        result,backend=self.execute([
            {'label':'start','action':{'kind':'set_stage','stage':10}},
            {'label':'stage','assert':[{'path':'/stage','equals':20}]}],
            [{'stage':0},{'stage':10}])
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['steps'][0]['status'],'submitted')
        self.assertEqual(backend.calls[-1][1],'end_test')

    def test_requires_blocks_mutations(self):
        result,backend=self.execute([{'label':'start','action':{'kind':'set_stage','stage':10}}],
            [{'completed':True}],[{'path':'/completed','equals':False}])
        self.assertEqual(result['status'],'blocked'); self.assertEqual(backend.calls,[])

    def test_wait_observes_progress_and_reward_delta(self):
        result,_=self.execute([
            {'label':'caps before','capture':'before'},
            {'label':'finish','action':{'kind':'activate_alias','alias':1}},
            {'label':'reward','wait':[{'path':'/stage','equals':100},{'path':'/player/caps','capture':'before','equals':100}]}],
            [{'stage':40},{'player':{'caps':25}},{'stage':40,'player':{'caps':25}},{'stage':100,'player':{'caps':125}}])
        self.assertEqual(result['status'],'passed')
        self.assertEqual(result['evidence'],'test_double')
        self.assertEqual([x['snapshot'].get('stage') for x in self.observations],[40,None,40,100])
        self.assertEqual(self.observations[-2]['step'],'reward')

    def test_null_unknown_state_does_not_pass_false_or_zero(self):
        for observed in ({},{'dead':None},{'dead':0}):
            self.assertTrue(t.check(observed,[{'path':'/dead','equals':False}],{}))

    def test_command_only_test_is_incomplete(self):
        result,_=self.execute([{'label':'start','action':{'kind':'set_stage','stage':10}}],[{'stage':0}])
        self.assertEqual(result['status'],'incomplete')

    def test_reset_requires_observed_cleared_state_and_never_retries(self):
        for observed, expected in (({'stage':0,'stopped':True},'passed'),({'stage':200,'stopped':True},'failed')):
            result,backend=self.execute([
                {'label':'reset','action':{'kind':'reset_quest'}},
                {'label':'reset observed','assert':[{'path':'/stage','equals':0},{'path':'/stopped','equals':True}]}],
                [{'stage':200},observed])
            self.assertEqual(result['status'],expected)
            self.assertEqual(result['steps'][0]['status'],'submitted')
            self.assertEqual(sum(call[1]=='reset_quest' for call in backend.calls),1)

    def test_evaluation_requires_observed_package(self):
        result,backend=self.execute([
            {'label':'evaluate','action':{'kind':'evaluate_alias','alias':1}},
            {'label':'package observed','assert':[{'path':'/aliases/1/current_package','equals':123}]}],
            [{'stage':20},{'aliases':{'1':{'current_package':None}}}])
        self.assertEqual(result['status'],'failed')
        self.assertEqual(sum(call[1]=='evaluate_alias' for call in backend.calls),1)

    def test_unknown_capture_and_scope_override_rejected(self):
        for step in (
            {'label':'bad','assert':[{'path':'/stage','capture':'missing','equals':10}]},
            {'label':'bad','action':{'kind':'set_stage','quest':'Other','stage':10}},
            {'label':'bad','action':{'kind':'console','command':'anything'}},
            {'label':'bad','action':{'kind':'reset_quest','stage':0}},
            {'label':'bad','action':{'kind':'evaluate_alias','alias':True}},
            {'label':'bad','action':{'kind':'evaluate_alias','alias':1,'reset_ai':True}},
            {'label':'bad','wait':[{'path':'/stage','equals':10}],'timeout':1000}):
            with self.assertRaises(ValueError):
                t.validate(dict(schema=1,name='test',quest='q',steps=[step]))

    def test_mutation_needs_explicit_enable(self):
        with self.assertRaisesRegex(ValueError,'allow-actions'):
            self.execute([{'label':'start','action':{'kind':'set_stage','stage':10}}],[{}],allow=False)

    def test_transport_loss_is_error_and_ends_session(self):
        result,backend=self.execute([
            {'label':'start','action':{'kind':'set_stage','stage':10}},
            {'label':'observe','assert':[{'path':'/stage','equals':10}]}],[{'stage':0}])
        self.assertEqual(result['status'],'error'); self.assertEqual(backend.calls[-1][1],'end_test')

    def test_noncanonical_pointer_array_index_rejected(self):
        for path in ('/-1','/01','/+1'):
            with self.assertRaises(ValueError): t.pointer([10,20],path)

    def test_unavailable_capability_blocks_before_inspection(self):
        backend=Backend([])
        backend.capabilities=lambda **kw: {'ok':False,'status':'game_not_running'}
        result,_=self.execute([{'label':'observe','assert':[{'path':'/stage','equals':10}]}],[],backend=backend)
        self.assertEqual(result['status'],'blocked'); self.assertEqual(backend.calls,[])

    def test_hold_detects_delayed_duplicate_reward(self):
        result,_=self.execute([
            {'label':'baseline','capture':'before'},
            {'label':'single reward','hold':[{'path':'/caps','capture':'before','equals':100}],'duration':1}],
            [{},{'caps':0},{'caps':100},{'caps':200}])
        self.assertEqual(result['status'],'failed')

    def test_false_stage_return_requires_observed_requested_stage(self):
        for done, expected in ((True,'passed'),(False,'error'),(1,'error')):
            backend=Backend([{'stage':0},{'stage':20,'stages':{'10':done}},{'stage':20}])
            original=backend.action
            def action(quest,kind,**args):
                result=original(quest,kind,**args)
                if kind=='set_stage': result['accepted']=False
                return result
            backend.action=action
            result,_=self.execute([
                {'label':'startup','action':{'kind':'set_stage','stage':10}},
                {'label':'arrival','assert':[{'path':'/stage','equals':20}]}],[],backend=backend)
            self.assertEqual(result['status'],expected)
            self.assertEqual(sum(call[1]=='set_stage' for call in backend.calls),1)
            self.assertFalse(result['steps'][0]['response']['accepted'])

    def test_false_activation_is_not_reconciled_as_stage_success(self):
        backend=Backend([{'stage':40}])
        original=backend.action
        def action(quest,kind,**args):
            result=original(quest,kind,**args)
            if kind=='activate_alias': result['accepted']=False
            return result
        backend.action=action
        result,_=self.execute([
            {'label':'activate','action':{'kind':'activate_alias','alias':1}},
            {'label':'finish','assert':[{'path':'/stage','equals':100}]}],[],backend=backend)
        self.assertEqual(result['status'],'error')


if __name__=='__main__': unittest.main()
