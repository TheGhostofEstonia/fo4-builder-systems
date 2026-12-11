"""One saved project -> convert, build, stage, CK metadata, optional game test."""
from pathlib import Path
import argparse,html,json,time,uuid
from installation import digest,write
from pipeline import ROOT,load_config,profile_data,convert
from behavior_pipeline import read_project
from behavior_cache import key,build_cached,stage_cached

def project_fingerprint(path):
    """Publishing must notice edits to source clips as well as the project JSON."""
    from pipeline import profile_path
    config,profile=read_project(path)
    files=[Path(s['animation']) for s in config['states']]+[profile_path(config['profile']),Path(profile['reference_path'])]
    if config.get('mapping'):
        p=Path(config['mapping']);files.append(p if p.is_absolute() else Path(path).resolve().parent/p)
    files+=list(ROOT.glob('*.py'))
    return key(config,files)

def materialize(path,work,emit):
    config,profile=read_project(path);tools=load_config();converted=[]
    for state in config['states']:
        source=Path(state['animation'])
        if source.suffix.lower() not in ('.hkx','.fbx'):raise ValueError('Choose FBX or validated HKX for '+state['name'])
        mode=state.get('root_motion','in_place')
        if mode!='in_place' and state.get('motion')=='in_place':state['motion']='animation_driven'
        if source.suffix.lower()=='.hkx':continue
        options={'motion':mode,'retarget':config.get('retarget',True),'mapping':config.get('mapping') or None}
        if options['mapping']:
            mapping=Path(options['mapping']);options['mapping']=str(mapping if mapping.is_absolute() else (Path(path).parent/mapping).resolve())
        files=[source]+[ROOT/p for p in ('pipeline.py','inspect_fbx.py','retarget_fbx.py','skeleton_pose.py','root_motion.py')]
        files += [Path(tools[k]) for k in ('hct','fbx_importer','fbx_converter','hko_template')]
        files += [Path(profile['reference_path']),Path(tools['pynifly_reader']),ROOT/'validate_hkx.py']
        if options['mapping']:files.append(Path(options['mapping']))
        signature=key({'profile':profile,'options':options},files)
        target=Path(config['output'])/'converted'/signature/(state['name']+'.hkx')
        from validate_hkx import validate
        record=target.with_suffix('.conversion.json');reusable=False
        if target.exists() and record.exists():
            try:
                cached=json.loads(record.read_text())
                reusable=cached['key']==signature and digest(target)==cached['sha256'] and validate(target,profile['bones'],reader_path=tools['pynifly_reader'],skeleton_name=profile['bones'][0])['valid']
            except (OSError,ValueError,KeyError):pass
        if reusable:emit('Reusing checked FBX conversion: '+state['name'])
        else:
            target.parent.mkdir(parents=True,exist_ok=True);convert(source,target,config['profile'],overwrite=True,emit=emit,**options)
            write(record,json.dumps({'key':signature,'sha256':digest(target)}).encode())
        state['animation']=str(target)
        converted.append({'name':state['name'],'reused':reusable,'source':str(source),'hkx':str(target)})
    target=work/'resolved-project.json';write(target,json.dumps(config,indent=2).encode())
    return target,converted

def save_report(report,path,latest):
    report['report']=str(path);write(path,json.dumps(report,indent=2).encode());write(latest,json.dumps(report,indent=2).encode())
    rows=''.join('<tr><td>'+html.escape(name)+'</td><td>'+html.escape(str(value.get('state','')))+'</td><td>'+html.escape(str(value.get('detail','')))+'</td></tr>' for name,value in report['steps'].items())
    links=''.join('<li><a href="'+Path(v).as_uri()+'">'+html.escape(k)+'</a></li>' for k,v in report.get('artifacts',{}).items() if v)
    page='<!doctype html><meta charset="utf-8"><title>Animation project report</title><style>body{font:16px system-ui;background:#18212b;color:#eef3f7;max-width:1050px;margin:40px auto;padding:20px}a{color:#90d9fd}table{border-collapse:collapse;width:100%}td,th{padding:12px;text-align:left;border-bottom:1px solid #52606a}p{line-height:1.6}</style>'
    page+='<h1>'+html.escape(report['id'])+'</h1><p>'+html.escape(report['summary'])+'</p><table><tr><th>Step</th><th>Result</th><th>Details</th></tr>'+rows+'</table><h2>Files and evidence</h2><ul>'+links+'</ul>'
    write(path.with_suffix('.html'),page.encode())

