"""Sidebar panel for the ballistic rifle profile: weapon, ammo, projectile and part options."""
import tempfile
from pathlib import Path

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty,
                       IntProperty, PointerProperty, StringProperty)

from . import gun, publish

SLOT_ITEMS = [(k, v[0], '') for k, v in gun.SLOTS.items()]


class GunPart(bpy.types.PropertyGroup):
    """One workbench option. The first option of each slot is fitted on a newly crafted weapon."""
    slot: EnumProperty(name='Slot', items=SLOT_ITEMS)
    name: StringProperty(name='Name', default='Standard')
    description: StringProperty(name='Description')
    art: PointerProperty(name='Artwork', type=bpy.types.Collection)
    bolt: PointerProperty(name='Moving bolt', type=bpy.types.Collection,
                          description='Receiver only: geometry that moves with the bolt animation')
    damage_pct: IntProperty(name='Damage %', default=0, min=-90, max=300)
    range_pct: IntProperty(name='Range %', default=0, min=-90, max=300)
    weight_pct: IntProperty(name='Weight %', default=0, min=-90, max=300)
    capacity: IntProperty(name='Magazine size', description='0 keeps the weapon value', default=0, min=0, max=500)
    rpm: IntProperty(name='Fire rate (RPM)', description='0 keeps the weapon value', default=0, min=0, max=900)


class GunSettings(bpy.types.PropertyGroup):
    asset_id: StringProperty(name='Asset ID', default='SlagCaster')
    title: StringProperty(name='Weapon name', default='Slag Caster')
    damage: IntProperty(name='Damage', default=32, min=0, max=65535)
    fire_damage: IntProperty(name='Fire damage', default=12, min=0, max=10000)
    rpm: IntProperty(name='Fire rate (RPM)', default=240, min=30, max=900)
    capacity: IntProperty(name='Magazine size', default=12, min=1, max=500)
    weight: FloatProperty(name='Weight', default=11.0, min=0, max=999)
    value: IntProperty(name='Caps value', default=180, min=0, max=999999)
    align_sights: BoolProperty(name='Align sights to aim line', default=True,
                               description='Move the Sights part so its highest point matches the Combat Rifle rear sight')
    ammo_name: StringProperty(name='Ammo name', default='Slag Charge')
    ammo_per_craft: IntProperty(name='Ammo per craft', default=20, min=1, max=500)
    speed: FloatProperty(name='Projectile speed', description='Game units per second (plasma bolts: 16000)',
                         default=9000, min=500, max=30000)
    gravity: FloatProperty(name='Projectile drop', description='0 flies straight; 1 is full gravity', default=0.15, min=0, max=2)
    glow_color: FloatVectorProperty(name='Glow colour', subtype='COLOR', size=3, min=0, max=1, default=(1.0, 0.45, 0.08))
    splash_damage: FloatProperty(name='Splash damage', default=8, min=0, max=1000)
    splash_scale: FloatProperty(name='Splash size', default=0.35, min=0.05, max=2)
    burning_pool: BoolProperty(name='Leave burning pool', default=True)
    parts: CollectionProperty(type=GunPart)
    active: IntProperty()
    game: StringProperty(name='Game folder', subtype='DIR_PATH', default=str(publish.GAME))
    output: StringProperty(name='Staging Data folder', subtype='DIR_PATH')
    enable: BoolProperty(name='Enable plugin on game export', default=True)


class GUN_UL_parts(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname):
        layout.label(text=f'{gun.SLOTS[item.slot][0]}: {item.name}', icon='CHECKMARK' if item.art else 'ERROR')


class AddPart(bpy.types.Operator):
    bl_idname = 'fo4gun.add_part'
    bl_label = 'Add part option'
    def execute(self, context):
        cfg = context.scene.fo4_gun
        cfg.parts.add()
        cfg.active = len(cfg.parts) - 1
        return {'FINISHED'}


class RemovePart(bpy.types.Operator):
    bl_idname = 'fo4gun.remove_part'
    bl_label = 'Remove part option'
    def execute(self, context):
        cfg = context.scene.fo4_gun
        if cfg.parts:
            cfg.parts.remove(cfg.active)
            cfg.active = max(0, cfg.active - 1)
        return {'FINISHED'}


class LoadReference(bpy.types.Operator):
    """Import the base-game Combat Rifle parts as a wireframe guide for hand and sight positions"""
    bl_idname = 'fo4gun.reference'
    bl_label = 'Load Combat Rifle guide'
    def execute(self, context):
        try:
            load_reference(context)
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


class NewSlagCaster(bpy.types.Operator):
    bl_idname = 'fo4gun.example'
    bl_label = 'New Slag Caster example scene'
    def execute(self, context):
        from . import slag_example
        slag_example.create(context)
        return {'FINISHED'}


