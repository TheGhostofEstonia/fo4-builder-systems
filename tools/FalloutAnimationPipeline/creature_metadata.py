"""Generate and inspect creature animation metadata in an isolated native CK tree.

Copies mutable inputs, hard-links only installed vanilla BA2 archives, and never
writes live Data or changes activation. Shared HKX dependencies are extracted
loose because CK cannot read CERemake CEL4 archive chunks itself.
"""
from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import struct
import subprocess
import sys
import time
import tempfile
import xml.etree.ElementTree as ET

from asset_package import relative
from behavior_ck import RUNTIME_DLLS, archive_preflight
from installation import digest, write
from pipeline import game_directory
from game_test.plugin_records import records

HKX_REFERENCE = re.compile(rb'[A-Za-z0-9_ .\\/\-]+\.hkx(?=\x00)', re.I)
PERSISTENT_INDEX='Meshes/AnimTextData/AnimationOffsets/PersistantSubgraphInfoAndOffsetData.txt'


def _archive_inputs(game,emit):
    # Reuse CKWorldTools' stock-archive manifest and guarded lease. Those stock
    # backups are the existing editor compatibility layer for CEL4 game assets.
    owner=game/'Tools/CKWorldTools'
    if str(owner) not in sys.path:sys.path.append(str(owner))
    from lighting_lab.build_native_worker import ArchiveLease,sha256
    manifest=owner/'native/archive_manifest.h'
    entries=re.findall(r'\{L"([^"]+)","([0-9a-f]{64})","([0-9a-f]{64})","([0-9a-f]{64})"\}',manifest.read_text())
    if len(entries)!=18:raise ValueError('Unsupported CK stock archive manifest')
    known={name:(stock,receipt) for name,stock,active,receipt in entries}
    result=[]
    archives=sorted((game/'Data').glob('Fallout4 - *.ba2'))
    if (game/'Data/CreationKit - Textures.ba2').is_file():archives.append(game/'Data/CreationKit - Textures.ba2')
    for active in archives:
        source=active
        if active.name in known:
            stock,receipt=known[active.name];proof=game/'CERemake/repacked-v3'/(active.name+'.json')
            if digest(proof)!=receipt:raise ValueError('Stock archive repack receipt changed: '+active.name)
            source=game/'CERemake/backup'/active.name;expected=stock
        else:
            emit('Pinning unchanged CK archive '+active.name);expected=sha256(source)
        result.append(dict(source=str(source),destination='Data/'+active.name,sha256=expected))
    return result,ArchiveLease,dict(path=str(manifest),sha256=digest(manifest))


def _load(path, maximum=32 * 1024 * 1024):
    path=Path(path)
    if not 0<path.stat().st_size<=maximum:raise ValueError('Missing/oversized metadata JSON input')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def _key(value):
    parts=[]
    for part in str(value).replace('\\','/').split('/'):
        if part in ('','.'):continue
        if part=='..':
            if not parts:raise ValueError('HKX dependency escapes Meshes')
            parts.pop()
        elif ':' in part or any(ord(c)<32 for c in part):raise ValueError('Invalid HKX resource path')
        else:parts.append(part.lower())
    return '/'.join(parts)


def _resolve(reference, current, actor, available):
    ref=reference.replace('\\','/').strip();lower=ref.lower()
    if ref.startswith('/') or ':' in ref:raise ValueError('HKX dependency must be a resource path')
    if lower.startswith('data/'):ref=ref[5:];lower=ref.lower()
    if lower.startswith('meshes/'):ref=ref[7:];lower=ref.lower()
    current_actor='/'.join(PurePosixPath(current).parts[:2])
    candidates=[ref] if lower.startswith('actors/') else [current_actor+'/'+ref,actor+'/'+ref,str(PurePosixPath(current).parent/ref)]
    if '/' not in ref:candidates += [actor+'/behaviors/'+ref,actor+'/animations/'+ref,actor+'/'+ref]
    for candidate in candidates:
        try:key=_key(candidate)
        except ValueError:continue
        if key in available:return key
    raise ValueError('Unresolved shared HKX reference '+reference+' from '+current)


