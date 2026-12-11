"""Independent FO4 body-part targeting without un-authored donor gore assets.

The verified 101-byte BPND layout follows xEdit's wbDefinitionsFO4.pas.
Damage/limb values, bone targets and segment identities are retained. Severing,
exploding and cripple replacement geometry require separately authored assets.
"""
from __future__ import annotations

from pathlib import PureWindowsPath
import re
import struct

from game_test.plugin_records import Record, sub, zstr

BODY_PARTS = 0x01000804
PART_NAMES = ('Torso', 'Head', 'Eye', 'Look At', 'Fly Grab', 'Second Head',
              'Left Arm', 'Left Forearm', 'Right Arm', 'Right Forearm',
              'Left Leg', 'Left Shin', 'Left Ankle', 'Right Leg', 'Right Shin',
              'Right Ankle', 'Brain', 'Weapon', 'Root', 'Center of Mass', 'Pelvis',
              'Camera', 'Offset Root', 'Left Foot', 'Right Foot', 'Face Target')
GORE_REFERENCES = {b'BNAM', b'INAM', b'JNAM', b'CNAM', b'NAM2'}
MODEL_CACHES = {b'MODT', b'MODS', b'MODC', b'MODF', b'NAM5'}
BONE_FIELDS = {b'BPNN', b'BPNT', b'ENAM', b'FNAM'}


def _string(raw):
    if not raw or raw[-1:] != b'\0' or b'\0' in raw[:-1]:
        raise ValueError('Body-part text must be one terminated string')
    value = raw[:-1].decode('utf-8')
    if len(value) > 512 or any(ord(c) < 32 for c in value):
        raise ValueError('Invalid body-part text')
    return value


def _node_data(raw):
    if len(raw) != 101:
        raise ValueError('Body-part authoring requires the native 101-byte FO4 BPND layout')
    result = bytearray(raw)
    # Offsets4..63 contain only sever/explode resources, cut/gore transforms,
    # debris scales and replacement scales. The damage multiplier is0..3.
    result[4:64] = bytes(60)
    result[64] &= 0x06  # Keep Hit Reaction and Hit Reaction Default only.
    # Keep part type65, health66, ActorValue67..70, to-hit71, segment78.
    result[72:78] = bytes(6)
    result[79:101] = bytes(22)  # On-cripple art/debris/explosion/impact/scales/counts.
    return bytes(result)


def clone(source, identifier, skeleton_path, form_id=BODY_PARTS, bones=None, segment_map=None):
    """Return a new BPTD Record; caller assigns Race.GNAM and owns publication."""
    if source.signature != b'BPTD' or not 0 < len(source.payload) <= 1024 * 1024:
        raise ValueError('Choose a bounded native BPTD donor')
    if not isinstance(identifier, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,39}', identifier):
        raise ValueError('Invalid creature body-part identifier')
    if type(form_id) is not int or not 0x01000800 <= form_id < 0x02000000:
        raise ValueError('Body-part clone needs its own regular plugin FormID')
    path = PureWindowsPath(skeleton_path)
    if path.is_absolute() or path.drive or path.root or '..' in path.parts or path.suffix.lower() != '.nif' or not path.parts:
        raise ValueError('Use a bounded mesh-relative Skeleton.nif resource path')
    if any(ord(c) < 32 for c in str(path)) or any(c in str(path) for c in '<>"|?*:'):
        raise ValueError('Invalid skeleton resource path')
    fields = source.subs()
    if sum(sig == b'EDID' for sig, value in fields) != 1 or sum(sig == b'MODL' for sig, value in fields) != 1:
        raise ValueError('Ambiguous body-part editor/model identity')
    data = [raw for sig, raw in fields if sig == b'BPND']
    if not 1 <= len(data) <= 128 or sum(sig == b'BPNN' for sig, raw in fields) != len(data):
        raise ValueError('Body parts need one node/data group each')
    if sum(sig == b'BPTN' for sig, raw in fields) != len(data):
        raise ValueError('Body parts need one label per verified node/data group')
    for raw in data:
        _node_data(raw)
    labels = iter(PART_NAMES[raw[65]] if raw[65] < len(PART_NAMES) else 'Body Part' for raw in data)
    known = None if bones is None else {name.casefold():name for name in bones}
    if bones is not None and len(known)!=len(bones):
        raise ValueError('Body-part rig bone names must be unambiguous without case')
    if segment_map is not None:
        if not isinstance(segment_map,dict) or any(type(k) is not int or type(v) is not int or not 0<=k<=255 or not 0<=v<=255 for k,v in segment_map.items()):
            raise ValueError('Segment remap requires native byte indices')
        if any(raw[78] not in segment_map for raw in data):
            raise ValueError('Segment remap does not cover every retained body part')
    output = []
    for sig, raw in fields:
        if sig == b'EDID':
            raw = zstr(identifier + 'BodyParts')
        elif sig == b'MODL':
            raw = zstr(str(path))
        elif sig in MODEL_CACHES or sig in GORE_REFERENCES:
            continue
        elif sig == b'BPND':
            raw = _node_data(raw)
            if segment_map is not None:raw=raw[:78]+bytes([segment_map[raw[78]]])+raw[79:]
        elif sig == b'BPTN':
            # Master-file BPTN values are localized StringIDs, not inline text.
            raw = zstr(next(labels))
        elif sig in (b'NAM1', b'NAM4'):
            raw = b'\0'  # Required replacement model/gore bone strings, empty.
        elif sig in BONE_FIELDS:
            name = _string(raw)
            if known is not None and name and name.casefold() not in known:
                raise ValueError('Body-part target is absent from the authored rig: ' + name)
            if known is not None and name:raw=zstr(known[name.casefold()])
        output.append(sub(sig, raw))
    result = Record(b'BPTD', form_id, 0, b''.join(output), source.tail)
    inspect(result)
    return result


