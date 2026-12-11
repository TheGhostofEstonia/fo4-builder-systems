"""Read-only winning-record lighting audit. Canonical IDs never use runtime slots."""
from __future__ import annotations
import hashlib
import html
import json
import math
from pathlib import Path
import struct
import time

from . import GAME, ROOT
from game_test.plugin_records import records


def identity(path):
    path = Path(path)
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256')
    return {'path': str(path), 'sha256': digest.hexdigest(), 'size': path.stat().st_size}


def fields(record):
    return dict(record.subs())


def string(raw):
    return raw.rstrip(b'\0').decode('utf-8', 'replace')


class LoadOrder:
    def __init__(self, data, names):
        self.data = Path(data)
        self.names, self.masters, self.headers, self.stamps = [], {}, {}, {}
        pending = set()
        def add(name):
            if Path(name).name != name or '/' in name or '\\' in name:
                raise ValueError('Master must be a plugin filename: ' + name)
            name = Path(name).name
            key = name.casefold()
            if key in self.masters:
                return
            if key in pending:
                raise ValueError('Cyclic plugin masters: ' + name)
            path = self.data / name
            if not path.is_file():
                raise ValueError('Missing active plugin/master: ' + str(path))
            stamp = (path.stat().st_size, path.stat().st_mtime_ns)
            header = next(records(path, {b'TES4'}))
            masters = [string(v) for s, v in header.subs() if s == b'MAST']
            pending.add(key)
            for master in masters:
                add(master)
            pending.remove(key)
            self.names.append(name)
            self.masters[key] = masters + [name]
            self.headers[key] = header
            self.stamps[key] = stamp
        # Engine master files precede regular plugins. Preserve order within each set.
        initial = []
        for name in names:
            path = self.data / name
            if not path.is_file():
                raise ValueError('Missing active plugin: ' + str(path))
            header = next(records(path, {b'TES4'}))
            initial.append((name, bool(header.flags & 1) or path.suffix.lower() in ('.esm', '.esl')))
        for master in (True, False):
            for name, is_master in initial:
                if is_master == master:
                    add(name)

    def key(self, plugin, form):
        if not form:
            return None
        owners = self.masters[plugin.casefold()]
        slot = form >> 24
        if slot >= len(owners):
            raise ValueError(f'Unmapped file-local FormID {form:08X} in {plugin}')
        return f'{owners[slot].casefold()}|{form & 0xffffff:06X}'

    def scan(self, signatures, log=lambda _: None):
        for name in self.names:
            self.check(name)
            log('Reading ' + name)
            for record in records(self.data / name, signatures):
                yield name, record
            self.check(name)

    def check(self, name):
        stat = (self.data / name).stat()
        if (stat.st_size, stat.st_mtime_ns) != self.stamps[name.casefold()]:
            raise ValueError('Plugin changed during audit; save it and rerun: ' + name)


def active_names(game=GAME, local=None):
    game = Path(game)
    local = Path(local or Path.home() / 'AppData/Local/Fallout4')
    names = ['Fallout4.esm']
    names += [n for n in ('DLCRobot.esm', 'DLCworkshop01.esm', 'DLCCoast.esm',
        'DLCworkshop02.esm', 'DLCworkshop03.esm', 'DLCNukaWorld.esm', 'DLCUltraHighResolution.esm')
        if (game / 'Data' / n).exists()]
    ccc = game / 'Fallout4.ccc'
    if ccc.exists():
        names += [n.strip() for n in ccc.read_text(encoding='utf-8-sig').splitlines()
                  if n.strip() and (game / 'Data' / n.strip()).is_file()]
    active = local / 'plugins.txt'
    if not active.exists():
        raise ValueError('Active plugins.txt not found: ' + str(active))
    names += [n.strip()[1:] for n in active.read_text(encoding='utf-8-sig').splitlines()
              if n.strip().startswith('*')]
    return list(dict.fromkeys(n.casefold() for n in names))


def description(plugin, record, order):
    return {'key': order.key(plugin, record.form_id), 'plugin': plugin,
            'file_form_id': f'{record.form_id:08X}', 'editor_id': record.editor_id,
            'signature': record.signature.decode(), 'deleted': bool(record.flags & 0x20)}


