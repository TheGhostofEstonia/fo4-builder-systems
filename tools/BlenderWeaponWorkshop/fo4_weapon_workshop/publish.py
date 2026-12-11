"""Build standalone rigid Fallout 4 weapon records and both native model variants."""
import hashlib
import io
import json
import msvcrt
import os
from pathlib import Path
import re
import struct
import sys
import tempfile

import bpy
import numpy as np

PROFILES = {'ONE_HAND': 0xFDC7D, 'TWO_HAND': 0x8E736, 'LASER_RIFLE': 0x9983B}
LASER_LONG_BARREL = 0x91FB5
BEAMS=(('RED','Red laser','Standard red rifle beam'),('BLUE','Institute blue','Light-blue Institute rifle beam'))
PROJECTILES={'RED':0x9C663,'BLUE':0x12602C}
GAME = Path(r'D:\SteamLibrary\steamapps\common\Fallout 4')


def build_art(context, collection, target, game):
    from texture_workshop import nif_export as writer, nif_collision
    from ba2_assets import read_asset
    writer.preflight()
    lib = writer._library()
    _, _, units = nif_collision.preflight(lib)
    scale = context.scene.unit_settings.scale_length * units
    graph = context.evaluated_depsgraph_get()
    nif = lib.NifFile()
    nif.initialize('FO4', str(target), 'NiNode', 'WorkshopArt')
    bounds = []
    checked = set()
    count = 0
    for obj in sorted(collection.all_objects, key=lambda ob: ob.name):
        if obj.type != 'MESH':
            continue
        ev = obj.evaluated_get(graph)
        mesh = ev.data
        slots = {p.material_index for p in mesh.polygons}
        if len(slots) != 1:
            raise ValueError(f'{obj.name}: use one material per mesh part with faces.')
        idx = slots.pop()
        mat = ev.material_slots[idx].material if idx < len(ev.material_slots) else None
        if not mat or not mat.fo4_weapon_bgsm:
            raise ValueError(f'{obj.name}: assign a Blender material and its Fallout BGSM.')
        rel = writer._relative(mat.fo4_weapon_bgsm, '.bgsm')
        shader = 'materials\\' + rel
        if shader not in checked:
            loose = game/'Data'/shader
            raw = loose.read_bytes() if loose.is_file() else read_asset(game/'Data/Fallout4 - Materials.ba2', shader)
            if raw[:4] != b'BGSM':
                raise ValueError('Invalid native material: ' + shader)
            checked.add(shader)
        for verts, tris, uvs, normals in writer._chunks(ev, scale):
            pts = np.asarray(verts)
            lo, hi = pts.min(axis=0), pts.max(axis=0)
            bounds.extend([lo,hi])
            props = lib.BSTriShapeBuf()
            props.hasFullPrecision = props.hasVertices = props.hasNormals = props.hasUV = 1
            center = (lo + hi) / 2
            props.boundingSphereCenter[:] = center
            props.boundingSphereRadius = float(np.linalg.norm(pts-center, axis=1).max())
            count += 1
            shape = nif.createShapeFromData(f'Art{count:03}', verts, tris, uvs, normals, props=props)
            writer._shader(shape, shader, {}, None, 0)
    if not count:
        raise ValueError('Choose an artwork collection containing meshes.')
    nif.save()
    all_points = np.asarray(bounds)
    box = [*np.floor(all_points.min(axis=0)), *np.ceil(all_points.max(axis=0))]
    if any(v < -32768 or v > 32767 for v in box):
        raise ValueError('The geometry exceeds Fallout object bounds. Check scene scale.')
    return struct.pack('<6h', *map(int,box)), count


