"""Native talk contacts: templated NPC, persistent placement, gated greeting and stage-on-end."""
import math
import struct
from pathlib import Path
from quest_native_records import (Record, records, packed, group, sub, zstr, TAIL,
    _shape, _integer, _identifier, _text, _list, _unique)


def u(value):
    return struct.pack('<I', value)


def conversations(contact):
    if 'dialogues' in contact:
        return contact['dialogues']
    return [dict(local_id=contact['local_id']+3, **{k:contact[k] for k in ('shared_response', 'requires_stage', 'stage')})]


def allocations(contacts, plan):
    ids, names = [0x800], [plan['quest']['editor_id'].lower()]
    for c in contacts:
        ids.extend(range(c['local_id'], c['local_id']+3))
        ids.extend(d['local_id'] for d in conversations(c))
        names.extend((c['editor_id'].lower(), (c['editor_id']+'Ref').lower(), (c['editor_id']+'Greeting').lower()))
    return ids, names


def validate(contacts, plan):
    _list(contacts, 'contacts', 64)
    if contacts and plan.get('masters', ['Fallout4.esm']) != ['Fallout4.esm']:
        raise ValueError('Contact donors currently require Fallout4.esm as the only master')
    stages = {s['index'] for s in plan['stages']}
    for c in contacts:
        _shape(c, ('editor_id', 'name', 'local_id', 'alias', 'appearance', 'anchor',
                   'offset'), ('shared_response', 'requires_stage', 'stage', 'dialogues'), label='contact')
        if 'dialogues' in c and any(k in c for k in ('shared_response','requires_stage','stage')):
            raise ValueError('Use dialogues or the legacy single response, not both')
        _identifier(c['editor_id']+'Greeting', 'generated topic ID');
        _identifier(c['editor_id'], 'contact ID'); _text(c['name'], 'contact name', 100)
        _integer(c['local_id'], 0x801, 0xFFFFFB, 'contact local ID')
        _integer(c['alias'], 0, 32767, 'contact alias')
        for k in ('appearance', 'anchor'):
            _integer(c[k], 1, 0xFFFFFF, 'Fallout4.esm '+k)
        dialogues = _list(conversations(c), 'contact dialogues', 64)
        if not dialogues: raise ValueError('Contact needs a conversation')
        for d in dialogues:
            _shape(d, ('local_id', 'shared_response', 'requires_stage', 'stage'), label='conversation')
            _integer(d['local_id'], 0x801, 0xFFFFFF, 'response local ID')
            _integer(d['shared_response'], 1, 0xFFFFFF, 'Fallout4.esm shared response')
            for k in ('requires_stage', 'stage'):
                _integer(d[k],0,65534,'conversation '+k)
                if d[k] not in stages: raise ValueError('Contact stage does not exist')
            if d['stage'] == d['requires_stage']: raise ValueError('Contact stages must differ')
        _unique([d['requires_stage'] for d in dialogues], 'conversation eligibility stage')
        if not isinstance(c['offset'], list) or len(c['offset']) != 3 or any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>512 for v in c['offset']):
            raise ValueError('Contact offset needs finite XYZ values within 512 game units of the anchor')
    ids, names = allocations(contacts, plan)
    _unique(ids, 'allocated form ID'); _unique(names,'contact Editor ID')
    return contacts


def prepare(contacts, plan):
    validate(contacts, plan)
    if not contacts: return
    plan.setdefault('local_forms', {})
    for c in contacts:
        own=0x01000000|c['local_id']
        plan['local_forms'][str(own)]='NPC_'
        plan['local_forms'][str(own+1)]='ACHR'
        plan['aliases'].append({'id':c['alias'],'name':c['editor_id'], 'optional':False,
                               'fill':{'kind':'reference','form':own+1}})


def condition(function, param, value):
    # CTDA: equal, literal float, subject, no explicit reference, no alias parameter.
    return struct.pack('<B3xfH2xIIiIi', 0, value, function, param, 0, 0, 0, -1)


