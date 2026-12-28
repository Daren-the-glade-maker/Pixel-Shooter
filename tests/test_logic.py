"""Pure-CPython logic tests for Skyline Strike.

These run the actual game modules against engine stubs (no WASM simulator), so
they verify the gameplay/bug fixes deterministically and fast. The Node.js
`run_emulator_tests.mjs` / `run_stress_tests.mjs` suites cover the on-device
emulator path; this file complements them with targeted unit checks.
"""

import os
import sys
import struct

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "Skyline-Strike"))

import engine_stubs  # noqa: E402
engine_stubs.install()
engine_stubs.reset_save()

from game import STATE_LINK_WAIT, STATE_PLAYING, SkylineGame  # noqa: E402
from entities import (  # noqa: E402
    BOSS_KINDS,
    ENEMY_STATS,
    FLYER_KINDS,
    FxPool,
    BulletPool,
    EnemyManager,
    GROUND_BOSS_KINDS,
    HOPPER_KINDS,
    Player,
    TURRET_KINDS,
    WALKER_KINDS,
)
from levels import (  # noqa: E402
    ENDLESS_BOSSES,
    FLYER_ENEMY_KINDS,
    GROUND_SPAWN_KINDS,
    SECTORS,
    THEME_BOSS_KINDS,
    THEME_ENEMY_SETS,
    generate_endless_chunk,
)
import link as link_module  # noqa: E402
from link import LinkManager, MODE_ADVENTURE, MODE_ENDLESS, PKT_FMT, PKT_SIZE, STALE_SYNCS  # noqa: E402
from engine_stubs import Color  # noqa: E402

# Which theme each handcrafted sector belongs to (city/forest/volcano/ice)
THEME_OF_SECTOR = {0: 0, 1: 0, 2: 0, 3: 0, 4: 1, 5: 1, 6: 2, 7: 2, 8: 3, 9: 3}


def new_game():
    engine_stubs.reset_save()
    engine_stubs.reset_buttons()
    g = SkylineGame(headless_fast=True)
    return g


# ---------------------------------------------------------------------------
# #1 Endless boss name / HP is generated and actually applied
# ---------------------------------------------------------------------------
def test_endless_boss_name_and_hp():
    g = new_game()
    g.is_endless = True
    seed = g.endless_seed + 2 * 7919
    sec = generate_endless_chunk(2, seed)  # chunk 2 forces has_boss=True (2%3==2)
    assert sec["has_boss"] is True
    assert sec["boss_name"] in [b[0] for b in ENDLESS_BOSSES]
    assert sec["boss_hp"] in [b[1] for b in ENDLESS_BOSSES]

    g._load_sector(2, reset_hp=True)
    assert g.enemies.boss_slot is not None
    assert g.enemies.boss_slot.max_hp == sec["boss_hp"], (g.enemies.boss_slot.max_hp, sec["boss_hp"])
    assert g.enemies.boss_slot.hp == sec["boss_hp"]
    assert g.boss_label.text == sec["boss_name"], (g.boss_label.text, sec["boss_name"])

    # Adventure boss still uses the canonical label (no endless name bleeds in)
    g.is_endless = False
    g._load_sector(2, reset_hp=True)
    assert g.boss_label.text == "SKY SENTINEL"


# ---------------------------------------------------------------------------
# Themed enemy sets: every world fields its own roster & its own boss
# ---------------------------------------------------------------------------
def test_theme_enemy_sets_and_bosses():
    for idx, sec in enumerate(SECTORS):
        th = THEME_OF_SECTOR[idx]
        boss_seen = None
        for (kind, _x, _y, _mn, _mx) in sec["enemies"]:
            if kind in BOSS_KINDS:
                boss_seen = kind
                assert kind in THEME_BOSS_KINDS[th], (idx, kind)
                assert sec.get("boss_name"), idx
            else:
                assert kind in THEME_ENEMY_SETS[th], (idx, kind, th)
        assert (boss_seen is not None) == sec["has_boss"], idx

    # Boss contract relied on by the emulator suite: one take_damage(180)
    # kills every adventure boss and pays exactly 1000 points; the classic
    # Sky Sentinel stays at exactly 180 HP.
    for kind in BOSS_KINDS:
        st = ENEMY_STATS[kind]
        assert st["points"] == 1000, kind
        assert st["hp"] <= 180, kind
    assert ENEMY_STATS["boss"]["hp"] == 180


# ---------------------------------------------------------------------------
# Theme-specific parallax BMPs are selected for each adventure/endless world
# ---------------------------------------------------------------------------
def test_theme_background_assets_and_sector_selection():
    far_files = (
        "bg_far.bmp", "bg_forest_far.bmp", "bg_lava_far.bmp", "bg_ice_far.bmp",
    )
    mid_files = (
        "bg_mid.bmp", "bg_forest_mid.bmp", "bg_lava_mid.bmp", "bg_ice_mid.bmp",
    )
    asset_dir = os.path.join(os.path.dirname(__file__), "..", "Skyline-Strike", "assets")
    backgrounds = []
    for filename, expected_height in zip(far_files + mid_files, (56,) * 4 + (64,) * 4):
        with open(os.path.join(asset_dir, filename), "rb") as asset:
            data = asset.read()
        assert data[:2] == b"BM", filename
        width, height = struct.unpack_from("<ii", data, 18)
        assert (width, height) == (128, expected_height), (filename, width, height)
        backgrounds.append(data)
    assert len(set(backgrounds)) == len(backgrounds), "Each parallax layer should have its own BMP art"

    far_paths = [
        "assets/bg_far.bmp", "assets/bg_forest_far.bmp",
        "assets/bg_lava_far.bmp", "assets/bg_ice_far.bmp",
    ]
    mid_paths = [
        "assets/bg_mid.bmp", "assets/bg_forest_mid.bmp",
        "assets/bg_lava_mid.bmp", "assets/bg_ice_mid.bmp",
    ]
    game = new_game()
    for idx, theme in THEME_OF_SECTOR.items():
        game.is_endless = False
        game._load_sector(idx, reset_hp=True)
        assert game.far_nodes[0].texture.path == far_paths[theme], (idx, game.far_nodes[0].texture.path)
        assert game.mid_nodes[0].texture.path == mid_paths[theme], (idx, game.mid_nodes[0].texture.path)
        assert game.far_nodes[1].texture is game.far_nodes[0].texture
        assert game.mid_nodes[1].texture is game.mid_nodes[0].texture

    game.is_endless = True
    for chunk in range(4):
        game._load_sector(chunk, reset_hp=True)
        assert game.far_nodes[0].texture.path == far_paths[chunk]
        assert game.mid_nodes[0].texture.path == mid_paths[chunk]


