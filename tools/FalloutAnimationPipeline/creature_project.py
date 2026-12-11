"""Creature authoring projects: exported skin -> compatible donor -> independent CK records.

Builds remain outside live Data. Installation is an explicit, reversible operation;
it does not enable a plugin or claim that the creature has been tested in game.
"""
from __future__ import annotations
from pathlib import Path
import argparse
import csv
import html
import io
import json
import os
import re
import shutil
import subprocess
import time
import uuid

from installation import digest, write
from pipeline import game_directory
from production_build import lock

VERSION = 1
MAX_JSON = 1024 * 1024
KEYS = {'kind', 'version', 'id', 'display_name', 'donor', 'model_receipt',
        'animations', 'data', 'data_files', 'output', 'notes', 'physics', 'behavior'}
DEFAULT_DONOR = {'folder': 'molerat', 'race': '0001D810', 'npc': '0001D966'}


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON field: ' + key)
        result[key] = value
    return result


def _json(path, limit=MAX_JSON):
    path = Path(path)
    if path.stat().st_size > limit:
        raise ValueError('Creature JSON exceeds its supported size: ' + str(path))
    return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=_pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite JSON number')))


def _text(value, label, maximum=32767):
    if not isinstance(value, str) or not value or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise ValueError('Invalid ' + label)
    value.encode('utf-8')
    return value


def _outside_data(path):
    path = Path(path).resolve()
    if path.is_relative_to((game_directory() / 'Data').resolve()):
        raise ValueError('Authoring outputs must remain outside live game Data')
    return path


def _paths(path, config):
    base = Path(path).resolve().parent
    return {key: (base / config[key]).resolve() for key in ('model_receipt', 'animations', 'output')}


def _validate_layout(path, config, include_receipt=False):
    paths = _paths(path, config)
    inputs = [Path(path).resolve(), paths['model_receipt'], paths['animations']]
    inputs.extend((Path(path).parent / item['source']).resolve() for item in config.get('data_files', []))
    if config.get('physics'):
        inputs.append((Path(path).parent / config['physics']).resolve())
    if config.get('behavior'):
        behavior = (Path(path).parent / config['behavior']).resolve()
        inputs.append(behavior)
        if behavior.is_file():
            from creature_behavior import sources
            inputs.extend(sources(behavior))
    if include_receipt and paths['model_receipt'].is_file():
        inputs.extend(_receipt_files(paths['model_receipt']))
    if any(source.is_relative_to(paths['output']) for source in inputs):
        raise ValueError('Build output must be separate from the project and all input assets')
    if paths['output'].is_relative_to(paths['animations']):
        raise ValueError('Build output cannot sit inside animation inputs')


def _donor_sources():
    # Fast archive freshness identities, explicitly metadata rather than whole-
    # archive content hashes. Relevant decoded assets are checked by registration.
    data = game_directory() / 'Data'
    result = {}
    for name in ('Fallout4.esm', 'Fallout4 - Meshes.ba2', 'Fallout4 - Animations.ba2'):
        source = (data / name).resolve()
        stat = source.stat()
        result[str(source)] = dict(bytes=stat.st_size, mtime_ns=stat.st_mtime_ns,
                                   ctime_ns=stat.st_ctime_ns, file_id=stat.st_ino)
    return result


