"""Export named reversible NIF mechanism sequences from per-part poses."""
from pathlib import Path
import argparse,json,math,os,shutil,sys,tempfile
import bpy,addon_utils
from mathutils import Vector
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
from pipeline import nifly_directory
from installation import digest,write

def build(path):
    path=Path(path).resolve();config=json.loads(path.read_text());output=(path.parent/config['output']).resolve();output.mkdir(parents=True,exist_ok=True)
    source=(path.parent/config['source']).resolve() if config.get('source') else None;before=digest(source) if source else None
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if source:bpy.ops.wm.open_mainfile(filepath=str(source))
    sys.path.insert(0,str(nifly_directory()));addon_utils.enable('io_scene_nifly',default_set=False,persistent=False)
    units=float(config.get('units_per_meter',70));source_units=float(config.get('source_units_per_meter',1));fps=int(config.get('fps',30))
    if units<=0 or source_units<=0 or not 1<=fps<=120:raise ValueError('Invalid mechanism units/FPS')
    root=bpy.data.objects.new(config['id'],None);bpy.context.collection.objects.link(root);root['pynRoot']=True;root['pynBlockName']='BSFadeNode'
    objects=[];rest={};slots={};origins={}
    for part in config['parts']:
        if source:
            original=bpy.data.objects[part['name']]
            if original.type!='MESH' or original.modifiers:raise ValueError('Use static applied mesh parts')
            # Bake rotation/scale only: the object origin is the hinge, kept as the part's rest location.
            world=original.matrix_world;mesh=original.data.copy();mesh.transform(world.to_3x3().to_4x4())
            if world.determinant()<0:mesh.flip_normals()
            obj=bpy.data.objects.new(part['name']+'_Export',mesh);bpy.context.collection.objects.link(obj);origin=world.translation*units/source_units
        else:
            bpy.ops.mesh.primitive_cube_add(size=1);obj=bpy.context.object;obj.name=part['name']
            obj.scale=part.get('size',[1,1,1]);bpy.ops.object.transform_apply(location=False,rotation=False,scale=True);origin=Vector()
        obj.data.transform(__import__('mathutils').Matrix.Scale(units/source_units,4));obj.parent=root;obj.rotation_mode='XYZ'
        objects.append(obj);rest[obj.name]=part;slots[obj.name]={};origins[obj.name]=origin
    for state,spec in config['states'].items():
        action=bpy.data.actions.new(spec['sequence']);action['pynController']='NiControllerSequence'
        action.use_frame_range=True;action.frame_start=1;action.frame_end=max(2,round(float(spec.get('duration',0))*fps)+1);action.use_cyclic=float(spec.get('duration',0))==0
        previous=spec.get('from',state)
        for obj in objects:
            obj.animation_data_create();obj.animation_data.action=action;slot=action.slots.new(id_type='OBJECT',name=obj.name)
            obj.animation_data.action_slot=slot;slots[obj.name][action.name]=slot.name_display
        for frame in range(1,int(action.frame_end)+1):
            u=(frame-1)/(action.frame_end-1);u=u*u*(3-2*u)
            for obj in objects:
                poses=rest[obj.name]['poses'];a=poses.get(previous,{});b=poses.get(state,{})
                obj.location=origins[obj.name]+Vector(a.get('location',[0,0,0])).lerp(Vector(b.get('location',[0,0,0])),u)*units
                ar=Vector(a.get('rotation',[0,0,0]));br=Vector(b.get('rotation',[0,0,0]));obj.rotation_euler=[math.radians(v) for v in ar.lerp(br,u)]
                obj.keyframe_insert('location',frame=frame);obj.keyframe_insert('rotation_euler',frame=frame)
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for key in curve.keyframe_points:key.interpolation='LINEAR'
    for obj in objects:obj['pynActionSlots']=json.dumps(slots[obj.name])
    bpy.context.scene.render.fps=fps;bpy.context.scene.frame_set(1)
    bpy.ops.object.select_all(action='DESELECT');root.select_set(True)
    for obj in objects:obj.select_set(True)
    bpy.context.view_layer.objects.active=objects[0];target=output/'Mechanism.nif';preview=output/'Mechanism.blend'
    # Export and validate in a fresh staging folder; the previous NIF/preview/report stay untouched unless every check passes.
    staging=Path(tempfile.mkdtemp(prefix='.fap-staging-',dir=output));staged=staging/target.name
    try:
        result=bpy.ops.export_scene.pynifly(filepath=str(staged),target_game='FO4',intuit_defaults=False,export_modifiers=False,
            export_animations=True,export_full_precision=True,write_tris=False,blender_xf=False,preserve_hierarchy=True)
        if 'CANCELLED' in result or not staged.is_file():raise ValueError('Mechanism NIF export failed')
        from io_scene_nifly.pyn.pynifly import NifFile
        with NifFile(str(staged)) as nif:
            sequences=nif.rootNode.controller.sequences
            if set(sequences)!=set(v['sequence'] for v in config['states'].values()):raise ValueError('NIF does not contain all required mechanism sequences')
            counts={n:len(s.controlled_blocks) for n,s in sequences.items()}
            if any(v!=len(objects) for v in counts.values()):raise ValueError('A mechanism part lost its animation controller')
        if source and digest(source)!=before:raise ValueError('Mechanism source changed')
        bpy.ops.wm.save_as_mainfile(filepath=str(staging/preview.name),copy=True)
        extent=max(max(v.co.length for v in o.data.vertices)+origins[o.name].length+max((Vector(p.get('location',[0,0,0])).length*units for p in rest[o.name]['poses'].values()),default=0) for o in objects)
        report={'model':str(target),'sha256':digest(staged),'preview':str(preview),'sequences':counts,'extent_units':math.ceil(extent),'collision_generated':False,'gameplay_verified':False}
        os.replace(staged,target);os.replace(staging/preview.name,preview)
        write(output/'mechanism-model.json',json.dumps(report,indent=2).encode());return report
    finally:shutil.rmtree(staging,ignore_errors=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('project');a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);print(json.dumps(build(a.project),indent=2))
