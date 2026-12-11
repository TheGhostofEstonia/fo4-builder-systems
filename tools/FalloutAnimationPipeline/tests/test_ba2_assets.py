"""Bounded standard and CE archive reads through the actual pinned decoder."""
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib
import ba2_assets as B


def archive(path, content, payload=None, expected=None):
    name = b'meshes/test.nif'
    packed = payload is not None
    data = payload if packed else content
    row = struct.pack('<I4sIIQIII', 0, b'nif\0', 0, 0, 60,
                      len(data) if packed else 0, len(content) if expected is None else expected, 0)
    path.write_bytes(struct.pack('<4sI4sIQ', b'BTDX', 1, b'GNRL', 1, 60 + len(data)) +
                     row + data + struct.pack('<H', len(name)) + name)


class ArchiveReads(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)/'fixture.ba2'

    def tearDown(self):
        self.temp.cleanup()

    def test_raw_zlib_and_cache_are_consistent(self):
        raw = b'Gamebryo unit fixture\n' * 20
        archive(self.path, raw)
        self.assertEqual(B.read_asset(self.path, r'MESHES\TEST.NIF'), raw)
        exposed = B.index(self.path)
        exposed['meshes/test.nif']['size'] = 1
        self.assertEqual(B.read_asset(self.path, 'meshes/test.nif'), raw)
        archive(self.path, raw + b'new', zlib.compress(raw + b'new'))
        self.assertEqual(B.read_asset(self.path, 'meshes/test.nif'), raw + b'new')

    def test_cel4_uses_actual_owned_rust_decoder(self):
        self.assertTrue(B.CE_TOOL.is_file())
        raw = b'Gamebryo CEL4 raw-block fixture\n' * 30
        body = struct.pack('<I', 0x80000000 | len(raw)) + raw
        payload = b'CEL4' + bytes((0, 3, 0, 0)) + struct.pack('<II', len(body), len(raw)) + body
        archive(self.path, raw, payload)
        self.assertEqual(B.read_asset(self.path, 'meshes/test.nif'), raw)
        with patch.object(B, 'CE_SHA256', '0' * 64):
            with self.assertRaisesRegex(ValueError, 'missing or changed'):
                B.read_asset(self.path, 'meshes/test.nif')

    def test_corrupt_or_overlong_streams_are_refused(self):
        for payload, size in ((b'bad zlib', 2), (zlib.compress(b'large' * 100), 1),
                              (zlib.compress(b'correct') + b'extra', 7)):
            archive(self.path, b'x', payload, expected=size)
            with self.assertRaises(ValueError):
                B.read_asset(self.path, 'meshes/test.nif')
        self.path.write_bytes(b'BTDX')
        with self.assertRaises(ValueError):
            B.index(self.path)

    def test_empty_archive_and_invalid_name_bounds(self):
        self.path.write_bytes(struct.pack('<4sI4sIQ', b'BTDX', 1, b'GNRL', 0, 0))
        self.assertEqual(B.index(self.path), {})
        archive(self.path, b'data')
        raw = bytearray(self.path.read_bytes())
        struct.pack_into('<Q', raw, 16, len(raw) + 10)
        self.path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, 'bounds'):
            B.index(self.path)


if __name__ == '__main__':
    unittest.main()
