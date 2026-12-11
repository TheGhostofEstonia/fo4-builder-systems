"""Validate, back up and install only this dependent train-demo plugin and assets."""
from pathlib import Path
import hashlib,json,shutil,time,uuid
from validate_demo import validate

HERE=Path(__file__).resolve().parent;GAME=HERE.parents[1]
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def install():
    validation=validate()
    manifest=json.loads((HERE/'staging/manifest.json').read_text())
    master=GAME/'Data/FAPAnimationLab.esp'
    if digest(master)!=manifest['master_plugin_sha256']:
        raise RuntimeError('Lab master changed since the build; rebuild and validate before installing')
    pairs=[(HERE/'staging/FAPTrainDemo.esp',GAME/'Data/FAPTrainDemo.esp')]
    pairs.extend((p,GAME/'Data/Meshes/FAPTrainDemo'/p.name) for p in (HERE/'assets').glob('*.nif'))
    for name in ('FAPTrainController','FAPTrainSwitch'):
        pairs.extend(((HERE/'staging'/(name+'.pex'),GAME/'Data/Scripts'/(name+'.pex')),
                      (HERE/(name+'.psc'),GAME/'Data/Scripts/Source/User'/(name+'.psc'))))
    if any(not a.is_file() for a,b in pairs):raise FileNotFoundError('Incomplete staging')
    backup=HERE/'backups'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]);backup.mkdir(parents=True)
    result=[]
    for i,(source,target) in enumerate(pairs):
        previous=None
        if target.exists():
            previous=backup/(str(i)+'-'+target.name);shutil.copy2(target,previous)
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
        assert digest(source)==digest(target)
        result.append({'path':str(target),'sha256':digest(target),'previous_backup':str(previous) if previous else None})
    for filename,line in (('Plugins.txt','*FAPTrainDemo.esp'),('loadorder.txt','FAPTrainDemo.esp')):
        path=Path.home()/'AppData/Local/Fallout4'/filename
        raw=path.read_bytes();shutil.copy2(path,backup/filename)
        lines=raw.decode('utf-8-sig').splitlines()
        assert any(s.lstrip('*').lower()=='fapanimationlab.esp' for s in lines)
        matches=[i for i,s in enumerate(lines) if s.lstrip('*').lower()=='faptraindemo.esp']
        if matches:lines[matches[0]]=line
        else:lines.append(line)
        path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    assert digest(master)==manifest['master_plugin_sha256']
    receipt={'files':result,'backup':str(backup),'coc':'coc FAPtraintest',
        'lab_master_preserved':True,'runtime_playback_verified':False,
        'validation_file':str(HERE/'validation.json')}
    (HERE/'installation.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps({'installed_files':len(result),'backup':str(backup),'master_preserved':True,'coc':receipt['coc']},indent=2))
    return receipt
if __name__=='__main__':install()
