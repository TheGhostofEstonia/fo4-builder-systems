"""Local video/landmark capture -> native human FBX -> validated HKX. Never downloads models."""
import bisect,json,math,statistics,sys
from pathlib import Path
from installation import digest,write
from pipeline import FRAME_RATES,ROOT,PipelineError,load_config,run as run_tool,convert

CORE=(0,11,12,13,14,15,16,23,24,25,26,27,28,31,32)

def _finite(v):return type(v) in (float,int) and math.isfinite(v)

def validate(data):
    if not isinstance(data,dict) or data.get('version')!=1:raise ValueError('Capture JSON needs version 1')
    space=data.get('coordinate_space')
    if space not in ('mediapipe_world','blender_z_up'):raise ValueError('Use mediapipe_world or blender_z_up coordinates in metres')
    frames=data.get('frames')
    if not isinstance(frames,list) or not 2<=len(frames)<=300000:raise ValueError('Capture needs 2-300000 frames')
    previous=-1;result=[]
    for frame in frames:
        if not isinstance(frame,dict) or not _finite(frame.get('time_s')) or frame['time_s']<0 or frame['time_s']<=previous:raise ValueError('Capture times must be finite, nonnegative and strictly increasing')
        previous=frame['time_s'];landmarks=frame.get('landmarks')
        if not isinstance(landmarks,list) or len(landmarks)!=33:raise ValueError('Every frame needs all 33 world landmarks; trim frames with no full body')
        points=[]
        for i,p in enumerate(landmarks):
            if isinstance(p,dict):
                values=[p.get(k) for k in ('x','y','z')];confidence=p.get('visibility',1)
                if not _finite(confidence) or not 0<=confidence<=1:raise ValueError('Invalid landmark confidence')
                if i in CORE and confidence<.35:raise ValueError('A required body landmark is occluded; trim or re-film the clip')
            else:values=p
            if not isinstance(values,(list,tuple)) or len(values)!=3 or not all(_finite(v) and abs(v)<100 for v in values):raise ValueError('Landmarks must be finite XYZ metres within 100 m')
            x,y,z=map(float,values);points.append([x,z,-y] if space=='mediapipe_world' else [x,y,z])
        if math.dist(points[23],points[24])<.03 or math.dist(points[11],points[12])<.03:raise ValueError('Degenerate hip/shoulder geometry')
        result.append({'time_s':float(frame['time_s']),'landmarks':points})
    origin=result[0]['time_s']
    for frame in result:frame['time_s']-=origin
    return {'version':1,'coordinate_space':'blender_z_up','frames':result,'root_motion':'in_place','provenance':data.get('provenance',{})}

def resample(data,fps=30):
    if type(fps)!=int or fps not in FRAME_RATES:raise ValueError('Use a frame rate supported by the conversion pipeline')
    frames=data['frames'];times=[f['time_s'] for f in frames];count=round(times[-1]*fps)+1
    if not 2<=count<=300000:raise ValueError('Resampled clip is outside the supported frame count')
    result=[]
    for i in range(count):
        t=min(i/fps,times[-1]);a=min(len(frames)-2,max(0,bisect.bisect_right(times,t)-1));b=a+1;u=(t-times[a])/(times[b]-times[a])
        result.append({'time_s':i/fps,'landmarks':[[x+(y-x)*u for x,y in zip(p,q)] for p,q in zip(frames[a]['landmarks'],frames[b]['landmarks'])]})
    return {**data,'frames':result,'fps':fps}

def clean(data):
    """Zero-phase five-sample triangular smoothing, then a stable first-frame ground offset."""
    frames=data['frames'];out=[]
    for i,frame in enumerate(frames):
        points=[]
        for j in range(33):
            values=[(frames[k]['landmarks'][j],3-abs(k-i)) for k in range(max(0,i-2),min(len(frames),i+3))]
            total=sum(w for _,w in values);points.append([sum(p[c]*w for p,w in values)/total for c in range(3)])
        out.append({**frame,'landmarks':points})
    floor=min(out[0]['landmarks'][j][2] for j in (27,28,29,30,31,32))
    for frame in out:
        for p in frame['landmarks']:p[2]-=floor
    return {**data,'frames':out,'cleanup':['zero_phase_triangular_5_samples','first_frame_ground_height'],'root_motion':'in_place'}

