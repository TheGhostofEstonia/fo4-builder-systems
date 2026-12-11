"""Entry point for one isolated bake; never imports user startup scripts."""
from pathlib import Path
import sys,json,traceback
import bpy


def externalize_images(root,progress):
    """Unpack only this disposable worker's images, preserving their exact bytes.

    Cycles treats packed images as built-in buffers and cannot stream their tiles.
    A disk-backed copy avoids retaining both packed bytes and full decoded copies.
    The source snapshot and the live painting session are never changed.
    """
    directory=root/'textures';directory.mkdir(exist_ok=True)
    images=[image for image in bpy.data.images if len(image.packed_files)==1 and image.source=='FILE']
    for index,image in enumerate(images):
        progress('Preparing texture '+str(index+1)+'/'+str(len(images))+': '+image.name)
        packed=image.packed_file.data
        # Packed paint masks can have an empty path; detect the actual file format.
        extension=('.png' if packed.startswith(b'\x89PNG') else
                   '.dds' if packed.startswith(b'DDS ') else
                   '.exr' if packed.startswith(b'\x76\x2f\x31\x01') else
                   '.tif' if packed[:4] in (b'II*\x00',b'MM\x00*',b'II+\x00',b'MM\x00+') else
                   Path(image.filepath).suffix or '.img')
        path=directory/(str(index).zfill(4)+extension)
        path.write_bytes(packed);del packed
        image.unpack(method='REMOVE')
        image.filepath=str(path)
        image.buffers_free()


def main():
    root=Path(sys.argv[sys.argv.index('--')+1])
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
    from texture_workshop import bake_jobs,fo4_export
    import texture_workshop
    texture_workshop.register()
    def progress(message,index=0,total=10):
        bake_jobs.write_json(root/'progress.json',{'message':message,'fraction':index/max(total,1)})
        print(message,flush=True)
    try:
        job=json.loads((root/'job.json').read_text(encoding='utf-8'))
        if hasattr(bpy.context.preferences.filepaths,'texture_cache_directory'):
            cache=root/'texture-cache';cache.mkdir(exist_ok=True)
            bpy.context.preferences.filepaths.texture_cache_directory=str(cache)
        progress('Loading paint snapshot')
        bpy.ops.wm.open_mainfile(filepath=str(root/'source.blend'),load_ui=False)
        externalize_images(root,progress)
        scene=bpy.data.scenes[job['scene']];bpy.context.window.scene=scene
        if bpy.context.object and bpy.context.object.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
        for obj in bpy.context.selected_objects:obj.select_set(False)
        target=scene.objects[job['target']];target.hide_set(False);target.select_set(True)
        bpy.context.view_layer.objects.active=target
        sources=[scene.objects[name] for name in job['sources']]
        for obj in sources:obj.hide_set(False);obj.select_set(True)
        settings=scene.tw_fo4
        for name,value in job['settings'].items():setattr(settings,name,value)
        fo4_export.GAME_DATA=Path(job['game_data'])
        bundle=fo4_export.export_stack(bpy.context,settings,geometry_sources=sources or None,
                                       progress=progress,install=False)
        bake_jobs.write_json(root/'result.json',{'ok':True,'bundle':str(bundle)})
        progress('Completed bundle ready',10)
    except Exception as error:
        traceback.print_exc()
        bake_jobs.write_json(root/'result.json',{'ok':False,'error':str(error)})
        sys.exit(1)

if __name__=='__main__':main()
