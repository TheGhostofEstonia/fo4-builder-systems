"""Install the pack in a Texture Workshop add-on folder. Safe to run again."""
import argparse, json, os, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent
NOTES={'RadialPadVeins':'Fan-shaped branching ribs for waxy round pads.',
       'PetalSilk':'Fine longitudinal folds across a flower petal.',
       'PinnateLeafVeins':'A midrib with curved lateral branches for broad leaves.'}
def install(addon):
    assets=addon/'assets'
    manifest=assets/'stencils/manifest.json'
    data=json.loads(manifest.read_text(encoding='utf-8'))
    shutil.copytree(ROOT/'materials',assets/'custom/PondBotanicals',dirs_exist_ok=True)
    records=data['stencils']
    for name,note in NOTES.items():
        filename='PondBotanicals_'+name+'.png'
        record=next((x for x in records if x['file']==filename),None)
        if record is None:
            record={'id':str(max(int(x['id']) for x in records)+1),'file':filename}
            records.append(record)
        record.update(name='Pond | '+name,geometry=note,category='Pond botanicals',
                      scale_hint='Scale to one leaf or petal.',orientation='Align the base with the petiole or petal base.',
                      directional=True,suggested_depth_m=.0002,spacing=25)
        shutil.copyfile(ROOT/'stencils'/(name+'.png'),manifest.parent/filename)
    data['count']=len(records)
    tmp=manifest.with_suffix('.pond.tmp')
    tmp.write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    os.replace(tmp,manifest)
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('addon',type=Path)
    install(parser.parse_args().addon)
