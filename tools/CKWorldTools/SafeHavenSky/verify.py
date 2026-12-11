"""Read the installed plugin and NIFs independently of their writers."""
from collections import Counter
import hashlib
from pathlib import Path
import struct
import sys
from weather import GAME,HERE,PLUGIN,STAGE,PHASES,QUEST,CLIMATE,MASTER
from game_test.plugin_records import records
sys.path.insert(0,str(GAME/'Tools/BlenderEffectWorkshop/fo4_effect_workshop'))
import native
codec=native.dependencies(GAME)


def verify():
    data=GAME/'Data'
    for f in STAGE.rglob('*'):
        if f.is_file():assert hashlib.sha256(f.read_bytes()).digest()==hashlib.sha256((data/f.relative_to(STAGE)).read_bytes()).digest(),f
    forms=list(records(data/PLUGIN))
    assert [v.rstrip(b'\0').decode() for k,v in forms[0].subs() if k==b'MAST']==['Fallout4.esm',MASTER]
    by_id={r.form_id:r for r in forms}
    world,=[r for r in forms if r.signature==b'WRLD']
    original,=[r for r in records(data/MASTER,{b'WRLD'}) if r.form_id==world.form_id]
    assert [s for s in world.subs() if s[0]!=b'CNAM']==[s for s in original.subs() if s[0]!=b'CNAM']
    assert int.from_bytes(dict(world.subs())[b'CNAM'],'little')==CLIMATE
    expected=struct.pack('<IiI',PHASES['Cycle'],100,0)
    assert dict(by_id[CLIMATE].subs())[b'WLST']==expected
    region,=[r for r in forms if r.signature==b'REGN']
    assert int.from_bytes(dict(region.subs())[b'WNAM'],'little')==world.form_id
    assert dict(region.subs())[b'RDWT']==expected
    assert (data/'Seq/SafeHavenSky.seq').read_bytes()==struct.pack('<I',QUEST)
    assert (data/'Scripts/SafeHavenSkyClock.pex').is_file()
    for phase,fid in PHASES.items():
        weather=by_id[fid]
        path=dict(weather.subs())[b'MODL'].rstrip(b'\0').decode()
        with (data/'Meshes'/path).open('rb') as stream:doc=codec.from_stream(stream)
        shapes=doc.roots[0].children
        assert len(shapes)==({'Cycle':44,'Squall':44,'Afterglow':44,'Night':5}.get(phase,3))
        assert len({s.name for s in shapes})==len(shapes)
        assert not any('Collision' in type(b).__name__ for b in doc.blocks)
        for shape in shapes:
            tex=data/shape.shader_property.source_texture
            raw=tex.read_bytes()
            assert raw[:4]==b'DDS ' and raw[84:88]==b'DX10'
            h,w=struct.unpack_from('<II',raw,12)
            assert struct.unpack_from('<I',raw,28)[0]==max(w,h).bit_length()
            assert struct.unpack_from('<I',raw,128)[0]==98
        controls=[b for b in doc.blocks if type(b).__name__=='BSEffectShaderPropertyFloatController']
        for c in controls:
            keys=c.interpolator.data.data.keys
            assert list(k.time for k in keys)==sorted(k.time for k in keys)
            assert c.flags.active and c.start_time==keys[0].time and c.stop_time==keys[-1].time
            offset=c.controlled_variable.name=='U_OFFSET'
            assert (abs(keys[-1].value-keys[0].value)==1 if offset else abs(keys[-1].value-keys[0].value)<1e-5)
        print(phase,len(shapes),'surfaces',len(controls),'cyclic channels')
    for r in forms:
        if r.signature==b'MSTT':
            path=dict(r.subs())[b'MODL'].rstrip(b'\0').decode()
            with (data/'Meshes'/path).open('rb') as f:doc=codec.from_stream(f)
            shapes=doc.roots[0].children
            if 'Bolt' in r.editor_id:assert [s.name for s in shapes]==['Colored corona','Return stroke','Impact scatter in ground haze']
            elif 'Groundfall' in r.editor_id:assert len(shapes)==20 and all(s.controller for s in shapes)
            elif 'SurfaceFall' in r.editor_id:
                assert {s.name for s in shapes}=={*(f'Falling fleck {i}' for i in range(160)),*(f'Water wave {i}' for i in range(32))}
            else:assert [s.name for s in shapes]==['Ground mist','Basin mist','Distant mist']
            for s in shapes:assert s.num_vertices>3 and (data/s.shader_property.source_texture).is_file()
    for r in forms:
        if r.signature==b'SNDR':
            filename=dict(r.subs())[b'ANAM'].rstrip(b'\0').decode()
            assert (GAME/filename).read_bytes()[:4]==b'RIFF'
    assert dict(by_id[PHASES['Squall']].subs())[b'MNAM']==struct.pack('<I',0x1cce1f)
    assert dict(by_id[PHASES['Afterglow']].subs())[b'MNAM']==struct.pack('<I',0x126ff2)
    print(Counter(r.signature.decode() for r in forms),'installed assets match staging')


if __name__=='__main__':verify()