def _shared_dependencies(data, plugin, actor, emit):
    from ba2_assets import index
    from creature_registration import _asset
    game=game_directory();available={}
    for archive in ('Fallout4 - Animations.ba2','Fallout4 - Meshes.ba2'):
        for name in index(game/'Data'/archive):
            if name.startswith('meshes/') and name.endswith('.hkx'):available.setdefault(name[7:],None)
    for path in (data/'Meshes').rglob('*'):
        if path.is_file() and path.suffix.lower()=='.hkx':available[_key(path.relative_to(data/'Meshes'))]=path
    pending=list(name for name in available if name.startswith(actor+'/') and available[name] is not None)
    projects=[];subgraphs=[]
    for race in records(plugin,{b'RACE'}):
        for sig,raw in race.subs():
            if sig in (b'SGNM',b'MODL') and raw.lower().endswith(b'.hkx\0'):
                name=raw[:-1].decode('utf-8');key=_resolve(name,actor+'/project.hkx',actor,available)
                pending.append(key)
                (subgraphs if sig==b'SGNM' else projects).append(key)
    seen=set();extracted=[]
    while pending:
        name=pending.pop()
        if name in seen:continue
        if len(seen)>=2048:raise ValueError('Creature HKX dependency closure exceeds 2048 files')
        seen.add(name);path=available[name]
        if path is None:
            raw=_asset(name);path=data/'Meshes'/relative(name)
            write(path,raw);available[name]=path
            extracted.append(dict(path='Meshes/'+name,sha256=digest(path),bytes=len(raw)))
        else:raw=path.read_bytes()
        if len(raw)>128*1024*1024:raise ValueError('Oversized shared HKX dependency')
        for match in HKX_REFERENCE.findall(raw):
            reference=match.decode('ascii').strip()
            # Root containers may store their own source filename; self-links
            # resolve harmlessly and are bounded by the visited set.
            pending.append(_resolve(reference,name,actor,available))
    emit('Resolved '+str(len(seen))+' HKX files; extracted '+str(len(extracted))+' shared dependencies into sandbox')
    return dict(plugin=Path(plugin).name,projects=sorted(set(projects)),subgraphs=sorted(set(subgraphs)),files=sorted(seen),extracted=extracted)


def graph_contract(data,linkage,output):
    """Decode actual graph clip modes; native loop metadata differs from attacks."""
    from behavior_pipeline import tools_config,invoke
    tools=tools_config();output=Path(output);output.mkdir(parents=True,exist_ok=True);clips={};sources={}
    for i,name in enumerate(linkage['files']):
        if '/behaviors/' not in name:continue
        source=Path(data)/'Meshes'/relative(name);copy=output/(str(i)+'.hkx');write(copy,source.read_bytes())
        invoke([tools['java'],'-jar',tools['jar'],'unpack',copy.resolve()],output,'unpack-'+str(i))
        root=ET.parse(copy.with_suffix('.xml')).getroot();sources[name]=digest(source)
        for obj in root.iter('hkobject'):
            if obj.get('class')!='hkbClipGenerator':continue
            fields={p.get('name'):(p.text or '').strip() for p in obj.findall('hkparam')}
            value=fields.get('animationName','')
            if not value:continue
            filename=PureWindowsPath(value).with_suffix('.hkx').name.lower()
            clips.setdefault(filename,[]).append(dict(graph=name,mode=fields.get('mode'),name=fields.get('name')))
    return dict(clips=clips,sources=sources,tools={str(tools[k]):digest(tools[k]) for k in ('java','jar')})


