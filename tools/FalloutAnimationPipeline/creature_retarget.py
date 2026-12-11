"""Retarget retained creature clips to a new rest pose without losing events or motion.

Vanilla graph reuse deliberately retains its indexed semantic bone prefix. New
bones may be appended; a different semantic topology needs its own behavior graph.
"""
from __future__ import annotations
from dataclasses import asdict
from pathlib import Path
import copy
import math
import struct
import tempfile

from installation import digest, write
from skeleton_pose import multiply, rotate
from validate_hkx import load_reader, validate


def compatible_prefix(source, target):
    """Keep both animation and native graph bone indices meaningful."""
    for rig in (source, target):
        bones, parents, poses = rig['bones'], rig['parents'], rig['reference_pose']
        if not 1 <= len(bones) <= 512 or len(set(bones)) != len(bones) or len(parents) != len(bones) or len(poses) != len(bones):
            raise ValueError('Invalid creature skeleton dimensions or duplicate bones')
        if parents[0] != -1 or any(type(p) is not int or not 0 <= p < i for i, p in enumerate(parents[1:], 1)):
            raise ValueError('Creature skeleton must have one root and parents before children')
        for pose in poses:
            if any(len(pose[k]) != width or any(not math.isfinite(v) for v in pose[k]) for k, width in (('translation', 3), ('rotation', 4), ('scale', 3))):
                raise ValueError('Skeleton reference pose contains invalid transforms')
            if abs(sum(v*v for v in pose['rotation']) - 1) > .001:
                raise ValueError('Skeleton reference rotation must be a unit quaternion')
    n = len(source['bones'])
    if target['bones'][:n] != source['bones'] or target['parents'][:n] != source['parents']:
        raise ValueError('Retained behavior requires the original ordered semantic bones/parents as a prefix; append new bones or author a new graph')
    for pose in source['reference_pose'] + target['reference_pose']:
        if any(abs(v - 1) > .001 for v in pose['scale']):
            raise ValueError('Rest-pose retargeting requires unit bone scale')
    return n


def _inverse(q):
    norm = sum(v * v for v in q)
    if not math.isfinite(norm) or norm < 1e-12:
        raise ValueError('Invalid rest or animation quaternion')
    return [-q[0] / norm, -q[1] / norm, -q[2] / norm, q[3] / norm]


def retarget_samples(animation, source, target):
    n = compatible_prefix(source, target)
    indices = animation.track_to_bone_indices
    if len(indices) != len(animation.tracks) or len(set(indices)) != len(indices) or any(i < 0 or i >= n for i in indices):
        raise ValueError('Animation has invalid or ambiguous source skeleton binding indices')
    reader = load_reader()
    result = copy.deepcopy(animation)
    result.tracks, result.bone_names = [], list(target['bones'])
    result.num_tracks = len(target['bones'])
    result.track_to_bone_indices = list(range(result.num_tracks))
    result.original_skeleton_name = target['bones'][0]
    by_bone = dict(zip(indices, animation.tracks))
    for i, rest in enumerate(target['reference_pose']):
        track = reader.TrackData()
        original = by_bone.get(i)
        if original is None:
            track.translations = [list(rest['translation']) for _ in range(animation.num_frames)]
            track.rotations = [list(rest['rotation']) for _ in range(animation.num_frames)]
            track.scales = [list(rest['scale']) for _ in range(animation.num_frames)]
        else:
            old = source['reference_pose'][i]
            basis = multiply(rest['rotation'], _inverse(old['rotation']))
            for frame in range(animation.num_frames):
                offset = rotate(basis, [a - b for a, b in zip(original.translations[frame], old['translation'])])
                track.translations.append([a + b for a, b in zip(rest['translation'], offset)])
                q = multiply(basis, original.rotations[frame])
                norm = math.sqrt(sum(v * v for v in q))
                if not math.isfinite(norm) or norm < 1e-10:
                    raise ValueError('Animation contains an invalid quaternion')
                track.rotations.append([v / norm for v in q])
                track.scales.append(list(original.scales[frame]))
        result.tracks.append(track)
    return result


