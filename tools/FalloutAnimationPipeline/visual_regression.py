"""Repeatable exported-skin contact sheets and per-pixel regression evidence."""
from pathlib import Path
import argparse,json,subprocess,sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from installation import digest,write
from pipeline import ROOT,load_config

def compare(before,after,output,frames=(1,30,60),threshold=.02):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=True)
    if not 0<=threshold<=1:raise ValueError('Pixel threshold must be 0..1')
    args=[load_config()['blender'],'--background','--factory-startup','--python-exit-code','1',
          '--python',str(ROOT/'visual_regression.py'),'--','--inside-blender','--before',str(Path(before).resolve()),
          '--after',str(Path(after).resolve()),'--output',str(output),'--frames',','.join(map(str,frames)),'--threshold',str(threshold)]
    with (output/'render.log').open('w') as log:result=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=600)
    if result.returncode:raise RuntimeError('Visual regression failed: '+str(output/'render.log'))
    return json.loads((output/'visual-comparison.json').read_text())

def render(args):
    import bpy,array
    output=Path(args.output);frames=[int(v) for v in args.frames.split(',')]
    if not frames or len(frames)>24:raise ValueError('Choose 1–24 frames')
    paths={};hashes={}
    for label,source in (('before',args.before),('after',args.after)):
        source=Path(source).resolve();hashes[label]=digest(source)
        bpy.ops.wm.open_mainfile(filepath=str(source));scene=bpy.context.scene
        if not scene.camera:raise ValueError('Preview needs a saved camera')
        for frame in frames:
            if not scene.frame_start<=frame<=scene.frame_end:raise ValueError('Comparison frame outside preview range')
            scene.frame_set(frame);scene.render.resolution_x=640;scene.render.resolution_y=640;scene.render.resolution_percentage=100
            scene.render.image_settings.file_format='PNG';scene.render.filepath=str(output/(label+'-'+str(frame)+'.png'))
            bpy.ops.render.render(write_still=True);paths[(label,frame)]=scene.render.filepath
    results=[]
    for frame in frames:
        images=[bpy.data.images.load(paths[(label,frame)],check_existing=False) for label in ('before','after')]
        if tuple(images[0].size)!=tuple(images[1].size):raise ValueError('Render dimensions differ')
        pixels=[]
        for image in images:
            values=array.array('f',[0])*len(image.pixels);image.pixels.foreach_get(values);pixels.append(values)
        squared=changed=0;count=len(pixels[0])//4
        for i in range(0,len(pixels[0]),4):
            delta=max(abs(pixels[0][i+j]-pixels[1][i+j]) for j in range(3));changed+=delta>args.threshold
            squared+=sum((pixels[0][i+j]-pixels[1][i+j])**2 for j in range(3))
        results.append({'frame':frame,'rgb_rms':(squared/(count*3))**.5,'changed_pixel_fraction':changed/count,
                        'before':paths[('before',frame)],'after':paths[('after',frame)]})
        for image in images:bpy.data.images.remove(image)
    report={'source_sha256':hashes,'frames':results,'threshold':args.threshold,
            'scope':'Pixel-change evidence under saved preview cameras; changes can be intentional and do not diagnose contact or visual correctness',
            'gameplay_verified':False}
    write(output/'visual-comparison.json',json.dumps(report,indent=2).encode());return report

if __name__=='__main__':
    inside='--inside-blender' in sys.argv
    p=argparse.ArgumentParser();p.add_argument('--inside-blender',action='store_true');p.add_argument('--before',required=True)
    p.add_argument('--after',required=True);p.add_argument('--output',required=True);p.add_argument('--frames',default='1,30,60');p.add_argument('--threshold',type=float,default=.02)
    a=p.parse_args(sys.argv[sys.argv.index('--')+1:] if inside else None)
    print(json.dumps(render(a) if inside else compare(a.before,a.after,a.output,[int(v) for v in a.frames.split(',')],a.threshold),indent=2))