def coverage(data, actor, authored, linkage, live_data=None):
    """Require exact new actor file paths plus graph/clip bindings, not exit0."""
    base=Path(data)/'Meshes/AnimTextData';actor_bytes=actor.replace('/','\\').lower().encode()+b'\\'
    outputs={};contents={};selected=set();graphs=set();file_rows=set();offsets=b''
    for path in base.rglob('*'):
        if not path.is_file() or not path.stat().st_size:continue
        if path.stat().st_size>64*1024*1024:raise ValueError('Oversized CK animation metadata output')
        rel=path.relative_to(data).as_posix();raw=path.read_bytes();normalized=raw.lower().replace(b'/',b'\\')
        contents[rel]=normalized;outputs[rel]=dict(sha256=digest(path),bytes=len(raw))
        if actor_bytes in normalized:
            selected.add(rel)
            if path.parent.name=='AnimationFileData':file_rows.update(normalized.replace(b'\r',b'').splitlines())
            if path.parent.name=='AnimationOffsets':
                offsets+=normalized
                graphs.update(m.decode('ascii') for m in re.findall(rb'actors\\[^\x00\n\r]+?\.hkx(?=\x00)',normalized[:2048]))
    # Include graph companions only for graph headers found in the new actor's
    # actual binding files. Do not copy all vanilla master metadata outputs.
    for rel,raw in contents.items():
        if any(graph.encode() in raw[:2048] for graph in graphs):selected.add(rel)
    # CK stores native looping generators in the file/speed/stance datasets;
    # finite attack offsets are emitted separately. Infer this from actual HKX
    # clip modes, retaining strict finite bindings for non-looping authored clips.
    contract=linkage.get('graph_contract');unreferenced=[];looping=[];required=[]
    for name in authored:
        clips=contract['clips'].get(PureWindowsPath(name).name.lower(),[]) if contract else None
        if clips==[]:unreferenced.append(name);continue
        required.append(name)
        if clips and any(c['mode']=='MODE_LOOPING' for c in clips):looping.append(name)
    expected=[(actor+'/'+name).replace('/','\\').lower().encode() for name in required]
    missing_files=[p.decode() for p in expected if p not in file_rows]
    missing_bindings=[p.decode() for name,p in zip(required,expected) if name not in looping and p.rsplit(b'.',1)[0]+b'\0' not in offsets]
    expected_graphs={p.replace('/','\\').lower() for p in linkage['subgraphs']}
    # Empty native furniture graphs still have valid zero-clip binding records.
    # Their headers identify the exact Race SGNM even without an animation path.
    for rel,raw in contents.items():
        if Path(rel).parent.name=='AnimationOffsets' and any(graph.encode()+b'\0' in raw[:2048] for graph in expected_graphs):selected.add(rel)
        if Path(rel).parent.name=='SyncAnimData' and linkage.get('plugin') and Path(rel).name.lower()=='resolvedsyncanimdata'+Path(linkage['plugin']).stem.lower()+'.txt':selected.add(rel)
    companion_names={Path(rel).name for rel in selected}
    for rel in outputs:
        if Path(rel).name in companion_names:selected.add(rel)
    speed_files=[rel for rel in selected if Path(rel).parent.name=='AnimationSpeedInfo']
    missing_loop_metadata=[]
    for name in looping:
        path=(actor+'/'+name).replace('/','\\').lower().encode()
        native_graphs={PureWindowsPath(c['graph']).stem.lower().encode() for c in contract['clips'][PureWindowsPath(name).name.lower()] if c['mode']=='MODE_LOOPING'}
        mapped=[rel for rel,raw in contents.items() if Path(rel).parent.name=='AnimationFileData' and path in raw.replace(b'\r',b'').splitlines()]
        if not any(any(graph in contents.get('Meshes/AnimTextData/AnimationSpeedInfo/'+Path(rel).name,b'') for graph in native_graphs) for rel in mapped):missing_loop_metadata.append(name)
    for rel in selected:
        if Path(rel).parent.name=='AnimationOffsets':graphs.update(m.decode('ascii') for m in re.findall(rb'actors\\[^\x00\n\r]+?\.hkx(?=\x00)',contents[rel][:2048]))
    bound_graphs=graphs & expected_graphs
    missing_graphs=sorted(expected_graphs-graphs)
    conflicts=[];selected_files={}
    for rel in sorted(selected):
        item=dict(outputs[rel]);current=Path(live_data)/relative(rel) if live_data else None
        item['existing_identical']=bool(current and current.is_file() and digest(current)==item['sha256'])
        item['existing_conflict']=bool(current and current.is_file() and not item['existing_identical'])
        if item['existing_conflict']:conflicts.append(rel)
        selected_files[rel]=item
    return dict(complete=bool(expected and linkage['projects'] and bound_graphs and selected_files) and not missing_files and not missing_bindings and not missing_loop_metadata and not missing_graphs,
        authored_clips=len(authored),required_referenced_clips=len(expected),unreferenced_authored_clips=unreferenced,
        native_looping_clips=looping,loop_speed_files=speed_files,missing_loop_metadata=missing_loop_metadata,
        missing_files=missing_files,missing_bindings=missing_bindings,
        project_paths=linkage['projects'],bound_subgraphs=sorted(bound_graphs),missing_subgraphs=missing_graphs,binding_graphs=sorted(graphs),
        selected_files=selected_files,all_outputs=outputs,existing_conflicts=conflicts,
        publishable=bool(selected_files) and not conflicts,
        note='Every authored clip must be listed under its new actor folder and bound to a native Race subgraph. Existing differing files require explicit resolution before publication.')


def _profile_before(output):
    local=Path(os.environ.get('LOCALAPPDATA',Path.home()/'AppData/Local'))/'Fallout4';result={}
    for name in ('Plugins.txt','loadorder.txt'):
        path=local/name;raw=path.read_bytes() if path.exists() else None
        result[path]=raw
        if raw is not None:write(output/'profile-before'/name,raw)
    return result


