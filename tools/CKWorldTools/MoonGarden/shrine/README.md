# Clock fountain and open stone sanctuary

The five Fallout meshes share one horizontal origin. Place all five at the shrine’s ground elevation with zero initial roll and pitch. The south side faces the approach. Positive Y points toward XII. At noon both hand meshes point toward XII. Each mesh includes its own elevation above the basin.

| Mesh under `Meshes/MoonGarden/Shrine` | Contents |
|---|---|
| `Sanctuary.nif` | Four chamfered granite piers and flared capitals, two curved side eaves, one rear lintel, and static collision with open passage between the piers. |
| `Font.nif` | Stone basin, Roman numerals and sixty minute marks, spindle and tray, original plum mohair bear and hybrid tea rose, and static collision. |
| `Hour.nif` and `Minute.nif` | Independent, centered hands. Their gilded tips reach 77 and 98 units north at rest. |
| `FountainWater.nif` | Water surface, eight parabolic jets and splash rings, with a native four-second looping UV controller. |

`ClockFountain.blend` contains the separate editable pieces, packed texture images and three inspection cameras. The Blender preview sets the hands to 2:48. The game positions the exported hands from its clock controller.

The round carved rim takes its proportions from Japanese garden basins. The head of the original rose uses 36 modelled petals. The rose’s compound leaves have serrated margins, and the bear has separate ear lining, suede pads, glass eyes, stitched facial features and short geometry fibres.

### Visual references

- Circular stone basin at Ryōan-ji and its incised rim. [Japan National Tourism Organization](https://business.jnto.go.jp/en/spot/1145/) · [Close-up photograph by Peter 111](https://commons.wikimedia.org/wiki/File:Tsukubai.JPG)
- Shape, rich red petals and dark glossy foliage of a high-centred hybrid tea rose. [Royal Horticultural Society, Ingrid Bergman](https://www.rhs.org.uk/plants/93134/rosa-ingrid-bergman-poulman-ht/details)
- Mohair pile, seated jointed proportions and embroidered nose. [Steiff, Howie teddy bear](https://www.steiff.com/en/howie-teddy-bear-027826)

The references informed the model. All packaged geometry and texture maps were made for this scene. Run `materials.py` in the installed Texture Workshop Python environment, then run `model.py` in background Blender with the local workshop add-ons enabled. `preview.py` renders the three studio views from the saved source. `delivery.json` records exported bounds and mesh counts.