def metrics(data):
    frames=data['frames'];fps=data['fps'];n=len(frames);jitter=[];speeds=[]
    for i in range(1,n-1):
        for j in CORE:
            a,b,c=(frames[k]['landmarks'][j] for k in (i-1,i,i+1))
            jitter.append(sum(((c[v]-2*b[v]+a[v])*fps*fps)**2 for v in range(3)))
    # Low ankle/foot samples only; this reports positional drift, not proven foot contact.
    floor=statistics.quantiles([f['landmarks'][j][2] for f in frames for j in (27,28)],n=10)[0]
    for a,b in zip(frames,frames[1:]):
        for j in (27,28):
            if max(a['landmarks'][j][2],b['landmarks'][j][2])<=floor+.03:speeds.append(math.dist(a['landmarks'][j],b['landmarks'][j])*fps)
    return {'frames':n,'fps':fps,'seconds':(n-1)/fps,'joint_acceleration_rms_m_s2':math.sqrt(sum(jitter)/len(jitter)) if jitter else 0,
            'low_foot_mean_speed_m_s':sum(speeds)/len(speeds) if speeds else None,'low_foot_samples':len(speeds),'metric_scope':'Hip-relative joints; no inference of global travel or physical contact'}

def from_video(source,model):
    source=Path(source).resolve();model=Path(model).resolve() if model else None
    if not source.is_file():raise ValueError('Video does not exist')
    if not model or not model.is_file():raise ValueError('Supply an installed MediaPipe Pose Landmarker .task with --model; nothing is downloaded automatically')
    try:
        import cv2,mediapipe as mp
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision
    except ImportError as error:raise ValueError('Video capture needs locally installed mediapipe and opencv-python. Landmark JSON works without these packages') from error
    video=cv2.VideoCapture(str(source));fps=video.get(cv2.CAP_PROP_FPS);frames=[]
    if not math.isfinite(fps) or fps<=0:video.release();raise ValueError('Cannot read a constant video frame rate; export a constant-rate video first')
    options=vision.PoseLandmarkerOptions(base_options=python.BaseOptions(model_asset_path=str(model)),running_mode=vision.RunningMode.VIDEO,num_poses=1)
    try:
        with vision.PoseLandmarker.create_from_options(options) as detector:
            index=0;last_timestamp=-1
            while True:
                ok,pixels=video.read()
                if not ok:break
                timestamp=max(last_timestamp+1,round(index*1000/fps));last_timestamp=timestamp
                image=mp.Image(image_format=mp.ImageFormat.SRGB,data=cv2.cvtColor(pixels,cv2.COLOR_BGR2RGB))
                result=detector.detect_for_video(image,timestamp)
                points=result.pose_world_landmarks
                if len(points)!=1:raise ValueError(f'No complete single-person pose at video frame {index}; trim or re-film')
                frames.append({'time_s':index/fps,'landmarks':[{'x':p.x,'y':p.y,'z':p.z,'visibility':p.visibility} for p in points[0]]});index+=1
                if index>300000:raise ValueError('Video exceeds 300000 frames; split it into clips')
    finally:video.release()
    return {'version':1,'coordinate_space':'mediapipe_world','frames':frames,'provenance':{'video':str(source),'video_sha256':digest(source),'model':str(model),'model_sha256':digest(model)}}

def capture(source,output,model=None,fps=30,overwrite=False,preview=False,emit=print,corrections=None):
    source=Path(source).resolve();output=Path(output).resolve()
    if output.suffix.lower()!='.hkx':raise ValueError('Capture output must be .hkx')
    if source==output:raise ValueError('Output must not overwrite the source')
    if output.exists() and not overwrite:raise ValueError('Output already exists; choose another path or use --overwrite')
    raw=json.loads(source.read_text(encoding='utf-8-sig')) if source.suffix.lower()=='.json' else from_video(source,model)
    raw=resample(validate(raw),fps);processed=clean(raw);config=load_config()
    import uuid
    work=output.parent/(output.stem+'-capture-'+uuid.uuid4().hex[:8]);work.mkdir(parents=True)
    joint_file=work/'joints.json';write(joint_file,json.dumps(processed,allow_nan=False).encode());fbx=work/'capture.fbx'
    run_tool([config['blender'],'--background','--factory-startup','--python-exit-code','1','--python',ROOT/'blender_capture_rig.py','--',joint_file,fbx],work,'capture-rig',emit)
    convert(fbx,output,'human_third',overwrite,motion='in_place',retarget=False,emit=emit,corrections=corrections)
    from quality import analyze
    quality=analyze(output,'human_third',False)
    report={'source':str(source),'source_sha256':digest(source),'output':str(output),'output_sha256':digest(output),'work':str(work),
        'before':metrics(raw),'after':metrics(processed),'quality':quality,'rig':json.loads((work/'capture.rig.json').read_text()),
        'scope':'Idle/gesture capture candidate; fingers keep reference pose, roll inferred conservatively, no global translation recovered','gameplay_verified':False}
    if preview:
        from preview import build_preview
        report['preview']=str(build_preview(output,work/'preview',emit=emit))
    path=output.with_suffix('.capture.json');write(path,json.dumps(report,indent=2,allow_nan=False).encode());report['report']=str(path);return report