def _profile_restore(before,output):
    """Restore only owned CK startup side effects; keep both byte versions."""
    import hashlib
    from installation import transact
    changes={};report=[]
    for path,old in before.items():
        current=path.read_bytes() if path.exists() else None
        if current==old:continue
        if current is not None:write(output/'profile-after'/path.name,current)
        if old is not None:changes[path]=old
        elif current is not None:path.unlink()
        report.append(dict(path=str(path),before_sha256=hashlib.sha256(old).hexdigest() if old is not None else None,
                           ck_after_sha256=hashlib.sha256(current).hexdigest() if current is not None else None))
    if changes:transact(changes,output/'profile-history','restore-owned-CK-metadata-profile-side-effects')
    for path,old in before.items():
        if (path.read_bytes() if path.exists() else None)!=old:raise ValueError('CK profile restoration readback failed')
    return report


def persistent_keys(raw):
    """Decode bounded, unique canonical unsigned-64 metadata key filenames."""
    if not isinstance(raw,bytes) or not 0<len(raw)<=1024*1024:raise ValueError('Invalid native persistent-key index size')
    try:text=raw.decode('ascii').replace('\r\n','\n')
    except UnicodeError as error:raise ValueError('Persistent metadata keys must be ASCII') from error
    if any(ord(c)<32 and c!='\n' for c in text):raise ValueError('Persistent metadata keys require LF or CRLF line endings')
    values=text.split('\n')
    if values[-1]=='':values.pop()
    if not values or len(values)>100000 or len(values)!=len(set(values)):raise ValueError('Invalid native persistent-key index rows')
    for name in values:
        if not re.fullmatch(r'[0-9]{1,20}\.txt',name):raise ValueError('Invalid native persistent-key filename')
        number=int(name[:-4])
        if number>=1<<64 or str(number)+'.txt'!=name:raise ValueError('Persistent metadata key must be canonical uint64')
    return set(values)


def index_publication(data,coverage,output,live_data=None):
    """Union native persistent keys with all packed/loose variants; preserve keys."""
    from ba2_assets import read_asset
    destination=PERSISTENT_INDEX
    generated=Path(data)/destination
    if not generated.is_file():return None
    keys=persistent_keys
    original=generated.read_bytes();union=keys(original);sources=[dict(kind='native-generated',source=str(generated.resolve()),sha256=hashlib.sha256(original).hexdigest(),keys=len(union))]
    checked=archive_collisions(data,{destination:{'sha256':hashlib.sha256(original).hexdigest()}},live_data)
    if not checked['complete']:raise ValueError('Archive catalog scan was incomplete for the persistent index')
    for item in checked['collisions']:
        raw=read_asset(item['archive'],destination);values=keys(raw)
        if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise ValueError('Archived persistent index changed')
        union.update(values);sources.append(dict(kind='archive',source=item['archive'],sha256=item['sha256'],keys=len(values),all_keys_preserved=True))
    live=Path(live_data or game_directory()/'Data')/destination
    existing=digest(live) if live.is_file() else None
    if existing:
        values=keys(live.read_bytes());union.update(values);sources.append(dict(kind='current-loose',source=str(live.resolve()),sha256=existing,keys=len(values),all_keys_preserved=True))
    merged=('\n'.join(sorted(union,key=lambda name:int(name[:-4])))+'\n').encode('ascii')
    target=Path(output)/'persistent-index-merge.txt';write(target,merged)
    return dict(destination=destination,source=str(target.resolve()),sha256=digest(target),sources=sources,
                source_archives=len(checked['collisions']),catalogs_scanned=len(checked['archives']),keys=len(union),
                existing_loose_sha256=existing,preserves_existing_keys=True,merged_bytes=len(merged))