def _source_animation(path, reader):
    """Inspect actual binding/float semantics the upstream reader does not expose."""
    if not 80 <= Path(path).stat().st_size <= 128 * 1024 * 1024:
        raise ValueError('Source clip has unsupported size')
    raw = Path(path).read_bytes()
    sections = reader._parse_hkx_sections(raw)
    data = sections['__data__']
    bounds = [data[k] for k in ('offset', 'data1', 'data2', 'data3', 'exports', 'end')]
    if bounds != sorted(bounds) or not all(0 <= x <= len(raw) for x in bounds):
        raise ValueError('Invalid source clip section bounds')
    objects = reader._parse_virtual_fixups(raw, data, sections['__classnames__']['offset'])
    animations = [i for i, kind in objects if kind == 'hkaSplineCompressedAnimation']
    bindings = [i for i, kind in objects if kind == 'hkaAnimationBinding']
    if len(animations) != 1 or len(bindings) != 1:
        raise ValueError('Retargeting requires one spline animation/binding')
    if animations[0] + 0x20 > data['data1'] - data['offset'] or bindings[0] + 0x54 > data['data1'] - data['offset']:
        raise ValueError('Source clip object exceeds data bounds')
    floats = struct.unpack_from('<I', raw, data['offset'] + animations[0] + 0x1c)[0]
    hint = struct.unpack_from('<I', raw, data['offset'] + bindings[0] + 0x50)[0]
    if floats or hint:
        raise ValueError('Retained clip retargeting currently requires normal transform-only clips; supply authored replacements for additive/float clips')
    animation = reader.load_fo4_animation(str(path))
    if not 2 <= animation.num_frames <= 100000 or animation.num_tracks > 512 or not math.isfinite(animation.duration) or animation.duration <= 0:
        raise ValueError('Unsupported source clip dimensions/duration')
    if len(animation.tracks) != animation.num_tracks:
        raise ValueError('Source animation track count disagrees')
    for track in animation.tracks:
        for key, width in (('translations', 3), ('rotations', 4), ('scales', 3)):
            values = getattr(track, key)
            if len(values) != animation.num_frames or any(len(row) != width or any(not math.isfinite(v) for v in row) for row in values):
                raise ValueError('Source animation contains invalid samples')
    return animation


def _copy_motion(source, target):
    """Restore the writer's validated fixed-length reference curve from source."""
    from root_motion import read_root_motion, replace_reference_samples
    motion = read_root_motion(source)
    if not motion['present']:
        return
    generated = read_root_motion(target)
    count = generated['sample_count']
    rows = motion['samples']
    # Same duration, uniformly sampled curves; preserve every source knot when
    # counts agree, otherwise resample at the generated animation's frame times.
    samples = []
    for i in range(count):
        at = i * (len(rows) - 1) / (count - 1)
        lo = min(int(at), len(rows) - 1)
        hi = min(lo + 1, len(rows) - 1)
        fraction = at - lo
        samples.append([a + (b - a) * fraction for a, b in zip(rows[lo], rows[hi])])
    replace_reference_samples(target, samples, up=motion['up'], forward=motion['forward'])


