"""Reusable saved-room/fixture authoring; native CK transactions are separate."""
import copy
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import re
import struct
import subprocess
import sys
import time
import uuid

from . import GAME, ROOT, TOOLS
from .audit import LIGHT_FIELDS, identity
from .fixture import rec, TAIL
from game_test.plugin_records import Record, records, packed, group, sub, zstr, replace_subs
from installation import write, digest, transact, enabled_lists
from publishing import prop, string

ROOM_PRESETS = {
    'neutral': {'ambient_rgb': [28, 30, 34], 'directional_rgb': [80, 84, 90], 'fog_near': 2000, 'fog_far': 12000},
    'warm': {'ambient_rgb': [36, 27, 20], 'directional_rgb': [100, 80, 60], 'fog_near': 1500, 'fog_far': 10000},
    'night': {'ambient_rgb': [8, 12, 22], 'directional_rgb': [20, 30, 60], 'fog_near': 2000, 'fog_far': 12000},
}
FIXTURE_PRESETS = {
    'warm': {'color': [255, 205, 160], 'radius': 650, 'shadow': False, 'emission_strength': 1},
    'cool_shadow': {'color': [210, 230, 255], 'radius': 650, 'shadow': True, 'emission_strength': 1},
    'green': {'color': [180, 255, 210], 'radius': 650, 'shadow': False, 'emission_strength': 1},
}
BASE_PANEL = 'CKWorldTools/CKWLightingLab/Matte.nif'
EMITTER_PANEL = 'CKWorldTools/CKWLightingLab/Emissive.nif'


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,39}', value):
        raise ValueError('Use an identifier of 1..40 letters, digits or underscores, starting with a letter')
    return value


def number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f'Expected a finite value from {low} to {high}')
    return value


def check_project(value):
    if not isinstance(value, dict) or value.get('schema') != 1:
        raise ValueError('Expected a lighting-room project with schema 1')
    identifier(value.get('id'))
    if value.get('room_preset') not in ROOM_PRESETS:
        raise ValueError('Choose a known room preset')
    fixtures = value.get('fixtures')
    if not isinstance(fixtures, list) or not 1 <= len(fixtures) <= 128:
        raise ValueError('A room needs 1..128 fixtures')
    names = []
    for fixture in fixtures:
        names.append(identifier(fixture.get('id')))
        if fixture.get('preset') not in FIXTURE_PRESETS:
            raise ValueError('Choose a known fixture preset')
        position = fixture.get('position')
        if not isinstance(position, list) or len(position) != 3:
            raise ValueError('Fixture positions need X/Y/Z in game units')
        for coordinate in position:
            number(coordinate, -1000000, 1000000)
        if not isinstance(fixture.get('switch', True), bool):
            raise ValueError('Fixture switch must be true or false')
        if 'radius' in fixture:
            radius = number(fixture['radius'], 1, 100000)
            if int(radius) != radius:
                raise ValueError('Native light radii use integer game units')
        if 'emission_strength' in fixture:
            number(fixture['emission_strength'], 0, 100000)
    if len(set(names)) != len(names):
        raise ValueError('Fixture identifiers must be unique')
    from .cues import validate_cue
    validate_cue(value.get('cue'), set(names))
    return value


def default_project(name='CKWRoomDemo'):
    return {'schema': 1, 'id': identifier(name), 'room_preset': 'neutral', 'fixtures': [
        {'id': 'Key', 'preset': 'cool_shadow', 'position': [0, 100, 170], 'switch': True},
        {'id': 'Fill', 'preset': 'warm', 'position': [-500, 100, 170], 'switch': True}]}


class RoomProject:
    """One user action records one whole assembly; rejected changes are atomic."""
    def __init__(self, value=None):
        self.data = copy.deepcopy(check_project(value or default_project()))
        self.undo_stack, self.redo_stack = [], []

    def replace(self, value):
        value = copy.deepcopy(check_project(value))
        if value == self.data:
            return False
        self.undo_stack.append(self.data)
        del self.undo_stack[:-100]
        self.data, self.redo_stack = value, []
        return True

    def undo(self):
        if not self.undo_stack:
            return False
        self.redo_stack.append(self.data)
        self.data = self.undo_stack.pop()
        return True

    def redo(self):
        if not self.redo_stack:
            return False
        self.undo_stack.append(self.data)
        self.data = self.redo_stack.pop()
        return True

    def save(self, path):
        write(path, json.dumps(self.data, indent=2).encode())