def read_project(path):
    config = _json(path)
    if not isinstance(config, dict) or set(config) - KEYS:
        raise ValueError('Unsupported creature project fields')
    if config.get('kind') != 'creature_project' or type(config.get('version')) is not int or config['version'] != VERSION:
        raise ValueError('Expected a version 1 creature_project')
    if not isinstance(config.get('id'), str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,39}', config['id']):
        raise ValueError('Creature identifier: one ASCII letter, followed by up to 39 letters, digits or underscores')
    _text(config.get('display_name'), 'display name', 128)
    donor = config.get('donor')
    if not isinstance(donor, dict) or set(donor) != {'folder', 'race', 'npc'}:
        raise ValueError('Donor requires folder, race and npc')
    if not isinstance(donor['folder'], str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,47}', donor['folder']):
        raise ValueError('Invalid vanilla donor actor folder')
    for key in ('race', 'npc'):
        if not isinstance(donor[key], str) or not re.fullmatch(r'00[0-9A-Fa-f]{6}', donor[key]) or int(donor[key], 16) == 0:
            raise ValueError('Donor ' + key + ' must be an eight-digit Fallout4.esm FormID')
    for key in ('model_receipt', 'animations', 'output'):
        _text(config.get(key), key)
    if 'physics' in config:
        _text(config['physics'], 'physics specification')
    if 'behavior' in config:
        _text(config['behavior'], 'behavior specification')
        if not config.get('physics'):
            raise ValueError('An authored behavior needs a native physics specification for its skeleton and ragdoll')
    if not isinstance(config.get('data', {}), dict):
        raise ValueError('Advanced CK data must be a JSON object')
    files = config.get('data_files', [])
    if not isinstance(files, list) or len(files) > 512:
        raise ValueError('At most 512 extra Data assets may be attached')
    from asset_package import relative
    destinations = set()
    for item in files:
        if not isinstance(item, dict) or set(item) != {'source', 'destination'}:
            raise ValueError('Each extra asset requires source and destination')
        _text(item['source'], 'extra asset source')
        destination = relative(_text(item['destination'], 'extra asset destination')).as_posix().lower()
        if destination in destinations or Path(destination).suffix in ('.esp', '.esl', '.esm'):
            raise ValueError('Duplicate extra asset or plugin replacement: ' + destination)
        destinations.add(destination)
    if 'notes' in config:
        notes = config['notes']
        if not isinstance(notes, str) or len(notes) > 65536 or any(ord(c) < 32 and c not in '\r\n\t' for c in notes):
            raise ValueError('Invalid creature notes')
        notes.encode('utf-8')
    paths = _paths(path, config)
    _outside_data(paths['output'])
    _validate_layout(path, config)
    return config


def new_project(path, identifier='MyCreature', display_name=None, donor=None):
    path = _outside_data(path)
    if path.exists():
        raise FileExistsError('A project already exists at ' + str(path))
    config = dict(kind='creature_project', version=VERSION, id=identifier,
                  display_name=display_name or identifier, donor=dict(donor or DEFAULT_DONOR),
                  model_receipt='assets/model-export.json', animations='animations',
                  data={}, data_files=[], output='build')
    raw = json.dumps(config, indent=2, ensure_ascii=False).encode('utf-8')
    # Validate in memory through the same reader before publishing the project.
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name('.' + path.name + '.' + uuid.uuid4().hex + '.json')
    try:
        write(temp, raw)
        read_project(temp)
        write(path, raw)
    finally:
        temp.unlink(missing_ok=True)
    (path.parent / 'animations').mkdir(exist_ok=True)
    (path.parent / 'assets').mkdir(exist_ok=True)
    return config


def _cancel(stop):
    if stop is not None and stop.is_set():
        raise InterruptedError('Creature operation cancelled between build steps')


def _receipt_files(receipt):
    value = _json(receipt)
    result = [Path(receipt).resolve()]
    for key in ('model', 'skeleton', 'profile'):
        item = Path(_text(value.get(key), 'model receipt ' + key))
        result.append((Path(receipt).parent / item).resolve())
    profile = _json(result[3])
    reference = Path(_text(profile.get('reference_path'), 'profile skeleton reference'))
    result.append((result[3].parent / reference).resolve())
    return result


def _inputs(path, config):
    paths = _paths(path, config)
    files = [Path(path).resolve(), *_receipt_files(paths['model_receipt'])]
    for suffix in ('*.fbx', '*.json'):
        files.extend(paths['animations'].rglob(suffix))
    files.extend((Path(path).parent / item['source']).resolve() for item in config.get('data_files', []))
    if config.get('physics'):
        files.append((Path(path).parent / config['physics']).resolve())
    if config.get('behavior'):
        from creature_behavior import sources
        files.extend(sources((Path(path).parent / config['behavior']).resolve()))
    backend = Path(__file__).resolve().parent
    for name in ('creature_project.py', 'creature_registration.py', 'creature_record_data.py',
                 'creature.py', 'asset_package.py', 'pipeline.py', 'profiles_manager.py',
                 'validate_hkx.py', 'hkx_annotations.py', 'root_motion.py', 'ba2_assets.py',
                 'installation.py', 'config.json', 'native_rig.py', 'havok_capsule.py', 'creature_retarget.py', 'creature_bodyparts.py'):
        files.append(backend / name)
    files.append(backend / 'tools/CEArchive/ce.exe')
    if config.get('behavior'):
        files.extend(backend / name for name in ('creature_behavior.py', 'behavior_xml.py',
                     'behavior_pipeline.py', 'behavior_registration.py'))
    return {str(p): digest(p) for p in sorted(set(files))}


