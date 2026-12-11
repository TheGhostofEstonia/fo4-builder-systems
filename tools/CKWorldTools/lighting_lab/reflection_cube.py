"""Observed FO4 material EnvMap contract; no invented spatial-probe records."""
import hashlib
import json
import math
from pathlib import Path
import struct

from .probes import BASIS

CONTRACT = 'FO4_MATERIAL_ENVMAP_BGRA8_SRGB_CUBE_V1'
FACE_NAMES = ('+X', '-X', '+Y', '-Y', '+Z', '-Z')
FACE_DIRECTIONS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
SIZE, MIPS, DXGI = 128, 8, 87  # two retained vanilla examples use exactly this layout


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def face_ray(face, u, v):
    """World ray for top-down D3D cube UV; u right, v up, both -1..1."""
    rays = ((1, v, -u), (-1, v, u), (u, 1, -v), (u, -1, v), (u, v, 1), (-u, v, -1))
    if type(face) is not int or not 0 <= face < 6 or not all(math.isfinite(x) for x in (u, v)):
        raise ValueError('Expected a cube face and finite UV')
    ray = rays[face]
    length = math.sqrt(sum(x*x for x in ray))
    return tuple(x/length for x in ray)


def _rotation(rows, direction):
    if not isinstance(rows, list) or len(rows) != 3 or any(not isinstance(row, list) or len(row) != 3 for row in rows):
        raise ValueError('Every retained face needs its actual 3x3 camera rotation')
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for row in rows for v in row):
        raise ValueError('Nonfinite cube camera rotation')
    for i in range(3):
        for j in range(3):
            expected = 1 if i == j else 0
            if abs(sum(rows[k][i]*rows[k][j] for k in range(3))-expected) > 1e-5:
                raise ValueError('Cube camera rotation is not orthonormal')
    determinant = sum(rows[0][i]*(rows[1][(i+1)%3]*rows[2][(i+2)%3]-rows[1][(i+2)%3]*rows[2][(i+1)%3]) for i in range(3))
    if abs(determinant-1) > 1e-5 or any(abs(-rows[i][2]-direction[i]) > 1e-5 for i in range(3)):
        raise ValueError('Retained camera orientation does not match its declared cube face')
    return rows


def validate_probe(path, *, require_source=True):
    path = Path(path).resolve()
    value = json.loads(path.read_text(encoding='utf-8-sig'))
    if value.get('basis') != BASIS or value.get('units') != 'scene_linear_radiance':
        raise ValueError('Choose an existing six-face scene-linear radiance probe bake')
    source = value.get('source', {})
    faces = source.get('faces')
    if source.get('resolution') != SIZE or not isinstance(faces, list) or len(faces) != 6:
        raise ValueError('This native-compatible path needs six retained 128x128 HDR EXR faces; rebake explicitly at 128')
    if not math.isfinite(value.get('solid_angle', float('nan'))) or abs(value['solid_angle']-4*math.pi) > .001:
        raise ValueError('Source bake does not cover the full sphere')
    dependencies, normalized = {str(path): digest(path)}, []
    for index, face in enumerate(faces):
        face_path = Path(face['path'])
        face_path = face_path.resolve() if face_path.is_absolute() else (path.parent/face_path).resolve()
        if face_path.suffix.lower() != '.exr' or not face_path.is_file() or digest(face_path) != face.get('sha256'):
            raise ValueError('A retained HDR face changed or is missing: '+str(face_path))
        if face_path.stat().st_size > 64*1024*1024:
            raise ValueError('Unexpectedly large retained HDR face')
        rotation = _rotation(face.get('camera_rotation_rows'), FACE_DIRECTIONS[index])
        dependencies[str(face_path)] = face['sha256']
        normalized.append(dict(face, path=str(face_path), camera_rotation_rows=rotation))
    if len({face['path'].casefold() for face in normalized}) != 6:
        raise ValueError('The six retained faces must be distinct files')
    if require_source:
        scene = Path(source['blend'])
        scene = scene.resolve() if scene.is_absolute() else (path.parent/scene).resolve()
        if not scene.is_file() or digest(scene) != source.get('sha256'):
            raise ValueError('Saved Blender scene changed after the six-face bake')
        dependencies[str(scene)] = source['sha256']
    return {'probe': value, 'faces': normalized, 'dependencies': dependencies}


def inspect_cube(path):
    path = Path(path)
    if path.stat().st_size > 1024*1024:
        raise ValueError('Unexpected native EnvMap size')
    raw = path.read_bytes()
    if len(raw) < 148 or raw[:4] != b'DDS ' or raw[84:88] != b'DX10':
        raise ValueError('Expected a complete DX10 DDS cubemap')
    if struct.unpack_from('<I', raw, 4)[0] != 124 or struct.unpack_from('<I', raw, 76)[0] != 32:
        raise ValueError('Malformed DDS header')
    height, width = struct.unpack_from('<II', raw, 12)
    depth, mips = struct.unpack_from('<II', raw, 24)
    caps2, = struct.unpack_from('<I', raw, 112)
    dxgi, dimension, misc, array, alpha = struct.unpack_from('<5I', raw, 128)
    if (width, height, depth, mips, caps2, dxgi, dimension, misc, array) != (SIZE, SIZE, 0, MIPS, 0xFE00, DXGI, 3, 4, 1) or alpha not in (0, 3):
        raise ValueError('Expected one 128x128 BGRA8 cube, all six faces and eight complete mips')
    offset, levels = 148, []
    for face in range(6):
        for mip in range(MIPS):
            size = max(1, SIZE >> mip)
            count = size*size*4
            if offset+count > len(raw):
                raise ValueError('Truncated cube mip payload')
            if any(value != 255 for value in raw[offset+3:offset+count:4]):
                raise ValueError('Authored environment cube must have opaque alpha')
            levels.append({'face': face, 'mip': mip, 'size': size, 'offset': offset, 'bytes': count})
            offset += count
    if offset != len(raw):
        raise ValueError('Cube has trailing data or the wrong face/mip order')
    return {'contract': CONTRACT, 'width': SIZE, 'height': SIZE, 'faces': FACE_NAMES, 'mips': MIPS,
            'dxgi': DXGI, 'format': 'B8G8R8A8_UNORM', 'runtime_view': 'sRGB requested by native material EnvMap loader',
            'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(), 'levels': levels}


def write_cube(path, levels):
    """Write six face-major lists of BGRA8 mips; no resize/reorder/quantization here."""
    if len(levels) != 6 or any(len(face) != MIPS for face in levels):
        raise ValueError('Supply six complete face-major mip chains')
    raw = bytearray(148)
    raw[:4] = b'DDS '
    struct.pack_into('<7I', raw, 4, 124, 0x2100F, SIZE, SIZE, SIZE*4, 0, MIPS)
    struct.pack_into('<II4s', raw, 76, 32, 4, b'DX10')
    struct.pack_into('<II', raw, 108, 0x401008, 0xFE00)
    struct.pack_into('<5I', raw, 128, DXGI, 3, 4, 1, 0)
    for face in levels:
        for mip, data in enumerate(face):
            size = max(1, SIZE >> mip)
            if not isinstance(data, bytes) or len(data) != size*size*4:
                raise ValueError('Cube mip byte count does not match its dimensions')
            raw.extend(data)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return inspect_cube(path)
