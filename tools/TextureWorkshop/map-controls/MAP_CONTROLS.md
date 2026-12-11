# Texture Workshop map controls (2.15)

Map controls adjust the four Fallout 4 texture maps of an object, each one switched on and off independently:

| Control | Fallout map | What it changes |
|---|---|---|
| **Diffuse** | `_d.dds` (BC7 sRGB, RGB) | surface colour |
| **Normal** | `_n.dds` (BC5, red = X, green = Y) | strength of bumps and dents in the lighting |
| **Specular** | `_s.dds` (BC5, red = specular, green = smoothness) | highlight strength and glossiness |
| **Glow** | `_g.dds` (BC7 sRGB) + BGSM emittance | self-lit colour and brightness |

They are found in **3D View › Sidebar › Texture Lab › Texture Workshop › Map controls (diffuse / normal / specular / glow)**.

- **Per object.** The values belong to the object, not the material. Two objects sharing one material can be tinted differently.
- **Exported for real.** *Bake complete material stack* bakes the controls into the exported `_d`, `_n`, `_s` and `_g` files, so what the game shows is the adjusted map. The Blender viewport shows the same adjustment, under Blender's lighting.
- **Off means untouched.** A switched-off channel passes its input through exactly; the export is bit-for-bit what it was without controls. Switching a channel on at its neutral value (white tint, 128 grey, black glow) also changes nothing.
- **Applied last.** On every Principled BSDF of the object's materials, painted layers inside node groups included, the controls act after paint layers, surface detail and vertex blends.

## Entering values

All values in this document are the **0–255 numbers, or the hex code, shown in Blender's colour picker Hex field**.

- **Normal** and **Specular** are *data* colours. The picker's RGB sliders show the same number divided by 255 (128 → 0.502), so either field can be used.
- **Diffuse tint** and **Glow colour** are real colours. Their RGB sliders show Blender's *linear* values (hex `80` = 0.216 on the slider). Use the **Hex** field to match the tables.
- For data colours the **blue channel is ignored**; only red and green do anything.

---

## Diffuse — tint colour

The base colour is multiplied by the tint. In 0–255 terms each channel ends up at roughly **original × tint ÷ 255**. The multiplication happens in linear light, which is how Fallout blends it too.

| Tint (hex) | Effect on the final object |
|---|---|
| `FFFFFF` | unchanged (neutral) |
| `C0C0C0` | about 75 % as bright |
| `808080` | about half as bright |
| `404040` | about a quarter as bright; heavily soiled |
| `000000` | black |
| `FF8080` | redder: green and blue halved, red kept |
| `C08060` | warm rust-brown cast |
| `A0B0FF` | cold blue cast, slightly darker |
| `E0D8C8` | dusty and faded |

- **Limits.** A tint can only darken or shift hue. To brighten, type values above 1.0 into the RGB sliders; up to 4 is allowed, and 2.0 doubles the linear brightness. Exported colour is clipped at 255.
- **Alpha.** Alpha and cut-out edges are not affected.

---

## Normal — bump scale colour

**Red** scales bumps along X, **green** along Y. Each multiplier is **value ÷ 128**:

| Red / Green | Bump multiplier | Effect on the final object |
|---|---|---|
| 0 | 0 × | perfectly flat; no relief in the lighting |
| 32 | 0.25 × | barely there |
| 64 | 0.5 × | softened, worn smooth |
| 96 | 0.75 × | slightly softened |
| **128** | **1 ×** | **unchanged (neutral)** |
| 160 | 1.25 × | slightly stronger |
| 192 | 1.5 × | clearly deeper |
| 224 | 1.75 × | strong |
| 255 | ≈ 2 × | maximum; deep relief, can look harsh at grazing light |

**Axes**
- X is the horizontal direction of the texture (U) and Y the vertical one (V). At export these are the red and green channels of the written `_n` map.
- Using equal red and green (e.g. `C0C0` = 1.5 ×) keeps bumps uniform.
- Unequal values stretch the relief in one direction, for example grain along wood or brushed metal.

**Behaviour**
- The adjusted normal is renormalised, so the `_n` map stays valid. Mesh shape and silhouette never change.
- **Lighting only.** Bumps read only from lighting; physics and collision are unaffected.
- **Requires UVs.** The control needs a UV map. Without one the surface reads as flat while Normal is on.

---

## Specular — specular / smoothness colour

**Red** controls *specular*, the strength of reflections and highlights (the `_s` red channel). **Green** controls *smoothness*, how tight and glossy they are (the `_s` green channel; Blender roughness is 1 − smoothness).

Both channels use the same curve. Below 128 the value is scaled toward 0, and above 128 it is pushed toward full:

- value ≤ 128: result = original × value ÷ 128
- value > 128: result = original + (1 − original) × (value − 128) ÷ 127

Example: a surface whose specular (or smoothness) starts at 102 (0.4):

| Red / Green | Result | Effect on the final object |
|---|---|---|
| 0 | 0 | **off**: no highlight (red) / completely rough, chalky (green) |
| 32 | 26 | very weak / very rough |
| 64 | 51 | half: dull, satin |
| 96 | 77 | slightly reduced |
| **128** | **102** | **unchanged (neutral)** |
| 160 | 141 | a bit shinier |
| 192 | 179 | shiny: lacquer, wet look |
| 224 | 218 | very shiny |
| 255 | 255 | **full**: strongest highlight (red) / mirror-tight gloss (green) |

**Typical combinations**
- **Wet surfaces:** high green (≈ 230) with moderately high red.
- **Dust and rust:** low both (≈ 40).
- **Polished metal:** both high (≈ 220–230).

