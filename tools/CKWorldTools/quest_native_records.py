"""Fallout 4 QUST records and VMAD bindings for the Quest Workshop.

This module only builds bytes or reads a plugin; it never installs or overwrites
files. Layouts follow research/wbDefinitionsFO4.pas (QUST 10590+, VMAD 3912+).
The caller resolves form types, compiles scripts, and controls installation.
"""
from __future__ import annotations

from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'FalloutAnimationPipeline'))
from game_test.plugin_records import Record, records, sub, packed, group, zstr

FORM_ID = 0x01000800
TAIL = b'\0\0\0\0\x83\0\0\0'  # Fallout 4 record version 131.
MAX_ITEMS = 4096


def _shape(value, required, optional=(), label='object'):
    if not isinstance(value, dict) or set(value) - set(required) - set(optional) or set(required) - set(value):
        raise ValueError(f'{label} needs {", ".join(required)}; unsupported or missing fields')
    return value


def _integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f'{label} must be an integer in {low}..{high}')
    return value


def _boolean(value, label):
    if type(value) is not bool:
        raise ValueError(f'{label} must be true or false')
    return value


def _text(value, label, maximum=65534):
    if not isinstance(value, str) or '\0' in value:
        raise ValueError(f'{label} must be text without NUL characters')
    try:
        raw = value.encode('utf-8')
    except UnicodeError as error:
        raise ValueError(f'{label} is not valid Unicode') from error
    if len(raw) > maximum:
        raise ValueError(f'{label} is too long (maximum {maximum} UTF-8 bytes)')
    return value


def _identifier(value, label, script=False):
    _text(value, label, 255 if script else 99)
    pattern = r'[A-Za-z_][A-Za-z0-9_]*(?::[A-Za-z_][A-Za-z0-9_]*)*' if script else r'[A-Za-z_][A-Za-z0-9_]*'
    if not re.fullmatch(pattern, value):
        raise ValueError(f'{label} must be a valid {"Papyrus script name" if script else "identifier"}')
    return value


def _list(value, label, maximum=MAX_ITEMS):
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(f'{label} must be a list with at most {maximum} entries')
    return value


def _unique(values, label):
    if len(set(values)) != len(values):
        raise ValueError(f'Duplicate {label}')


def _plugin_name(value, label, extensions=('esp',)):
    _text(value, label, 100)
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_. -]*\.(?:' + '|'.join(extensions) + ')', value, re.I):
        raise ValueError(f'{label} must be a safe plugin basename')
    if value.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *('COM'+str(i) for i in range(1, 10)), *('LPT'+str(i) for i in range(1, 10))}:
        raise ValueError(f'{label} uses a reserved Windows filename')
    return value


def _form(value, masters, label, own=False):
    _integer(value, 1, 0xFFFFFFFF, label)
    quest = (len(masters) << 24) | 0x800
    if value >> 24 >= len(masters) and not (own and value == quest):
        raise ValueError(f'{label} must reference a declared master' + (' or this quest' if own else ''))
    return value


