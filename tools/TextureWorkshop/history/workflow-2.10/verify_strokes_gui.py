from pathlib import Path
import bpy,sys,numpy as np,json
from mathutils import Vector
root=Path(__file__).parent
sys.path.insert(0,str(Path(bpy.utils.user_resource('SCRIPTS'))/'addons'))
import texture_workshop
texture_workshop.register()
from texture_workshop import material_paint,core
bpy.ops.wm.open_mainfile(filepath=str(root/'verified.blend'))

def run_strokes():
    try:
        ctx=bpy.context;obj=bpy.data.objects['Cube'];ctx.view_layer.objects.active=obj;obj.select_set(True)
        area=next(a for a in ctx.screen.areas if a.type=='VIEW_3D')
        region=next(r for r in area.regions if r.type=='WINDOW');rv=area.spaces.active.region_3d
        results=[]
        with ctx.temp_override(area=area,region=region):
            material_paint.activate_existing(ctx,'fixture')
            paint=ctx.scene.tool_settings.image_paint
            paint.brush.mask_texture=None;paint.brush.texture=None;paint.brush.strength=1;paint.brush.size=48
            for face in obj.data.polygons:
                for slot in obj.material_slots:
                    image=material_paint.nodes_for(slot.material,'fixture')['mask'].image
                    pixels=core.pixels(image);pixels[:,:,:3]=0;pixels[:,:,3]=1
                    image.pixels.foreach_set(pixels.ravel());image.update()
                normal=obj.matrix_world.to_3x3().inverted().transposed()@face.normal
                rv.view_rotation=normal.to_track_quat('Z','Y');rv.view_location=obj.matrix_world@face.center
                rv.view_distance=max(obj.dimensions)*.7;rv.view_perspective='ORTHO';rv.update()
                x,y=region.width/2,region.height/2
                stroke=[{'name':'','location':(0,0,0),'mouse':(x,y),'mouse_event':(x,y),'pressure':1,'size':48,
                         'x_tilt':0,'y_tilt':0,'time':0,'is_start':True}]
                result=bpy.ops.paint.image_paint(stroke=stroke,mode='NORMAL')
                image=material_paint.nodes_for(obj.material_slots[face.material_index].material,'fixture')['mask'].image
                uv=obj.data.uv_layers[obj.data['tw_coverage_uv']]
                point=np.array([tuple(uv.data[i].uv) for i in face.loop_indices]).mean(axis=0)
                px,py=(point*np.array(image.size)).astype(int)
                value=float(core.pixels(image)[py,px,0])
                results.append({'face':face.index,'slot':face.material_index,'result':list(result),'paint':value})
                assert value>.5,results
        (root/'stroke-verification.json').write_text(json.dumps(results,indent=2))
        print('ALL SIX FACES PAINTED',results)
        
    except Exception:
        import traceback
        (root/'stroke-error.txt').write_text(traceback.format_exc())
    finally:
        bpy.ops.wm.quit_blender()

bpy.app.timers.register(run_strokes,first_interval=3)

