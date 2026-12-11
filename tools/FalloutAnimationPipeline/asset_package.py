"""Dependency-audited Data packages and reversible installation."""
from pathlib import Path,PureWindowsPath
import argparse,json,re,zipfile,struct,os
from installation import digest,transact,write
from pipeline import game_directory

SAFE_EXT={'.esp','.esl','.esm','.nif','.hkx','.bgsm','.bgem','.dds','.pex','.psc','.txt','.json','.tri','.wav','.xwm','.fuz','.lip','.ssf'}

def script_dependencies(raw):
    version,fmt,count=struct.unpack_from('<HHH',raw);pos=6;names=[]
    if version not in (5,6) or fmt!=2:raise ValueError('Unsupported VMAD header for dependency scanning')
    def string():
        nonlocal pos
        length=struct.unpack_from('<H',raw,pos)[0];pos+=2;value=raw[pos:pos+length].decode();pos+=length
        if pos>len(raw):raise ValueError('Truncated VMAD')
        return value
    def skip(kind):
        nonlocal pos
        if kind in (1,3,4,5):pos+={1:8,3:4,4:4,5:1}[kind]
        elif kind==2:string()
        elif 11<=kind<=15:
            count=struct.unpack_from('<I',raw,pos)[0];pos+=4
            for _ in range(count):skip(kind-10)
        else:raise ValueError('Unsupported VMAD property type in dependency scanner: '+str(kind))
        if pos>len(raw):raise ValueError('Truncated VMAD property')
    for _ in range(count):
        names.append('Scripts/'+string()+'.pex');pos+=1;properties=struct.unpack_from('<H',raw,pos)[0];pos+=2
        for _ in range(properties):string();kind=raw[pos];pos+=2;skip(kind)
    return names

def relative(value):
    p=PureWindowsPath(value)
    if not value or p.drive or p.root or p.is_absolute() or '..' in p.parts or ':' in value or p.suffix.lower() not in SAFE_EXT:
        raise ValueError('Unsafe package path: '+value)
    return Path(*p.parts)

def _archive_available(path,wanted):
    """Read a complete validated BA2 name table, without extracting payloads."""
    with Path(path).open('rb') as stream:
        before=os.fstat(stream.fileno());header=stream.read(24)
        if len(header)!=24:raise ValueError('Truncated BA2 header')
        magic,version,kind,count,offset=struct.unpack('<4sI4sIQ',header)
        if magic!=b'BTDX' or version not in (1,7,8) or kind not in (b'GNRL',b'DX10'):raise ValueError('Unsupported Fallout 4 BA2 name table')
        if count>2000000 or offset<24 or offset>before.st_size or count>(before.st_size-offset)//3:raise ValueError('Invalid BA2 name table bounds')
        stream.seek(offset);found=set();consumed=0
        for _ in range(count):
            raw=stream.read(2)
            if len(raw)!=2:raise ValueError('Truncated BA2 name length')
            length=struct.unpack('<H',raw)[0];consumed+=2+length
            if not 0<length<=4096 or consumed>128*1024*1024 or stream.tell()+length>before.st_size:raise ValueError('Invalid BA2 name length')
            raw=stream.read(length)
            try:name=raw.decode('utf-8')
            except UnicodeDecodeError as error:raise ValueError('Invalid BA2 UTF-8 name') from error
            parts=PureWindowsPath(name)
            if not name or not parts.parts or parts.drive or parts.root or '..' in parts.parts or ':' in name or any(ord(c)<32 for c in name):raise ValueError('Unsafe BA2 asset name')
            normalized=Path(*parts.parts).as_posix().lower()
            if normalized in wanted:found.add(normalized)
        after=os.fstat(stream.fileno())
        if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):raise ValueError('BA2 changed while reading names')
        return found

