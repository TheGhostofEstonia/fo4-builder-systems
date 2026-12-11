"""Build the Slag Caster example scene: a ballistic rifle that throws molten slag.

Dimensions are written in game units (Combat Rifle weapon space) and converted
to scene metres, so the parts meet the base-game connect points and hand positions.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

UNITS = 69.99125   # game units per metre, as used by the workshop mesh writer
METAL = 'Weapons\\CombatShotgun\\CombatShotgunReciever.BGSM'
DARK = 'Weapons\\CombatShotgun\\CombatShotgun.BGSM'
WOOD = 'Weapons\\HuntingRifle\\HuntingRifle.BGSM'
MAG = 'Weapons\\HuntingRifle\\308andMags2.BGSM'
BARREL_AXIS = (0.095, 2.783)   # x, z of the Combat Rifle barrel connect point


def material(name, bgsm):
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.fo4_weapon_bgsm = bgsm
    return mat


def finish(bm, name, mat, coll):
    """Mesh object from bmesh, box-projected UVs (4 tiles per metre), one material."""
    bmesh.ops.scale(bm, vec=(1 / UNITS,) * 3, verts=bm.verts)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv = bm.loops.layers.uv.new('UVMap')
    for f in bm.faces:
        axis = max(range(3), key=lambda i: abs(f.normal[i]))
        a, b = [i for i in range(3) if i != axis]
        for loop in f.loops:
            loop[uv].uv = (loop.vert.co[a] * 4, loop.vert.co[b] * 4)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    return ob


def box(name, lo, hi, mat, coll):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    bmesh.ops.scale(bm, vec=[h - l for l, h in zip(lo, hi)], verts=bm.verts)
    bmesh.ops.translate(bm, vec=[(l + h) / 2 for l, h in zip(lo, hi)], verts=bm.verts)
    return finish(bm, name, mat, coll)


def hull(name, corners, mat, coll):
    """Six-sided solid from 8 corners: bottom 4 then top 4, counter-clockwise."""
    bm = bmesh.new()
    v = [bm.verts.new(c) for c in corners]
    for idx in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        bm.faces.new([v[i] for i in idx])
    bm.normal_update()
    return finish(bm, name, mat, coll)


def tube(name, start, end, r1, r2, mat, coll, axis='Y', center=(0, 0), sides=16):
    """Cylinder or cone between two coordinates along an axis."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=sides, radius1=r1, radius2=r2, depth=end - start)
    rot = {'Y': Matrix.Rotation(-math.pi / 2, 4, 'X'), 'Z': Matrix.Identity(4), 'X': Matrix.Rotation(math.pi / 2, 4, 'Y')}[axis]
    bmesh.ops.transform(bm, matrix=rot, verts=bm.verts)
    mid = (start + end) / 2
    offset = {'Y': (center[0], mid, center[1]), 'Z': (center[0], center[1], mid), 'X': (mid, center[0], center[1])}[axis]
    bmesh.ops.translate(bm, vec=offset, verts=bm.verts)
    return finish(bm, name, mat, coll)


def barrel(coll, length, metal, dark):
    end = 23.25 + length
    tube('BarrelTube', 23.0, end, 1.0, 1.0, metal, coll, center=BARREL_AXIS)
    fins = int((length - 8) / 2.5)
    for i in range(fins):   # cooling fins along the hot section
        y = 26 + i * 2.5
        tube(f'Fin{i:02}', y, y + 0.6, 1.8, 1.8, dark, coll, center=BARREL_AXIS)
    tube('Muzzle', end - 2.5, end + 0.5, 1.3, 1.7, dark, coll, center=BARREL_AXIS)


