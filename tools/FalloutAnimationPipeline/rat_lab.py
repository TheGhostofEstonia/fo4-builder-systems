"""Stage the isolated, navmeshed FAPRatLab interior. Never install or activate it.

Uses the existing FO4 record/navmesh codecs and collision-equipped vanilla Vault
architecture. The native creature plugin remains a separate editable master.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import struct

from game_test.plugin_records import Record, group, packed, records, sub, zstr
from installation import digest, write
import navmesh

HERE = Path(__file__).resolve().parent
TAIL = b'\0\0\0\0\x83\0\0\0'
CELL = 0x02000800
ACTOR = 0x02000801
MARKER = 0x02000802
NAVM = 0x02000803
NPC = 0x01000801
CELL_NAME = 'FAPRatLab'
PLUGIN_NAME = 'FAPRatLab.esp'
CREATURE_NAME = 'FAPCreature_RatLab.esp'
FLOOR = 0x000491C5
WALL = 0x0004A5C1
LIGHT = 0x000517B0
ENEMY_FACTION = 0x00106C2F
PLAYER_FACTION = 0x0001C21C
SCRIPT = HERE / 'game_test' / 'FAPRatLabProbe.psc'


def _i32(value):
    return struct.pack('<I', value)


def _record(signature, fid, fields, flags=0):
    return Record(signature.encode('ascii'), fid, flags,
                  b''.join(sub(sig, value) for sig, value in fields), TAIL)


def _field(record, signature):
    values = [value for sig, value in record.subs() if sig == signature]
    if len(values) != 1:
        raise ValueError('Missing/ambiguous ' + signature.decode() + ' on ' + record.editor_id)
    return values[0]


def _probe_vmad():
    name = b'FAPRatLabProbe'
    # Reference VMAD v6/object format2, one script, no editable properties.
    return struct.pack('<HHHH', 6, 2, 1, len(name)) + name + b'\0\0\0'


def _creature(path):
    path = Path(path).resolve(strict=True)
    if path.name != CREATURE_NAME or path.stat().st_size > 64 * 1024 * 1024:
        raise ValueError('Use the staged regular ' + CREATURE_NAME)
    rows = list(records(path))
    if rows[0].signature != b'TES4' or rows[0].flags & (0x80 | 0x200 | 1):
        raise ValueError('Creature master must be a regular nonlocalized ESP')
    masters = [v.rstrip(b'\0').decode('utf-8') for s, v in rows[0].subs() if s == b'MAST']
    if masters != ['Fallout4.esm']:
        raise ValueError('Creature master must depend only on Fallout4.esm')
    matching = [r for r in rows if r.form_id == NPC and r.signature == b'NPC_']
    if len(matching) != 1:
        raise ValueError('Creature master has no unique rat Actor 01000801')
    npc = matching[0]
    ai = _field(npc, b'AIDT')
    if len(ai) != 24 or ai[0] != 2 or ai[1] != 4 or ai[5] != 0:
        raise ValueError('Rat AI must be very aggressive, foolhardy, and assist nobody')
    factions = [struct.unpack_from('<I', raw)[0] for sig, raw in npc.subs()
                if sig == b'SNAM' and len(raw) == 5]
    if ENEMY_FACTION not in factions:
        raise ValueError('Rat must belong to vanilla PlayerEnemyFaction')
    race_id, = struct.unpack('<I', _field(npc, b'RNAM'))
    race = next((r for r in rows if r.signature == b'RACE' and r.form_id == race_id), None)
    if race is None or not any(sig == b'ATKE' and value.startswith(b'meleeStart') for sig, value in race.subs()):
        raise ValueError('Rat needs an independent Race with native melee attack data')
    return dict(plugin=str(path), sha256=digest(path), npc=NPC, race=race_id,
                native_attack_events=[v.rstrip(b'\0').decode('utf-8') for s, v in race.subs() if s == b'ATKE'])


def _templates(game):
    wanted = {0x1F7A9, FLOOR, WALL, LIGHT, 0x32, navmesh.NAVI_ID, ENEMY_FACTION}
    found = {r.form_id: r for r in records(game / 'Data' / 'Fallout4.esm',
             {b'CELL', b'STAT', b'LIGH', b'NAVI', b'FACT'}) if r.form_id in wanted}
    if set(found) != wanted:
        raise ValueError('Installed Fallout4.esm lacks required lab templates')
    kinds = {0x1F7A9:b'CELL', FLOOR:b'STAT', WALL:b'STAT', LIGHT:b'LIGH', 0x32:b'STAT',
             navmesh.NAVI_ID:b'NAVI', ENEMY_FACTION:b'FACT'}
    if any(found[fid].signature != signature for fid, signature in kinds.items()):
        raise ValueError('Installed lab template signatures disagree')
    relations = [struct.unpack('<Iii', value) for sig, value in found[ENEMY_FACTION].subs()
                 if sig == b'XNAM' and len(value) == 12]
    if (PLAYER_FACTION, 0, 1) not in relations:
        raise ValueError('PlayerEnemyFaction no longer has its verified enemy relation')
    return found


def _room(cell_source):
    # QASmoke's lighting/image-space only; never its precombined reference list.
    keep = {b'DATA', b'XCLL', b'LTMP', b'XCIM'}
    fields = [('EDID', zstr(CELL_NAME)), ('FULL', zstr('Giant Rat Laboratory'))]
    fields.extend((sig, value) for sig, value in cell_source.subs() if sig in keep)
    if dict(fields).get(b'DATA') != b'\x01\0':
        raise ValueError('Room template must be a normal interior')
    return _record('CELL', CELL, fields)


def _placements():
    placed = []
    fid = 0x02000810

    def place(base, xyz, rotation=(0, 0, 0), tag=''):
        nonlocal fid
        record = _record('REFR', fid, [('EDID', zstr('FAPRatLab' + tag + f'{fid & 0xffffff:X}')),
            ('NAME', _i32(base)), ('DATA', struct.pack('<6f', *xyz, *rotation))])
        placed.append(record)
        fid += 1

    # 3072 x3072 game-unit open arena. All floor top surfaces are exactly Z=0.
    for x in (-1280, -768, -256, 256, 768, 1280):
        for y in (-1280, -768, -256, 256, 768, 1280):
            place(FLOOR, (x, y, 0), tag='Floor')
            place(FLOOR, (x, y, 224), (math.pi, 0, 0), tag='Ceiling')
    for v in range(-1408, 1409, 256):
        # Native wall mesh occupies local Y96..104 and X-128..128.
        place(WALL, (v, 1436, 0), tag='NorthWall')
        place(WALL, (v, -1436, 0), (0, 0, math.pi), 'SouthWall')
        place(WALL, (1436, v, 0), (0, 0, -math.pi / 2), 'EastWall')
        place(WALL, (-1436, v, 0), (0, 0, math.pi / 2), 'WestWall')
    for x in (-1152, -768, -384, 0, 384, 768, 1152):
        for y in (-1152, -768, -384, 0, 384, 768, 1152):
            place(LIGHT, (x, y, 175), tag='Light')
    return placed, fid & 0xffffff


def verify(plugin):
    """Reparse serialized records and navmesh; no engine/pathfinding claims."""
    rows = list(records(plugin))
    if len({r.form_id for r in rows}) != len(rows):
        raise ValueError('Duplicate serialized lab FormIDs')
    by_id = {r.form_id:r for r in rows}
    header = by_id[0]
    masters = [v.rstrip(b'\0').decode() for s, v in header.subs() if s == b'MAST']
    if masters != ['Fallout4.esm', CREATURE_NAME]:
        raise ValueError('Unexpected lab masters')
    count, = struct.unpack_from('<I', _field(header, b'HEDR'), 4)
    if count != len(rows) - 1:
        raise ValueError('Serialized lab record count differs')
    if any(r.form_id >> 24 != 2 for r in rows[1:] if r.form_id != navmesh.NAVI_ID):
        raise ValueError('Lab unexpectedly overrides a source form')
    cell, actor, marker = by_id[CELL], by_id[ACTOR], by_id[MARKER]
    if cell.editor_id != CELL_NAME or _field(cell, b'DATA') != b'\x01\0':
        raise ValueError('Lab interior identity differs')
    if any(s in {b'XPRI', b'VISI'} for s, v in cell.subs()):
        raise ValueError('Lab contains stale precombined/visibility data')
    label = _i32(CELL).hex()
    if cell.groups != ((b'CELL'.hex(), 0), (_i32(8).hex(), 2), (_i32(4).hex(), 3)):
        raise ValueError('Lab CELL block/subblock differs')
    for record, base, signature in ((actor, NPC, b'ACHR'), (marker, 0x32, b'REFR')):
        if record.signature != signature or record.flags != 0x400 or _field(record, b'NAME') != _i32(base):
            raise ValueError('Actor/COC marker reference is invalid')
        if (label, 6) not in record.groups or record.groups[-1] != (label, 8):
            raise ValueError('Persistent lab reference is outside its CELL children')
    if _field(actor, b'VMAD') != _probe_vmad():
        raise ValueError('The passive reference probe attachment differs')
    nav = by_id[NAVM]
    if nav.signature != b'NAVM' or nav.groups[-1] != (label, 9):
        raise ValueError('Navmesh is outside the CELL temporary group')
    mesh = navmesh.decode_nvnm(_field(nav, b'NVNM'))
    summary = navmesh.validate(mesh)
    if mesh['parent'] != CELL or mesh['world'] or mesh['edge_links'] or mesh['door_links']:
        raise ValueError('Lab navmesh parent/external links differ')
    if {v[2] for v in mesh['vertices']} != {1.0}:
        raise ValueError('Lab navmesh is not on the actual floor')
    reached, pending = {0}, [0]
    while pending:
        for other in mesh['triangles'][pending.pop()]['neighbours']:
            if other >= 0 and other not in reached:
                reached.add(other)
                pending.append(other)
    if len(reached) != len(mesh['triangles']):
        raise ValueError('Lab navmesh has disconnected triangles')
    for ref in (actor, marker):
        x, y, z, *_ = struct.unpack('<6f', _field(ref, b'DATA'))
        if not -1400 < x < 1400 or not -1400 < y < 1400 or not 1 <= z <= 16:
            raise ValueError('Actor/COC marker is outside safe walkable space')
    infos = [navmesh.decode_nvmi(raw) for sig, raw in by_id[navmesh.NAVI_ID].subs()
             if sig == b'NVMI' and struct.unpack_from('<I', raw)[0] == NAVM]
    if len(infos) != 1 or infos[0]['parent'] != CELL:
        raise ValueError('NAVI has no unique entry for the lab mesh')
    info = infos[0]
    if info['island']['vertices'] != mesh['vertices'] or info['island']['triangles'] != [t['vertices'] for t in mesh['triangles']]:
        raise ValueError('NAVM/NAVI geometry differs')
    static = [r for r in rows if r.signature == b'REFR' and r.form_id != MARKER]
    if len(static) != 169:
        raise ValueError('Lab room placement count differs')
    bases = {base:0 for base in (FLOOR, WALL, LIGHT)}
    for record in static:
        base, = struct.unpack('<I', _field(record, b'NAME'))
        if base not in bases or record.groups[-1] != (label, 9):
            raise ValueError('Unexpected lab room base or child group')
        if not all(math.isfinite(v) for v in struct.unpack('<6f', _field(record, b'DATA'))):
            raise ValueError('Nonfinite room placement transform')
        bases[base] += 1
    if bases != {FLOOR:72, WALL:48, LIGHT:49}:
        raise ValueError('Serialized room components differ')
    return dict(records=count, placements=len(static), navmesh=summary, connected=True,
                native_actor_reference=True, ck_finalized=False, gameplay_verified=False)


def build(creature_plugin, output, game=None):
    """Build a fresh, isolated lab stage; no overwrite of previous CK edits."""
    from pipeline import game_directory
    from production_authoring import compile_script
    game = Path(game or game_directory()).resolve()
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError('Choose a new lab output directory; existing builds/CK edits are preserved')
    if output.is_relative_to((game / 'Data').resolve()):
        raise ValueError('Stage the lab outside live Data')
    creature = _creature(creature_plugin)
    source = Path(creature['plugin'])
    if source.is_relative_to(output):
        raise ValueError('Lab outputs must be separate from creature inputs')
    templates = _templates(game)
    master = game / 'Data' / 'Fallout4.esm'
    master_stamp = (master.stat().st_size, master.stat().st_mtime_ns)
    cell = _room(templates[0x1F7A9])
    actor = _record('ACHR', ACTOR, [('EDID', zstr('FAPRatLabRatRef')),
        ('VMAD', _probe_vmad()), ('NAME', _i32(NPC)),
        ('DATA', struct.pack('<6f', 0, 450, 4, 0, 0, math.pi))], 0x400)
    marker = _record('REFR', MARKER, [('EDID', zstr('FAPRatLabCOCMarker')),
        ('NAME', _i32(0x32)), ('DATA', struct.pack('<6f', 0, -450, 16, 0, 0, 0))], 0x400)
    placements, next_id = _placements()
    meshes = navmesh.ground_meshes([-1400, -1400, 1400, 1400], 1.0, CELL,
                                  step=256, clearance=200)
    if len(meshes) != 1:
        raise ValueError('Lab must have one connected navmesh')
    navms, navi = navmesh.records_for_meshes(meshes, [NAVM], templates[navmesh.NAVI_ID], TAIL)
    label = _i32(CELL)
    children = group(label, 6,
        group(label, 8, packed(actor) + packed(marker)) +
        group(label, 9, b''.join(map(packed, placements + navms))))
    cells = group(b'CELL', 0, group(_i32((CELL & 0xffffff) % 10), 2,
        group(_i32((CELL & 0xffffff) // 10 % 10), 3, packed(cell) + children)))
    body = cells + group(b'NAVI', 0, packed(navi))
    count = 5 + len(placements)
    fields = [('HEDR', struct.pack('<fII', 1, count, next_id)),
              ('CNAM', zstr('Fallout Animation Pipeline')),
              ('SNAM', zstr('Isolated custom skeleton/ragdoll rat test arena'))]
    for name in ('Fallout4.esm', CREATURE_NAME):
        fields += [('MAST', zstr(name)), ('DATA', bytes(8))]
    header = _record('TES4', 0, fields)
    output.mkdir(parents=True)
    data = output / 'Data'
    data.mkdir()
    script_dir = output / 'compiled'
    script_dir.mkdir()
    compiled = compile_script(SCRIPT, script_dir)
    write(data / 'Scripts' / compiled.name, compiled.read_bytes())
    write(data / 'Scripts' / 'Source' / 'User' / SCRIPT.name, SCRIPT.read_bytes())
    plugin = data / PLUGIN_NAME
    write(plugin, packed(header) + body)
    verification = verify(plugin)
    # The one new island is added without discarding or changing vanilla entries.
    vanilla_infos = [raw for sig, raw in templates[navmesh.NAVI_ID].subs() if sig == b'NVMI']
    actual_navi = next(r for r in records(plugin, {b'NAVI'}))
    actual_infos = [raw for sig, raw in actual_navi.subs() if sig == b'NVMI']
    if actual_infos[:-1] != vanilla_infos:
        raise ValueError('Vanilla NAVI entries changed')
    if digest(source) != creature['sha256'] or master_stamp != (master.stat().st_size, master.stat().st_mtime_ns):
        raise ValueError('Creature/master inputs changed during lab build')
    assets = [dict(path='Meshes/' + _field(templates[fid], b'MODL').rstrip(b'\0').decode(),
                   source='Fallout4.esm', base=f'{fid:08X}') for fid in (FLOOR, WALL, 0x32)]
    report = dict(plugin=str(plugin), sha256=digest(plugin), creature=creature,
        masters=['Fallout4.esm', CREATURE_NAME], coc='coc ' + CELL_NAME,
        cell=f'{CELL:08X}', actor=f'{ACTOR:08X}', navm=f'{NAVM:08X}',
        verification=verification, vanilla_navi_entries_preserved=len(vanilla_infos),
        room_assets=assets, probe=dict(script='FAPRatLabProbe', samples=120, interval_s=1,
        passive=True, source_sha256=digest(SCRIPT), pex_sha256=digest(data / 'Scripts' / compiled.name)),
        files=[dict(path=p.relative_to(data).as_posix(), sha256=digest(p)) for p in sorted(data.rglob('*')) if p.is_file()],
        activation_changed=False, installed=False, ck_finalized=False, gameplay_verified=False,
        warnings=['Authored NAVM/NAVI geometry is reparsed/connected; CK finalization and engine pathfinding are separate runtime checks.',
                  'No precombine/previs is fabricated for the small test room.',
                  'Passive Papyrus telemetry requires Papyrus logging enabled to produce a log.'])
    write(output / 'rat-lab.json', (json.dumps(report, indent=2) + '\n').encode())
    write(output / 'README.txt', ('Giant Rat Laboratory\n\nLoad ' + CREATURE_NAME + ' and ' + PLUGIN_NAME +
          '.\nConsole: coc FAPRatLab\nA native hostile rat stands 900 units ahead of the arrival marker.\n' +
          'Use a disposable test session; observe pursuit, bite, damage and corpse physics.\n' +
          'The probe only logs; it never controls movement, combat, damage or animations.\n' +
          'Papyrus log prefix: FAP_RATLAB (120 one-second samples per load).\n').encode())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    stage = commands.add_parser('build')
    stage.add_argument('creature_plugin', type=Path)
    stage.add_argument('output', type=Path)
    stage.add_argument('--game', type=Path)
    validate = commands.add_parser('verify')
    validate.add_argument('plugin', type=Path)
    args = parser.parse_args()
    result = build(args.creature_plugin, args.output, args.game) if args.command == 'build' else verify(args.plugin)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
