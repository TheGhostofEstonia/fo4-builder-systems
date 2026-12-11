"""Validated incremental original-mesh LOD and static-scene probe builds.

Reuses FAP's dependency order, project lock, content identity and atomic writer.
Native CK PreVis/precombine jobs are explicitly unavailable pending an isolated
worker and native product/record validation. Nothing here installs game files.
"""
import argparse
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

from . import GAME, PIPELINE, ROOT
from installation import digest, write
import production_build as fap

SUPPORTED = {'original_lod', 'radiance_probe'}
BLOCKED = {'previs', 'precombine', 'terrain_lod', 'native_probe'}


def read_json(path):
    path = Path(path)
    if path.stat().st_size > 16 * 1024 * 1024:
        raise ValueError('Build JSON exceeds 16 MiB')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, value):
    write(Path(path), (json.dumps(value, indent=2, allow_nan=False) + '\n').encode())


def files_under(root):
    root = Path(root).resolve()
    result = []
    for path in root.rglob('*'):
        if path.is_symlink() or (hasattr(path, 'is_junction') and path.is_junction()):
            raise ValueError('Build trees cannot contain links or junctions: ' + str(path))
        if path.is_file():
            result.append(path)
    return sorted(result)


def separate(source, work):
    if source == work or work.is_relative_to(source) or source.is_relative_to(work):
        raise ValueError('Build work must be separate from the complete source tree')
    if source == GAME / 'Data' or source.is_relative_to(GAME / 'Data'):
        raise ValueError('Use an isolated source tree, not installed game Data')
    if work == GAME or work.is_relative_to(GAME):
        raise ValueError('Build work must be outside the game installation')


def call(argv, folder, name, timeout):
    try:
        result = subprocess.run(list(map(str, argv)), cwd=folder, capture_output=True, text=True,
            timeout=timeout, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as error:
        def decoded(value):
            return value.decode('utf-8', errors='replace') if isinstance(value, bytes) else value or ''
        (folder / (name + '.log')).write_text(decoded(error.stdout) + '\n' + decoded(error.stderr) + '\nTIMEOUT', encoding='utf-8')
        raise RuntimeError(name + ' exceeded its deadline; retained log: ' + str(folder / (name + '.log'))) from error
    (folder / (name + '.log')).write_text(result.stdout + '\n' + result.stderr, encoding='utf-8')
    if result.returncode:
        raise RuntimeError(name + ' failed; inspect ' + str(folder / (name + '.log')))


def prepare(job, base, work):
    """Declare the actual backend, source tree, and tool closure before hashing."""
    if not re.fullmatch('[A-Za-z][A-Za-z0-9_-]{0,63}', job.get('id', '')):
        raise ValueError('Invalid build job id')
    if job.get('kind') in BLOCKED:
        raise ValueError(job['kind'] + ': native worker/output contract is not verified; no editor launched')
    if job.get('kind') not in SUPPORTED:
        raise ValueError('Unsupported build kind')
    source = (base / job['source_root']).resolve()
    separate(source, work)
    if not source.is_dir() or not files_under(source):
        raise ValueError('Source root must contain the complete isolated source assets')
    inputs = [source, Path(__file__), Path(sys.executable), ROOT / '__init__.py']
    value = dict(job, source_root=str(source))
    if job['kind'] == 'original_lod':
        adapter = (base / job['adapter_root']).resolve()
        separate(adapter, work)
        manifest = (base / job['instances']).resolve()
        inputs += [manifest, adapter / 'fo4_lod.py', adapter / 'fo4_lod_batch.py',
                   adapter / 'generator-build.json', adapter / 'research/generator-source/bin/Release/net8.0-windows']
        value.update(adapter_root=str(adapter), instances=str(manifest))
    else:
        source_file = (source / job['scene']).resolve()
        if not source_file.is_relative_to(source) or source_file.suffix.lower() != '.blend' or not source_file.is_file():
            raise ValueError('Probe scene must be a saved .blend inside source_root')
        if len(job['origin']) != 3 or not all(type(x) in (int, float) and math.isfinite(x) for x in job['origin']):
            raise ValueError('Probe origin requires three finite coordinates')
        if type(job.get('resolution', 64)) is not int or not 16 <= job.get('resolution', 64) <= 256:
            raise ValueError('Probe resolution must be 16..256')
        if type(job.get('samples', 64)) is not int or not 1 <= job.get('samples', 64) <= 1024:
            raise ValueError('Probe samples must be 1..1024')
        blender = (base / job['blender']).resolve()
        if not blender.is_file():
            raise ValueError('Blender executable is missing')
        # Full installed Blender runtime is an input, including Cycles, OCIO and
        # Python scripts. Ignore only generated Python bytecode, never assets.
        inputs += [ROOT / 'blender_probe.py', ROOT / 'probes.py', ROOT / 'build_probe_scan.py']
        value['tool_runtime'] = str(blender.parent)
        value.update(scene=str(source_file), blender=str(blender))
    value['inputs'] = [str(p) for p in inputs]
    return value


def identity(job, base, results):
    current = dict(job)
    if job.get('tool_runtime'):
        # Re-enumerate on both sides of the build, detecting added/removed tool
        # files as well as content edits. Bytecode is derived, never an input.
        current['inputs'] = job['inputs'] + [str(p) for p in files_under(job['tool_runtime'])
            if '__pycache__' not in p.parts and p.suffix != '.pyc']
    return fap.identity(current, base, results)


def validate_probe(path):
    from .probes import BASIS
    value = read_json(path)
    coefficients = value.get('coefficients_rgb')
    if value.get('basis') != BASIS or value.get('units') != 'scene_linear_radiance':
        raise ValueError('Probe basis/units do not match the renderer contract')
    if not isinstance(coefficients, list) or len(coefficients) != 3 or any(
        not isinstance(row, list) or len(row) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 65504 for v in row)
        for row in coefficients):
        raise ValueError('Probe needs twelve finite half-float-range coefficients')
    angle = value.get('solid_angle', 0)
    if type(angle) not in (int, float) or not math.isfinite(angle) or abs(angle - 4 * math.pi) > .001:
        raise ValueError('Probe does not cover the full sphere')
    faces = value.get('source', {}).get('faces', [])
    if len(faces) != 6 or len({face['path'] for face in faces}) != 6:
        raise ValueError('Probe must retain all six independent EXR faces')
    for face in faces:
        candidate = Path(face['path']).resolve()
        if not candidate.is_relative_to(Path(path).parent.resolve()) or not candidate.is_file() or digest(candidate) != face['sha256']:
            raise ValueError('Probe face is missing, changed, or outside the product directory')
        with candidate.open('rb') as stream:
            if stream.read(4) != b'\x76\x2f\x31\x01':
                raise ValueError('Probe face is not OpenEXR')
    return value