def missing_dependencies(names,game_data=None):
    """Missing normalized paths in loose Data or FO4 GNRL/DX10 name tables.

    Invalid/unreadable archives supply no availability evidence. Finding a name
    establishes presence only; it does not validate/decompress the asset payload.
    """
    data=Path(game_data or game_directory()/'Data').resolve();requested={}
    for value in names:
        rel=relative(value);name=rel.as_posix();requested.setdefault(name.lower(),name)
        if len(requested)>100000:raise ValueError('Dependency request exceeds 100000 unique paths')
    pending=set(requested)
    for name in tuple(pending):
        candidate=(data/relative(requested[name])).resolve()
        if candidate.is_relative_to(data) and candidate.is_file():pending.remove(name)
    if pending:
        for archive in sorted(data.glob('*.ba2')):
            try:found=_archive_available(archive,pending)
            except (OSError,ValueError,struct.error):continue
            pending.difference_update(found)
            if not pending:break
    return sorted((requested[name] for name in pending),key=str.lower)

def _record_path(data,extensions,*,field):
    """A typed, NUL-terminated asset string; FormIDs never reach this decoder."""
    if data==b'\0':return None
    if not data.endswith(b'\0') or b'\0' in data[:-1]:raise ValueError('Malformed asset string: '+field)
    try:name=data[:-1].decode('utf-8')
    except UnicodeDecodeError as error:raise ValueError('Invalid UTF-8 asset string: '+field) from error
    name=name.replace('\\','/')
    if PureWindowsPath(name).suffix.lower() not in extensions:raise ValueError('Unexpected asset type: '+field)
    if not name.lower().startswith('meshes/'):name='Meshes/'+name
    relative(name)
    return name

def record_references(record):
    """Signature/context aware model dependencies for the supported FO4 records."""
    result=set();body=False
    for sig,data in record.subs():
        field=record.signature.decode('ascii',errors='replace')+'.'+sig.decode('ascii',errors='replace')
        if sig==b'MAST':
            if not data.endswith(b'\0') or b'\0' in data[:-1]:raise ValueError('Malformed master name')
            name=data[:-1].decode('utf-8');relative(name);result.add(name)
        elif sig==b'VMAD':result.update(script_dependencies(data))
        elif record.signature==b'RACE':
            if sig==b'NAM3':body=True
            elif sig==b'NAM4':body=False
            elif sig==b'ANAM':
                name=_record_path(data,{'.nif'},field=field)
                if name:result.add(name)
            elif sig==b'MODL' and body:
                name=_record_path(data,{'.hkx'},field=field+' (body project)')
                if name:result.add(name)
        elif record.signature in (b'ARMO',b'ARMA') and sig==b'MODL':
            # ARMO: Armor Addon FormID; ARMA: additional Race FormID.
            if len(data)!=4:raise ValueError('Malformed FormID: '+field)
        elif ((record.signature==b'ARMO' and sig in (b'MOD2',b'MOD4')) or
              (record.signature==b'ARMA' and sig in (b'MOD2',b'MOD3',b'MOD4',b'MOD5'))):
            name=_record_path(data,{'.nif'},field=field)
            if name:result.add(name)
        elif record.signature not in (b'RACE',b'ARMO',b'ARMA') and sig in (b'MODL',b'MOD2',b'MOD3',b'MOD4'):
            # Other records retain conservative model discovery only when bytes
            # actually have an asset suffix. An unknown binary field is not text.
            if re.search(rb'\.(?:nif|hkx)\x00$',data,re.I):
                name=_record_path(data,{'.nif','.hkx'},field=field)
                if name:result.add(name)
    return result

def references(path):
    """Conservative binary-string dependencies; unresolved findings block release."""
    raw=Path(path).read_bytes();result=set()
    # Bethesda stores texture/material/model names as length-prefixed C strings.
    # Only complete asset suffixes are considered; arbitrary readable text is not.
    for match in re.finditer(rb'[A-Za-z0-9_][A-Za-z0-9_ .\\/\-]{1,239}\.(?:dds|bgsm|bgem|nif|hkx|tri|wav|xwm|fuz|lip|ssf)\x00',raw,re.I):
        text=match.group()[:-1].decode('ascii').replace('\\','/')
        prefix=next((root for root in ('Textures/','Materials/','Meshes/','Sound/','Music/') if text.lower().startswith(root.lower())),None)
        if prefix:result.add(text)
    if Path(path).suffix.lower()=='.nif':
        # FO4 segmentFile strings can be length-prefixed without a trailing NUL.
        # Accept only a complete Meshes path whose preceding 16/32-bit length
        # matches the exact bytes, as observed in the donor segmented NIFs.
        for match in re.finditer(rb'Meshes[\\/][A-Za-z0-9_ .\\/\-]{1,239}\.ssf',raw,re.I):
            start=match.start();length=len(match.group())
            if ((start>=2 and struct.unpack_from('<H',raw,start-2)[0]==length) or
                (start>=4 and struct.unpack_from('<I',raw,start-4)[0]==length)):
                name=match.group().decode('ascii').replace('\\','/');relative(name);result.add(name)
    if Path(path).suffix.lower() in ('.esp','.esm','.esl'):
        from game_test.plugin_records import records
        for r in records(path):
            result.update(record_references(r))
    return result

