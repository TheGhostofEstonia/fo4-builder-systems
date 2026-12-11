"""Read-only guards for FO4's REFR-date invalidation of CELL PCMB/VISI.

Exact 1.11.240 load path 1402F1370 rejects an XCRI member with VCI1 date zero
or newer than CELL.PCMB. Dates are opaque uint16 native values here: never
invent, normalize or backdate an author's record to make a build pass.
"""
import struct

from . import generated_merge as gm


def reference_date(tail, form_id, pcmb=None):
    """Validate the eight bytes at record-header+16; return its VCI1 uint16."""
    if len(tail) != 8:
        raise ValueError(f'REFR {form_id:08X} has a malformed record-header tail')
    value = struct.unpack_from('<H', tail)[0]
    if value == 0:
        raise ValueError(f'REFR {form_id:08X} has zero VCI1 date; save/correct the owning authored record before native generation')
    if pcmb is not None and value > pcmb:
        raise ValueError(f'REFR {form_id:08X} VCI1 date {value:04X} is newer than native PCMB {pcmb:04X}; rebuild without backdating the reference')
    return value


def combined_reference_dates(nodes, *, require_visibility=False):
    """Check actual merged XCRI members, preserving every input byte."""
    rows = list(gm.leaves(nodes))
    records = {node.form_id: node for node in rows if node.sig != b'TES4'}
    if len(records) != len(rows) - 1:
        raise ValueError('Date validation requires unique source FormIDs')
    result = []
    for cell in (node for node in rows if node.sig == b'CELL'):
        fields = gm.field_map(cell)
        dates = {}
        for name in ((b'PCMB', b'VISI') if require_visibility else (b'PCMB',)):
            data = fields.get(name, b'')
            if len(data) != 2 or not struct.unpack('<H', data)[0]:
                raise ValueError(f'CELL {cell.form_id:08X} requires a nonzero native {name.decode()} date')
            dates[name] = struct.unpack('<H', data)[0]
        xcri = fields.get(b'XCRI', b'')
        if len(xcri) < 8:
            raise ValueError('Date validation requires bounded XCRI membership')
        mesh_count, ref_words = struct.unpack_from('<II', xcri)
        if not mesh_count or not ref_words or ref_words % 2 or len(xcri) != 8 + mesh_count * 4 + ref_words * 4:
            raise ValueError('Date validation XCRI counts do not match payload')
        keys = set(struct.unpack_from('<' + 'I' * mesh_count, xcri, 8))
        members, seen = [], set()
        for offset in range(8 + mesh_count * 4, len(xcri), 8):
            identity, key = struct.unpack_from('<II', xcri, offset)
            ref = records.get(identity)
            if identity in seen or ref is None or ref.sig != b'REFR' or key not in keys:
                raise ValueError('Date validation XCRI member is duplicate, missing, not REFR, or has an unknown mesh')
            if identity >> 24 != cell.form_id >> 24:
                raise ValueError('Date validation only supports owned CELL/XCRI reference identities')
            seen.add(identity)
            date = reference_date(ref.header[16:24], identity, dates[b'PCMB'])
            members.append({'reference': f'{identity:08X}', 'vci1_date': date})
        result.append({'cell': f'{cell.form_id:08X}', 'pcmb_date': dates[b'PCMB'],
            **({'visi_date': dates[b'VISI']} if require_visibility else {}), 'references': members})
    if not result:
        raise ValueError('Date validation found no owned combined CELL')
    return result
