"""Repaint and retime the base game's looping native gnat swarm for luminous beetles."""
from pathlib import Path
import io
import sys

HERE=Path(__file__).resolve().parent
PROJECT=HERE.parent
GAME=PROJECT.parents[2]
sys.path.insert(0,str(GAME/'Tools/BlenderEffectWorkshop/fo4_effect_workshop'))
import native
codec=native.dependencies(GAME)
from ba2_assets import read_asset
doc=codec.from_stream(io.BytesIO(read_asset(GAME/'Data/Fallout4 - Meshes.ba2','meshes/critters/gnat/gnatswarm01.nif')))
doc.roots[0].name='MoonGardenFireflies'
for b in doc.blocks:
    kind=type(b).__name__
    if kind=='BSEffectShaderProperty':
        b.shader_flags_1=1<<31;b.shader_flags_2=1<<5
        b.source_texture=r'Textures\MoonGarden\Lampyrid.dds'
        b.base_color_scale=2.8;b.lighting_influence=0
    elif kind=='NiAlphaProperty':
        b.flags.destination_blend_mode=0
    elif kind=='NiFloatInterpolator':
        b.value=4.0
    elif kind=='NiPSysMeshEmitter':
        b.initial_radius=2.7;b.radius_variation=.77;b.life_span=4.6;b.life_span_variation=1.5
        b.speed=24;b.speed_variation=13;b.declination_variation=.43
    elif kind=='BSTriShape' and b.name=='EmitGEo:0':
        b.scale*=1.24
    elif kind=='BSPSysSimpleColorModifier':
        b.fade_in_percent=.17;b.fade_out_percent=.77
    elif kind=='BSPSysLODModifier':
        b.active=False
    elif kind=='NiBoolData':
        for key in b.data.keys:key.value=1
    elif kind=='NiParticleSystem':
        b.bounding_sphere.radius=205
target=PROJECT/'stage/Data/Meshes/MoonGarden/Fireflies.nif'
buf=io.BytesIO();codec.to_stream(doc,buf);target.write_bytes(buf.getvalue())
check=codec.from_stream(io.BytesIO(target.read_bytes()))
assert any(getattr(b,'source_texture','')==r'Textures\MoonGarden\Lampyrid.dds' for b in check.blocks)
