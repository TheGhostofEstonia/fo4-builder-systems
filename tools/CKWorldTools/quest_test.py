"""Observed-state quest regression runner; never equates command submission with success."""
from __future__ import annotations
import argparse
import importlib
import json
import math
import re
from pathlib import Path
import time


def shape(value, allowed, required=()):
    if not isinstance(value, dict) or set(value)-set(allowed) or set(required)-set(value):
        raise ValueError('Invalid test fields: '+str(value))


def pointer(value, path):
    if not isinstance(path, str) or not path.startswith('/'):
        raise ValueError('Assertion paths must be JSON pointers beginning with /')
    for part in path[1:].split('/'):
        part = part.replace('~1','/').replace('~0','~')
        if isinstance(value,list):
            if not re.fullmatch(r'0|[1-9][0-9]*',part): raise ValueError('Noncanonical array index')
            value=value[int(part)]
        else: value=value[part]
    return value


def numeric(value):
    return type(value) in (int,float) and math.isfinite(value)


def check(snapshot, assertions, captures):
    failures=[]
    for rule in assertions:
        try:
            actual=pointer(snapshot,rule['path'])
            if 'capture' in rule:
                previous=pointer(captures[rule['capture']],rule['path'])
                if not numeric(actual) or not numeric(previous):
                    raise ValueError('Delta requires finite numeric observations')
                actual-=previous
            passed=True
            if 'equals' in rule:
                expected=rule['equals']
                passed = actual==expected and (type(actual) is type(expected) or numeric(actual) and numeric(expected))
            if 'min' in rule: passed=passed and numeric(actual) and actual>=rule['min']
            if 'max' in rule: passed=passed and numeric(actual) and actual<=rule['max']
            if not passed: failures.append({'rule':rule,'actual':actual})
        except (KeyError,IndexError,TypeError,ValueError) as error:
            failures.append({'rule':rule,'error':str(error)})
    return failures


def validate(spec):
    json.dumps(spec,allow_nan=False)
    shape(spec,('schema','name','quest','requires','requires_capabilities','steps'),('schema','name','quest','steps'))
    if spec['schema']!=1 or type(spec['schema']) is not int: raise ValueError('Expected test schema 1')
    for key in ('name','quest'):
        if not isinstance(spec[key],str) or not spec[key] or len(spec[key])>100: raise ValueError('Invalid '+key)
    if not isinstance(spec['steps'],list) or not 1<=len(spec['steps'])<=128: raise ValueError('Need 1..128 steps')
    captures=set()
    features=spec.get('requires_capabilities',[])
    if not isinstance(features,list) or any(x not in ('experience','reward_flags') for x in features):
        raise ValueError('Unknown required runtime capability')
    def assertions(rules):
        if not isinstance(rules,list) or not 1<=len(rules)<=128: raise ValueError('Need 1..128 assertions')
        for rule in rules:
            shape(rule,('path','equals','min','max','capture'),('path',))
            if not isinstance(rule['path'],str) or not rule['path'].startswith('/'): raise ValueError('Invalid JSON pointer')
            if not set(rule)&{'equals','min','max'}: raise ValueError('Assertion has no comparison')
            if 'capture' in rule and rule['capture'] not in captures: raise ValueError('Unknown prior capture')
            for key in ('min','max'):
                if key in rule and not numeric(rule[key]): raise ValueError('Bounds must be finite numbers')
    if 'requires' in spec: assertions(spec['requires'])
    for step in spec['steps']:
        shape(step,('label','action','assert','wait','hold','capture','timeout','duration'),('label',))
        if not isinstance(step['label'],str) or not step['label'] or len(step['label'])>200: raise ValueError('Invalid step label')
        kinds=set(step)&{'action','assert','wait','hold','capture'}
        if len(kinds)!=1: raise ValueError('Each step must have one operation')
        if 'timeout' in step and ('wait' not in step or not numeric(step['timeout']) or not 0<step['timeout']<=60):
            raise ValueError('Wait timeout must be 0..60 seconds')
        if 'hold' in step and ('duration' not in step or not numeric(step['duration']) or not 0<step['duration']<=60):
            raise ValueError('Hold requires duration in 0..60 seconds')
        if 'duration' in step and 'hold' not in step: raise ValueError('Duration only applies to hold')
        for key in ('assert','wait','hold'):
            if key in step: assertions(step[key])
        if 'capture' in step:
            name=step['capture']
            if not isinstance(name,str) or not name or len(name)>100 or name in captures: raise ValueError('Invalid/duplicate capture')
            captures.add(name)
        if 'action' in step:
            action=step['action']
            if not isinstance(action,dict) or not isinstance(action.get('kind'),str): raise ValueError('Action needs kind')
            if set(action)&{'quest','session','timeout'}: raise ValueError('Action cannot override test scope')
            fields={'set_stage':{'stage'},'reset_quest':set(),'kill_alias':{'alias'},'travel_alias':{'alias'},
                    'activate_alias':{'alias'},'evaluate_alias':{'alias'},'supply_delivery':{'id'}}
            if action['kind'] not in fields:
                raise ValueError('Unsupported test action')
            if set(action)!={'kind'}|fields[action['kind']]:
                raise ValueError('Missing or extra test action arguments')
            for key in ('stage','alias'):
                if key in action and (type(action[key]) is not int or not 0<=action[key]<=65535):
                    raise ValueError('Action '+key+' must be a bounded nonnegative integer')
    return spec


