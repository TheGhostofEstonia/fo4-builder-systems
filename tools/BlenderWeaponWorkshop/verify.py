"""Run in Blender background mode to check the installed example and both export profiles."""
import io
import struct
import tempfile
from pathlib import Path
import bpy
from fo4_effect_workshop import native
from fo4_weapon_workshop import publish

here=Path(__file__).resolve().parent
game=here.parents[1]
bpy.ops.wm.open_mainfile(filepath=str(here/'Examples/ParallaxOrrery.blend'))
cfg=bpy.context.scene.fo4_weapon
codec=native.dependencies(game)
from game_test.plugin_records import records
assert bpy.types.VIEW3D_PT_fo4_weapon_workshop.bl_category=='Fallout Weapons'
with tempfile.TemporaryDirectory() as work:
    cfg.output=work
    data=Path(work)
    for profile in ('ONE_HAND','TWO_HAND'):
        cfg.profile=profile
        if profile=='TWO_HAND':
            cfg.asset_id='TwoHandTest'
            cfg.title='Two hand test item'
            cfg.damage=23
        stem='UPTW_'+cfg.asset_id
        assert bpy.ops.fo4weapon.export()=={'FINISHED'}
        plugin=data/(stem+'.esp')
        if profile=='ONE_HAND':
            assert plugin.read_bytes()==(game/'Data'/plugin.name).read_bytes()
        weapon,=records(plugin,{b'WEAP'})
        recipe,=records(plugin,{b'COBJ'})
        fields=dict(weapon.subs())
        assert fields[b'FULL']==cfg.title.encode()+b'\0'
        assert struct.unpack_from('<H',fields[b'DNAM'],67)[0]==(18 if profile=='ONE_HAND' else 23)
        assert fields[b'DNAM'][54]==(1 if profile=='ONE_HAND' else 5)
        assert struct.unpack('<I',dict(recipe.subs())[b'CNAM'])[0]==weapon.form_id
        for tag in (b'MODL',b'MOD4'):
            path=Path('Meshes')/fields[tag][:-1].decode()
            raw=(data/path).read_bytes()
            if profile=='ONE_HAND': assert raw==(game/'Data'/path).read_bytes()
            doc=codec.from_stream(io.BytesIO(raw))
            shapes=list(doc.roots[0].children)
            assert len(shapes)==len([o for o in cfg.art.all_objects if o.type=='MESH'])
            assert all(s.num_triangles and s.shader_property.name.lower().endswith('.bgsm') for s in shapes)
            assert any(getattr(b,'string_data','')=='WEAPON' for b in doc.blocks)
        previous=plugin.read_bytes()
        assert publish.publish(bpy.context)['receipt'] is None
        assert plugin.read_bytes()==previous
    plugin.write_bytes(b'External edit')
    try:publish.publish(bpy.context)
    except ValueError as exc:assert 'edited outside' in str(exc)
    else:raise AssertionError('Edited destination was overwritten')
    assert plugin.read_bytes()==b'External edit'
bpy.ops.wm.open_mainfile(filepath=str(here/'Examples/ExpRifle01.blend'))
with tempfile.TemporaryDirectory() as work:
    cfg=bpy.context.scene.fo4_weapon
    cfg.output=work
    assert cfg.profile=='LASER_RIFLE'
    assert bpy.ops.fo4weapon.export()=={'FINISHED'}
    plugin=Path(work)/'UPTW_VesperPrism.esp'
    assert plugin.read_bytes()==(game/'Data'/plugin.name).read_bytes()
    rifle,=records(plugin,{b'WEAP'})
    default,alternate,semi,auto=records(plugin,{b'OMOD'})
    fields=dict(rifle.subs())
    assert struct.unpack_from('<I',fields[b'DNAM'])[0]==0xC1897
    assert struct.unpack('<II',fields[b'DAMA'])==(0x60A81,cfg.damage)
    template=fields[b'OBTS']
    includes=[struct.unpack_from('<I',template,i)[0] for i in range(18,len(template),7)]
    assert rifle.editor_id=='UPTW_ExpRifle01' and fields[b'FULL']==b'ExpRifle01\0'
    assert default.form_id in includes and alternate.form_id not in includes and 0x91FB6 in includes
    assert semi.form_id in includes and auto.form_id not in includes
    recipes={struct.unpack('<I',dict(r.subs())[b'CNAM'])[0] for r in records(plugin,{b'COBJ'})}
    loose={r.form_id for r in records(plugin,{b'MISC'})}
    keyword,=records(plugin,{b'KYWD'})
    assert struct.pack('<I',keyword.form_id) in fields[b'KWDA']
    for emitter,art,beam in ((default,cfg.art,0x9C663),(alternate,cfg.alternate,0x12602C)):
        ef=dict(emitter.subs())
        assert emitter.form_id in recipes and struct.unpack('<I',ef[b'LNAM'])[0] in loose
        assert ef[b'MNAM']==struct.pack('<I',keyword.form_id)
        assert struct.unpack_from('<6I',ef[b'DATA'],-24)==(4,0,80,beam,0,0)
        model=Path('Meshes')/ef[b'MODL'][:-1].decode()
        raw=(Path(work)/model).read_bytes()
        assert raw==(game/'Data'/model).read_bytes()
        doc=codec.from_stream(io.BytesIO(raw))
        assert len(doc.roots[0].children)==len(art.all_objects)
        anchors={point.name for block in doc.blocks for point in getattr(block,'connect_points',())}
        assert {'P-ProjectileNode','P-Muzzle','P-FrontSight'}<=anchors
    def check_receiver(r,automatic,rpm):
        data=dict(r.subs())
        assert r.form_id in recipes and struct.unpack('<I',data[b'LNAM'])[0] in loose
        assert data[b'MNAM']==struct.pack('<I',keyword.form_id)
        _,ops=publish.mod_operations(r)
        props={struct.unpack_from('<I',p,8)[0]:p for p in ops}
        assert struct.unpack_from('<I',props[25],12)[0]==automatic
        assert abs(struct.unpack_from('<f',props[4],12)[0]-60/rpm)<1e-6
        if automatic:
            assert abs(struct.unpack_from('<f',props[0],12)[0]-rpm*.110/60)<1e-6
        assert 80 not in props
    check_receiver(semi,False,cfg.semi_rpm)
    check_receiver(auto,True,cfg.auto_rpm)
    assert publish.publish(bpy.context)['receipt'] is None
    # Non-default integer rates must reach the plugin with a single emitter as well.
    cfg.semi_rpm,cfg.auto_rpm=143,367
    cfg.alternate=None
    publish.publish(bpy.context)
    single,semi,auto=records(plugin,{b'OMOD'})
    check_receiver(semi,False,143)
    check_receiver(auto,True,367)
    assert all(struct.unpack_from('<II',p,8)!=(31,0x99832) for p in publish.mod_operations(single)[1])
print('PASS: melee, single/dual emitters, independent receivers and rate sliders, installed parity, repeat export and ownership guard.')
