"""Serialized arena/navmesh and input-protection proof; never touches live Data."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from game_test.plugin_records import Record, group, packed, records, sub, zstr
import navmesh
import rat_lab as lab


def record(sig, fid, fields=(), flags=0):
    return Record(sig.encode(), fid, flags, b''.join(sub(s, v) for s, v in fields))


def fixture(root):
    game = root / 'game'
    data = game / 'Data'
    data.mkdir(parents=True)
    templates = [
        record('CELL', 0x1F7A9, [('DATA', b'\x01\0')]),
        record('STAT', lab.FLOOR, [('MODL', zstr('floor.nif'))]),
        record('STAT', lab.WALL, [('MODL', zstr('wall.nif'))]),
        record('STAT', 0x32, [('MODL', zstr('marker.nif'))]),
        record('LIGH', lab.LIGHT),
        record('FACT', lab.ENEMY_FACTION, [('XNAM', struct.pack('<Iii', lab.PLAYER_FACTION, 0, 1))]),
        record('NAVI', navmesh.NAVI_ID, [('NVER', struct.pack('<I', 15)), ('NVPP', bytes(8))])]
    (data / 'Fallout4.esm').write_bytes(packed(record('TES4', 0)) +
        b''.join(group(r.signature, 0, packed(r)) for r in templates))
    source = root / lab.CREATURE_NAME
    ai = bytearray(24)
    ai[0], ai[1] = 2, 4
    npc = record('NPC_', lab.NPC, [('EDID', zstr('RatLabActor')), ('AIDT', bytes(ai)),
        ('SNAM', struct.pack('<Ib', lab.ENEMY_FACTION, 0)), ('RNAM', struct.pack('<I', 0x01000800))])
    race = record('RACE', 0x01000800, [('ATKE', zstr('meleeStart_1'))])
    source.write_bytes(packed(record('TES4', 0, [('MAST', zstr('Fallout4.esm')), ('DATA', bytes(8))])) +
        group(b'NPC_', 0, packed(npc)) + group(b'RACE', 0, packed(race)))
    return game, source


def fake_compile(source, output):
    target = output / 'FAPRatLabProbe.pex'
    target.write_bytes(bytes.fromhex('dec057fa'))
    return target


class LabTests(unittest.TestCase):
    def test_serialized_room_connected_navmesh_and_passive_probe(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            game, source = fixture(root)
            original = source.read_bytes()
            with patch('production_authoring.compile_script', fake_compile):
                result = lab.build(source, root / 'stage', game)
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse(result['installed'])
            self.assertFalse(result['activation_changed'])
            self.assertEqual(result['verification']['navmesh']['triangles'], 242)
            self.assertTrue(result['verification']['connected'])
            self.assertEqual(result['verification']['placements'], 169)
            self.assertEqual(result['coc'], 'coc FAPRatLab')
            self.assertEqual(lab.verify(result['plugin']), result['verification'])
            actor = next(r for r in records(result['plugin']) if r.form_id == lab.ACTOR)
            self.assertEqual(dict(actor.subs())[b'VMAD'], lab._probe_vmad())
            self.assertEqual(list((game / 'Data').iterdir()), [game / 'Data' / 'Fallout4.esm'])
            with self.assertRaises(FileExistsError):
                lab.build(source, root / 'stage', game)
            with self.assertRaisesRegex(ValueError, 'outside live Data'):
                lab.build(source, game / 'Data' / 'stage', game)

    def test_hostility_is_required_and_source_not_rewritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            game, source = fixture(root)
            raw = source.read_bytes()
            ai = bytes([2, 4]) + bytes(22)
            self.assertEqual(raw.count(ai), 1)
            raw = raw.replace(ai, bytes(24))
            source.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, 'very aggressive'):
                lab.build(source, root / 'stage', game)
            self.assertEqual(source.read_bytes(), raw)
            self.assertFalse((root / 'stage').exists())

    def test_readback_rejects_broken_navmesh_and_actor_link(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            game, source = fixture(root)
            with patch('production_authoring.compile_script', fake_compile):
                result = lab.build(source, root / 'stage', game)
            plugin = Path(result['plugin'])
            raw = plugin.read_bytes()
            key = sub('NAME', struct.pack('<I', lab.NPC))
            self.assertEqual(raw.count(key), 1)
            plugin.write_bytes(raw.replace(key, sub('NAME', struct.pack('<I', 0x01000802))))
            with self.assertRaisesRegex(ValueError, 'Actor/COC'):
                lab.verify(plugin)
            nav = next(r for r in records(plugin) if r.form_id == lab.NAVM)
            mesh = navmesh.decode_nvnm(dict(nav.subs())[b'NVNM'])
            mesh['parent'] = lab.CELL + 1
            original = dict(nav.subs())[b'NVNM']
            self.assertEqual(raw.count(original), 1)
            plugin.write_bytes(raw.replace(original, navmesh.encode_nvnm(mesh)))
            with self.assertRaisesRegex(ValueError, 'parent/external'):
                lab.verify(plugin)


if __name__ == '__main__':
    unittest.main()
