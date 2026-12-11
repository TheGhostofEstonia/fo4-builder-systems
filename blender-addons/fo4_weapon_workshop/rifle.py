"""Editable ExpRifle01 emitter. The game assembles the rest of the rifle."""
from math import cos, sin, tau, pi
import bpy
from mathutils import Vector


def create(context):
    scene=bpy.data.scenes.new('ExpRifle01')
    context.window.scene=scene
    scene.unit_settings.system='METRIC'
    art=bpy.data.collections.new('Vesper emitter artwork')
    scene.collection.children.link(art)
    cfg=scene.fo4_weapon
    cfg.receivers=True
    cfg.asset_id, cfg.title, cfg.profile='ExpRifle01','ExpRifle01','LASER_RIFLE'
    cfg.art, cfg.damage, cfg.weight, cfg.value=art,34,4.2,265

    def material(name,color,path):
        mat=bpy.data.materials.new(name)
        mat.diffuse_color=(*color,1)
        mat.fo4_weapon_bgsm=path
        return mat
    brass=material('Vesper brass',(.62,.31,.095),r'Weapons\CryoGun\CryoGunBrass.bgsm')
    glass=material('Vesper crystal',(.19,.8,.86),r'Props\Components\Component_Crystal.bgsm')
    enamel=material('Vesper ceramic',(.12,.16,.18),r'Weapons\LaserWeapons\LaserRifleBarrelDialectric.BGSM')

    def finish(name,mat):
        obj=context.active_object
        for collection in list(obj.users_collection):
            collection.objects.unlink(obj)
        art.objects.link(obj)
        obj.name=name
        obj.data.materials.append(mat)
        return obj

    def axial(name,a,b,r1,r2,sides,mat):
        bpy.ops.mesh.primitive_cone_add(vertices=sides,radius1=r1,radius2=r2,depth=b-a,
            rotation=(-pi/2,0,0),location=(0,(a+b)/2,-.0095))
        return finish(name,mat)

    axial('Faceted socket',-.092,.032,.041,.045,12,enamel)
    axial('Prism bed',.027,.255,.029,.018,8,brass)
    axial('Crystal rear facet',.04,.132,.02,.048,6,glass)
    axial('Crystal forward facet',.132,.281,.048,.012,6,glass)
    for i,(y,r) in enumerate(((.008,.05),(.037,.052),(.238,.058),(.285,.043),(.308,.032))):
        bpy.ops.mesh.primitive_torus_add(major_segments=48,minor_segments=8,major_radius=r,
            minor_radius=.0055,location=(0,y,-.0095),rotation=(pi/2,0,0))
        finish(f'Floating aperture {i+1}',brass)
    for i in range(6):
        angle=tau*i/6
        points=[Vector((r*cos(angle+twist),y,r*sin(angle+twist)-.0095))
                for r,y,twist in ((.04,.025,0),(.066,.115,.28),(.057,.238,.48))]
        for j,(a,b) in enumerate(zip(points,points[1:])):
            bpy.ops.mesh.primitive_cone_add(vertices=5,radius1=.009,radius2=.007,
                depth=(b-a).length,location=(a+b)/2)
            obj=finish(f'Helical vane {i+1}.{j+1}',brass if i%2==0 else enamel)
            obj.rotation_euler=(b-a).to_track_quat('Z','Y').to_euler()
    add_halo(scene,art)
    for area in context.screen.areas if context.screen else ():
        if area.type=='VIEW_3D':
            space=area.spaces.active
            space.region_3d.view_distance=.69
            space.region_3d.view_location=(0,.11,0)
            space.region_3d.view_rotation=Vector((-.9,.43,-.35)).to_track_quat('-Z','Y')
            space.shading.color_type='MATERIAL'
    return scene


def add_halo(scene, original):
    """Build the alternate in the same socket coordinates as the default emitter."""
    alternate=bpy.data.collections.new('Azure Halo emitter')
    scene.collection.children.link(alternate)
    scene.fo4_weapon.alternate=alternate
    for part in original.objects:
        # A compact bank of ribbed rings in place of the long spiral cage.
        if part.name.startswith('Helical vane'):
            continue
        copy=part.copy()
        alternate.objects.link(copy)
        copy.name='Halo '+part.name
        if part.name.startswith('Floating aperture'):
            copy.scale*=1.22
        if part.name.startswith('Crystal'):
            copy.scale.x=1.28
            copy.scale.y=1.28
    template=next(p for p in alternate.objects if p.name.startswith('Halo Floating aperture'))
    for i in range(4):
        ring=template.copy()
        alternate.objects.link(ring)
        ring.name=f'Halo resonator {i+1}'
        ring.location.y=.085+.035*i
        ring.scale*=1.12-.06*i
    bpy.context.view_layer.layer_collection.children[alternate.name].hide_viewport=True