# ---------------------------------------------------------------------------
# Endless generator: theme-matched enemies + bosses across all chunks
# ---------------------------------------------------------------------------
def test_endless_theme_matched_roster():
    seen = set()
    for chunk in range(48):
        th = chunk % 4
        sec = generate_endless_chunk(chunk, 4242 + chunk * 7919)
        bosses = [k for (k, *_rest) in sec["enemies"] if k in BOSS_KINDS]
        if sec["has_boss"]:
            assert len(bosses) == 1, (chunk, bosses)
            assert bosses[0] in THEME_BOSS_KINDS[th], (chunk, bosses)
            assert sec["boss_name"] in [b[0] for b in ENDLESS_BOSSES], chunk
            assert sec["boss_hp"] in [b[1] for b in ENDLESS_BOSSES], chunk
        else:
            assert not bosses, chunk
        for (kind, _x, y, _mn, _mx) in sec["enemies"]:
            seen.add(kind)
            if kind in BOSS_KINDS:
                if kind in GROUND_SPAWN_KINDS:
                    # Ground bosses stand on the rooftop (roof y in 24..36)
                    assert 13 <= y <= 25, (chunk, kind, y)
            else:
                assert kind in THEME_ENEMY_SETS[th], (chunk, kind, th)
                if kind in FLYER_ENEMY_KINDS:
                    assert y <= 4, (chunk, kind, y)

    # The generator must be able to field every regular kind and every boss.
    all_regular = set()
    for pool in THEME_ENEMY_SETS.values():
        all_regular |= set(pool)
    missing = (all_regular | set(BOSS_KINDS)) - seen
    assert not missing, sorted(missing)


# ---------------------------------------------------------------------------
# Every one of the 21 kinds runs its AI and (except the city hopper) fires
# ---------------------------------------------------------------------------
def test_every_enemy_kind_runs_and_fires():
    class _DummyPlayer:
        HALF_W = 4.5
        HALF_H = 7.5

        def __init__(self):
            self.x = 340.0
            self.y = 20.0
            self.hp = 5
            self.invuln_timer = 0.0

        def take_damage(self, amount, fx, play_sfx):
            return False

    tex = {k: object() for k in ENEMY_STATS}
    mgr = EnemyManager(tex, pool_size=10)
    player = _DummyPlayer()
    fx = FxPool(18)
    bullets = BulletPool(18)
    buildings = [(-32, 700, 30, 0)]
    played = []

    def play_sfx(key, channel=0):
        played.append(key)

    kinds = (list(WALKER_KINDS) + list(FLYER_KINDS) + list(TURRET_KINDS)
             + list(HOPPER_KINDS) + list(BOSS_KINDS))
    fired = {}
    for kind in kinds:
        if kind in GROUND_BOSS_KINDS:
            y = 19.0
        elif kind in BOSS_KINDS:
            y = -4.0
        elif kind in FLYER_KINDS:
            y = -6.0
        else:
            y = 20.0
        mgr.clear()
        mgr.load_sector([(kind, 340.0, y, 240.0, 440.0)])
        slot = mgr.slots[0]
        assert slot.alive, kind
        if kind in BOSS_KINDS:
            assert mgr.boss_slot is slot, kind
        prev = 0
        volleys = 0
        for _ in range(300):
            mgr.update(1.0 / 60.0, player, buildings, bullets, fx, play_sfx)
            fx.update(1.0 / 60.0)
            bullets.update(1.0 / 60.0, buildings, fx)
            now = sum(1 for b in bullets.items if b.active)
            if now > prev:
                volleys += 1
            prev = now
        fired[kind] = volleys
        pts = slot.take_damage(9999, fx, play_sfx)
        expect = 1000 if kind in BOSS_KINDS else ENEMY_STATS[kind]["points"]
        assert pts == expect, (kind, pts, expect)
        bullets.clear()
        fx.clear()

    # The classic city hopper stays a pure contact hazard; everything else
    # (walkers, flyers, turrets, themed hoppers, all 5 bosses) must attack.
    assert fired["hopper"] == 0, fired
    for kind in kinds:
        if kind != "hopper":
            assert fired[kind] > 0, (kind, fired[kind])


# ---------------------------------------------------------------------------
# #3 Weapon switching must not shorten an active cooldown (exploit fix)
# ---------------------------------------------------------------------------
def test_weapon_switch_keeps_cooldown():
    g = new_game()
    p = g.player

    # Fire the railgun so only the railgun's own timer is long.
    p.weapon_idx = 4
    p.cooldowns = [0.0, 0.0, 0.0, 0.0, 0.0]
    p.cooldowns[4] = 0.62

    # Swapping away and back must NOT shorten the railgun's cooldown, otherwise
    # tapping LB/RB while holding fire would let it bypass its 0.62s wind-up.
    p.equip(0)  # -> pistol
    assert p.cooldowns[4] == 0.62, p.cooldowns
    p.equip(4)  # -> back to railgun
    assert p.cooldowns[4] == 0.62, p.cooldowns

    # The pistol remains independently ready.
    p.weapon_idx = 0
    assert p.fire_timer == 0.0

    # Rapid switching while "holding fire" cannot dip below the active weapon's timer.
    p.cooldowns = [0.0, 0.0, 0.0, 0.0, 0.0]
    p.cooldowns[4] = 0.48
    p.equip(4)
    assert p.cooldowns[4] == 0.48


