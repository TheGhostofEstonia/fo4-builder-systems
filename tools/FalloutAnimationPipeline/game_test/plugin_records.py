"""Minimal Fallout 4 record reader/writer, retaining opaque subrecord bytes."""
from __future__ import annotations
from dataclasses import dataclass
import struct
import zlib
import mmap
from pathlib import Path


@dataclass
class Record:
    signature: bytes
    form_id: int
    flags: int
    payload: bytes
    tail: bytes = b'\0' * 8
    groups: tuple = ()

    def subs(self):
        return list(subrecords(self.payload))

    @property
    def editor_id(self):
        return next((data.rstrip(b'\0').decode('utf-8', 'replace')
                     for sig, data in self.subs() if sig == b'EDID'), '')


def records(path, signatures=None):
    def walk(start, end, groups=()):
        cursor = start
        while cursor < end:
            if end-cursor < 24:
                raise ValueError('Truncated plugin record header')
            sig = bytes(raw[cursor:cursor+4])
            size, = struct.unpack_from('<I', raw, cursor+4)
            if sig == b'GRUP':
                if size < 24 or cursor+size > end:
                    raise ValueError('Invalid plugin group length')
                label, kind = struct.unpack_from('<4si', raw, cursor+8)
                yield from walk(cursor+24, cursor+size, groups+((label.hex(), kind),))
                cursor += size
            else:
                if cursor+24+size > end:
                    raise ValueError('Plugin record overruns its group')
                flags, form_id = struct.unpack_from('<II', raw, cursor+8)
                if signatures is None or sig in signatures:
                    # Filtering before copying/inflating makes selected-record audits cheap.
                    payload = bytes(raw[cursor+24:cursor+24+size])
                    if flags & 0x40000:
                        if len(payload) < 4:
                            raise ValueError('Truncated compressed record')
                        unpacked, = struct.unpack_from('<I', payload)
                        decoder = zlib.decompressobj()
                        payload = decoder.decompress(payload[4:], unpacked+1)
                        if len(payload) != unpacked or not decoder.eof or decoder.unused_data:
                            raise ValueError('Invalid compressed record length')
                    yield Record(sig, form_id, flags & ~0x40000, payload,
                                 bytes(raw[cursor+16:cursor+24]), groups)
                cursor += 24 + size
    with Path(path).open('rb') as stream:
        if not stream.seek(0, 2):
            raise ValueError('Empty plugin')
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as raw:
            yield from walk(0, len(raw))


def subrecords(payload):
    cursor = 0
    extended = None
    while cursor < len(payload):
        if len(payload)-cursor < 6:
            raise ValueError('Truncated subrecord header')
        sig, size = struct.unpack_from('<4sH', payload, cursor)
        cursor += 6
        if sig == b'XXXX':
            if size != 4 or extended is not None or cursor+4 > len(payload):
                raise ValueError('Invalid extended subrecord size')
            extended, = struct.unpack_from('<I', payload, cursor)
            cursor += size
            continue
        size = extended if extended is not None else size
        extended = None
        if cursor+size > len(payload):
            raise ValueError('Subrecord data overruns record')
        yield sig, payload[cursor:cursor+size]
        cursor += size
    if cursor != len(payload) or extended is not None:
        raise ValueError('Subrecord data overruns record')


def sub(sig, data):
    if isinstance(sig, str):
        sig = sig.encode('ascii')
    if len(data) > 65535:
        return b'XXXX\x04\0' + struct.pack('<I', len(data)) + sig + b'\0\0' + data
    return struct.pack('<4sH', sig, len(data)) + data


def packed(record):
    return struct.pack('<4sIII', record.signature, len(record.payload),
                       record.flags & ~0x40000, record.form_id) + record.tail + record.payload


def group(label, kind, content):
    return struct.pack('<4sI4siHHHH', b'GRUP', 24+len(content), label, kind, 0, 0, 0, 0)+content


def zstr(text):
    return text.encode('utf-8') + b'\0'


def replace_subs(record, changes, remove=()):
    seen = set()
    pieces = []
    for sig, data in record.subs():
        if sig in remove:
            continue
        if sig in changes:
            if sig in seen:
                continue
            data = changes[sig]
            seen.add(sig)
        pieces.append(sub(sig, data))
    pieces.extend(sub(sig, data) for sig, data in changes.items() if sig not in seen)
    return b''.join(pieces)
