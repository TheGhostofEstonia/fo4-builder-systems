"""Data-driven player routes. Ending coverage is checked against the authored quest before launch."""
from math import dist
import re
import time

import quest_runtime
from quest_live import LiveQuest
from quest_test import check, shape


def bindings(b):
    refs = {a['editor_id']+'Ref':a['local_id']+1 for a in b.get('actors',[])+b.get('contacts',[])}
    refs.update({r['editor_id']:r['local_id'] for p in b.get('props',[]) for r in p['placements']})
    items = {p['editor_id']:p['local_id'] for p in b.get('props',[]) if p['type'] in ('MISC','KEYM')}
    return refs,items


def conversation_routes(b,spec):
    """Enumerate every choice path from a shared checkpoint, including convergent endings."""
    shape(spec, ('schema','cell','intro','checkpoint','initial_stage','derive','checks'),
          ('schema','cell','intro','checkpoint','derive'))
    if spec['derive']!='conversations':raise ValueError('Unknown route derivation')
    terminals={r['index'] for r in b['stages'] if r.get('complete') or r.get('fail')}
    refs={a['alias']:a['editor_id']+'Ref' for a in b.get('actors',[])+b.get('contacts',[])}
    by_stage={}
    for conversation in b.get('conversations',[]):
        for node in conversation['nodes']:
            by_stage.setdefault(node['requires_stage'],[]).append((refs[conversation['alias']],node))
    checks=spec.get('checks',{})
    if not isinstance(checks,dict) or set(checks)-{str(i) for i in terminals}:
        raise ValueError('Outcome checks must refer to declared endings')
    routes=[]
    def visit(stage,steps):
        if stage in terminals:
            if len(routes)>=256:raise ValueError('More than 256 paths; provide an explicit route suite')
            routes.append(dict(name='ending-'+str(len(routes)+1),ending=stage,
                               steps=steps+checks.get(str(stage),[])))
            return
        if stage not in by_stage:
            raise ValueError(f'Stage {stage} needs a non-dialog action; supply explicit routes')
        for ref,node in by_stage[stage]:
            for choice in node['choices']:
                target=choice['stage']
                if target<=stage:raise ValueError('Dialog routes must advance to a later stage')
                visit(target,steps+[dict(activate=ref),dict(menu=node['text'],button=choice['text']),dict(stage=target)])
    visit(spec['checkpoint'],[])
    return {**{k:v for k,v in spec.items() if k not in ('derive','checks')},'routes':routes}