def model_variant(codec, donor, art, count):
    # Keep the native weapon root, grip metadata, connect points and Havok body.
    # Replace all old display geometry, including the donor-specific blood shell.
    doc = codec.from_stream(io.BytesIO(donor))
    root, = doc.roots
    if not root.children or any(type(child).__name__ != 'BSTriShape' for child in root.children):
        raise ValueError('Unexpected donor weapon hierarchy.')
    artwork = codec.from_stream(io.BytesIO(art))
    if artwork.version != doc.version or artwork.bs_header.bs_version != doc.bs_header.bs_version:
        raise ValueError('Artwork and weapon use different NIF versions.')
    for block in artwork.blocks:
        # nifgen resolves block indices through the owning document on write.
        block._context = doc
    shapes = list(artwork.roots[0].children)
    if len(shapes) != count:
        raise ValueError('Mesh writer lost part of the artwork.')
    root.num_children = len(shapes)
    root.reset_field('children')
    root.children[:] = shapes
    out = io.BytesIO()
    codec.to_stream(doc, out)
    data = out.getvalue()
    check = codec.from_stream(io.BytesIO(data))
    original = codec.from_stream(io.BytesIO(donor))
    def physics(raw, doc):
        i, = (i for i,b in enumerate(doc.blocks) if type(b).__name__ == 'bhkPhysicsSystem')
        start = doc.blocks[i].io_start
        return raw[start:start+doc.block_size[i]]
    if physics(data,check) != physics(donor,original) or len(check.roots[0].children) != count:
        raise ValueError('Native weapon round-trip verification failed.')
    return data


def rifle_template(record, receivers):
    """Keep the unconditional default assembly, substituting our barrel and a rifle stock."""
    data = bytearray(next(v for k,v in record.subs() if k == b'OBTS'))
    count, = struct.unpack_from('<I', data)
    if len(data) != 18 + count * 7 or data[14:16] != b'\x01\x00':
        raise ValueError('Unexpected default laser weapon template.')
    replacements = {0x9983D: 0x01000802, 0x99836: 0x91FB6}
    if receivers:
        replacements[0x12ECED]=0x01000809
    for offset in range(18, len(data), 7):
        source, = struct.unpack_from('<I', data, offset)
        if source in replacements:
            struct.pack_into('<I', data, offset, replacements.pop(source))
    if replacements:
        raise ValueError('Missing standard laser grip or barrel in donor template.')
    return bytes(data)


def mod_operations(donor):
    raw=dict(donor.subs())[b'DATA']
    n,=struct.unpack_from('<I',raw,4)
    head=len(raw)-24*n
    if head<16 or raw[10:14]!=b'WEAP':
        raise ValueError('Unexpected weapon mod property array')
    return bytearray(raw[:head]),[raw[j:j+24] for j in range(head,len(raw),24)]


def encode_operations(head,ops):
    struct.pack_into('<I',head,4,len(ops))
    return bytes(head)+b''.join(ops)


def emitter_operations(barrel,receiver):
    head,ops=mod_operations(barrel)
    if receiver:
        # The receiver chooses the laser animation graph independently of the beam.
        ops=[o for o in ops if struct.unpack_from('<II',o,8)!=(31,0x99832)]
    return head,ops


