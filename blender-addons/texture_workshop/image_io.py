"""Decode DDS encodings Blender cannot read without altering source textures."""
import hashlib
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path
import bpy


def texconv_path():
    path = shutil.which('texconv') or r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\Elric\texconv.exe'
    if not Path(path).is_file():
        raise ValueError('DDS conversion needs texconv on PATH or in Fallout 4/Tools/Elric.')
    return path


def readable_path(path):
    path = Path(path).resolve()
    if path.suffix.lower() != '.dds':
        return path
    with path.open('rb') as stream:
        header = stream.read(148)
    if len(header) < 128 or header[:4] != b'DDS ':
        raise ValueError('Invalid DDS header: ' + str(path))
    if header[84:88] != b'DX10':
        return path
    if len(header) < 148:
        raise ValueError('Incomplete DDS header: ' + str(path))
    dxgi = struct.unpack_from('<I', header, 128)[0]
    # Blender rejects R8/RGBA16 DDS and silently reduces R16 DDS to 8 bits.
    if dxgi not in (11, 56, 61):
        return path
    texconv = texconv_path()
    stat = path.stat()
    key = hashlib.sha256(f'{path}:{stat.st_size}:{stat.st_mtime_ns}'.encode()).hexdigest()[:24]
    cache = Path(bpy.utils.user_resource('DATAFILES', path='texture_workshop/dds-cache', create=True)) / key
    cache.mkdir(parents=True, exist_ok=True)
    high_precision = dxgi in (11, 56)
    suffix = '.tif' if high_precision else '.dds'
    target = cache / (path.stem + suffix)
    if not target.is_file():
        with tempfile.TemporaryDirectory(prefix='decode-', dir=cache) as temporary:
            command = [texconv, '-nologo', '-f', 'R16G16B16A16_UNORM' if high_precision else 'B8G8R8A8_UNORM',
                       '-m', '1', '-ft', 'TIF' if high_precision else 'DDS', '-o', temporary, str(path)]
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=120,
                                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            except subprocess.TimeoutExpired as error:
                raise ValueError('DDS decoding timed out: ' + str(path)) from error
            if result.returncode:
                raise ValueError('Cannot decode DDS ' + str(path) + ': ' + (result.stderr + result.stdout).strip())
            files = [p for p in Path(temporary).iterdir() if p.suffix.lower() == suffix]
            if len(files) != 1 or not files[0].stat().st_size:
                raise ValueError('DDS decoder produced no usable image: ' + str(path))
            files[0].replace(target)
    return target
