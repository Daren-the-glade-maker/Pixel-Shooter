import assert from "node:assert/strict";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  BUTTONS,
  ThumbyColorHeadlessEmulator,
} from "./headless_emulator.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");
const GAME_DIR = path.join(ROOT, "Skyline-Strike");

async function bootGame() {
  const emu = new ThumbyColorHeadlessEmulator({
    cacheDir: path.join(ROOT, ".cache", "emulator"),
  });
  await emu.init();
  emu.mountDirectory(GAME_DIR, "/Games/SkylineStrike");
  await emu.runPython(`
import gc, sys, os, json, engine_main, engine_save
engine_save._init_saves_dir("/Saves/Games/SkylineStrike")
sys.path.append("/Games/SkylineStrike")
os.chdir("/Games/SkylineStrike")
from game import SkylineGame, STATE_TITLE, STATE_PLAYING, STATE_PAUSED, STATE_SECTOR_CLEAR, STATE_VICTORY, STATE_GAMEOVER
g = SkylineGame(headless_fast=True)
`);
  await stepFrames(emu, 2, 0);
  await stepFrames(emu, 2, BUTTONS.A);
  await stepFrames(emu, 4, 0);
  return emu;
}

async function stepFrames(emu, count, mask = 0) {
  emu.setButtons(mask);
  await emu.runPython(`
for _ in range(${count}):
    g.tick_once()
`);
}

async function evalJson(emu, pyExpr) {
  const beforeLen = emu.stdoutLines.length;
  await emu.runPython(`print("__STATE__" + json.dumps(${pyExpr}))`);
  const line = emu.stdoutLines
    .slice(beforeLen)
    .reverse()
    .find((l) => l.startsWith("__STATE__"));
  if (!line) throw new Error("Missing __STATE__ output");
  return JSON.parse(line.slice("__STATE__".length));
}

async function getState(emu) {
  await emu.runPython("import gc; gc.collect()");
  return evalJson(emu, `{
  "state": g.state,
  "sector": g.sector_idx,
  "hp": g.player.hp,
  "max_hp": g.player.max_hp,
  "score": g.score,
  "best": g.best_score,
  "kills": g.kills,
  "px": round(g.player.x, 2),
  "py": round(g.player.y, 2),
  "on_ground": g.player.on_ground,
  "overcharge": round(g.player.overcharge_timer, 2),
  "gun_idx": g.player.weapon_idx,
  "gun_id": g.player.current_weapon()["id"],
  "mem_free": gc.mem_free(),
}`);
}

