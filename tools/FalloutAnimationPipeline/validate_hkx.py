"""Validate actual FO4 64-bit HKX animation using locally installed PyNifly reader.
No files are changed. Source parser path is configurable via PYNIFLY_ANIM_READER.
"""
import importlib.util,sys,os,pathlib,struct,json,math,hashlib
DEFAULT_READER=pathlib.Path(r'D:\SteamLibrary\steamapps\common\Fallout 4\Tools\BlenderAutoCollision\reference\pynifly-29.1.0\io_scene_nifly\hkx\anim_fo4.py')
def load_reader(reader_path=None):
    configured=DEFAULT_READER;config=pathlib.Path(__file__).with_name('config.json')
    if config.is_file():configured=json.loads(config.read_text(encoding='utf-8-sig')).get('pynifly_reader',configured)
    reader=pathlib.Path(reader_path or os.environ.get('PYNIFLY_ANIM_READER',str(configured)))
    spec=importlib.util.spec_from_file_location('_fo4_pipeline_anim_reader',reader);m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m);return m

def validate(path,expected_bones,reader_path=None,skeleton_name='Root'):
    path=pathlib.Path(path);names=list(expected_bones);result=dict(path=str(path),valid=False,errors=[],warnings=[],expected_bone_count=len(names))
    try:
        raw=path.read_bytes();result.update(size=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        if len(raw)<80:raise ValueError('Truncated Havok header')
        if raw[:8]!=bytes.fromhex('57e0e05710c0c010'):raise ValueError('Not a Havok packfile')
        version=struct.unpack_from('<I',raw,12)[0];contents=raw[40:56].split(b'\0')[0].decode('ascii',errors='replace')
        result.update(packfile_version=version,pointer_size=raw[16],little_endian=raw[17],contents_version=contents)
        if version!=11 or contents!='hk_2014.1.0-r1' or raw[16]!=8 or raw[17]!=1:raise ValueError('Expected little-endian64-bit hk_2014.1.0-r1 version11')
        m=load_reader(reader_path);sections=m._parse_hkx_sections(raw)
        for name,sec in sections.items():
            bounds=[sec[k] for k in ['offset','data1','data2','data3','exports','end']]
            if not all(0<=x<=len(raw) for x in bounds) or bounds!=sorted(bounds):raise ValueError('Invalid section bounds: '+name)
        data_sec=sections['__data__'];classes=m._parse_virtual_fixups(raw,data_sec,sections['__classnames__']['offset'])
        result['classes']=[c for _,c in classes]
        if sum(c=='hkaSplineCompressedAnimation' for _,c in classes)!=1:raise ValueError('Expected exactly one spline animation')
        if sum(c=='hkaAnimationBinding' for _,c in classes)!=1:raise ValueError('Expected exactly one animation binding')
        a=m.load_fo4_animation(str(path))
        # The upstream reader currently leaves binary blend_hint at its default; inspect the actual binding struct.
        binding_rel=next(rel for rel,c in classes if c=='hkaAnimationBinding')
        anim_rel=next(rel for rel,c in classes if c=='hkaSplineCompressedAnimation')
        a.blend_hint=struct.unpack_from('<I',raw,data_sec['offset']+binding_rel+0x50)[0]
        float_tracks=struct.unpack_from('<I',raw,data_sec['offset']+anim_rel+0x1c)[0]
        result['num_float_tracks']=float_tracks
        if float_tracks:result['errors'].append('Float tracks are outside the initial pipeline validation scope')
        result.update(duration=a.duration,num_frames=a.num_frames,num_tracks=a.num_tracks,num_blocks=a.num_blocks,fps=1/a.frame_duration if a.frame_duration else None,binding_indices=a.track_to_bone_indices,original_skeleton_name=a.original_skeleton_name,blend_hint=a.blend_hint,track_names=a.bone_names,annotation_count=len(a.annotations),annotations=[dict(time=x.time,text=x.text) for x in a.annotations])
        if a.bone_names!=names:result['errors'].append('Annotation track names/order differ from exact skeleton profile')
        if a.original_skeleton_name!=skeleton_name:result['errors'].append('Skeleton binding name differs from profile root: '+skeleton_name)
        if a.blend_hint!=0:result['errors'].append('Additive animation is outside the initial in-place pipeline scope')
        if a.num_tracks!=len(names):result['errors'].append('Track count differs from exact skeleton profile')
        if a.track_to_bone_indices!=list(range(len(names))):result['errors'].append('Binding indices differ from exact complete skeleton profile')
        if a.num_frames<2 or not math.isfinite(a.duration) or a.duration<=0:result['errors'].append('Animation has no positive duration with at least2frames')
        if len(a.tracks)!=a.num_tracks:result['errors'].append('Decoded track count mismatch')
        nonfinite=[];motion=[];nonunit_scale=[]
        for index,t in enumerate(a.tracks):
            for channel,values,width in [('translations',t.translations,3),('rotations',t.rotations,4),('scales',t.scales,3)]:
                if len(values)!=a.num_frames:result['errors'].append(f'Track{index} {channel} framecount mismatch')
                for frame,value in enumerate(values):
                    if len(value)!=width or not all(math.isfinite(v) for v in value):nonfinite.append([index,frame,channel])
            if any(abs(v-1)>1e-3 for s in t.scales for v in s):nonunit_scale.append(index)
            varying=[]
            for channel,values in [('translation',t.translations),('rotation',t.rotations),('scale',t.scales)]:
                if values and any(max(abs(v[j]-values[0][j]) for j in range(len(v)))>1e-5 for v in values[1:]):varying.append(channel)
            if varying:motion.append(dict(index=index,bone=names[index] if index<len(names) else '',channels=varying))
        result.update(nonfinite_count=len(nonfinite),nonfinite=nonfinite[:30],animated_track_count=len(motion),animated_tracks=motion,nonunit_scale_tracks=nonunit_scale)
        if nonfinite:result['errors'].append('Decoded samples contain nonfinite values')
        if not motion:result['warnings'].append('All decoded samples are static; source motion parity must be checked')
        if nonunit_scale:result['warnings'].append('Decoded samples contain nonunit scale')
        result['valid']=not result['errors']
    except Exception as exc:result['errors'].append(type(exc).__name__+': '+str(exc))
    return result
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('path');p.add_argument('--bones',required=True);p.add_argument('--output');args=p.parse_args()
    ref=json.loads(pathlib.Path(args.bones).read_text());report=validate(args.path,ref['bones'] if isinstance(ref,dict) else ref)
    if args.output:pathlib.Path(args.output).write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2));raise SystemExit(0 if report['valid'] else 1)
