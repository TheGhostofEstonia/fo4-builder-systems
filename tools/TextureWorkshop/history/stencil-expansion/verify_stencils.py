import bpy,sys,json,hashlib
from pathlib import Path
import numpy as np
root=Path(__file__).parent
sys.path.insert(0,str(Path(bpy.utils.user_resource('SCRIPTS'))/'addons'))
import texture_workshop
texture_workshop.register()
from texture_workshop import core,material_paint,ui,stencils
bpy.ops.wm.open_mainfile(filepath=str(root.parent/'workflow-improvements'/'Texture Workshop 2.2 Demo.blend'))
s=bpy.context.scene.tw_settings; item=ui.current(bpy.context)
material,mask=material_paint.prepare(bpy.context,item,s.category,1024)
before=core.pixels(mask.image).copy()
area=next(a for a in bpy.context.screen.areas if a.type=='VIEW_3D')
hashes=set(); record_results=[]
assert len(stencils.records())==19 and len(stencils._enum)==19
with bpy.context.temp_override(area=area,region=next(r for r in area.regions if r.type=='WINDOW')):
    brush=material_paint.activate(bpy.context,material,mask)
    brush.size=103; brush.strength=.37; brush.spacing=9; brush.stroke_method='SPACE'
    for record in stencils.records():
        s2=bpy.context.scene.tw_stencils; s2.selected=record['id']
        assert bpy.ops.tw.use_stencil()=={'FINISHED'}
        assert brush.size==103 and abs(brush.strength-.37)<1e-6 and brush.spacing==9 and brush.stroke_method=='SPACE'
        im=brush.mask_texture.image; values=core.pixels(im)
        assert tuple(im.size)==(1024,1024) and im.colorspace_settings.name=='Non-Color'
        assert np.max(values[:32,:,:3])==0 and np.max(values[-32:,:,:3])==0
        assert np.max(values[:,:32,:3])==0 and np.max(values[:,-32:,:3])==0
        assert float(values[:,:,:3].max())>.5 and np.count_nonzero(values[:,:,0]>.001)>100
        digest=hashlib.sha256(values.tobytes()).hexdigest(); assert digest not in hashes; hashes.add(digest)
        path=stencils.mask_path(record)
        assert hashlib.sha256(path.read_bytes()).hexdigest()==record['sha256']
        previous=brush.mask_texture
        assert bpy.ops.tw.use_stencil()=={'FINISHED'} and brush.mask_texture==previous
        assert bpy.ops.tw.stencil_settings()=={'FINISHED'}
        assert brush.stroke_method=='ANCHORED' and brush.mask_texture_slot.use_random== (not record['directional'])
        assert brush.size==103 and abs(brush.strength-.37)<1e-6
        record_results.append({'id':record['id'],'name':record['name'],'unique':True,'black_border':True,'loaded':True})
        brush.stroke_method='SPACE'; brush.spacing=9
    assert np.array_equal(core.pixels(mask.image),before)
    settings=bpy.context.scene.tool_settings.image_paint
    for prop in ('use_occlude','use_backface_culling','use_normal_falloff','normal_angle','seam_bleed'): assert prop in settings.bl_rna.properties
    assert bpy.ops.tw.round_brush()=={'FINISHED'} and brush.mask_texture is None
    before_error=core.pixels(mask.image).copy()
    try: bpy.ops.tw.stencil_settings()
    except RuntimeError: pass
    else: raise AssertionError('A round brush should not accept a stale stencil preset')
    assert np.array_equal(core.pixels(mask.image),before_error)
    bpy.context.scene.tw_stencils.selected='01'; bpy.ops.tw.use_stencil(); bpy.ops.tw.stencil_settings()
core.pack_workshop_images()
bpy.ops.wm.save_as_mainfile(filepath=str(root/'verified-stencils.blend'))
saved_name=mask.image.name
bpy.ops.wm.open_mainfile(filepath=str(root/'verified-stencils.blend'))
assert np.array_equal(core.pixels(bpy.data.images[saved_name]),before)
assert bpy.context.scene.tw_stencils.selected=='01'
assert bpy.context.scene.tool_settings.image_paint.brush.mask_texture.image.packed_file
report={'version':list(texture_workshop.bl_info['version']),'stencils':record_results,'count':len(record_results),'picker_preserves_brush_settings':True,'presets_explicit_direction_aware':True,'paint_mask_unchanged':True,'save_reopen_packed':True}
(root/'stencil-verification.json').write_text(json.dumps(report,indent=2))
print('19 STENCILS VERIFIED',json.dumps(report))