def placed_reference(spec, base_id, ref_id, editor_id, kind, found):
    anchor = found.get(spec['anchor'])
    if not anchor or anchor.signature != b'REFR' or anchor.flags & 0x820 or len(dict(anchor.subs()).get(b'DATA', b'')) != 24:
        raise ValueError('Choose a live placed anchor reference')
    if not any(k==1 for _,k in anchor.groups) or not any(k==8 for _,k in anchor.groups):
        raise ValueError('Choose a persistent exterior anchor')
    world=int.from_bytes(bytes.fromhex(next(l for l,k in anchor.groups if k==1)),'little')
    cell=int.from_bytes(bytes.fromhex(next(l for l,k in anchor.groups if k==6)),'little')
    pos=list(struct.unpack('<6f',dict(anchor.subs())[b'DATA']))
    for i in range(3): pos[i] += spec['offset'][i]
    if kind == b'REFR':
        pos[3:] = [0, 0, math.radians(spec.get('yaw', 0))]
    flags=0x400 | (0x800 if spec.get('initially_disabled') else 0)
    ref=Record(kind, ref_id, flags, sub('EDID',zstr(editor_id))+sub('NAME',u(base_id))+sub('DATA',struct.pack('<6f',*pos)),TAIL)
    return (world,cell),ref,pos,anchor.editor_id


def enemy_base(actor, donor):
    if not donor or donor.signature != b'NPC_' or donor.flags & 0x20:
        raise ValueError('Actor base must resolve to an undeleted NPC')
    ds = dict(donor.subs()); acbs = bytearray(ds[b'ACBS'])
    if len(acbs) != 20 or struct.unpack_from('<H',acbs,14)[0] or b'VMAD' in ds or b'TPTA' in ds:
        raise ValueError('Choose a direct, unscripted enemy base without template chains')
    flags = struct.unpack_from('<I',acbs)[0]
    if flags & (2|0x800|0x02000000|0x04000000|0x08000000|0x20000000|0x80000000):
        raise ValueError('Enemy donor must be alive, combat-capable and mortal')
    struct.pack_into('<I',acbs,0,flags & ~8)  # Dedicated enemies must not respawn.
    struct.pack_into('<H',acbs,14,1)  # Reuse donor face assets via traits template.
    fields = []
    for sig,data in donor.subs():
        if sig == b'EDID': data = zstr(actor['editor_id'])
        elif sig == b'ACBS': data = bytes(acbs)
        elif sig in (b'FULL', b'SHRT'): data = zstr(actor['name'])
        elif sig == b'TPLT': continue
        elif actor.get('friendly') and sig == b'SNAM': continue
        elif actor.get('friendly') and sig == b'AIDT': data = b'\0\x02\x32\x03' + b'\0'*20
        fields.append((sig,data))
        if sig == b'VTCK': fields.append((b'TPLT',u(donor.form_id)))
    if b'VTCK' not in ds or b'FULL' not in ds: raise ValueError('Enemy donor needs a voice and name')
    if actor.get('friendly') and b'AIDT' not in ds: fields.append((b'AIDT', b'\0\x02\x32\x03' + b'\0'*20))
    return Record(b'NPC_',0x01000000|actor['local_id'],0,b''.join(sub(k,v) for k,v in fields),TAIL)