def verify_clip(source_path, target_path, source, target):
    reader = load_reader()
    original = _source_animation(source_path, reader)
    expected = retarget_samples(original, source, target)
    checked = validate(target_path, target['bones'], skeleton_name=target['bones'][0])
    if not checked['valid']:
        raise ValueError('Retargeted animation failed independent readback: ' + '; '.join(checked['errors']))
    actual = reader.load_fo4_animation(str(target_path))
    if actual.num_frames != expected.num_frames or abs(actual.duration - expected.duration) > 1e-5:
        raise ValueError('Retargeting changed animation timing')
    worst_t, worst_q, worst_s = 0., 0., 0.
    for a, b in zip(expected.tracks, actual.tracks):
        for x, y in zip(a.translations, b.translations):
            worst_t = max(worst_t, max(abs(v - w) for v, w in zip(x, y)))
        for x, y in zip(a.scales, b.scales):
            worst_s = max(worst_s, max(abs(v - w) for v, w in zip(x, y)))
        for x, y in zip(a.rotations, b.rotations):
            # Quaternion sign is immaterial; compare components after alignment.
            worst_q = max(worst_q, min(max(abs(v - w) for v, w in zip(x, y)), max(abs(v + w) for v, w in zip(x, y))))
    if worst_t > .02 or worst_q > .003 or worst_s > .001:
        raise ValueError(f'Retarget compression error exceeds tolerance: {worst_t}, {worst_q}, {worst_s}')
    events = [(a.time, a.text) for a in original.annotations]
    copied = [(a.time, a.text) for a in actual.annotations]
    if len(events) != len(copied) or any(abs(a[0] - b[0]) > 1e-5 or a[1] != b[1] for a, b in zip(events, copied)):
        raise ValueError('Retargeting changed annotation timing/text')
    from root_motion import read_root_motion
    old, new = read_root_motion(source_path), read_root_motion(target_path)
    if old['present']:
        if not new['present'] or any(abs(a - b) > .001 for a, b in zip(old['samples'][0] + old['samples'][-1], new['samples'][0] + new['samples'][-1])):
            raise ValueError('Retargeting changed root-motion endpoints')
        # Compare the entire resampled trajectory, not just its displacement.
        for i, row in enumerate(new['samples']):
            at = i * (len(old['samples']) - 1) / (len(new['samples']) - 1)
            lo = min(int(at), len(old['samples']) - 1)
            hi = min(lo + 1, len(old['samples']) - 1)
            wanted = [a + (b - a) * (at - lo) for a, b in zip(old['samples'][lo], old['samples'][hi])]
            if any(abs(a - b) > .001 for a, b in zip(row, wanted)):
                raise ValueError('Retargeting changed the sampled root trajectory')
    return dict(valid=True, max_translation_error=worst_t, max_quaternion_error=worst_q,
                annotations=len(events), frames=actual.num_frames, tracks=actual.num_tracks,
                source_sha256=digest(source_path), sha256=digest(target_path))


def retarget_clip(source_path, target_path, source, target):
    reader = load_reader()
    animation = _source_animation(source_path, reader)
    result = retarget_samples(animation, source, target)
    target_path = Path(target_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='fap-clip-', dir=target_path.parent) as temporary:
        staged = Path(temporary) / 'clip.hkx'
        reader.write_fo4_animation(str(staged), result)
        _copy_motion(source_path, staged)
        proof = verify_clip(source_path, staged, source, target)
        write(target_path, staged.read_bytes())
    proof['sha256'] = digest(target_path)
    return proof


def donor_profile(donor):
    from creature_registration import _asset
    with tempfile.TemporaryDirectory(prefix='fap-donor-rig-') as folder:
        path = Path(folder) / 'Skeleton.hkx'
        path.write_bytes(_asset(f'Actors/{donor}/CharacterAssets/Skeleton.hkx'))
        skeleton = load_reader().load_fo4_skeleton(str(path))
    if skeleton is None:
        raise ValueError('Archived donor skeleton cannot be decoded')
    return asdict(skeleton)


def retarget_retained(manifest, target, emit=print, stop=None):
    from creature_registration import _asset, _relative
    from creature import actor_files
    source = donor_profile(manifest['donor'])
    compatible_prefix(source, target)
    actor = Path(manifest['folder']).resolve()
    replaced = {'animations/' + row['clip'].lower().replace('\\', '/') for row in manifest['results']}
    reports = {}
    with tempfile.TemporaryDirectory(prefix='fap-retained-') as folder:
        for name in sorted(actor_files(manifest['donor'])):
            if not name.startswith('animations/') or not name.endswith('.hkx') or name in replaced:
                continue
            if stop and stop.is_set():
                raise InterruptedError('Creature build cancelled')
            original = Path(folder) / 'source.hkx'
            original.write_bytes(_asset(f'Actors/{manifest["donor"]}/{name}'))
            reports[name] = retarget_clip(original, actor / _relative(name), source, target)
    emit(f'Retargeted and independently decoded {len(reports)} retained clips to {len(target["bones"])} custom bones')
    return reports


