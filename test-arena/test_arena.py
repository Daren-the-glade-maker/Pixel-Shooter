"""Adapted pure-CPython regression tests for Skyline Arena's duel rules."""
import os
import sys
import struct

ROOT = os.path.dirname(os.path.dirname(__file__))
if not os.path.isfile(os.path.join(ROOT, "Skyline-Arena", "main.py")):
    print("SKIP: Skyline Arena is cleared while the game is being rebuilt.")
    raise SystemExit(0)
sys.path.insert(0, os.path.join(ROOT, "test-arena"))
sys.path.insert(0, os.path.join(ROOT, "Skyline-Arena"))
import engine_stubs
engine_stubs.install()

from arena_logic import (  # noqa: E402
    AdaptiveBot, ArenaLink, Fighter, MAX_HEALTH, OVERHEAT_AFTER,
    OVERHEAT_COOLDOWN, PACKET_FORMAT, PACKET_SIZE, WEAPONS,
    reset_arena_save,
)
from game import SkylineArena, STATE_CONNECTING, STATE_PLAYING, STATE_RESULT, STATE_TITLE  # noqa: E402


def fresh_game():
    engine_stubs.reset_save()
    engine_stubs.reset_buttons()
    return SkylineArena(headless_fast=True)


def test_fighters_have_three_times_sky_sentinel_health():
    player = Fighter(-40, 1)
    opponent = Fighter(40, -1)
    assert MAX_HEALTH == 180 * 3
    assert player.hp == opponent.hp == 540
    assert player.max_hp == opponent.max_hp == 540


def test_sustained_fire_locks_only_that_weapon_for_three_seconds():
    fighter = Fighter()
    dt = 1.0 / 60.0
    for _ in range(int(OVERHEAT_AFTER / dt) + 2):
        fighter.update_heat(dt, True)
    assert fighter.lockouts[0] == OVERHEAT_COOLDOWN
    assert fighter.must_release[0]
    fighter.move(1.5, 0)
    assert abs(fighter.lockouts[0] - 1.5) < 0.001
    fighter.cycle_weapon(1)
    assert fighter.lockouts[1] == 0.0
    fighter.move(1.5, 0)
    assert fighter.lockouts[0] == 0.0
    fighter.cycle_weapon(-1)
    # Holding through the lockout cannot auto-fire; release is required.
    assert fighter.update_heat(dt, True) is False
    fighter.update_heat(dt, False)
    assert fighter.update_heat(dt, True) is True


def test_heat_cools_when_trigger_is_released():
    fighter = Fighter()
    for _ in range(30):
        fighter.update_heat(1.0 / 60.0, True)
    before = fighter.heat[0]
    fighter.update_heat(0.5, False)
    assert fighter.heat[0] < before
    assert fighter.heat[0] <= 0.15


def test_player_input_edge_is_available_to_the_bot_policy():
    game = fresh_game()
    game._start_single()
    engine_stubs.reset_buttons()
    engine_stubs.press("B")
    game.step(1.0 / 60.0)
    assert game.last_player_button == "B"
    assert game.time_acc - game.last_player_button_time <= 0.02
    assert game.bot.action in AdaptiveBot.ACTIONS


def test_bot_adapts_and_persists_match_rewards():
    engine_stubs.reset_save()
    engine_stubs.engine_save.set_location("skyline_arena.save")
    bot = AdaptiveBot(engine_stubs.engine_save)
    bot.action_counts[3] = 12
    bot.learn_match(True)
    assert engine_stubs._save_store["matches"] == 1
    assert engine_stubs._save_store["q_shoot"] > 0
    next_bot = AdaptiveBot(engine_stubs.engine_save)
    assert next_bot.rounds == 1
    assert next_bot.reaction < 0.30


def test_factory_reset_clears_only_arena_progression_keys():
    engine_stubs.reset_save()
    engine_stubs._save_store.update({"matches": 8, "q_shoot": 850, "other_game_score": 99})
    reset_arena_save(engine_stubs.engine_save)
    assert engine_stubs._save_store["matches"] == 0
    assert engine_stubs._save_store["q_shoot"] == 0
    assert engine_stubs._save_store["other_game_score"] == 99
    assert engine_stubs._save_store["__loc__"] == "skyline_arena.save"