def archive_collisions(data,selected,live_data=None):
    """Check exact selected names in every installed BA2, including mod archives."""
    from ba2_assets import read_asset
    wanted={name.lower().encode('ascii'):name for name in selected};archives=[];collisions=[];errors=[]
    for archive in sorted(Path(live_data or game_directory()/'Data').glob('*.ba2')):
        try:
            with archive.open('rb') as stream:
                before=os.fstat(stream.fileno());raw=stream.read(24)
                if len(raw)!=24:raise ValueError('Truncated BA2 header')
                magic,version,kind,count,offset=struct.unpack('<4sI4sIQ',raw)
                if magic!=b'BTDX' or version not in (1,7,8) or kind not in (b'GNRL',b'DX10') or count>2_000_000 or not 24<=offset<=before.st_size:raise ValueError('Unsupported BA2 name table')
                stream.seek(offset);found=[];consumed=0
                for _ in range(count):
                    raw=stream.read(2)
                    if len(raw)!=2:raise ValueError('Truncated BA2 name length')
                    length=struct.unpack('<H',raw)[0];consumed+=length+2
                    if not 0<length<=4096 or consumed>128*1024*1024 or stream.tell()+length>before.st_size:raise ValueError('Invalid BA2 name bounds')
                    name=stream.read(length);key=name.lower().replace(b'\\',b'/')
                    if key in wanted:found.append((wanted[key],name.decode('ascii')))
                after=os.fstat(stream.fileno())
                if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):raise ValueError('BA2 changed during comparison')
            for name,member in found:
                raw=read_asset(archive,member);sha=hashlib.sha256(raw).hexdigest()
                collisions.append(dict(relative=name,archive=str(archive.resolve()),sha256=sha,identical=sha==selected[name]['sha256']))
            archives.append(dict(path=str(archive.resolve()),bytes=before.st_size,mtime_ns=before.st_mtime_ns,names=count))
        except (ValueError,OSError,UnicodeError,struct.error) as error:errors.append(dict(archive=str(archive.resolve()),error=str(error)))
    return dict(complete=bool(archives) and not errors,archives=archives,collisions=collisions,errors=errors,
                publishable=bool(archives) and not errors and all(item['identical'] for item in collisions))


def _generator_inputs(game):
    """Tools/code that define the native metadata generation and audit."""
    from behavior_pipeline import tools_config
    tools=tools_config();root=Path(__file__).resolve().parent
    paths=[root/name for name in ('creature_metadata.py','behavior_pipeline.py','behavior_xml.py','ba2_assets.py','installation.py')]
    paths += [Path(tools[name]) for name in ('java','jar')]
    paths += [game/'CreationKit.exe']+[game/name for name in RUNTIME_DLLS if (game/name).is_file()]
    return {str(path.resolve()):digest(path) for path in paths}