def create(context):
    scene = bpy.data.scenes.new('Slag Caster')
    context.window.scene = scene
    metal, dark, wood, mag = (material('SlagMetal', METAL), material('SlagDark', DARK),
                              material('SlagWood', WOOD), material('SlagMag', MAG))
    root = bpy.data.collections.new('Slag Caster parts')
    scene.collection.children.link(root)
    colls = {}
    for name in ('Receiver', 'Bolt', 'Barrel', 'BarrelLong', 'Stock', 'Hopper', 'Drum', 'Sights'):
        colls[name] = bpy.data.collections.new(name)
        root.children.link(colls[name])

    c = colls['Receiver']
    box('Body', (-1.5, -2.0, -1.2), (1.5, 23.3, 4.0), metal, c)
    # Side-mounted crucible keeps the sight line along the top clear.
    tube('Crucible', 4.0, 16.0, 1.9, 1.9, dark, c, center=(-2.9, 1.6))
    tube('CrucibleCap', 16.0, 17.4, 1.9, 1.0, metal, c, center=(-2.9, 1.6))
    box('TriggerGuard', (-0.4, 0.5, -3.3), (0.4, 7.0, -2.7), dark, c)
    box('Handguard', (-1.7, 18.0, -1.6), (1.7, 23.3, 1.6), dark, c)

    box('ChargingHandle', (-3.6, 17.6, 2.2), (-1.5, 20.2, 3.2), dark, colls['Bolt'])

    barrel(colls['Barrel'], 22.0, metal, dark)
    barrel(colls['BarrelLong'], 34.0, metal, dark)

    c = colls['Stock']
    hull('Grip', [(-1.2, -3.0, -8.5), (1.2, -3.0, -8.5), (1.2, 0.5, -8.5), (-1.2, 0.5, -8.5),
                  (-1.2, -0.5, -1.2), (1.2, -0.5, -1.2), (1.2, 3.5, -1.2), (-1.2, 3.5, -1.2)], wood, c)
    hull('Stock', [(-1.3, -24.0, -5.5), (1.3, -24.0, -5.5), (1.3, -2.0, -1.2), (-1.3, -2.0, -1.2),
                   (-1.3, -24.0, 2.5), (1.3, -24.0, 2.5), (1.3, -2.0, 3.6), (-1.3, -2.0, 3.6)], wood, c)
    box('ButtPad', (-1.5, -25.2, -6.0), (1.5, -24.0, 3.0), dark, c)

    c = colls['Hopper']
    box('HopperBody', (-1.1, 14.0, -7.0), (1.1, 19.5, 0.3), mag, c)
    tube('HopperCanister', -9.0, -6.5, 1.7, 1.7, dark, c, axis='Z', center=(0.0, 16.75))

    c = colls['Drum']
    box('DrumNeck', (-1.1, 14.5, -3.0), (1.1, 19.0, 0.3), mag, c)
    tube('DrumBody', -1.8, 1.8, 4.2, 4.2, dark, c, axis='X', center=(16.75, -6.0), sides=24)

    c = colls['Sights']
    box('RearSightL', (-0.8, 9.5, 4.0), (-0.25, 11.5, 6.6), dark, c)
    box('RearSightR', (0.25, 9.5, 4.0), (0.8, 11.5, 6.6), dark, c)
    box('FrontPost', (-0.15, 21.5, 4.0), (0.15, 22.3, 6.6), dark, c)   # same height as the rear sight

    # Variants are hidden in the viewport; the exporter still reads them.
    view = context.view_layer.layer_collection.children[root.name]
    for name in ('BarrelLong', 'Drum'):
        view.children[name].hide_viewport = True

    cfg = scene.fo4_gun
    cfg.parts.clear()
    options = [
        ('RECEIVER', 'Foundry Receiver', 'Receiver', dict()),
        ('BARREL', 'Crucible Barrel', 'Barrel', dict()),
        ('BARREL', 'Slag Lance Barrel', 'BarrelLong', dict(damage_pct=25, range_pct=40, weight_pct=10)),
        ('STOCK', 'Foundry Stock', 'Stock', dict()),
        ('MAGAZINE', 'Slag Hopper', 'Hopper', dict()),
        ('MAGAZINE', 'Drum Hopper', 'Drum', dict(capacity=24, weight_pct=15)),
        ('SIGHTS', 'Notch Sights', 'Sights', dict()),
    ]
    for slot, name, coll, stats in options:
        p = cfg.parts.add()
        p.slot, p.name, p.art = slot, name, colls[coll]
        if slot == 'RECEIVER':
            p.bolt = colls['Bolt']
        for k, v in stats.items():
            setattr(p, k, v)
    return scene