def contact_records(contacts, plan, game, actors=(), props=()):
    validate(contacts, plan)
    if not contacts and not actors and not props: return [], b'', b'', []
    wanted={v for c in contacts for v in (c['appearance'],c['anchor'])}
    wanted.update(d['shared_response'] for c in contacts for d in conversations(c))
    wanted.update(v for a in actors for v in (a['base'],a['anchor']))
    wanted.update(ref['anchor'] for m in props for ref in m['placements'] if 'anchor' in ref)
    found={r.form_id:r for r in records(Path(game)/'Data/Fallout4.esm', {b'NPC_',b'REFR',b'INFO',b'CELL',b'VTYP',b'WRLD'}) if r.form_id in wanted or r.signature in (b'VTYP',b'WRLD') or (r.signature==b'CELL' and r.flags&0x400)}
    npcs, dialogue, worlds, evidence=[],[],{},[]
    for c in contacts:
        donor=found.get(c['appearance'])
        if not donor or donor.signature!=b'NPC_' or donor.flags&0x20: raise ValueError('Appearance must resolve to an undeleted NPC')
        ds=dict(donor.subs()); acbs=bytearray(ds[b'ACBS'])
        if struct.unpack_from('<H',acbs,14)[0]&1: raise ValueError('Choose a direct appearance donor, not a traits template chain')
        voice=found.get(int.from_bytes(ds[b'VTCK'],'little'))
        if not voice:raise ValueError('Appearance donor voice type is missing')
        npc_id=0x01000000|c['local_id']; ref_id=npc_id+1; dial_id=npc_id+2
        # Inherit only traits (face, race, voice) so vanilla face assets keep their
        # original identity. Quest ownership, factions, scripts and AI are fresh.
        flags=struct.unpack_from('<I',acbs)[0]
        struct.pack_into('<I',acbs,0,(flags&1)|0x32)  # unique, essential, auto stats
        struct.pack_into('<H',acbs,14,1)
        fields=[('EDID',zstr(c['editor_id'])),('OBND',ds[b'OBND']),('ACBS',bytes(acbs)),
                ('VTCK',ds[b'VTCK']),('TPLT',u(donor.form_id)),('RNAM',ds[b'RNAM']),
                ('AIDT',b'\0\x02\x32\x03'+b'\0'*20),('CNAM',ds[b'CNAM']),
                ('FULL',zstr(c['name'])),('DATA',b''),('DNAM',ds.get(b'DNAM',b'\0'*8))]
        for key in (b'NAM5',b'NAM6',b'NAM7',b'NAM4',b'MWGT',b'NAM8',b'DOFT'):
            if key in ds: fields.append((key,ds[key]))
        npcs.append(Record(b'NPC_',npc_id,0,b''.join(sub(k,v) for k,v in fields),TAIL))
        location,ref,pos,anchor_name=placed_reference(c,npc_id,ref_id,c['editor_id']+'Ref',b'ACHR',found)
        worlds.setdefault(location,[]).append(ref)
        infos,details=[],[]
        for d in conversations(c):
            response=found.get(d['shared_response'])
            if not response or response.signature!=b'INFO' or b'TRDA' not in dict(response.subs()) or b'DNAM' in dict(response.subs()):
                raise ValueError('Shared response must have actual response text/audio, not another shared link')
            for sig,data in response.subs():
                if sig==b'TRDA':
                    asset=f'sound/voice/fallout4.esm/{voice.editor_id}/{response.form_id:08x}_{data[4]}.fuz'
                    if not (Path(game)/'Data'/asset).is_file() and asset.lower() not in voice_files(Path(game)/'Data/Fallout4 - Voices.ba2'):
                        raise ValueError('No matching recorded response for donor voice: '+asset)
            info_id=0x01000000|d['local_id']
            info=Record(b'INFO',info_id,0,sub('ENAM',struct.pack('<HH',8|512,0))+sub('DNAM',u(response.form_id))+sub('CTDA',condition(72,npc_id,1))+sub('CTDA',condition(58,0x01000800,d['requires_stage']))+sub('ANAM',u(npc_id))+sub('TIQS',struct.pack('<HH',65535,d['stage']))+sub('NAM0',b'\0')+sub('INAM',u(3)),TAIL)
            infos.append(packed(info))
            details.append({'info':info_id,'shared_response':response.form_id,'requires_stage':d['requires_stage'],'stage_on_end':d['stage'],'requires_player_activation':True})
        topic=Record(b'DIAL',dial_id,0,sub('EDID',zstr(c['editor_id']+'Greeting'))+sub('PNAM',struct.pack('<f',100))+sub('QNAM',u(0x01000800))+sub('DATA',struct.pack('<BBH',0,7,118))+sub('SNAM',b'GREE')+sub('TIFC',u(len(infos))),TAIL)
        dialogue.append(packed(topic)+group(u(dial_id),7,b''.join(infos)))
        evidence.append({'contact':c['editor_id'],'npc':npc_id,'reference':ref_id,'topic':dial_id,'appearance':donor.editor_id,'hair_color':int.from_bytes(ds.get(b'HCLF',b'\0'*4),'little'),'voice':int.from_bytes(ds[b'VTCK'],'little'),'anchor':anchor_name,'position':pos,'dialogues':details})
    for actor in actors:
        npc=enemy_base(actor,found.get(actor['base'])); npcs.append(npc)
        location,ref,pos,anchor_name=placed_reference(actor,npc.form_id,npc.form_id+1,actor['editor_id']+'Ref',b'ACHR',found)
        worlds.setdefault(location,[]).append(ref)
        evidence.append({'actor':actor['editor_id'],'npc':npc.form_id,'reference':ref.form_id,'base':actor['base'],'anchor':anchor_name,'position':pos,'respawn':False})
    world_groups=[]
    own=len(plan['masters']) << 24
    interiors={}
    for model in props:
        for placement in model['placements']:
            if 'interior_cell' in placement:
                cell=placement['interior_cell']
                pos=[*placement['position'],0,0,math.radians(placement.get('yaw',0))]
                ref=Record(b'REFR',own|placement['local_id'],0x400|(0x800 if placement.get('initially_disabled') else 0),
                    sub('EDID',zstr(placement['editor_id']))+sub('NAME',u(own|model['local_id']))+sub('DATA',struct.pack('<6f',*pos)),TAIL)
                interiors.setdefault(cell,[]).append(packed(ref))
                evidence.append(dict(prop=placement['editor_id'],reference=ref.form_id,cell=cell,position=pos))
                continue
            location,ref,pos,anchor_name=placed_reference(placement,own | model['local_id'],
                                                          own | placement['local_id'],placement['editor_id'],b'REFR',found)
            worlds.setdefault(location,[]).append(ref)
            evidence.append(dict(prop=placement['editor_id'], reference=ref.form_id, position=pos, anchor=anchor_name))
    for (world,cell),refs in worlds.items():
        cell_record=found.get(cell)
        if not cell_record or b'FULL' in dict(cell_record.subs()):raise ValueError('Expected an unlocalized world persistent cell')
        world_record=found.get(world)
        if not world_record or not world_record.editor_id:raise ValueError('Missing parent worldspace')
        # A partial WRLD establishes the parent's load context without overriding
        # world settings, navmesh maps, weather or localized world name.
        parent=Record(b'WRLD',world,0x4000,sub('EDID',zstr(world_record.editor_id)),TAIL)
        world_groups.append(packed(parent)+group(u(world),1,packed(cell_record)+group(u(cell),6,group(u(cell),8,b''.join(packed(r) for r in refs)))))
    blocks={}
    for cell,refs in interiors.items():
        # A partial parent establishes the existing interior's group context.
        # Lighting, environment and localized strings remain owned by the master.
        master=plan['masters'][cell>>24]
        path=Path(game)/'Data'/master
        master_count=sum(k==b'MAST' for k,v in next(records(path)).subs())
        original=next((r for r in records(path,{b'CELL'}) if r.form_id==(master_count<<24 | cell&0xffffff)),None)
        if not original or original.flags&0x20 or [k for _,k in original.groups]!=[0,2,3] or not int.from_bytes(dict(original.subs())[b'DATA'],'little')&1:
            raise ValueError('Choose an existing master interior CELL')
        # Interior block/subblock numbers follow the low decimal digits of the local ID.
        block,subblock=[bytes.fromhex(v) for v,k in original.groups[1:]]
        parent=Record(b'CELL',cell,0x4000,sub('EDID',zstr(original.editor_id)),TAIL)
        blocks.setdefault(block,{}).setdefault(subblock,[]).append(packed(parent)+group(u(cell),6,group(u(cell),8,b''.join(refs))))
    cells=b''.join(group(k,2,b''.join(group(s,3,b''.join(children)) for s,children in subs.items())) for k,subs in blocks.items())
    placements=(group(b'WRLD',0,b''.join(world_groups)) if world_groups else b'')+(group(b'CELL',0,cells) if cells else b'')
    return npcs, group(u(0x01000800),10,b''.join(dialogue)) if dialogue else b'', placements, evidence