def character_document(source, target, controller):
    """Extend indexed animation metadata; native graph semantic prefix stays fixed."""
    import xml.etree.ElementTree as ET
    root = ET.parse(source).getroot()
    strings = root.findall('./hksection/hkobject[@class="hkbCharacterStringData"]')
    mirrors = root.findall('./hksection/hkobject[@class="hkbMirroredSkeletonInfo"]')
    characters = root.findall('./hksection/hkobject[@class="hkbCharacterData"]')
    if len(strings) != 1 or len(mirrors) != 1 or len(characters) != 1:
        raise ValueError('Unsupported donor character descriptor layout')
    from behavior_xml import param
    for key in ('rigName', 'ragdollName'):
        param(strings[0], key).text = 'CharacterAssets\\Skeleton.hkx'
    pairs = param(mirrors[0], 'bonePairMap')
    original = [int(v) for v in (pairs.text or '').split()]
    count = len(original)
    if count > len(target['bones']) or any(v < 0 or v >= count for v in original) or any(original[v] != i for i, v in enumerate(original)):
        raise ValueError('Donor character mirror map is invalid')
    pairs.text = ' '.join(map(str, original + list(range(count, len(target['bones'])))))
    pairs.set('numelements', str(len(target['bones'])))
    lod = param(characters[0], 'numBonesPerLod')
    if (lod.text or '').strip():
        values = [int(v) for v in lod.text.split()]
        if any(v < 0 or v > count for v in values):
            raise ValueError('Unsupported donor bone LOD array')
        lod.text = ' '.join(str(len(target['bones']) if v == count else v) for v in values)
    shape = characters[0].find('.//hkobject[@class="hkbShapeSetup"]')
    if shape is None:
        raise ValueError('Donor character has no capsule controller setup')
    # Bethesda uses 69.99125 render units per Havok metre.
    def real(value):
        return str(struct.unpack('<f',struct.pack('<f',value / 69.99125))[0])
    param(shape, 'capsuleHeight').text = real(controller['height'])
    param(shape, 'capsuleRadius').text = real(controller['radius'])
    return root


def stage_character(actor, donor, target, controller, output):
    """Repack character metadata and verify the complete XML graph round trip."""
    from behavior_pipeline import tools_config, invoke, pack_verified
    from behavior_xml import save
    from creature_registration import _asset, _relative
    from creature import actor_files
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    tools = tools_config()
    candidates = [name for name in actor_files(donor) if name.startswith('characters/') and name.endswith('.hkx')]
    if len(candidates) != 1:
        raise ValueError('Custom rig needs one explicitly supported donor character descriptor')
    name = candidates[0]
    source = output / 'donor-character.hkx'
    source.write_bytes(_asset(f'Actors/{donor}/{name}'))
    invoke([tools['java'], '-jar', tools['jar'], 'unpack', source], output, 'unpack-character')
    tree = character_document(source.with_suffix('.xml'), target, controller)
    authored = output / 'custom-character.xml'
    save(tree, authored)
    # Schema-aware canonicalization handles signed small integer defaults.
    from behavior_xml import Templates
    tools['schemas'] = Templates(tools['resources'], tools['jar']).schemas
    proof = pack_verified(authored, tools, output)
    destination = Path(actor) / _relative(name)
    write(destination, authored.with_suffix('.hkx').read_bytes())
    return dict(path=name, sha256=digest(destination), proof=proof)


def verify_character(path, donor, target, controller):
    import xml.etree.ElementTree as ET
    from behavior_pipeline import tools_config, invoke
    from behavior_xml import Templates, canonical
    from creature_registration import _asset
    tools = tools_config()
    with tempfile.TemporaryDirectory(prefix='fap-character-audit-') as folder:
        work = Path(folder)
        old, new = work / 'source.hkx', work / 'target.hkx'
        old.write_bytes(_asset(f'Actors/{donor}/characters/{Path(path).name}'))
        new.write_bytes(Path(path).read_bytes())
        for p in (old, new):
            invoke([tools['java'], '-jar', tools['jar'], 'unpack', p], work, p.stem)
        expected = character_document(old.with_suffix('.xml'), target, controller)
        schemas = Templates(tools['resources'], tools['jar']).schemas
        if canonical(expected, schemas) != canonical(ET.parse(new.with_suffix('.xml')).getroot(), schemas):
            raise ValueError('Custom character descriptor differs from the verified donor metadata transformation')
    return dict(valid=True, sha256=digest(path))