def attachment_records(cfg, stem, paths, barrel, emitter_loose, receiver, receiver_loose, ingredients):
    from game_test.plugin_records import Record, packed, sub, zstr
    u32=lambda value:struct.pack('<I',value)
    mods=[]
    loose=[]
    recipes=[]
    def add(donor, loose_form, mod_id, loose_id, recipe_id, suffix, name, desc, data, model):
        editor=stem+suffix
        replacements={b'EDID':zstr(editor),b'FULL':zstr(name),b'DESC':zstr(desc),
                      b'MODL':model,b'MNAM':u32(0x01000808),b'LNAM':u32(loose_id),b'DATA':data}
        payload=b''.join(sub(k,replacements.get(k,v)) for k,v in donor.subs() if k!=b'MODT')
        mods.append(packed(Record(b'OMOD',mod_id,donor.flags,payload,donor.tail)))
        names={b'EDID':zstr('miscmod_'+editor),b'FULL':zstr(cfg.title.strip()+' - '+name)}
        payload=b''.join(sub(k,names.get(k,v)) for k,v in loose_form.subs())
        loose.append(packed(Record(b'MISC',loose_id,loose_form.flags,payload,loose_form.tail)))
        payload=sub('EDID',zstr('co_'+editor))+sub('FVPA',ingredients)+sub('CNAM',u32(mod_id))+sub('INTV',struct.pack('<H',1))
        recipes.append(packed(Record(b'COBJ',recipe_id,0,payload,donor.tail)))

    def form_prop(op,prop,form):
        return struct.pack('<6I',4,op,prop,form,0,0)

    def float_prop(prop,value):
        return struct.pack('<IIIfII',1,0,prop,value,0,0)

    if emitter_loose:
        for i,(name,beam,path) in enumerate(zip((cfg.first_name.strip(),cfg.second_name.strip()),
                (cfg.first_beam,cfg.second_beam),paths,strict=True)):
            head,ops=emitter_operations(barrel,receiver)
            ops.append(form_prop(0,80,PROJECTILES[beam]))
            desc={'RED':'Projects a red laser beam.','BLUE':'Projects a light-blue Institute beam.'}[beam]
            add(barrel,emitter_loose,0x01000802+i,0x01000804+i,0x01000806+i,
                ('_Emitter','_Emitter02')[i],name,desc,encode_operations(head,ops),zstr(path))
    if receiver:
        for i,rpm in enumerate((cfg.semi_rpm,cfg.auto_rpm)):
            head,ops=mod_operations(receiver)
            # Replace the donor's automatic sound keyword operation for each mode.
            ops=[o for o in ops if struct.unpack_from('<II',o,8)!=(31,0xA191C)]
            ops.extend([struct.pack('<6I',2,0,25,i,i,0),form_prop(2 if i else 1,31,0xA191C),
                        float_prop(4,60.0/rpm)])
            if i:
                # The rapid laser graph cycles in about 110 ms at speed 1.
                # Automatic playback scales with Speed. Semi-auto gates clicks with AttackDelaySec.
                ops.extend([form_prop(1,31,0x99832),form_prop(2,31,0x99833),form_prop(2,31,0x4A0A2),
                            float_prop(0,rpm*.110/60.0)])
            name=('Semi-Auto Receiver','Full-Auto Receiver')[i]
            add(receiver,receiver_loose,0x01000809+i,0x0100080B+i,0x0100080D+i,
                ('_ReceiverSemi','_ReceiverAuto')[i],name,f'{name}. Target fire rate {rpm} RPM.',
                encode_operations(head,ops),dict(receiver.subs())[b'MODL'])
    keyword=sub('EDID',zstr('ma_'+stem))+sub('CNAM',bytes.fromhex('ffffff00'))+sub('TNAM',u32(5))
    return b''.join(mods),b''.join(loose),b''.join(recipes),packed(Record(b'KYWD',0x01000808,0,keyword,barrel.tail))


