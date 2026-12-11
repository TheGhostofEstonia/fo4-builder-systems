# Moving-collision ride test (FAPRideTest)

Staged 24 October 2026; **not installed yet**. The flatcar's collision copies the layout of the vanilla rideable Institute cart (`PowerLiftMiniCart01.nif`); whether Fallout 4 carries the player on it is what this test finds out.

## What is staged

- `build/FAPObj_FAPRideTest.esp`: one scripted activator (the flatcar) and station markers in **FAPtraintest**. Masters: Fallout4.esm, FAPAnimationLab.esp, FAPTrainDemo.esp. Its cell copy keeps the train demo's lighting.
- `build/AnimatedObject.nif`: 12 x 3 m flatcar, deck top 0.21 m (14.7 units), 0.6 m side rails, open ends. Moving collision on the car node (AnimStatic layer 2, keyframed, flag 128). `build/Stations.nif`: the two marker boxes (no collision).
- Route: straight 80 m shuttle along +Y through the middle of the circular train's loop, x = -65, from y = 2760 to y = 7240. Stops 15 s at each end, accelerates at 0.5 m/s² to 3 m/s. Cycle 84.7 s, repeating. The circular train stays at least 4760 units away.

## Install

From the app: **Animated objects > Publish staged object** with this project, or ask Claude to publish it. Fallout 4 must be closed. The install is a recorded transaction; roll it back from **Checks and projects > Roll back installation** using the receipt under `install-history`.

## Test steps

1. Start the game, load a save, open the console:
   ```text
   coc FAPtraintest
   player.setpos x -65
   player.setpos y 2150
   player.setpos z 30
   ```
   You are now just behind the flatcar's rear end at the first stop (if it is mid-run, wait or activate the car: activating it restarts the cycle from the first stop).
2. Walk forward onto the deck while it waits (15 s). If you cannot step up, jump.
3. Stand still in the middle while it accelerates, cruises and stops at the far end. Then walk around on it while moving, and walk into a side rail.
4. Ride it back. Also try standing on it when it starts from the far stop.

## What to report

- Did the player **ride along** (carried smoothly), **slide off** (car moves out from under you), **jitter**, or **fall through** the deck?
- Did the side rails block you while moving? Could you walk off the open ends?
- Did the car visibly move at all? (If not, the Papyrus log line `FAP_OBJECT_PLAY|False` means the animation request was rejected.)
- Any stutter at the stops or when it reverses, and the game's frame rate near it.

Papyrus logs: `Documents\My Games\Fallout4\Logs\Script\Papyrus.0.log` (needs logging enabled; the pipeline's **Game test** tab sets it temporarily).