def assemble(base, contacts, plan, game, actors=(), props=()):
    if not contacts and not actors and not props:return base,[]
    npcs,dialogue,world,evidence=contact_records(contacts,plan,game,actors,props)
    # Base has a TES4 header and exactly one top-level QUST group.
    end=24+struct.unpack_from('<I',base,4)[0]
    header=bytearray(base[:end]); body=base[end+24:]
    # Resolve actor bases and placed references before QUST alias links in CK.
    from quest_props import base_record
    bases = {}
    for record in [*npcs, *(base_record(m,len(plan['masters']) << 24) for m in props)]:
        bases.setdefault(record.signature, []).append(packed(record))
    result=bytes(header)+b''.join(group(k,0,b''.join(v)) for k,v in bases.items())+world+group(b'QUST',0,body+dialogue)
    # HEDR is the first subrecord produced by the quest writer.
    def count_records(raw,start=0,end=None):
        end=len(raw) if end is None else end; n=0
        while start<end:
            sig,size=struct.unpack_from('<4sI',raw,start)
            if sig==b'GRUP':n+=count_records(raw,start+24,start+size);start+=size
            else:n+=1;start+=24+size
        return n
    struct.pack_into('<I',header,34,count_records(result)-1)
    ids,_=allocations(contacts,plan)
    ids.extend(a['local_id']+1 for a in actors)
    ids.extend(row['local_id'] for model in props for row in [model, *model['placements']])
    struct.pack_into('<I',header,38,max(ids)+1)
    return bytes(header)+result[end:],evidence


