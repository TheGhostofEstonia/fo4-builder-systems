"""Model-backed quest objects placed relative to exterior anchors or in master interior cells."""
import math
import struct
from pathlib import PureWindowsPath

from quest_native_records import Record, TAIL, _identifier, _integer, _list, _script, _shape, _text, sub, zstr


def prepare(blueprint, plan):
    models = blueprint.get('props', [])
    if not models:
        return
    own = len(plan['masters']) << 24
    local = plan.setdefault('local_forms', {})
    from quest_contacts import allocations
    reserved_ids, reserved_names = allocations(blueprint.get('contacts', []), plan)
    names = set(reserved_names)
    for actor in blueprint.get('actors', []) + blueprint.get('contacts', []):
        names.update((actor['editor_id'].casefold(), (actor['editor_id'] + 'Ref').casefold()))
    def claim(row, signature):
        edid = row['editor_id']
        _identifier(edid, 'prop EditorID')
        fid = own | _integer(row['local_id'], 0x801, 0xFFFFFF, 'prop ID')
        if str(fid) in local or row['local_id'] in reserved_ids or edid.casefold() in names:
            raise ValueError('Duplicate quest prop identity: ' + edid)
        local[str(fid)] = signature
        names.add(edid.casefold())
    for model in _list(models, 'prop models', 128):
        _shape(model, ('editor_id', 'local_id', 'type', 'model', 'bounds', 'placements'), ('name','start_stage','outcome_start'), 'prop')
        sig = model['type']
        if sig not in ('ACTI', 'STAT', 'MISC', 'KEYM'):
            raise ValueError('Unsupported quest prop type')
        claim(model, sig)
        _text(model['model'], 'model path', 259)
        mesh = PureWindowsPath(model['model'])
        if mesh.anchor or '..' in mesh.parts or mesh.suffix.lower() != '.nif':
            raise ValueError('Use a NIF path relative to Meshes')
        b = model['bounds']
        if not isinstance(b, list) or len(b) != 6 or any(type(v) != int or not -32768 <= v <= 32767 for v in b) or any(b[i] >= b[i+3] for i in range(3)):
            raise ValueError('Expected min/max XYZ bounds')
        if 'name' in model:
            _text(model['name'], 'object name', 150)
        if 'start_stage' in model:
            _integer(model['start_stage'], 1, 65534, 'start stage')
            if sig != 'ACTI' or model['start_stage'] not in {s['index'] for s in plan['stages']}:
                raise ValueError('An activation starter needs an ACTI and a declared stage')
        if 'outcome_start' in model:
            from quest_outcomes import validate
            if sig!='ACTI' or 'start_stage' in model:
                raise ValueError('An outcome starter needs its own activator')
            validate(model['outcome_start'],plan)
        if ('start_stage' in model or 'outcome_start' in model) and len(starter_name(model))>38:
            raise ValueError('Choose a shorter starter EditorID for the Papyrus compiler')
        for ref in _list(model['placements'], 'prop placements', 128):
            interior='interior_cell' in ref
            coords='position' if interior else 'offset'
            _shape(ref, ('editor_id','local_id','interior_cell' if interior else 'anchor',coords), ('yaw','alias','initially_disabled'), 'prop placement')
            if type(ref.get('initially_disabled',False)) is not bool:
                raise ValueError('initially_disabled must be a boolean')
            claim(ref, 'REFR')
            if interior:
                _integer(ref['interior_cell'],1,own-1,'master interior cell')
            else:
                _integer(ref['anchor'], 1, 0xFFFFFF, 'anchor')
            if not isinstance(ref[coords], list) or len(ref[coords]) != 3 or not all(type(v) in (float,int) and math.isfinite(v) and abs(v)<=(32768 if interior else 4096) for v in ref[coords]):
                raise ValueError('Expected XYZ offsets within the local area')
            if type(ref.get('yaw',0)) not in (int,float) or not math.isfinite(ref.get('yaw',0)):
                raise ValueError('Invalid yaw')
            if 'alias' in ref:
                plan['aliases'].append(dict(id=ref['alias'], name=ref['editor_id'], optional=False,
                                            fill=dict(kind='reference',form=own | ref['local_id'])))


def starter_name(model):
    return 'Start_' + model['editor_id']


def sources(models,plan=None):
    result={starter_name(m): f"""Scriptname {starter_name(m)} extends ObjectReference
Quest Property Story Auto Const
Event OnActivate(ObjectReference who)
    If who == Game.GetPlayer() && Story.GetStage() < {m['start_stage']} && !Story.IsCompleted()
        Story.SetStage({m['start_stage']})
    EndIf
EndEvent
""" for m in models if 'start_stage' in m}
    from quest_outcomes import starter_script
    result.update({starter_name(m):starter_script(starter_name(m),m['outcome_start'],plan) for m in models if 'outcome_start' in m})
    return result


def base_record(model, own=0x01000000):
    fields = [('EDID', zstr(model['editor_id']))]
    if 'start_stage' in model or 'outcome_start' in model:
        attachment = _script(starter_name(model), [dict(name='Story', form=own | 0x800)])
        fields.append(('VMAD', struct.pack('<3H',6,2,1) + attachment))
    fields.append(('OBND', struct.pack('<6h', *model['bounds'])))
    if 'name' in model:
        fields.append(('FULL', zstr(model['name'])))
    fields.append(('MODL', zstr(model['model'])))
    if model['type'] in ('MISC','KEYM'):
        fields.append(('DATA', struct.pack('<If', 0, 0)))
    return Record(model['type'].encode(), own | model['local_id'], 0,
                  b''.join(sub(k,v) for k,v in fields), TAIL)
