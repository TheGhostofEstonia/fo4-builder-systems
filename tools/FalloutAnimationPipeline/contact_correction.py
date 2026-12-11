"""Conservative contact planning, shared by the Blender baker and tests."""
import math

FEET = ('LLeg_Foot', 'RLeg_Foot')
DEFAULTS = {'auto_feet': False, 'height_band_units': 1.5, 'max_speed_units_s': 15.,
            'min_frames': 4, 'blend_frames': 3, 'max_correction_units': 8.}


def settings(value):
    if not isinstance(value, dict):raise ValueError('Corrections must be a JSON object')
    unknown=set(value)-set(DEFAULTS)-{'contacts','rotation_offsets_degrees'}
    if unknown:raise ValueError('Unknown correction setting: '+', '.join(sorted(unknown)))
    result={**DEFAULTS, **value}
    if not isinstance(result['auto_feet'],bool):raise ValueError('auto_feet must be true or false')
    for key in ('height_band_units','max_speed_units_s','max_correction_units'):
        v=result[key]
        if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or v<=0:raise ValueError(key+' must be finite and positive')
    for key in ('min_frames','blend_frames'):
        v=result[key]
        if isinstance(v,bool) or not isinstance(v,int) or v<(2 if key=='min_frames' else 0):raise ValueError(key+' has an invalid frame count')
    offsets=result.get('rotation_offsets_degrees',{})
    if not isinstance(offsets,dict):raise ValueError('rotation_offsets_degrees must map bone names to XYZ degrees')
    for name,xyz in offsets.items():
        if name not in ('LArm_Hand','RArm_Hand'):raise ValueError('This milestone supports rotation offsets on LArm_Hand and RArm_Hand only')
        if not isinstance(xyz,list) or len(xyz)!=3 or any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in xyz):
            raise ValueError('Invalid rotation offset for '+name)
    contacts=result.get('contacts',[])
    if not isinstance(contacts,list):raise ValueError('contacts must be a list')
    for entry in contacts:
        if not isinstance(entry,dict) or set(entry)!={'bone','start','end'} or entry['bone'] not in FEET:
            raise ValueError('Each contact needs bone (LLeg_Foot/RLeg_Foot), start and end')
        if any(isinstance(entry[k],bool) or not isinstance(entry[k],int) for k in ('start','end')) or entry['end']<entry['start']:
            raise ValueError('Contact frames must be increasing inclusive integers')
    return result


def detect_ranges(points, fps, config):
    """Find sustained low, slow foot segments in world coordinates, zero-based."""
    if len(points)<config['min_frames']:return []
    low=sorted(p[2] for p in points)[int(.1*(len(points)-1))]
    mask=[]
    for i,p in enumerate(points):
        neighbors=[j for j in (i-1,i+1) if 0<=j<len(points)]
        speed=max((math.dist(p,points[j])*fps for j in neighbors),default=0)
        mask.append(p[2]<=low+config['height_band_units'] and speed<=config['max_speed_units_s'])
    ranges=[];start=None
    for i,active in enumerate(mask+[False]):
        if active and start is None:start=i
        if not active and start is not None:
            if i-start>=config['min_frames']:ranges.append((start,i-1))
            start=None
    return ranges


def blend_weight(frame,start,end,blend):
    if not start<=frame<=end:return 0.
    if not blend:return 1.
    v=min(1.,(frame-start)/blend,(end-frame)/blend)
    return v*v*(3-2*v)


def plan(points_by_bone, fps, first_frame, config):
    result=[]
    for bone,points in points_by_bone.items():
        explicit=[(c['start']-first_frame,c['end']-first_frame) for c in config.get('contacts',[]) if c['bone']==bone]
        ranges=explicit if explicit else detect_ranges(points,fps,config) if config['auto_feet'] else []
        previous=-1
        for start,end in sorted(ranges):
            if start<0 or end>=len(points) or start<=previous:raise ValueError('Contact ranges overlap or exceed clip: '+bone)
            previous=end
            if end-start<2*config['blend_frames']:
                if explicit:raise ValueError('Contact is too short for its blend_frames: '+bone)
                continue
            anchor=points[start+min(config['blend_frames'],(end-start)//2)]
            displacement=max(math.dist(p,anchor) for p in points[start:end+1])
            if displacement>config['max_correction_units']:
                raise ValueError(f'{bone} contact needs {displacement:.2f} units correction, above max_correction_units')
            result.append({'bone':bone,'start_index':start,'end_index':end,'anchor':list(anchor),
                           'maximum_authored_drift_units':displacement,'source':'explicit' if explicit else 'detected'})
    return result