def validate_plan(plan):
    """Validate the record-only plan without reading any files or changing it."""
    _shape(plan, ('schema', 'plugin', 'quest', 'stages', 'objectives', 'aliases'), ('masters', 'local_forms', 'travel_packages'), 'plan')
    _integer(plan['schema'], 1, 1, 'schema')
    _plugin_name(plan['plugin'], 'plugin')
    masters = plan.get('masters', ['Fallout4.esm'])
    _list(masters, 'masters', 253)
    if not masters or masters[0] != 'Fallout4.esm':
        raise ValueError('The first master must be Fallout4.esm')
    for master in masters:
        _plugin_name(master, 'master', ('esm', 'esp', 'esl'))
    _unique([name.casefold() for name in masters], 'master')
    if plan['plugin'].casefold() in {name.casefold() for name in masters}:
        raise ValueError('The output plugin cannot also be a master')
    quest = _shape(plan['quest'], ('editor_id', 'title', 'priority', 'type', 'start_game_enabled', 'run_once'), label='quest')
    _identifier(quest['editor_id'], 'quest editor ID')
    _text(quest['title'], 'quest title', 4096)
    _integer(quest['priority'], 0, 100, 'quest priority')
    _integer(quest['type'], 0, 14, 'quest type')
    for key in ('start_game_enabled', 'run_once'):
        _boolean(quest[key], key)
    stages = _list(plan['stages'], 'stages')
    for stage in stages:
        _shape(stage, ('index', 'log', 'start', 'complete', 'fail'), label='stage')
        _integer(stage['index'], 0, 65534, 'stage index')
        _text(stage['log'], 'stage log')
        for key in ('start', 'complete', 'fail'):
            _boolean(stage[key], 'stage '+key)
        if stage['complete'] and stage['fail']:
            raise ValueError('A stage cannot both complete and fail the quest')
    _unique([s['index'] for s in stages], 'stage index')
    aliases = _list(plan['aliases'], 'aliases')
    for alias in aliases:
        _shape(alias, ('id', 'name', 'fill', 'optional'), ('allow_dead', 'packages'), label='alias')
        _integer(alias['id'], 0, 32767, 'alias ID')
        _identifier(alias['name'], 'alias name')
        _boolean(alias['optional'], 'alias optional')
        _boolean(alias.get('allow_dead', False), 'alias allow_dead')
        fill = _shape(alias['fill'], ('kind', 'form'), label='alias fill')
        if fill['kind'] not in ('reference', 'unique_actor'):
            raise ValueError('Alias fill kind must be reference or unique_actor')
        local = plan.get('local_forms', {}).get(str(fill['form']))
        if local is not None:
            if fill['form'] >> 24 != len(masters) or fill['form'] & 0xFFFFFF <= 0x800 or local not in (('ACHR', 'REFR') if fill['kind'] == 'reference' else ('NPC_',)):
                raise ValueError('Invalid generated alias record')
        else:
            _form(fill['form'], masters, 'alias fill form')
        packages = _list(alias.get('packages', []), 'alias packages', 32)
        for package in packages:
            _integer(package, 1, 0xFFFFFFFF, 'alias package')
            if package >> 24 != len(masters) or plan.get('local_forms', {}).get(str(package)) != 'PACK':
                raise ValueError('Alias package must reference a generated PACK record')
        _unique(packages, 'alias package')
    _unique([a['id'] for a in aliases], 'alias ID')
    _unique([a['name'].casefold() for a in aliases], 'alias name')
    alias_ids = {a['id'] for a in aliases}
    objectives = _list(plan['objectives'], 'objectives')
    for objective in objectives:
        _shape(objective, ('index', 'text', 'targets'), label='objective')
        _integer(objective['index'], 0, 65535, 'objective index')
        _text(objective['text'], 'objective text')
        for target in _list(objective['targets'], 'objective targets'):
            _integer(target, 0, 32767, 'objective target alias')
            if target not in alias_ids:
                raise ValueError(f'Objective target alias {target} does not exist')
        _unique(objective['targets'], 'objective target')
    _unique([o['index'] for o in objectives], 'objective index')
    if 'travel_packages' in plan or any(a.get('packages') for a in aliases):
        from quest_ai_packages import validate_packages
        validate_packages(plan)
    return plan


def _properties(properties, masters, alias_ids, local_forms):
    quest_form = (len(masters) << 24) | 0x800
    for prop in _list(properties, 'script properties'):
        _shape(prop, ('name', 'type', 'form'), ('alias',), 'script property')
        _identifier(prop['name'], 'property name')
        if prop['type'] != 'object':
            raise ValueError('Generated script properties must have type object')
        _integer(prop['form'], 1, 0xFFFFFFFF, 'property form')
        if str(prop['form']) not in local_forms or prop['form'] >> 24 != len(masters):
            _form(prop['form'], masters, 'property form', own=True)
        alias = _integer(prop.get('alias', -1), -1, 32767, 'property alias')
        if alias != -1 and (alias not in alias_ids or prop['form'] != quest_form):
            raise ValueError('An alias property must reference an existing alias on this quest')
    _unique([p['name'].casefold() for p in properties], 'property name')


def _wstring(text):
    raw = text.encode('utf-8')
    return struct.pack('<H', len(raw)) + raw


def _script(name, properties):
    out = _wstring(name) + struct.pack('<BH', 0, len(properties))
    for prop in properties:
        out += _wstring(prop['name']) + b'\x01\x01' + struct.pack('<HhI', 0, prop.get('alias', -1), prop['form'])
    return out