def generate(build_report,output,timeout=120,emit=print):
    if type(timeout) not in (int,float) or not 1<=timeout<=300:raise ValueError('Use a bounded CK timeout of1..300seconds')
    game=game_directory();source_report=Path(build_report).resolve() if isinstance(build_report,(str,Path)) else None
    build=_load(source_report) if source_report else dict(build_report)
    if not build.get('ok') or not build.get('registration',{}).get('appearance'):raise ValueError('Use a successful current creature build report')
    source=Path(build['directory']).resolve();source_data=source/'Data';output=Path(output).resolve()
    if output.exists():raise FileExistsError('Choose a new CK metadata output folder')
    if output.is_relative_to((game/'Data').resolve()) or source.is_relative_to(output) or output.is_relative_to(source):raise ValueError('Metadata sandbox must be separate from live Data and the immutable build')
    if output.drive.lower()!=game.drive.lower() or len(str(output))>125:raise ValueError('Use a short sandbox path on the game volume for BA2 hard links')
    inputs=dict(build['files'])
    if source_report:inputs[str(source_report)]=digest(source_report)
    for path,sha in inputs.items():
        if digest(path)!=sha:raise ValueError('Creature build input changed: '+path)
    plugin=Path(build['plugin']).resolve()
    if plugin.parent!=source_data or plugin.suffix.lower()!='.esp':raise ValueError('Expected the build Data creature ESP')
    reg=build['registration'];actor=_key(Path(reg['model']).parent.parent.relative_to(source_data/'Meshes'))
    authored=[row['path'] for row in reg['clone_files'] if row['status']=='authored' and row['path'].lower().startswith('animations/') and row['path'].lower().endswith('.hkx')]
    archives=archive_preflight();output.mkdir(parents=True);data=output/'Data';data.mkdir()
    report=dict(kind='creature_ck_metadata',version=1,source_report=str(source_report) if source_report else None,
        source_plugin=str(plugin),source_plugin_sha256=digest(plugin),inputs=inputs,work=str(output),actor=actor,
        archives=archives,generator_inputs=_generator_inputs(game),state='preparing',ck_verified=False,gameplay_verified=False,installed=False)
    write(output/'metadata.json',json.dumps(report,indent=2).encode())
    for path in [game/'CreationKit.exe']+[game/name for name in RUNTIME_DLLS if (game/name).is_file()]:shutil.copyfile(path,output/path.name)
    if (game/'steam_appid.txt').is_file():shutil.copyfile(game/'steam_appid.txt',output/'steam_appid.txt')
    ini=configparser.ConfigParser(interpolation=None,strict=False);ini.optionxform=str;ini.read(game/'CreationKit.ini')
    if not ini.has_section('General'):ini.add_section('General')
    for key,value in (('bUseMyGamesDirectory','0'),('SLocalMasterPath',str(data)+'\\'),('bAllowMultipleEditors','0')):ini.set('General',key,value)
    with (output/'CreationKit.ini').open('w') as stream:ini.write(stream)
    shutil.copyfile(game/'Data/Fallout4.esm',data/'Fallout4.esm')
    for path in source_data.rglob('*'):
        if path.is_file() and '.fap-creature-work' not in path.parts:
            target=data/path.relative_to(source_data);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
    report['linkage']=_shared_dependencies(data,data/plugin.name,actor,emit)
    report['linkage']['graph_contract']=graph_contract(data,report['linkage'],output/'graph-contract')
    archive_inputs,ArchiveLease,manifest=_archive_inputs(game,emit)
    report.update(archive_inputs=archive_inputs,stock_archive_manifest=manifest)
    report['command']=[str(output/'CreationKit.exe'),'-GenerateAnimInfo:'+plugin.name,'Data','Data','--speed','--stance']
    report['runtime']={path.name:digest(path) for path in output.iterdir() if path.is_file() and path.suffix.lower() in ('.exe','.dll','.ini')}
    startup=None
    if os.name=='nt':
        startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
    emit('Running native CK metadata generation in '+str(output))
    profile_before=_profile_before(output)
    with ArchiveLease(output,archive_inputs):
        with (output/'stdout.log').open('wb') as stdout,(output/'stderr.log').open('wb') as stderr:
            proc=subprocess.Popen(report['command'],cwd=output,stdout=stdout,stderr=stderr,startupinfo=startup)
            report.update(state='running',pid=proc.pid);write(output/'metadata.json',json.dumps(report,indent=2).encode())
            try:
                proc.wait(timeout=timeout);report.update(exit_code=proc.returncode,state='completed')
            except subprocess.TimeoutExpired:
                proc.kill();proc.wait(timeout=30);report.update(exit_code=proc.returncode,state='timed-out')
            finally:
                if proc.poll() is None:proc.kill();proc.wait(timeout=30)
                report['profile_side_effects_restored']=_profile_restore(profile_before,output)
    report['coverage']=coverage(data,actor,authored,report['linkage'],game/'Data')
    report['index_publication']=index_publication(data,report['coverage'],output,game/'Data')
    if report['index_publication']:
        index=report['index_publication'];shutil.copyfile(data/index['destination'],output/'persistent-index-native-original.txt')
        shutil.copyfile(index['source'],data/index['destination']);index['source']=str((data/index['destination']).resolve())
        report['coverage']['selected_files'][index['destination']]=dict(sha256=index['sha256'],bytes=Path(index['source']).stat().st_size,
            source=index['source'],existing_identical=False,existing_conflict=False,preserving_index_publication=True)
    report['source_unchanged']=all(digest(path)==sha for path,sha in inputs.items()) and report['generator_inputs']==_generator_inputs(game)
    report['ck_verified']=report['state']=='completed' and report['exit_code']==0 and report['coverage']['complete'] and report['source_unchanged']
    report['state']='validated-metadata' if report['ck_verified'] else 'failed-validation' if report['state']=='completed' else report['state']
    report['selected_files']=report['coverage']['selected_files']
    report['archive_comparison']=archive_collisions(data,report['selected_files'],game/'Data')
    if report['index_publication']:
        from ba2_assets import read_asset
        index=report['index_publication'];keys=set(Path(index['source']).read_text().splitlines())
        for collision in report['archive_comparison']['collisions']:
            if collision['relative']==index['destination']:
                collision['preserved_by_index_union']=set(read_asset(collision['archive'],index['destination']).decode('ascii').splitlines()).issubset(keys)
        comparison=report['archive_comparison'];comparison['publishable']=comparison['complete'] and all(c['identical'] or c.get('preserved_by_index_union',False) for c in comparison['collisions'])
    report['publishable']=report['ck_verified'] and report['coverage']['publishable'] and report['archive_comparison']['publishable']
    write(output/'metadata.json',json.dumps(report,indent=2).encode());return report


def _metadata_relative(value):
    path=relative(value)
    if not path.is_relative_to(Path('Meshes/AnimTextData')) or path.suffix.lower()!='.txt':
        raise ValueError('Metadata publication accepts only Meshes/AnimTextData text assets')
    return path


