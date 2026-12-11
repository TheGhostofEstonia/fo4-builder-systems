# Safe Haven sky

The companion targets **Safe Haven**, EditorID **000UPT**, in **000UPTFINAL.esp**. Launch the installed game through F4SE to use the continuous sky cycle. In a disposable session, `cow 000UPT 0 0` enters the world. The Milky Way core rises toward the east-southeast. Face north for the two auroral arcs.

## Editing the weather

Load **SafeHavenSky.esp** with its two masters in the Creation Kit. The Worldspace window for **000UPT** points to **SafeHavenVerdantClimate**. Under Weather, **SafeHavenSkyCycle** owns the atmospheric colors, day/night fog distances, lighting, image spaces and private effect model. Four sibling Weather records named **SafeHavenSkyDawn**, **SafeHavenSkyDay**, **SafeHavenSkyDusk** and **SafeHavenSkyNight** let you preview individual skies in the editor. Its weather preview and time-of-day control are independent of the running game. Save any current editor work before changing loaded plugins.

The climate starts sunrise at 05:00 and ends it at 07:50. Sunset runs from 17:30 to 21:00. The sky begins changing ahead of direct sunlight and retains twilight after sunset. **SafeHavenSkyRegion** assigns the cycle across the saved world bounds. The player alias activates that weather inside Safe Haven and relinquishes it on exit. Fallout can choose its generic weather in an unbuilt exterior cell. The native component corrects that choice inside Safe Haven and blends the panoramas against the engine clock. The same sky model serves all four transitions. With the native component unavailable, the alias selects the individual phase weather records. The continuous material blend requires the installed Fallout 4 runtime 1.11.240 and F4SE.

| Game time | Visible sky |
|---|---|
| 21:18–04:27 | Night |
| 04:27–06:18 | Night into dawn |
| 06:18–08:36 | Dawn into day |
| 08:36–16:36 | Day |
| 16:36–18:39 | Day into dusk |
| 18:39–21:18 | Dusk into night |

## Passing fronts

**SafeHavenSkySquall** uses Commonwealth rain and a cold shelf. **SafeHavenSkyAfterglow** uses misty rain, copper light and a front approaching from another bearing. Both use the shared **Cycle.nif** so the calendar can continuously blend the bank into the existing daylight. In the Creation Kit, open their Weather records to edit precipitation, wind, thunder and fog. Standalone **Squall.nif** and **Afterglow.nif** in the mesh folder provide single-front art previews.

The schedule uses elapsed game days modulo five. Coverage builds for about 57 game minutes at the leading edge and decays over about 66 minutes at the trailing edge. Native rain starts at 40% front coverage and continues until it falls below 20%. Waiting or sleeping changes the weather to match the new time.

| Day of cycle | Cold front | Copper front |
|---|---|---|
| 0 | 08:24–12:12 | 14:12–18:12 |
| 1 | — | 11:36–15:24 |
| 2 | Fair all day | — |
| 3 | 13:48–17:48 | — |
| 4 | 13:24–17:18 | 06:18–09:30 |

### Strike lighting and sound

Each bolt sends its impact coordinates to the sky compositor. The compositor uses the bearing and elevation from the player to brighten the existing cloud photograph around the upper fork. A weaker flash lights the surrounding deck. A matching shadowless Creation Kit point light sits 390 units above the impact, and a shallow patch of illuminated haze makes the foot of the bolt visible at a distance. The player alias clears the light and bolt after the flash. Ground is Z=0 in this worldspace. Update the terrain anchor if the world is sculpted.

Strike sites rotate across seven bearings around the map and vary in range. At emission the player alias measures the player's distance from the actual impact. Safe Haven uses 6,000 world units per second of sound travel. This artistic scale makes the gap audible across the compact map. A sharper near crack and a lower, longer distant roll come from two locally installed Fallout 4 recordings. The player hears the sound at the delayed arrival time. The storm weather's independent vanilla thunder event is removed so it cannot produce an unrelated clap.

### Mist and luminous fallout

**SafeHavenSkyDepthMist** contains low wisps, broader basin banks and elevated distant veils. These occupy different distances in the world and move on separate 79-, 143- and 219-second cycles. They layer with native distance and height fog and the existing horizon mist.

**SafeHavenSkySurfaceFall** carries a reusable pool of 160 folded flecks and 32 water rings. The F4SE component traces each short section of a falling path through the attached cell’s Havok world. Solid hits use the contact point and normal. Nearby flakes collect in small patches and follow the receiving object until a gust lifts them. Each flake needs 2.4 to 5.1 seconds to stick before it can move. A shared gust grows and subsides over several seconds. The weather supplies the wind bearing, and the surface normal determines the downhill pull. A flake follows collision along its route, falls freely beyond an eave, and can lodge again when the wind drops. A hit on water starts two expanding wavelets. Native rectangular water activators use their transformed surface and shoreline. Exterior cell water uses the receiving cell’s water level. The player alias keeps one emitter nearby, retires older tiles when loading an existing save, and removes the effects as the weather clears. The original groundfall mesh supplies the non-native fallback.

