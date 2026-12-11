"""Typed FO4 creature attachments; layouts follow the locally pinned xEdit schema."""
import math
import re
import struct
from game_test.plugin_records import sub,subrecords

needed_signatures=frozenset((b'CSTY',b'VTYP',b'LVLI',b'BPTD',b'PACK',b'FACT',b'KYWD',b'SPEL',b'AVIF'))
SCALARS={'combat_style':(b'ZNAM',b'CSTY'),'voice_type':(b'VTCK',b'VTYP'),'death_item':(b'INAM',b'LVLI'),'body_parts':(b'GNAM',b'BPTD')}
LISTS={'packages':b'PACK','keywords':b'KYWD','spells':b'SPEL','race_spells':b'SPEL'}
AI={'aggression':(0,3),'confidence':(1,4),'assistance':(5,2)}
ALLOWED=set(SCALARS)|set(LISTS)|{'factions','actor_values','ai','attack_spell'}

def parse_form(value):
    if isinstance(value,str) and re.fullmatch(r'(?:0x)?[0-9A-Fa-f]{1,8}',value):value=int(value,16)
    if isinstance(value,bool) or not isinstance(value,int) or not 0<value<0x01000000:raise ValueError('Use a nonzero Fallout4.esm FormID (no load-order or ESL IDs)')
    return value

def normalize_settings(settings,lookup):
    if settings is None:return {}
    if not isinstance(settings,dict) or set(settings)-ALLOWED:raise ValueError('Unknown or invalid creature settings keys: '+str(sorted(set(settings)-ALLOWED) if isinstance(settings,dict) else settings))
    result={}
    def form(value,signature):
        value=parse_form(value);record=lookup.get(value)
        if record is None or record.signature!=signature:raise ValueError(f'{value:08X} must identify an installed Fallout4.esm {signature.decode()} record')
        return value
    for name,value in settings.items():
        if name=='attack_spell':result[name]=None if value is None else form(value,b'SPEL')
        elif name in SCALARS:result[name]=form(value,SCALARS[name][1])
        elif name in LISTS:
            if not isinstance(value,list) or len(value)>512:raise ValueError(name+' requires a bounded list')
            result[name]=[form(v,LISTS[name]) for v in value]
            if len(set(result[name]))!=len(value):raise ValueError('Duplicate '+name+' attachment')
        elif name in ('factions','actor_values'):
            if not isinstance(value,list) or len(value)>512:raise ValueError(name+' requires a bounded list')
            rows=[];seen=set();field='rank' if name=='factions' else 'value'
            for row in value:
                if not isinstance(row,dict) or set(row)!={'form_id',field}:raise ValueError(name+' entries require form_id and '+field)
                fid=form(row['form_id'],b'FACT' if name=='factions' else b'AVIF');number=row[field]
                if fid in seen:raise ValueError('Duplicate '+name+' attachment')
                seen.add(fid)
                if name=='factions':
                    if isinstance(number,bool) or not isinstance(number,int) or not -128<=number<=127:raise ValueError('Faction rank must be a signed byte')
                elif isinstance(number,bool) or not isinstance(number,(int,float)) or not math.isfinite(number) or abs(number)>3.4028234e38:raise ValueError('Actor value must be a finite float32')
                rows.append({'form_id':fid,field:number})
            result[name]=rows
        else:
            if not isinstance(value,dict) or set(value)-set(AI):raise ValueError('AI settings support aggression, confidence and assistance only')
            result[name]={}
            for key,number in value.items():
                if isinstance(number,bool) or not isinstance(number,int) or not 0<=number<=AI[key][1]:raise ValueError('Invalid AI '+key+' enumeration value')
                result[name][key]=number
    return result

# Missing groups are inserted before their next schema section, rather than
# appended after unrelated model/face/tint records. Existing order is retained.
ANCHORS={b'SNAM':(b'INAM',b'VTCK',b'TPLT',b'RNAM'),b'INAM':(b'VTCK',b'TPLT',b'RNAM'),b'VTCK':(b'TPLT',b'LTPT',b'RNAM'),
    b'WNAM':(b'ANAM',b'ATKR',b'SPOR',b'PRKZ',b'PRPS',b'FTYP',b'AIDT',b'FULL',b'DATA'),
    b'FULL':(b'SHRT',b'DATA',b'DNAM',b'PNAM',b'HCLF',b'ZNAM',b'NAM5',b'NAM6'),
    b'SPCT':(b'DEST',b'WNAM',b'ANAM',b'ATKR',b'PRKZ',b'PRPS',b'AIDT'),b'PRPS':(b'FTYP',b'NTRM',b'COCT',b'AIDT'),
    b'PKID':(b'KSIZ',b'KWDA',b'APPR',b'CNAM',b'FULL',b'DATA'),b'KSIZ':(b'APPR',b'OBTE',b'CNAM',b'FULL',b'DATA'),
    b'AIDT':(b'PKID',b'KSIZ',b'CNAM',b'FULL',b'DATA'),b'ZNAM':(b'GNAM',b'NAM5',b'NAM6',b'NAM7',b'NAM4',b'MWGT',b'NAM8')}

def replace_group(payload,signatures,rows,anchor=None):
    """Replace one known subrecord group while preserving all other bytes/order."""
    from game_test.plugin_records import subrecords
    original=list(subrecords(payload));positions=[i for i,(sig,_) in enumerate(original) if sig in signatures]
    at=positions[0] if positions else next((i for i,(sig,_) in enumerate(original) if sig in ANCHORS.get(anchor,())),len(original))
    out=[]
    for i,(sig,data) in enumerate(original):
        if i==at:out.extend(rows)
        if sig not in signatures:out.append((sig,data))
    if at==len(original):out.extend(rows)
    return b''.join(sub(sig,data) for sig,data in out)

