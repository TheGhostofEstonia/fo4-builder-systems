"""Compile placement contracts in Creation Kit units. Angles in placed REFRs are radians."""
import json
from pathlib import Path
from landscape.garden import trees

here=Path(__file__).resolve().parent
def asset(name, mesh, number, ref, bounds, persistent=False):
    return dict(id='MoonGarden'+name,local=number,mesh='MoonGarden\\'+mesh,bounds=bounds,
        refs=[dict(id='MoonGarden'+name+'Ref',pos=[0,0,0],rot=[0,0,0],local=ref,persistent=persistent)])
scene=[
    asset('Sky','NightSky.nif',0x880,0x920,[-21010]*3+[21010]*3),
    asset('Font',r'Shrine\Font.nif',0x881,0x921,[-165,-165,-12,165,165,245]),
    asset('FountainWater',r'Shrine\FountainWater.nif',0x882,0x922,[-140,-140,35,140,140,165]),
    asset('Minute',r'Shrine\Minute.nif',0x883,0x923,[-125,-125,45,125,125,112],True),
    asset('Hour',r'Shrine\Hour.nif',0x884,0x924,[-125,-125,45,125,125,112],True),
    asset('Sanctuary',r'Shrine\Sanctuary.nif',0x886,0x925,[-186,-139,-2,186,139,238]),
    asset('Cherry','FloweringCherry.nif',0x885,0,[-331,-321,-20,309,331,558])
]
scene[-1]['refs']=[dict(id=f'MoonGardenCherry{i+1:02d}',local=0x940+i,**row) for i,row in enumerate(trees())]
(here/'scene-assets.json').write_text(json.dumps(scene,indent=2))

