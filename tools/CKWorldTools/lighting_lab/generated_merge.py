"""Merge native CK metadata into a new owned interior fixture, never arbitrary ESPs.

The source filename and all bytes outside selected CELL metadata are preserved.
Only typed FormIDs in XCRI/XPRI/RVIS are translated through TES4 master names.
No record creation, master changes, generic payload rewriting, or deployment.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import struct
import zlib

GAME = Path(r'D:\SteamLibrary\steamapps\common\Fallout 4').resolve()
FIELDS = {'precombine': (b'PCMB', b'XCRI'), 'previs': (b'VISI', b'RVIS', b'XPRI')}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def subs(raw):
    result = []
    offset = 0
    extended = None
    while offset < len(raw):
        if offset + 6 > len(raw):
            raise ValueError('Truncated subrecord header')
        sig, size = struct.unpack_from('<4sH', raw, offset)
        offset += 6
        if sig == b'XXXX':
            if size != 4 or extended is not None or offset + 4 > len(raw):
                raise ValueError('Invalid extended subrecord length')
            extended = struct.unpack_from('<I', raw, offset)[0]
            offset += 4
            continue
        if extended is not None:
            size, extended = extended, None
        if offset + size > len(raw):
            raise ValueError('Truncated subrecord payload')
        result.append((sig, raw[offset:offset + size]))
        offset += size
    if extended is not None:
        raise ValueError('Unconsumed extended length')
    return result


def pack_sub(sig, value):
    if len(value) > 65535:
        return struct.pack('<4sHI4sH', b'XXXX', 4, len(value), sig, 0) + value
    return struct.pack('<4sH', sig, len(value)) + value


@dataclass
class Node:
    header: bytes
    body: bytes
    children: list | None = None
    replacement: bytes | None = None

    @property
    def sig(self):
        return self.header[:4]

    @property
    def form_id(self):
        return struct.unpack_from('<I', self.header, 12)[0]

    def payload(self):
        if struct.unpack_from('<I', self.header, 8)[0] & 0x40000:
            if len(self.body) < 4:
                raise ValueError('Truncated compressed record size')
            size = struct.unpack_from('<I', self.body)[0]
            if size > 64 * 1024 * 1024:
                raise ValueError('Fixture record exceeds decoded size limit')
            decoder = zlib.decompressobj()
            value = decoder.decompress(self.body[4:], size + 1)
            if (len(value) != size or not decoder.eof or
                    decoder.unconsumed_tail or decoder.unused_data):
                raise ValueError('Compressed record size/stream mismatch')
            return value
        return self.body

    def serialize(self):
        if self.children is not None:
            body = b''.join(child.serialize() for child in self.children)
            return self.header[:4] + struct.pack('<I', 24 + len(body)) + self.header[8:] + body
        if self.replacement is None:
            return self.header + self.body
        body = self.replacement
        if struct.unpack_from('<I', self.header, 8)[0] & 0x40000:
            body = struct.pack('<I', len(body)) + zlib.compress(body)
        return self.header[:4] + struct.pack('<I', len(body)) + self.header[8:] + body


def parse(raw):
    def walk(start, end, depth=0):
        if depth > 16:
            raise ValueError('Fixture group nesting exceeds limit')
        result = []
        while start < end:
            if end - start < 24:
                raise ValueError('Truncated plugin record/group')
            header = raw[start:start + 24]
            size = struct.unpack_from('<I', header, 4)[0]
            stop = start + (size if header[:4] == b'GRUP' else 24 + size)
            if stop > end or stop <= start + 23:
                raise ValueError('Invalid plugin group/record size')
            children = walk(start + 24, stop, depth + 1) if header[:4] == b'GRUP' else None
            result.append(Node(header, raw[start + 24:stop], children))
            start = stop
        return result
    if len(raw) > 256 * 1024 * 1024:
        raise ValueError('Not a small owned fixture')
    nodes = walk(0, len(raw))
    if not nodes or nodes[0].sig != b'TES4':
        raise ValueError('Expected a TES4 plugin')
    return nodes


def leaves(nodes):
    for node in nodes:
        if node.children is None:
            yield node
        else:
            yield from leaves(node.children)


def masters(header):
    if struct.unpack_from('<I', header.header, 8)[0] & 0x200:
        raise ValueError('ESL fixtures are not supported')
    result = [value.rstrip(b'\0').decode('ascii') for sig, value in subs(header.payload()) if sig == b'MAST']
    if len(result) > 253 or len({name.casefold() for name in result}) != len(result):
        raise ValueError('Invalid master list')
    return result


def field_map(node):
    result = {}
    for sig, data in subs(node.payload()):
        if sig in result:
            raise ValueError('Duplicate field in native CELL: ' + sig.decode('ascii'))
        result[sig] = data
    return result


def merge_owned_generated(source, generated, phase, output, expected_cell_ids):
    """Return a receipt after writing a separate same-basename owned fixture copy.

    expected_cell_ids are source-file FormIDs, not load-order IDs. The first live
    pilot must still confirm native output/readback; this function launches none.
    """
    if phase not in FIELDS:
        raise ValueError('Unknown native build phase')
    source, generated, output = map(lambda p: Path(p).resolve(), (source, generated, output))
    if source == output or generated == output:
        raise ValueError('Merge requires a separate output copy')
    if output == GAME or output.is_relative_to(GAME):
        raise ValueError('Merge output cannot be in the game installation')
    if output.name != source.name:
        raise ValueError('Native geometry requires the original plugin basename')
    wanted = set(expected_cell_ids)
    if not wanted or len(wanted) > 16:
        raise ValueError('Declare 1 to 16 owned fixture CELL FormIDs')
    source_raw, generated_raw = source.read_bytes(), generated.read_bytes()
    source_nodes, native_nodes = parse(source_raw), parse(generated_raw)
    source_masters, native_masters = masters(source_nodes[0]), masters(native_nodes[0])
    source_names = source_masters + [source.name]
    native_names = native_masters + [generated.name]
    by_name = {name.casefold(): index for index, name in enumerate(source_names)}
    if source.name.casefold() not in {name.casefold() for name in native_masters}:
        raise ValueError('Generated plugin does not master the source fixture')
    source_records = {node.form_id: node for node in leaves(source_nodes) if node.sig != b'TES4'}
    if len(source_records) != sum(node.sig != b'TES4' for node in leaves(source_nodes)):
        raise ValueError('Duplicate source FormIDs')
    cells = {fid: node for fid, node in source_records.items() if node.sig == b'CELL'}
    if set(cells) != wanted or any(fid >> 24 != len(source_masters) for fid in cells):
        raise ValueError('Source must contain exactly the declared newly owned CELLs')
    for node in cells.values():
        fields = field_map(node)
        name = fields.get(b'EDID', b'').rstrip(b'\0').lower()
        if not name or name.startswith(b'test') or name == b'qasmoke':
            raise ValueError('Native generator excludes this CELL editor ID')
        data = fields.get(b'DATA', b'')
        if not data or not data[0] & 1 or struct.unpack_from('<I', node.header, 8)[0] & 0x80:
            raise ValueError('Only interiors with PreVis enabled are supported')

    def translate(fid, expected_sig):
        index, local = fid >> 24, fid & 0xffffff
        if index >= len(native_names) or native_names[index].casefold() not in by_name:
            raise ValueError('Metadata points outside the source master closure')
        namespace = native_names[index].casefold()
        if namespace != source.name.casefold():
            raise ValueError('This fixture merge accepts only newly owned metadata references')
        result = (by_name[namespace] << 24) | local
        if result not in source_records or source_records[result].sig != expected_sig:
            raise ValueError('Metadata reference is not a declared source record')
        return result

    changed = []
    seen = set()
    for node in leaves(native_nodes):
        if node.sig == b'TES4':
            continue
        if node.sig != b'CELL':
            raise ValueError('Unexpected generated record type; requires observed native contract: ' + node.sig.decode('ascii'))
        fid = translate(node.form_id, b'CELL')
        if fid not in wanted or fid in seen:
            raise ValueError('Unexpected/duplicate generated CELL')
        seen.add(fid)
        fields = field_map(node)
        replacements = {}
        for sig in FIELDS[phase]:
            if sig not in fields:
                continue
            data = fields[sig]
            if sig in (b'PCMB', b'VISI'):
                if len(data) != 2 or data == b'\0\0':
                    raise ValueError('Missing/invalid native generation timestamp')
            elif sig == b'RVIS':
                if len(data) != 4:
                    raise ValueError('Invalid RVIS size')
                data = struct.pack('<I', translate(struct.unpack('<I', data)[0], b'CELL'))
            elif sig == b'XPRI':
                if len(data) % 4:
                    raise ValueError('Invalid XPRI size')
                data = b''.join(struct.pack('<I', translate(value[0], b'REFR')) for value in struct.iter_unpack('<I', data))
            elif sig == b'XCRI':
                if len(data) < 8:
                    raise ValueError('Truncated XCRI counts')
                mesh_count, ref_words = struct.unpack_from('<II', data)
                # xEdit's wbCELLCombinedRefsCounter divides References Count by
                # two: native stores the number of u32 members, not pair count.
                if not mesh_count or not ref_words or ref_words % 2 or len(data) != 8 + mesh_count * 4 + ref_words * 4:
                    raise ValueError('XCRI is empty or counts do not match payload')
                mesh_keys = set(struct.unpack_from('<' + 'I' * mesh_count, data, 8))
                value = bytearray(data)
                for offset in range(8 + mesh_count * 4, len(data), 8):
                    ref, key = struct.unpack_from('<II', data, offset)
                    if key not in mesh_keys:
                        raise ValueError('XCRI reference uses an undeclared combined mesh')
                    struct.pack_into('<I', value, offset, translate(ref, b'REFR'))
                data = bytes(value)
            replacements[sig] = data
        # A scene consisting entirely of combined geometry can omit XPRI.
        # Meaningful PreVis is proven separately by its owned nonempty UVD.
        required = (b'PCMB', b'XCRI') if phase == 'precombine' else (b'VISI',)
        if not all(sig in replacements for sig in required):
            raise ValueError('Native output is incomplete for a nonempty fixture')
        original = cells[fid]
        old = subs(original.payload())
        keep = [(sig, value) for sig, value in old if sig not in FIELDS[phase]]
        original.replacement = b''.join(pack_sub(sig, value) for sig, value in keep + list(replacements.items()))
        changed.append({'cell': f'{fid:08X}', 'fields': [sig.decode('ascii') for sig in replacements]})
    if seen != wanted:
        raise ValueError('Native output omitted a declared owned CELL')
    merged = b''.join(node.serialize() for node in source_nodes)
    # Reparse and independently check every unrelated payload/header stayed intact.
    readback = {node.form_id: node for node in leaves(parse(merged)) if node.sig != b'TES4'}
    for fid, node in source_records.items():
        other = readback[fid]
        if fid not in wanted:
            if other.serialize() != node.serialize():
                raise ValueError('Unrelated source record changed')
        elif (other.header[8:] != node.header[8:] or
              [(s, v) for s, v in subs(other.payload()) if s not in FIELDS[phase]] !=
              [(s, v) for s, v in subs(node.payload()) if s not in FIELDS[phase]]):
            raise ValueError('Unrelated CELL content changed')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb') as stream:
        stream.write(merged)
    if output.read_bytes() != merged:
        raise ValueError('Merge readback differs')
    return {'schema': 1, 'phase': phase, 'source': str(source), 'generated': str(generated),
            'output': str(output), 'source_sha256': digest(source_raw),
            'generated_sha256': digest(generated_raw), 'output_sha256': digest(merged),
            'cells': changed, 'source_masters_preserved': source_masters,
            'runtime_verified': False, 'installed': False}