# FO4 XCLL and LGTM DATA layout; inheritance masks follow xEdit's FO4 schema.
LIGHT_FIELDS = (
    ('ambient_rgb', 0, '3B', 1), ('directional_rgb', 4, '3B', 2),
    ('fog_near_rgb', 8, '3B', 4), ('fog_near', 12, 'f', 8),
    ('fog_far', 16, 'f', 16), ('direction_xy', 20, 'i', 32),
    ('direction_z', 24, 'i', 32), ('directional_fade', 28, 'f', 64),
    ('fog_clip', 32, 'f', 128), ('fog_power', 36, 'f', 256),
    ('fog_far_rgb', 72, '3B', 4), ('fog_max', 76, 'f', 512),
    ('light_fade_begin', 80, 'f', 1024), ('light_fade_end', 84, 'f', 1024),
)


def effective_lighting(cell_entry, template_entry):
    cp, cell = cell_entry
    raw = fields(cell).get(b'XCLL', b'')
    mask = struct.unpack_from('<I', raw, 88)[0] if len(raw) >= 92 else 0
    result = {}
    for name, offset, fmt, flag in LIGHT_FIELDS:
        inherited = bool(mask & flag)
        entry = template_entry if inherited else cell_entry
        source = fields(entry[1]).get(b'DATA' if inherited else b'XCLL', b'') if entry else b''
        size = struct.calcsize('<' + fmt)
        values = struct.unpack_from('<' + fmt, source, offset) if len(source) >= offset + size else None
        result[name] = {'value': (list(values) if len(values) > 1 else values[0]) if values else None,
                        'plugin': entry[0] if entry else None,
                        'subrecord': 'DATA' if inherited else 'XCLL',
                        'inherited': inherited, 'byte_offset': offset}
    entry = template_entry if mask & 1 else cell_entry
    ambient = fields(entry[1]).get(b'DALC', b'') if entry and mask & 1 else raw[40:72]
    result['directional_ambient'] = {
        'value': {'axis_rgb': [list(ambient[i:i+3]) for i in range(0, 24, 4)],
                  'specular_rgb': list(ambient[24:27]), 'fresnel': struct.unpack_from('<f', ambient, 28)[0]}
                  if len(ambient) == 32 else None,
        'plugin': entry[0] if entry else None, 'subrecord': 'DALC' if mask & 1 else 'XCLL',
        'inherited': bool(mask & 1)}
    return mask, result