def run_project(path,test=False,cell=None,source_plugin=None,stop=None,emit=print):
    from behavior_ck import generate
    from behavior_probe import run as probe
    from behavior_registration import GAME
    path=Path(path).resolve();config,_=read_project(path);output=Path(config['output'])
    if config.get('profile','human_third')!='human_third':raise ValueError('The one-action test actor currently requires human_third. Other profiles can export graph files using Advanced > Build and validate and need their own Race/mesh integration.')
    work=output/'runs'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]);work.mkdir(parents=True)
    report_path=work/'report.json';latest=output/'latest-run.json'
    report={'id':config['id'],'project':str(path),'project_sha256':digest(path),'input_fingerprint':project_fingerprint(path),'state':'running','summary':'Preparing project',
        'steps':{},'artifacts':{'Project':str(path),'Report JSON':str(report_path)},'gameplay_verified':False}
    def checkpoint():
        if stop and stop.is_set():raise InterruptedError('Project stopped between steps')
    def step(name,fn):
        checkpoint();emit(name+'...');start=time.monotonic();report['steps'][name]={'state':'running'};save_report(report,report_path,latest)
        result=fn();report['steps'][name].update(state='complete',seconds=round(time.monotonic()-start,2));return result
    try:
        resolved,converted=step('Convert sources',lambda:materialize(path,work,emit));report['converted']=converted
        report['steps']['Convert sources']['detail']=str(len(converted))+' FBX clip(s); HKXs validated during build'
        build,reused=step('Build graph',lambda:build_cached(resolved,emit));receipt=Path(build['work'])/'build.json'
        report['steps']['Build graph']['detail']='Reused checked build' if reused else 'New x64 bundle, semantic readback passed'
        report['artifacts']['Build receipt']=str(receipt)
        source=Path(source_plugin or config.get('source_plugin',GAME/'Data/FAPAnimationLab.esp'))
        if not source.is_absolute():source=(path.parent/source).resolve()
        plan,reused=step('Stage test actor',lambda:stage_cached(receipt,source,cell or config.get('test_cell','FAPAnimationLab'),emit))
        report['steps']['Stage test actor']['detail']='Reused checked binding' if reused else 'Separate test Race/NPC and compiled script'
        report['artifacts']['Test plan']=plan['plan']
        metadata=step('Generate CK metadata',lambda:generate(plan['plan'],emit=emit,stop=stop,timeout=config.get('ck_timeout_seconds',120)));meta=Path(metadata['work'])/'metadata.json'
        report['artifacts']['CK metadata']=str(meta);report['metadata_coverage']=metadata['coverage']
        report['steps']['Generate CK metadata'].update(state='complete' if metadata['ck_verified'] else 'needs review',detail=('Reused; ' if metadata.get('cache_hit') else '')+str(len(metadata['coverage']['found_clips']))+' clips processed')
        if test:
            runtime=step('Game probe',lambda:probe(meta,seconds=config.get('probe_seconds',75),stop=stop,emit=emit))
            report['runtime']=runtime;report['artifacts']['Game evidence']=str(meta.parent/'runtime-probe.json')
            playback=(runtime['all_clips_observed'] or runtime.get('all_clip_clocks_observed',False)) and runtime.get('path_evidence',{}).get('verified',True)
            report['steps']['Game probe'].update(state='complete' if runtime['state_transitions_verified'] and playback and runtime.get('automatic_returns_verified') else 'needs review',detail='States: '+', '.join(runtime['entered_states'])+'; clip annotations: '+', '.join(runtime['clip_playback_observed'])+'; clip clocks: '+', '.join(runtime.get('clip_clock_observed',[]))+'; completed one-shots: '+', '.join(runtime.get('completed_one_shots',[])))
            if runtime.get('path_evidence',{}).get('required'):
                report['steps']['Game probe']['detail']+='; path/reset: '+('passed' if runtime['path_evidence']['verified'] else 'needs review')+' ('+str(len(runtime['path_evidence']['cycles']))+' cycles)'
        report['state']='prepared';report['summary']='Project prepared. Review the results before publishing.'
        if any(s['state']=='needs review' for s in report['steps'].values()):report['state']='needs-review';report['summary']='Artifacts are prepared; unresolved checks keep publication blocked. See the highlighted steps.'
    except BaseException as error:
        report.update(state='cancelled' if isinstance(error,InterruptedError) else 'failed',error=str(error),summary=str(error))
        for item in report['steps'].values():
            if item['state']=='running':item['state']=report['state'];item['detail']=str(error)
        save_report(report,report_path,latest);raise RuntimeError(str(error)+'\nProject report: '+str(report_path.with_suffix('.html'))) from error
    save_report(report,report_path,latest);emit('Project report: '+str(report_path.with_suffix('.html')));return report

def latest_project(path,check_current=True):
    path=Path(path).resolve();config,_=read_project(path);report=json.loads((Path(config['output'])/'latest-run.json').read_text())
    if check_current and (report['project']!=str(path) or report['project_sha256']!=digest(path)):raise ValueError('Project changed; run Build & check again')
    if check_current and report.get('input_fingerprint')!=project_fingerprint(path):raise ValueError('Source clips, skeleton, settings or pipeline changed; run Build & check again')
    return report

def publish_project(path):
    from behavior_registration import install
    report=latest_project(path)
    return install(report['artifacts']['Test plan'],report['artifacts']['CK metadata'])

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('project',type=Path);parser.add_argument('--test',action='store_true');parser.add_argument('--publish',action='store_true')
    args=parser.parse_args();print(json.dumps(publish_project(args.project) if args.publish else run_project(args.project,test=args.test),indent=2))
