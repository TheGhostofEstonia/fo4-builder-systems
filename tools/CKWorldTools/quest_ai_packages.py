"""Native stage-gated escort Travel packages; no installation or runtime calls.

FO4 layouts: research/wbDefinitionsFO4.pas PLDT 4112, PACK 10461, ALPC 10822.
Fallout4.esm Travel [PACK:00002CB0] exposes Location and three Bool inputs at
indexes 1/3/5/7. CIS_TravelToPlayer [PACK:001703DB] proves the corresponding
instance layout with a fixed reference, hard radius, and no procedure overrides.
The engine owns movement; the alias script independently decides arrival/death.
The blueprint speed fraction selects native Walk at 0, Jog between 0 and 1,
and Run at 1; native packages do not provide continuous fractional speeds.
"""
import hashlib
import math
import struct

from quest_native_records import (Record, TAIL, packed, group, sub, zstr,
    _shape, _integer, _identifier, _list, _unique, _form)

TRAVEL_TEMPLATE = 0x00002CB0
TRAVEL_DONOR = 0x001703DB


def package_local_id(pattern_id):
    # Stable when actors, messages, or other escorts are added. A collision is
    # rejected rather than silently moving a package already referenced by saves.
    digest = hashlib.sha256(('CKWTTravel:'+pattern_id.casefold()).encode()).digest()
    return 0x800000 + int.from_bytes(digest[:4], 'little') % 0x700000


def prepare(blueprint, plan):
    """Reserve stable pattern-derived IDs after all explicit allocations."""
    escorts = blueprint.get('escorts', [])
    if not escorts:
        return
    from quest_contacts import allocations
    occupied, _ = allocations(blueprint.get('contacts', []), plan)
    occupied = set(occupied) | {int(form) & 0xFFFFFF for form in plan.get('local_forms', {})}
    own = len(plan['masters']) << 24
    aliases = {a['id']: a for a in plan['aliases']}
    tag = hashlib.sha256((plan['plugin'].lower()+':'+plan['quest']['editor_id'].lower()).encode()).hexdigest()[:8]
    packages = []
    for escort in sorted(escorts, key=lambda p: p['id'].casefold()):
        local_id = package_local_id(escort['id'])
        if local_id in occupied:
            raise ValueError(f'Travel package ID collision for {escort["id"]}: {local_id:06X}; choose a different pattern ID or explicit record ID')
        occupied.add(local_id)
        form = own | local_id
        speed = escort['speed']
        packages.append(dict(form=form, editor_id=f'CKWTTravel_{tag}_{escort["id"]}',
            alias=escort['alias'], destination=escort['destination'], requires_stage=escort['requires_stage'],
            radius=max(1, int(escort['arrival_distance']/2)), preferred_speed=0 if speed == 0 else 2 if speed == 1 else 1))
        aliases[escort['alias']].setdefault('packages', []).append(form)
        plan.setdefault('local_forms', {})[str(form)] = 'PACK'
    plan['travel_packages'] = packages


def validate_packages(plan):
    masters = plan.get('masters', ['Fallout4.esm'])
    aliases = {a['id']: a for a in plan['aliases']}
    stages = {s['index'] for s in plan['stages']}
    packages = _list(plan.get('travel_packages', []), 'travel packages', 32)
    for p in packages:
        _shape(p, ('form', 'editor_id', 'alias', 'destination', 'requires_stage', 'radius', 'preferred_speed'), label='travel package')
        _integer(p['form'], 1, 0xFFFFFFFF, 'travel package form')
        if p['form'] >> 24 != len(masters) or p['form'] & 0xFFFFFF <= 0x800 or plan.get('local_forms', {}).get(str(p['form'])) != 'PACK':
            raise ValueError('Travel package must own a generated PACK record')
        _identifier(p['editor_id'], 'travel package editor ID')
        _integer(p['alias'], 0, 32767, 'travel package alias')
        if p['alias'] not in aliases or aliases[p['alias']]['optional'] or p['form'] not in aliases[p['alias']].get('packages', []):
            raise ValueError('Travel package must be attached to its required alias')
        _form(p['destination'], masters, 'travel destination')
        _integer(p['requires_stage'], 0, 65534, 'travel package stage')
        if p['requires_stage'] not in stages:
            raise ValueError('Travel package stage does not exist')
        _integer(p['radius'], 1, 512, 'travel radius')
        _integer(p['preferred_speed'], 0, 2, 'travel preferred speed')
    _unique([p['form'] for p in packages], 'travel package form')
    _unique([p['editor_id'].casefold() for p in packages], 'travel package editor ID')
    _unique([(p['alias'], p['requires_stage']) for p in packages], 'active travel package')
    links = [(a['id'], form) for a in plan['aliases'] for form in a.get('packages', [])]
    if sorted(links) != sorted((p['alias'], p['form']) for p in packages):
        raise ValueError('Alias packages must match generated travel packages exactly')