def check(path, emit=print, stop=None):
    path = Path(path).resolve()
    config = read_project(path)
    paths = _paths(path, config)
    result = dict(ok=True, project=str(path), project_sha256=digest(path),
                  checks=[], errors=[], warnings=[], attachments=[], gameplay_verified=False)

    def entry(component, state, detail):
        result['checks'].append(dict(component=component, state=state, detail=str(detail)))
        if state == 'missing' or state == 'invalid':
            result['ok'] = False
            result['errors'].append(component + ': ' + str(detail))
        emit(component + ': ' + state + ' - ' + str(detail))

    _cancel(stop)
    from creature_registration import inspect_donor, audit_appearance, validate_settings
    donor_info = None
    try:
        result['donor_sources'] = _donor_sources()
        donor_info = inspect_donor(int(config['donor']['race'], 16), int(config['donor']['npc'], 16))
        if donor_info.get('donor') and donor_info['donor'] != config['donor']['folder']:
            raise ValueError('Selected Race/NPC uses a different donor actor folder')
        result['donor'] = donor_info
        result['attachments'] = donor_info.get('attachments', [])
        entry('Native donor records', 'record-template' if config.get('behavior') else 'donor-retained',
              'Native Race/Actor record defaults; animation graph, skeleton, attacks and body parts will be authored independently' if config.get('behavior') else
              'Independent copies retain graph semantics; custom native physics/body parts will be generated' if config.get('physics') else 'Independent copies will retain verified donor behavior, body parts and physics')
    except (ValueError, OSError, RuntimeError) as error:
        entry('Native donor records', 'invalid', error)
    _cancel(stop)
    try:
        result['data'] = validate_settings(config.get('data', {}), donor_info)
        entry('AI and gameplay attachments', 'authored' if config.get('data') else 'donor-retained', 'Typed references/ranges verified; all advanced native CK fields remain editable')
    except (ValueError, OSError, RuntimeError) as error:
        entry('AI and gameplay attachments', 'invalid', error)
    if paths['model_receipt'].is_file():
        try:
            _validate_layout(path, config, include_receipt=True)
            physics = str((path.parent / config['physics']).resolve()) if config.get('physics') else None
            options = {'authored_behavior': True} if config.get('behavior') else {}
            audit = audit_appearance(str(paths['model_receipt']), config['donor']['folder'], physics=physics, **options)
            result['appearance'] = audit
            if not audit.get('ok'):
                raise ValueError('; '.join(map(str, audit.get('errors', ['Exported skin is not compatible with the donor skeleton']))))
            entry('Exported skin and rig', 'authored', 'Current model and skeleton checked; native custom physics requested' if physics else 'Current model, exported skeleton and archived donor hierarchy/rest pose checked')
            if physics:
                entry('Native skeleton and ragdoll', 'authored', 'Physics specification validated; build generates matching native skeletons, bodies, joints and mappings')
            result['warnings'].extend(audit.get('warnings', []))
        except (ValueError, OSError, RuntimeError, KeyError) as error:
            entry('Exported skin and rig', 'invalid', error)
    else:
        entry('Exported skin and rig', 'missing', 'Export a selected armature and its weighted meshes from Blender first')
    _cancel(stop)
    if config.get('behavior'):
        try:
            from creature_behavior import check as check_behavior
            graph = check_behavior((path.parent / config['behavior']).resolve(),
                                   _receipt_files(paths['model_receipt'])[3])
            result['behavior'] = graph
            if not graph.get('ok'):
                raise ValueError('; '.join(map(str, graph.get('errors', ['Invalid behavior specification']))))
            entry('Animations and behavior', 'authored',
                  str(len(graph['clips'])) + ' animation slots; independent native movement, attack and ragdoll graph')
            result['warnings'].extend(graph.get('warnings', []))
        except (ValueError, OSError, RuntimeError, KeyError) as error:
            entry('Animations and behavior', 'invalid', error)
    elif not paths['animations'].is_dir():
        entry('Animation inputs', 'missing', 'Animation input folder does not exist')
    else:
        from creature import coverage
        try:
            coverage_info = coverage(config['donor']['folder'], paths['animations'], emit=emit)
            result['animation_coverage'] = coverage_info
            if coverage_info['unknown_fbx']:
                entry('Animation inputs', 'invalid', 'FBX names do not match donor clip slots: ' + ', '.join(map(str, coverage_info['unknown_fbx'])))
            else:
                entry('Animation inputs', 'authored' if coverage_info['covered'] else 'donor-retained',
                      str(len(coverage_info['covered'])) + ' replacement clips; other animations retain donor clips and events')
        except (ValueError, OSError, RuntimeError) as error:
            entry('Animation inputs', 'invalid', error)
    for item in config.get('data_files', []):
        source = (path.parent / item['source']).resolve()
        entry('Extra Data asset ' + item['destination'], 'authored' if source.is_file() else 'missing', source)
    if not config.get('physics'):
        result['warnings'].append('Donor skeletal physics/controller/ragdoll and behavior assumptions remain in use. Enable custom physics to author matching native assets.')
    result['warnings'].append('Native CK settings, animation-event delivery, AI navigation/combat and gameplay are not established by offline export checks.')
    if digest(path) != result['project_sha256']:
        raise ValueError('Creature project changed while checking')
    if result.get('donor_sources') is not None and _donor_sources() != result['donor_sources']:
        raise ValueError('Donor source files changed while checking')
    return result


