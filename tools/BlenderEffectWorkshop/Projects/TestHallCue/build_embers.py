"""Rebuild the low red cinder layer using the workshop's native fire graph in Blender."""
from pathlib import Path
from fo4_effect_workshop import native

here = Path(__file__).resolve().parent
settings = {
    'pFire002': dict(speed=.04, size=.21, life=.65, rate=1.5, brightness=1.15,
                     tint=(1,.24,.055)),
    'pSmallBitsFire001': dict(speed=.16, size=.82, life=.8, rate=.75, brightness=1.2,
                              tint=(1,.32,.065)),
}
model, _ = native.compile_effect(here.parents[3], 'FIRE', settings)
out = here/'Build/SmolderingEmbers.nif'
out.parent.mkdir(exist_ok=True)
out.write_bytes(model)
