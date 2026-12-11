"""Build a scrubbable skinned human or custom-profile HKX preview."""
from pathlib import Path
import argparse, uuid
from ba2_assets import extract
from pipeline import ROOT, load_config, profile_data, run
from validate_hkx import validate


def prepare_assets(gender='male'):
    if gender not in ('male','female'):raise ValueError('Unknown preview body')
    assets=ROOT/'reference/preview/meshes/actors/character/characterassets'
    from pipeline import game_directory
    archive=game_directory()/'Data/Fallout4 - Meshes.ba2'
    for name in (gender+'body.nif',gender+'hands.nif','skeleton.nif'):
        target=assets/name
        if not target.is_file():
            extract(archive,'meshes/actors/character/characterassets/'+name,target)
    return assets


def build_preview(source, output=None, emit=print, gender='male', profile='human_third', meshes=None, skeleton=None):
    source=Path(source).resolve();config=load_config()
    names=profile_data(profile)['bones']
    result=validate(source,names,reader_path=config['pynifly_reader'],skeleton_name=names[0])
    if not result['valid']:
        raise ValueError('Animation does not match the preview profile: '+ '; '.join(result['errors']))
    if profile!='human_third' and not meshes:raise ValueError('Supply skinned NIF meshes for a custom profile preview')
    assets=prepare_assets(gender) if not meshes else Path(meshes[0]).resolve().parent
    work=Path(output or ROOT/'exports/previews'/(source.stem+'-'+uuid.uuid4().hex[:8])).resolve()
    work.mkdir(parents=True,exist_ok=True)
    image=work/'pose.png'
    command=[config['blender'],'--background','--factory-startup','--python-exit-code','1','--python',ROOT/'render_skinned_preview.py',
         '--','--input',source,'--output',image,'--assets',assets,'--gender',gender,'--profile',profile,'--animate']
    if meshes:command.extend(['--meshes',*[str(Path(m).resolve()) for m in meshes]])
    if skeleton:command.extend(['--skeleton',str(Path(skeleton).resolve())])
    run(command,work,'skinned-preview',emit)
    return image.with_suffix('.blend')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('input',type=Path);parser.add_argument('--output',type=Path)
    parser.add_argument('--gender',choices=('male','female'),default='male')
    parser.add_argument('--profile',default='human_third');parser.add_argument('--meshes',nargs='+',type=Path);parser.add_argument('--skeleton',type=Path)
    args=parser.parse_args();print(build_preview(args.input,args.output,gender=args.gender,profile=args.profile,meshes=args.meshes,skeleton=args.skeleton))