def room_lighting(source, preset):
    raw = bytearray(dict(source.subs()).get(b'XCLL', b''))
    if len(raw) < 92:
        raise ValueError('Interior-lighting data is shorter than the verified field prefix')
    mask = struct.unpack_from('<I', raw, 88)[0]
    fields = {name: (offset, fmt, bit) for name, offset, fmt, bit in LIGHT_FIELDS}
    for key, value in ROOM_PRESETS[preset].items():
        offset, fmt, bit = fields[key]
        struct.pack_into('<' + fmt, raw, offset, *(value if isinstance(value, list) else [value]))
        mask &= ~bit
        if key == 'ambient_rgb':
            # The ambient inheritance bit also owns directional ambient axes.
            for axis in range(6):
                raw[40+axis*4:43+axis*4] = bytes(value)
    struct.pack_into('<I', raw, 88, mask)
    return bytes(raw)


def _emitter(game, data, name, fixture, settings):
    reader = game/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly'
    sys.path.insert(0, str(reader))
    sys.path.insert(0, str(TOOLS/'mesh_paint_demo'))
    from pyn.pynifly import NifFile
    from fo4_files import write_bgsm
    folder = f'CKWorldTools/LightingProjects/{name}'
    material = f'{folder}/{fixture["id"]}.bgsm'
    linear = [(v/255/12.92 if v/255 <= .04045 else ((v/255+.055)/1.055)**2.4) for v in settings['color']]
    textures = [f'CKWorldTools/CKWLightingLab/Matte_{slot}.dds' for slot in ('d', 'n', 's')]
    write_bgsm(data/'Materials'/material, reader/'pyn/bgsmaterial.py', *textures,
               emissive=True, emission_color=linear, emission_strength=settings['emission_strength'])
    source = game/'Data/Meshes'/EMITTER_PANEL
    destination = data/'Meshes'/folder/(fixture['id']+'.nif')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NifFile(str(source)) as nif:
        for shape in nif.shapes:
            shape.shader.name = 'Materials\\' + material.replace('/', '\\')
            shape.shader._checked_for_materials = True
            shape.shader._materials = None
            shape.save_shader_attributes()
        nif.filepath = str(destination)
        nif.save()
    with NifFile(str(destination)) as check:
        if not check.shapes or any(shape.shader.name != 'Materials\\'+material.replace('/', '\\') for shape in check.shapes):
            raise ValueError('Fixture material binding did not survive NIF readback')
    return folder+'/'+fixture['id']+'.nif'


def _switch_script(name):
    return f'''Scriptname {name} extends ObjectReference
ObjectReference[] Property ControlledRefs Auto
Bool switchedOff = False
Bool changing = False
Event OnActivate(ObjectReference akActionRef)
    If changing
        Return
    EndIf
    changing = True
    switchedOff = !switchedOff
    Int i = 0
    While i < ControlledRefs.Length
        If ControlledRefs[i]
            If switchedOff
                ControlledRefs[i].DisableNoWait(True)
            Else
                ControlledRefs[i].EnableNoWait(True)
            EndIf
        EndIf
        i += 1
    EndWhile
    changing = False
EndEvent
Event OnLoad()
    changing = False
EndEvent
'''


