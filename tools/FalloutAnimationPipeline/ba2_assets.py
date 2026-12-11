"""Read selected general-archive assets from an installed Fallout 4 BA2."""
from pathlib import Path, PurePosixPath
from functools import lru_cache
import hashlib
import subprocess
import struct
import tempfile
import zlib

MAX_ASSET = 1 << 30
CE_TOOL = Path(__file__).resolve().parent / 'tools/CEArchive/ce.exe'
CE_SHA256 = '18868dbc794c792112dbd999e69aed742d0a25986845257ae7dcaf8a1c95804e'


def _identity(archive):
    path = Path(archive).resolve()
    stat = path.stat()
    return str(path), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


@lru_cache(maxsize=4)
def _index_cached(identity):
    archive, size, _, _ = identity
    with Path(archive).open('rb') as stream:
        header = stream.read(24)
        if len(header) != 24:
            raise ValueError('Truncated Fallout archive header')
        magic, version, kind, count, names_offset = struct.unpack('<4sI4sIQ', header)
        if magic != b"BTDX" or kind != b"GNRL" or version not in (1, 7, 8):
            raise ValueError("Expected a Fallout general BA2 archive")
        if count > 2000000 or (count and 24 + count * 36 > names_offset) or names_offset > size:
            raise ValueError('Invalid archive record/name table bounds')
        records = [struct.unpack("<I4sIIQIII", stream.read(36)) for _ in range(count)]
        stream.seek(names_offset)
        result = {}
        for record in records:
            raw_length = stream.read(2)
            if len(raw_length) != 2:
                raise ValueError('Truncated archive name table')
            length = struct.unpack('<H', raw_length)[0]
            if not length or length > 32767:
                raise ValueError('Invalid archive name length')
            raw_name = stream.read(length)
            if len(raw_name) != length or b'\0' in raw_name:
                raise ValueError('Truncated or invalid archive name')
            name = raw_name.decode("utf-8").replace("\\", "/")
            stored = record[5] or record[6]
            if record[6] > MAX_ASSET or stored > MAX_ASSET or record[4] + stored > size:
                raise ValueError('Invalid archive asset bounds')
            if name.lower() in result:
                raise ValueError('Ambiguous duplicate archive asset')
            result[name.lower()] = {"name": name, "offset": record[4], "packed": record[5], "size": record[6]}
    if _identity(archive) != identity:
        raise ValueError('Archive changed while indexing')
    return result


def index(archive):
    # Keep the public mutable-dictionary contract; reads use the private cache
    # directly so extracting every donor asset does not repeatedly scan BA2s.
    return {name: dict(value) for name, value in _index_cached(_identity(archive)).items()}


def read_asset(archive, asset):
    identity = _identity(archive)
    record = _index_cached(identity)[str(asset).replace('\\', '/').lower()]
    with Path(archive).open('rb') as stream:
        stream.seek(record['offset'])
        raw = stream.read(record['packed'] or record['size'])
    if len(raw) != (record['packed'] or record['size']):
        raise ValueError('Truncated archive asset')
    if record['packed'] and raw.startswith(b'CEL4'):
        # Use the same existing Rust codec as CERemake. It owns CEL4 layouts,
        # LZ4 blocks and version checks; Python does not duplicate that format.
        if not CE_TOOL.is_file() or hashlib.sha256(CE_TOOL.read_bytes()).hexdigest() != CE_SHA256:
            raise ValueError('The pinned tools/CEArchive/ce.exe decoder is missing or changed')
        with tempfile.TemporaryDirectory(prefix='fap-ce-archive-') as folder:
            target = Path(folder) / 'asset.bin'
            result = subprocess.run([str(CE_TOOL), 'ba2', identity[0], record['name'], str(target)],
                                    capture_output=True, timeout=120,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if result.returncode or not target.is_file() or target.stat().st_size != record['size']:
                raise ValueError('CE archive decoding failed: ' + result.stderr.decode('utf-8', 'replace')[:2000])
            raw = target.read_bytes()
    elif record['packed']:
        decoder = zlib.decompressobj()
        try:
            raw = decoder.decompress(raw, record['size'] + 1)
        except zlib.error as error:
            raise ValueError('Invalid zlib archive asset') from error
        if not decoder.eof or decoder.unconsumed_tail or decoder.unused_data:
            raise ValueError('Compressed archive stream exceeds its bounds or is truncated')
    if len(raw) != record['size']:
        raise ValueError('Decompressed archive size mismatch')
    if _identity(archive) != identity:
        raise ValueError('Archive changed while extracting')
    return raw


def extract(archive, asset, destination):
    raw = read_asset(archive, asset)
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return path