def _package(stage, output):
    from asset_package import stage as package_stage, references, missing_dependencies
    data = stage / 'Data'
    files = sorted(p for p in data.rglob('*') if p.is_file()
                   and '.fap-creature-work' not in p.relative_to(data).parts
                   and not (p.parent == data and p.name.startswith('creature-') and p.name.endswith('-manifest.json')))
    by_name = {p.relative_to(data).as_posix().lower() for p in files}
    wanted = {str(v).replace('\\', '/') for p in files for v in references(p)}
    external = {v for v in wanted if v.lower() not in by_name}
    unresolved = missing_dependencies(external)
    if unresolved:
        raise ValueError('Missing creature assets; add them through data_files: ' + ', '.join(sorted(unresolved)))
    spec = dict(data_root=str(data), files=[p.relative_to(data).as_posix() for p in files],
                external_dependencies=sorted(external))
    spec_path = stage / 'package-spec.json'
    write(spec_path, json.dumps(spec, indent=2).encode())
    return package_stage(spec_path, output)


def _handoff(config, registration, output):
    rows = ''.join('<tr><td>' + html.escape(str(key)) + '</td><td>' + html.escape(str(value)) + '</td></tr>'
                   for key, value in registration.items() if key in ('plugin', 'race_form_local', 'npc_form_local', 'skin_form_local', 'armor_addon_form_local', 'behavior_project'))
    text = '<!doctype html><meta charset="utf-8"><title>Creature CK handoff</title><h1>' + html.escape(config['display_name']) + '</h1>'
    text += '<p>Open the new creature plugin in Creation Kit after explicit installation. Copy the Editor IDs below into the Object Window filter. The game load order is not changed.</p><table>' + rows + '</table>'
    text += '<p>Race: <b>' + html.escape(config['id'] + 'Race') + '</b>; Actor: <b>' + html.escape(config['id'] + 'Actor') + '</b>.</p>'
    text += '<ol><li>Race: review skeleton, behavior project/subgraphs, body parts, attacks, movement, collision/controller, footsteps, sounds and keywords.</li><li>Actor: review traits/skin, stats and actor values, AI Data, AI Packages, factions, combat style, spells, inventory and voice type.</li><li>Use native Actor Scripts/Properties, Quest aliases and Dialogue/Scenes for custom logic. Donor scripts are not silently copied to the new actor.</li><li>Skin Armor/Armor Addon: inspect race, biped slots, male/female model and material dependencies.</li><li>For replacement animations, inspect root motion, loops and HitFrame/footstep events. Metadata generation or gameplay still needs native validation.</li><li>Place a dedicated new reference and review navmesh and physical clearance before any future playtest.</li></ol>'
    text += '<p>' + ('This package authors its own native behavior graph, attacks, animation and physical skeletons and body-part targets. Its anatomy does not require a vanilla semantic bone prefix.' if config.get('behavior') else 'Custom native skeleton/ragdoll generation and all retained-clip retargets were independently read back. The retained graph requires its original ordered semantic bones and physical body prefix.' if config.get('physics') else 'This package retains the verified donor skeleton and physics.') + ' Offline validation does not demonstrate runtime AI/animation behavior.</p>'
    target = output / 'CK-handoff.html'
    write(target, text.encode('utf-8'))
    return target


