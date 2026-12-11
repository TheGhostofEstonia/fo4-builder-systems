"""Headless application handoff using new output folders and unchanged source hashes."""
import json
import os
from pathlib import Path
import subprocess
import time
import uuid

from installation import digest, write
from . import GAME, ROOT
from .material_files import inspect_png


def export_source(job_path, *, workspace=ROOT/'materials', executable=None):
    path = Path(job_path).resolve()
    job = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(job, dict) or job.get('schema') != 1 or set(job) != {'schema', 'app', 'source', 'source_sha256', 'images'}:
        raise ValueError('Expected a material export job with schema/app/source/source_sha256/images')
    app = job['app']
    source = Path(job['source'])
    source = source.resolve() if source.is_absolute() else (path.parent/source).resolve()
    if app not in ('blender', 'gimp') or source.suffix.casefold() != ('.blend' if app == 'blender' else '.xcf'):
        raise ValueError('Choose a .blend paint source or layered GIMP .xcf source')
    if digest(source) != job['source_sha256']:
        raise ValueError('Authoring source changed before export')
    images = job['images']
    if not isinstance(images, list) or not 1 <= len(images) <= (16 if app == 'blender' else 1):
        raise ValueError('Choose 1..16 Blender images or one GIMP visible composite')
    names = set()
    for image in images:
        required = {'name', 'color_space'} | ({'image'} if app == 'blender' else set())
        if not isinstance(image, dict) or not required <= set(image) or set(image)-required-{'swizzle', 'allow_channel_changes'}:
            raise ValueError('Unexpected material-export image fields')
        name = image['name']
        if not isinstance(name, str) or Path(name).name != name or '/' in name or '\\' in name or ':' in name or not name.lower().endswith('.png') or name.casefold() in names:
            raise ValueError('Choose unique plain PNG output names')
        names.add(name.casefold())
        if image['color_space'] not in ('linear', 'srgb'):
            raise ValueError('Declare image color space explicitly')
        swizzle = image.get('swizzle', ['r', 'g', 'b', 'a'])
        if not isinstance(swizzle, list) or len(swizzle) != 4 or any(x not in {'r', 'g', 'b', 'a', '0', '1', '1-r', '1-g', '1-b', '1-a'} for x in swizzle):
            raise ValueError('Channel mapping needs four rgba/0/1/1-channel values')
        if swizzle != ['r', 'g', 'b', 'a'] and image.get('allow_channel_changes') is not True:
            raise ValueError('Channel repacking/inversion is opt-in')
        if app == 'gimp' and swizzle != ['r', 'g', 'b', 'a']:
            raise ValueError('Perform GIMP channel edits in the XCF before composite export')
    output = Path(workspace).resolve()/'exports'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8])
    output.mkdir(parents=True)
    runtime = dict(job, source=str(source), output=str(output))
    write(output/'job.json', json.dumps(runtime, indent=2).encode())
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    env = os.environ.copy()
    if app == 'blender':
        if executable is None:
            config = json.loads((GAME/'Tools/FalloutAnimationPipeline/config.json').read_text())
            executable = config['blender']
        args = [str(executable), '--background', '--factory-startup', '--disable-autoexec', '--python',
                str(Path(__file__).with_name('material_blender.py')), '--', str(output/'job.json')]
    else:
        executable = executable or Path.home()/'AppData/Local/Programs/GIMP 3/bin/gimp-console-3.2.exe'
        env['GIMP3_DIRECTORY'] = str(Path(workspace).resolve()/'gimp-batch-profile')
        script = Path(__file__).with_name('material_gimp.py')
        command = 'namespace={}; exec(compile(open('+repr(str(script))+', encoding="utf-8").read(), '+repr(str(script))+', "exec"), namespace); namespace["export"]('+repr(str(output/'job.json'))+')'
        args = [str(executable), '--new-instance', '--no-data', '--no-fonts', '--no-splash', '--console-messages',
                '--batch-interpreter=python-fu-eval', '--batch', command, '--quit']
    result = subprocess.run(args, capture_output=True, text=True, env=env, creationflags=flags, timeout=180)
    write(output/'application.log', (result.stdout+result.stderr).encode('utf-8'))
    application_result = output/'application-result.json'
    if result.returncode or not application_result.is_file():
        raise ValueError('Authoring export failed; see '+str(output/'application.log'))
    report = json.loads(application_result.read_text())
    if set(report['files']) != {str(output/i['name']) for i in images}:
        raise ValueError('Authoring export returned an unexpected image set')
    for file, record in report['files'].items():
        if digest(file) != record['sha256']:
            raise ValueError('Authoring image changed after export')
        inspect_png(file)
    for dependency, expected in report.get('dependencies', {}).items():
        if digest(dependency) != expected:
            raise ValueError('External authoring image changed after export')
    if digest(source) != job['source_sha256']:
        raise ValueError('Authoring source changed during export')
    report.update({'schema': 1, 'app': app, 'source': {'path': str(source), 'sha256': job['source_sha256']},
                   'tool': {'path': str(Path(executable).resolve()), 'sha256': digest(executable)}})
    write(output/'export.json', json.dumps(report, indent=2).encode())
    return output/'export.json'