def test_multiplayer_packet_round_trip_contains_match_state():
    class MockLink:
        def __init__(self):
            self.rx = bytearray()
            self.tx = bytearray()
        def is_started(self): return True
        def start(self): pass
        def stop(self): pass
        def connected(self): return True
        def is_host(self): return True
        def send(self, data): self.tx.extend(data)
        def available(self): return len(self.rx)
        def read(self, count):
            data, self.rx = self.rx[:count], self.rx[count:]
            return data

    mock = MockLink()
    link = ArenaLink(mock)
    link.start()
    mock.rx.extend(struct.pack(PACKET_FORMAT, b"SA", 120, 290, -1, 415, 3, 9, 10))
    link.exchange(-40, 29, 1, 540, 1, 22, 8)
    assert PACKET_SIZE == 12
    assert link.remote_seen
    assert link.remote_x == 12.0 and link.remote_y == 29.0
    assert link.remote_facing == -1
    assert link.remote_hp == 415 and link.remote_weapon == 3
    assert link.remote_shots == 9 and link.remote_buttons == 10
    assert len(mock.tx) == PACKET_SIZE


def test_menu_single_player_start_and_factory_reset():
    game = fresh_game()
    engine_stubs._save_store["matches"] = 8
    engine_stubs._save_store["q_shoot"] = 700
    assert game.state == STATE_TITLE
    engine_stubs.press("DOWN")
    game.step(1.0 / 60.0)
    engine_stubs.reset_buttons()
    engine_stubs.press("DOWN")
    game.step(1.0 / 60.0)
    engine_stubs.reset_buttons()
    engine_stubs.press("A")
    game.step(1.0 / 60.0)
    assert engine_stubs._save_store["matches"] == 0
    assert engine_stubs._save_store["q_shoot"] == 0
    assert game.state == STATE_TITLE
    game.title_cursor = 0
    game._choose_menu()
    assert game.state == STATE_PLAYING
    assert game.opponent_name == "Reldnahc Kram"
    assert game.enemy_name.text == "Reldnahc Kram"


def test_multiplayer_wait_state_and_menu_cannot_pause_a_live_match():
    game = fresh_game()
    game._start_connecting()
    assert game.state == STATE_CONNECTING
    assert game.enemy_name.text == "Player 2"
    game.is_multiplayer = True
    game.state = STATE_PLAYING
    engine_stubs.press("MENU")
    game.step(1.0 / 60.0)
    assert game.state == STATE_PLAYING


def test_result_screen_and_continue_menu_quit_options():
    game = fresh_game()
    game._start_single()
    game._finish_match(True)
    assert game.state == STATE_RESULT and game.winner
    assert game.modal_title.text == "YOU WON!"
    engine_stubs.reset_buttons()
    engine_stubs.press("A")
    game.step(1.0 / 60.0)
    assert game.state == STATE_TITLE
    game._finish_match(False)
    assert game.modal_title.text == "YOU LOST."
    engine_stubs.reset_buttons()
    engine_stubs.press("MENU")
    game.step(1.0 / 60.0)
    assert not game.running


def test_game_package_and_copied_assets_exist():
    game_dir = os.path.join(ROOT, "Skyline-Arena")
    assert "name = Skyline Arena" in open(os.path.join(game_dir, "manifest.ini")).read()
    for filename in ("player.bmp", "player_red.bmp", "enemy_boss.bmp", "roof_steel.bmp", "gun_pistol.bmp"):
        assert os.path.getsize(os.path.join(game_dir, "assets", filename)) > 100
    # The flat rooftop is present as a single full-width stage component.
    game = fresh_game()
    floor_nodes = [n for n in game.camera.children if getattr(n, "width", 0) >= 128 and getattr(n, "height", 0) == 34]
    assert floor_nodes


def main():
    tests = [fn for name, fn in sorted(globals().items()) if name.startswith("test_") and callable(fn)]
    for test in tests:
        test()
        print("PASS", test.__name__)
    print("\n{} Skyline Arena tests passed".format(len(tests)))


if __name__ == "__main__":
    main()