# ---------------------------------------------------------------------------
# #4 Restarting (incl. from the pause screen) preserves a new high score
# ---------------------------------------------------------------------------
def test_pause_restart_saves_best():
    g = new_game()
    g.best_score = 100
    g.score = 200  # run beat the record
    g._start_new_game()
    assert g.best_score == 200, g.best_score
    assert engine_stubs._save_store.get("best_score") == 200


# ---------------------------------------------------------------------------
# #5 Camera-shake magnitude resets when the timer expires
# ---------------------------------------------------------------------------
def test_shake_magnitude_resets():
    g = new_game()
    g._start_new_game()
    g.shake_mag = 5.0
    g.shake_timer = 0.001
    g.step(0.2)
    assert g.shake_timer == 0.0
    assert g.shake_mag == 0.0, g.shake_mag


# ---------------------------------------------------------------------------
# #6 Muzzle flash is hidden on reset (sector change / restart)
# ---------------------------------------------------------------------------
def test_muzzle_hidden_on_reset():
    g = new_game()
    g.player.try_fire(g.bullets, g.fx, g.play_sfx)
    assert g.player.muzzle_node.opacity == 1.0
    g.player.reset(g.player.x, g.player.y)
    assert g.player.muzzle_node.opacity == 0.0


# ---------------------------------------------------------------------------
# #7 Chasm fall costs a shield even while combat-invulnerable
# ---------------------------------------------------------------------------
def test_chasm_penalty_ignores_invuln():
    g = new_game()
    g._load_sector(0, reset_hp=True)
    p = g.player
    p.hp = 3
    p.invuln_timer = 5.0  # combat invulnerable
    p.x = 50.0
    p.y = 140.0
    p.on_ground = False
    p.update(0.016, g.buildings, g.ac_platforms, g.fx, g.play_sfx,
             min_x=-26.0, max_x=g.level_max_x)
    assert p.hp == 2, p.hp
    assert p.y < 92.0, p.y


# ---------------------------------------------------------------------------
# #8 Bullet-pool saturation: never steal the opposite side's slot; drop instead
# ---------------------------------------------------------------------------
def test_pool_keeps_ownership():
    pool = BulletPool(18)
    for i in range(18):
        pool.spawn(float(i), 0, 0, 0, 3, 3, Color(), 1, 5.0, from_player=False)
    assert sum(1 for b in pool.items if b.active) == 18

    ret = pool.spawn(0, 0, 0, 0, 3, 3, Color(), 1, 5.0, from_player=True)
    assert ret is None, "player shot must be dropped, not steal an enemy slot"
    assert all((not b.active or b.from_player is False) for b in pool.items)
    assert sum(1 for b in pool.items if b.active) == 18

    # Same-ownership saturation still recycles the oldest player bullet.
    pool2 = BulletPool(18)
    for i in range(18):
        pool2.spawn(float(i), 0, 0, 0, 3, 3, Color(), 1, 5.0, from_player=True)
    ret = pool2.spawn(0, 0, 0, 0, 3, 3, Color(), 1, 5.0, from_player=True)
    assert ret is not None
    assert sum(1 for b in pool2.items if b.active) == 18


def test_bullets_despawn_after_off_camera():
    # Bullets must despawn once they have spent 0.1s outside the visible viewport,
    # but survive a brief clip off-screen and reset their timer on return. The
    # viewport is passed explicitly (cam +/- margin) so the behavior is testable
    # without the camera; the game wires the real camera rect into update().
    pool = BulletPool(8)
    b = pool.spawn(50, 50, 0, 0, 3, 3, Color(), 1, 5.0, from_player=True)
    # In-viewport: must never despawn.
    for _ in range(10):
        pool.update(1 / 60.0, [], None, 0.0, 100.0, 0.0, 100.0)
    assert b.active is True
    # Shove it far off to the left and step just under 0.1s.
    b.x = -200.0
    for _ in range(5):  # ~0.083s < 0.1s
        pool.update(1 / 60.0, [], None, 0.0, 100.0, 0.0, 100.0)
    assert b.active is True, "bullet must survive just under 0.1s off-camera"
    # Cross the 0.1s threshold -> despawn.
    for _ in range(4):  # total ~0.15s > 0.1s
        pool.update(1 / 60.0, [], None, 0.0, 100.0, 0.0, 100.0)
    assert b.active is False, "bullet must despawn after 0.1s off-camera"
    # A bullet travelling THROUGH the viewport must not despawn.
    b2 = pool.spawn(50, 50, -50.0, 0, 3, 3, Color(), 1, 5.0, from_player=True)
    for _ in range(10):
        pool.update(1 / 60.0, [], None, 0.0, 100.0, 0.0, 100.0)
    assert b2.active is True, "bullet moving through the viewport must not despawn"
    # With no viewport supplied the legacy behavior (no off-camera despawn) holds.
    b3 = pool.spawn(50, 50, 0, 0, 3, 3, Color(), 1, 5.0, from_player=True)
    b3.x = -9999.0
    for _ in range(20):
        pool.update(1 / 60.0, [], None)
    assert b3.active is True, "without a viewport arg bullets must not despawn off-camera"


# ---------------------------------------------------------------------------
# #9 / #10 Link: resync on garbage, survive fragmentation, detect disconnect/stale
# ---------------------------------------------------------------------------
class _MockLink:
    def __init__(self, connected=True):
        self.tx = bytearray()
        self.rx = bytearray()
        self._conn = connected

    def connected(self):
        return self._conn

    def is_host(self):
        return True

    def send(self, data, count=None, offset=0):
        # Match SDK send(bytearray, count, offset) and report accepted bytes.
        count = len(data) - offset if count is None else min(count, len(data) - offset)
        self.tx.extend(data[offset:offset + count])  # separate direction, not looped into RX
        return count

    def clear_send(self):
        self.tx = bytearray()

    def clear_read(self):
        self.rx = bytearray()

    def available(self):
        return len(self.rx)

    def read_into(self, buffer, count=None, offset=0):
        count = len(self.rx) if count is None else min(count, len(self.rx))
        count = min(count, len(buffer) - offset)
        buffer[offset:offset + count] = self.rx[:count]
        self.rx = self.rx[count:]
        return count