async function main() {
  console.log("=== Thumby Color Extended Stress & Edge-Case Test Suite ===\n");

  // 1. Game Over & Restart flow
  {
    console.log("[1/5] Testing Game Over -> Restart flow...");
    const emu = await bootGame();
    await emu.runPython(`
g.score = 450
g.player.hp = 1
g.player.invuln_timer = 0.0
g.player.take_damage(1, g.fx, g.play_sfx)
`);
    await stepFrames(emu, 3, 0);
    const over = await getState(emu);
    assert.equal(over.state, 4, `Expected STATE_GAMEOVER (4), got ${over.state}`);
    assert.equal(over.hp, 0, "Expected HP 0 on game over");

    // Press A to restart
    await stepFrames(emu, 2, BUTTONS.A);
    await stepFrames(emu, 4, 0);
    const restarted = await getState(emu);
    assert.equal(restarted.state, 1, `Expected STATE_PLAYING (1) after restart, got ${restarted.state}`);
    assert.equal(restarted.hp, restarted.max_hp, "Expected full HP after restart");
    assert.equal(restarted.score, 0, "Expected score 0 after restart");
    assert.equal(emu.stderrLines.length, 0, `Unexpected stderr: ${emu.stderrLines.join(" | ")}`);
    console.log(`  PASS: Game Over (hp=0) -> Restarted cleanly (hp=${restarted.hp}, score=${restarted.score})!`);
  }

  // 2. Chasm fall recovery
  {
    console.log("[2/5] Testing chasm fall recovery (no soft-lock, -1 HP)...");
    const emu = await bootGame();
    const before = await getState(emu);
    await emu.runPython(`
g.player.invuln_timer = 0.0
g.player.x = 112.0
g.player.y = 140.0
g.player.on_ground = False
`);
    await stepFrames(emu, 6, 0);
    const after = await getState(emu);
    assert.equal(after.state, 1, "Should still be playing after chasm recovery");
    assert.equal(after.hp, before.hp - 1, `Expected HP ${before.hp - 1}, got ${after.hp}`);
    assert.ok(after.py < 80, `Expected player recovered onto rooftop, got y=${after.py}`);
    assert.equal(emu.stderrLines.length, 0, `Unexpected stderr: ${emu.stderrLines.join(" | ")}`);
    console.log(`  PASS: Chasm fall recovered to (x=${after.px}, y=${after.py}), HP ${before.hp} -> ${after.hp}!`);
  }

  // 3. Pickup collection (med + star overcharge)
  {
    console.log("[3/5] Testing med & overcharge star pickups...");
    const emu = await bootGame();
    await emu.runPython(`
g.player.hp = 3
g.pickups = [
  {"x": g.player.x, "y": g.player.y, "kind": "med", "taken": False},
  {"x": g.player.x + 2.0, "y": g.player.y, "kind": "star", "taken": False},
]
`);
    await stepFrames(emu, 3, 0);
    const st = await getState(emu);
    assert.equal(st.hp, 4, `Expected HP 4 after med pickup, got ${st.hp}`);
    assert.equal(st.score, 250, `Expected score 250 after star pickup, got ${st.score}`);
    assert.ok(st.overcharge > 4.0, `Expected overcharge > 4.0s, got ${st.overcharge}`);
    assert.equal(emu.stderrLines.length, 0, `Unexpected stderr: ${emu.stderrLines.join(" | ")}`);
    console.log(`  PASS: Pickups collected! HP=4, score=250, overcharge=${st.overcharge}s!`);
  }

  // 4. Railgun piercing & Shotgun multi-pellet
  {
    console.log("[4/5] Testing Railgun piercing & Shotgun multi-pellet...");
    const emu = await bootGame();
    await emu.runPython(`
g.player.weapon_idx = 2
g.player.fire_timer = 0.0
g.player.try_fire(g.bullets, g.fx, g.play_sfx)
shotgun_bullets = sum(1 for b in g.bullets.items if b.active)
g.player.weapon_idx = 4
g.player.fire_timer = 0.0
g.player.try_fire(g.bullets, g.fx, g.play_sfx)
rail_pierce = any(b.active and b.pierce for b in g.bullets.items)
`);
    const res = await evalJson(emu, `{"shotgun_bullets": shotgun_bullets, "rail_pierce": rail_pierce}`);
    assert.equal(res.shotgun_bullets, 4, `Expected 4 shotgun pellets, got ${res.shotgun_bullets}`);
    assert.equal(res.rail_pierce, true, "Expected railgun bullet to have pierce=True");
    assert.equal(emu.stderrLines.length, 0, `Unexpected stderr: ${emu.stderrLines.join(" | ")}`);
    console.log(`  PASS: Shotgun spawned ${res.shotgun_bullets} pellets, Railgun pierce=${res.rail_pierce}!`);
  }

  // 5. 600-frame rapid input stress test
  {
    console.log("[5/5] Running 600-frame rapid input stress test...");
    const emu = await bootGame();
    const startMem = (await getState(emu)).mem_free;
    for (let i = 0; i < 60; i++) {
      const mask =
        (i % 2 === 0 ? BUTTONS.RIGHT : BUTTONS.LEFT) |
        (i % 5 === 0 ? BUTTONS.A : 0) |
        BUTTONS.B |
        (i % 10 === 0 ? BUTTONS.RB : 0);
      await stepFrames(emu, 10, mask);
    }
    const endState = await getState(emu);
    const delta = startMem - endState.mem_free;
    assert.equal(emu.stderrLines.length, 0, `Unexpected stderr: ${emu.stderrLines.join(" | ")}`);
    assert.ok(delta < 8192, `Memory delta too large: ${delta} bytes`);
    console.log(`  PASS: 600-frame rapid input stress test passed! mem_free ${startMem} -> ${endState.mem_free} (delta ${delta} B), 0 errors!`);
  }

  // 6. Fatal hit + med pickup on same frame (Bug 1 regression)
  {
    console.log("[6/9] Testing fatal hit + med pickup on same frame...");
    const emu = await bootGame();
    await emu.runPython(`
g.player.hp = 1
g.player.invuln_timer = 0.0
g.pickups = [{"x": g.player.x, "y": g.player.y, "kind": "med", "taken": False}]
# Place an enemy bullet directly on the player
g.bullets.spawn(g.player.x, g.player.y, 0.0, 0.0, 4, 4, g.player.current_weapon()["bullet_color"], 1, 1.0, from_player=False)
`);
    await stepFrames(emu, 1, 0);
    const st = await getState(emu);
    assert.equal(st.state, 4, `Expected STATE_GAMEOVER (4), got ${st.state}`);
    assert.equal(st.hp, 0, `Expected HP 0, got ${st.hp}`);
    console.log("  PASS: Fatal hit + med pickup on same frame -> STATE_GAMEOVER (hp=0)!");
  }

  // 7. Rumble stopped on pause & death (Bug 2 regression)
  {
    console.log("[7/9] Testing rumble stops on pause and fatal damage...");
    const emu = await bootGame();
    await emu.runPython(`
g.player.invuln_timer = 0.0
g.player.take_damage(1, g.fx, g.play_sfx)
g.player._rumbling = True
`);
    await stepFrames(emu, 1, BUTTONS.MENU);
    const rumblingAfterPause = await evalJson(emu, `g.player._rumbling`);
    assert.equal(rumblingAfterPause, false, "Expected _rumbling=False after pause");
    console.log("  PASS: Rumble stopped on pause (_rumbling=False)!");
  }

  // 8. BulletPool saturation policy (Bug 7)
  {
    console.log("[8/9] Testing BulletPool saturation policy...");
    const emu = await bootGame();
    // Pool saturation: 1 enemy bullet + 20 player bullets -> enemy bullet must survive
    const enemyAlive = await evalJson(emu, `
(lambda: (
  g.bullets.clear(),
  g.bullets.spawn(0.0, 0.0, 0.0, 0.0, 3, 3, g.player.current_weapon()["bullet_color"], 1, 5.0, from_player=False),
  [g.bullets.spawn(float(i), 0.0, 10.0, 0.0, 3, 3, g.player.current_weapon()["bullet_color"], 1, 2.0, from_player=True) for i in range(20)],
  any(b.active and not b.from_player for b in g.bullets.items)
)[-1])()
`);
    assert.equal(enemyAlive, true, "Expected enemy bullet to survive player bullet pool saturation");
    console.log("  PASS: BulletPool saturation preserved enemy bullet!");
  }

  // 9. Persistent high score across fresh SkylineGame instances (Bug 5)
  {
    console.log("[9/9] Testing persistent high score across fresh SkylineGame instances...");
    const emu = await bootGame();
    await emu.runPython(`
g.score = 1234
g._save_best()
g2 = SkylineGame(headless_fast=True)
`);
    const best2 = await evalJson(emu, `g2.best_score`);
    assert.equal(best2, 1234, `Expected fresh SkylineGame to load best_score=1234, got ${best2}`);
    console.log(`  PASS: Fresh SkylineGame loaded persisted best_score=${best2}!`);
  }

  // 10. Title Screen 2 Pickers (Adventure/Endless x 1P/2P)
  {
    console.log("[10/12] Testing Title Screen 2 Pickers...");
    const emu = new ThumbyColorHeadlessEmulator({
      cacheDir: path.join(ROOT, ".cache", "emulator"),
    });
    await emu.init();
    emu.mountDirectory(GAME_DIR, "/Games/SkylineStrike");
    await emu.runPython(`
import gc, sys, os, json, engine_main, engine_save
engine_save._init_saves_dir("/Saves/Games/SkylineStrike")
sys.path.append("/Games/SkylineStrike")
os.chdir("/Games/SkylineStrike")
from game import SkylineGame
g = SkylineGame(headless_fast=True)
`);
    await stepFrames(emu, 2, 0);
    // Toggle mode -> Endless (RIGHT), then cursor -> Players (DOWN), then players -> 2P (RIGHT)
    await stepFrames(emu, 1, BUTTONS.RIGHT);
    await stepFrames(emu, 1, 0);
    await stepFrames(emu, 1, BUTTONS.DOWN);
    await stepFrames(emu, 1, 0);
    await stepFrames(emu, 1, BUTTONS.RIGHT);
    await stepFrames(emu, 1, 0);
    const picks = await evalJson(emu, `{"mode": g.pick_mode, "players": g.pick_players}`);
    assert.equal(picks.mode, 1, "Expected Endless mode selected");
    assert.equal(picks.players, 1, "Expected 2P Link selected");
    // Exercise the real device FPS path, not the uncapped headless shortcut.
    await emu.runPython("g.headless_fast = False");
    await stepFrames(emu, 1, BUTTONS.A);
    await stepFrames(emu, 2, 0);
    const started = await evalJson(emu, `{"state": g.state, "is_endless": g.is_endless, "is_2p": g.is_2p, "gaps": [g.buildings[i+1][0] - (g.buildings[i][0] + g.buildings[i][1]) for i in range(len(g.buildings)-1)], "ys": [b[2] for b in g.buildings]}`);
    assert.equal(started.state, 7, "Expected STATE_LINK_WAIT (7) when 2P selected without cable");
    assert.equal(started.is_endless, true, "Expected is_endless=True");
    assert.equal(started.is_2p, true, "Expected is_2p=True");
    const waitFps = await evalJson(emu, `__import__("engine").fps_limit()`);
    assert.ok(Math.abs(waitFps - 10) < 0.1, `Search must use WallRacerC's 10 FPS, got ${waitFps}`);
    assert.ok(started.gaps.every((gap) => gap >= 16 && gap <= 36), `Endless gaps must be jumpable (16..36px), got ${JSON.stringify(started.gaps)}`);
    assert.ok(started.ys.every((y) => y >= 20 && y <= 40), `Endless roof_y must be 20..40, got ${JSON.stringify(started.ys)}`);
    await stepFrames(emu, 1, BUTTONS.B);
    const solo = await evalJson(emu, `{"state": g.state, "is_2p": g.is_2p, "fps": __import__("engine").fps_limit()}`);
    assert.equal(solo.state, 1, "B must leave the wait screen for solo play");
    assert.equal(solo.is_2p, false);
    assert.ok(Math.abs(solo.fps - 60) < 0.1, `Solo must restore 60 FPS, got ${solo.fps}`);
    console.log("  PASS: Title pickers, 10 FPS link wait, and 60 FPS solo fallback!");
  }

  // 11. Endless Mode: coins, Upgrade Store, Reset Upgrades, Adventure unaffected
  {
    console.log("[11/12] Testing Endless Mode Upgrade Store & Reset...");
    const emu = await bootGame();
    await emu.runPython(`
g.is_endless = True
g.coins = 20
`);
    await stepFrames(emu, 1, BUTTONS.MENU);
    await stepFrames(emu, 1, 0);
    const stUp = await getState(emu);
    assert.equal(stUp.state, 6, `Expected STATE_UPGRADE (6), got ${stUp.state}`);
    // Buy RATE, DMG, SIZE
    await stepFrames(emu, 1, BUTTONS.A); // buy rate
    await stepFrames(emu, 1, 0);
    await stepFrames(emu, 1, BUTTONS.DOWN);
    await stepFrames(emu, 1, 0);
    await stepFrames(emu, 1, BUTTONS.A); // buy dmg
    await stepFrames(emu, 1, 0);
    const up1 = await evalJson(emu, `{"coins": g.coins, "rate": g.endless_upgrades["pistol"]["rate"], "dmg": g.endless_upgrades["pistol"]["dmg"]}`);
    assert.equal(up1.coins, 10, "Expected 10 coins remaining after 2 upgrades");
    assert.equal(up1.rate, 1, "Expected rate lv1");
    assert.equal(up1.dmg, 1, "Expected dmg lv1");
    // Reset upgrades (cursor 3)
    await stepFrames(emu, 1, BUTTONS.DOWN);
    await stepFrames(emu, 1, 0);
    await stepFrames(emu, 1, BUTTONS.DOWN);
    await stepFrames(emu, 1, 0);
    await stepFrames(emu, 1, BUTTONS.A);
    await stepFrames(emu, 1, 0);
    const upReset = await evalJson(emu, `g.endless_upgrades["pistol"]`);
    assert.equal(upReset.rate, 0, "Expected rate reset to 0");
    assert.equal(upReset.dmg, 0, "Expected dmg reset to 0");
    console.log("  PASS: Endless Upgrade Store (buy + reset) works cleanly!");
  }

  // 12. 2P Link Cable loopback sync & shared sector advance
  {
    console.log("[12/12] Testing 2P Link Cable loopback sync & shared sector advance...");
    const emu = await bootGame();
    await emu.runPython(`
class MockLink:
    def __init__(self):
        self.buf = bytearray()
    def connected(self): return True
    def is_host(self): return True
    def send(self, data, count, offset):
        count = min(count, len(data) - offset)
        self.buf.extend(data[offset:offset + count])
        return count
    def clear_send(self): self.buf = bytearray()
    def clear_read(self): self.buf = bytearray()
    def available(self): return len(self.buf)
    def read_into(self, buffer, count, offset=0):
        count = min(count, len(self.buf), len(buffer) - offset)
        buffer[offset:offset + count] = self.buf[:count]
        self.buf = self.buf[count:]
        return count
g.pick_players = 1
g.pick_mode = 0
g.link.mock = MockLink()
g._start_new_game()
`);
    await stepFrames(emu, 3, 0);
    const adventure = await evalJson(emu, `{"seen": g.link.remote_seen, "op": g.remote_sprite.opacity, "state": g.state, "mode": g.link.remote_mode}`);
    assert.equal(adventure.seen, true, "Adventure handshake should detect its Skyline peer");
    assert.equal(adventure.op, 1.0, "Adventure should show the remote player");
    assert.equal(adventure.state, 1, "Adventure handshake should enter gameplay");
    assert.equal(adventure.mode, 0, "Adventure mode should be reported on link packets");
    await emu.runPython("g.pick_mode = 1; g._start_new_game()");
    await stepFrames(emu, 3, 0);
    const endless = await evalJson(emu, `{"seen": g.link.remote_seen, "state": g.state, "mode": g.link.remote_mode, "seed": g.link.remote_seed, "local_seed": g.endless_seed}`);
    assert.equal(endless.seen, true, "Endless handshake should detect its Skyline peer");
    assert.equal(endless.state, 1, "Endless handshake should enter gameplay");
    assert.equal(endless.mode, 1, "Endless mode should be reported on link packets");
    assert.equal(endless.seed, endless.local_seed, "Endless peers should share the host world seed");
    console.log("  PASS: Adventure and Endless link handshakes detect peers and sync their worlds!");
  }

  // Run a multi-line Python block (which must end with the __STATE__ print) and
  // return the parsed JSON. Unlike evalJson, this accepts full statement blocks.
  async function runState(emu, code) {
    const before = emu.stdoutLines.length;
    await emu.runPython(code);
    for (let i = emu.stdoutLines.length - 1; i >= before; i--) {
      if (emu.stdoutLines[i].startsWith("__STATE__")) {
        return JSON.parse(emu.stdoutLines[i].slice("__STATE__".length));
      }
    }
    throw new Error("No __STATE__ output captured");
  }

  // 13. Endless boss generation returns varied HP/name and the loader applies it
  {
    console.log("[13/18] Testing Endless boss name/HP generation & application...");
    const emu = await bootGame();
    const r = await runState(emu, `
import levels
g.is_endless = True
sec = levels.generate_endless_chunk(2, g.endless_seed + 2*7919)
g._load_sector(2, reset_hp=True)
print("__STATE__" + json.dumps({
  "hp": g.enemies.boss_slot.hp,
  "max": g.enemies.boss_slot.max_hp,
  "label": g.boss_label.text,
  "exp_hp": sec["boss_hp"],
  "exp_name": sec["boss_name"],
  "has_boss": sec["has_boss"]
}))
`);
    assert.equal(r.has_boss, true, "chunk 2 must generate a boss");
    assert.equal(r.hp, r.exp_hp, `Endless boss HP should be ${r.exp_hp}, got ${r.hp}`);
    assert.equal(r.label, r.exp_name, `Endless boss label should be ${r.exp_name}, got ${r.label}`);
    console.log(`  PASS: Endless boss "${r.exp_name}" applied at HP ${r.hp}!`);
  }

  // 14. Restarting (incl. pause-restart) preserves a new high score
  {
    console.log("[14/18] Testing pause-restart preserves new high score...");
    const emu = await bootGame();
    const best = await runState(emu, `
g.best_score = 100
g.score = 200
g._start_new_game()
print("__STATE__" + json.dumps({"best": g.best_score}))
`);
    assert.equal(best.best, 200, `Expected best_score persisted as 200, got ${best.best}`);
    console.log("  PASS: New record (200) preserved across restart!");
  }

  // 15. Weapon switching never shortens another weapon's cooldown
  {
    console.log("[15/18] Testing weapon-switch cooldown isolation...");
    const emu = await bootGame();
    const cd = await runState(emu, `
g.player.cooldowns = [0.0, 0.0, 0.0, 0.0, 0.0]
g.player.weapon_idx = 4
g.player.cooldowns[4] = 0.62
g.player.equip(0)
rail_after_swap_away = g.player.cooldowns[4]
g.player.equip(4)
rail_after_swap_back = g.player.cooldowns[4]
print("__STATE__" + json.dumps({"a": rail_after_swap_away, "b": rail_after_swap_back}))
`);
    assert.equal(cd.a, 0.62, "railgun cooldown must survive swapping away");
    assert.equal(cd.b, 0.62, "railgun cooldown must survive swapping back");
    console.log("  PASS: Railgun 0.62s cooldown preserved across weapon swaps!");
  }

  // 16. Camera-shake magnitude resets when the timer expires
  {
    console.log("[16/18] Testing camera-shake magnitude reset...");
    const emu = await bootGame();
    const sh = await runState(emu, `
g._start_new_game()
g.shake_mag = 5.0
g.shake_timer = 0.001
g.step(0.2)
print("__STATE__" + json.dumps({"mag": g.shake_mag, "timer": g.shake_timer}))
`);
    assert.equal(sh.timer, 0.0, "shake timer should expire");
    assert.equal(sh.mag, 0.0, "shake magnitude must reset to 0");
    console.log("  PASS: Shake magnitude reset after timer expiry!");
  }

  // 17. Muzzle flash hidden on reset (sector change / restart)
  {
    console.log("[17/18] Testing muzzle flash cleared on reset...");
    const emu = await bootGame();
    const mz = await runState(emu, `
g.player.try_fire(g.bullets, g.fx, g.play_sfx)
before = g.player.muzzle_node.opacity
g.player.reset(g.player.x, g.player.y)
after = g.player.muzzle_node.opacity
print("__STATE__" + json.dumps({"before": before, "after": after}))
`);
    assert.equal(mz.before, 1.0, "muzzle should be visible after firing");
    assert.equal(mz.after, 0.0, "muzzle must be hidden after reset");
    console.log("  PASS: Muzzle flash hidden on reset!");
  }

  // 18. Link resync on garbage/fragmentation + disconnect clears remote
  {
    console.log("[18/18] Testing Link resync & disconnect handling...");
    const emu = await bootGame();
    const res = await runState(emu, `
import struct
class FragMock:
    def __init__(self):
        self.tx = bytearray(); self.rx = bytearray(); self._conn = True
    def connected(self): return self._conn
    def is_host(self): return True
    def send(self, data, count, offset):
        count = min(count, len(data) - offset)
        self.tx.extend(data[offset:offset + count])
        return count
    def clear_send(self): self.tx = bytearray()
    def clear_read(self): self.rx = bytearray()
    def available(self): return len(self.rx)
    def read_into(self, buffer, count, offset=0):
        count = min(count, len(self.rx), len(buffer) - offset)
        buffer[offset:offset + count] = self.rx[:count]
        self.rx = self.rx[count:]
        return count
PKT = "<2siibBBBBHHI"
g.is_2p = True
g.link.mock = FragMock()
g.link.enabled = True
g.link._was_connected = True
pkt = bytearray(struct.pack(PKT, b"SK", 100, 200, 1, 2, 3, 1, 0, 1, 4242, 0))
# Leading garbage with no valid magic -> skipped, real packet found
g.link.mock.rx = bytearray([9,9,9,9,9]) + pkt
g.link.sync(0,0,1,0,5,False,0,0)
seen_after_garbage = g.link.remote_seen
# Fragmentation: a partial packet must not crash or clear an already-seen peer,
# and the completed packet (partial + remainder) must parse to the right fields.
g.link.mock.rx = pkt[:5]
g.link.sync(0,0,1,0,5,False,0,0)
seen_partial = g.link.remote_seen
g.link.mock.rx = pkt[5:]
g.link.sync(0,0,1,0,5,False,0,0)
seen_complete = g.link.remote_seen
parsed_sector = g.link.remote_sector
parsed_score = g.link.remote_score
# Disconnect
g.link.mock._conn = False
g.link.sync(0,0,1,0,5,False,0,0)
seen_disconnected = g.link.remote_seen
print("__STATE__" + json.dumps({"g": seen_after_garbage, "p": seen_partial, "c": seen_complete, "d": seen_disconnected, "sec": parsed_sector, "score": parsed_score}))
`);
    assert.equal(res.g, true, "should resync past leading garbage");
    assert.equal(res.p, true, "partial packet must not clear an already-seen peer");
    assert.equal(res.c, true, "completed packet must keep remote_seen");
    assert.equal(res.sec, 1, "reassembled packet must parse sector correctly");
    assert.equal(res.score, 4242, "reassembled packet must parse score correctly");
    assert.equal(res.d, false, "disconnect must clear remote_seen");
    console.log("  PASS: Link resync + disconnect handling verified!");
  }

  // 19. Endless death resets upgrades but coins persist across the restart
  {
    console.log("[19/19] Testing Endless death resets upgrades, coins persist...");
    const emu = await bootGame();
    await emu.runPython(`
g.pick_mode = 1
g.pick_players = 0
g._start_new_game()
g.coins = 20
`);
    await stepFrames(emu, 1, 0);
    // Open the Endless upgrade store (MENU in an Endless run).
    await stepFrames(emu, 1, BUTTONS.MENU);
    await stepFrames(emu, 1, 0);
    const stUp = await evalJson(emu, `{"state": g.state}`);
    assert.equal(stUp.state, 6, `Expected STATE_UPGRADE (6), got ${stUp.state}`);
    // Buy RATE then DMG (cost 5 each -> 10 coins spent, 10 remain).
    await stepFrames(emu, 1, BUTTONS.A);   // buy rate
    await stepFrames(emu, 1, 0);
    await stepFrames(emu, 1, BUTTONS.DOWN);
    await stepFrames(emu, 1, 0);
    await stepFrames(emu, 1, BUTTONS.A);   // buy dmg
    await stepFrames(emu, 1, 0);
    const bought = await evalJson(emu, `{"coins": g.coins, "rate": g.endless_upgrades["pistol"]["rate"], "dmg": g.endless_upgrades["pistol"]["dmg"]}`);
    assert.equal(bought.coins, 10, "Expected 10 coins after buying 2 upgrades");
    assert.equal(bought.rate, 1, "Expected rate lv1 purchased");
    assert.equal(bought.dmg, 1, "Expected dmg lv1 purchased");
    // Leave the upgrade store back to play, then die.
    await stepFrames(emu, 1, BUTTONS.MENU);
    await stepFrames(emu, 1, 0);
    const preDeath = await evalJson(emu, `{"state": g.state, "coins": g.coins, "rate": g.endless_upgrades["pistol"]["rate"]}`);
    assert.equal(preDeath.state, 1, "Expected STATE_PLAYING (1) before death");
    assert.equal(preDeath.coins, 10, "Coins must be intact before death");
    assert.equal(preDeath.rate, 1, "Upgrades must be intact before death");
    await emu.runPython("g.player.hp = 0");
    await stepFrames(emu, 1, 0);            // hp<=0 -> GAMEOVER
    const dead = await evalJson(emu, `{"state": g.state, "coins": g.coins, "rate": g.endless_upgrades["pistol"]["rate"]}`);
    assert.equal(dead.state, 4, `Expected STATE_GAMEOVER (4), got ${dead.state}`);
    // Restart from the game-over screen (A -> _start_new_game).
    await stepFrames(emu, 1, BUTTONS.A);
    const restarted = await evalJson(emu, `{"state": g.state, "coins": g.coins, "rate": g.endless_upgrades["pistol"]["rate"], "dmg": g.endless_upgrades["pistol"]["dmg"], "size": g.endless_upgrades["pistol"]["size"]}`);
    assert.equal(restarted.coins, 10, "Coins must NOT reset on death (persist forever)");
    assert.equal(restarted.rate, 0, "Endless upgrades must reset to 0 on death");
    assert.equal(restarted.dmg, 0, "Endless upgrades must reset to 0 on death");
    assert.equal(restarted.size, 0, "Endless upgrades must reset to 0 on death");
    assert.equal(restarted.state, 1, "Expected STATE_PLAYING (1) after restart");
    console.log("  PASS: Endless death resets upgrades, coins persist across restart!");
  }

  console.log("\nALL 19 EXTENDED STRESS TESTS PASSED!");
}

main().catch((err) => {
  console.error("\nSTRESS TEST FAILED:", err);
  process.exit(1);
});
