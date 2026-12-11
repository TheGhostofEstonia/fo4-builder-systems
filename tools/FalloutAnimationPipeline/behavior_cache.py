"""Content-keyed caches. Reuse requires checking the saved artifacts again."""
from pathlib import Path
import hashlib,json
from pipeline import ROOT,profile_path
from installation import digest,write

def key(values,files):
    payload={'values':values,'files':{str(Path(p).resolve()):digest(p) for p in sorted(set(map(Path,files)))}}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def pointer(kind,signature):return ROOT/'cache'/kind/(signature+'.json')

def build_cached(project,emit=print):
    from behavior_pipeline import read_project,tools_config,build
    from behavior_registration import checked_build
    config,profile=read_project(project);tools=tools_config();resources=tools['resources']
    files=[ROOT/n for n in ('behavior_pipeline.py','behavior_xml.py','pipeline.py','root_motion.py','validate_hkx.py')]
    files += [profile_path(config['profile']),Path(profile['reference_path']),tools['java'],tools['jar'],Path(tools['reader'])]
    files += [resources/p for p in ('Samples/ExampleRootBehavior.xml','Samples/Sample Behavior - Seeker Mine/Export/Behaviors/SeekerMineCoreBehavior.xml',
        'Samples/Sample Behavior - Seeker Mine/Export/Characters/SeekerMineCharacter.xml','Files/CharacterProject.xml','Files/CharacterController.xml')]
    files += [Path(s['animation']) for s in config['states']]
    signature=key(config,files);cache=pointer('behavior-builds',signature)
    if cache.exists():
        try:
            saved=json.loads(cache.read_text());path,result=checked_build(saved['receipt'])
            if digest(path)!=saved['receipt_sha256']:raise ValueError('Receipt changed')
            emit('Reusing checked behavior build');return result,True
        except (OSError,ValueError,KeyError):emit('Cached behavior changed or is missing; building a fresh copy')
    result=build(project,emit=emit);receipt=Path(result['work'])/'build.json'
    write(cache,json.dumps({'receipt':str(receipt),'receipt_sha256':digest(receipt)},indent=2).encode());return result,False

def stage_cached(receipt,source_plugin,cell,emit=print):
    from behavior_registration import stage,checked_plan,GAME
    base=GAME/'Data/Scripts/Source/Base'
    files=[Path(receipt),Path(source_plugin),ROOT/'behavior_registration.py',ROOT/'FAPBehaviorProbe.psc',GAME/'Papyrus Compiler/PapyrusCompiler.exe']
    files+=list(base.glob('*.psc'))+list(base.glob('*.flg'))
    signature=key({'cell':cell},files);cache=pointer('behavior-stages',signature)
    if cache.exists():
        try:
            saved=json.loads(cache.read_text());plan,_=checked_plan(saved['plan'])
            if digest(saved['plan'])!=saved['plan_sha256']:raise ValueError('Plan changed')
            emit('Reusing checked test actor and compiled script');return {**plan,'plan':saved['plan']},True
        except (OSError,ValueError,KeyError):emit('Cached test binding changed or is missing; staging a fresh copy')
    result=stage(receipt,source_plugin,cell);write(cache,json.dumps({'plan':result['plan'],'plan_sha256':digest(result['plan'])},indent=2).encode());return result,False

def metadata_key(plan_path):
    from behavior_registration import checked_plan,GAME
    from game_test.plugin_records import records,replace_subs
    plan,build=checked_plan(plan_path);parts=[]
    for record in records(plan['plugin']):
        if record.signature in (b'RACE',b'IDLE',b'AACT',b'NPC_'):
            payload=replace_subs(record,{},remove=(b'VMAD',)) if record.signature==b'NPC_' else record.payload
            parts.append((record.signature.decode(),record.form_id,record.flags,payload.hex()))
    # Build paths vary between identical builds; use Data-relative content IDs.
    assets={p:build['files'][p] for p in sorted(build['files'])}
    from behavior_ck import RUNTIME_DLLS
    stable_files=[GAME/'CreationKit.exe',GAME/'CreationKit.ini',ROOT/'behavior_ck.py']+[GAME/'Data'/name for name in plan['masters']]
    stable_files += [GAME/name for name in RUNTIME_DLLS if (GAME/name).exists()]
    return key({'records':parts,'assets':assets,'masters':plan['masters'],'flags':['--speed','--stance']},stable_files)

def checked_metadata(report,signature,plan_digest=None):
    from behavior_pipeline import safe_relative
    if report.get('cache_key')!=signature or report.get('exit_code')!=0:return False
    if plan_digest is not None and report.get('plan_sha256')!=plan_digest:return False
    work=Path(report['work'])
    try:
        return bool(report['outputs']) and all(digest(work/'Data'/safe_relative(p))==v['sha256'] for p,v in report['outputs'].items())
    except (OSError,ValueError,KeyError,TypeError):return False

def checked_sandbox(report,plan,build):
    """Metadata reuse does not imply the executable sandbox is still intact."""
    from behavior_pipeline import safe_relative
    work=Path(report['work']);data=work/'Data'
    files=[(data/safe_relative(p),sha) for p,sha in build['files'].items()]
    files += [(data/Path(plan['plugin']).name,plan['plugin_sha256']),
              (data/'Scripts/FAPBehaviorProbe.pex',plan['script_sha256']),
              (work/'CreationKit.exe',report['executable_sha256'])]
    try:
        from behavior_registration import GAME
        runtime=report['runtime_dlls']
        if {p.name.lower() for p in work.glob('*.dll')}!={n.lower() for n in runtime}:return False
        files += [(work/name,sha) for name,sha in runtime.items()]
        files.append((work/'CreationKit.ini',report['sandbox_ini_sha256']))
        files += [(data/name,digest(GAME/'Data'/name)) for name in plan['masters']]
        return all(digest(path)==sha for path,sha in files)
    except (OSError,KeyError):return False

def load_metadata(signature):
    cache=pointer('behavior-metadata',signature)
    if not cache.exists():return None
    try:
        saved=json.loads(cache.read_text())
        if digest(saved['report'])!=saved['report_sha256']:return None
        report=json.loads(Path(saved['report']).read_text())
        return report if checked_metadata(report,signature) else None
    except (OSError,ValueError,KeyError):return None

def save_metadata(signature,report):
    if report.get('exit_code')==0 and report.get('outputs') and report.get('state')!='inputs-changed':
        path=Path(report['work'])/'metadata.json'
        write(pointer('behavior-metadata',signature),json.dumps({'report':str(path),'report_sha256':digest(path)},indent=2).encode())