def _pkt(x=10, y=20, facing=1, weapon=2, hp=3, firing=1, mode=MODE_ADVENTURE,
         sector=1, score=4242, seed=0):
    return bytearray(struct.pack(PKT_FMT, b"SK", x * 10, y * 10, facing,
                                weapon, hp, firing, mode, sector, score, seed))


class _ClientMockLink(_MockLink):
    """A mock CDC link that reports the *device* (client) USB role."""

    def is_host(self):
        return False


def test_link_packet_carries_mode_and_large_endless_chunk_seed():
    lm = LinkManager()
    lm.mock = _MockLink()
    lm.enabled = True
    lm._was_connected = True
    lm.mock.rx = _pkt(x=50000, y=2, mode=MODE_ENDLESS, sector=300, seed=0x1234ABCD)
    lm.sync(50000, 2, 1, 3, 4, True, 300, 900, MODE_ENDLESS, 0x1234ABCD)
    assert lm.remote_seen is True
    assert lm.remote_mode == MODE_ENDLESS
    assert lm.remote_sector == 300
    assert lm.remote_seed == 0x1234ABCD
    assert lm.remote_x == 50000, "Endless X must survive beyond signed 16-bit tenths"
    assert len(lm.mock.tx) == PKT_SIZE


def test_two_peer_link_packet_exchange_in_both_modes():
    class Endpoint:
        def __init__(self, host):
            self.host = host
            self.peer = None
            self.rx = bytearray()

        def connected(self):
            return True

        def is_host(self):
            return self.host

        def send(self, data, count, offset):
            count = min(count, len(data) - offset)
            self.peer.rx.extend(data[offset:offset + count])
            return count

        def clear_send(self):
            pass

        def clear_read(self):
            self.rx = bytearray()

        def available(self):
            return len(self.rx)

        def read_into(self, buffer, count, offset=0):
            count = min(count, len(self.rx), len(buffer) - offset)
            buffer[offset:offset + count] = self.rx[:count]
            self.rx = self.rx[count:]
            return count

    host_ep, client_ep = Endpoint(True), Endpoint(False)
    host_ep.peer, client_ep.peer = client_ep, host_ep
    host, client = LinkManager(), LinkManager()
    host.mock, client.mock = host_ep, client_ep
    host.enabled = client.enabled = True

    # Both sides start disconnected and discover the peer while the repeated
    # link poll loop runs, clearing any bytes left from before this session.
    # Repeated state frames complete the handshake despite asymmetric timing.
    for _ in range(3):
        host.sync(12, 24, 1, 0, 5, False, 0, 0, MODE_ADVENTURE, 0)
        client.sync(30, 18, -1, 2, 4, True, 0, 0, MODE_ADVENTURE, 0)
    assert host.remote_seen and client.remote_seen
    assert host.remote_x == 30 and client.remote_x == 12
    assert host.remote_mode == client.remote_mode == MODE_ADVENTURE

    seed = 0x24681357
    host.sync(40, 18, 1, 1, 5, False, 37, 80, MODE_ENDLESS, seed)
    client.sync(45, 16, -1, 2, 4, True, 37, 70, MODE_ENDLESS, seed + 1)
    host.sync(40, 18, 1, 1, 5, False, 37, 80, MODE_ENDLESS, seed)
    assert host.remote_mode == client.remote_mode == MODE_ENDLESS
    assert host.remote_sector == client.remote_sector == 37
    assert host.remote_seed == seed + 1 and client.remote_seed == seed


