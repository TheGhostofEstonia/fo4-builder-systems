bl_info={'name':'Fallout Animation Studio','author':'Animation Pipeline','version':(3,5,0),'blender':(4,4,0),'location':'View3D > Sidebar > Fallout','category':'Animation'}
import bpy,json,os,shutil,subprocess,uuid
from pathlib import Path
from bpy.props import StringProperty,BoolProperty,EnumProperty,FloatProperty,PointerProperty,CollectionProperty,IntProperty

# FBXImporter honours these integer rates; Fallout 4 clips are 30 fps.
FRAME_RATES=(24,25,30,48,50,60,100,120)

def profile_search(self,context,edit_text):
    folder=Path(bpy.path.abspath(self.pipeline))/'profiles'
    names=sorted(p.stem for p in folder.glob('*.json')) if folder.is_dir() else []
    return [n for n in names if edit_text.lower() in n.lower()] or names

class FAPCreatureAction(bpy.types.PropertyGroup):
    action: PointerProperty(type=bpy.types.Action)
    enabled: BoolProperty(default=False)
    clip: StringProperty(name='Export clip name',description='For a new graph, use a clear name and assign its role in Creature Studio. For reused behavior, enter the exact template-relative clip path without .hkx')

class FAPSettings(bpy.types.PropertyGroup):
    pipeline: StringProperty(name='Pipeline folder',subtype='DIR_PATH',default=r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\FalloutAnimationPipeline')
    python: StringProperty(name='Python executable',subtype='FILE_PATH',default=r'C:\Python314\python.exe',description='Leave as is or blank to use python/py from PATH when this file is missing')
    output: StringProperty(name='Output folder',subtype='DIR_PATH',default='//FAPExports/')
    profile: StringProperty(name='Skeleton profile',default='human_third',search=profile_search,description='Installed profile identifier or a profile JSON path')
    category: EnumProperty(name='Model category',items=[('humanoid','Humanoid',''),('creature','Creature',''),('weapon','Weapon',''),('prop','Prop','')])
    # Explicit numbers keep values saved by version 3.0 scenes.
    motion: EnumProperty(name='Root motion',default='auto',items=[('auto','Auto (detect Root travel)','Planar when the Root moves or turns, full when it also ends higher or lower',3),
        ('in_place','In place','',0),('planar','Planar XY and yaw','',1),('full','Full XYZ and yaw','',2)])
    scale: FloatProperty(name='FBX export scale',default=1,min=.0001,max=10000,description='Explicit scale. Native Fallout rigs normally use 1; do not assume all assets need 75x')
    use_action_range: BoolProperty(name='Export the Action frame range',default=True,description='Bake exactly the active Action range instead of the scene range')
    preview: BoolProperty(name='Build skinned preview',default=True)
    body: EnumProperty(name='Preview body',items=[('male','Male',''),('female','Female','')])
    loop: BoolProperty(name='Check loop seam',default=False)
    markers: BoolProperty(name='Timeline markers as annotations',default=True,description='Write markers in the exported range (scene and Action pose markers) as game events, e.g. HitFrame, FootLeft, SoundPlay.WPNSwingUnarmed')
    footsteps: BoolProperty(name='Detect footsteps',default=False,description='Add FootLeft/FootRight (or creature foot) events from foot contacts after conversion')
    project: StringProperty(name='Optional project JSON',subtype='FILE_PATH',description='Reuses NPC binding, mapping and preview configuration')
    publish: BoolProperty(name='Publish configured NPC after conversion',default=False)
    status: StringProperty(default='Ready')
    last_log: StringProperty(default='')
    curve_units: FloatProperty(name='Curve source units / meter',default=1,min=.0001)
    creature_project: StringProperty(name='Creature project',subtype='FILE_PATH',default='//Creature/MyCreature.creature.json')
    creature_id: StringProperty(name='Creature ID',default='MyCreature',maxlen=40)
    creature_name: StringProperty(name='Display name',default='My Creature')
    creature_mode: EnumProperty(name='Create',default='NEW',items=[
        ('NEW','New ground creature','Use your own skeleton and author animation roles in Creature Studio',1),
        ('REUSE','Reuse existing creature graph','Keep the selected native template graph and its required bone/clip names',0)])
    creature_ai: EnumProperty(name='Starting AI',default='defensive',items=[
        ('timid','Timid animal','Avoid starting fights and flee combat'),
        ('defensive','Defensive creature','Can retaliate without starting fights with the player'),
        ('hostile','Hostile creature','Attack enemies and neutral targets, including the player')])
    creature_advanced: BoolProperty(name='Advanced template settings',default=False)
    creature_donor: StringProperty(name='Donor actor folder',default='molerat')
    creature_race: StringProperty(name='Donor Race FormID',default='0001D810',maxlen=8)
    creature_npc: StringProperty(name='Donor NPC FormID',default='0001D966',maxlen=8)
    creature_armature: PointerProperty(name='Creature rig',type=bpy.types.Object,poll=lambda self,obj:obj.type=='ARMATURE')
    creature_actions: CollectionProperty(type=FAPCreatureAction)
    creature_action_index: IntProperty(default=0,min=0)

def python_executable(settings):
    configured=bpy.path.abspath(settings.python) if settings.python else ''
    if configured and Path(configured).is_file():return configured
    found=shutil.which('python') or shutil.which('py')
    if not found:raise ValueError('Python 3.11+ not found. Set the Python executable field')
    return found

def failure_line(log):
    try:lines=[l.strip() for l in Path(log).read_text(encoding='utf-8',errors='replace').splitlines() if l.strip()]
    except OSError:return ''
    return lines[-1] if lines else ''

def marker_events(scene,action,start,end,fps):
    """Timeline and Action pose markers inside [start, end] as annotation events (seconds from start)."""
    markers=list(scene.timeline_markers)+list(getattr(action,'pose_markers',[]))
    events=[{'time':round((m.frame-start)/fps,6),'text':m.name.strip()} for m in markers if start<=m.frame<=end and m.name.strip()]
    return sorted(events,key=lambda e:e['time'])

def write_marker_sidecar(fbx,events,fps):
    """CLIP.annotations.json beside the FBX; the pipeline applies it during conversion."""
    sidecar=fbx.with_name(fbx.stem+'.annotations.json')
    if events:sidecar.write_text(json.dumps({'fps':fps,'annotations':events},indent=2))
    elif sidecar.is_file():sidecar.unlink()  # stale events from an earlier export must not apply
    return sidecar

def launch(context,command,log):
    settings=context.scene.fap_studio
    if settings.status.startswith('Running'):raise ValueError('Wait for the current job')
    stream=open(log,'w',encoding='utf-8')
    try:process=subprocess.Popen([str(x) for x in command],stdout=stream,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    finally:stream.close()
    settings.status='Running: '+Path(log).name;settings.last_log=str(log)
    def poll():
        if process.poll() is None:return .5
        try:settings.status=('Finished: '+Path(log).name) if process.returncode==0 else 'Failed: '+(failure_line(log) or 'see log')
        except ReferenceError:pass
        return None
    bpy.app.timers.register(poll,first_interval=.5)

class FAPExport(bpy.types.Operator):
    bl_idname='fap_studio.export_animation';bl_label='Export, convert and check animation'
    def execute(self,context):
        try:
            settings=context.scene.fap_studio;root=Path(bpy.path.abspath(settings.pipeline));output=Path(bpy.path.abspath(settings.output));output.mkdir(parents=True,exist_ok=True)
            if not (root/'workflow.py').is_file():raise ValueError('Choose the pipeline folder containing workflow.py')
            arms=[o for o in context.selected_objects if o.type=='ARMATURE']
            if len(arms)!=1:raise ValueError('Select exactly one animated armature')
            arm=arms[0]
            if not arm.animation_data or not arm.animation_data.action:raise ValueError('Set an active Action on the selected armature')
            if any(abs(v-1)>.001 for v in arm.scale):raise ValueError('Apply armature object scale first')
            scene=context.scene;fps=scene.render.fps/scene.render.fps_base
            if not any(abs(fps-r)<1e-3 for r in FRAME_RATES):raise ValueError(f'Scene frame rate {fps:g} is not supported; set it to 30 fps (Output Properties > Format)')
            if arm.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
            action=arm.animation_data.action
            name=''.join(c if c.isalnum() or c in '_-' else '_' for c in action.name)
            fbx=output/(name+'.fbx')
            previous=(scene.frame_start,scene.frame_end)
            if settings.use_action_range:scene.frame_start,scene.frame_end=int(round(action.frame_range[0])),int(round(action.frame_range[1]))
            if scene.frame_end-scene.frame_start<2:raise ValueError('The exported range needs at least three frames')
            try:
                bpy.ops.export_scene.fbx(filepath=str(fbx),use_selection=True,object_types={'ARMATURE'},global_scale=settings.scale,
                    add_leaf_bones=False,armature_nodetype='ROOT',use_armature_deform_only=False,
                    bake_anim=True,bake_anim_use_all_bones=True,bake_anim_use_nla_strips=False,bake_anim_use_all_actions=False,
                    bake_anim_force_startend_keying=True,bake_anim_step=1,bake_anim_simplify_factor=0)
                start,end=scene.frame_start,scene.frame_end
            finally:scene.frame_start,scene.frame_end=previous
            write_marker_sidecar(fbx,marker_events(scene,action,start,end,fps) if settings.markers else [],fps)
            if settings.project:project=Path(bpy.path.abspath(settings.project))
            else:
                if settings.publish:raise ValueError('Choose a project JSON with an NPC target before enabling Publish')
                project=output/(name+'.project.json');project.write_text(json.dumps({'source':str(fbx),'output':str(output/(name+'.hkx')),
                    'profile':settings.profile,'motion':settings.motion,'retarget':True,'overwrite':True,
                    'preview':settings.preview,'preview_body':settings.body,'loop':settings.loop,'footsteps':settings.footsteps},indent=2))
            command=[python_executable(settings),root/'workflow.py','run',project,'--source',fbx]
            if settings.publish:command.append('--publish')
            launch(context,command,output/(name+'.workflow.log'));return {'FINISHED'}
        except Exception as error:self.report({'ERROR'},str(error));return {'CANCELLED'}

class FAPOpen(bpy.types.Operator):
    bl_idname='fap_studio.open_path';bl_label='Open'
    target: StringProperty()
    def execute(self,context):
        s=context.scene.fap_studio;path=Path(s.last_log) if self.target=='log' else Path(bpy.path.abspath(s.output))
        if not path.exists():self.report({'ERROR'},'Nothing to open yet: '+str(path));return {'CANCELLED'}
        os.startfile(path);return {'FINISHED'}

class FAPModel(bpy.types.Operator):
    bl_idname='fap_studio.export_model';bl_label='Export selected skinned NIF + skeleton'
    def execute(self,context):
        try:
            s=context.scene.fap_studio;root=Path(bpy.path.abspath(s.pipeline));output=Path(bpy.path.abspath(s.output))/'model';output.mkdir(parents=True,exist_ok=True)
            arms=[o for o in context.selected_objects if o.type=='ARMATURE'];meshes=[o.name for o in context.selected_objects if o.type=='MESH']
            if len(arms)!=1 or not meshes:raise ValueError('Select one armature and its skinned mesh objects')
            job=output/('job-'+uuid.uuid4().hex[:8]);job.mkdir();source=job/'source.blend'
            bpy.ops.wm.save_as_mainfile(filepath=str(source),copy=True)
            project=job/'model.json';project.write_text(json.dumps({'source':str(source),'output':str(job),'armature':arms[0].name,
                'meshes':meshes,'profile':s.profile,'category':s.category},indent=2))
            config=json.loads((root/'config.json').read_text(encoding='utf-8-sig'))
            launch(context,[config['blender'],'--background','--factory-startup','--python-exit-code','1','--python',root/'blender_model_export.py','--',project],job/'export.log')
            return {'FINISHED'}
        except Exception as error:self.report({'ERROR'},str(error));return {'CANCELLED'}

class FAPCurve(bpy.types.Operator):
    bl_idname='fap_studio.export_curve';bl_label='Export selected route spline'
    bl_description='Closed splines make looping routes; open splines make shuttle routes the vehicle runs out and back'
    def execute(self,context):
        try:
            from mathutils.geometry import interpolate_bezier
            s=context.scene.fap_studio;obj=context.object
            if not obj or obj.type!='CURVE' or len(obj.data.splines)!=1:raise ValueError('Select one curve with one spline')
            spline=obj.data.splines[0];closed=spline.use_cyclic_u
            points=[]
            if spline.type=='BEZIER':
                controls=spline.bezier_points;count=len(controls) if closed else len(controls)-1
                for i in range(count):
                    p,nxt=controls[i],controls[(i+1)%len(controls)]
                    points.extend(interpolate_bezier(p.co,p.handle_right,nxt.handle_left,nxt.co,65)[:-1])
                if not closed:points.append(controls[-1].co.copy())
            elif spline.type=='POLY':points=[p.co.xyz for p in spline.points]
            else:raise ValueError('Convert the route to Bezier or Poly before exporting')
            if len(points)<(3 if closed else 2):raise ValueError('The route spline needs more points')
            path=[list((obj.matrix_world @ p)/s.curve_units) for p in points]
            output=Path(bpy.path.abspath(s.output));output.mkdir(parents=True,exist_ok=True);target=output/'route-path.json'
            target.write_text(json.dumps({'path_m':path,'closed':closed,'source':obj.name},indent=2))
            s.status=('Loop' if closed else 'Shuttle')+' route exported: '+str(target);return {'FINISHED'}
        except Exception as error:self.report({'ERROR'},str(error));return {'CANCELLED'}

def creature_backend(context):
    import sys
    settings=context.scene.fap_studio
    root=Path(bpy.path.abspath(settings.pipeline)).resolve()
    if not (root/'blender_creature_export.py').is_file():raise ValueError('Choose the installed FalloutAnimationPipeline folder')
    if str(root) not in sys.path:sys.path.insert(0,str(root))
    import blender_creature_export
    return settings,root,blender_creature_export

def creature_project_path(settings):
    if settings.creature_project.startswith('//') and not bpy.data.filepath:raise ValueError('Save the authoring scene or choose an absolute creature project path')
    return Path(bpy.path.abspath(settings.creature_project)).resolve()

def creature_selection(context):
    settings,root,backend=creature_backend(context)
    arms=[o for o in context.selected_objects if o.type=='ARMATURE']
    arm=settings.creature_armature or (arms[0] if len(arms)==1 else None)
    meshes=[o for o in context.selected_objects if o.type=='MESH']
    chosen=[row for row in settings.creature_actions if row.enabled and row.action]
    actions=[row.action for row in chosen]
    specs=[{'action':row.action.name,'clip':row.clip} for row in chosen]
    return settings,root,backend,arm,meshes,actions,specs

def create_creature_project(settings,path):
    """Create draft authoring files only; never change the Blender scene."""
    from creature_project import new_project,read_project
    path=Path(path).resolve()
    if getattr(settings,'creature_mode','REUSE')=='REUSE':
        return new_project(path,identifier=settings.creature_id,display_name=settings.creature_name,
            donor={'folder':settings.creature_donor,'race':settings.creature_race,'npc':settings.creature_npc})
    from creature_authoring import quickstart_config
    from installation import transact,write
    from pipeline import game_directory
    if path.is_relative_to((game_directory()/'Data').resolve()):raise ValueError('Save the creature project outside live game Data')
    config=quickstart_config(settings.creature_id,settings.creature_name,ai_profile=settings.creature_ai,authored=True)
    behavior=(path.parent/config['behavior']).resolve()
    if path.exists() or behavior.exists():raise FileExistsError('Choose a new project folder or filename; existing authoring files are preserved')
    recipe={'kind':'creature_behavior','version':1,'clips':[
        {'id':role.title(),'role':role,'source':Path(os.path.relpath(path.parent/config['animations']/(role+'.fbx'),behavior.parent)).as_posix()}
        for role in ('idle','walk')]}
    payload=(json.dumps(config,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode('utf-8')
    temporary=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.json')
    try:
        write(temporary,payload);read_project(temporary)
        if path.exists() or behavior.exists():raise FileExistsError('Authoring files appeared while creating the project; they were preserved')
        transact({behavior:(json.dumps(recipe,indent=2)+'\n').encode('utf-8'),path:payload},
            history=path.parent/'.creature-history',label='Create creature project and animation roles')
    finally:temporary.unlink(missing_ok=True)
    (path.parent/config['animations']).mkdir(parents=True,exist_ok=True)
    (path.parent/config['model_receipt']).parent.mkdir(parents=True,exist_ok=True)
    return config

class FAPCreatureNew(bpy.types.Operator):
    bl_idname='fap_studio.creature_new';bl_label='Create creature project'
    def execute(self,context):
        try:
            settings,root,backend=creature_backend(context)
            path=creature_project_path(settings)
            create_creature_project(settings,path)
            settings.status='Draft created. Export the model, rig and Actions, then open Creature Studio.';return {'FINISHED'}
        except Exception as error:self.report({'ERROR'},str(error));return {'CANCELLED'}

class FAPCreatureActions(bpy.types.Operator):
    bl_idname='fap_studio.creature_actions';bl_label="List this rig's Actions"
    def execute(self,context):
        try:
            settings,root,backend,arm,meshes,actions,specs=creature_selection(context)
            if not arm:raise ValueError('Choose a creature rig')
            names=set(arm.data.bones.keys());previous={row.action.name:(row.enabled,row.clip) for row in settings.creature_actions if row.action}
            active=arm.animation_data.action if arm.animation_data else None
            settings.creature_actions.clear()
            for action in sorted(bpy.data.actions,key=lambda a:a.name.casefold()):
                curves=backend.action_curves(action)
                if action!=active and not any(c.data_path.startswith('pose.bones[') and any(bpy.utils.escape_identifier(n) in c.data_path for n in names) for c in curves):continue
                row=settings.creature_actions.add();row.action=action
                row.enabled,row.clip=previous.get(action.name,(action==active,action.get('fap_clip_path',action.name)))
            settings.status=f'{len(settings.creature_actions)} Actions listed; tick the clips to export';return {'FINISHED'}
        except Exception as error:self.report({'ERROR'},str(error));return {'CANCELLED'}

class FAPCreatureValidate(bpy.types.Operator):
    bl_idname='fap_studio.creature_validate';bl_label='Validate selected creature'
    def execute(self,context):
        try:
            settings,root,backend,arm,meshes,actions,specs=creature_selection(context)
            backend.action_specs(specs)
            result=backend.validate_selection(arm,meshes,actions)
            if not result['valid']:raise ValueError('; '.join(result['errors'][:8]))
            settings.status=f"Selection checked for export: {result['bones']} bones, {len(meshes)} meshes, {len(actions)} Actions. Game validation is separate."
            self.report({'INFO'},settings.status);return {'FINISHED'}
        except Exception as error:context.scene.fap_studio.status='Failed: '+str(error);self.report({'ERROR'},str(error));return {'CANCELLED'}

class FAPCreatureExport(bpy.types.Operator):
    bl_idname='fap_studio.creature_export';bl_label='Export creature from a saved copy'
    def execute(self,context):
        try:
            settings,root,backend,arm,meshes,actions,specs=creature_selection(context)
            if settings.status.startswith('Running'):raise ValueError('Wait for the current job')
            from creature_project import read_project
            from installation import digest
            project=creature_project_path(settings);read_project(project)
            backend.action_specs(specs);validation=backend.validate_selection(arm,meshes,actions)
            if not validation['valid']:raise ValueError('; '.join(validation['errors'][:8]))
            folder=project.parent/'.creature-jobs'/uuid.uuid4().hex;folder.mkdir(parents=True)
            source=folder/'authoring-copy.blend'
            # copy=True leaves the active authoring file and its dirty edit state intact.
            result=bpy.ops.wm.save_as_mainfile(filepath=str(source),copy=True)
            if 'CANCELLED' in result or not source.is_file():raise ValueError('Could not save the private authoring copy')
            job=folder/'export-job.json';job.write_text(json.dumps({'project_path':str(project),'source':str(source),
                'armature_name':arm.name,'mesh_names':[m.name for m in meshes],'actions':specs,
                'expected_project_sha256':digest(project)},indent=2),encoding='utf-8')
            config=json.loads((root/'config.json').read_text(encoding='utf-8-sig'))
            launch(context,[config['blender'],'--background','--factory-startup','--python-exit-code','1','--python',
                root/'blender_creature_export.py','--','export',job],folder/'creature-export.log')
            return {'FINISHED'}
        except Exception as error:self.report({'ERROR'},str(error));return {'CANCELLED'}

class FAPCreatureTemplate(bpy.types.Operator):
    bl_idname='fap_studio.creature_template';bl_label='Prepare exact donor template'
    bl_description='Build a donor rig, weighted blockmesh and two short rig exercises in background Blender; current scene stays intact'
    def execute(self,context):
        try:
            settings,root,backend=creature_backend(context)
            if settings.status.startswith('Running'):raise ValueError('Wait for the current job')
            from creature_project import read_project
            project=creature_project_path(settings);read_project(project)
            folder=project.parent/'templates';folder.mkdir(parents=True,exist_ok=True)
            config=json.loads((root/'config.json').read_text(encoding='utf-8-sig'))
            launch(context,[config['blender'],'--background','--factory-startup','--python-exit-code','1','--python',
                root/'blender_creature_export.py','--','template',project],folder/('prepare-'+uuid.uuid4().hex[:8]+'.log'))
            return {'FINISHED'}
        except Exception as error:self.report({'ERROR'},str(error));return {'CANCELLED'}

class FAPCreatureImport(bpy.types.Operator):
    bl_idname='fap_studio.creature_import_template';bl_label='Open prepared template in a new scene'
    bl_description='Append a new scene; existing scenes, objects and unsaved authoring edits remain intact'
    def execute(self,context):
        try:
            settings,root,backend=creature_backend(context)
            from creature_project import read_project
            project=creature_project_path(settings);raw=read_project(project)
            path=project.parent/'templates'/(raw['donor']['folder']+'-authoring.blend')
            if not path.is_file():raise ValueError('Prepare the donor template first and wait for its job to finish')
            with bpy.data.libraries.load(str(path),link=False) as (source,target):target.scenes=list(source.scenes)
            scenes=[scene for scene in target.scenes if scene]
            if len(scenes)!=1:raise ValueError('Prepared template must contain exactly one authoring scene')
            new=scenes[0];new.fap_studio.creature_project=str(project);new.fap_studio.pipeline=str(root)
            rig=next((o for o in new.objects if o.type=='ARMATURE'),None);new.fap_studio.creature_armature=rig
            if context.window:context.window.scene=new
            new.fap_studio.status='Donor template opened in a new scene; choose meshes and Actions before exporting'
            return {'FINISHED'}
        except Exception as error:self.report({'ERROR'},str(error));return {'CANCELLED'}

class FAPCreatureActionList(bpy.types.UIList):
    bl_idname='FAP_UL_creature_actions'
    def draw_item(self,context,layout,data,item,icon,active_data,active_propname,index):
        row=layout.row(align=True);row.prop(item,'enabled',text='');row.label(text=item.action.name if item.action else 'Missing Action')
        row.prop(item,'clip',text='')

class FAPCreatureStudio(bpy.types.Operator):
    bl_idname='fap_studio.creature_studio';bl_label='Open Creature Studio'
    bl_description='Open this saved project in the existing guided creature workbench; the current Blender scene stays intact'
    def execute(self,context):
        try:
            settings,root,backend=creature_backend(context);project=creature_project_path(settings)
            from creature_project import read_project
            read_project(project)
            executable=Path(python_executable(settings));windowed=executable.with_name('pythonw.exe')
            subprocess.Popen([str(windowed if windowed.is_file() else executable),str(root/'creature_studio.py'),str(project)],cwd=root,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            settings.status='Creature Studio opened. Assign animation roles, AI and physics there.';return {'FINISHED'}
        except Exception as error:self.report({'ERROR'},str(error));return {'CANCELLED'}

class FAPCreaturePanel(bpy.types.Panel):
    bl_label='Creature authoring';bl_idname='VIEW3D_PT_fap_creature';bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Fallout'
    def draw(self,context):
        layout=self.layout;s=context.scene.fap_studio
        layout.prop(s,'creature_project')
        box=layout.box();box.label(text='1. Create a creature')
        for prop in ('creature_id','creature_name','creature_mode'):box.prop(s,prop)
        if s.creature_mode=='NEW':box.prop(s,'creature_ai')
        box.prop(s,'creature_advanced',icon='TRIA_DOWN' if s.creature_advanced else 'TRIA_RIGHT',emboss=False)
        if s.creature_advanced:
            advanced=box.box()
            if s.creature_mode=='REUSE':
                for prop in ('creature_donor','creature_race','creature_npc'):advanced.prop(s,prop)
                row=advanced.row();row.operator(FAPCreatureTemplate.bl_idname);row.operator(FAPCreatureImport.bl_idname)
            else:
                advanced.label(text='Native record template: molerat (automatic).')
                advanced.label(text='All CK fields remain editable in Creature Studio.')
        box.operator(FAPCreatureNew.bl_idname)
        layout.label(text='2. Export your selected model and animations')
        layout.prop(s,'creature_armature');layout.label(text='Select the skinned mesh objects in the scene.')
        layout.operator(FAPCreatureActions.bl_idname)
        layout.template_list('FAP_UL_creature_actions','',s,'creature_actions',s,'creature_action_index',rows=3)
        layout.operator(FAPCreatureValidate.bl_idname);layout.operator(FAPCreatureExport.bl_idname,icon='EXPORT')
        layout.label(text=s.status[:100]);layout.operator(FAPOpen.bl_idname,text='Open job log').target='log'
        layout.operator(FAPCreatureStudio.bl_idname)
        layout.label(text='Assign animation roles, AI and native CK data in Creature Studio.')
        layout.label(text='Creature Studio builds matching skeleton / controller / ragdoll assets.')

class FAPPanel(bpy.types.Panel):
    bl_label='Fallout Animation Studio';bl_idname='VIEW3D_PT_fap_studio';bl_space_type='VIEW_3D';bl_region_type='UI';bl_category='Fallout'
    def draw(self,context):
        layout=self.layout;s=context.scene.fap_studio
        for prop in ('profile','motion','output'):layout.prop(s,prop)
        layout.operator(FAPExport.bl_idname,icon='EXPORT')
        status=layout.box();status.label(text=s.status[:110],icon='ERROR' if s.status.startswith('Failed') else 'INFO')
        row=status.row();row.operator(FAPOpen.bl_idname,text='Open log').target='log';row.operator(FAPOpen.bl_idname,text='Open output').target='output'
        box=layout.box();box.label(text='Options')
        for prop in ('markers','footsteps','use_action_range','scale','loop','preview','body','project','publish','pipeline','python'):box.prop(s,prop)
        layout.separator();layout.prop(s,'category');layout.operator(FAPModel.bl_idname)
        layout.label(text='Model export uses authored game units.')
        layout.prop(s,'curve_units');layout.operator(FAPCurve.bl_idname)
        layout.label(text='Custom graphs and collision need asset-specific setup.')

CLASSES=(FAPCreatureAction,FAPSettings,FAPExport,FAPOpen,FAPModel,FAPCurve,FAPCreatureNew,FAPCreatureActions,FAPCreatureValidate,FAPCreatureExport,FAPCreatureTemplate,FAPCreatureImport,FAPCreatureActionList,FAPCreatureStudio,FAPCreaturePanel,FAPPanel)
def register():
    for cls in CLASSES:bpy.utils.register_class(cls)
    bpy.types.Scene.fap_studio=PointerProperty(type=FAPSettings)
def unregister():
    del bpy.types.Scene.fap_studio
    for cls in reversed(CLASSES):bpy.utils.unregister_class(cls)
if __name__=='__main__':register()