def stage_project(project_path, game=GAME, log=print):
    project_path, game = Path(project_path).resolve(), Path(game).resolve()
    raw = project_path.read_bytes()
    project = check_project(json.loads(raw))
    name = project['id']
    output = ROOT/'projects'/name/'builds'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6])
    data = output/'Data'
    data.mkdir(parents=True)
    templates = {r.form_id: r for r in records(game/'Data/Fallout4.esm', {b'CELL', b'LIGH', b'STAT', b'ACTI'})
                 if r.form_id in (0x1F7A9, 0x491C5, 0x4A5C1, 0x517B0, 0xA3ABE)}
    if len(templates) != 5:
        raise ValueError('Verified vanilla room/light templates are missing')
    for asset in (game/'Data/Meshes'/BASE_PANEL, game/'Data/Meshes'/EMITTER_PANEL):
        if not asset.is_file():
            raise ValueError('Publish the material test-room assets first: '+str(asset))
    dependencies = [game/'Data/Meshes'/BASE_PANEL, game/'Data/Meshes'/EMITTER_PANEL]
    dependencies += [game/'Data/Textures/CKWorldTools/CKWLightingLab'/('Matte_'+slot+'.dds') for slot in ('d', 'n', 's')]
    dependency_hashes = {str(p): digest(p) for p in dependencies}
    cell_id, next_id = 0x01000800, 0x01000801
    objects, refs, placements, fixture_refs = [], [], [], {}
    def allocate():
        nonlocal next_id
        result, next_id = next_id, next_id+1
        return result
    def place(base, tag, position, rotation=(0, 0, 0), persistent=False, scale=1, vmad=None):
        form = allocate()
        values = [('EDID', zstr(name+tag)), ('NAME', struct.pack('<I', base)), ('DATA', struct.pack('<6f', *position, *rotation))]
        if scale != 1:
            values.append(('XSCL', struct.pack('<f', scale)))
        if vmad:
            values.append(('VMAD', vmad))
        refs.append(rec('REFR', form, values, 0x400 if persistent else 0))
        placements.append({'id': f'{form:08X}', 'base': f'{base:08X}', 'tag': tag, 'position': position})
        return form
    source = templates[0x1F7A9]
    cell = Record(b'CELL', cell_id, 0x80, replace_subs(source, {
        b'EDID': zstr(name), b'FULL': zstr(name+' lighting room'), b'XCLL': room_lighting(source, project['room_preset'])},
        remove=(b'XPRI', b'VISI', b'RVIS', b'PCMB')), TAIL)
    height = struct.unpack('<6h', dict(templates[0x4A5C1].subs())[b'OBND'])[5]
    place(0x32, 'Arrival', (0, -650, 16), persistent=True)
    for x in (-768, -256, 256, 768):
        for y in (-768, -256, 256, 768):
            place(0x491C5, 'Floor'+str(len(refs)), (x, y, 0))
            place(0x491C5, 'Ceiling'+str(len(refs)), (x, y, height), (math.pi, 0, 0))
    for v in range(-896, 897, 256):
        for side, pos, angle in [('N', (v, 928, 0), 0), ('S', (v, -928, 0), math.pi),
                                 ('E', (928, v, 0), -math.pi/2), ('W', (-928, v, 0), math.pi/2)]:
            place(0x4A5C1, side+str(len(refs)), pos, (0, 0, angle))
    script_name = name+'FixtureSwitch'
    script_needed = any(f.get('switch', True) for f in project['fixtures'])
    if script_needed:
        from production_authoring import compile_script
        script = data/'Scripts/Source/User'/(script_name+'.psc')
        write(script, _switch_script(script_name).encode())
        (data/'Scripts').mkdir(exist_ok=True)
        compiled = output/'script-build'
        compiled.mkdir()
        pex = compile_script(script, compiled)
        write(data/'Scripts'/pex.name, pex.read_bytes())
    for fixture in project['fixtures']:
        settings = {**FIXTURE_PRESETS[fixture['preset']], **{k: fixture[k] for k in ('radius', 'emission_strength') if k in fixture}}
        light_source = templates[0x517B0]
        light_data = bytearray(dict(light_source.subs())[b'DATA'])
        struct.pack_into('<I', light_data, 4, int(settings['radius']))
        light_data[8:11] = bytes(settings['color'])
        flags = struct.unpack_from('<I', light_data, 12)[0] & ~(0x1c00 | 0x4000 | 0x20000 | 0xa8)
        struct.pack_into('<I', light_data, 12, flags | (0x1000 if settings['shadow'] else 0))
        light_id, emitter_id, housing_id = allocate(), allocate(), allocate()
        objects.append(Record(b'LIGH', light_id, light_source.flags & ~0x20,
            replace_subs(light_source, {b'EDID': zstr(name+fixture['id']+'Light'), b'DATA': bytes(light_data)},
                         remove=(b'VMAD', b'SNAM', b'LNAM', b'WGDR', b'MODL', b'MODT')), TAIL))
        emitter = _emitter(game, data, name, fixture, settings)
        for form, tag, model in ((emitter_id, 'Emitter', emitter), (housing_id, 'Housing', BASE_PANEL)):
            objects.append(rec('STAT', form, [('EDID', zstr(name+fixture['id']+tag)),
                ('OBND', struct.pack('<6h', -85, -4, 0, 85, 4, 160)), ('MODL', zstr(model.replace('/', '\\'))),
                ('DNAM', struct.pack('<4f', 90, 0, 1, 1))]))
        x, y, z = fixture['position']
        light_ref = place(light_id, fixture['id']+'LightRef', (x, y, z), persistent=True)
        emitter_ref = place(emitter_id, fixture['id']+'EmitterRef', (x, y+35, z-150), persistent=True)
        fixture_refs[fixture['id']] = [light_ref, emitter_ref]
        place(housing_id, fixture['id']+'HousingRef', (x, y+36, z-150))
        if fixture.get('switch', True):
            switch_id = allocate()
            switch_fields = dict(templates[0xA3ABE].subs())
            objects.append(rec('ACTI', switch_id, [('EDID', zstr(name+fixture['id']+'Switch')),
                ('FULL', zstr(fixture['id']+' light switch')), ('OBND', switch_fields[b'OBND']), ('MODL', switch_fields[b'MODL'])]))
            values = string('ControlledRefs')+bytes((11, 1))+struct.pack('<I', 2)+b''.join(struct.pack('<HhI', 0, -1, r) for r in (light_ref, emitter_ref))
            vmad = struct.pack('<HHH', 6, 2, 1)+string(script_name)+b'\0'+struct.pack('<H', 1)+values
            place(switch_id, fixture['id']+'SwitchRef', (x+120, y+30, z-150), persistent=True, vmad=vmad)
    if project.get('cue'):
        from .cues import script_source
        from production_authoring import compile_script
        cue = project['cue']
        cue_script = name+'LightCue'
        script = data/'Scripts/Source/User'/(cue_script+'.psc')
        write(script, script_source(cue_script).encode())
        compiled = output/'cue-build'
        compiled.mkdir()
        pex = compile_script(script, compiled)
        write(data/'Scripts'/pex.name, pex.read_bytes())
        controlled = [ref for fixture_name in cue['fixtures'] for ref in fixture_refs[fixture_name]]
        properties = [string('ControlledRefs')+bytes((11, 1))+struct.pack('<I', len(controlled))+
                      b''.join(struct.pack('<HhI', 0, -1, r) for r in controlled),
                      string('StepTimes')+bytes((14, 1))+struct.pack('<I', len(cue['steps']))+
                      b''.join(struct.pack('<f', step['at']) for step in cue['steps']),
                      string('StepEnabled')+bytes((15, 1))+struct.pack('<I', len(cue['steps']))+
                      bytes(step['enabled'] for step in cue['steps']),
                      prop('AutoStart', 5, cue.get('auto_start', False)),
                      prop('RestoreOnFinish', 5, cue.get('restore_on_finish', False)),
                      prop('DebugLog', 5, cue.get('debug_log', False))]
        vmad = struct.pack('<HHH', 6, 2, 1)+string(cue_script)+b'\0'+struct.pack('<H', len(properties))+b''.join(properties)
        cue_id = allocate()
        switch_fields = dict(templates[0xA3ABE].subs())
        objects.append(rec('ACTI', cue_id, [('EDID', zstr(name+'CueControl')), ('FULL', zstr('Lighting cue control')),
                       ('OBND', switch_fields[b'OBND']), ('MODL', switch_fields[b'MODL'])]))
        place(cue_id, 'CueControllerRef', (0, -300, 20), persistent=True, vmad=vmad)
    persistent = b''.join(packed(r) for r in refs if r.flags & 0x400)
    temporary = b''.join(packed(r) for r in refs if not r.flags & 0x400)
    children = group(struct.pack('<I', cell_id), 6, group(struct.pack('<I', cell_id), 8, persistent)+group(struct.pack('<I', cell_id), 9, temporary))
    cells = group(b'CELL', 0, group(struct.pack('<I', (cell_id & 0xffffff)%10), 2,
        group(struct.pack('<I', (cell_id & 0xffffff)//10%10), 3, packed(cell)+children)))
    header = rec('TES4', 0, [('HEDR', struct.pack('<fII', 1, 1+len(objects)+len(refs), next_id & 0xffffff)),
        ('CNAM', zstr('CK World Tools Lighting Authoring')), ('MAST', zstr('Fallout4.esm')), ('DATA', bytes(8))])
    plugin = data/(name+'.esp')
    payload = packed(header)
    for sig in (b'STAT', b'ACTI', b'LIGH'):
        selected = b''.join(packed(r) for r in objects if r.signature == sig)
        if selected:
            payload += group(sig, 0, selected)
    plugin.write_bytes(payload+cells)
    readback = list(records(plugin))
    if len(readback) != 2+len(objects)+len(refs) or any(r.form_id >> 24 != 1 for r in readback[1:]):
        raise ValueError('Authored room contains invalid records or an unexpected override')
    for record in readback:
        record.subs()
    if project_path.read_bytes() != raw:
        raise ValueError('Project changed during staging; rebuild')
    if any(digest(Path(p)) != sha for p, sha in dependency_hashes.items()):
        raise ValueError('Fixture source assets changed during staging; rebuild')
    files = {p.relative_to(data).as_posix(): digest(p) for p in data.rglob('*') if p.is_file()}
    plan = {'schema': 1, 'id': name, 'build': str(output), 'game': str(game),
            'source': identity(project_path), 'master': identity(game/'Data/Fallout4.esm'),
            'files': files, 'external_dependencies': dependency_hashes, 'placements': placements, 'coc': 'coc '+name,
            'native_record_readback': True, 'papyrus_compiled': script_needed, 'gameplay_verified': False,
            'limits': ['Small diagnostic room; no PreVis or navmesh.', 'Standalone project undo is separate from native CK document undo.',
                       'Emission and companion lights share authored RGB; exposure/physical brightness still need art calibration.']}
    write(output/'plan.json', json.dumps(plan, indent=2).encode())
    log('Authored room staged: '+str(output/'plan.json'))
    return plan


def publish_project(plan_path):
    from .session import require_closed
    require_closed()
    path = Path(plan_path).resolve()
    if not path.is_relative_to((ROOT/'projects').resolve()):
        raise ValueError('Choose a staged Lighting Lab project plan')
    plan = json.loads(path.read_text())
    name = identifier(plan['id'])
    if Path(plan['game']).resolve() != GAME.resolve() or path.parent != Path(plan['build']).resolve():
        raise ValueError('Project build belongs to another installation or path')
    for source in ('source', 'master'):
        if digest(plan[source]['path']) != plan[source]['sha256']:
            raise ValueError('Project input changed; rebuild')
    for source, sha in plan['external_dependencies'].items():
        if digest(Path(source)) != sha:
            raise ValueError('Fixture dependency changed; rebuild: '+source)
    registry = ROOT/'projects'/name/'installed.json'
    owned = json.loads(registry.read_text()).get('files', {}) if registry.exists() else {}
    changes = {}
    for relative, expected in plan['files'].items():
        rel = PureWindowsPath(relative)
        allowed = str(rel).casefold() == (name+'.esp').casefold() or any(
            str(rel).casefold().startswith(prefix.casefold()) for prefix in (
                'Meshes\\CKWorldTools\\LightingProjects\\'+name+'\\',
                'Materials\\CKWorldTools\\LightingProjects\\'+name+'\\')) or str(rel).casefold() in (
                    ('Scripts/'+name+'FixtureSwitch.pex').replace('/', '\\').casefold(),
                    ('Scripts/Source/User/'+name+'FixtureSwitch.psc').replace('/', '\\').casefold(),
                    ('Scripts/'+name+'LightCue.pex').replace('/', '\\').casefold(),
                    ('Scripts/Source/User/'+name+'LightCue.psc').replace('/', '\\').casefold())
        if rel.drive or rel.root or '..' in rel.parts or not allowed:
            raise ValueError('Unexpected authored-room destination: '+relative)
        source = path.parent/'Data'/Path(*rel.parts)
        if not source.resolve().is_relative_to(path.parent) or digest(source) != expected:
            raise ValueError('Staged authored asset changed: '+relative)
        destination = GAME/'Data'/Path(*rel.parts)
        if destination.exists() and digest(destination) not in (expected, owned.get(str(destination))):
            raise ValueError('Installed asset is unowned or edited: '+str(destination))
        changes[destination] = source.read_bytes()
    hashes = {str(p): hashlib.sha256(raw).hexdigest() for p, raw in changes.items()}
    changes.update(enabled_lists(Path.home()/'AppData/Local/Fallout4', name+'.esp', ['Fallout4.esm']))
    changes[registry] = json.dumps({'plan': str(path), 'files': hashes}, indent=2).encode()
    return transact(changes, history=TOOLS/'install-history', label='Publish authored lighting room '+name)