def stage(spec_path,output):
    spec_path=Path(spec_path).resolve();spec=json.loads(spec_path.read_text(encoding='utf-8-sig'))
    root=(spec_path.parent/spec['data_root']).resolve();output=Path(output).resolve()
    if not root.is_dir():raise ValueError('Package data_root is missing')
    if output.is_relative_to(root):raise ValueError('Package output must be outside data_root')
    files={};declared={v.lower():v for v in spec.get('external_dependencies',[])}
    for item in declared:relative(item)
    for value in spec['files']:
        rel=relative(value);p=(root/rel).resolve()
        if not p.is_relative_to(root) or not p.is_file():raise ValueError('Package file missing/escaped: '+value)
        if rel.as_posix().lower() in files:raise ValueError('Duplicate package destination')
        files[rel.as_posix().lower()]={'relative':rel.as_posix(),'source':str(p),'sha256':digest(p)}
    if not files:raise ValueError('Package is empty')
    unresolved={}
    for item in files.values():
        missing=[v for v in references(item['source']) if v.lower() not in files and v.lower() not in declared]
        if missing:unresolved[item['relative']]=sorted(missing)
    if unresolved:raise ValueError('Unresolved package dependencies: '+json.dumps(unresolved))
    output.mkdir(parents=True,exist_ok=True);archive=output/'mod.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for item in files.values():
            if digest(item['source'])!=item['sha256']:raise ValueError('Package source changed')
            z.write(item['source'],'Data/'+item['relative'])
    with zipfile.ZipFile(archive) as z:
        if z.testzip():raise ValueError('ZIP integrity failure')
    report={'version':1,'archive':str(archive),'archive_sha256':digest(archive),'files':list(files.values()),
            'external_dependencies':list(declared.values()),'dependency_scan':'Binary string scan plus ESP masters/models; not exhaustive semantic resolution',
            'gameplay_verified':False}
    path=output/'package.json';write(path,json.dumps(report,indent=2).encode());return {'report':str(path),**report}

def install(report_path,game=None):
    from test_session import running_games
    if running_games():raise RuntimeError('Close Fallout 4 before installing')
    game=Path(game or game_directory()).resolve();report=json.loads(Path(report_path).read_text());data=game/'Data'
    if digest(report['archive'])!=report['archive_sha256']:raise ValueError('Package archive changed')
    registry=game/'Tools/FAPPackageRegistry'/(__import__('hashlib').sha256(str(Path(report_path).resolve()).encode()).hexdigest()+'.json')
    old=json.loads(registry.read_text()) if registry.exists() else {};changes={};identities=dict(old)
    with zipfile.ZipFile(report['archive']) as archive:
        for item in report['files']:
            rel=relative(item['relative']);target=(data/rel).resolve()
            if not target.is_relative_to(data.resolve()):raise ValueError('Package target escapes Data')
            raw=archive.read('Data/'+rel.as_posix());sha=__import__('hashlib').sha256(raw).hexdigest()
            if sha!=item['sha256']:raise ValueError('Packaged file hash mismatch')
            if target.exists() and digest(target) not in (sha,old.get(str(target))):raise ValueError('Unowned or edited installed asset: '+str(target))
            changes[target]=raw;identities[str(target)]=sha
    changes[registry]=json.dumps(identities,indent=2).encode()
    return transact(changes,label='Install asset package',history=game/'Tools/FAPPackageHistory')

if __name__=='__main__':
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='command',required=True)
    s=sub.add_parser('stage');s.add_argument('spec');s.add_argument('output')
    s=sub.add_parser('install');s.add_argument('report');a=p.parse_args()
    print(json.dumps(stage(a.spec,a.output) if a.command=='stage' else install(a.report),indent=2))