def _checked_metadata(report_path,game):
    """Re-read the build, actual HKX dependencies and native metadata outputs."""
    from creature_project import latest
    report_path=Path(report_path).resolve();report=_load(report_path)
    if report.get('kind')!='creature_ck_metadata' or type(report.get('version'))is not int or report['version']!=1:
        raise ValueError('Unsupported creature metadata report')
    if not report.get('ck_verified') or report.get('exit_code')!=0 or report.get('state')!='validated-metadata':
        raise ValueError('Generate successful native CK animation metadata first')
    if report.get('generator_inputs')!=_generator_inputs(game):raise ValueError('Metadata tools/code changed; regenerate native CK metadata')
    source_report=Path(report['source_report']).resolve();build=_load(source_report)
    current=latest(build['project'])
    if Path(current['report']).resolve()!=source_report:raise ValueError('Metadata uses an older creature build')
    expected=dict(build['files']);expected[str(source_report)]=digest(source_report)
    if report['inputs']!=expected or any(digest(name)!=sha for name,sha in expected.items()):
        raise ValueError('Metadata source build changed')
    work=Path(report['work']).resolve();data=work/'Data';source_data=Path(build['directory']).resolve()/'Data'
    if work.is_relative_to((game/'Data').resolve()) or work.is_relative_to(Path(build['directory']).resolve()):raise ValueError('Metadata sandbox must be separate from live Data and the build')
    for name,sha in report['runtime'].items():
        path=(work/name).resolve()
        if path.parent!=work or digest(path)!=sha:raise ValueError('Native CK metadata runtime changed')
    plugin=Path(build['plugin']).resolve()
    if Path(report['source_plugin']).resolve()!=plugin or report['source_plugin_sha256']!=digest(plugin) or digest(data/plugin.name)!=digest(plugin):
        raise ValueError('Metadata uses a different creature plugin')
    actor=_key(Path(build['registration']['model']).parent.parent.relative_to(source_data/'Meshes'))
    if report['actor']!=actor:raise ValueError('Metadata actor resource path differs from its build')
    authored=[row['path'] for row in build['registration']['clone_files'] if row['status']=='authored'
        and row['path'].lower().startswith('animations/') and row['path'].lower().endswith('.hkx')]
    # Resolve the dependency closure from the immutable build, not caller-supplied
    # linkage flags. Scratch extraction never repairs a changed audit sandbox.
    with tempfile.TemporaryDirectory(prefix='fap-metadata-audit-') as tmp:
        scratch=Path(tmp);fresh=scratch/'Data';fresh.mkdir();shutil.copyfile(plugin,fresh/plugin.name)
        for source in source_data.rglob('*.hkx'):
            if '.fap-creature-work' in source.parts:continue
            rel=source.relative_to(source_data);target=fresh/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
        links=_shared_dependencies(fresh,fresh/plugin.name,actor,lambda _:None)
        links['graph_contract']=graph_contract(fresh,links,scratch/'graphs')
        for name in ('projects','subgraphs','files','graph_contract'):
            if links[name]!=report['linkage'][name]:raise ValueError('Metadata graph linkage changed: '+name)
        for name in links['files']:
            if digest(data/'Meshes'/relative(name))!=digest(fresh/'Meshes'/relative(name)):
                raise ValueError('Metadata sandbox HKX changed: '+name)
    checked=coverage(data,actor,authored,links,game/'Data')
    if not checked['complete']:raise ValueError('Native animation metadata coverage is incomplete')
    selected=dict(checked['selected_files']);index=report.get('index_publication')
    if index:
        if index.get('destination')!=PERSISTENT_INDEX:raise ValueError('Unexpected shared metadata index destination')
        source=Path(index['source']).resolve()
        if not source.is_relative_to(work) or digest(source)!=index['sha256']:raise ValueError('Merged metadata index changed')
        persistent_keys(source.read_bytes());selected[PERSISTENT_INDEX]=dict(sha256=index['sha256'],bytes=source.stat().st_size)
    recorded={name:row['sha256'] for name,row in report['selected_files'].items()}
    if {name:row['sha256'] for name,row in selected.items()}!=recorded:raise ValueError('Native metadata selected outputs changed')
    for name in selected:_metadata_relative(name)
    if len({name.casefold() for name in selected})!=len(selected):raise ValueError('Duplicate metadata destinations without case')
    previous=report['archive_comparison']
    if not previous.get('complete') or previous.get('errors'):raise ValueError('Metadata archive scan was incomplete')
    if {str(p.resolve()) for p in (game/'Data').glob('*.ba2')}!={row['path'] for row in previous['archives']}:raise ValueError('Installed archive inventory changed; regenerate metadata')
    for row in previous['archives']:
        now=Path(row['path']).stat()
        if (now.st_size,now.st_mtime_ns)!=(row['bytes'],row['mtime_ns']):raise ValueError('An archive changed after metadata generation')
    comparison=archive_collisions(data,selected,game/'Data')
    if not comparison['complete'] or comparison['errors']:raise ValueError('Current metadata archive scan failed')
    for row in comparison['collisions']:
        if row['identical']:continue
        if row['relative']!=PERSISTENT_INDEX or not index:raise ValueError('Metadata conflicts with an installed archive: '+row['relative'])
        from ba2_assets import read_asset
        if not persistent_keys(read_asset(row['archive'],PERSISTENT_INDEX)).issubset(persistent_keys(Path(index['source']).read_bytes())):
            raise ValueError('Merged metadata index would discard archived keys')
    return report,build,selected