def author(source, identifier, skeleton_path, profile, spec, segments=(0,), form_id=BODY_PARTS):
    """Create native Root, Torso and optional Head targets for an unrelated rig.

    Havok filter tags BODY=2 and HEAD=1 select anatomical hints only. They are
    neither BPTD group ordinals nor its independent Part Type enum (Torso=0).
    Geometry segments are validated independently against the exported mesh.
    """
    import tempfile
    from pathlib import Path
    from native_rig import profile as read_profile, physics_spec
    from game_test.plugin_records import packed, records
    rig=read_profile(profile);physics=physics_spec(spec,rig)
    if not isinstance(segments,(list,tuple,set,frozenset)) or not segments or any(type(v) is not int or not 0<=v<=255 for v in segments):
        raise ValueError('Body parts need actual exported geometry segment indices')
    available=set(segments)
    # Reuse the verified native layout, path/identity checks and gore stripping.
    # The selected groups below receive entirely new targets, not donor bones.
    clean=clone(source,identifier,skeleton_path,form_id=form_id)
    groups=[];current=[]
    for sig,raw in clean.subs():
        if sig==b'BPTN':
            if current:groups.append(current)
            current=[]
        if current or sig==b'BPTN':current.append((sig,raw))
    if current:groups.append(current)
    by_type={}
    for group in groups:
        data=[raw for sig,raw in group if sig==b'BPND']
        if len(data)!=1:raise ValueError('Body-part template has ambiguous node data')
        by_type.setdefault(data[0][65],group)
    if 0 not in by_type:raise ValueError('Body-part template needs a native Torso group')
    if 18 not in by_type:raise ValueError('Body-part template needs a native Root group')
    main=physics['bodies'][0]['bone']
    head=next((body['bone'] for body in physics['bodies'] if body.get('body_part',0)==1 and body['bone']!=main),None)
    if head is not None and 1 not in by_type:raise ValueError('Body-part template needs a native Head group')
    torso_segment=0 if 0 in available else min(available)
    roles=[(0,'Torso',main,torso_segment)]
    if head is not None:roles.append((1,'Head',head,1 if 1 in available else torso_segment))
    # Root is the animation hierarchy base, even when it has no physical body.
    # Append it so the existing Torso/Head targets and data remain unchanged.
    roles.append((18,'Root',rig['bones'][0],torso_segment))
    fields=[(b'EDID',zstr(identifier+'BodyParts')),(b'MODL',zstr(str(PureWindowsPath(skeleton_path))))]
    for part_type,label,bone,segment in roles:
        for sig,raw in by_type[part_type]:
            if sig==b'BPTN':raw=zstr(label)
            elif sig in BONE_FIELDS:raw=zstr(bone)
            elif sig==b'BPND':
                value=bytearray(_node_data(raw));value[65]=part_type;value[78]=segment;raw=bytes(value)
            elif sig==b'DNAM':raw=b'\0'  # No inherited graph-specific twist variable.
            fields.append((sig,raw))
    result=Record(b'BPTD',form_id,0,b''.join(sub(sig,raw) for sig,raw in fields),source.tail)
    inspect(result)
    known=set(rig['bones'])
    if any(_string(raw) not in known for sig,raw in result.subs() if sig in BONE_FIELDS):
        raise ValueError('Authored body-part target is absent from the current rig')
    with tempfile.TemporaryDirectory(prefix='fap-authored-bodyparts-') as temporary:
        path=Path(temporary)/'BodyParts.esp';path.write_bytes(packed(result));readback=list(records(path))
        if len(readback)!=1 or readback[0].signature!=b'BPTD' or readback[0].form_id!=form_id or readback[0].payload!=result.payload:
            raise ValueError('Authored body-part native record readback disagrees')
        inspect(readback[0])
    return result


def inspect(record):
    """Read back the no-gore contract; returns targeting metadata for reports."""
    if record.signature != b'BPTD':
        raise ValueError('Expected native body-part data')
    fields = record.subs()
    if any(sig in GORE_REFERENCES | MODEL_CACHES for sig, raw in fields):
        raise ValueError('Body-part data still includes donor gore/model caches')
    if any(raw != b'\0' for sig, raw in fields if sig in (b'NAM1', b'NAM4')):
        raise ValueError('Body-part data still includes replacement assets')
    parts = []
    current = {}
    for sig, raw in fields:
        if sig == b'BPNN':
            if current:
                parts.append(current)
            current = dict(bone=_string(raw))
        elif sig == b'BPNT':
            current['vats_target'] = _string(raw)
        elif sig == b'BPND':
            if _node_data(raw) != raw:
                raise ValueError('Body-part node retains gore flags/resources')
            current.update(damage_multiplier=struct.unpack_from('<f', raw)[0],
                           flags=raw[64], part_type=raw[65], health_percent=raw[66],
                           actor_value=f'{struct.unpack_from("<I", raw, 67)[0]:08X}',
                           to_hit=raw[71], segment=raw[78])
    if current:
        parts.append(current)
    if not parts or any('part_type' not in part or 'vats_target' not in part for part in parts):
        raise ValueError('Incomplete body-part node/data group')
    return dict(form_id=f'{record.form_id:08X}', editor_id=record.editor_id,
                parts=parts, gore='disabled; no custom gore assets authored', gameplay_verified=False)