def lookup(game, signature, query, limit=20, voice=None):
    """Bounded vanilla record search, enriched with named appearance properties."""
    _integer(limit,1,100,'lookup limit')
    path=Path(game)/'Data/Fallout4.esm'
    labels={r.form_id:r.editor_id for r in records(path,{b'CLFM',b'VTYP'})}
    strings=response_strings(game) if signature=='INFO' else {}
    result=[]
    for r in records(path,{signature.encode('ascii')}):
        s=dict(r.subs()); row={'form':r.form_id,'hex':f'{r.form_id:08X}','editor_id':r.editor_id,'signature':signature}
        if signature=='NPC_':
            row['female']=bool(struct.unpack_from('<I',s[b'ACBS'])[0]&1)
            row['hair']=labels.get(int.from_bytes(s.get(b'HCLF',b'\0'*4),'little'),'')
            row['voice']=labels.get(int.from_bytes(s.get(b'VTCK',b'\0'*4),'little'),'')
        if signature=='REFR' and len(s.get(b'DATA',b''))==24:row['transform']=struct.unpack('<6f',s[b'DATA'])
        if signature=='INFO':
            row['shared_response']=int.from_bytes(s.get(b'DNAM',b'\0'*4),'little')
            row['has_response']=b'TRDA' in s
            row['text']=' | '.join(strings.get(int.from_bytes(v,'little'),'') for k,v in r.subs() if k==b'NAM1' and len(v)==4)
        if query.lower() not in str(row).lower():continue
        if voice and signature=='NPC_' and row['voice'].casefold()!=voice.casefold():continue
        if voice and signature=='INFO':
            prefix=f'sound/voice/fallout4.esm/{voice}/{r.form_id:08x}_'.lower()
            if not any(n.startswith(prefix) for n in voice_files(Path(game)/'Data/Fallout4 - Voices.ba2')):continue
        result.append(row)
        if len(result)==limit:break
    return result


from functools import lru_cache

@lru_cache(maxsize=2)
def voice_files(archive):
    # Vanilla voice archives contain some Windows-1252 names. Compare ASCII
    # generated voice paths without decoding unrelated localized filenames.
    with Path(archive).open('rb') as stream:
        magic,version,kind,count,offset=struct.unpack('<4sI4sIQ',stream.read(24))
        if magic!=b'BTDX' or kind!=b'GNRL' or count>2000000 or offset>Path(archive).stat().st_size:
            raise ValueError('Invalid voice archive index')
        stream.seek(offset);names=set()
        for _ in range(count):
            size=int.from_bytes(stream.read(2),'little');raw=stream.read(size)
            if not size or len(raw)!=size:raise ValueError('Truncated voice archive names')
            names.add(raw.decode('cp1252').replace('\\','/').lower())
    return names


def response_strings(game):
    from ba2_assets import read_asset
    raw=read_asset(Path(game)/'Data/Fallout4 - Interface.ba2','strings/fallout4_en.ilstrings')
    count,size=struct.unpack_from('<II',raw);start=8+count*8
    if count>2000000 or start+size!=len(raw):raise ValueError('Invalid dialogue string table')
    result={}
    for i in range(count):
        key,offset=struct.unpack_from('<II',raw,8+i*8)
        if offset+4>size:raise ValueError('Invalid dialogue string offset')
        length=struct.unpack_from('<I',raw,start+offset)[0]
        if offset+4+length>size:raise ValueError('Truncated dialogue string')
        text=raw[start+offset+4:start+offset+4+length].rstrip(b'\0')
        try:result[key]=text.decode('utf-8')
        except UnicodeDecodeError:result[key]=text.decode('cp1252')
    return result
