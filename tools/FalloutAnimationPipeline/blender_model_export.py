"""Background-only matching NIF / FO4 x64 skeleton export from a saved copy."""
from pathlib import Path
import argparse,json,os,shutil,sys,tempfile
import bpy,addon_utils
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
from pipeline import nifly_directory
sys.path.insert(0,str(nifly_directory()))
from profiles_manager import import_skeleton
from installation import digest,write

def export(project):
    config=json.loads(Path(project).read_text());output=Path(config['output']);output.mkdir(parents=True,exist_ok=True)
    bpy.ops.wm.open_mainfile(filepath=config['source'])
    arm=bpy.data.objects[config['armature']];meshes=[bpy.data.objects[n] for n in config['meshes']]
    if arm.type!='ARMATURE' or not meshes or any(m.type!='MESH' for m in meshes):raise ValueError('Choose one armature and its skinned meshes')
    if (arm.matrix_world.to_scale()-__import__('mathutils').Vector((1,1,1))).length>.001 or arm.matrix_world.translation.length>.001:
        raise ValueError('Apply armature object transforms before exporting a matching skeleton')
    if arm.matrix_world.to_quaternion().angle>.001:raise ValueError('Apply armature rotation before exporting a matching skeleton')
    for mesh in meshes:
        if not any(m.type=='ARMATURE' and m.object==arm for m in mesh.modifiers):raise ValueError(mesh.name+' is not skinned to the selected armature')
    bpy.ops.object.mode_set(mode='OBJECT') if bpy.context.object and bpy.context.object.mode!='OBJECT' else None
    addon_utils.enable('io_scene_nifly',default_set=False,persistent=False)
    bpy.ops.object.select_all(action='DESELECT')
    for obj in [arm,*meshes]:obj.select_set(True)
    bpy.context.view_layer.objects.active=arm
    # Explicit bones bypass selection-dependent skeleton export behavior.
    from io_scene_nifly.hkx.skeleton_hkx import extract_skeleton_from_armature
    from io_scene_nifly.hkx.anim_fo4 import write_fo4_skeleton
    skeleton=extract_skeleton_from_armature(arm,list(arm.data.bones))
    skeleton_path=output/'skeleton.hkx';write_fo4_skeleton(str(skeleton_path),skeleton)
    model=output/'model.nif'
    # Export and validate in a fresh staging folder so a failed run never leaves (or passes on) a stale/partial model.nif.
    staging=Path(tempfile.mkdtemp(prefix='.fap-staging-',dir=output));staged=staging/model.name
    try:
        result=bpy.ops.export_scene.pynifly(filepath=str(staged),target_game='FO4',intuit_defaults=False,
            export_modifiers=False,export_animations=False,export_all_bones=True,export_pose=False,
            rename_bones=False,preserve_hierarchy=True,blender_xf=False,write_tris=False,export_full_precision=True)
        if 'CANCELLED' in result or not staged.is_file():raise RuntimeError('NIF model export failed')
        # Each export writes a fresh profile directory; earlier receipts remain reviewable.
        import uuid
        profiles=output/'profiles'/uuid.uuid4().hex[:8]
        profile_path,profile=import_skeleton(skeleton_path,config['profile'],config.get('category','creature'),destination=profiles)
        # Validate the written model has skinning and the exported skeleton bones.
        from io_scene_nifly.pyn.pynifly import NifFile
        with NifFile(str(staged)) as nif:
            if not nif.shapes:raise ValueError('Exported NIF has no geometry')
            skin=[s for s in nif.shapes if s.bone_names]
            if not skin:raise ValueError('Exported NIF has no skinned shapes')
            unknown={b for s in skin for b in s.bone_names}-set(profile['bones'])
            if unknown:raise ValueError('NIF skin bones missing from skeleton: '+str(sorted(unknown)))
        report={'source':config['source'],'model':str(model),'skeleton':str(skeleton_path),'profile':str(profile_path),
            'bones':len(profile['bones']),'model_sha256':digest(staged),'skeleton_sha256':digest(skeleton_path),
            'units':'Authored game units; no implicit 75x scaling','runtime_verified':False,
            'next':'Import the generated profile through the desktop app. Custom creatures still require race/behavior/physics setup.'}
        os.replace(staged,model);write(output/'model-export.json',json.dumps(report,indent=2).encode());return report
    finally:shutil.rmtree(staging,ignore_errors=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('project');args=parser.parse_args(sys.argv[sys.argv.index('--')+1:]);print(json.dumps(export(args.project),indent=2))
