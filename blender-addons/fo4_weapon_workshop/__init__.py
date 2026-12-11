bl_info = {"name":"Fallout Weapon Workshop","author":"UPT","version":(1,4,0),
           "blender":(5,2,0),"location":"3D View > Sidebar > Fallout Weapons","category":"Import-Export"}
import bpy
from bpy.props import StringProperty, EnumProperty, FloatProperty, IntProperty, BoolProperty, PointerProperty
from . import example, publish, gun_ui


class WeaponSettings(bpy.types.PropertyGroup):
    asset_id: StringProperty(name='Asset ID',default='ParallaxOrrery')
    title: StringProperty(name='Inventory name',default='Parallax Orrery')
    art: PointerProperty(name='Artwork',type=bpy.types.Collection)
    alternate: PointerProperty(name='Second emitter artwork',type=bpy.types.Collection)
    first_name: StringProperty(name='Default emitter',default='Ruby Prism')
    second_name: StringProperty(name='Second emitter',default='Azure Halo')
    first_beam: EnumProperty(name='Default beam',items=publish.BEAMS,default='RED')
    second_beam: EnumProperty(name='Second beam',items=publish.BEAMS,default='BLUE')
    receivers: BoolProperty(name='Interchangeable receivers',default=False)
    semi_rpm: IntProperty(name='Semi-auto RPM',description='Target maximum cadence with repeated clicks, in rounds per minute',default=180,min=60,max=300)
    auto_rpm: IntProperty(name='Full-auto RPM',description='Target cadence while holding fire, in rounds per minute',default=480,min=120,max=720)
    profile: EnumProperty(name='Animation and grip',items=[
        ('ONE_HAND','One-handed cane','Walking cane grip and drop collision'),
        ('TWO_HAND','Two-handed bat','Baseball bat grip and drop collision'),
        ('LASER_RIFLE','Fusion-cell rifle','Custom emitter on a full-stock laser rifle with native reload')])
    damage: IntProperty(name='Base damage',default=18,min=0,max=65535)
    weight: FloatProperty(name='Inventory weight',default=2.5,min=0,max=999)
    value: IntProperty(name='Caps value',default=135,min=0,max=999999)
    game: StringProperty(name='Game folder',subtype='DIR_PATH',default=str(publish.GAME))
    output: StringProperty(name='Staging Data folder',subtype='DIR_PATH')
    enable: BoolProperty(name='Enable plugin on game export',default=True)


class NewExample(bpy.types.Operator):
    bl_idname='fo4weapon.new_example'
    bl_label='New Orrery example scene'
    def execute(self,context):
        example.create(context)
        return {'FINISHED'}


class ExportWeapon(bpy.types.Operator):
    bl_idname='fo4weapon.export'
    bl_label='Export weapon to Fallout 4'
    def execute(self,context):
        try:
            result=publish.publish(context)
        except Exception as exc:
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}
        print('Weapon Workshop:',result)
        self.report({'INFO'},'Exported '+result['plugin'])
        return {'FINISHED'}


class NewRifle(bpy.types.Operator):
    bl_idname='fo4weapon.new_rifle'
    bl_label='New ExpRifle01 rifle scene'
    def execute(self,context):
        from . import rifle
        rifle.create(context)
        return {'FINISHED'}


class WeaponPanel(bpy.types.Panel):
    bl_label='Fallout Weapon Workshop'
    bl_idname='VIEW3D_PT_fo4_weapon_workshop'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category='Fallout Weapons'
    def draw(self,context):
        ui=self.layout
        cfg=context.scene.fo4_weapon
        ui.operator('fo4weapon.new_example')
        ui.operator('fo4weapon.new_rifle')
        for field in ('art','asset_id','title','profile','damage','weight','value'):
            ui.prop(cfg,field)
        if cfg.profile=='LASER_RIFLE':
            ui.prop(cfg,'receivers')
            if cfg.receivers:
                ui.prop(cfg,'semi_rpm',slider=True)
                ui.prop(cfg,'auto_rpm',slider=True)
            ui.prop(cfg,'alternate')
            if cfg.alternate:
                for field in ('first_name','first_beam','second_name','second_beam'):
                    ui.prop(cfg,field)
        ob=context.active_object
        if ob and ob.type=='MESH' and ob.active_material:
            ui.prop(ob.active_material,'fo4_weapon_bgsm',text='Active material BGSM')
        for field in ('game','output','enable'):ui.prop(cfg,field)
        ui.operator('fo4weapon.export')


classes=(WeaponSettings,NewExample,NewRifle,ExportWeapon,WeaponPanel)
def register():
    for cls in classes:bpy.utils.register_class(cls)
    bpy.types.Scene.fo4_weapon=PointerProperty(type=WeaponSettings)
    bpy.types.Material.fo4_weapon_bgsm=StringProperty(name='Fallout BGSM',description='Path relative to Data/Materials')
    gun_ui.register()
def unregister():
    gun_ui.unregister()
    del bpy.types.Material.fo4_weapon_bgsm
    del bpy.types.Scene.fo4_weapon
    for cls in reversed(classes):bpy.utils.unregister_class(cls)
