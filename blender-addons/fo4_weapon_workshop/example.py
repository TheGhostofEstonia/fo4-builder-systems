"""An editable, astronomical scepter. Geometry is authored in Blender metres."""
from math import pi, sin, cos
import bpy
from mathutils import Vector


def create(context):
    scene=bpy.data.scenes.new('Parallax Orrery')
    context.window.scene=scene
    scene.unit_settings.system='METRIC'
    art=bpy.data.collections.new('Orrery artwork')
    scene.collection.children.link(art)
    cfg=scene.fo4_weapon
    cfg.art=art
    def material(name, color, path):
        mat=bpy.data.materials.new(name)
        mat.diffuse_color=(*color,1)
        mat.fo4_weapon_bgsm=path
        return mat
    brass=material('Aged brass',(.62,.31,.095),r'Weapons\CryoGun\CryoGunBrass.bgsm')
    dark=material('Dark leather',(.045,.037,.035),r'Armor\Leather\TorsoBlack.bgsm')
    core=material('Star glass',(.12,.78,.9),r'Props\Components\Component_Crystal.bgsm')
    def part(name,mat):
        obj=context.active_object
        for collection in list(obj.users_collection):collection.objects.unlink(obj)
        art.objects.link(obj)
        obj.name=name
        obj.data.materials.append(mat)
        return obj
    def shaft(name,y1,y2,r1,r2,mat):
        bpy.ops.mesh.primitive_cone_add(vertices=24,radius1=r1,radius2=r2,depth=y2-y1,
            rotation=(-pi/2,0,0),location=(0,(y1+y2)/2,0))
        part(name,mat)
    def ring(name,center,radius,tube,normal):
        bpy.ops.mesh.primitive_torus_add(major_segments=64,minor_segments=10,
            major_radius=radius,minor_radius=tube,location=center)
        obj=part(name,brass)
        obj.rotation_euler=Vector(normal).to_track_quat('Z','Y').to_euler()
        for f in obj.data.polygons:f.use_smooth=True
    def gem(name,center,scale,mat):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2,radius=1,location=center)
        part(name,mat).scale=scale
    shaft('Grip',-.119,.18,.022,.021,dark)
    shaft('Spindle',.17,.54,.025,.013,brass)
    shaft('Dial socket',.47,.56,.035,.02,dark)
    for i,y in enumerate((-.12,-.096,-.07,-.044,-.018,.008,.034,.06,.086,.112,.138,.18,.23,.46,.50)):
        radius=.024 if y<.18 else .027
        ring('Graduation %02d'%i,(0,y,0),radius,.003,(0,1,0))
    gem('Counterweight',(0,-.139,0),(.03,.036,.03),brass)
    center=(0,.675,0)
    ring('Meridian',center,.136,.009,(.12,.18,1))
    ring('Inclined orbit',center,.111,.007,(.86,-.25,.42))
    ring('Equator',center,.092,.005,(.15,1,.28))
    gem('Parallax crystal',center,(.05,.081,.05),core)
    for i in range(8):
        angle=i*pi/4
        gem('Index bead %02d'%i,(.134*cos(angle),.675+.134*sin(angle),-.016*cos(angle)-.024*sin(angle)),
            (.012,.012,.012),core if i%2==0 else brass)
    context.view_layer.objects.active=art.objects.get('Parallax crystal')
    bpy.ops.object.select_all(action='DESELECT')
    if context.view_layer.objects.active:context.view_layer.objects.active.select_set(True)
    for area in context.screen.areas if context.screen else ():
        if area.type=='VIEW_3D':
            space=area.spaces.active
            space.region_3d.view_distance=1.45
            space.region_3d.view_location=(0,.34,0)
            space.region_3d.view_rotation=Vector((.4,-.23,-1)).to_track_quat('-Z','Y')
            space.shading.color_type='MATERIAL'
    return scene