def install(report_path,registry_path,emit=print):
    """Publish only checked metadata, preserving ownership and shared index keys."""
    from installation import transact
    from production_build import lock
    from test_session import running_games
    game=game_directory();live=(game/'Data').resolve();report_path=Path(report_path).resolve();registry=Path(registry_path).resolve()
    if registry.suffix.lower()!='.json' or registry.is_relative_to(live):raise ValueError('Choose a separate metadata ownership JSON outside game Data')
    if running_games():raise RuntimeError('Close Fallout 4 before installing animation metadata')
    with lock(game/'Tools/FAPCreatureMetadata/install.lock'):
        report,build,selected=_checked_metadata(report_path,game)
        work=Path(report['work']).resolve();data=work/'Data';source_root=Path(build['directory']).resolve()
        if registry.is_relative_to(work) or registry.is_relative_to(source_root) or str(registry) in build.get('inputs',{}):
            raise ValueError('Metadata ownership registry overlaps an immutable source or build')
        old_raw=registry.read_bytes() if registry.exists() else None
        old=_load(registry) if old_raw is not None else dict(kind='creature_metadata_install',version=1,actor=report['actor'],data=str(live),files={})
        if old.get('kind')!='creature_metadata_install' or old.get('version')!=1 or old.get('actor')!=report['actor'] or old.get('data')!=str(live):
            raise ValueError('Metadata ownership registry belongs to another project or game')
        for name in old['files']:_metadata_relative(name)
        changes={};before={};files={};index=report.get('index_publication')
        for name,row in selected.items():
            rel=_metadata_relative(name);target=(live/rel).resolve()
            if not target.is_relative_to(live):raise ValueError('Metadata destination escapes live Data')
            source=Path(index['source']) if name==PERSISTENT_INDEX and index else data/rel
            if digest(source)!=row['sha256']:raise ValueError('Selected metadata source changed')
            sha=digest(target) if target.is_file() else None;before[target]=sha;files[name]=row['sha256']
            if sha==row['sha256']:continue
            if name==PERSISTENT_INDEX:
                if not index or sha!=index.get('existing_loose_sha256'):raise ValueError('Shared animation index changed; regenerate metadata to preserve its new keys')
                if sha and not persistent_keys(target.read_bytes()).issubset(persistent_keys(source.read_bytes())):raise ValueError('Metadata index would discard existing loose keys')
            elif sha is not None and sha!=old['files'].get(name):raise ValueError('Refusing to replace unowned or edited animation metadata: '+name)
            changes[target]=source.read_bytes()
        # Removed graph metadata is retained on disk; only unchanged owned files
        # stay in the ledger. This never deletes another project's graph data.
        for name,sha in old['files'].items():
            target=live/_metadata_relative(name)
            if name not in files and target.is_file() and digest(target)==sha:files[name]=sha
        record=dict(kind='creature_metadata_install',version=1,actor=report['actor'],data=str(live),report=str(report_path),report_sha256=digest(report_path),files=files)
        changes[registry]=(json.dumps(record,indent=2)+'\n').encode()
        if running_games():raise RuntimeError('Fallout 4 started during metadata validation')
        if (registry.read_bytes() if registry.exists() else None)!=old_raw:raise ValueError('Metadata ownership changed during publication')
        if any((digest(path) if path.is_file() else None)!=sha for path,sha in before.items()):raise ValueError('Installed metadata changed during publication')
        result=transact(changes,registry.parent/'metadata-install-history','Install checked creature animation metadata')
        if any(digest(live/_metadata_relative(name))!=sha for name,sha in files.items()):raise ValueError('Installed metadata readback mismatch')
        emit('Installed '+str(len(selected))+' native animation metadata files; plugin activation was unchanged')
        return dict(ok=True,registry=str(registry),report=str(report_path),files=files,transaction=result,activation_changed=False,gameplay_verified=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('build_report');parser.add_argument('output');parser.add_argument('--timeout',type=float,default=120)
    args=parser.parse_args();print(json.dumps(generate(args.build_report,args.output,args.timeout),indent=2))
