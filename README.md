# Skyline Strike — Thumby Color 2D Rooftop Platformer Shooter

> **Skyline Arena is being rebuilt:** its previous game files have been cleared. The browser launcher is temporarily disabled until a new cartridge is added under `Skyline-Arena/`.

A pixelated 2D side-scrolling platformer shooter built specifically for the **Thumby Color** (RP2350, 128×128 RGB565 display) using the official **TinyCircuits Tiny Game Engine** MicroPython APIs (`engine_main`, `engine`, `engine_nodes`, `engine_resources`, `engine_draw`, `engine_io`, `engine_math`, `engine_audio`, `engine_save`) — *not* the legacy monochrome `thumby` API.

All combat is strictly **blood-free**: every foe is a rogue security robot that sparks with cyan, gold, white, and steel particles when hit or dismantled.

---

## Features

- **Theme-specific layered backgrounds:** City sectors keep their original parallax skyline; forest levels scroll tree canopies and trunks, magma levels show volcanic cones and lava seams, and ice levels use blue glacier mountains. Each world has separate far- and midground BMPs.
- **Scrolling Rooftops:** Leap across level-specific platforms and rooftop routes with AC jump-throughs, props, beacons, and themed foreground tiles.
- **10 Handcrafted Rooftop Sectors** (S1 Dusk Skyline → S10 Cryo Citadel — the three core sectors S1–S3 plus seven further handcrafted sectors):
  1. **S1: Dusk Skyline** — Twilight city blocks introducing Patrol Scout Bots and Hover Drones.
  2. **S2: Neon Downtown** — Taller mid-town glass towers with Auto-Turrets and Spring Hoppers.
  3. **S3: Apex Spire** — High-altitude rooftops culminating in the **Sky Sentinel** hovering boss arena (boss #1).
  4. **S4: Orbital Relay** — City finale vs. the **Siege Titan** (boss #2, giant purple tank).
  5. **S5–S6: Canopy Edge / Elder Grove** — Forest sectors with nature-themed bots and the **Grove Warden** boss.
  6. **S7–S8: Magma Foundry / Obsidian Core** — Volcano sectors with magma-themed bots and the **Obsidian Maw** boss.
  7. **S9–S10: Frost Peaks / Cryo Citadel** — Ice sectors with snow-themed bots and the **Cryo Titan** boss.
- **5 Equippable, Visually Distinct Guns** (live sprite rendered both in the player's hands and inside the HUD weapon box):
  | Gun | HUD Tag | Look | Behavior |
  | --- | --- | --- | --- |
  | **Pulse Pistol** | `PSTL` | Sleek white & cyan sidearm | Crisp balanced sidearm (`12 DMG`) |
  | **Neon SMG** | `SMG` | Metallic gunmetal with neon-green capacitor & vertical mag | High-rate automatic spray (`7 DMG`, rapid cooldown) |
  | **Flak Shotgun** | `SHTG` | Wood-tan pump stock with chunky dual steel barrels | 4-pellet wide burst (`9 DMG × 4`) |
  | **Plasma Rifle** | `PLSM` | Cobalt chassis with glowing magenta-violet energy core | Heavy plasma bolts (`24 DMG`) |
  | **Ion Railgun** | `RAIL` | Long white & ice-blue twin-rail sniper rifle | High-velocity **piercing** beam (`34 DMG`) |
- **Themed Enemy Sets — a different robotic roster per environment/world** (each set has its own sprites *and* attacks; the city keeps the classic four):
  | World | Enemies |
  | --- | --- |
  | **City** (S1–S4) | **Scout Bot** (`30 HP`, single amber bolts) · **Hover Drone** (`24 HP`, aimed cyan shots) · **Auto-Turret** (`55 HP`, charged twin volleys) · **Spring Hopper** (`36 HP`, contact hazard) |
  | **Forest** (S5–S6) | **Bark Walker** (`32 HP`, twin thorn bolts) · **Spore Drone** (`26 HP`, double aimed spore globs) · **Thorn Turret** (`50 HP`, charged 3-way seed fan) · **Vine Hopper** (`34 HP`, twin seed pellets on leap) |
  | **Volcano** (S7–S8) | **Cinder Walker** (`36 HP`, fast magma bolts) · **Ember Drone** (`22 HP`, quick aimed embers) · **Magma Vent** (`54 HP`, wide 3-way eruption) · **Magma Hopper** (`40 HP`, hot pellet on leap) |
  | **Ice** (S9–S10) | **Frost Walker** (`34 HP`, twin ice shards) · **Flurry Drone** (`24 HP`, 3-way frost fan) · **Icicle Turret** (`58 HP`, fast-charge icicle volley) · **Snow Hopper** (`38 HP`, frost fan on leap) |
- **5 Themed Bosses — each an enlarged, cyborg-ified version of a normal enemy** (steel plating, rivets & glowing cores nod back to the rogue robots of World 1), with a dedicated boss health bar:
  1. **Sky Sentinel** (`180 HP`, S3) — the original hovering sentinel mech; figure-8 swoops + aimed 3-way fan.
  2. **Siege Titan** (`180 HP`, S4) — the purple tank/turret enemy cyborg-ified & enlarged: a treaded siege engine sliding the helipad and lobbing charged heavy volleys.
  3. **Grove Warden** (`165 HP`, S6) — elder bark-walker mech with steel-banded trunk and glowing heart; wide green seed fans.
  4. **Obsidian Maw** (`175 HP`, S8) — giant cinder walker on hydraulic pistons; leaps at you and detonates a 4-way magma burst on landing.
  5. **Cryo Titan** (`170 HP`, S10) — glacier flurry mech over a steel endoskeleton; fast, narrow ice fans.
- **2P USB-C Link in Adventure and Endless:** Both devices wait for a valid Skyline Strike peer handshake, require the same mode, and Endless clients adopt the host's world seed so generated chunks match.
- **Retro Chiptune SFX & Persistent High Score:** Procedural 11 kHz WAV sound effects across 4 audio channels plus persistent best-score saving via `engine_save`.

---

## Controls (Thumby Color)

| Button | Action |
| --- | --- |
| `LEFT` / `RIGHT` | Run & aim horizontally |
| `A` or `UP` | Jump (supports coyote time, jump buffering & variable jump height) |
| `B` | Shoot equipped gun |
| `LB` / `RB` | Cycle through all 5 guns (usable mid-action or on the Pause screen) |
| `MENU` | Pause / inspect weapon stats & swap guns (`B` while paused restarts) |

For 2P Link, install the same Skyline Strike build on both devices, select **the same mode** (Adventure or Endless) and **2P Link** on both before starting, then connect the USB-C link cable. The session begins after both games exchange a Skyline Strike handshake. A different link-cable game can establish USB connection, but it does not speak Skyline Strike's game protocol. Link I/O follows the Tiny Game Engine API's `bytearray` + count/offset `send()`, return-count `read_into()`, and polled `connected()`/`available()` contract; partial sends are resumed, and Endless coordinates use 32-bit wire fields. Like WallRacerC, the waiting screen renders at 10 FPS while `engine.tick()` continuously pumps USB discovery, with one connection check per rendered frame; normal play returns to 60 FPS. The wait screen distinguishes `USB NOT LINKED` from `USB CONNECTED` / `WAITING FOR P2`; a valid peer packet is still required before play begins.

---

## Project Layout

```text
Skyline-Strike/
  manifest.ini        # Thumby Color launcher manifest ("Skyline Strike")
  icon.bmp            # 32x32 16-bit RGB565 launcher icon
  main.py             # Entrypoint (imports engine_main first, launches SkylineGame)
  game.py             # Core SkylineGame loop, FSM, themed parallax backdrops, HUD & overlays
  entities.py         # Pooled FxPool, BulletPool, Player physics & scripted EnemyManager
  weapons.py          # Definitions for all 5 equippable guns
  levels.py           # 10 handcrafted city, forest, magma and ice sectors (+ endless generator)
  link.py             # 2P Link-cable networking (Tiny Game Engine engine_link)
  coop.py             # Shared-world snapshot protocol required by link.py
  assets/             # 67 generated BMP/SFX assets, including theme-specific parallax backgrounds (349.8 KB)
tools/
  generate_assets.py  # Deterministic zero-dependency pixel-art BMP & WAV generator
tests/
  headless_emulator.mjs   # Node.js headless runner for the official Thumby Color WASM simulator
  run_emulator_tests.mjs  # 8-part automated end-to-end emulator test suite + screenshot capture
  run_stress_tests.mjs    # 18-part extended stress / edge-case test suite
```

---

## Running on Thumby Color Hardware or Web IDE

1. Copy the contents of `Skyline-Strike/` into `/Games/SkylineStrike/` on your Thumby Color (via USB mass storage or the official Thumby Color Code Editor at `https://color.thumby.us/code/`).
2. Select **Skyline Strike** from the Thumby Color launcher (`manifest.ini` points to `main.py` and `icon.bmp`).

---

## Regenerating Pixel Art & Sound Assets

All 61 BMP and WAV assets (including the 12 themed enemy spritesheets and 4 themed boss spritesheets) are deterministically generated with Python's standard library (zero third-party dependencies):

```bash
python3 tools/generate_assets.py
```

---

## Running the Headless Official Thumby Color Emulator Tests

The automated test suites execute the game inside a headless Node.js wrapper around the **official Thumby Color WebAssembly MicroPython simulator** (`micropython.mjs` + `micropython.wasm`) from [`TinyCircuits/TinyCircuits-MicroPython-Editor`](https://github.com/TinyCircuits/TinyCircuits-MicroPython-Editor). They verify gameplay, combat, progression, and the link-cable path **in the simulator** — they are not a substitute for on-device hardware validation (frame rate, memory headroom, and real link-cable behavior must still be checked on a Thumby Color).

**Prerequisites:** Node.js (>= 18), and either the `gh` CLI authenticated (`gh auth login`) or network access to `github.com` (the pinned simulator files are fetched on first run and cached in `.cache/emulator/`).

```bash
node tests/run_emulator_tests.mjs    # 8-part end-to-end gameplay/boss/soak suite + PNG screenshots
node tests/run_stress_tests.mjs       # 18-part stress / edge-case suite (pool saturation, link resync, etc.)
```

On first run, `tests/headless_emulator.mjs` automatically downloads and caches `micropython.mjs` and `micropython.wasm` into `.cache/emulator/`.

The `run_emulator_tests.mjs` suite verifies:

1. `manifest.ini`, 32×32 RGB565 `icon.bmp`, and real `execfile("main.py")` boot using official `engine_*` modules.
2. Title screen rendering and transitioning into Sector 1 gameplay via the `A` button.
3. Cycling and firing all 5 guns via `RB`/`LB`, asserting pairwise visual pixel distinctness.
4. Scripted Scout Bot health reduction, destruction, score increment, and strictly 0 blood-red pixels.
5. 2D scrolling and jumping across a rooftop chasm from Building 0 to Building 1.
6. Pause overlay (`MENU`), weapon swapping while paused, and resuming cleanly.
7. Sector 2 Neon Downtown and Sector 3 Sky Sentinel Boss combat (`180 -> 90 -> 0 HP`) through Extraction to Victory.
8. 300-frame active gameplay soak + `gc.collect()` memory stability check with zero stderr errors.

`run_stress_tests.mjs` adds edge cases: game-over/restart, chasm recovery, pickups, railgun piercing / shotgun pellets, pool saturation, persistent high score, endless mode, the 2P link loopback, and regressions for endless boss name/HP, pause-restart high score, weapon-switch cooldown isolation, shake reset, muzzle reset, and link resync/disconnect.

4× upscaled PNG screenshots of every `run_emulator_tests.mjs` phase are saved to `.cache/screenshots/`.
