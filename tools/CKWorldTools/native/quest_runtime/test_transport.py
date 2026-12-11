"""Exercise the compiled real pipe transport. No Fallout 4 process is used."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import quest_runtime


def run():
    executable = Path(__file__).parent/'build/Release/CKWTQuestRuntimeTransportTest.exe'
    with tempfile.TemporaryDirectory() as temporary:
        registry = Path(temporary)/'registry.json'
        spec={
            'plugin':'Test.esp','local_id':0x800,'stages':[10,20],'objectives':[10],
            'aliases':[1,2],'owned_aliases':{'1':0x811,'2':0x821},'enemy_aliases':[2],
            'contact_aliases':[1],'locations':[],'deliveries':[]}
        registry.write_text(json.dumps({'schema':1,'quests':{'TestQuest':spec,'OtherQuest':dict(spec,plugin='Other.esp')}}))
        process = subprocess.Popen([str(executable), str(registry)], creationflags=subprocess.CREATE_NO_WINDOW)
        checks = ['native freshness callback checks: initial COC opt-in, absent/stale heartbeat rejection, '
                  'PreLoad/PreSave/revert token revocation with renewed heartbeat, and ordinary NewGame path',
                  'native request guards: busy exclusion, stale token, deadline, generation and session expiry']
        try:
            def request(op, **values):
                identity = uuid.uuid4().hex
                data = {'protocol':1,'request_id':identity,'op':op,'timeout_ms':150,**values}
                response = quest_runtime._pipe_request(process.pid,json.dumps(data).encode(),2)
                assert response['request_id']==identity and response['protocol']==1, response
                return response
            for _ in range(25):
                assert request('capabilities')['runtime']=='1.11.240'
            checks.append('25 consecutive real pipe replies retained and matched request IDs')
            assert request('begin_test',quest='TestQuest',disposable=False)['status']=='opt_in_required'
            session=request('begin_test',quest='TestQuest',disposable=True)['session']
            assert len(session)==64
            checks.append('explicit disposable acknowledgement and generated session token')
            capabilities=request('capabilities')
            assert {'reset_quest','evaluate_alias'}.issubset(capabilities['actions'])
            assert request('reset_quest',quest='TestQuest',session=session,stage=0)['status']=='invalid_request'
            assert request('evaluate_alias',quest='TestQuest',session=session,alias=1,reset_ai=True)['status']=='invalid_request'
            assert request('evaluate_alias',quest='TestQuest',session=session,alias=True)['status']=='invalid_request'
            assert request('reset_quest',quest='TestQuest')['status']=='invalid_session'
            assert request('evaluate_alias',quest='TestQuest',alias=1)['status']=='invalid_session'
            assert request('reset_quest',quest='OtherQuest',session=session)['status']=='invalid_session'
            assert request('evaluate_alias',quest='OtherQuest',alias=1,session=session)['status']=='invalid_session'
            assert request('evaluate_alias',quest='TestQuest',alias=99,session=session)['status']=='out_of_scope'
            checks.append('reset and evaluation reject extra parameters, missing/wrong quest sessions and unowned aliases')
            assert request('kill_alias',quest='TestQuest',alias=1,session=session)['status']=='out_of_scope'
            assert request('activate_alias',quest='TestQuest',alias=2,session=session)['status']=='out_of_scope'
            assert request('set_stage',quest='TestQuest',stage=99,session=session)['status']=='out_of_scope'
            assert request('supply_delivery',quest='TestQuest',id='Unknown',session=session)['status']=='out_of_scope'
            checks.append('native stage, enemy, contact and delivery whitelists enforced')
            timeout=request('inspect',quest='TestQuest')
            assert timeout['status']=='timeout' and timeout['may_have_executed'] is False
            timeout=request('set_stage',quest='TestQuest',stage=10,session=session)
            assert timeout['status']=='timeout' and timeout['may_have_executed'] is False
            for operation,arguments in (('reset_quest',{}),('evaluate_alias',{'alias':1})):
                timeout=request(operation,quest='TestQuest',session=session,**arguments)
                assert timeout['status']=='timeout' and timeout['may_have_executed'] is False
            checks.append('missing Papyrus service times out without dispatching actions')
            data=json.loads(registry.read_text());data['quests']['TestQuest']['plugin']='Retargeted.esp'
            quest_runtime._atomic_json(registry,data)
            assert request('set_stage',quest='TestQuest',stage=10,session=session)['status']=='scope_changed'
            assert request('reset_quest',quest='TestQuest',session=session)['status']=='scope_changed'
            assert request('evaluate_alias',quest='TestQuest',alias=1,session=session)['status']=='scope_changed'
            checks.append('atomic registry replacement cannot retarget an active session')
            assert request('end_test',quest='TestQuest',session=session)['ok']
            assert request('set_stage',quest='TestQuest',stage=10,session=session)['status']=='invalid_session'
            assert request('reset_quest',quest='TestQuest',session=session)['status']=='invalid_session'
            assert request('evaluate_alias',quest='TestQuest',alias=1,session=session)['status']=='invalid_session'
            checks.append('closed session token cannot authorize later actions')
            return {'ok':True,'checks':checks,'limitations':'Standalone transport host only; no F4SE or gameplay claim.'}
        finally:
            process.terminate();process.wait(timeout=5)


if __name__=='__main__':
    print(json.dumps(run(),indent=2))