def _vmad(plan, fragment_script, alias_scripts):
    masters = plan.get('masters', ['Fallout4.esm'])
    quest_form = (len(masters) << 24) | 0x800
    alias_ids = {a['id'] for a in plan['aliases']}
    if fragment_script is not None:
        _shape(fragment_script, ('name', 'properties', 'fragments'), label='fragment script')
        _identifier(fragment_script['name'], 'fragment script name', script=True)
        _properties(fragment_script['properties'], masters, alias_ids, plan.get('local_forms', {}))
        fragments = _list(fragment_script['fragments'], 'fragments')
        stages = {s['index'] for s in plan['stages']}
        for fragment in fragments:
            _shape(fragment, ('stage', 'index', 'name'), label='fragment')
            _integer(fragment['stage'], 0, 65534, 'fragment stage')
            _integer(fragment['index'], 0, 0, 'fragment log index')
            _identifier(fragment['name'], 'fragment function')
            if fragment['stage'] not in stages:
                raise ValueError('Fragment stage does not exist')
        _unique([(f['stage'], f['index']) for f in fragments], 'stage fragment binding')
        _unique([f['name'].casefold() for f in fragments], 'fragment function')
    else:
        fragments = []
    if not isinstance(alias_scripts, dict) or len(alias_scripts) > MAX_ITEMS:
        raise ValueError('alias_scripts must map alias IDs to script lists')
    for alias, scripts in alias_scripts.items():
        _integer(alias, 0, 32767, 'script alias ID')
        if alias not in alias_ids:
            raise ValueError('Script alias does not exist')
        if not _list(scripts, 'alias scripts'):
            raise ValueError('Alias script lists must not be empty')
        for script in scripts:
            _shape(script, ('name', 'properties'), label='alias script')
            _identifier(script['name'], 'alias script name', script=True)
            _properties(script['properties'], masters, alias_ids, plan.get('local_forms', {}))
        _unique([s['name'].casefold() for s in scripts], 'alias script name')
    # QUST fragment script has its own slot; it is not also a base attachment.
    out = struct.pack('<HHHBH', 6, 2, 0, 3, len(fragments))
    out += _script(fragment_script['name'], fragment_script['properties']) if fragment_script else b'\0\0'
    for fragment in sorted(fragments, key=lambda f: (f['stage'], f['index'])):
        out += struct.pack('<IIB', fragment['stage'], fragment['index'], 1)
        out += _wstring(fragment_script['name']) + _wstring(fragment['name'])
    out += struct.pack('<H', len(alias_scripts))
    for alias, scripts in sorted(alias_scripts.items()):
        out += struct.pack('<HhIHHH', 0, alias, quest_form, 6, 2, len(scripts))
        out += b''.join(_script(s['name'], s['properties']) for s in scripts)
    return out


def build_plugin(plan, fragment_script=None, alias_scripts=None):
    """Return a new unlocalized ESP containing one native QUST record."""
    validate_plan(plan)
    masters = plan.get('masters', ['Fallout4.esm'])
    quest_form = (len(masters) << 24) | 0x800
    bindings = _vmad(plan, fragment_script, {} if alias_scripts is None else alias_scripts)
    quest = plan['quest']
    fields = [('EDID', zstr(quest['editor_id']))]
    if fragment_script is not None or alias_scripts:
        fields.append(('VMAD', bindings))
    flags = int(quest['start_game_enabled']) | (0x100 if quest['run_once'] else 0)
    fields += [('FULL', zstr(quest['title'])), ('DNAM', struct.pack('<HBBfB3x', flags, quest['priority'], 0, 0., quest['type'])), ('NEXT', b'')]
    for stage in sorted(plan['stages'], key=lambda s: s['index']):
        fields += [('INDX', struct.pack('<HBB', stage['index'], 2 if stage['start'] else 0, 0)),
                   ('QSDT', bytes([int(stage['complete']) | (2 if stage['fail'] else 0)])), ('CNAM', zstr(stage['log']))]
    for objective in plan['objectives']:
        fields += [('QOBJ', struct.pack('<H', objective['index'])), ('FNAM', b'\0'*4), ('NNAM', zstr(objective['text']))]
        fields += [('QSTA', struct.pack('<iII', alias, 0, 0)) for alias in objective['targets']]
    fields.append(('ANAM', struct.pack('<I', max((a['id'] for a in plan['aliases']), default=-1) + 1)))
    for alias in plan['aliases']:
        fields += [('ALST', struct.pack('<I', alias['id'])), ('ALID', zstr(alias['name'])),
                   ('FNAM', struct.pack('<I', (2 if alias['optional'] else 0) | (16 if alias.get('allow_dead') else 0))),
                   ('ALFR' if alias['fill']['kind'] == 'reference' else 'ALUA', struct.pack('<I', alias['fill']['form']))]
        fields += [('ALPC', struct.pack('<I', package)) for package in alias.get('packages', [])]
        if alias.get('packages'):
            # Native CK writes the NONE voice filter after the package stack.
            fields.append(('VTCK', b'\0'*4))
        fields.append(('ALED', b''))
    record = Record(b'QUST', quest_form, 0, b''.join(sub(k, v) for k, v in fields), TAIL)
    header = [('HEDR', struct.pack('<fII', 1., 1, 0x801)), ('CNAM', zstr('CK Quest Workshop'))]
    for master in masters:
        header += [('MAST', zstr(master)), ('DATA', b'\0'*8)]
    tes4 = Record(b'TES4', 0, 0, b''.join(sub(k, v) for k, v in header), TAIL)
    return packed(tes4) + group(b'QUST', 0, packed(record))