def reference_rules(plan):
    if plan.get('travel_packages'):
        yield TRAVEL_TEMPLATE, {b'PACK'}
    for p in plan.get('travel_packages', []):
        yield p['form'], {b'PACK'}
        yield p['destination'], {b'REFR', b'ACHR'}


def package_record(package, quest_form):
    from quest_contacts import condition
    p = package
    # PKDT: ordinary package, no must-complete flag or combat override. Keep the
    # vanilla donor interrupt policy; alias priority beats its base sandbox.
    fields = [(b'EDID', zstr(p['editor_id'])),
              (b'PKDT', struct.pack('<IBBBBHH', 0, 18, 0, p['preferred_speed'], 0, 0xFCFC, 0)),
              # Version >=122 shifted Month by one: Any is 0, not legacy -1.
              # Copying the old donor byte into our version-131 record makes
              # the engine reject the package before evaluating its conditions.
              (b'PSDT', bytes.fromhex('00ff00ffff00000000000000')),
              (b'CTDA', condition(58, quest_form, p['requires_stage'])),
              (b'QNAM', struct.pack('<I', quest_form)),
              (b'PKCU', struct.pack('<III', 4, TRAVEL_TEMPLATE, 1)),
              (b'ANAM', zstr('Location')),
              (b'PLDT', struct.pack('<iIiI', 0, p['destination'], p['radius'], 0))]
    # Prefer preferred path, soft radius, ignore marker orientation: all false,
    # exactly as the direct-reference vanilla donor. No borrowed quest scripts.
    fields += [(k, v) for _ in range(3) for k, v in ((b'ANAM', zstr('Bool')), (b'CNAM', b'\0'))]
    fields += [(b'UNAM', bytes([i])) for i in (1, 3, 5, 7)] + [(b'XNAM', b'\x08')]
    for marker in (b'POBA', b'POEA', b'POCA'):
        fields += [(marker, b''), (b'INAM', b'\0'*4), (b'PDTO', b'\0'*8)]
    return Record(b'PACK', p['form'], 0, b''.join(sub(k, v) for k, v in fields), TAIL)


def append_packages(raw, plan):
    if not plan.get('travel_packages'):
        return raw
    validate_packages(plan)
    if len(raw) < 42 or raw[:4] != b'TES4' or raw[24:30] != b'HEDR\x0c\x00':
        raise ValueError('Expected generated TES4/HEDR header before package assembly')
    # Check all companion records, not just the plan's allocated local_forms.
    def form_ids(start, end):
        while start < end:
            if end-start < 24:
                raise ValueError('Truncated plugin before package assembly')
            signature, size = struct.unpack_from('<4sI', raw, start)
            if signature == b'GRUP':
                if size < 24 or start+size > end:
                    raise ValueError('Invalid plugin group before package assembly')
                yield from form_ids(start+24, start+size)
                start += size
            else:
                if start+24+size > end:
                    raise ValueError('Invalid plugin record before package assembly')
                yield struct.unpack_from('<I', raw, start+12)[0]
                start += 24+size
    existing = set(form_ids(0, len(raw)))
    packages = [package_record(p, (len(plan['masters']) << 24) | 0x800) for p in plan['travel_packages']]
    if existing.intersection(p.form_id for p in packages):
        raise ValueError('Travel package form collides with an existing record')
    result = bytearray(raw + group(b'PACK', 0, b''.join(packed(p) for p in packages)))
    count, next_id = struct.unpack_from('<II', result, 34)
    struct.pack_into('<II', result, 34, count+len(packages), max(next_id, max(p.form_id & 0xFFFFFF for p in packages)+1))
    return bytes(result)


