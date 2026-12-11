"""Minimal TES5/FO4 plugin reader: walk records, decode subrecords."""
import struct, zlib


def walk(b, p=None, end=None):
    """Yield (type, formid, flags, offset_of_header, data_bytes_raw) for every record."""
    if p is None:
        # skip TES4 header
        sz, = struct.unpack_from('<I', b, 4)
        p = 24 + sz
        end = len(b)
    while p < end:
        t = b[p:p + 4]
        sz, = struct.unpack_from('<I', b, p + 4)
        if t == b'GRUP':
            yield from walk(b, p + 24, p + sz)
            p += sz
        else:
            flags, fid = struct.unpack_from('<II', b, p + 8)
            yield t, fid, flags, p, b[p + 24:p + 24 + sz]
            p += 24 + sz


def data(flags, raw):
    if flags & 0x40000:
        return zlib.decompress(raw[4:])
    return raw


def subs(d):
    p = 0; big = None
    while p < len(d):
        t = d[p:p + 4]; n, = struct.unpack_from('<H', d, p + 4); p += 6
        if t == b'XXXX':
            big, = struct.unpack_from('<I', d, p); p += n; continue
        if big is not None:
            n, big = big, None
        yield t, d[p:p + n]; p += n


def masters(b):
    sz, = struct.unpack_from('<I', b, 4)
    return [v[:-1].decode() for t, v in subs(b[24:24 + sz]) if t == b'MAST']