def audit(cell_id, output, game=GAME, local=None, names=None, assets=True, log=print):
    game, output = Path(game), Path(output)
    output.mkdir(parents=True, exist_ok=False)
    selected_names = names if names is not None else active_names(game, local)
    order = LoadOrder(game / 'Data', selected_names)
    winners, chains = {}, {}
    for plugin, record in order.scan({b'CELL', b'LGTM', b'IMGS', b'WTHR', b'CLMT', b'GDRY'}, log):
        key = order.key(plugin, record.form_id)
        winners[key] = (plugin, record)
        chains.setdefault(key, []).append(description(plugin, record, order))
    matches = [(k, entry) for k, entry in winners.items() if entry[1].signature == b'CELL'
               and (k.casefold() == cell_id.casefold() or entry[1].editor_id.casefold() == cell_id.casefold())]
    if len(matches) != 1:
        raise ValueError(f'Cell must resolve uniquely, found {len(matches)}: {cell_id}')
    cell_key, cell_entry = matches[0]
    cp, cell = cell_entry
    if cell.flags & 0x20:
        raise ValueError('The winning CELL is deleted')
    cf = fields(cell)
    findings = []
    def finding(code, message, source, field, severity='warning'):
        findings.append({'severity': severity, 'code': code, 'message': message,
                         'source': source, 'field': field})
    def linked(sig):
        raw = cf.get(sig, b'')
        if not raw:
            return None
        if len(raw) != 4:
            finding('invalid-link', 'Expected a four-byte FormID', cell_key, sig.decode(), 'error')
            return None
        key = order.key(cp, struct.unpack('<I', raw)[0])
        if key and (key not in winners or winners[key][1].flags & 0x20):
            finding('missing-link', 'Linked record is missing or deleted: ' + key, cell_key, sig.decode(), 'error')
            return None
        return key
    links = {sig.decode(): linked(sig) for sig in (b'LTMP', b'XCIM', b'XGDR', b'XCCM')}
    mask, lighting = effective_lighting(cell_entry, winners.get(links['LTMP']))
    if mask and not links['LTMP']:
        finding('missing-template', 'Lighting inherits values without a resolved template', cell_key, 'XCLL.Inherits', 'error')
    if cell.flags & 0x4000:
        finding('partial-cell', 'Partial CELL override: verify native merge semantics in CK; values below are the winning record bytes', cell_key, 'Record flags')
    for name, info in lighting.items():
        value = info['value']
        if isinstance(value, float) and not math.isfinite(value):
            finding('nonfinite-lighting', 'Non-finite lighting value', cell_key, info['subrecord'] + '.' + name, 'error')
    refs = {}
    for plugin, record in order.scan({b'REFR'}, log):
        key = order.key(plugin, record.form_id)
        parent = next((label for label, kind in reversed(record.groups) if kind == 6), None)
        if parent and order.key(plugin, int.from_bytes(bytes.fromhex(parent), 'little')) == cell_key:
            refs[key] = (plugin, record)
        else:
            # A later override can move a reference out of the audited cell.
            refs.pop(key, None)
    bases = set()
    for plugin, record in refs.values():
        raw = fields(record).get(b'NAME', b'')
        if not record.flags & 0x20 and len(raw) == 4:
            bases.add(order.key(plugin, struct.unpack('<I', raw)[0]))
    objects = {}
    for plugin, record in order.scan({b'LIGH', b'STAT', b'MSTT', b'ACTI', b'FURN', b'DOOR', b'MSWP'}, log):
        key = order.key(plugin, record.form_id)
        if key in bases:
            objects[key] = (plugin, record)
    placements, lights, models = [], [], set()
    for key, (plugin, record) in refs.items():
        if record.flags & 0x20:
            continue
        rf = fields(record)
        if len(rf.get(b'NAME', b'')) != 4:
            finding('missing-base', 'Reference has no valid NAME', key, 'NAME', 'error')
            continue
        base = order.key(plugin, struct.unpack('<I', rf[b'NAME'])[0])
        entry = objects.get(base)
        position = list(struct.unpack('<6f', rf[b'DATA'])) if len(rf.get(b'DATA', b'')) == 24 else None
        info = {**description(plugin, record, order), 'base': base,
                'transform': position, 'initially_disabled': bool(record.flags & 0x800),
                'enable_parent': rf.get(b'XESP', b'').hex() or None}
        placements.append(info)
        if not entry or entry[1].flags & 0x20:
            # A cell can legitimately contain other kinds of object; don't invent a missing-asset error.
            info['base_audited'] = False
            continue
        bp, obj = entry
        of = fields(obj)
        info['base_record'] = description(bp, obj, order)
        if of.get(b'MODL'):
            models.add(string(of[b'MODL']))
        if b'MODS' in of or b'XMSP' in rf:
            finding('material-swap', 'Material swaps need CK/runtime inspection; base-model asset closure only is audited', key, 'MODS/XMSP', 'info')
        if obj.signature != b'LIGH':
            continue
        raw = of.get(b'DATA', b'')
        if len(raw) < 28:
            finding('short-light', 'LIGH DATA is too short', base, 'DATA', 'error')
            continue
        radius, flags = struct.unpack_from('<I', raw, 4)[0], struct.unpack_from('<I', raw, 12)[0]
        light = {**info, 'radius': radius, 'rgb': list(raw[8:11]), 'light_flags': f'{flags:08X}',
                 'shadow': bool(flags & 0x1c00), 'spot': bool(flags & 0x4400),
                 'falloff': struct.unpack_from('<f', raw, 16)[0], 'fov': struct.unpack_from('<f', raw, 20)[0],
                 'near_clip': struct.unpack_from('<f', raw, 24)[0],
                 'off_by_default': bool(flags & 0x20), 'base_plugin': bp,
                 'reference_overrides': {}}
        for i, name in enumerate(('fov', 'fade', 'end_distance', 'shadow_bias', 'near_clip', 'volumetric')):
            if len(rf.get(b'XLIG', b'')) >= 4*(i+1):
                light['reference_overrides'][name] = struct.unpack_from('<f', rf[b'XLIG'], i*4)[0]
        for sig in (b'XEMI',):
            if len(rf.get(sig, b'')) == 4:
                link = order.key(plugin, struct.unpack('<I', rf[sig])[0])
                light['emittance'] = {'key': link, 'winning': description(*winners[link], order) if link in winners else None}
        for name in ('falloff', 'fov', 'near_clip'):
            if not math.isfinite(light[name]):
                finding('nonfinite-light', 'Non-finite LIGH value', base, 'DATA.' + name, 'error')
        if not radius:
            finding('zero-radius', 'Light has zero radius', base, 'DATA.Radius')
        lights.append(light)
    overlap = []
    for i, a in enumerate(lights):
        if not a['transform'] or a['initially_disabled'] or a['off_by_default']:
            continue
        for b in lights[i+1:]:
            if b['transform'] and not b['initially_disabled'] and not b['off_by_default']:
                distance = math.dist(a['transform'][:3], b['transform'][:3])
                if distance < a['radius'] + b['radius']:
                    overlap.append([a['key'], b['key']])
    report = {'schema': 1, 'created': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'cell': {**description(cp, cell, order),
                 'interior': bool(cf[b'DATA'][0] & 1) if cf.get(b'DATA') else None},
        'override_chain': chains[cell_key],
        'load_order': [identity(order.data / p) for p in order.names],
        'links': {k: {'key': v, 'chain': chains.get(v, [])} for k, v in links.items()},
        'inheritance_mask': f'{mask:08X}', 'effective_lighting': lighting,
        'references': placements, 'lights': lights, 'sphere_overlap_pairs': overlap,
        'findings': findings, 'models': sorted(models),
        'limits': ['Unsaved CK edits are not on disk.',
            'Overlap is an authoring proxy, not GPU time, cone intersection, occlusion or runtime light activation.',
            'Record IDs are canonical owner-plugin/local-ID pairs, not runtime load slots.',
            'Active order includes installed vanilla DLC/CCC files, enabled plugins and their declared masters.',
            'Exterior weather/region selection and runtime image-space modifiers are not inferred from the CELL.']}
    if assets:
        from .assets import audit_assets
        report['assets'] = audit_assets(game, order.names, models, output / 'assets', log)
    for plugin in order.names:
        order.check(plugin)
    if names is None and active_names(game, local) != selected_names:
        raise ValueError('The active load order changed during the audit; rerun it')
    write_report(report, output)
    log('Report: ' + str(output / 'report.html'))
    return report