def validate_products(result):
    folder = Path(result['folder']).resolve()
    outputs = result.get('outputs', {})
    if not outputs or any(not Path(p).resolve().is_relative_to(folder) or not Path(p).is_file() or digest(p) != sha for p, sha in outputs.items()):
        raise ValueError('A declared build product is missing, changed, or outside its folder')
    if {str(p) for p in files_under(folder)} != set(outputs):
        raise ValueError('Build product inventory changed')
    if result['kind'] == 'radiance_probe':
        validate_probe(folder / 'probe.json')
    elif result['kind'] == 'original_lod':
        receipt = read_json(folder / 'lod/receipt.json')
        if receipt.get('runtime_radius_enforced') is not False or receipt.get('automatic_decimation') is not False:
            raise ValueError('Unexpected LOD output contract')
        for name, record in receipt['files'].items():
            path = (folder / 'lod/objects' / name).resolve()
            if not path.is_relative_to(folder / 'lod/objects') or digest(path) != record['sha256']:
                raise ValueError('LOD output inventory does not match the generator receipt')


def worker(job, folder):
    if job['kind'] == 'original_lod':
        # The adapter launches the pinned, tested 3.0.38-based batch generator.
        sys.path.insert(0, job['adapter_root'])
        try:
            from fo4_lod import Instance
            from fo4_lod_batch import generate_original_lod_batch
            instances = [Instance(**item) for item in read_json(job['instances'])]
            generate_original_lod_batch(instances, job['source_root'], folder / 'lod', generation_only=True)
        finally:
            sys.path.pop(0)
    else:
        scan = folder / 'source-dependencies.json'
        prefix = [job['blender'], '--background', '--factory-startup', '--disable-autoexec', '--python-exit-code', '1']
        call(prefix + ['--python', ROOT / 'build_probe_scan.py', '--', job['scene'], scan], folder, 'scan', 120)
        for name in read_json(scan)['external_files']:
            path = Path(name).resolve()
            if not path.is_relative_to(job['source_root']) or not path.is_file():
                raise ValueError('Untracked/missing Blender dependency; stage it inside source_root: ' + name)
        call(prefix + ['--python', ROOT / 'blender_probe.py', '--', '--source', job['scene'],
            '--output', folder / 'probe.json', '--origin', *map(str, job['origin']),
            '--resolution', str(job.get('resolution', 64)), '--samples', str(job.get('samples', 64))], folder, 'bake', 3600)
        value = validate_probe(folder / 'probe.json')
        provenance = value['source']
        if (Path(provenance['blend']).resolve() != Path(job['scene']) or
            provenance['sha256'] != digest(job['scene']) or provenance['origin_source_units'] != job['origin'] or
            provenance['resolution'] != job.get('resolution', 64) or provenance['cycles_samples'] != job.get('samples', 64) or
            provenance['source_file_saved'] is not False):
            raise ValueError('Probe provenance differs from the requested source, origin or bake settings')
    result = {'kind': job['kind'], 'folder': str(folder), 'outputs': {str(p): digest(p) for p in files_under(folder)},
        'runtime_verified': False, 'installed': False}
    validate_products(result)
    return result


