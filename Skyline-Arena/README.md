# Skyline Arena

A standalone Thumby Color companion game mode for **Skyline Strike**, built for the TinyCircuits Tiny Game Engine MicroPython SDK. Skyline Arena reuses the original game's generated pixel art, weapons, and sound effects; its bot is drawn from the original cyborg Sky Sentinel sprite sheet.

## Play

- The opening menu offers **Single Player**, **Multiplayer**, and **Factory Reset**.
- A single-player match is a 1v1 against **Reldnahc Kram**, an adaptive cyborg bot. It observes player button edges and their timing, including firing, jump, and directional inputs.
- Multiplayer looks for a second Thumby Color through the SDK's `engine_link` peer-link API. When a peer is found, the duel is live and **cannot be paused**. MENU cancels while searching; it is ignored during a multiplayer match. The peer-link transport must be supported by the installed firmware/hardware and should be tested on two devices.
- Both fighters have **540 HP**, exactly three times the original Sky Sentinel's 180 HP. The local health bar floats over the fighter; the opponent has a matching floating bar and a boss-style bar/name at the bottom of the display.
- The rooftop is a continuous, flat building surface with no gaps.
- A match ends on **YOU WON!** or **YOU LOST.** Press **A** to return to the menu, or **MENU** to quit the game.

## Controls

| Button | Action |
| --- | --- |
| LEFT / RIGHT | Move and face |
| A / UP | Jump (A confirms a menu selection) |
| B | Fire the equipped weapon |
| LB / RB | Cycle weapons |
| MENU | Pause/unpause a single-player match; unavailable during multiplayer |
| UP / DOWN | Select a main-menu item |

Each weapon tracks heat independently. Holding fire continuously overheats that weapon after about 2.15 seconds; it is disabled for **3 seconds** and must be released before it can fire again. Releasing B lets the weapon cool.

## Bot learning and reset

The bot uses a small contextual, on-device reinforcement-learning policy. Its response timing, action values, and weapon unlock progression improve across completed matches and persist in the game-specific `skyline_arena.save` file. No external model or network service is needed. Choose **FACTORY RESET** in the title menu to clear Arena's match count and policy values without touching other games' saves.

## Install and run

Copy the contents of this folder to `/Games/SkylineArena/` on a Thumby Color and launch **Skyline Arena**. `manifest.ini` points to `main.py`; the entry point imports `engine_main` before starting the game.

## Art assets

`assets/` contains copies of Skyline Strike's generated sprites, backgrounds, weapons, and SFX. `generate_assets.py` is the Skyline Arena-local copy/adaptation of the original deterministic asset generator:

```sh
python3 generate_assets.py
```

## Tests

From the repository root:

```sh
python3 test-arena/test_arena.py
```

The focused headless tests adapt Skyline Strike's CPython engine stubs to cover the health, overheat, input-aware bot, persistent policy/reset, link-packet, menu, pause restriction, and match-result rules. Real multiplayer connection behavior still needs validation on two Thumby Color devices.
