"""Package the small Blender add-on and record shipped source hashes."""
from pathlib import Path
import json,zipfile
from installation import ROOT,digest
def build():
    output=ROOT/'dist';output.mkdir(exist_ok=True)
    for name in ('install-history','test-sessions'):(ROOT/name).mkdir(exist_ok=True)
    package=ROOT/'blender_addon/fap_animation_studio';target=output/'FalloutAnimationStudio-3.3.0.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(package.rglob('*.py')):archive.write(path,path.relative_to(package.parent))
    sources=list(ROOT.glob('*.py'))+list(ROOT.glob('*.psc'))+list(ROOT.glob('*.md'))+list((ROOT/'profiles').glob('*.json'))+list((ROOT/'examples').glob('*.json'))+list(package.rglob('*.py'))
    report={'version':'3.3.0','addon':str(target),'addon_sha256':digest(target),
        'sources':{str(p.relative_to(ROOT)):digest(p) for p in sorted(sources)},
        'backend_revision':'2026-10-29-annotations',
        'runtime_verified':False,'verification':'See test-output/subgraphs/STATUS.md, test-output/studio and STUDIO_GUIDE.md. File and Blender checks are separate from live gameplay.'}
    (output/'release.json').write_text(json.dumps(report,indent=2));return report
if __name__=='__main__':print(json.dumps(build(),indent=2))