def build(path, emit=print, stop=None):
    path = Path(path).resolve()
    config = read_project(path)
    paths = _paths(path, config)
    _validate_layout(path, config, include_receipt=True)
    with lock(paths['output'] / 'creature.lock'):
        audit = check(path, emit=emit, stop=stop)
        if not audit['ok']:
            raise ValueError('Creature is not ready to stage: ' + '; '.join(audit['errors']))
        inputs = _inputs(path, config)
        work = paths['output'] / 'builds' / (time.strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:8])
        work.mkdir(parents=True)
        _cancel(stop)
        from creature import build as clone
        # The exported profile was checked against the actual archived donor.
        # Do not silently reuse a separately edited profiles/<donor>.json cache.
        conversion_profile = _receipt_files(paths['model_receipt'])[3]
        native_receipt = None
        behavior_receipt = None
        physics = str((path.parent / config['physics']).resolve()) if config.get('physics') else None
        if config.get('behavior'):
            from native_rig import build as build_rig
            from creature_behavior import build as build_behavior
            build_rig(conversion_profile, physics, work / 'native-rig', donor=config['donor']['folder'])
            native_receipt = str(work / 'native-rig' / 'native-rig.json')
            graph = build_behavior((path.parent / config['behavior']).resolve(), conversion_profile,
                                   physics, native_receipt, 'fapc_' + config['id'].lower(),
                                   work / 'authored-behavior', emit=emit, stop=stop)
            source_actor = Path(graph['folder'])
            actor = work / 'Data/Meshes/Actors' / ('fapc_' + config['id'].lower())
            actor.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source_actor, actor)
            behavior_receipt = graph['report']
            manifest = dict(graph, folder=str(actor), donor=config['donor']['folder'],
                            profile=str(conversion_profile))
        else:
            manifest = clone(config['donor']['folder'], paths['animations'], work / 'Data',
                             clone_as='fapc_' + config['id'].lower(), fill_missing=True, allow_override=False,
                             profile=str(conversion_profile), emit=emit)
            if any(item['status'] == 'failed' for item in manifest['results']):
                raise ValueError('A creature animation failed conversion; inspect the private build folder')
        _cancel(stop)
        if physics and not behavior_receipt:
            from native_rig import build as build_rig
            from creature_retarget import retarget_retained, stage_character
            profile = _json(conversion_profile, 4 * MAX_JSON)
            native_receipt = build_rig(conversion_profile, physics, work / 'native-rig', donor=config['donor']['folder'])
            manifest['retargeted'] = retarget_retained(manifest, profile, emit=emit, stop=stop)
            manifest['character'] = stage_character(manifest['folder'], config['donor']['folder'], profile,
                                                   _json(physics)['controller'], work / 'character-authoring')
            actor_assets = Path(manifest['folder']) / 'characterassets'
            for name in ('Skeleton.hkx', 'Skeleton.nif'):
                shutil.copy2(work / 'native-rig' / name, actor_assets / name.lower())
            native_receipt = str(work / 'native-rig' / 'native-rig.json')
            _cancel(stop)
        from creature_registration import stage
        options = {'behavior_receipt': behavior_receipt} if behavior_receipt else {}
        registration = stage(manifest, config['id'], work, int(config['donor']['race'], 16),
                             int(config['donor']['npc'], 16), model_receipt=str(paths['model_receipt']),
                             settings=config.get('data', {}), display_name=config['display_name'],
                             physics=physics, native_rig_receipt=native_receipt, **options)
        from asset_package import relative
        for item in config.get('data_files', []):
            target = work / 'Data' / relative(item['destination'])
            if target.exists():
                raise ValueError('Extra Data asset would replace a generated creature file: ' + item['destination'])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2((path.parent / item['source']).resolve(), target)
        _cancel(stop)
        package = _package(work, work / 'package')
        if _inputs(path, read_project(path)) != inputs:
            raise ValueError('Creature inputs changed during build; the staged result was not published')
        if _donor_sources() != audit['donor_sources']:
            raise ValueError('Donor ESM/archives changed during build; stage a fresh build')
        handoff = _handoff(config, registration, work)
        report_path = work / 'creature-build.json'
        report = dict(ok=True, version=1, project=str(path), project_sha256=inputs[str(path)],
                      directory=str(work), report=str(report_path), inputs=inputs, registration=registration,
                      donor_sources=audit['donor_sources'],
                      plugin=registration['plugin'], package=package['report'], handoff=str(handoff),
                      checks=audit['checks'], attachments=registration.get('attachments', audit['attachments']),
                      warnings=audit['warnings'], gameplay_verified=False,
                      files={str(p): digest(p) for p in work.rglob('*') if p.is_file()})
        write(report_path, json.dumps(report, indent=2, default=str).encode())
        write(paths['output'] / 'latest-build.json', json.dumps(dict(report=str(report_path), sha256=digest(report_path)), indent=2).encode())
        emit('Creature staged: ' + str(report_path))
        return report


