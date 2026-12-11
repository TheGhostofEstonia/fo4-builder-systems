"""Regression checks of actual baked assets and reversible publishing."""
import json
import os
import struct
import tempfile
import unittest
from pathlib import Path

import manage
from installation import rollback, digest

ROOT = Path(__file__).resolve().parent
VERIFIED = json.loads((ROOT / 'verification.json').read_text())
MANIFEST = Path(os.environ.get('CKMP_TEST_MANIFEST', VERIFIED['manifest']))


class DeliveryTests(unittest.TestCase):
    def test_dds_formats_and_mipmaps(self):
        manifest = json.loads(MANIFEST.read_text())
        for path in manifest['textures']:
            raw = (MANIFEST.parent / 'Data' / path).read_bytes()
            self.assertEqual(raw[:4], b'DDS ')
            height, width = struct.unpack_from('<II', raw, 12)
            self.assertEqual((width, height), (manifest['resolution'], manifest['resolution']))
            self.assertEqual(struct.unpack_from('<I', raw, 28)[0], manifest['resolution'].bit_length())
            if path.endswith('_d.dds'):
                self.assertEqual(raw[84:88], b'DX10')
                self.assertEqual(struct.unpack_from('<I', raw, 128)[0], 99)  # BC7 sRGB
            else:
                if raw[84:88] == b'DX10':
                    self.assertEqual(struct.unpack_from('<I', raw, 128)[0], 83)  # BC5 UNORM
                else:
                    self.assertIn(raw[84:88], (b'ATI2', b'BC5U'))

    def test_publish_rollback_and_guard(self):
        old_game, old_root = manage.GAME, manage.ROOT
        try:
            with tempfile.TemporaryDirectory() as folder:
                manage.GAME = Path(folder) / 'game'
                manage.ROOT = Path(folder) / 'tool'
                manage.ROOT.mkdir()
                first = manage.publish(MANIFEST)
                paths = list((manage.GAME / 'Data').rglob('*'))
                self.assertEqual(len([p for p in paths if p.is_file()]), 6)
                plugin = manage.GAME / 'Data' / first['plugin']
                self.assertEqual(len(list(manage.records(plugin))), 2)
                # Rollback refuses to discard an edit made after publishing.
                original = plugin.read_bytes()
                plugin.write_bytes(original + b'edited')
                with self.assertRaises(ValueError):
                    rollback(first['receipt'])
                self.assertEqual(plugin.read_bytes(), original + b'edited')
                plugin.write_bytes(original)
                rollback(first['receipt'])
                self.assertFalse(any(p.is_file() for p in (manage.GAME / 'Data').rglob('*')))
                # An unrelated file under the target name is never replaced.
                plugin.write_bytes(b'unowned')
                with self.assertRaises(ValueError):
                    manage.publish(MANIFEST)
                self.assertEqual(plugin.read_bytes(), b'unowned')
        finally:
            manage.GAME, manage.ROOT = old_game, old_root


if __name__ == '__main__':
    unittest.main()