class _Reader:
    def __init__(self, raw):
        self.raw, self.cursor = raw, 0

    def take(self, fmt):
        size = struct.calcsize('<'+fmt)
        if self.cursor + size > len(self.raw):
            raise ValueError('Truncated VMAD')
        result = struct.unpack_from('<'+fmt, self.raw, self.cursor)
        self.cursor += size
        return result[0] if len(result) == 1 else result

    def text(self):
        size = self.take('H')
        if self.cursor + size > len(self.raw):
            raise ValueError('Truncated VMAD string')
        raw = self.raw[self.cursor:self.cursor+size]
        self.cursor += size
        try:
            return raw.decode('utf-8')
        except UnicodeError as error:
            raise ValueError('Invalid VMAD text') from error

    def count(self, fmt='H'):
        return _integer(self.take(fmt), 0, 65535, 'VMAD count')

    def value(self, kind):
        if kind == 1:
            unused, alias, form = self.take('HhI')
            return {'form': form, 'alias': alias}
        if kind == 2:
            return self.text()
        if kind in (3, 4, 5):
            value = self.take({3: 'i', 4: 'f', 5: 'B'}[kind])
            return bool(value) if kind == 5 else value
        if 11 <= kind <= 15:
            return [self.value(kind-10) for _ in range(self.count('I'))]
        raise ValueError(f'Unsupported VMAD property type {kind}')

    def properties(self):
        properties = []
        kinds = {1:'object', 2:'string', 3:'int', 4:'float', 5:'bool', 11:'object[]', 12:'string[]', 13:'int[]', 14:'float[]', 15:'bool[]'}
        for _ in range(self.count()):
            name, kind, status = self.text(), self.take('B'), self.take('B')
            if status != 1:
                raise ValueError('Unsupported inherited or removed VMAD property')
            value = self.value(kind)
            properties.append({'name': name, 'type': kinds[kind], **(value if kind == 1 else {'value': value})})
        _unique([p['name'].casefold() for p in properties], 'VMAD property')
        return properties

    def script_data(self, name):
        if self.take('B') != 0:
            raise ValueError('Unsupported inherited or removed VMAD script')
        return {'name': name, 'properties': self.properties()}

    def script(self):
        return self.script_data(self.text())


def decode_vmad(raw):
    """Decode the supported FO4 VMAD binding layout, consuming every byte."""
    reader = _Reader(raw)
    if reader.take('HH') != (6, 2):
        raise ValueError('Expected VMAD version 6, object format 2')
    result = {'scripts': [reader.script() for _ in range(reader.count())], 'fragment_script': None, 'alias_scripts': {}, 'alias_forms': {}}
    if reader.cursor == len(raw):
        return result
    if reader.take('B') != 3:
        raise ValueError('Unsupported quest extra bind data version')
    count, name = reader.count(), reader.text()
    fragment_script = reader.script_data(name) if name else None
    if count and fragment_script is None:
        raise ValueError('Quest fragments have no script')
    fragments = []
    for _ in range(count):
        stage, index, marker = reader.take('IIB')
        script, function = reader.text(), reader.text()
        if marker != 1 or script != name:
            raise ValueError('Unexpected quest fragment binding')
        fragments.append({'stage': stage, 'index': index, 'name': function})
    if fragment_script is not None:
        fragment_script['fragments'] = fragments
    result['fragment_script'] = fragment_script
    for _ in range(reader.count()):
        unused, alias, form, version, fmt = reader.take('HhIHH')
        if unused or alias < 0 or (version, fmt) != (6, 2) or alias in result['alias_scripts']:
            raise ValueError('Invalid VMAD alias binding')
        result['alias_forms'][alias] = form
        result['alias_scripts'][alias] = [reader.script() for _ in range(reader.count())]
    if reader.cursor != len(raw):
        raise ValueError('Trailing bytes in quest VMAD')
    return result


