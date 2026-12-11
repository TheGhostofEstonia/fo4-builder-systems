"""Repeatable FBX conversion, diagnostics, preview and optional NPC publication."""
from pathlib import Path
import argparse,json,sys
from pipeline import ROOT,convert,profile_data,MOTION_MODES
from installation import digest,write

def check_project(path,source=None,publish=False):
    """Cheap saved-project checks; never invoke Blender or mutate output files."""
    path=Path(path).resolve();project=json.loads(path.read_text(encoding='utf-8-sig'))
    def resolve(value):return (path.parent/Path(value)).resolve()
    fbx=Path(source).resolve() if source else resolve(project['source'])
    output=resolve(project.get('output',fbx.stem+'.hkx'))
    if not fbx.is_file() or fbx.suffix.lower()!='.fbx':raise ValueError('Choose an existing FBX source: '+str(fbx))
    if output.suffix.lower()!='.hkx' or output==fbx:raise ValueError('Choose a separate .hkx output filename')
    if output.exists() and not project.get('overwrite',False):raise ValueError('Output exists; enable overwrite or choose another output: '+str(output))
    if project.get('motion','in_place') not in MOTION_MODES:raise ValueError('Unknown root-motion mode')
    profile=project.get('profile','human_third')
    if Path(profile).suffix.lower()=='.json':profile=str(resolve(profile))
    profile_data(profile)
    inputs={str(path):digest(path),str(fbx):digest(fbx)}
    if Path(profile).suffix.lower()=='.json':inputs[profile]=digest(profile)
    for key in ('mapping','annotations','preview_skeleton','corrections'):
        if project.get(key):
            item=resolve(project[key])
            if not item.is_file():raise ValueError('Missing '+key+': '+str(item))
            inputs[str(item)]=digest(item)
    if project.get('corrections'):
        from pipeline import correction_signature
        correction_signature(resolve(project['corrections']))
    if not project.get('annotations'):
        sidecar=fbx.with_name(fbx.stem+'.annotations.json')
        if sidecar.is_file():inputs[str(sidecar)]=digest(sidecar)
    for name in project.get('preview_meshes',[]):
        item=resolve(name)
        if not item.is_file():raise ValueError('Missing preview mesh: '+str(item))
        inputs[str(item)]=digest(item)
    if publish and not project.get('npc'):raise ValueError('Project has no NPC publication target')
    if project.get('npc'):
        import math,re
        npc=project['npc'];plugin=resolve(npc['source_plugin'])
        if not plugin.is_file():raise ValueError('Missing NPC source plugin: '+str(plugin))
        if not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,47}',npc['identifier']):raise ValueError('Invalid NPC publication identifier')
        form=npc['form_id'];form=int(form,16) if isinstance(form,str) else int(form)
        if not 0<form<=0xffffffff:raise ValueError('NPC FormID must be a nonzero 32-bit value')
        if any(not math.isfinite(float(npc.get(k,v))) or float(npc.get(k,v))<0 for k,v in (('gap',1),('delay',2))):
            raise ValueError('NPC delay and gap must be finite and nonnegative')
        inputs[str(plugin)]=digest(plugin)
    return {'status':'ready','project':str(path),'source':str(fbx),'output':str(output),
            'profile':profile,'inputs_sha256':inputs,'publish_requested':publish,
            'scope':'File/settings preflight; conversion and in-game playback are checked separately'}