class ExportGun(bpy.types.Operator):
    bl_idname = 'fo4gun.export'
    bl_label = 'Export gun to Fallout 4'
    def execute(self, context):
        try:
            result = gun.publish_gun(context)
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        print('Weapon Workshop gun:', result)
        self.report({'INFO'}, f"Exported {result['plugin']} (sights moved {result['sight_shift_mm']} mm)")
        return {'FINISHED'}


def load_reference(context):
    """Wireframe Combat Rifle parts at their connect points, in scene metres."""
    import io
    from mathutils import Matrix
    from fo4_effect_workshop import native
    from texture_workshop import nif_export, nif_collision
    cfg = context.scene.fo4_gun
    game = Path(bpy.path.abspath(cfg.game)).resolve()
    codec = native.dependencies(game)
    from ba2_assets import read_asset
    _, _, units = nif_collision.preflight(nif_export._library())
    meshes = game / 'Data/Fallout4 - Meshes.ba2'
    offsets = gun.attach_offsets(codec, read_asset(meshes, 'meshes/' + gun.SLOTS['RECEIVER'][2]))
    guide = bpy.data.collections.get('Combat Rifle guide') or bpy.data.collections.new('Combat Rifle guide')
    if guide.name not in context.scene.collection.children:
        context.scene.collection.children.link(guide)
    with tempfile.TemporaryDirectory() as tmp:
        for slot, (_, _, nif, _) in gun.SLOTS.items():
            path = Path(tmp) / Path(nif).name
            path.write_bytes(read_asset(meshes, 'meshes/' + nif))
            before = set(bpy.data.objects)
            bpy.ops.import_scene.pynifly(filepath=str(path), import_collisions=False, import_animations=False)
            # The receiver NIF is already in weapon space; attached parts start at their connect point.
            shift = [0, 0, 0] if slot == 'RECEIVER' else offsets[slot]
            move = Matrix.Scale(1 / units, 4) @ Matrix.Translation(shift)
            for ob in set(bpy.data.objects) - before:
                for c in list(ob.users_collection):
                    c.objects.unlink(ob)
                guide.objects.link(ob)
                if ob.parent is None:
                    ob.matrix_world = move @ ob.matrix_world
                ob.display_type = 'WIRE'
                ob.hide_select = True
    guide.hide_render = True


class GunPanel(bpy.types.Panel):
    bl_label = 'Ballistic gun (weapon, ammo, mods)'
    bl_idname = 'VIEW3D_PT_fo4_gun'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Fallout Weapons'

    def draw(self, context):
        ui = self.layout
        cfg = context.scene.fo4_gun
        row = ui.row()
        row.operator('fo4gun.example')
        row.operator('fo4gun.reference')
        box = ui.box(); box.label(text='Weapon')
        for f in ('asset_id', 'title', 'damage', 'fire_damage', 'rpm', 'capacity', 'weight', 'value', 'align_sights'):
            box.prop(cfg, f)
        box = ui.box(); box.label(text='Ammo and projectile')
        for f in ('ammo_name', 'ammo_per_craft', 'speed', 'gravity', 'glow_color', 'splash_damage', 'splash_scale', 'burning_pool'):
            box.prop(cfg, f)
        box = ui.box(); box.label(text='Parts (first option per slot is fitted when crafted)')
        row = box.row()
        row.template_list('GUN_UL_parts', '', cfg, 'parts', cfg, 'active', rows=5)
        col = row.column(align=True)
        col.operator('fo4gun.add_part', text='', icon='ADD')
        col.operator('fo4gun.remove_part', text='', icon='REMOVE')
        if cfg.parts and cfg.active < len(cfg.parts):
            part = cfg.parts[cfg.active]
            for f in ('slot', 'name', 'description', 'art'):
                box.prop(part, f)
            if part.slot == 'RECEIVER':
                box.prop(part, 'bolt')
            for f in ('damage_pct', 'range_pct', 'weight_pct', 'capacity', 'rpm'):
                box.prop(part, f)
        ob = context.active_object
        if ob and ob.type == 'MESH' and ob.active_material:
            ui.prop(ob.active_material, 'fo4_weapon_bgsm', text='Active material BGSM')
        for f in ('game', 'output', 'enable'):
            ui.prop(cfg, f)
        ui.operator('fo4gun.export')


classes = (GunPart, GunSettings, GUN_UL_parts, AddPart, RemovePart, LoadReference, NewSlagCaster, ExportGun, GunPanel)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.fo4_gun = PointerProperty(type=GunSettings)


def unregister():
    del bpy.types.Scene.fo4_gun
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