def latest(path):
    path = Path(path).resolve()
    config = read_project(path)
    pointer = _json(_paths(path, config)['output'] / 'latest-build.json')
    report_path = Path(pointer['report']).resolve()
    if digest(report_path) != pointer['sha256']:
        raise ValueError('Creature build report changed')
    report = _json(report_path, limit=32 * 1024 * 1024)
    if report.get('project') != str(path) or not report.get('ok') or _inputs(path, config) != report['inputs']:
        raise ValueError('Creature build inputs changed; stage a fresh build')
    if _donor_sources() != report['donor_sources']:
        raise ValueError('Donor source identities changed; stage a fresh build')
    for filename, sha in report['files'].items():
        if digest(filename) != sha:
            raise ValueError('Staged creature file changed: ' + filename)
    return report


def _metadata(path):
    path=Path(path).resolve();config=read_project(path);build=latest(path)
    pointer=_json(_paths(path,config)['output']/'latest-metadata.json')
    report_path=Path(pointer['report']).resolve()
    if digest(report_path)!=pointer['sha256'] or pointer['creature_build']!=build['report'] or pointer['creature_build_sha256']!=digest(build['report']):
        raise ValueError('Animation metadata is stale; generate CK animation data for the current build')
    report=_json(report_path,32*MAX_JSON)
    if report.get('source_report')!=build['report'] or not report.get('ck_verified'):
        raise ValueError('Animation metadata does not belong to the current checked creature')
    return report_path,report


def metadata_status(path):
    """Current-build status; call from the existing background worker."""
    try:
        report_path,report=_metadata(path)
        return dict(ready=True,report=str(report_path),files=len(report.get('selected_files',{})),
                    detail='Native CK animation data generated for this build; install it separately after the creature')
    except (ValueError,OSError,KeyError) as error:
        return dict(ready=False,detail='Build, then generate CK animation data: '+str(error))