def test_link_establishes_connection_like_wall_racer():
    # Connection establishment mirrors Wall Racer C: the SDK's USB host/device
    # role flip enumerates the peer while engine.tick() pumps the link task, and a
    # connected() callback brings the link up the moment that happens. We NO
    # LONGER busy-poll connected() dozens of times per frame -- a single
    # connected() check per rendered frame (plus the per-call SDK task pump) is
    # enough, because the role flip is driven by the SDK, not by our polling.

    # --- Newer SDK exposes callbacks: connection arrives via the callback ---
    class CbSdk:
        def __init__(self):
            self.cb = None
            self.dcb = None
            self.starts = 0
            self._conn = False
            self.tx = bytearray()
            self._feed = bytearray()  # bytes the wire delivers to us (inbound)

        def set_connected_cb(self, cb):
            self.cb = cb

        def set_disconnected_cb(self, cb):
            self.dcb = cb

        def start(self):
            self.starts += 1

        def stop(self):
            pass

        def clear_send(self):
            self.tx = bytearray()

        def clear_read(self):
            self._feed = bytearray()

        def connected(self):
            return self._conn

        def is_host(self):
            return True

        def send(self, data, count, offset):
            count = min(count, len(data) - offset)
            self.tx.extend(data[offset:offset + count])
            return count

        def available(self):
            return len(self._feed)

        def read_into(self, buffer, count, offset=0):
            count = min(count, len(self._feed), len(buffer) - offset)
            buffer[offset:offset + count] = self._feed[:count]
            self._feed = self._feed[count:]
            return count

    old_link = link_module.engine_link
    sdk = CbSdk()
    link_module.engine_link = sdk
    try:
        lm = LinkManager()
        lm.start()
        assert sdk.starts == 1, "engine_link.start() must be called exactly once"
        assert sdk.cb is not None, "must register the connected callback like Wall Racer C"
        # Not connected until the SDK fires the callback on enumeration.
        assert lm.is_connected() is False
        # Bytes that arrived before enumeration are discarded by the connected
        # callback, exactly like Wall Racer C's clear_send()/clear_read().
        sdk._feed = b"\x00\x01\x02"
        sdk._conn = True
        sdk.cb()  # engine_link_module_task fires the connected callback
        assert lm.is_connected() is True
        assert sdk._feed == b"", "connected callback must clear pre-enumeration bytes"
        # First frame after connect: rising edge clears buffers, we transmit, but
        # the peer hasn't answered yet (no inbound data yet).
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        assert lm.remote_seen is False
        # The wire answers on a later frame; with no rising edge this frame the
        # buffered packet survives and is parsed.
        sdk._feed = _pkt()
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        assert lm.remote_seen is True
        # Unplug: restart only after the SDK has returned from its callback.
        sdk._conn = False
        sdk.dcb()
        assert sdk.starts == 1
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        assert lm.is_connected() is False
        assert sdk.starts == 2, "sync must restart discovery after unplug"
    finally:
        link_module.engine_link = old_link

    # --- Older SDK (no callbacks): a single connected() poll per frame suffices ---
    class PollingSdk(_MockLink):
        def __init__(self):
            super().__init__(connected=False)
            self.polls = 0

        def connected(self):
            self.polls += 1
            return self.polls >= 3  # enumerates after a few frames

    lm2 = LinkManager()
    lm2.mock = PollingSdk()
    lm2.start()  # start() itself polls connected() once (poll #1, not yet up)
    lm2.sync(0, 0, 1, 0, 5, False, 0, 0)  # poll #2 -> still acquiring
    lm2.sync(0, 0, 1, 0, 5, False, 0, 0)  # poll #3 -> enumerates this frame (rising edge clears rx)
    lm2.mock.rx = _pkt()                   # peer packet arrives after enumeration
    lm2.sync(0, 0, 1, 0, 5, False, 0, 0)   # poll #4 -> reads the buffered packet
    assert lm2.remote_seen is True
    # Exactly one connected() poll per sync -- no aggressive 48x burst.
    assert lm2.mock.polls == 4, "exactly one connected() poll per sync (no aggressive 48x burst)"


def test_sdk_callback_order_and_first_packet_survives():
    # Match the RP SDK: it invokes the disconnected callback, THEN stops USB
    # discovery. A restart inside the callback is lost to that subsequent stop.
    class CallbackSdk(_MockLink):
        def __init__(self):
            super().__init__(connected=False)
            self.starts = 0
            self.started = False
            self.connect_cb = None
            self.disconnect_cb = None

        def set_connected_cb(self, cb):
            self.connect_cb = cb

        def set_disconnected_cb(self, cb):
            self.disconnect_cb = cb

        def start(self):
            self.starts += 1
            self.started = True

        def stop(self):
            self.started = False

        def connect(self):
            self._conn = True
            self.connect_cb()

        def disconnect(self):
            self._conn = False
            self.disconnect_cb()
            self.started = False  # SDK's on_just_disconnected, after callback

    old_link = link_module.engine_link
    sdk = CallbackSdk()
    link_module.engine_link = sdk
    try:
        lm = LinkManager()
        lm.start()
        sdk.connect()  # callback arrives during engine.tick()
        sdk.rx = _pkt()  # peer sends before our next rendered frame
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        assert lm.remote_seen, "rising edge must not clear the peer packet twice"
        sdk.disconnect()
        assert not sdk.started and sdk.starts == 1
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        assert sdk.started and sdk.starts == 2
        assert not lm.usb_connected and not lm.remote_seen
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        assert sdk.starts == 2, "discovery must restart only once"
        sdk.connect()
        sdk.rx = _pkt()
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        assert lm.usb_connected and lm.remote_seen
        late_disconnect = sdk.disconnect_cb
        lm.stop()
        late_disconnect()
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        assert not sdk.started and sdk.starts == 2
    finally:
        link_module.engine_link = old_link


def test_link_accepts_already_connected_sdk_without_callback():
    # The SDK callback is edge-triggered. If it saw USB come up before the
    # game registered, connected() can be true without a new callback.
    class AlreadyConnectedSdk(_MockLink):
        def __init__(self):
            super().__init__(connected=True)
            self.starts = 0
            self.polls = 0
            self.clear_count = 0

        def set_connected_cb(self, cb):
            self.cb = cb

        def set_disconnected_cb(self, cb):
            self.dcb = cb

        def start(self):
            self.starts += 1

        def stop(self):
            pass

        def connected(self):
            self.polls += 1
            return self._conn

        def clear_read(self):
            self.clear_count += 1
            super().clear_read()

    original = link_module.engine_link
    sdk = AlreadyConnectedSdk()
    link_module.engine_link = sdk
    try:
        g = new_game()
        g.pick_players = 1
        g._start_new_game()
        sdk.rx = _pkt()
        g.step(1.0 / 60.0)
        assert sdk.polls == 1
        assert sdk.clear_count == 0, "do not discard a waiting peer packet"
        assert g.link.usb_connected and g.link.remote_seen
        assert g.state == STATE_PLAYING and g.toast_text.text == "2P LINKED!"
        # Even a missed disconnect callback is recovered on the next sync.
        sdk._conn = False
        g.link.sync(0, 0, 1, 0, 5, False, 0, 0)
        assert sdk.polls == 2
        assert not g.link.usb_connected and not g.link.remote_seen
        assert sdk.starts == 2
    finally:
        link_module.engine_link = original