def _unpack(fmt, data, label):
    if len(data) != struct.calcsize('<'+fmt):
        raise ValueError(f'Unexpected {label} size')
    values = struct.unpack('<'+fmt, data)
    return values[0] if len(values) == 1 else values


def _ztext(data):
    if not data.endswith(b'\0') or b'\0' in data[:-1]:
        raise ValueError('Invalid unlocalized quest text')
    try:
        return data[:-1].decode('utf-8')
    except UnicodeError as error:
        raise ValueError('Invalid quest text encoding') from error


def inspect_plugin(path):
    """Read the generated quest and CK saves; report unsupported fields explicitly.

    This is semantic readback, not a generic editor or a game-runtime test. More
    than one log per stage is rejected because the authoring plan has one log.
    """
    parsed = list(records(path))
    if not parsed or parsed[0].signature != b'TES4' or parsed[0].flags & 0x80:
        raise ValueError('Expected an unlocalized plugin with TES4 header')
    quests = [r for r in parsed if r.signature == b'QUST']
    if len(quests) != 1:
        raise ValueError('Expected exactly one native quest')
    quest = quests[0]
    if quest.flags & 0x20:
        raise ValueError('The native quest is deleted')
    masters = [_ztext(data) for sig, data in parsed[0].subs() if sig == b'MAST']
    result = {'schema': 1, 'plugin': Path(path).name, 'masters': masters, 'form_id': quest.form_id,
              'quest': {}, 'stages': [], 'objectives': [], 'aliases': [], 'fragment_script': None, 'alias_scripts': {}}
    native = {'quest_flags': 0, 'stage_flags': {}, 'objective_flags': {}, 'target_flags': [], 'alias_flags': {},
              'extra_subrecords': [], 'other_records': [r.signature.decode('ascii') for r in parsed[1:] if r is not quest], 'base_scripts': []}
    result['native'] = native
    if any(r.signature == b'MESG' for r in parsed):
        from quest_patterns import inspect_messages
        result['messages'] = inspect_messages(parsed, quest.form_id)
    if native['other_records']:
        import hashlib
        result['companion_records'] = sorted([{'signature':r.signature.decode(), 'form':r.form_id, 'flags':r.flags, 'payload_sha256':hashlib.sha256(r.payload).hexdigest(), 'groups':r.groups} for r in parsed[1:] if r is not quest], key=lambda r:(r['signature'],r['form']))
    current_stage = current_objective = current_alias = None
    stage_logs = 0
    seen = set()
    vmad = None
    for sig, data in quest.subs():
        if sig in (b'EDID', b'FULL', b'DNAM', b'VMAD', b'ANAM'):
            if sig in seen:
                raise ValueError('Duplicate quest '+sig.decode())
            seen.add(sig)
        if sig == b'EDID': result['quest']['editor_id'] = _ztext(data)
        elif sig == b'FULL': result['quest']['title'] = _ztext(data)
        elif sig == b'DNAM':
            flags, priority, unused, delay, kind = _unpack('HBBfB3x', data, 'DNAM')
            result['quest'].update(priority=priority, type=kind, start_game_enabled=bool(flags & 1), run_once=bool(flags & 0x100))
            native.update(quest_flags=flags, delay_time=delay)
        elif sig == b'VMAD': vmad = decode_vmad(data)
        elif sig == b'NEXT':
            if data: raise ValueError('Invalid NEXT marker')
        elif sig == b'INDX':
            index, flags, unused = _unpack('HBB', data, 'INDX')
            current_stage = {'index': index, 'log': '', 'start': bool(flags & 2), 'complete': False, 'fail': False}
            result['stages'].append(current_stage)
            native['stage_flags'][index] = flags
            current_objective = current_alias = None
            stage_logs = 0
        elif sig == b'QSDT' and current_stage is not None:
            stage_logs += 1
            if stage_logs > 1: raise ValueError('Multiple log entries per stage are not supported by this plan')
            flags = _unpack('B', data, 'QSDT')
            current_stage.update(complete=bool(flags & 1), fail=bool(flags & 2))
        elif sig == b'CNAM' and current_stage is not None: current_stage['log'] = _ztext(data)
        elif sig == b'QOBJ':
            current_objective = {'index': _unpack('H', data, 'QOBJ'), 'text': '', 'targets': []}
            result['objectives'].append(current_objective)
            current_stage = current_alias = None
        elif sig == b'NNAM' and current_objective is not None: current_objective['text'] = _ztext(data)
        elif sig == b'QSTA' and current_objective is not None:
            alias, flags, keyword = _unpack('iII', data, 'QSTA')
            current_objective['targets'].append(alias)
            native['target_flags'].append({'objective': current_objective['index'], 'alias': alias, 'flags': flags, 'keyword': keyword})
        elif sig == b'ANAM':
            native['next_alias_id'] = _unpack('I', data, 'ANAM')
            current_stage = current_objective = current_alias = None
        elif sig == b'ALST':
            if current_alias is not None: raise ValueError('Alias has no ALED end marker')
            current_alias = {'id': _unpack('I', data, 'ALST'), 'name': '', 'fill': {}, 'optional': False}
            result['aliases'].append(current_alias)
        elif sig == b'ALID' and current_alias is not None: current_alias['name'] = _ztext(data)
        elif sig == b'ALPC' and current_alias is not None:
            current_alias.setdefault('packages', []).append(_unpack('I', data, 'alias package'))
        elif sig in (b'ALFR', b'ALUA') and current_alias is not None:
            if current_alias['fill']: raise ValueError('Alias has multiple fill modes')
            current_alias['fill'] = {'kind': 'reference' if sig == b'ALFR' else 'unique_actor', 'form': _unpack('I', data, sig.decode())}
        elif sig == b'FNAM' and current_alias is not None:
            flags = _unpack('I', data, 'alias FNAM')
            current_alias['optional'] = bool(flags & 2)
            if flags & 16: current_alias['allow_dead'] = True
            native['alias_flags'][current_alias['id']] = flags
        elif sig == b'FNAM' and current_objective is not None:
            native['objective_flags'][current_objective['index']] = _unpack('I', data, 'objective FNAM')
        elif sig == b'VTCK' and current_alias is not None and data == b'\0' * 4:
            # CK writes an explicit NONE voice type when an alias is accepted.
            # This is identical to the omitted optional field in a new alias.
            pass
        elif sig == b'ALED':
            if data or current_alias is None: raise ValueError('Invalid ALED marker')
            current_alias = None
        else: native['extra_subrecords'].append(sig.decode('ascii'))
    if current_alias is not None: raise ValueError('Alias has no ALED end marker')
    if not {b'EDID', b'FULL', b'DNAM', b'ANAM'} <= seen:
        raise ValueError('Missing required native quest fields')
    if vmad is not None:
        if any(form != quest.form_id for form in vmad['alias_forms'].values()):
            raise ValueError('VMAD alias points to another quest')
        result['fragment_script'], result['alias_scripts'] = vmad['fragment_script'], vmad['alias_scripts']
        native['base_scripts'] = vmad['scripts']
    # Reuse schema checks for duplicate identities and dangling native links.
    validation = {key: result[key] for key in ('schema', 'plugin', 'masters', 'quest', 'stages', 'objectives', 'aliases')}
    _unique([r.form_id for r in parsed[1:]], 'record form ID')
    validation['local_forms'] = {str(r.form_id):r.signature.decode() for r in parsed[1:] if r.form_id >> 24 == len(masters) and not r.flags & 0x20}
    if any(r.signature == b'PACK' for r in parsed):
        from quest_ai_packages import inspect_packages
        result['travel_packages'] = inspect_packages(parsed, quest.form_id, result['aliases'])
        # A known historical schedule defect stays visible in readback so the
        # installed record can be repaired. It is not an authoring-plan field.
        validation['travel_packages'] = [{k: v for k, v in p.items() if k != 'schedule_error'}
                                         for p in result['travel_packages']]
    validate_plan(validation)
    if quest.form_id != ((len(masters) << 24) | 0x800):
        raise ValueError('Unexpected generated quest form ID')
    if native['next_alias_id'] <= max((a['id'] for a in result['aliases']), default=-1):
        raise ValueError('Next alias ID would reuse an existing alias')
    if vmad is not None:
        _vmad(validation, result['fragment_script'], result['alias_scripts'])
    return result