**Interactions**
- **BGSM multipliers.** The BGSM *Specular multiplier* and *Smoothness multiplier* still scale the result in game, on top of the map.
- **Metalness policy.** With *Specular source › Metalness to reflectance*, red scales the reflectance worked out from metallic and base colour, so the control works in both specular modes.

---

## Glow — glow colour, strength and replace

| Setting | Meaning |
|---|---|
| Glow colour | colour of the light the surface emits. **Black adds nothing** (neutral) |
| Glow strength | multiplies the colour; 1 = as picked, 4 = four times brighter |
| Replace existing glow | off: add to any glow the material already has (painted glow, emissive maps). On: discard it and use only this colour |

**How it lands in the game**
- The export finds the brightest glow value.
- **Above 1** (strength above 1, or bright colours added together): the colour is divided by that peak and written into `_g.dds`. The BGSM emittance becomes peak × the export *Glow multiplier*. The texture keeps its full colour precision, and strength moves into the material.
- **1 or below:** the colour is written as it is, and the emittance is the *Glow multiplier* alone.

| Glow colour / strength | Effect on the final object |
|---|---|
| `000000`, any | no added glow |
| `FFFFFF` / 1 | soft white self-lighting; unaffected by shadows |
| `FF2010` / 4 | bright red neon; `_g` ≈ `FF2010`, emittance ≈ 4 |
| `FFB060` / 2 | warm lamp or incandescent panel |
| `40FF60` / 3 | green terminal-screen glow |
| `000000` + Replace on | removes all glow from the object; no `_g` map is exported |

**Coverage**
- The added glow is uniform over the whole object.
- For glow in only some areas (windows, lit buttons), use a painted layer's glow, or put those faces on their own object.

**In game**
- Glow makes the surface self-lit. It does **not** light the surroundings; add a light in the Creation Kit for that.
- Glow cannot be combined with the *Skin / Facegen profile* (the export refuses it, as before).

---

## Control materials

Control materials are reusable sets of these values, stored as Blender materials named **`TW Control · <name>`**.

- **Storage.** They keep a fake user, so they are saved with the .blend even when unassigned.
- **Preview.** Their preview sphere shows the effect on a neutral grey, bumpy surface.
- **Not assigned to objects.** They are never assigned as an object's material; *Apply to selected* copies their values onto the selected objects.

| Button | Action |
|---|---|
| **Add preset control materials** | creates the presets below; existing ones are left alone |
| **Apply to selected** | copies the chosen control material's values onto the selected mesh objects |
| **Save** | stores the active object's current values as a new control material |
| *(editing the chosen material's values)* | changes the preset; **re-apply** to update objects, which keep their own copy |

### Presets

| Preset | Diffuse tint | Normal R/G | Specular R/G | Glow | Result |
|---|---|---|---|---|---|
| Neutral | off | off | off | off | resets an object to unchanged |
| Rusted | `C08060` | 170 / 170 (1.33 ×) | 60 / 40 | off | warm brown, rougher, deeper pitting |
| Wet | `A8A8A8` | off | 200 / 230 | off | darker, glossy, strong highlights |
| Dusty matte | `E0D8C8` | 100 / 100 (0.78 ×) | 40 / 30 | off | faded, softened, no shine |
| Polished | off | off | 230 / 220 | off | strong, tight highlights |
| Scorched | `4A4038` | 180 / 180 (1.41 ×) | 30 / 20 | off | charred, dark, rough |
| Flat | off | 0 / 0 | off | off | removes all normal-map relief |
| Deep relief | off | 255 / 255 (≈ 2 ×) | off | off | doubles the relief |
| Red neon | off | off | off | `FF2010` × 4 | bright red self-lit |
| Warm lamp | off | off | off | `FFB060` × 2 | warm self-lit |
| Terminal green | off | off | off | `40FF60` × 3 | green self-lit |
| No glow | off | off | off | black, Replace on | strips existing glow |

---

## Workflow

1. Select the mesh. Open **Map controls** and tick the channels to adjust, or pick a control material and press **Apply to selected**.
2. Judge the result in Material Preview or Rendered view.
3. Export with **Fallout 4 export › Bake complete material stack** as usual. The controls are baked into the maps automatically; nothing else needs to be set.
4. The baked preview mesh in the bundle (`baked_mesh.blend`) has its controls reset, because its maps already contain them.

**Refresh / Remove**
- **Refresh.** If a later edit, such as new surface detail or a new painted layer, bypasses the controls, the panel shows *Controls reach N of M surfaces*. **Refresh** puts them back in front. Export always does this on its own disposable copy, so the exported maps are correct either way.
- **Remove.** Resets the selected objects to neutral and takes the control nodes out of their materials, restoring the original links and values.

## Limits

- **Principled BSDF only.** Only Principled BSDF surfaces are controlled. Pure Emission, Diffuse BSDF and Transparent shaders are passed through unchanged.
- **Approximate preview.** Blender's preview is an approximation of Fallout's lighting; confirm the look in game. The numbers written into the maps follow this document exactly.
- **Normal axes.** In the viewport the normal X/Y axes follow the object's active render UV. At export they follow the export UV, which is the same one when *New unique game UV* is off.

## For scripting

- **Values:** `obj.tw_map_controls`:
  - `diffuse_enabled`, `diffuse_tint`
  - `normal_enabled`, `normal_scale`
  - `specular_enabled`, `specular_control`
  - `glow_enabled`, `glow_color`, `glow_strength`, `glow_replace`
- **Helpers:** `texture_workshop.map_controls` has `assign(obj, values)` (no per-property updates), `ensure_object(obj)`, `remove_material(mat)`, `PRESETS` and `apply_material(control_material, objects)`.
- **Node groups:**
  - `TW Map Controls` holds the math.
  - `TW Object Map Controls` reads `tw_map_controls.*` through Object Attribute nodes.
  - `TW Map Level` holds the specular curve.