def test_link_wait_shows_usb_and_peer_states_without_extra_polling():
    class CountingLink(_MockLink):
        def __init__(self):
            super().__init__(connected=False)
            self.polls = 0

        def connected(self):
            self.polls += 1
            return self._conn

    g = new_game()
    g.pick_players = 1
    g.link.mock = CountingLink()
    g._start_new_game()
    assert g.state == STATE_LINK_WAIT
    assert g.ov_line1.text == "USB NOT LINKED"
    before = g.link.mock.polls
    g.step(1.0 / 60.0)
    assert g.link.mock.polls == before + 1
    assert g.ov_sub.text.startswith("SEARCHING")
    assert g.ov_line1.text == "USB NOT LINKED"
    g.link.mock._conn = True
    before = g.link.mock.polls
    g.step(1.0 / 60.0)
    assert g.link.mock.polls == before + 1
    assert g.state == STATE_LINK_WAIT
    assert g.ov_sub.text == "USB CONNECTED"
    assert g.ov_line1.text.startswith("WAITING FOR P2")
    g.link.mock.rx = _pkt()
    g.step(1.0 / 60.0)
    assert g.state == STATE_PLAYING
    assert g.toast_text.text == "2P LINKED!"

    solo = new_game()
    solo.pick_players = 1
    solo.link.mock = CountingLink()
    solo._start_new_game()
    engine_stubs.press("B")
    solo.step(1.0 / 60.0)
    engine_stubs.reset_buttons()
    assert solo.state == STATE_PLAYING and not solo.is_2p
    assert not solo.link.enabled


def test_link_wait_uses_wall_racer_tick_pacing_and_restores_fps():
    class CountingLink(_MockLink):
        def __init__(self):
            super().__init__(connected=False)
            self.polls = 0

        def connected(self):
            self.polls += 1
            return self._conn

    old_limit, old_tick, old_dt = (engine_stubs.engine.fps_limit,
                                     engine_stubs.engine.tick,
                                     engine_stubs.engine.dt)
    limits = []
    ticks = [0]
    def gated_tick():
        ticks[0] += 1
        return ticks[0] % 7 == 0
    engine_stubs.engine.fps_limit = lambda fps: limits.append(fps)
    engine_stubs.engine.tick = gated_tick
    engine_stubs.engine.dt = lambda: 1.0 / 60.0
    try:
        g = new_game()
        g.headless_fast = False
        g.pick_players = 1
        g.link.mock = CountingLink()
        renders = []
        old_render = g._update_world_render
        def count_render():
            renders.append(g.link.enabled)
            old_render()
        g._update_world_render = count_render
        g._start_new_game()
        assert limits == [10]
        assert renders == [False], "prepare the backdrop before link discovery starts"
        polls = g.link.mock.polls
        g.tick_once()
        assert ticks[0] == 7, "engine.tick must keep running between rendered frames"
        assert g.link.mock.polls == polls + 1, "one USB status poll per rendered frame"
        assert renders == [False], "search must not rebuild the world each frame"

        g.link.mock._conn = True
        g.tick_once()
        assert g.state == STATE_LINK_WAIT
        g.link.mock.rx = _pkt()
        g.tick_once()
        assert g.state == STATE_PLAYING and limits == [10, 60]

        # Cancelling discovery must restore gameplay FPS as well.
        g2 = new_game()
        g2.headless_fast = False
        g2.pick_players = 1
        g2.link.mock = CountingLink()
        g2._start_new_game()
        engine_stubs.press("B")
        g2.step(1.0 / 60.0)
        engine_stubs.reset_buttons()
        assert g2.state == STATE_PLAYING and not g2.is_2p
        assert limits == [10, 60, 10, 60]

        # Headless mode keeps its disabled FPS limit for the test harness.
        g3 = new_game()
        g3.pick_players = 1
        g3.link.mock = CountingLink()
        g3._start_new_game()
        engine_stubs.press("B")
        g3.step(1.0 / 60.0)
        assert limits == [10, 60, 10, 60]
    finally:
        engine_stubs.reset_buttons()
        engine_stubs.engine.fps_limit = old_limit
        engine_stubs.engine.tick = old_tick
        engine_stubs.engine.dt = old_dt


def test_link_handles_partial_sdk_send_returns_without_packet_corruption():
    class ShortWriteLink(_MockLink):
        def __init__(self):
            super().__init__(connected=True)
            self.write_limit = 3
            self.offsets = []

        def send(self, data, count, offset):
            sent = min(self.write_limit, count, len(data) - offset)
            self.offsets.append(offset)
            self.tx.extend(data[offset:offset + sent])
            return sent

    lm = LinkManager()
    lm.mock = ShortWriteLink()
    lm.enabled = True
    lm._was_connected = True
    for _ in range(10):
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        if len(lm.mock.tx) >= PKT_SIZE:
            break
    assert len(lm.mock.tx) == PKT_SIZE
    assert lm.mock.tx[:2] == b"SK"
    assert lm.mock.offsets[:4] == [0, 3, 6, 9]
    assert lm._valid_packet(bytes(lm.mock.tx))
    assert not lm.last_error


def test_link_start_and_reconnect_support_older_sdk_api():
    class OlderEngineLink:
        """Strict API mock; the game should not require optional callbacks."""
        def __init__(self):
            self.starts = 0
            self.stops = 0
            self._conn = False

        def start(self):
            self.starts += 1

        def stop(self):
            self.stops += 1

        def clear_send(self):
            pass

        def clear_read(self):
            pass

        def connected(self):
            return self._conn

        def send(self, _data, _count, _offset):
            return 0

        def available(self):
            return 0

        def read_into(self, _buffer, _count, _offset=0):
            return 0

    old_link = link_module.engine_link
    legacy = OlderEngineLink()
    link_module.engine_link = legacy
    try:
        lm = LinkManager()
        lm.start()
        assert legacy.starts == 1, "start must not depend on is_started()"
        assert not lm.last_error
        legacy._conn = True
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        legacy._conn = False  # Older SDK has no disconnect callback to notify us.
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
        assert legacy.starts == 2, "polling should restart discovery after unplug"
        lm.stop()
        assert legacy.stops == 1
    finally:
        link_module.engine_link = old_link


