"""Strict one-cube FO4 clean-precombine readback, including external geometry.

Metadata follows nifxml BSPackedSharedGeomData, not embedded BSPackedGeomData.
PSG/CSG layout is bound to exact CK137 CompressPSG (14048DDE0).
No NIF/CSG writes, editor calls or fallback conversion.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import zlib


class Reader:
    def __init__(self, raw):
        self.raw, self.offset = raw, 0

    def take(self, size):
        if size < 0 or self.offset + size > len(self.raw):
            raise ValueError('Truncated native shared-geometry structure')
        value = self.raw[self.offset:self.offset + size]
        self.offset += size
        return value

    def values(self, fmt):
        return struct.unpack('<' + fmt, self.take(struct.calcsize('<' + fmt)))

    def one(self, fmt='I'):
        return self.values(fmt)[0]


def crc32_bethesda(name):
    value = 0
    for byte in name.lower().encode('ascii'):
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xedb88320 if value & 1 else 0)
    return value


def nif_blocks(raw):
    if len(raw) > 8 * 1024 * 1024:
        raise ValueError('Clean cube NIF exceeds supported size')
    reader = Reader(raw)
    newline = raw.find(b'\n', 0, 128)
    if newline < 0:
        raise ValueError('Missing NIF header')
    reader.take(newline + 1)
    if reader.values('IBIII')[:2] != (0x14020007, 1):
        raise ValueError('Expected little-endian 20.2.0.7 NIF')
    # Re-read fixed version tuple for explicit user/count/stream guards.
    reader.offset = newline + 1
    _, _, user, count, stream = reader.values('IBIII')
    if user != 12 or stream != 130 or not 1 <= count <= 128:
        raise ValueError('This validator supports the bounded FO4 cube product only')
    for _ in range(4):
        reader.take(reader.one('B'))
    type_count = reader.one('H')
    if not 1 <= type_count <= 64:
        raise ValueError('Unexpected NIF block type count')
    types = [reader.take(reader.one()).decode('ascii') for _ in range(type_count)]
    indices = [reader.one('H') for _ in range(count)]
    sizes = [reader.one() for _ in range(count)]
    string_count, max_string = reader.values('II')
    if string_count > 256 or max_string > 4096:
        raise ValueError('Unexpected cube NIF string table')
    strings = [reader.take(reader.one()).decode('utf-8') for _ in range(string_count)]
    group_count = reader.one()
    if group_count:
        raise ValueError('NIF groups are not part of the verified cube format')
    blocks = []
    for index, size in zip(indices, sizes):
        if index >= type_count:
            raise ValueError('NIF block type index out of range')
        blocks.append((types[index], reader.take(size)))
    root_count = reader.one()
    if root_count != 1 or reader.one() != 0 or reader.offset != len(raw):
        raise ValueError('NIF root/footer mismatch')
    return blocks, strings


def shared_metadata(raw):
    blocks, strings = nif_blocks(raw)
    extras, shapes = {}, []
    for index, (name, body) in enumerate(blocks):
        if name != 'BSPackedCombinedSharedGeomDataExtra':
            continue
        r = Reader(body)
        string_id = r.one()
        if string_id != 0xffffffff and string_id >= len(strings):
            raise ValueError('Shared metadata string reference is invalid')
        desc, vertices, triangles, flags1, flags2, count = r.values('QIIIII')
        if count != 1:
            raise ValueError('Only the observed single-object shared cube is supported')
        objects = [r.values('II') for _ in range(count)]
        data = []
        for file_hash, offset in objects:
            values = r.values('9I')
            num_verts, lods, tris0, start0, tris1, start1, tris2, start2, combined = values
            if lods > 3 or combined != 1:
                raise ValueError('Unexpected shared cube LOD/instance metadata')
            transform = r.values('18f')
            if not all(math.isfinite(x) for x in transform):
                raise ValueError('Nonfinite shared transform/bounds')
            vertex_desc = r.one('Q')
            data.append({'filename_hash': file_hash, 'data_offset': offset,
                         'vertices': num_verts, 'lods': lods,
                         'triangles_by_lod': [tris0, tris1, tris2],
                         'triangle_offsets': [start0, start1, start2],
                         'vertex_desc': vertex_desc, 'combined': combined,
                         'rotation': list(transform[1:10]), 'translation': list(transform[10:13]),
                         'scale': transform[13], 'bound_sphere': list(transform[14:18])})
        if r.offset != len(body):
            raise ValueError('Shared metadata size differs from shared-only schema')
        extras[index] = {'vertices': vertices, 'triangles': triangles, 'vertex_desc': desc, 'data': data}
    for index, (name, body) in enumerate(blocks):
        if name != 'BSTriShape':
            continue
        r = Reader(body)
        r.one()  # name string ref
        count = r.one()
        if count > 16:
            raise ValueError('Unexpected shape extra-data count')
        refs = [r.one() for _ in range(count)]
        r.take(4 + 4 + 12 + 36 + 4 + 4 + 16)  # controller, flags, transform, collision, bounds
        _, shader, _ = r.values('iii')
        desc, triangles, vertices, data_size = r.values('Q I H I')
        if data_size != 0 or r.offset != len(body) or not 0 <= shader < len(blocks) or blocks[shader][0] != 'BSLightingShaderProperty':
            raise ValueError('Expected external-geometry BSTriShape and valid lighting shader link')
        linked = [extras[value] for value in refs if value in extras]
        if len(linked) != 1 or linked[0]['vertices'] != vertices or linked[0]['triangles'] != triangles:
            raise ValueError('Shared geometry totals/link differ from the shape')
        shapes.append({'block': index, 'vertices': vertices, 'triangles': triangles,
                       'vertex_desc': desc, 'embedded_data_bytes': data_size, 'shared': linked[0]})
    if len(shapes) != 1 or len(extras) != 1:
        raise ValueError('Expected the one shared cube shape')
    return {'block_types': [name for name, _ in blocks], 'shapes': shapes}


def shared_stream(psg, csg):
    r = Reader(psg)
    if r.take(4) != b'bpsg' or r.one() != 1:
        raise ValueError('Expected one-entry native PSG')
    record = r.take(20)
    data_offset, desc, vertices, indices = struct.unpack('<IQII', record)
    payload = r.take(len(psg) - r.offset)
    stride = (desc & 15) * 4
    if data_offset != 0 or not stride or len(payload) != vertices * stride + indices * 2 or indices % 3:
        raise ValueError('Shared stream vertex/index ranges do not match its record')
    r = Reader(csg)
    if r.take(4) != b'bcsg':
        raise ValueError('CSG signature mismatch')
    records, chunks = r.values('II')
    if records != 1 or chunks != 1:
        raise ValueError('Only the observed one-record, one-chunk CSG is supported')
    packed_size, packed_offset = r.values('II')
    if r.take(20) != record or packed_offset != r.offset or packed_offset + packed_size != len(csg):
        raise ValueError('CSG record/chunk range differs from native PSG')
    decoder = zlib.decompressobj()
    decoded = decoder.decompress(r.take(packed_size), 65537)
    if (len(decoded) > 65536 or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail or decoded != payload):
        raise ValueError('CSG is not a bounded lossless encoding of PSG geometry')
    flags = (desc >> 44) & 0xfff
    if not flags & 1:
        raise ValueError('Shared cube has no vertex positions')
    position_format = '<3f' if flags & 0x400 else '<3e'
    positions = [struct.unpack_from(position_format, payload, i * stride) for i in range(vertices)]
    if not all(math.isfinite(x) for position in positions for x in position):
        raise ValueError('Nonfinite external vertex position')
    triangle_indices = list(struct.unpack_from('<' + 'H' * indices, payload, vertices * stride))
    if any(value >= vertices for value in triangle_indices):
        raise ValueError('External triangle index exceeds vertex range')
    return {'data_offset': data_offset, 'vertex_desc': desc, 'vertices': vertices,
            'triangles': indices // 3, 'vertex_stride': stride,
            'geometry_sha256': hashlib.sha256(payload).hexdigest(),
            'csg_lossless_matches_psg': True,
            'bounds_min': [min(p[i] for p in positions) for i in range(3)],
            'bounds_max': [max(p[i] for p in positions) for i in range(3)]}


def inspect(nif, psg, csg):
    nif, psg, csg = map(Path, (nif, psg, csg))
    metadata = shared_metadata(nif.read_bytes())
    geometry = shared_stream(psg.read_bytes(), csg.read_bytes())
    expected_hash = crc32_bethesda(csg.stem)
    for shape in metadata['shapes']:
        for item in shape['shared']['data']:
            if (item['filename_hash'] != expected_hash or item['data_offset'] != geometry['data_offset'] or
                    item['vertex_desc'] != geometry['vertex_desc'] or item['vertices'] != geometry['vertices'] or
                    item['triangles_by_lod'][0] != geometry['triangles']):
                raise ValueError('Native NIF CSG filename/record/geometry link mismatch')
    return {'schema': 1, 'files': {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (nif, psg, csg)},
            'metadata': metadata, 'external_geometry': geometry,
            'expected_csg_filename_hash': f'{expected_hash:08X}',
            'native_reader_supported_scope': 'one-entry CK137 clean cube',
            'native_build_complete': False, 'installed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('nif')
    parser.add_argument('psg')
    parser.add_argument('csg')
    a = parser.parse_args()
    print(json.dumps(inspect(a.nif, a.psg, a.csg), indent=2))