def inspect_packages(parsed, quest_form, aliases):
    """Strict independent semantic readback of generated Travel instances."""
    owners = {}
    for alias in aliases:
        for form in alias.get('packages', []):
            if form in owners:
                raise ValueError('Travel package belongs to multiple aliases')
            owners[form] = alias['id']
    result = []
    for record in parsed:
        if record.signature != b'PACK':
            continue
        if record.flags & 0x20 or record.form_id >> 24 != quest_form >> 24 or record.form_id not in owners:
            raise ValueError('Travel package must be an undeleted local alias package')
        fields = list(record.subs())
        expected = [b'EDID', b'PKDT', b'PSDT', b'CTDA', b'QNAM', b'PKCU', b'ANAM', b'PLDT']
        expected += [b'ANAM', b'CNAM']*3 + [b'UNAM']*4 + [b'XNAM']
        expected += [b'POBA', b'INAM', b'PDTO', b'POEA', b'INAM', b'PDTO', b'POCA', b'INAM', b'PDTO']
        if [k for k, _ in fields] != expected:
            raise ValueError('Unsupported native Travel package structure')
        values = [value for _, value in fields]
        if not values[0].endswith(b'\0') or b'\0' in values[0][:-1]:
            raise ValueError('Invalid Travel editor ID')
        row = dict(form=record.form_id, editor_id=values[0][:-1].decode('utf-8'), alias=owners[record.form_id])
        if len(values[1]) != 12 or len(values[3]) != 32 or len(values[7]) != 16:
            raise ValueError('Invalid Travel package field size')
        flags, kind, override, speed, unused, interrupts, unused2 = struct.unpack('<IBBBBHH', values[1])
        if flags or kind != 18 or override or speed not in (0, 1, 2) or interrupts != 0xFCFC:
            raise ValueError('Unsupported Travel package behavior')
        # CK can change unused padding, but schedule/data/template must agree.
        if len(values[2]) != 12 or values[2][0] not in (0, 255) or values[2][1:5] != bytes.fromhex('ff00ffff') or values[2][8:] != b'\0'*4:
            raise ValueError('Unsupported Travel schedule')
        if values[2][0] == 255:
            # Keep the known broken generated revision readable for guarded
            # replacement, while making verification distinguish it from Any.
            row['schedule_error'] = 'Month -1 is invalid in version-131 records; rebuild with Any=0'
        if values[4] != struct.pack('<I', quest_form) or values[5] != struct.pack('<III', 4, TRAVEL_TEMPLATE, 1):
            raise ValueError('Unsupported Travel owner or template')
        if values[6] != b'Location\0':
            raise ValueError('Travel package needs its Location input')
        location_kind, destination, radius, index = struct.unpack('<iIiI', values[7])
        if location_kind or index or not 1 <= radius <= 512 or not destination or destination >> 24 >= quest_form >> 24:
            raise ValueError('Travel package needs a fixed reference and bounded radius')
        ct_flags, stage, function, param1, param2, run_on, reference, unknown = struct.unpack('<B3xfH2xIIiIi', values[3])
        if ct_flags or function != 58 or param1 != quest_form or param2 or run_on or reference or unknown != -1:
            raise ValueError('Travel package needs exactly its owning quest stage condition')
        if not math.isfinite(stage) or stage != int(stage) or not 0 <= stage <= 65534:
            raise ValueError('Invalid Travel stage comparison')
        constants = [b'Bool\0', b'\0']*3 + [bytes([i]) for i in (1, 3, 5, 7)] + [b'\x08']
        constants += [b'', b'\0'*4, b'\0'*8]*3
        if values[8:] != constants:
            raise ValueError('Unsupported Travel inputs or event overrides')
        row.update(destination=destination, requires_stage=int(stage), radius=radius, preferred_speed=speed)
        result.append(row)
    _unique([r['form'] for r in result], 'travel package form')
    if {r['form'] for r in result} != set(owners):
        raise ValueError('Alias package has no matching Travel record')
    return sorted(result, key=lambda p: p['form'])