def test_endless_link_wait_adopts_host_world_seed():
    class ClientMockLink(_MockLink):
        def is_host(self):
            return False

    g = new_game()
    g.pick_mode = 1
    g.pick_players = 1
    g.link.mock = ClientMockLink()
    g._start_new_game()
    assert g.state == STATE_LINK_WAIT
    local_seed = g.endless_seed
    host_seed = 0x13572468
    g.link.mock.rx = _pkt(mode=MODE_ENDLESS, sector=0, seed=host_seed)
    g.link._was_connected = True  # Packet arrives after the SDK's initial queue clear.
    g.step(1.0 / 60.0)
    assert g.state == STATE_PLAYING
    assert g.endless_seed == host_seed
    assert g.endless_seed != local_seed
    assert g._current_sec()["buildings"] == generate_endless_chunk(0, host_seed)["buildings"]


def test_missing_link_sdk_is_reported_in_link_wait_ui():
    original = link_module.engine_link
    link_module.engine_link = None
    try:
        g = new_game()
        g.pick_players = 1
        g._start_new_game()
        g.step(1.0 / 60.0)
        assert g.state == STATE_LINK_WAIT
        assert g.link.last_error
        assert g.ov_title.text == "LINK API ERROR"
    finally:
        link_module.engine_link = original


def test_link_requires_skyline_protocol_and_matching_mode():
    g = new_game()
    g.pick_mode = 1
    g.pick_players = 1
    g.link.mock = _MockLink()
    g._start_new_game()
    assert g.state == STATE_LINK_WAIT, "USB enumeration alone must not start a Skyline session"
    g.link.mock.rx = _pkt(mode=MODE_ADVENTURE, sector=0)
    g.link._was_connected = True
    g.step(1.0 / 60.0)
    assert g.state == STATE_LINK_WAIT
    assert g.ov_title.text == "MODE MISMATCH"
    assert g._link_mode_mismatch


def test_link_clean_packet():
    lm = LinkManager()
    lm.mock = _MockLink()
    lm.enabled = True
    lm._was_connected = True
    lm.mock.rx = _pkt()
    lm.sync(0, 0, 1, 0, 5, False, 0, 0)
    assert lm.remote_seen is True
    assert lm.remote_hp == 3 and lm.remote_score == 4242 and lm.remote_sector == 1


def test_link_resync_garbage():
    lm = LinkManager()
    lm.mock = _MockLink()
    lm.enabled = True
    lm._was_connected = True
    garbage = bytearray(b"\x00\x01\x02SK")  # SK appears mid-buffer
    lm.mock.rx = garbage + _pkt()
    lm.sync(0, 0, 1, 0, 5, False, 0, 0)
    assert lm.remote_seen is True
    assert lm.remote_sector == 1


def test_link_fragmentation():
    lm = LinkManager()
    lm.mock = _MockLink()
    lm.enabled = True
    lm._was_connected = True
    full = _pkt()
    lm.mock.rx = bytearray(full[:5])  # partial
    lm.sync(0, 0, 1, 0, 5, False, 0, 0)
    assert lm.remote_seen is False  # incomplete -> no false positive
    lm.mock.rx = bytearray(full[5:])  # remainder arrives
    lm.sync(0, 0, 1, 0, 5, False, 0, 0)
    assert lm.remote_seen is True


def test_link_disconnect():
    lm = LinkManager()
    lm.mock = _MockLink(connected=True)
    lm.enabled = True
    lm._was_connected = True
    lm.mock.rx = _pkt()
    lm.sync(0, 0, 1, 0, 5, False, 0, 0)
    assert lm.remote_seen is True
    lm.mock._conn = False  # cable unplugged
    lm.sync(0, 0, 1, 0, 5, False, 0, 0)
    assert lm.remote_seen is False


def test_link_stale():
    lm = LinkManager()
    lm.mock = _MockLink(connected=True)
    lm.enabled = True
    lm._was_connected = True
    lm.mock.rx = _pkt()
    lm.sync(0, 0, 1, 0, 5, False, 0, 0)
    assert lm.remote_seen is True
    lm.mock.rx = bytearray()  # peer stops transmitting
    for _ in range(STALE_SYNCS + 2):
        lm.sync(0, 0, 1, 0, 5, False, 0, 0)
    assert lm.remote_seen is False


# ---------------------------------------------------------------------------
# #17 (partial): received peer HP/score is surfaced in the 2P HUD
# ---------------------------------------------------------------------------
def test_remote_hud_surfacing():
    g = new_game()
    g.is_2p = True
    g.link = LinkManager()
    g.link.mock = _MockLink(connected=True)
    g.link.enabled = True
    g.link._was_connected = True
    g.link.mock.rx = _pkt(x=5, y=10, facing=1, weapon=1, hp=4, firing=0, sector=0, score=777)
    g.link.sync(0, 0, 1, 0, 5, False, 0, 0)
    g._update_remote_hud()
    assert g.remote_hud.opacity == 1.0
    assert "P2" in g.remote_hud.text and "777" in g.remote_hud.text
    g.link.remote_seen = False
    g._update_remote_hud()
    assert g.remote_hud.opacity == 0.0