**SafeHavenFallLab.esp** holds a separate interior precipitation court. Enter with `coc SafeHavenFallLab`. The rotated emitter, rock bank, sloped pier roof and finite water plane exercise the same renderer used in Safe Haven. To repeat the isolated test, build **surface_mesh.py** with the same Python environment as **meshes.py**, compile **build.cmd**, then run `py playtest.py qa-surface-new --surface-lab`. Once the court is loaded, run **surface_capture.py** with that directory. The recorder selects storm and aurora weather, captures each receiver up close, and records the actual impact positions. Create a file named `finish` in the run directory to close the test and restore the profile. **surface_review.py** checks surface normals and shoreline bounds, then assembles the footage.

## Animation

The Effect Workshop NIF writer builds two folded northern arcs with different base heights and windings. Their rays drift on 196- and 283-second texture loops. The inner arc takes 13 minutes to expand from the end of quiet growth to peak activity, and the outer arc takes about 22 minutes. The full cycles last 95.5 and 117.2 minutes of active effect time. The sky compositor fades them with the night. These synthetic timings use the growth, expansion and recovery described in the [UNIS Aurora Handbook](https://aurora.unis.no/doc/Aurora_Handbook.pdf).

Two low horizon mist sheets drift independently on 13.7- and 18.9-minute cycles. Their height changes with a nonuniform envelope. Density builds toward dawn and thins in daylight, following the overnight development of [radiation fog](https://www.weather.gov/safety/fog-radiation). Native distance and height fog also affects scenery. The moving sheets are distant atmospheric effects.

## Rebuilding

Run from the **SafeHavenSky** directory. The only photographic inputs are the checksum-verified sources in **art/photography**. **sky_photography.py** downloads them on first setup. Generated concept art elsewhere in **art** is excluded from the build. The night uses the ESO/S. Brunier sky survey, rotated onto the game hemisphere and graded with a green horizon. The five daylight skies use sky-only portions of real Poly Haven captures. Credits are installed under **Data/Docs/SafeHavenSky/Credits.txt**.

The storm layers use the shared [Effect Workshop volume baker](../../BlenderEffectWorkshop/fo4_effect_workshop/cloud_volume.py). It models a curved outflow boundary and turbulent rolls, calculates direct shadow, sky fill and reflected light, and integrates that density along viewing rays. Distant banks are composited onto the photographed cloud cover. A separately animated near bank, scud, fog and in-world bolts supply the motion. There is no per-frame volume simulation. The Texture Workshop encodes the textures as BC7 with mip chains. **meshes.py** uses the installed Fallout Effect Workshop and its Bethesda archive reader. **weather.py** builds against the latest saved copy of the worldspace master. Rebuild the companion after changing world-level settings in that master so its WRLD override carries the new values forward.

```powershell
& '../../TextureWorkshop/materials49/.venv/Scripts/python.exe' sky_photography.py
& '../../TextureWorkshop/materials49/.venv/Scripts/python.exe' textures.py
& 'C:/Program Files (x86)/Steam/steamapps/common/Blender/5.2/python/bin/python.exe' meshes.py
& 'C:/Program Files (x86)/Steam/steamapps/common/Blender/5.2/python/bin/python.exe' lightning.py
& 'C:/Program Files (x86)/Steam/steamapps/common/Blender/5.2/python/bin/python.exe' fallout_atmosphere.py
& '../../TextureWorkshop/materials49/.venv/Scripts/python.exe' thunder_audio.py
& .\build.cmd
$base = (Resolve-Path '../../../Data/Scripts/Source/Base').Path
$ext = (Resolve-Path '../../../Data/Scripts/Source').Path
& '../../../Papyrus Compiler/PapyrusCompiler.exe' SafeHavenSkyClock.psc "-i=$PWD;$ext;$base" "-f=$base\Institute_Papyrus_Flags.flg" "-o=$PWD\stage\Data\Scripts"
python weather.py --install
```

The installer stages the plugin, loose assets, script, sequence file and DLL. It records file hashes and backups under **install-history**. Run the game test only when Fallout 4 is closed. **playtest.py** opens an isolated session and **observe.py** records fixed-camera frames and live material opacity across the day. Create an empty **finish** file in that run directory to close the test and restore the previous profile.


Use **storm_observation.py** with the test run directory to observe the two rain fronts, the intervening clearing and the fair day. It records naturally scheduled bolts with an event-directed camera. **finish_observation.py** records the aurora and checks the weather handoff to the Commonwealth and back.

For a sound playtest, build **build_game_audio.cmd**, then run **capture_storm_sound.py** with the owned test directory. Its process-specific WASAPI loopback captures the test game alone. The WAV and game frames use the Windows performance counter for alignment. **measure_strikes.py** compares the captured audio with the installed thunder assets and finds the visible flash onset in the recorded frames.

For the gust test, use **gust_capture.py** in the loaded court. It records the roof and the stone shoreline under both weathers. After closing the test through its `finish` file, run **gust_review.py** with the same output directory. It matches stationary deposits, release, travel and finite-pool ripples by flake ID and cuts real-time excerpts from the game recordings.