def write_report(report, output):
    output = Path(output)
    def finite(value):
        if isinstance(value, float) and not math.isfinite(value):
            return str(value)
        if isinstance(value, dict):
            return {k: finite(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [finite(v) for v in value]
        return value
    report = finite(report)
    (output / 'report.json').write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    sections = []
    for key in ('cell', 'override_chain', 'links', 'effective_lighting', 'lights',
                'sphere_overlap_pairs', 'findings', 'assets', 'limits'):
        sections.append(f'<details open><summary>{html.escape(key.replace("_", " ").title())}</summary>'
                        f'<pre>{html.escape(json.dumps(report.get(key, []), indent=2))}</pre></details>')
    page = ('<!doctype html><meta charset="utf-8"><title>CK Lighting Audit</title>'
            '<style>body{font:16px system-ui;background:#171b22;color:#e4e9f2;max-width:1100px;margin:32px auto;padding:0 20px}'
            'summary{font-size:1.2rem;cursor:pointer}details{background:#222936;padding:18px;margin:12px 0;border-radius:8px}'
            'pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}</style>'
            '<h1>CK Lighting Audit</h1><p>Read-only authoring report. Sphere overlap is not measured GPU cost.</p>'
            + ''.join(sections))
    (output / 'report.html').write_text(page, encoding='utf-8')
