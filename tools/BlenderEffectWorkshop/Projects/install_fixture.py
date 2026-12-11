"""Install a workshop export and its placed references in UPTAssetTest."""
from pathlib import Path
import hashlib
import os
import struct
import sys
import tempfile

def install(here, library, label, placements, vanilla):
    game=here.parents[3]
    data=game/'Data'
    sys.path.insert(0,str(game/'Tools/FalloutAnimationPipeline'))
    from installation import transact
    from game_test.plugin_records import Record,group,records,packed,replace_subs,sub,zstr

    stage=here/'Build/Data'
    exported,=records(stage/library,{b'MSTT'})
    target=data/'000UPT_AssetTest.esp'
    old=target.read_bytes()
    prior=list(records(target))
    header=prior[0]
    assert [v.rstrip(b'\0') for k,v in header.subs() if k==b'MAST']==[b'Fallout4.esm']
    cell,=(r for r in prior if r.signature==b'CELL' and r.editor_id=='UPTAssetTest')
    marker,=(r for r in prior if r.editor_id=='UPTTestCOCMarker')
    x,y,z,*angles=struct.unpack('<6f',dict(marker.subs())[b'DATA'])
    assert (x,y,z,*angles)==(300,-500,16,0,0,0)
    names=[item[0] for item in placements]
    base_ids=[item[1] for item in placements]
    coords=[item[2] for item in placements]
    scales=[item[3] for item in placements]
    assert len(set(names))==len(names) and len(placements)>0 and base_ids.count(0)==1
    existing={r.editor_id:r for r in prior}
    assert set(base_ids)-{0}==set(vanilla)
    matched={r.form_id:r.editor_id for r in records(data/'Fallout4.esm',{b'STAT',b'MSTT',b'LIGH',b'ACTI'}) if r.form_id in vanilla}
    assert vanilla==matched
    added=1+len(placements)
    model=dict(exported.subs())[b'MODL'][:-1].decode()
    mesh=(stage/'Meshes'/model).read_bytes()
    import re
    dds,=re.findall(rb'Textures\\UPTFX\\[0-9a-f]{64}\.dds',mesh)
    dds_path=Path(dds.decode())
    tex=(stage/dds_path).read_bytes()
    assert hashlib.sha256(tex).hexdigest()==dds_path.stem
    changes={data/'Meshes'/model:mesh,data/dds_path:tex}
    if exported.editor_id not in existing:
        assert not any(n in existing for n in names)
        version,count,next_id=struct.unpack('<fII',dict(header.subs())[b'HEDR'])
        assert count==len(prior)-1
        base=0x01000000|next_id
        assert all(r.form_id not in range(base,base+added) for r in prior)
        base_ids[base_ids.index(0)]=base
        base_record=Record(b'MSTT',base,0,exported.payload,exported.tail)
        refs=b''.join(packed(Record(b'REFR',base+i+1,0,
            sub('EDID',zstr(n))+sub('NAME',struct.pack('<I',bid))+(sub('XSCL',struct.pack('<f',scale)) if scale!=1 else b'')+sub('DATA',struct.pack('<6f',*pos,0,0,0)),cell.tail))
            for i,(n,bid,pos,scale) in enumerate(zip(names,base_ids,coords,scales)))
        h=Record(b'TES4',0,header.flags,replace_subs(header,{b'HEDR':struct.pack('<fII',version,count+added,next_id+added)}),header.tail)
        seen=[]
        def rewrite(start,end):
            chunks=[]
            while start<end:
                sig,size=struct.unpack_from('<4sI',old,start)
                if sig==b'GRUP':
                    label,kind=struct.unpack_from('<4si',old,start+8)
                    body=rewrite(start+24,start+size)
                    if (kind,label)==(9,struct.pack('<I',cell.form_id)):
                        body+=refs
                        seen.append('refs')
                    if kind==0 and label==b'MSTT':
                        body+=packed(base_record)
                        seen.append('base')
                    if kind==0 and label==b'CELL' and not any(r.signature==b'MSTT' for r in prior):
                        chunks.append(group(b'MSTT',0,packed(base_record)))
                        seen.append('base')
                    chunks.append(b'GRUP'+struct.pack('<I',24+len(body))+old[start+8:start+24]+body)
                    start+=size
                else:
                    chunks.append(packed(h) if sig==b'TES4' else old[start:start+24+size])
                    start+=24+size
            assert start==end
            return b''.join(chunks)
        new=rewrite(0,len(old))
        assert sorted(seen)==['base','refs']
        changes[target]=new
    else:
        base_ids[base_ids.index(0)]=existing[exported.editor_id].form_id
        assert existing[exported.editor_id].payload==exported.payload

    def verify(path):
        rs=list(records(path))
        lookup={r.editor_id:r for r in rs}
        by_id={r.form_id:r for r in rs}
        assert len(by_id)==len(rs)
        for r in prior[1:]:
            assert packed(r)==packed(by_id[r.form_id]) and r.groups==by_id[r.form_id].groups
        for name,bid,xyz,scale in zip(names,base_ids,coords,scales):
            ref=lookup[name]
            assert ref.groups[-2:]==((struct.pack('<I',cell.form_id).hex(),6),(struct.pack('<I',cell.form_id).hex(),9))
            f=dict(ref.subs())
            assert f.get(b'XSCL',struct.pack('<f',1))==struct.pack('<f',scale)
            assert struct.unpack('<I',f[b'NAME'])[0]==bid and struct.unpack('<6f',f[b'DATA'])[:3]==xyz
        assert lookup[exported.editor_id].payload==exported.payload
        return lookup[names[0]].form_id

    with tempfile.TemporaryDirectory() as tmp:
        test=Path(tmp)/target.name
        test.write_bytes(changes.get(target,old))
        verify(test)
    # Enable only this plugin, retaining Vortex's ordering and line endings.
    profile=Path(os.environ['LOCALAPPDATA'])/'Fallout4'
    p=profile/'Plugins.txt'
    raw=p.read_bytes()
    name=target.name.encode()
    lines=raw.splitlines(keepends=True)
    hits=[i for i,line in enumerate(lines) if line.strip().lstrip(b'*').lower()==name.lower()]
    assert len(hits)<=1
    if hits:
        i=hits[0]
        if not lines[i].startswith(b'*'):
            lines[i]=b'*'+lines[i]
            changes[p]=b''.join(lines)
    else:
        changes[p]=raw.rstrip(b'\r\n')+b'\r\n*'+name+b'\r\n'
    changes={p:b for p,b in changes.items() if not p.exists() or p.read_bytes()!=b}
    assert target.read_bytes()==old
    if changes: print(transact(changes,history=here/'install-history',label=label)['receipt'])
    print('Verified',label,hex(verify(target)),coords[0],model)
    assert (data/'Meshes'/model).read_bytes()==mesh and (data/dds_path).read_bytes()==tex
    assert b'*'+name in (profile/'Plugins.txt').read_bytes().splitlines()
