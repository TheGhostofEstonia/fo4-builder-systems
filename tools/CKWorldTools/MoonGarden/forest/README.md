# Spruce woodland

The forest occupies the far banks and the land directly behind the shrine in the existing MoonGarden interior. Its planting follows the authored terrain surface. Ferns and flowers begin at the back of the stone apron. Young spruce fill the middle ground and mature crowns form the rear skyline. Their heights step down on the moon's sightline from the entry.

## Specimens

The two Norway spruces are in [NorwaySpruce.blend](spruce/NorwaySpruce.blend). Their source artwork, botanical references and texture prompts are in [the spruce art notes](spruce/art/ArtDirection.md).

[ForestFloor.blend](ForestFloor.blend) contains three fungi and two invented luminous plants. The fly agaric has a bulbous foot, a skirt, cream gills and raised patches on its red cap. The chanterelle has a wavy, depressed cap and ridges on its underside. The amethyst deceiver has thinner lilac stems and widely spaced gills. The two luminous species are a nodding green moonbell and a violet star rosette. Their emission maps concentrate light along leaf veins, corolla margins and anthers. [Woodland Trust fly agaric reference](https://www.woodlandtrust.org.uk/trees-woods-and-wildlife/fungi-and-lichens/fly-agaric) · [Woodland Trust chanterelle reference](https://www.woodlandtrust.org.uk/trees-woods-and-wildlife/fungi-and-lichens/chanterelle/) · [Wildlife Trusts amethyst deceiver reference](https://www.wildlifetrusts.org.uk/wildlife-explorer/fungi/amethyst-deceiver)

The fungus cap and leaf maps begin with the original [woodland macro sheet](art/Woodland-macro.png). [ArtDirection.txt](art/ArtDirection.txt) contains the built-in ImageGen prompt. Rebuild the diffuse, tangent normal, specular and emission maps with `paint_floor.py` using the Texture Workshop Python environment. Run `floor_models.py` with Blender in background mode to export the five NIFs and packed source. Run `forest_layout.py` after rebuilding grass or changing model bounds, before rebuilding the cell plugin.

The spatial planting behind the shrine is defined in `north_grove.py`. [The north ground check](north-ground-check.json) measures distances to the authored planting across dry terrain, including the middle of the formerly open area.

## Wind

Run `grove_wind.py` in Blender after changing a source flower, grass section or bank plant. It paints two vertex weights onto the existing geometry. The fixed bone holds the roots and the second bone moves the tips. On the slopes, the weights follow each vertex's height above the actual terrain. Grass remains batched by terrain section.

The two spruce wind variants and their editable scene are in `spruce/`. Each variant has three independently pivoted crown sections. The cell builder selects wind variants north of the shrine apron while preserving the original placed reference IDs. The shared wind and gust timings are in `runtime-native/wind_field.h` at the project root.
