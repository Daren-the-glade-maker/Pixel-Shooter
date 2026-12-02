import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { BUTTONS, ThumbyColorHeadlessEmulator } from "../tests/headless_emulator.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.dirname(HERE);
const GAME_DIR = path.join(ROOT, "Skyline-Arena");
if (!fs.existsSync(path.join(GAME_DIR, "main.py"))) {
    console.log("SKIP: Skyline Arena is cleared while the game is being rebuilt.");
    process.exit(0);
}
const CACHE = path.join(ROOT, ".cache", "emulator");
const emu = new ThumbyColorHeadlessEmulator({ cacheDir: CACHE });
await emu.init();
emu.mountDirectory(GAME_DIR, "/Games/SkylineArena");
await emu.runPython(`
import engine_main
import sys, os, engine_save
engine_save._init_saves_dir("/Saves/Games/SkylineArena")
sys.path.append("/Games/SkylineArena")
os.chdir("/Games/SkylineArena")
with open("/Games/SkylineArena/main.py") as f:
    main_src = f.read()
assert main_src.lstrip().startswith("import engine_main")
namespace = {"__name__": "__main__"}
exec(main_src.replace("SkylineArena().run()", "g = SkylineArena(headless_fast=True); g.run(max_frames=4)"), namespace)
g = namespace["g"]
def arena_step(n):
    for _ in range(n):
        g.tick_once()
def state():
    return (g.state, g.title_cursor, g.player.hp, g.opponent.hp, g.opponent_name)
`);

async function press(mask) {
    emu.setButtons(mask);
    await emu.runPython("arena_step(2)");
    emu.setButtons(0);
    await emu.runPython("arena_step(2)");
}
async function state() {
    const index = emu.stdoutLines.length;
    await emu.runPython('print("ARENA_STATE", state())');
    const line = emu.stdoutLines.slice(index).find((s) => s.includes("ARENA_STATE"));
    assert.ok(line, "missing game state from emulator");
    return line;
}

await emu.runPython("arena_step(4)");
emu.saveScreenshot(path.join(ROOT, ".cache", "screenshots", "arena_title.png"), 4);
assert.match(await state(), /\(0, 0, 540, 540, 'Reldnahc Kram'\)/);
await press(BUTTONS.A);
assert.match(await state(), /\(2, 0, 540, 540, 'Reldnahc Kram'\)/, "A should launch the bot duel");
emu.saveScreenshot(path.join(ROOT, ".cache", "screenshots", "arena_duel.png"), 4);
await press(BUTTONS.MENU);
assert.match(await state(), /\(3, 0, 540, 540, 'Reldnahc Kram'\)/, "single-player should pause");
await press(BUTTONS.A);
assert.match(await state(), /\(2, 0, 540, 540, 'Reldnahc Kram'\)/, "A should resume single-player");
console.log(`Skyline Arena emulator smoke tests passed (${emu.frameCount} rendered frames).`);