def validate(b,s):
    shape(s,('schema','cell','intro','checkpoint','routes','initial_stage','history'),('schema','cell','intro','checkpoint','routes'))
    if s['schema']!=1 or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',s['cell']):
        raise ValueError('Invalid suite schema or starting cell')
    refs,items=bindings(b)
    stages={r['index'] for r in b['stages']}
    actors={a['editor_id']+'Ref' for a in b.get('actors',[])}
    terminals={r['index'] for r in b['stages'] if r.get('complete') or r.get('fail')}
    if s.get('initial_stage',0) not in stages|{0}:raise ValueError('Unknown initial stage')
    if 'history' in s:
        shape(s['history'],('project','routes'),('project','routes'))
        if not isinstance(s['history']['project'],str) or not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_ -]{0,80}',s['history']['project']):
            raise ValueError('History project must name a sibling Workshop project')
        if s['checkpoint']!=0 or not isinstance(s['history']['routes'],dict):
            raise ValueError('History needs an unstarted sequel and named predecessor routes')
    if (s['checkpoint'] not in stages and 'history' not in s) or s['checkpoint'] in terminals or not s['routes']:
        raise ValueError('Choose a declared pre-ending checkpoint')
    covered=set()
    names=set()
    def steps(rows,allow_reload=False):
        if not isinstance(rows,list) or not 1<=len(rows)<=256:
            raise ValueError('Expected 1..256 test steps')
        for r in rows:
            if not isinstance(r,dict):raise ValueError('Invalid route step')
            if 'activate' in r:
                shape(r,['activate'])
                if r['activate'] not in refs:raise ValueError('Unknown reference '+str(r))
            elif 'use_alias' in r:
                shape(r,['use_alias'])
                if r['use_alias'] not in {a['name'] for a in b['aliases'] if a['fill']['kind']=='reference'}:
                    raise ValueError('Choose a placed-reference alias')
            elif 'reload_stage' in r:
                shape(r,['reload_stage'])
                if not allow_reload or type(r['reload_stage'])!=int or r['reload_stage'] not in stages:
                    raise ValueError('Use reload_stage in an ending route with a declared stage')
            elif 'talk' in r:
                shape(r,['talk'])
                speakers={c['alias'] for c in b.get('conversations',[])}
                if not any(a['name']==r['talk'] and a['id'] in speakers for a in b['aliases']):
                    raise ValueError('Choose a bound conversation alias')
            elif 'travel' in r:
                shape(r,['travel'])
                if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,80}',r['travel']):raise ValueError('Invalid travel cell')
            elif 'defeat' in r:
                shape(r,['defeat'])
                if r['defeat'] not in actors:raise ValueError('Choose an actor placed by this quest')
            elif 'supply' in r:
                shape(r,['supply','count'],['supply','count'])
                if r['supply'] not in items or type(r['count'])!=int or not 1<=r['count']<=999:
                    raise ValueError('Supply needs a quest-owned item and a positive count')
            elif 'stage' in r:
                shape(r,['stage','timeout','accelerate'])
                if r['stage'] not in stages or not 0<r.get('timeout',30)<=300 or type(r.get('accelerate',False))!=bool:
                    raise ValueError('Invalid stage wait '+str(r))
            elif 'menu' in r:
                shape(r,['menu','button'],['menu'])
                if not isinstance(r['menu'],str) or not r['menu'] or not isinstance(r.get('button',''),str):
                    raise ValueError('Invalid dialog step')
            elif 'item' in r:
                shape(r,['item','owner','count'],['item','owner','count'])
                if r['item'] not in items or r['owner'] not in {*refs,'Player'} or type(r['count'])!=int or r['count']<0:
                    raise ValueError('Invalid inventory assertion '+str(r))
            elif 'near' in r:
                shape(r,['near','radius'],['near','radius'])
                if len(r['near'])!=2 or any(n not in refs for n in r['near']) or not 0<r['radius']<=8192:
                    raise ValueError('Invalid proximity assertion')
            elif 'world' in r:
                shape(r,['world','enabled','attached'],['world','enabled'])
                placed={ref['editor_id'] for p in b.get('props',[]) for ref in p['placements']}
                if r['world'] not in placed or type(r['enabled'])!=bool or ('attached' in r and type(r['attached'])!=bool):
                    raise ValueError('World state needs a quest placement and boolean expectations')
            elif 'observe' in r:
                from quest_test import validate as validate_observations
                shape(r,['observe','timeout'])
                if not 0<r.get('timeout',5)<=60:raise ValueError('Observation timeout must be 0..60 seconds')
                validate_observations(dict(schema=1,name='route observation',quest=b['quest']['editor_id'],
                                           steps=[dict(label='observe',**{'assert':r['observe']})]))
                if any('capture' in rule for rule in r['observe']):raise ValueError('Route observations use current state')
            else:raise ValueError('Unknown route step '+str(r))
    if s['intro']!=[] or s.get('initial_stage',0)!=s['checkpoint']:steps(s['intro'])
    for route in s['routes']:
        shape(route,['name','ending','steps'],['name','ending','steps'])
        name=route['name']
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,49}',name) or name in names:
            raise ValueError('Use unique lowercase route names')
        names.add(name)
        covered.add(route['ending'])
        steps(route['steps'],allow_reload=True)
    if covered!=terminals or not terminals:
        raise ValueError(f'Ending coverage differs: blueprint {sorted(terminals)}, suite {sorted(covered)}')
    if 'history' in s and set(s['history']['routes'])!=names:
        raise ValueError('Each sequel route needs exactly one predecessor history')


