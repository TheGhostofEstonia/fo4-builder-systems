"""Run expensive bakes in a disposable Blender process; publish only completed bundles."""
from pathlib import Path
from types import SimpleNamespace
import json,os,shutil,subprocess,tempfile,time
import bpy
from . import core,fo4_export

_running=None


def write_json(path,value):
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value,indent=2),encoding='utf-8')
    for attempt in range(5):
        try:os.replace(temporary,path);return
        except PermissionError:
            if attempt==4:raise
            time.sleep(.05)


def settings_values(settings):
    result={}
    for prop in settings.bl_rna.properties:
        if prop.identifier=='rna_type' or prop.is_readonly or prop.type in {'POINTER','COLLECTION'}:continue
        value=getattr(settings,prop.identifier)
        result[prop.identifier]=list(value) if getattr(prop,'is_array',False) else value
    return result


class BakeJob:
    def __init__(self,context,high_low=False):
        self.scene=context.scene;self.high_low=high_low;self.started=time.monotonic()
        self.process=None;self.log=None;self.path=None;self.message='Preparing bake snapshot';self.fraction=0
        self.state='RUNNING';self.error='';self.result=None
        settings=self.scene.tw_fo4
        target=core.selected_mesh(context);sources=[]
        if high_low:
            from . import geometry_bake
            target,sources=geometry_bake.selection(context)
            if not settings.output_folder:
                parent=Path(bpy.data.filepath).parent if bpy.data.filepath else Path.home()/'Documents'
                folder=parent/'TextureWorkshopExports';folder.mkdir(parents=True,exist_ok=True)
                settings.output_folder=str(folder)
            if settings.asset_name=='PaintedMesh':settings.asset_name=target.name
        fo4_export.destination(settings)
        fo4_export.nif_export.preflight()
        self.settings=settings_values(settings)
        self.settings['output_folder']=bpy.path.abspath(settings.output_folder)
        # Large snapshots and streamed textures belong on the game drive, not in
        # the Windows profile where they can exhaust space needed by the system.
        game_root=fo4_export.GAME_DATA.parent
        if not game_root.is_dir():raise ValueError('Fallout installation drive is unavailable.')
        directory=game_root/'Tools'/'TextureWorkshop'/'bake-jobs'
        directory.mkdir(parents=True,exist_ok=True)
        packed_size=sum(entry.packed_file.size for image in bpy.data.images for entry in image.packed_files)
        required=3*packed_size+max(512*1024**2,int(settings.resolution)**2*256)
        if shutil.disk_usage(directory).free<required:
            raise ValueError(f'Not enough space for the bake snapshot and texture cache on {directory.anchor}. '
                             f'Allow at least {required/1024**3:.1f} GB free.')
        self.path=Path(tempfile.mkdtemp(prefix=time.strftime('%Y%m%d-%H%M%S-'),dir=directory))
        try:
            # Embed the live strokes, including pixels not yet saved to their packed image.
            for image in bpy.data.images:
                if image.has_data and image.type!='RENDER_RESULT' and (image.is_dirty or image.get('tw_material_mask')):
                    image.pack()
            bpy.data.libraries.write(str(self.path/'source.blend'),{self.scene},path_remap='ABSOLUTE')
            job={'scene':self.scene.name,'target':target.name,'sources':[o.name for o in sources],
                 'settings':self.settings,'game_data':str(fo4_export.GAME_DATA)}
            write_json(self.path/'job.json',job)
            self.log=(self.path/'worker.log').open('wb')
            command=[bpy.app.binary_path,'--background','--factory-startup','--disable-autoexec',
                     '--threads',str(min(4,max(1,(os.cpu_count() or 2)//2))),
                     '--python',str(Path(__file__).with_name('bake_worker.py')),'--',str(self.path)]
            self.process=subprocess.Popen(command,stdout=self.log,stderr=subprocess.STDOUT,
                                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except Exception:
            if self.log:self.log.close()
            raise

    def poll(self):
        if self.state!='RUNNING':return self.state
        try:
            progress=json.loads((self.path/'progress.json').read_text(encoding='utf-8'))
            self.message=progress['message'];self.fraction=progress['fraction']
        except (FileNotFoundError,ValueError,KeyError):pass
        code=self.process.poll()
        if code is None:return self.state
        self.log.close()
        try:
            if not (self.path/'result.json').is_file():
                with (self.path/'worker.log').open('rb') as log:
                    log.seek(max(0,log.seek(0,2)-16384))
                    tail=log.read().decode('utf-8',errors='replace')
                if 'Malloc returns null' in tail or 'Out of memory' in tail or 'out of memory' in tail:
                    raise RuntimeError('Background bake ran out of memory during '+self.message+'. '
                                       'The paint snapshot is preserved; see worker.log in '+str(self.path)+'.')
                raise RuntimeError(f'Background Blender stopped with exit code {code}; see worker.log in {self.path}.')
            result=json.loads((self.path/'result.json').read_text(encoding='utf-8'))
            if code!=0 or not result.get('ok'):
                raise RuntimeError(result.get('error') or f'Background Blender exited with code {code}.')
            bundle=Path(result['bundle']).resolve()
            if not bundle.is_relative_to(Path(self.settings['output_folder']).resolve()) or not (bundle/'manifest.json').is_file():
                raise RuntimeError('The worker did not produce a complete export bundle.')
            # Cancellation only terminates staging. Installation runs here, using
            # the exporter's rollback transaction, after the worker has exited.
            settings=SimpleNamespace(**self.settings)
            fo4_export.finish_export(bundle,settings)
            self.scene.tw_fo4.last_export=str(bundle);self.scene.tw_fo4.status=settings.status
            self.result=bundle;self.message='Bake completed';self.fraction=1;self.state='FINISHED'
        except (OSError,ValueError,KeyError,RuntimeError) as error:
            self.error=str(error);self.message='Bake failed: '+self.error;self.state='FAILED'
            self.scene.tw_fo4.status=self.message+' | Log: '+str(self.path/'worker.log')
        return self.state

    def cancel(self):
        if self.state!='RUNNING':return
        if self.process and self.process.poll() is None:
            if os.name=='nt':
                subprocess.run(['taskkill','/PID',str(self.process.pid),'/T','/F'],
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=10)
            else:self.process.terminate()
            self.process.wait(timeout=10)
        if self.log:self.log.close()
        self.state='CANCELLED';self.message='Bake cancelled; game files were not installed.'
        self.scene.tw_fo4.status=self.message+' Snapshot: '+str(self.path/'source.blend')


class TW_OT_BackgroundBake(bpy.types.Operator):
    bl_idname='tw.bake_background';bl_label='Bake Fallout textures in background'
    high_low:bpy.props.BoolProperty(default=False,options={'HIDDEN'})

    def execute(self,context):
        global _running
        if _running:
            self.report({'WARNING'},'A bake is already running. Wait or cancel it first.');return {'CANCELLED'}
        try:
            _running=BakeJob(context,self.high_low)
            self.job=_running;self.wm=context.window_manager
            self.timer=self.wm.event_timer_add(.25,window=context.window)
            self.wm.progress_begin(0,100);self.wm.modal_handler_add(self)
            return {'RUNNING_MODAL'}
        except (ValueError,RuntimeError,OSError) as error:
            _running=None;self.report({'ERROR'},str(error));return {'CANCELLED'}

    def modal(self,context,event):
        global _running
        if event.type=='ESC':self.job.cancel()
        if event.type not in {'TIMER','ESC'}:return {'PASS_THROUGH'}
        state=self.job.poll()
        if state=='RUNNING':
            elapsed=int(time.monotonic()-self.job.started)
            self.job.scene.tw_fo4.status=f'{self.job.message} ({elapsed}s)'
            self.wm.progress_update(self.job.fraction*100)
            for window in self.wm.windows:
                for area in window.screen.areas:area.tag_redraw()
            return {'PASS_THROUGH'}
        self.wm.event_timer_remove(self.timer);self.wm.progress_end();_running=None
        if state=='FINISHED':
            if self.high_low and self.job.settings['projection_preview']:
                from .fo4_ui import load_baked_mesh
                try:
                    if context.scene==self.job.scene:load_baked_mesh(context,self.job.scene.tw_fo4)
                except (ValueError,RuntimeError,OSError) as error:self.report({'WARNING'},'Export succeeded; preview: '+str(error))
            self.report({'INFO'},'Fallout bake completed: '+str(self.job.result));return {'FINISHED'}
        self.report({'ERROR'} if state=='FAILED' else {'INFO'},self.job.message)
        return {'CANCELLED'}


class TW_OT_CancelBake(bpy.types.Operator):
    bl_idname='tw.cancel_bake';bl_label='Cancel current bake'
    def execute(self,context):
        if _running:_running.cancel()
        return {'FINISHED'}


CLASSES=(TW_OT_BackgroundBake,TW_OT_CancelBake)
def register():
    for cls in CLASSES:bpy.utils.register_class(cls)
def unregister():
    if _running:_running.cancel()
    for cls in reversed(CLASSES):bpy.utils.unregister_class(cls)
