"""Small, recoverable file transactions. Rollback never overwrites later edits."""
from pathlib import Path
import hashlib,json,os,shutil,time,uuid

ROOT=Path(__file__).resolve().parent
def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:temp.write_bytes(data);os.replace(temp,path)
    finally:temp.unlink(missing_ok=True)

def transact(changes,history=None,label='install'):
    """changes maps exact absolute destinations to complete desired bytes."""
    changes={Path(p).resolve():data for p,data in changes.items()}
    if not changes or any(not isinstance(v,bytes) for v in changes.values()):raise ValueError('Expected destination/bytes changes')
    run=Path(history or ROOT/'install-history')/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8])
    run.mkdir(parents=True);manifest={'label':label,'state':'preparing','files':[]}
    for i,(path,data) in enumerate(changes.items()):
        old=path.read_bytes() if path.exists() else None
        backup=run/(str(i)+'.before')
        if old is not None:backup.write_bytes(old)
        manifest['files'].append({'path':str(path),'before':str(backup) if old is not None else None,
            'before_sha256':hashlib.sha256(old).hexdigest() if old is not None else None,
            'after_sha256':hashlib.sha256(data).hexdigest()})
    receipt=run/'receipt.json'
    def save():write(receipt,json.dumps(manifest,indent=2).encode())
    save()
    try:
        manifest['state']='applying';save()
        for path,data in changes.items():write(path,data)
        for item in manifest['files']:
            if digest(item['path'])!=item['after_sha256']:raise IOError('Installation hash mismatch')
        manifest['state']='installed';save()
    except BaseException:
        for item in reversed(manifest['files']):
            path=Path(item['path'])
            if item['before']:write(path,Path(item['before']).read_bytes())
            else:path.unlink(missing_ok=True)
        manifest['state']='reverted-after-failure';save();raise
    return {'receipt':str(receipt),**manifest}

def rollback(receipt):
    receipt=Path(receipt);data=json.loads(receipt.read_text())
    if data['state'] not in ('installed','applying','preparing'):raise ValueError('This transaction is not active')
    for item in data['files']:
        path=Path(item['path']);current=digest(path) if path.exists() else None
        if current not in (item['after_sha256'],item['before_sha256']):
            raise ValueError('Refusing to replace a file edited after installation: '+str(path))
        if item['before'] and digest(item['before'])!=item['before_sha256']:
            raise ValueError('Backup integrity check failed: '+item['before'])
    for item in reversed(data['files']):
        path=Path(item['path'])
        if item['before']:write(path,Path(item['before']).read_bytes())
        else:path.unlink(missing_ok=True)
    data['state']='rolled-back';write(receipt,json.dumps(data,indent=2).encode());return data

def enabled_lists(local,plugin,masters=()):
    changes={}
    for name,prefix in (('Plugins.txt','*'),('loadorder.txt','')):
        path=Path(local)/name;raw=path.read_bytes() if path.exists() else b''
        lines=raw.decode('utf-8-sig').splitlines()
        for master in masters:
            if master.lower()=='fallout4.esm':continue
            if not any(s.lstrip('*').lower()==master.lower() and (name!='Plugins.txt' or s.startswith('*')) for s in lines):
                raise ValueError('Enable the required master first: '+master)
        # Appending also puts the dependent plugin after its masters.
        lines=[s for s in lines if s.lstrip('*').lower()!=plugin.lower()]
        lines.append(prefix+plugin)
        changes[path]=('\r\n'.join(lines)+'\r\n').encode('utf-8')
    return changes