class Routes(LiveQuest):
    def __init__(self,out,b):
        super().__init__(out,b['quest']['editor_id'])
        self.refs,self.items=bindings(b)
        self.aliases={a['name']:str(a['id']) for a in b['aliases']}
        self.reload_slot=None

    def form(self,name):
        return '00000014' if name=='Player' else f'{self.prefix|self.refs[name]:08X}'

    def steps(self,rows):
        for r in rows:
            if 'activate' in r:
                self.activate(self.refs[r['activate']])
            elif 'talk' in r or 'use_alias' in r:
                name=r.get('talk',r.get('use_alias'))
                alias=quest_runtime.inspect(self.quest).get('aliases',{}).get(self.aliases[name],{})
                if not alias.get('form_id') or ('talk' in r and not alias.get('is_actor')):raise ValueError('Unfilled or incompatible alias '+name)
                self.record(('talk to ' if 'talk' in r else 'use ')+name,{'form_id':alias['form_id']})
                self.activate_form(alias['form_id'])
            elif 'reload_stage' in r:
                if not self.reload_slot:raise ValueError('A route save slot is required for reload_stage')
                self.stage(r['reload_stage'])
                self.checkpoint_action('save',self.reload_slot)
                self.checkpoint_action('load',self.reload_slot)
                self.stage(r['reload_stage'])
            elif 'travel' in r:
                self.console('coc '+r['travel'])
                self.record('requested cell travel',r)
            elif 'defeat' in r:
                self.console(self.form(r['defeat'])+'.kill')
                self.record('simulated quest actor death',r)
            elif 'supply' in r:
                self.console(f"player.additem {self.prefix|self.items[r['supply']]:08X} {r['count']}")
                self.record('supplied test item',r)
            elif 'menu' in r:
                self.dialog(r['menu'],label=r.get('button'))
            elif 'stage' in r:
                if r.get('accelerate'):
                    self.console('set timescale to 2400')
                try:self.stage(r['stage'],r.get('timeout',30))
                finally:
                    if r.get('accelerate'):self.console('set timescale to 20')
            elif 'near' in r:
                positions=[self.call('inspect',kind='ckw.physics',formId=self.form(n))['position'] for n in r['near']]
                self.record('distance',dict(refs=r['near'],positions=positions,distance=dist(*positions)))
                if dist(*positions)>r['radius']:raise ValueError('References outside expected radius')
            elif 'world' in r:
                deadline=time.monotonic()+10
                while True:
                    ref=self.call('inspect',kind='ckw.physics',formId=self.form(r['world']))
                    enabled=not bool(ref['referenceFlags'] & 0x800)
                    attached=bool(ref['nodes'])
                    match=enabled==r['enabled'] and attached==r.get('attached',attached)
                    if match or time.monotonic()>=deadline:break
                    time.sleep(.3)
                self.record('world state',dict(reference=r['world'],form=ref['formId'],flags=ref['referenceFlags'],
                                               enabled=enabled,attached=attached,expected=r))
                if not match:raise ValueError('World state differs for '+r['world'])
            elif 'item' in r:
                fid=self.prefix|self.items[r['item']]
                deadline=time.monotonic()+5
                while True:
                    inv=self.call('inspect',kind='inventory',formId=self.form(r['owner']),limit=128)
                    count=sum(e['count'] for e in inv['items'] if e['formId']==fid)
                    if not count and len(inv['items'])>=128:raise ValueError('Inventory truncated')
                    if count==r['count'] or time.monotonic()>=deadline:break
                    time.sleep(.25)
                self.record('inventory',{**r,'observed':count})
                if count!=r['count']:raise ValueError('Item count differs')
            elif 'observe' in r:
                deadline=time.monotonic()+r.get('timeout',5)
                while True:
                    snap=quest_runtime.inspect(self.quest)
                    failures=check(snap,r['observe'],{})
                    if (snap.get('ok') and not failures) or time.monotonic()>=deadline:break
                    time.sleep(.35)
                self.record('observation',dict(snapshot=snap,failures=failures))
                if not snap.get('ok') or failures:raise ValueError('Observed state differs')

    def checkpoint_action(self,action,name):
        response=self.call('game',action=action,name=name)
        self.record(action,response)
        end=time.monotonic()+70
        while time.monotonic()<end:
            status=self.call('game',action='status')
            op=status.get('operation') or {}
            if op.get('operationId')==response['operationId']:
                phase=op['phase']
                if phase=='succeeded':
                    self.record(action+' completed',op)
                    return
                if phase in ('failed','cancelled'):raise RuntimeError(op)
            # Some save backends only confirm a new file, rather than a lifecycle event.
            if action=='save' and any(x['name']==name for x in self.call('game',action='list')['saves']):
                self.record('checkpoint on disk',name)
                return
            time.sleep(.4)
        raise TimeoutError(f'{action} {name}: {status}')


def check_ending(test,b,s,route):
    end=test.stage(route['ending'])
    is_failure=next(x for x in b['stages'] if x['index']==route['ending']).get('fail',False)
    terminal=end['stopped'] and not end['running'] if is_failure else end['completed']
    if not terminal or any(end['stages'][str(r['ending'])] for r in s['routes'] if r['ending']!=route['ending']):
        raise ValueError('Terminal state or ending exclusivity differs')
    return end


