"""Blender-only graph track, junction visualisation, and pose-preserving sequence splitting."""
import hashlib,json,math
import bpy
from mathutils import Vector
from object_route import Polyline,key_frames

def create_features(network,u,rail_top,empty,shape,parent,objects):
    from blender_object_export import box,disc
    out={'nodes':[],'items':[],'report':[]}
    for node in sorted(network.junctions):
        incident=sorted(set(network.incident[node]));counts={e:sum(any(p[0]==e for p in s['path']) for s in network.services) for e in incident}
        stem=max(incident,key=lambda e:(counts[e],e));branches=[e for e in incident if e!=stem]
        if len(branches)!=2:raise ValueError('Visual switches currently need three incident edges: '+node)
        options={}
        for i,service in enumerate(network.services):
            used=[edge for edge in branches if any(e==edge for e,_ in service['path'])]
            if len(used)>1:raise ValueError('A service uses both branches of switch '+node+'; split the service into independent paths')
            if used:options[i]=used[0]
        origin=Vector(network.nodes[node])*u+Vector((0,0,rail_top));pivot=empty('FAPSwitch_'+node,parent);pivot.rotation_mode='XYZ';pivot.location=origin;objects.append(pivot)
        shape(pivot.name+'_Blade',pivot,*box(0,2*u,.03*u,.06*u,4*u,.08*u),color=(.38,.4,.42,1))
        angles={}
        for edge in branches:
            raw=network.edges[edge];points=raw['path_m'];points=points if raw['from']==node else list(reversed(points))
            a,b=points[:2];angles[edge]=math.atan2(b[1]-a[1],b[0]-a[0])-math.pi/2
        lamps=[]
        mast=empty('FAPJunctionSignal_'+node,parent);mast.location=origin+Vector((2.4*u,0,0));objects.append(mast)
        shape(mast.name+'_Mast',mast,*box(0,0,1.8*u,.1*u,.1*u,3.6*u),color=(.12,.12,.12,1))
        shape(mast.name+'_Head',mast,*box(0,0,3.5*u,.5*u,.25*u,1.2*u),color=(.025,.025,.025,1))
        for label,z,color in (('Red',3.75,(1,0,0,1)),('Green',3.25,(0,1,0,1))):
            lamp=empty(mast.name+'_'+label,mast);lamp.rotation_mode='XYZ';lamp.location=(0,0,z*u);objects.append(lamp)
            shape(lamp.name+'_Disc',lamp,*disc(.12*u,.04*u),color=color);lamps.append((lamp,label,z*u));out['nodes'].append(lamp)
        out['nodes'].append(pivot);out['items'].append({'node':node,'pivot':pivot,'lamps':lamps,'angles':angles,'options':options,'default':branches[0]})
        out['report'].append({'node':node,'stem':stem,'branches':branches,'blade_node':pivot.name,'signal':'Red while the exclusive junction reservation is occupied; decorative authority indication'})
    return out

def key_features(network,data):
    expected={}
    for item in data['items']:
        resource='node:'+item['node'];owners=[]
        for frame in range(network.frames):
            owner=next((i for i,rs in enumerate(network.reservations) if any(a<=frame<b for a,b in rs.get(resource,[]))),None)
            owners.append(owner)
        previous=next((item['options'][i] for i in reversed(owners) if i in item['options']),item['default']);angles=[]
        for owner in owners:
            if owner in item['options']:previous=item['options'][owner]
            angle=item['angles'][previous]
            if angles:angle=angles[-1]+math.remainder(angle-angles[-1],math.tau)
            angles.append(angle)
        angles.append(angles[0]+math.tau*round((angles[-1]-angles[0])/math.tau));pivot=item['pivot'];keys=[]
        # Reserve windows already include clearance time; one-frame blade changes happen before physical occupancy.
        for frame in key_frames(angles):
            pivot.rotation_euler=(0,0,angles[frame]);pivot.keyframe_insert('rotation_euler',frame=frame+1);keys.append((frame/network.fps,angles[frame]))
        expected[pivot.name]=('blade',keys)
        red=[o is not None for o in owners];red.append(red[0])
        for lamp,label,z in item['lamps']:
            values=[-.18*network.base.get('units_per_meter',70) if r==(label=='Red') else 0 for r in red];keys=[]
            for frame in key_frames(values):
                lamp.location=(0,values[frame],z);lamp.keyframe_insert('location',frame=frame+1);keys.append((frame/network.fps,values[frame]))
            expected[lamp.name]=('lamp',keys)
    for layer in bpy.context.object.animation_data.action.layers if bpy.context.object and bpy.context.object.animation_data else []:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for k in curve.keyframe_points:k.interpolation='LINEAR'
    # Features share the loop action; set it through an actual animated feature if the active object is a static mesh.
    for node in data['nodes']:
        for layer in node.animation_data.action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for k in curve.keyframe_points:k.interpolation='LINEAR'
        break
    return expected