def run_project(path,source=None,publish=False,emit=print):
    preflight=check_project(path,source,publish)
    path=Path(path).resolve();project=json.loads(path.read_text(encoding='utf-8-sig'))
    if digest(path)!=preflight['inputs_sha256'][str(path)]:raise ValueError('Project changed during preflight; run again')
    def resolve(value):
        target=Path(value);return target if target.is_absolute() else path.parent/target
    fbx=Path(source).resolve() if source else resolve(project['source'])
    output=resolve(project.get('output',fbx.stem+'.hkx'))
    profile=project.get('profile','human_third')
    if Path(profile).suffix.lower()=='.json':profile=str(resolve(profile))
    # Annotations: an explicit project file, else FBX.annotations.json beside the source (Blender markers).
    events=resolve(project['annotations']) if project.get('annotations') else None
    receipt=convert(fbx,output,profile,project.get('overwrite',False),emit,motion=project.get('motion','in_place'),
                    retarget=project.get('retarget',True),mapping=resolve(project['mapping']) if project.get('mapping') else None,
                    annotations=events,footsteps=project.get('footsteps',False),loop=project.get('loop',False),
                    corrections=resolve(project['corrections']) if project.get('corrections') else None)
    from quality import analyze
    result={'preflight':preflight,'conversion':receipt,'quality':analyze(output,profile,project.get('loop',False))}
    if project.get('preview',False):
        from preview import build_preview
        result['preview']=str(build_preview(output,emit=emit,gender=project.get('preview_body','male'),profile=profile,
            meshes=[resolve(v) for v in project.get('preview_meshes',[])],skeleton=resolve(project['preview_skeleton']) if project.get('preview_skeleton') else None))
    if project.get('npc'):
        for item,expected in preflight['inputs_sha256'].items():
            if digest(item)!=expected:raise ValueError('Project input changed during conversion; run again: '+item)
        from publishing import build,install
        npc=project['npc'];plan=build(output,resolve(npc['source_plugin']),npc['form_id'],npc['identifier'],
            npc.get('repeat',False),npc.get('gap',1),npc.get('delay',2),npc.get('destination'))
        result['publication']=plan
        if publish:result['installation']=install(plan)
    elif publish:raise ValueError('Project has no NPC publication target')
    destination=output.with_suffix('.hkx.workflow.json');write(destination,json.dumps(result,indent=2).encode());emit('Workflow report: '+str(destination))
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__);commands=parser.add_subparsers(dest='command',required=True)
    run=commands.add_parser('run');run.add_argument('project',type=Path);run.add_argument('--source',type=Path);run.add_argument('--publish',action='store_true')
    check=commands.add_parser('check',help='Validate saved project paths/settings without exporting');check.add_argument('project',type=Path);check.add_argument('--source',type=Path);check.add_argument('--publish',action='store_true')
    qa=commands.add_parser('quality');qa.add_argument('animation',type=Path);qa.add_argument('--profile',default='human_third');qa.add_argument('--loop',action='store_true')
    comparison=commands.add_parser('compare',help='Compare decoded joints and diagnostics before/after correction')
    comparison.add_argument('before',type=Path);comparison.add_argument('after',type=Path)
    comparison.add_argument('--profile',default='human_third');comparison.add_argument('--loop',action='store_true')
    comparison.add_argument('--report',type=Path)
    actors=commands.add_parser('actors');actors.add_argument('plugin',type=Path)
    stage=commands.add_parser('stage');stage.add_argument('animation',type=Path);stage.add_argument('plugin',type=Path);stage.add_argument('npc');stage.add_argument('identifier');stage.add_argument('--repeat',action='store_true')
    install=commands.add_parser('publish');install.add_argument('plan',type=Path)
    update=commands.add_parser('update');update.add_argument('animation',type=Path);update.add_argument('slot')
    rollback=commands.add_parser('rollback');rollback.add_argument('receipt',type=Path)
    args=parser.parse_args()
    if args.command=='run':result=run_project(args.project,args.source,args.publish)
    elif args.command=='check':result=check_project(args.project,args.source,args.publish)
    elif args.command=='quality':
        from quality import analyze
        result=analyze(args.animation,args.profile,args.loop)
    elif args.command=='compare':
        from quality import compare
        result=compare(args.before,args.after,args.profile,args.loop)
        if args.report:write(args.report,json.dumps(result,indent=2).encode())
    elif args.command=='actors':
        from publishing import actor_choices
        result=actor_choices(args.plugin)
    elif args.command=='stage':
        from publishing import build
        result=build(args.animation,args.plugin,args.npc,args.identifier,args.repeat)
    elif args.command=='publish':
        from publishing import install
        result=install(args.plan)
    elif args.command=='update':
        from deployment import update
        result=update(args.animation,args.slot)
    else:
        from installation import rollback
        result=rollback(args.receipt)
    print(json.dumps(result,indent=2));return 0

if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError,RuntimeError) as error:print(str(error),file=sys.stderr);raise SystemExit(1)