def history_routes(suite,route,history):
    """Follow named routes backwards, then play the resulting history oldest first."""
    chain=[]
    for previous,prior_suite in reversed(history):
        name=suite['history']['routes'][route['name']]
        route=next(r for r in prior_suite['routes'] if r['name']==name)
        chain.append((previous,prior_suite,route))
        suite=prior_suite
    return list(reversed(chain))


def run_routes(b,s,out,checkpoint,instance,history=None):
    validate(b,s)
    started=time.monotonic()
    report=dict(quest=b['quest']['editor_id'],checkpoint=checkpoint,planned=len(s['routes']),passed=[],failed=[],status='running')
    quest_runtime._atomic_json(out/'endings.json',report)
    try:
        test=Routes(out/'intro.json',b)
        if test.instance!=instance:raise RuntimeError('Test game changed before the intro')
        initial=test.stage(s.get('initial_stage',0))
        if initial['completed'] or (initial['running'] and not b['quest'].get('start_game_enabled')):
            raise RuntimeError('Expected the authored starting state in a fresh game')
        history=history or []
        for i,(previous,prior_suite) in enumerate(history):
            stem='history' if len(history)==1 else f'history-{i+1}'
            prior=Routes(out/(stem+'-intro.json'),previous)
            if prior.instance!=instance:raise RuntimeError('Test game changed before predecessor intro')
            prior.stage(prior_suite.get('initial_stage',0))
            prior.steps(prior_suite['intro'])
            prior.stage(prior_suite['checkpoint'])
        test.steps(s['intro'])
        test.stage(s['checkpoint'])
        if len(s['routes'])>1:test.checkpoint_action('save',checkpoint)
        for i,route in enumerate(s['routes']):
            report['current']=route['name']
            quest_runtime._atomic_json(out/'endings.json',report)
            t=Routes(out/('route-'+route['name']+'.json'),b)
            t.reload_slot=checkpoint+'_branch'+str(i+1)
            if t.instance!=test.instance:raise RuntimeError('Game instance changed')
            if i:
                if report['failed']:
                    modal=t.call('menu',action='describe')
                    if modal.get('messageBoxOpen') and modal.get('bodyText'):
                        t.dialog(modal['bodyText'])
                t.checkpoint_action('load',checkpoint)
            row=t.stage(s['checkpoint'])
            if any(row['stages'][str(r['ending'])] for r in s['routes']):raise ValueError('Dirty checkpoint')
            try:
                if history:
                    chain=history_routes(s,route,history)
                    completed=[]
                    for depth,(previous,prior_suite,selected) in enumerate(chain,1):
                        stem='history' if len(chain)==1 else f'history-{depth}'
                        prior=Routes(out/(stem+'-'+route['name']+'.json'),previous)
                        if prior.instance!=instance:raise RuntimeError('Test game changed before history replay')
                        prior.stage(prior_suite['checkpoint'])
                        prior.reload_slot=t.reload_slot
                        prior.steps(selected['steps'])
                        check_ending(prior,previous,prior_suite,selected)
                        completed.append((prior,previous,prior_suite,selected))
                    slot=checkpoint+'_history'+str(i+1)
                    t.checkpoint_action('save',slot)
                    t.checkpoint_action('load',slot)
                    for prior,previous,prior_suite,selected in completed:
                        check_ending(prior,previous,prior_suite,selected)
                        terminal=next((k for k,step in enumerate(selected['steps']) if step.get('stage')==selected['ending']),None)
                        if terminal is not None:
                            prior.steps([x for x in selected['steps'][terminal+1:] if 'item' in x])
                        t.record('loaded predecessor outcome',dict(quest=prior.quest,route=selected['name'],stage=selected['ending'],save=slot))
                    t.stage(s['checkpoint'])
                t.steps(route['steps'])
                end=check_ending(t,b,s,route)
                report['passed'].append(dict(route=route['name'],stage=end['stage']))
            except (OSError,ValueError,RuntimeError,KeyError) as error:
                t.record('route failed',str(error))
                report['failed'].append(dict(route=route['name'],error=str(error)))
        if report['failed']:raise ValueError('Failed routes: '+', '.join(r['route'] for r in report['failed']))
        report['status']='passed'
        report.pop('current',None)
    except BaseException as e:
        report.update(status='failed',error=str(e))
        raise
    finally:
        report['seconds']=round(time.monotonic()-started,2)
        quest_runtime._atomic_json(out/'endings.json',report)
    return report