def weapon_plugin(record, cfg, stem, bounds, paths, barrel=None, loose_donor=None, receiver=None, receiver_loose=None):
    from game_test.plugin_records import Record, packed, group, sub, zstr
    # Strip donor object templates and localized names. The custom model is the
    # complete weapon instead of an attachment on a randomly generated instance.
    keep = {b'PTRN',b'ETYP',b'BIDS',b'BAMT',b'YNAM',b'ZNAM',b'KSIZ',b'KWDA',b'CRDT',b'INAM',b'FNAM'}
    if barrel:
        keep.update((b'APPR',b'LNAM',b'WAMD',b'WZMD'))
    extra_keywords=([0x01000808] if loose_donor or receiver else [])+([0x99832] if receiver else [])
    fields = []
    in_templates = False
    for tag, value in record.subs():
        if tag == b'OBTE':
            if barrel:
                fields.extend((sub('OBTE',struct.pack('<I',1)),sub('OBTF',b''),
                               sub('FULL',zstr(cfg.title.strip())),sub('OBTS',rifle_template(record,bool(receiver))),sub('STOP',b'')))
            in_templates = True
        if in_templates:
            if tag == b'STOP': in_templates = False
            continue
        if tag == b'EDID': value=zstr(stem)
        elif tag == b'FULL': value=zstr(cfg.title.strip())
        elif tag == b'OBND': value=value if barrel else bounds
        elif tag == b'MODL': value=value if barrel else zstr(paths[0])
        elif tag == b'MOD4': value=zstr(paths[1])
        elif tag==b'KSIZ' and extra_keywords:
            value=struct.pack('<I',struct.unpack('<I',value)[0]+len(extra_keywords))
        elif tag==b'KWDA' and extra_keywords:
            value+=b''.join(struct.pack('<I',k) for k in extra_keywords)
        elif tag == b'DNAM':
            if len(value)!=132: raise ValueError('Unknown Fallout weapon data layout.')
            data=bytearray(value)
            struct.pack_into('<fIH',data,59,cfg.weight,cfg.value,0 if barrel else cfg.damage)
            value=bytes(data)
        elif tag == b'DAMA' and barrel:
            kind, amount = struct.unpack('<II',value)
            if kind != 0x60A81: raise ValueError('Unexpected laser damage type.')
            value=struct.pack('<II',kind,cfg.damage)
        elif tag not in keep: continue
        fields.append(sub(tag,value))
    fid=0x01000800
    ingredients=struct.pack('<4I',0x1FA9C,1,0x1FAA4,1)
    recipe=b''.join(sub(t,v) for t,v in [
        (b'EDID',zstr('co_'+stem)),(b'FVPA',ingredients),(b'CNAM',struct.pack('<I',fid)),
        (b'BNAM',struct.pack('<I',0x102158)),(b'FNAM',struct.pack('<I',0x6980C)),(b'INTV',struct.pack('<H',1))])
    count=(9 if loose_donor else (3 if barrel else 2))+(6+int(not loose_donor) if receiver else 0)
    next_id=0x80F if receiver else 0x800+count
    header=sub('HEDR',struct.pack('<fII',1,count,next_id))+sub('CNAM',zstr('Fallout Weapon Workshop'))+sub('MAST',zstr('Fallout4.esm'))+sub('DATA',bytes(8))
    def rec(tag, id_, payload, flags=0):
        return packed(Record(tag,id_,flags,payload,record.tail))
    result=rec(b'TES4',0,header)
    recipes=rec(b'COBJ',fid+1,recipe)
    mods=b''
    if loose_donor or receiver:
        mods,loose,extra,keyword=attachment_records(cfg,stem,paths,barrel,loose_donor,receiver,receiver_loose,ingredients)
        result+=group(b'KYWD',0,keyword)+group(b'MISC',0,loose)
        recipes+=extra
    result+=group(b'WEAP',0,rec(b'WEAP',fid,b''.join(fields),record.flags if barrel else 0))+group(b'COBJ',0,recipes)
    if barrel and not loose_donor:
        updates={b'EDID':zstr(stem+'_Emitter'), b'FULL':zstr(cfg.title.strip()+' emitter'), b'MODL':zstr(paths[0])}
        if receiver:
            updates[b'DATA']=encode_operations(*emitter_operations(barrel,receiver))
        payload=b''.join(sub(k,updates.get(k,v)) for k,v in barrel.subs() if k not in (b'MODT',b'DESC'))
        mods=rec(b'OMOD',fid+2,payload)+mods
    if mods:
        result+=group(b'OMOD',0,mods)
    return result