def run(spec_path, out_dir, allow_actions=False, backend=None):
    # Native JSON loader rejects duplicate keys and bounds input size.
    from quest_native import read_json
    if type(allow_actions) is not bool: raise ValueError('allow_actions must be boolean')
    spec=validate(read_json(spec_path))
    mutating=any('action' in step for step in spec['steps'])
    if mutating and not allow_actions: raise ValueError('Mutation steps require --allow-actions in a fresh test session')
    output=Path(out_dir).resolve()
    output.mkdir(exist_ok=False)
    report={'schema':1,'name':spec['name'],'quest':spec['quest'],'evidence':'live_runtime' if backend is None else 'test_double',
            'status':'running','steps':[],'started_unix':time.time(),'observations':'observations.jsonl'}
    captures={}; session=None; generation=None; started=time.monotonic()
    def save():
        temporary=output/'report.pending.json'
        temporary.write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
        temporary.replace(output/'report.json')
    def snapshot():
        value=backend.inspect(spec['quest'],timeout=5)
        if not isinstance(value,dict) or value.get('ok') is not True: raise RuntimeError('Runtime inspection failed: '+str(value))
        if report['evidence']=='live_runtime' and (value.get('quest')!=spec['quest'] or value.get('generation')!=generation):
            raise RuntimeError('Runtime quest/session changed during test')
        # Preserve intermediate states, including an early failure that a wait
        # otherwise records only at its deadline. This never repeats an action.
        sample={'step':report['steps'][-1]['label'] if report['steps'] else 'initial',
                'elapsed_seconds':round(time.monotonic()-started,3),'snapshot':value}
        with (output/'observations.jsonl').open('a',encoding='utf-8') as stream:
            stream.write(json.dumps(sample,ensure_ascii=False,allow_nan=False)+'\n')
        return value
    try:
        backend=backend or importlib.import_module('quest_runtime')
        caps=backend.capabilities(timeout=5); report['capabilities']=caps
        needed={step['action']['kind'] for step in spec['steps'] if 'action' in step}
        if mutating: needed.update(('begin_test','end_test'))
        if not isinstance(caps,dict) or caps.get('ok') is not True or caps.get('service_ready') is not True:
            report.update(status='blocked',error='Runtime service is unavailable'); return report
        if not needed.issubset(caps.get('actions',[])) or any(caps.get(x) is not True for x in spec.get('requires_capabilities',[])):
            report.update(status='blocked',error='Required runtime capability is unavailable'); return report
        generation=caps.get('generation')
        first=snapshot(); report['initial']=first
        failures=check(first,spec.get('requires',[]),captures)
        if failures:
            report.update(status='blocked',precondition_failures=failures)
            return report
        if mutating:
            result=backend.action(spec['quest'],'begin_test',disposable=True,timeout=5)
            if not isinstance(result,dict) or result.get('ok') is not True or not result.get('session'):
                raise RuntimeError('Fresh test session refused: '+str(result))
            session=result['session']
        for step in spec['steps']:
            if time.monotonic()-started>1800: raise TimeoutError('Test exceeded 30 minute bound')
            entry={'label':step['label'],'operation':next(k for k in ('action','assert','wait','hold','capture') if k in step),'status':'running'}
            report['steps'].append(entry); save()
            if 'action' in step:
                args=dict(step['action']); kind=args.pop('kind')
                result=backend.action(spec['quest'],kind,session=session,timeout=5,**args)
                entry['response']=result
                if not isinstance(result,dict) or result.get('ok') is not True: raise RuntimeError('Action failed: '+str(result))
                if result.get('accepted') is False:
                    # A flagged startup stage can run while SetCurrentStageID
                    # starts the quest, leaving its outer native return false.
                    # Preserve that return and prove the requested stage ran;
                    # never retry the mutation or waive other action failures.
                    if kind != 'set_stage': raise RuntimeError('Action failed: '+str(result))
                    reconciled=snapshot(); entry['reconciliation']=reconciled
                    if pointer(reconciled,'/stages/'+str(args.get('stage'))) is not True:
                        raise RuntimeError('Stage action was refused and its stage is not done')
                    entry['native_return_warning']='False native return; requested stage independently observed done'
                entry['status']='submitted'  # Only subsequent observations prove behavior.
            else:
                deadline=time.monotonic()+step.get('duration',step.get('timeout',20))
                while True:
                    try:
                        observed=snapshot(); entry['observed']=observed
                    except (OSError,RuntimeError) as error:
                        # Cell loads can temporarily stall read-only inspection.
                        # Never retry actions; holds require uninterrupted evidence.
                        if 'wait' in step and time.monotonic()<deadline and 'changed during test' not in str(error):
                            entry['last_observation_error']=str(error)
                            time.sleep(.25); continue
                        raise
                    if 'capture' in step:
                        captures[step['capture']]=observed; failures=[]
                    else: failures=check(observed,step.get('assert',step.get('wait',step.get('hold'))),captures)
                    if not failures and ('hold' not in step or time.monotonic()>=deadline): entry['status']='passed'; break
                    if not failures and 'hold' in step:
                        time.sleep(.25); continue
                    if 'wait' not in step or time.monotonic()>=deadline:
                        entry.update(status='failed',failures=failures); report['status']='failed'; return report
                    time.sleep(.25)
            save()
        # A script consisting only of commands is not a regression proof.
        if not any(key in spec['steps'][-1] for key in ('assert','wait','hold')):
            report.update(status='incomplete',error='Test must end with observed-state assertions')
        else: report['status']='passed'
    except Exception as error:
        report.update(status='error',error=f'{type(error).__name__}: {error}')
        if report['steps'] and report['steps'][-1]['status']=='running': report['steps'][-1]['status']='error'
    finally:
        if session:
            try:
                report['session_end']=backend.action(spec['quest'],'end_test',session=session,timeout=5)
                if report['session_end'].get('ok') is False: raise RuntimeError(str(report['session_end']))
            except Exception as error:
                report['session_end_error']=str(error)
                if report['status']=='passed': report['status']='error'
        report['elapsed_seconds']=round(time.monotonic()-started,3)
        save()
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--spec',required=True); parser.add_argument('--out',required=True)
    parser.add_argument('--allow-actions',action='store_true')
    args=parser.parse_args()
    try:
        result=run(args.spec,args.out,args.allow_actions)
        print(json.dumps({k:v for k,v in result.items() if k not in ('initial','steps')},ensure_ascii=False))
        return 0 if result['status']=='passed' else 2
    except (ValueError,OSError) as error:
        print(json.dumps({'status':'error','error':str(error)})); return 1


if __name__=='__main__': raise SystemExit(main())
