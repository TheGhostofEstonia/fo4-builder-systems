# Pond Botanicals for Texture Workshop

Paint floating leaves, flower petals and emergent stems with 16 original material sets and three grayscale brush stencils. Each 512 × 512 material contains sRGB base color, an OpenGL tangent-space normal map and linear roughness. The PNGs can also be used independently of Blender. All artwork is generated from pigment, vein and relief fields in `generate.py`. The reference photographs are not distributed with the pack.

## Install

Extract the pack and run the following from this folder. Pass the directory containing Texture Workshop's `__init__.py`. Installation requires Python 3 and write access to that add-on. It copies the material sets and registers the three stencil masks, reusing their existing IDs on subsequent installs.

```sh
python install.py "/path/to/scripts/addons/texture_workshop"
```

Reopen Blender. In the 3D Viewport press **N → Texture Lab**, choose the installed `assets/custom/PondBotanicals` folder and click **Scan folder**. Choose a material set to paint. Under **Material detail stencils**, select a **Pond** stencil with a material paint brush active. You can also scan the extracted `materials` directory directly.

## Materials

| Surface | Sets | UV placement |
|---|---|---|
| Waxy lily pads | Jade, bronze, speckled and olive | Center the petiole attachment on the radial vein hub. Put the rim near the tile edge. |
| Flower petals | Porcelain, amethyst, carmine and hyacinth eye | Center the midrib across U. The hyacinth eye sits at about 36% of the image height from the top. |
| Leaf blades | Mosaic, frogbit, hyacinth and copper | Keep the midrib centered and use the blade edges for the colored margins. |
| Plant details | Gold stamen, spongy petiole, blush sepal and fibrous root | Wrap stems lengthwise. Align filament grain along the sepals. |

The **RadialPadVeins**, **PetalSilk** and **PinnateLeafVeins** stencils can paint any Workshop material. White reveals the selected material. Rotate each stencil to follow the growth direction of the mesh.

## Regenerate

Install NumPy and Pillow in a Python environment, then run `python generate.py`. The generator rebuilds every map and stencil from fixed seeds. Adjust the palette and fields in the generator to create a different plant family. For a DirectX target, invert the normal map's green channel once at export. Keep the supplied normal and roughness maps in non-color space.