def publish(context):
    from fo4_effect_workshop import native
    cfg=context.scene.fo4_weapon
    game=Path(bpy.path.abspath(cfg.game)).resolve()
    pipeline=str(game/'Tools/FalloutAnimationPipeline')
    if pipeline not in sys.path:
        sys.path.insert(0,pipeline)
    from ba2_assets import read_asset
    from game_test.plugin_records import records
    from installation import transact, digest, enabled_lists
    if not cfg.art or not any(c==cfg.art for c in [context.scene.collection,*context.scene.collection.children_recursive]):
        raise ValueError('Choose an artwork collection in the active scene.')
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,40}',cfg.asset_id) or not cfg.title.strip() or '\0' in cfg.title:
        raise ValueError('Use a letter-led asset ID with letters, digits or underscores and a display name.')
    data=Path(bpy.path.abspath(cfg.output)).resolve() if cfg.output else game/'Data'
    stem='UPTW_'+cfg.asset_id
    # A released plugin's filename is part of its identity in Fallout save files.
    package='UPTW_VesperPrism' if stem=='UPTW_ExpRifle01' else stem
    target=data/(package+'.esp')
    hist=game/'Tools/BlenderWeaponWorkshop/exports'/hashlib.sha256(str(data).casefold().encode()).hexdigest()[:16]
    hist.mkdir(parents=True,exist_ok=True)
    manifest=hist/(package+'.json')
    with (hist/'publish.lock').open('a+b') as lock:
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        donor=next(r for r in records(game/'Data/Fallout4.esm',{b'WEAP'}) if r.form_id==PROFILES[cfg.profile])
        fields=dict(donor.subs())
        codec=native.dependencies(game)
        changes={}
        paths=[f'Weapons\\{package}\\{suffix}.nif' for suffix in ('World','FirstPerson')]
        barrel=None
        model_tags=(b'MODL',b'MOD4')
        receiver=receiver_loose=loose_donor=None
        if cfg.profile=='LASER_RIFLE':
            barrel=next(r for r in records(game/'Data/Fallout4.esm',{b'OMOD'}) if r.form_id==LASER_LONG_BARREL)
            if cfg.receivers:
                receiver=next(r for r in records(game/'Data/Fallout4.esm',{b'OMOD'}) if r.form_id==0x12ECED)
                loose_id,=struct.unpack('<I',dict(receiver.subs())[b'LNAM'])
                receiver_loose=next(r for r in records(game/'Data/Fallout4.esm',{b'MISC'}) if r.form_id==loose_id)
            fields=dict(barrel.subs())
            paths=[f'Weapons\\{package}\\Emitter.nif']
            model_tags=(b'MODL',)
            if cfg.alternate:
                if cfg.alternate==cfg.art or cfg.alternate not in list(context.scene.collection.children_recursive):
                    raise ValueError('Choose a distinct alternate collection in this scene.')
                names=[cfg.first_name.strip(),cfg.second_name.strip()]
                if not all(names) or names[0].casefold()==names[1].casefold() or any('\0' in n for n in names):
                    raise ValueError('Give the two emitters distinct workbench names.')
                loose_id,=struct.unpack('<I',fields[b'LNAM'])
                loose_donor=next(r for r in records(game/'Data/Fallout4.esm',{b'MISC'}) if r.form_id==loose_id)
                paths.append(f'Weapons\\{package}\\Emitter02.nif')
                model_tags=(b'MODL',b'MODL')
        with tempfile.TemporaryDirectory() as work:
            artfile=Path(work)/'Art.nif'
            bounds,count=build_art(context,cfg.art,artfile,game)
            art=artfile.read_bytes()
            for tag,path in zip(model_tags,paths,strict=True):
                source=fields[tag].rstrip(b'\0').decode()
                donor_nif=read_asset(game/'Data/Fallout4 - Meshes.ba2','meshes/'+source)
                if loose_donor and path==paths[1]:
                    _,count=build_art(context,cfg.alternate,artfile,game)
                    art=artfile.read_bytes()
                changes[data/'Meshes'/path]=model_variant(codec,donor_nif,art,count)
            changes[target]=weapon_plugin(donor,cfg,stem,bounds,paths,barrel,loose_donor,receiver,receiver_loose)
            probe=Path(work)/target.name
            probe.write_bytes(changes[target])
            item,=records(probe,{b'WEAP'})
            recipe=next(records(probe,{b'COBJ'}))
            props=dict(item.subs())
            if barrel:
                attachment=next(records(probe,{b'OMOD'}))
                model_ok=(dict(attachment.subs())[b'MODL']==paths[0].encode()+b'\0' and
                          struct.pack('<I',attachment.form_id) in props[b'OBTS'])
            else:
                model_ok=props[b'MOD4']==paths[1].encode()+b'\0'
            if item.editor_id!=stem or struct.unpack('<I',dict(recipe.subs())[b'CNAM'])[0]!=item.form_id or not model_ok:
                raise ValueError('Weapon/recipe read-back failed.')
        previous=json.loads(manifest.read_text()) if manifest.exists() else {}
        for path,raw in changes.items():
            if not path.resolve().is_relative_to(data): raise ValueError('Output escapes Data.')
            if path.exists() and path.read_bytes()!=raw and previous.get(str(path))!=digest(path):
                raise ValueError('Existing file was edited outside this exporter: '+str(path))
        changes[manifest]=json.dumps({str(p):hashlib.sha256(b).hexdigest() for p,b in changes.items()},indent=2).encode()
        if cfg.enable and data==(game/'Data').resolve():
            local=Path(os.environ['LOCALAPPDATA'])/'Fallout4'
            for path,raw in enabled_lists(local,target.name).items():
                lines=path.read_text(encoding='utf-8-sig').casefold().splitlines() if path.exists() else []
                entry=('*' if path.name.lower()=='plugins.txt' else '')+target.name.casefold()
                if entry not in lines: changes[path]=raw
        changes={p:b for p,b in changes.items() if not p.exists() or p.read_bytes()!=b}
        receipt=transact(changes,history=hist/package,label='Publish '+stem)['receipt'] if changes else None
    return {'plugin':str(target),'parts':count,'receipt':receipt}