def apply_settings(race,npc,settings,lookup):
    values=normalize_settings(settings,lookup);rp,np=race.payload,npc.payload;attachments=[]
    for name,value in values.items():
        target='RACE' if name in ('body_parts','race_spells','attack_spell') else 'NPC_'
        if name=='attack_spell':
            fields=list(subrecords(rp));attacks=[raw for sig,raw in fields if sig==b'ATKD']
            if not attacks or any(len(raw)!=44 for raw in attacks):raise ValueError('Attack spell editing requires native 44-byte RACE ATKD records')
            # Keep the interleaved ATKD/ATKE groups and every non-spell byte.
            spell=struct.pack('<I',value or 0)
            rp=b''.join(sub(sig,raw[:8]+spell+raw[12:] if sig==b'ATKD' else raw) for sig,raw in fields)
        elif name in SCALARS:
            sig,_=SCALARS[name];rows=[(sig,struct.pack('<I',value))]
            if name=='body_parts':rp=replace_group(rp,{sig},rows,sig)
            else:np=replace_group(np,{sig},rows,sig)
        elif name=='packages':np=replace_group(np,{b'PKID'},[(b'PKID',struct.pack('<I',v)) for v in value],b'PKID')
        elif name=='keywords':np=replace_group(np,{b'KSIZ',b'KWDA'},[(b'KSIZ',struct.pack('<I',len(value))),(b'KWDA',struct.pack('<'+'I'*len(value),*value))] if value else [],b'KSIZ')
        elif name in ('spells','race_spells'):
            rows=[(b'SPCT',struct.pack('<I',len(value)))]+[(b'SPLO',struct.pack('<I',v)) for v in value]
            if name=='race_spells':rp=replace_group(rp,{b'SPCT',b'SPLO'},rows,b'SPCT')
            else:np=replace_group(np,{b'SPCT',b'SPLO'},rows,b'SPCT')
        elif name=='factions':np=replace_group(np,{b'SNAM'},[(b'SNAM',struct.pack('<Ib',v['form_id'],v['rank'])) for v in value],b'SNAM')
        elif name=='actor_values':
            old=[raw for sig,raw in npc.subs() if sig==b'PRPS']
            if len(old)>1 or old and len(old[0])%8:raise ValueError('Unsupported donor actor-value property layout')
            existing=list(struct.iter_unpack('<If',old[0])) if old else []
            if len({fid for fid,_ in existing})!=len(existing):raise ValueError('Duplicate donor actor-value property')
            updates={v['form_id']:v['value'] for v in value};merged=[(fid,updates.pop(fid,number)) for fid,number in existing];merged.extend(updates.items())
            np=replace_group(np,{b'PRPS'},[(b'PRPS',b''.join(struct.pack('<If',fid,number) for fid,number in merged))] if merged else [],b'PRPS')
        elif name=='ai':
            original=[v for k,v in npc.subs() if k==b'AIDT']
            if len(original)!=1 or len(original[0])!=24:raise ValueError('AI editing requires the verified 24-byte FO4 AIDT layout')
            raw=bytearray(original[0])
            for key,number in value.items():raw[AI[key][0]]=number
            np=replace_group(np,{b'AIDT'},[(b'AIDT',bytes(raw))],b'AIDT')
        attachments.append({'field':name,'record':target,'status':'authored','value':value,'runtime_verified':False})
    return rp,np,attachments

def describe_settings(race,npc):
    result={};nf=npc.subs();rf=race.subs()
    for name,(sig,_) in SCALARS.items():
        raw=next((v for k,v in (rf if name=='body_parts' else nf) if k==sig),None)
        result[name]=f'{struct.unpack("<I",raw)[0]:08X}' if raw and len(raw)==4 else None
    result['packages']=[f'{struct.unpack("<I",v)[0]:08X}' for k,v in nf if k==b'PKID' and len(v)==4]
    result['factions']=[{'form_id':f'{struct.unpack_from("<I",v)[0]:08X}','rank':struct.unpack_from('<b',v,4)[0]} for k,v in nf if k==b'SNAM' and len(v)==5]
    result['keywords']=[f'{fid:08X}' for k,v in nf if k==b'KWDA' and len(v)%4==0 for (fid,) in struct.iter_unpack('<I',v)]
    for name,fields in (('spells',nf),('race_spells',rf)):
        result[name]=[f'{struct.unpack("<I",v)[0]:08X}' for k,v in fields if k==b'SPLO' and len(v)==4]
    attacks=[raw for sig,raw in rf if sig==b'ATKD']
    # A mixed donor table has no single override value; omission retains it.
    if attacks and all(len(raw)==44 for raw in attacks):
        spells={struct.unpack_from('<I',raw,8)[0] for raw in attacks}
        if len(spells)==1:
            value=spells.pop();result['attack_spell']=f'{value:08X}' if value else None
    result['actor_values']=[{'form_id':f'{fid:08X}','value':value} for k,v in nf if k==b'PRPS' and len(v)%8==0 for fid,value in struct.iter_unpack('<If',v)]
    ai=next((v for k,v in nf if k==b'AIDT'),b'');result['ai']={k:ai[offset] for k,(offset,_) in AI.items()} if len(ai)==24 else None
    return result