def export_track(network,settings,u,rail_top,path,save_nif,empty,track_geometry,rotation):
    from io_scene_nifly.pyn.pynifly import NifFile
    root=empty('FAPTrackRoot');root['pynRoot']=True;root['pynBlockName']='BSFadeNode';selected=[root];expected={};total_sleepers=0;segments=0
    for name,edge in network.edges.items():
        if edge['path_m'] is None:raise ValueError('Mixed circle/polyline networks are not supported')
        route=Polyline(edge['path_m']);shapes,counts=track_geometry(route,settings,u,lambda d:Vector(route.point(d)[0])*u+Vector((0,0,rail_top)),lambda pose:rotation(pose,True))
        total_sleepers+=counts['sleepers'];segments+=counts['segments']
        for label,vertices,faces,uvs in shapes:
            label=name+'_'+label;mesh=bpy.data.meshes.new(label);mesh.from_pydata(vertices,[],faces);mesh.update()
            layer=mesh.uv_layers.new(name='UVMap');layer.data.foreach_set('uv',[c for face in uvs for corner in face for c in corner])
            obj=bpy.data.objects.new(label,mesh);bpy.context.scene.collection.objects.link(obj);obj.parent=root;selected.append(obj);expected[label]=sum(len(f)-2 for f in faces)
    save_nif(path,selected)
    with NifFile(str(path)) as nif:
        actual={s.name:len(s.tris) for s in nif.shapes}
        if nif.rootNode.blockname!='BSFadeNode' or actual!=expected:raise RuntimeError('Network track NIF read-back differs')
    return {'settings':settings,'segments':segments,'sleepers':total_sleepers,'shapes':actual,'triangles':sum(actual.values()),'edges':len(network.edges),
        'rail_top_offset_units':rail_top,'route_length_m':sum(Polyline(e['path_m']).length for e in network.edges.values()),'closed':False,'collision':None,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}

def bake_segments(route,moving,tracks,doors_left,doors_right,wheels,lamps,booms,extra_lamps,loop_slots,loop_action,quaternion):
    from rail_consequences import segments
    scene=bpy.context.scene;plan=segments(route)
    channels={t['node'].name:('location','rotation_quaternion' if quaternion else 'rotation_euler') for t in tracks}
    channels.update({o.name:('location',) for o in doors_left+doors_right+[p for p,_,_ in lamps]+extra_lamps})
    channels.update({o.name:('rotation_euler',) for o in wheels+[p for p,_,_ in booms]})
    cache={obj.name:{p:[] for p in channels[obj.name]} for obj in moving}
    for f in range(route.frames+1):
        scene.frame_set(f+1)
        for obj in moving:
            for path in channels[obj.name]:cache[obj.name][path].append(tuple(getattr(obj,path)))
    for segment in plan:
        name=segment['name'];start,end=segment['start_frame'],segment['end_frame'];action=bpy.data.actions.new(name);action['pynController']='NiControllerSequence'
        action.use_frame_range=True;action.frame_start=1;action.frame_end=end-start+1;action.use_cyclic=False
        for obj in moving:
            slot=action.slots.new(id_type='OBJECT',name=obj.name);obj.animation_data.action=action;obj.animation_data.action_slot=slot
            for path,values in cache[obj.name].items():
                series=values[start:end+1];keep=sorted({i for c in range(len(series[0])) for i in key_frames([v[c] for v in series])})
                for i in keep:setattr(obj,path,series[i]);obj.keyframe_insert(path,frame=i+1)
            slots=json.loads(obj['pynActionSlots']);slots[name]=slot.name_display;obj['pynActionSlots']=json.dumps(slots)
            obj.animation_data.action=loop_action;obj.animation_data.action_slot=loop_slots[obj.name]
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for key in curve.keyframe_points:key.interpolation='LINEAR'
    return plan