def build(job, folder):
    folder.mkdir(parents=True)
    request = folder / 'build-job.json'
    save(request, job)
    # A fresh Python worker guarantees edited adapter code is actually imported;
    # a long-lived UI must never rebuild with an old sys.modules entry.
    code = 'import runpy,sys;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("lighting_lab.build_incremental",run_name="__main__")'
    call([sys.executable, '-c', code, ROOT.parent, '--worker', request], folder, 'worker', 3900)
    # Logs and worker inputs are also retained and protected by the cache.
    result = {'kind': job['kind'], 'folder': str(folder), 'outputs': {str(p): digest(p) for p in files_under(folder)},
        'runtime_verified': False, 'installed': False}
    validate_products(result)
    return result


def run(project, emit=print):
    project = Path(project).resolve()
    config = read_json(project)
    base = project.parent
    work = (base / config['work']).resolve()
    if config.get('schema') != 1:
        raise ValueError('Expected incremental build schema 1')
    if project == work or project.is_relative_to(work):
        raise ValueError('Project definition must be outside build work')
    # Reject unsupported jobs before creating output or executing any backend.
    jobs = [prepare(job, base, work) for job in fap.order(config['jobs'])]
    report = {'schema': 1, 'project': str(project), 'state': 'running', 'jobs': {},
              'native_previs_precombine_supported': False, 'installed': False}
    started = time.perf_counter()
    with fap.lock(work / 'build.lock'):
        try:
            for job in jobs:
                signature = identity(job, base, report['jobs'])
                cache = work / (job['id'] + '.json')
                old = read_json(cache) if cache.is_file() else {}
                reused = old.get('signature') == signature
                if reused:
                    try:
                        if not Path(old['result']['folder']).resolve().is_relative_to(work / 'products' / job['id']):
                            raise ValueError('Cached product is outside this job workspace')
                        validate_products(old['result'])
                    except (ValueError, KeyError, OSError):
                        reused = False
                if reused:
                    emit('Reusing ' + job['id'])
                    result = old['result']
                else:
                    emit('Building ' + job['id'])
                    folder = work / 'products' / job['id'] / (signature[:16] + '-' + uuid.uuid4().hex[:8])
                    result = build(job, folder)
                if identity(job, base, report['jobs']) != signature:
                    raise ValueError('Source or tool changed during build: ' + job['id'])
                entry = {'signature': signature, 'reused': reused, 'outputs': result['outputs'], 'result': result}
                save(cache, entry)
                report['jobs'][job['id']] = entry
            report['state'] = 'complete'
        except BaseException as error:
            report.update(state='failed', error=str(error))
            raise
        finally:
            report['elapsed_seconds'] = time.perf_counter() - started
            save(work / 'latest-run.json', report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', nargs='?')
    parser.add_argument('--worker')
    args = parser.parse_args()
    if args.worker:
        path = Path(args.worker).resolve()
        worker(read_json(path), path.parent)
    elif args.project:
        print(json.dumps(run(args.project), indent=2))
    else:
        parser.error('project is required')