# ---------------------------------------------------------------------------
# TRUE CO-OP: host-authoritative world sync (encode/decode + host/client split)
# ---------------------------------------------------------------------------
def test_coop_world_codec_roundtrip():
    from coop import encode_world, decode_world

    state = {
        "sector": 3,
        "host_hp": 4, "host_max_hp": 5, "host_facing": -1,
        "host_weapon": 2, "host_x": 1234, "host_y": -56,
        "client_hp": 2,
        "score": 4242,
        "enemies": [
            {"kind": "scout", "x": 100, "y": 30, "hp": 12, "maxhp": 30},
            {"kind": "boss_magma", "x": -40, "y": 12, "hp": 180, "maxhp": 180},
        ],
        "bullets": [
            {"x": 50, "y": 20, "owner": 0},
            {"x": 60, "y": 21, "owner": 1},
            {"x": 70, "y": 22, "owner": 2},
        ],
        "pickups": [
            {"kind": "med", "x": 200, "y": 40},
            {"kind": "star", "x": 210, "y": 41},
        ],
        "fx": [
            {"x": 88, "y": 33, "w": 4, "h": 4, "r": 255, "g": 220, "b": 60, "opacity": 200},
            {"x": 90, "y": 31, "w": 3, "h": 3, "r": 70, "g": 240, "b": 255, "opacity": 255},
        ],
    }
    raw = encode_world(state)
    assert raw[0:2] == b"WS", raw[0:2]
    (length,) = struct.unpack_from("<H", raw, 2)
    assert len(raw) == 4 + length
    dec = decode_world(raw)
    assert dec is not None
    assert dec["sector"] == 3
    assert dec["host_hp"] == 4 and dec["host_max_hp"] == 5
    assert dec["host_facing"] == -1
    assert dec["host_weapon"] == 2
    assert dec["host_x"] == 1234 and dec["host_y"] == -56
    assert dec["client_hp"] == 2
    assert dec["score"] == 4242
    assert len(dec["enemies"]) == 2
    assert dec["enemies"][1]["kind"] == "boss_magma"
    assert dec["enemies"][0]["hp"] == 12
    assert len(dec["bullets"]) == 3
    assert [b["owner"] for b in dec["bullets"]] == [0, 1, 2]
    assert len(dec["pickups"]) == 2
    assert dec["pickups"][1]["kind"] == "star"
    assert len(dec["fx"]) == 2
    assert dec["fx"][0]["r"] == 255 and dec["fx"][0]["g"] == 220
    assert dec["fx"][1]["opacity"] == 255
    # Garbage / short frames decode to None, never raise.
    assert decode_world(b"WS\x00\x00") is None
    assert decode_world(b"XXNOPE") is None


def test_coop_host_streams_world_and_drives_remote():
    g = new_game()
    g.is_2p = True
    g.link = LinkManager()
    g.link.mock = _MockLink(connected=True)  # is_host() -> True
    g.link.enabled = True
    g.link._was_connected = True
    g.link.remote_seen = True
    g._link_announced = True
    g.state = STATE_PLAYING
    g._load_sector(0, reset_hp=True)

    # Feed the client's player packet so the host learns its position/facing.
    g.link.mock.rx = _pkt(x=500, y=200, facing=-1, weapon=1, hp=3, firing=1, sector=0, score=100)
    tx0 = len(g.link.mock.tx)
    for _ in range(3):
        g.step(1.0 / 60.0)

    # Host positioned the client's combat avatar from the SK packet (x in tenths).
    assert abs(g.remote_player.x - 500.0) < 1e-6, g.remote_player.x
    assert g.remote_player.facing == -1
    # Host encoded + transmitted a world snapshot (WS frame) to the client.
    assert b"WS" in bytes(g.link.mock.tx[tx0:]), "host must stream a WS world snapshot"


def test_coop_client_renders_snapshot():
    from coop import encode_world, decode_world

    g = new_game()
    g.is_2p = True
    g.link = LinkManager()
    g.link.mock = _ClientMockLink(connected=True)  # is_host() -> False
    g.link.enabled = True
    g.link._was_connected = True
    g.link.remote_seen = True
    g._link_announced = True
    g.state = STATE_PLAYING
    g._load_sector(0, reset_hp=True)

    world = {
        "sector": 0,
        "host_hp": 5, "host_max_hp": 5, "host_facing": 1,
        "host_weapon": 0, "host_x": 300, "host_y": 24,
        "client_hp": 3,
        "score": 999,
        "enemies": [
            {"kind": "drone", "x": 120, "y": 18, "hp": 20, "maxhp": 20},
            {"kind": "hopper", "x": 140, "y": 22, "hp": 15, "maxhp": 15},
        ],
        "bullets": [
            {"x": 80, "y": 30, "owner": 1},
            {"x": 90, "y": 31, "owner": 2},
        ],
        "pickups": [
            {"kind": "med", "x": 200, "y": 40},
        ],
        "fx": [
            {"x": 120, "y": 40, "w": 5, "h": 5, "r": 255, "g": 220, "b": 60, "opacity": 220},
            {"x": 130, "y": 42, "w": 3, "h": 3, "r": 70, "g": 240, "b": 255, "opacity": 255},
        ],
    }
    g.link.world = decode_world(encode_world(world))
    g._coop_client_frame(1.0 / 60.0)

    # Client rebuilt the host's enemies from the snapshot.
    assert g.enemies.alive_count() == 2, g.enemies.alive_count()
    kinds = {s.kind for s in g.enemies.slots if s.alive}
    assert kinds == {"drone", "hopper"}, kinds
    # Client adopted the host-authoritative HP / score.
    assert g.player.hp == 3, g.player.hp
    assert g.score == 999
    # Client rendered bullets from the snapshot (both bullet nodes visible).
    visible = [b for b in g.bullets.items if b.node.opacity > 0.0]
    assert len(visible) == 2, len(visible)
    # Client mirrored the host's combat FX (explosion sparks / dust) too.
    fx_visible = [p for p in g.fx.items if p.node.opacity > 0.0]
    assert len(fx_visible) == 2, len(fx_visible)
    assert fx_visible[0].node.color.r > 0.9  # gold spark (r~255/255)
    # Host avatar shown at the snapshot position.
    assert g.remote_sprite.opacity == 1.0
    # State stays in play (neither player dead).
    assert g.state == STATE_PLAYING


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    passed = 0
    for t in tests:
        try:
            t()
            print("PASS", t.__name__)
            passed += 1
        except AssertionError as e:
            print("FAIL", t.__name__, "->", e)
        except Exception as e:  # noqa: BLE001
            print("ERROR", t.__name__, "->", repr(e))
    print("\n{}/{} logic tests passed".format(passed, len(tests)))
    if passed != len(tests):
        sys.exit(1)


if __name__ == "__main__":
    main()