def generate_metadata(path,emit=print,stop=None):
    """Generate native metadata in an isolated CK tree; do not activate/install."""
    path=Path(path).resolve();config=read_project(path)
    with lock(_paths(path,config)['output']/'creature.lock'):
        _cancel(stop);build=latest(path)
        from creature_metadata import generate
        output=game_directory()/'Tools/FAPCreatureMetadata'/(config['id'][:20]+'-'+uuid.uuid4().hex[:8])
        report=generate(build['report'],output,timeout=180,emit=emit)
        _cancel(stop)
        if not report.get('ck_verified') or not report.get('coverage',{}).get('complete') or not report.get('archive_comparison',{}).get('publishable'):
            raise ValueError('Native CK animation data did not pass validation; inspect '+str(output/'metadata.json'))
        report_path=output/'metadata.json'
        pointer=dict(report=str(report_path),sha256=digest(report_path),creature_build=build['report'],
                     creature_build_sha256=digest(build['report']))
        if latest(path)['report']!=build['report']:raise ValueError('Creature changed while generating animation data')
        write(_paths(path,config)['output']/'latest-metadata.json',json.dumps(pointer,indent=2).encode())
        emit('CK animation data generated: '+str(report_path))
        return dict(ok=True,report=str(report_path),files=len(report['selected_files']),installed=False,
                    activation_changed=False,gameplay_verified=False)


def install_metadata(path,emit=print,stop=None):
    """Install only checked owned animation data; keep native CK records intact."""
    path=Path(path).resolve();config=read_project(path)
    with lock(_paths(path,config)['output']/'creature.lock'):
        _cancel(stop);report_path,_=_metadata(path)
        from creature_metadata import install
        result=install(report_path,_paths(path,config)['output']/'metadata-installation.json',emit=emit)
        result.update(activation_changed=False,gameplay_verified=False)
        return result


def _editor_running():
    if os.name != 'nt':
        return False
    result = subprocess.run(['tasklist.exe', '/FI', 'IMAGENAME eq CreationKit.exe', '/FO', 'CSV', '/NH'],
                            capture_output=True, text=True, check=True, timeout=15,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return any(row and row[0].lower() == 'creationkit.exe' for row in csv.reader(io.StringIO(result.stdout)))


def _install(path, assets_only, emit, stop):
    path = Path(path).resolve()
    config = read_project(path)
    _validate_layout(path, config, include_receipt=True)
    with lock(_paths(path, config)['output'] / 'creature.lock'):
        _cancel(stop)
        report = latest(path)
        _cancel(stop)
        from asset_package import install as install_package
        package = _json(report['package'], limit=32 * 1024 * 1024)
        plugin = Path(report['plugin']).name
        if not assets_only and (game_directory() / 'Data' / plugin).exists() and _editor_running():
            raise RuntimeError('Close Creation Kit before replacing an existing creature plugin, or use Update assets only to preserve native edits')
        if assets_only:
            if not (game_directory() / 'Data' / plugin).is_file():
                raise ValueError('Install this creature for CK before updating assets only')
            package['files'] = [item for item in package['files']
                                if Path(item['relative']).suffix.lower() not in ('.esp', '.esl', '.esm')]
            if not package['files']:
                raise ValueError('This creature build has no non-plugin assets to update')
        # Immutable build reports get new paths every build. Ownership belongs to
        # the creature project, so use one stable install plan for its updates.
        plan = _paths(path, config)['output'] / 'installation-package.json'
        write(plan, json.dumps(package, indent=2).encode())
        _cancel(stop)  # An install transaction is atomic once it starts.
        installed = install_package(plan)
        result = dict(ok=True, project=str(path), build=report['report'], installation=installed,
                      plugin=plugin, assets_only=assets_only, activation_changed=False, gameplay_verified=False,
                      detail=('Creature assets updated; native plugin edits and load order unchanged.' if assets_only else
                              'Files installed for CK; load order unchanged. Open the plugin through native CK Data.'))
        write(_paths(path, config)['output'] / 'latest-install.json', json.dumps(result, indent=2).encode())
        emit(result['detail'])
        return result


def install(path, emit=print, stop=None):
    return _install(path, False, emit, stop)


def update_assets(path, emit=print, stop=None):
    """Update owned exported assets while preserving all native CK record edits."""
    return _install(path, True, emit, stop)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('new', 'check', 'build', 'latest', 'install', 'update-assets'))
    parser.add_argument('project')
    parser.add_argument('--id', default='MyCreature')
    args = parser.parse_args()
    result = new_project(args.project, args.id) if args.operation == 'new' else globals()[args.operation.replace('-', '_')](args.project)
    print(json.dumps(result, indent=2, default=str))
