"""Fit Blender capsule/joint previews or export static FO4 collision copies."""
from pathlib import Path
import argparse,json,math,sys
import bpy
from mathutils import Vector
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
from installation import digest,write

def build(project):
    project=Path(project).resolve();config=json.loads(project.read_text());base=project.parent
    source=(base/config['source']).resolve();output=(base/config['output']).resolve()
    if source==output or output.is_relative_to((ROOT.parents[1]/'Data').resolve()):raise ValueError('Use a staging output outside Data')
    output.mkdir(parents=True,exist_ok=True);before=digest(source)
    bpy.ops.wm.open_mainfile(filepath=str(source));report={'source':str(source),'source_sha256':before,'gameplay_verified':False}
    if config['kind']=='static_collision':
        # BlenderAutoCollision exports and validates through the Blender-installed PyNifly it
        # supports (native physics writer + contracts), not the pinned HKX reference reader.
        import addon_utils
        io_scene_nifly=addon_utils.enable('io_scene_nifly',default_set=False)
        if io_scene_nifly is None:raise ValueError('Static collision needs the PyNifly add-on installed in Blender')
        sys.path.insert(0,str(ROOT.parent/'BlenderAutoCollision'))
        import fo4_auto_collision
        fo4_auto_collision.register();files=[]
        for n in config['objects']:
            if Path(n).name!=n or '/' in n or '\\' in n:raise ValueError('Use simple mesh object names for exports')
            obj=bpy.data.objects[n]
            if obj.type!='MESH':raise ValueError('Collision source must be a mesh')
            bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);bpy.context.view_layer.objects.active=obj
            obj.f4ac.enabled=True;obj.f4ac.triangle_limit=int(config.get('triangle_limit',50000))
            target=output/(n+'.nif');fo4_auto_collision.export_nif(obj,bpy.context,str(target))
            fo4_auto_collision.validate_nif(io_scene_nifly,target);files.append({'path':str(target),'sha256':digest(target)})
        report.update(kind='static_collision',files=files,collision_readback=True)
    elif config['kind']=='ragdoll_fit':
        arm=bpy.data.objects[config['armature']]
        if arm.type!='ARMATURE':raise ValueError('Choose an armature')
        bodies={};specs=[];constraints=[];density=float(config.get('density',900));radius_ratio=float(config.get('radius_ratio',.15))
        if not 0<density<100000 or not 0<radius_ratio<=.5:raise ValueError('Invalid capsule fit parameters')
        chosen=config.get('bones') or [b.name for b in arm.data.bones if b.length>.001]
        for n in chosen:
            bone=arm.data.bones[n];head=arm.matrix_world@bone.head_local;tail=arm.matrix_world@bone.tail_local;length=(tail-head).length
            if length<.0001:continue
            radius=length*radius_ratio
            bpy.ops.mesh.primitive_uv_sphere_add(segments=12,ring_count=8,radius=1,location=(head+tail)/2)
            obj=bpy.context.object;obj.name='RagdollFit_'+n;obj.scale=(radius,radius,length/2+radius)
            obj.rotation_euler=(tail-head).to_track_quat('Z','Y').to_euler()
            bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
            bpy.ops.rigidbody.object_add();obj.rigid_body.collision_shape='CAPSULE'
            mass=max(.01,density*(math.pi*radius*radius*length+4/3*math.pi*radius**3));obj.rigid_body.mass=mass
            bodies[n]=obj;specs.append({'bone':n,'head':list(head),'tail':list(tail),'radius':radius,'mass':mass})
        for n,obj in bodies.items():
            bone=arm.data.bones[n];parent=bone.parent
            while parent and parent.name not in bodies:parent=parent.parent
            if not parent:continue
            bpy.ops.object.empty_add(type='PLAIN_AXES',location=arm.matrix_world@bone.head_local)
            joint=bpy.context.object;joint.name='JointFit_'+n;bpy.ops.rigidbody.constraint_add()
            constraint=joint.rigid_body_constraint;constraint.type='GENERIC';constraint.object1=bodies[parent.name];constraint.object2=obj
            for axis in 'xyz':
                setattr(constraint,'use_limit_lin_'+axis,True);setattr(constraint,'limit_lin_'+axis+'_lower',0);setattr(constraint,'limit_lin_'+axis+'_upper',0)
                setattr(constraint,'use_limit_ang_'+axis,True);setattr(constraint,'limit_ang_'+axis+'_lower',-math.pi/6);setattr(constraint,'limit_ang_'+axis+'_upper',math.pi/6)
            constraint.disable_collisions=True;constraints.append({'parent':parent.name,'child':n,'angular_limit_degrees':30})
        if not bodies:raise ValueError('No usable bones for ragdoll fitting')
        target=output/'RagdollFit.blend'
        if target==source:raise ValueError('Ragdoll preview would overwrite the source')
        bpy.ops.wm.save_as_mainfile(filepath=str(target),copy=True)
        report.update(kind='ragdoll_fit',bodies=specs,joints=constraints,preview=str(target),
                      scope='Editable Blender capsule and constraint prototype; not an exported Havok ragdoll or anatomically tuned physics')
    else:raise ValueError('Choose static_collision or ragdoll_fit')
    if digest(source)!=before:raise ValueError('Source changed during fitting')
    write(output/'physics-fit.json',json.dumps(report,indent=2).encode());return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('project');a=p.parse_args(sys.argv[sys.argv.index('--')+1:]);print(json.dumps(build(a.project),indent=2))
