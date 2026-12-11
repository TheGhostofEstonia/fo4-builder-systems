"""Strict, byte-preserving FO4 material edits and bounded 2D DDS validation.

The installed PyNifly reader owns version/field routing. We record its byte
spans rather than reserializing its incomplete ctypes model. Only selected
texture strings change; all other bytes, including extension tails, survive.
"""
import hashlib
import importlib.util
import io
import math
from pathlib import Path, PureWindowsPath
import struct
import zlib

from . import GAME
from .assets import dds_info

READER = GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly/pyn/bgsmaterial.py'
FORMATS = {
    'BC1_UNORM': (71, 8, 4), 'BC1_UNORM_SRGB': (72, 8, 4),
    'BC2_UNORM': (74, 16, 4), 'BC2_UNORM_SRGB': (75, 16, 4),
    'BC3_UNORM': (77, 16, 4), 'BC3_UNORM_SRGB': (78, 16, 4),
    'BC4_UNORM': (80, 8, 1), 'BC5_UNORM': (83, 16, 2),
    'BC7_UNORM': (98, 16, 4), 'BC7_UNORM_SRGB': (99, 16, 4),
    'R8G8B8A8_UNORM': (28, 0, 4), 'R8G8B8A8_UNORM_SRGB': (29, 0, 4),
}
LEGACY = {b'DXT1': 'BC1_UNORM', b'DXT3': 'BC2_UNORM', b'DXT5': 'BC3_UNORM',
          b'ATI1': 'BC4_UNORM', b'BC4U': 'BC4_UNORM', b'ATI2': 'BC5_UNORM', b'BC5U': 'BC5_UNORM'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def relative(value, prefix, suffix=None):
    if not isinstance(value, str) or not value or '\x00' in value or ':' in value:
        raise ValueError('Expected a game-relative asset path')
    path = PureWindowsPath(value)
    reserved = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
    if path.anchor or path.drive or '..' in path.parts or any(p.rstrip(' .') != p or p.split('.')[0].upper() in reserved for p in path.parts):
        raise ValueError('Unsafe game-relative asset path: '+value)
    if not path.parts or path.parts[0].casefold() != prefix.casefold():
        raise ValueError('Asset must be under '+prefix)
    if suffix and path.suffix.casefold() not in suffix:
        raise ValueError('Unexpected asset extension')
    return '/'.join(path.parts)


def _reader(path):
    spec = importlib.util.spec_from_file_location('_ckwt_material_reader', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def inspect_material(raw, reader=READER):
    if isinstance(raw, (str, Path)):
        raw = Path(raw).read_bytes()
    if not isinstance(raw, bytes) or not 8 <= len(raw) <= 1024*1024:
        raise ValueError('Expected a material of at most 1 MiB')
    signature, version = struct.unpack_from('<4sI', raw)
    # Version 2 is Fallout 4's native material layout. Later layouts in the
    # shared reader include other games and ambiguous duplicate texture names.
    if signature not in (b'BGSM', b'BGEM') or version != 2:
        raise ValueError('This lossless editor supports FO4 BGSM/BGEM version 2')
    module = _reader(reader)
    base = module.BGSMaterial if signature == b'BGSM' else module.BGEMaterial

    class Strict(base):
        def read_field(self, name, kind):
            if hasattr(kind, '_length_'):
                fmt = '<'+(str(kind._length_)+'s' if kind._type_._type_ == 'c'
                           else kind._type_._type_*kind._length_)
            else:
                fmt = '<'+kind._type_
            size = struct.calcsize(fmt)
            data = self.sourcefile.read(size)
            if len(data) != size:
                raise ValueError('Truncated material field: '+name)
            values = struct.unpack(fmt, data)
            setattr(self, name, values if len(values) > 1 else values[0])
            if any(isinstance(v, float) and not math.isfinite(v) for v in values):
                raise ValueError('Nonfinite material field: '+name)

        def read_text(self, name, condition=True):
            if not condition:
                return
            start = self.sourcefile.tell()
            length = self.sourcefile.read(4)
            if len(length) != 4:
                raise ValueError('Truncated material texture length')
            count, = struct.unpack('<I', length)
            if count > 4096:
                raise ValueError('Material texture path exceeds 4096 bytes')
            value = self.sourcefile.read(count)
            if len(value) != count or (value and (value[-1] != 0 or b'\x00' in value[:-1])):
                raise ValueError('Malformed material texture string: '+name)
            text = value[:-1].decode('utf-8') if value else ''
            if name in self.spans:
                raise ValueError('Ambiguous material texture slot: '+name)
            self.spans[name] = (start, self.sourcefile.tell())
            self.textures[name] = text

    value = Strict()
    value.spans = {}
    stream = io.BytesIO(raw)
    value._read(stream)  # bypass reader.read(), which suppresses parse errors
    return {'signature': signature.decode(), 'version': version, 'sha256': sha(raw),
            'textures': value.textures, 'spans': value.spans,
            'known_bytes': stream.tell(), 'unknown_tail_bytes': len(raw)-stream.tell(),
            'model_space_normals': bool(getattr(value, 'modelSpaceNormals', False))}


def patch_material(raw, replacements, reader=READER):
    info = inspect_material(raw, reader)
    if not replacements or set(replacements)-set(info['spans']) or 'RootMaterialPath' in replacements:
        raise ValueError('Choose existing texture slots; root material inheritance is preserved')
    changes = []
    for slot, texture in replacements.items():
        name = relative(texture, 'Textures', ('.dds',))
        data = name.replace('/', '\\').encode('utf-8')+b'\x00'
        changes.append((*info['spans'][slot], struct.pack('<I', len(data))+data))
    result = raw
    for start, end, data in sorted(changes, reverse=True):
        result = result[:start]+data+result[end:]
    check = inspect_material(result, reader)
    for slot, texture in replacements.items():
        if check['textures'][slot].replace('\\', '/').casefold() != texture.replace('\\', '/').casefold():
            raise ValueError('Material texture patch readback mismatch')
    return result


def inspect_dds(path):
    info = dds_info(path)  # existing owner handles base metadata
    raw = Path(path).read_bytes()
    if len(raw) > 512*1024*1024:
        raise ValueError('DDS exceeds the 512 MiB roundtrip limit')
    if struct.unpack_from('<I', raw, 76)[0] != 32:
        raise ValueError('Malformed DDS pixel format header')
    if info['mips'] != info['full_mips'] or max(info['width'], info['height']) > 16384:
        raise ValueError('DDS needs valid dimensions and its complete mip chain')
    depth, = struct.unpack_from('<I', raw, 24)
    caps2, = struct.unpack_from('<I', raw, 112)
    if depth > 1 or caps2 & (0xFE00 | 0x200000):
        raise ValueError('Only single 2D textures are edited; cube/volume originals remain untouched')
    if raw[84:88] == b'DX10':
        if len(raw) < 148:
            raise ValueError('Truncated DDS DX10 header')
        dxgi, dimension, misc, count, alpha = struct.unpack_from('<5I', raw, 128)
        if dimension != 3 or count != 1 or misc & 4 or alpha not in (0, 1, 3):
            raise ValueError('Only single 2D DDS resources with unknown/straight/opaque alpha are supported; premultiplied/custom alpha needs an explicit authoring conversion')
        name = next((name for name, spec in FORMATS.items() if spec[0] == dxgi), None)
        header = 148
    else:
        name, header = LEGACY.get(raw[84:88]), 128
    if not name:
        raise ValueError('Unsupported DDS format for this roundtrip')
    dxgi, block, channels = FORMATS[name]
    width, height, payload = info['width'], info['height'], 0
    for _ in range(info['mips']):
        payload += max(1, (width+3)//4)*max(1, (height+3)//4)*block if block else width*height*4
        width, height = max(1, width//2), max(1, height//2)
    if len(raw) != header+payload:
        raise ValueError('DDS mip payload size mismatch or trailing bytes')
    return dict(info, format=name, channels=channels, color_space='srgb' if name.endswith('_SRGB') else 'linear',
                sha256=sha(raw), payload_bytes=payload)


def inspect_png(path):
    raw = Path(path).read_bytes()
    if len(raw) < 33 or raw[:8] != b'\x89PNG\r\n\x1a\n' or raw[12:16] != b'IHDR':
        raise ValueError('Expected a PNG exported by the authoring application')
    width, height, bits, kind, compression, filter_, interlace = struct.unpack_from('>IIBBBBB', raw, 16)
    if not 1 <= width <= 16384 or not 1 <= height <= 16384 or bits not in (8, 16) or kind not in (0, 2, 4, 6):
        raise ValueError('Use an 8/16-bit grayscale, RGB or RGBA PNG of at most 16384 pixels per side')
    return {'width': width, 'height': height, 'bits': bits, 'channels': {0: 1, 2: 3, 4: 2, 6: 4}[kind],
            'sha256': sha(raw)}


def png_data_copy(raw):
    """Honor explicitly declared data values despite Blender's sRGB PNG tags.

    This DirectXTex/WIC version otherwise gamma-decodes even a Blender
    Non-Color normal export. Preserve every pixel/IDAT byte; remove only color
    interpretation metadata from a private conversion copy, never the source.
    """
    if raw[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError('Invalid PNG signature')
    result = bytearray(raw[:8]); offset = 8; ended = False
    color_chunks = {b'sRGB', b'gAMA', b'iCCP', b'cHRM', b'cICP', b'mDCV', b'cLLI'}
    while offset < len(raw):
        if offset+12 > len(raw):
            raise ValueError('Truncated PNG chunk')
        size, = struct.unpack_from('>I', raw, offset)
        end = offset+12+size
        if end > len(raw):
            raise ValueError('Truncated PNG chunk payload')
        kind = raw[offset+4:offset+8]
        crc, = struct.unpack_from('>I', raw, end-4)
        if zlib.crc32(raw[offset+4:end-4]) & 0xFFFFFFFF != crc:
            raise ValueError('PNG chunk CRC mismatch')
        if kind not in color_chunks:
            result.extend(raw[offset:end])
        offset = end
        if kind == b'IEND':
            ended = True
            break
    if not ended or offset != len(raw):
        raise ValueError('PNG missing IEND or contains trailing bytes')
    return bytes(result)
