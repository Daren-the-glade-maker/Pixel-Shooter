"""Skyline Arena: a compact Thumby Color 1v1 mode companion to Skyline Strike."""

import math
import time

import engine
import engine_audio
import engine_draw
import engine_io
import engine_save
from engine_draw import Color
from engine_math import Vector2
from engine_nodes import CameraNode, Rectangle2DNode, Sprite2DNode, Text2DNode
from engine_resources import TextureResource, WaveSoundResource

from arena_logic import (
    AdaptiveBot,
    ArenaLink,
    Fighter,
    MAX_HEALTH,
    OVERHEAT_AFTER,
    OVERHEAT_COOLDOWN,
    TRANSPARENT_KEY,
    WEAPONS,
    fire_projectile,
    reset_arena_save,
)

STATE_TITLE = 0
STATE_CONNECTING = 1
STATE_PLAYING = 2
STATE_PAUSED = 3
STATE_RESULT = 4

COL_BG = Color(0.035, 0.055, 0.14)
COL_SKY = Color(0.075, 0.11, 0.24)
COL_BUILDING = Color(0.09, 0.13, 0.25)
COL_BUILDING_ALT = Color(0.12, 0.17, 0.31)
COL_ROOF = Color(0.40, 0.70, 0.88)
COL_FLOOR = Color(0.12, 0.16, 0.25)
COL_HUD = Color(0.055, 0.075, 0.15)
COL_CYAN = Color(0.28, 0.96, 1.0)
COL_GOLD = Color(1.0, 0.82, 0.30)
COL_GREEN = Color(0.24, 0.94, 0.56)
COL_RED = Color(1.0, 0.32, 0.38)
COL_WHITE = Color(0.92, 0.96, 1.0)
COL_DIM = Color(0.48, 0.60, 0.75)
COL_HEAT = Color(1.0, 0.42, 0.20)


def set_pos(node, x, y):
    p = node.position
    p.x = x
    p.y = y


def set_scale_x(node, value):
    s = node.scale
    s.x = value


class SkylineArena:
    def __init__(self, headless_fast=False, link=None):
        self.headless_fast = headless_fast
        self.frame_count = 0
        self.running = True
        self.state = STATE_TITLE
        self.time_acc = 0.0
        self.title_cursor = 0
        self.menu_notice_timer = 0.0
        self.menu_notice = ""
        self.is_multiplayer = False
        self.winner = False
        self.opponent_name = "Reldnahc Kram"
        self.last_player_button = ""
        self.last_player_button_time = -100.0
        self.shot_sequence = 0
        self.last_remote_shots = 0
        self.projectiles = []
        self.player = Fighter(-41.0, 1)
        self.opponent = Fighter(41.0, -1)
        self.bot = None
        self.bot_action = "approach"
        self.last_bot_button = ""
        self._match_recorded = False
        self._link_announced = False
        self._pause_from = STATE_PLAYING

        if headless_fast:
            engine.disable_fps_limit()
        else:
            engine.fps_limit(60)
        engine_draw.set_background_color(COL_BG)
        engine_audio.set_volume(0.8)
        try:
            engine_save.set_location("skyline_arena.save")
            self.save = engine_save
        except Exception:
            self.save = engine_save
        self.link = link if link is not None else ArenaLink()

        # Reuse Skyline Strike's own pixel art locally: all required assets are
        # copied/generated into this package so it can be installed independently.
        self.tex = {
            "player": TextureResource("assets/player.bmp", True),
            "player_red": TextureResource("assets/player_red.bmp", True),
            "cyborg": TextureResource("assets/enemy_boss.bmp", True),
            "far": TextureResource("assets/bg_far.bmp", True),
            "mid": TextureResource("assets/bg_mid.bmp", True),
            "roof": TextureResource("assets/roof_steel.bmp", True),
            "antenna": TextureResource("assets/prop_antenna.bmp", True),
            "neon": TextureResource("assets/prop_neon.bmp", True),
        }
        self.gun_textures = [TextureResource(w["tex"], True) for w in self._weapon_assets()]
        self.sounds = {}
        for name in ("pistol", "smg", "shotgun", "plasma", "railgun", "jump", "hurt"):
            try:
                self.sounds[name] = WaveSoundResource("assets/sfx_{}.wav".format(name))
            except Exception:
                pass

        self.camera = CameraNode()
        self._build_scene()
        self._build_hud()
        self._build_menu()
        self._render_hud()

    @staticmethod
    def _weapon_assets():
        return (
            {"tex": "assets/gun_pistol.bmp"},
            {"tex": "assets/gun_smg.bmp"},
            {"tex": "assets/gun_shotgun.bmp"},
            {"tex": "assets/gun_plasma.bmp"},
            {"tex": "assets/gun_railgun.bmp"},
        )

    def _add(self, node):
        self.camera.add_child(node)
        return node

    def _build_scene(self):
        # Moonlit, many-storey city; an entirely unbroken rooftop keeps combat on one plane.
        self._add(Rectangle2DNode(position=Vector2(0, 0), width=128, height=128, color=COL_BG, layer=0))
        self._add(Sprite2DNode(position=Vector2(0, 0), texture=self.tex["far"], transparent_color=TRANSPARENT_KEY, opacity=0.72, layer=1))
        self._add(Sprite2DNode(position=Vector2(0, 15), texture=self.tex["mid"], transparent_color=TRANSPARENT_KEY, opacity=0.78, layer=2))
        # Continuous connected building silhouettes (no roof gaps or lethal pits).
        for i, x in enumerate((-57, -31, -5, 21, 47)):
            height = (35, 50, 41, 55, 38)[i]
            color = COL_BUILDING if i % 2 == 0 else COL_BUILDING_ALT
            self._add(Rectangle2DNode(position=Vector2(x, 30 - height / 2.0), width=29, height=height, color=color, layer=3))
            for wx in (-8, 0, 8):
                for wy in range(0, int(height - 8), 10):
                    if (i + wx + wy) % 3 != 0:
                        self._add(Rectangle2DNode(position=Vector2(x + wx, 30 - height / 2.0 + wy), width=3, height=4, color=COL_GOLD, opacity=0.48, layer=4))
        # Floor fascia is one uninterrupted roof surface across the screen.
        self._add(Rectangle2DNode(position=Vector2(0, 51), width=136, height=34, color=COL_FLOOR, layer=5))
        self._add(Rectangle2DNode(position=Vector2(0, 36.2), width=136, height=2, color=COL_ROOF, layer=6))
        self._add(Rectangle2DNode(position=Vector2(0, 41), width=136, height=1, color=COL_CYAN, opacity=0.34, layer=6))
        self._add(Sprite2DNode(position=Vector2(-48, 29), texture=self.tex["antenna"], transparent_color=TRANSPARENT_KEY, layer=7))
        self._add(Sprite2DNode(position=Vector2(46, 31), texture=self.tex["neon"], transparent_color=TRANSPARENT_KEY, layer=7))

        self.player_sprite = self._add(Sprite2DNode(
            position=Vector2(-41, 29), texture=self.tex["player"], transparent_color=TRANSPARENT_KEY,
            frame_count_x=6, playing=False, layer=9,
        ))
        self.opponent_sprite = self._add(Sprite2DNode(
            position=Vector2(41, 29), texture=self.tex["cyborg"], transparent_color=TRANSPARENT_KEY,
            frame_count_x=2, playing=False, layer=9,
        ))
        self.opponent_sprite.scale.x = 0.88
        self.opponent_sprite.scale.y = 0.88
        self.player_gun_sprite = self._add(Sprite2DNode(
            position=Vector2(-34, 30), texture=self.gun_textures[0], transparent_color=TRANSPARENT_KEY,
            playing=False, layer=10,
        ))
        self.opponent_gun_sprite = self._add(Sprite2DNode(
            position=Vector2(34, 30), texture=self.gun_textures[0], transparent_color=TRANSPARENT_KEY,
            playing=False, layer=10,
        ))

    def _build_hud(self):
        # Pinned top status strip.
        self._add(Rectangle2DNode(position=Vector2(0, -58), width=128, height=12, color=COL_HUD, layer=20))
        self.top_title = self._add(Text2DNode(position=Vector2(-18, -57), text="SKYLINE ARENA", color=COL_CYAN, letter_spacing=0.4, layer=21))
        self.weapon_text = self._add(Text2DNode(position=Vector2(44, -57), text="PSTL", color=COL_GOLD, letter_spacing=0.4, layer=21))
        self.heat_bg = self._add(Rectangle2DNode(position=Vector2(0, -47), width=74, height=4, color=COL_HUD, layer=21))
        self.heat_fg = self._add(Rectangle2DNode(position=Vector2(-37, -47), width=1, height=2, color=COL_GREEN, layer=22))
        self.heat_label = self._add(Text2DNode(position=Vector2(51, -47), text="HEAT", color=COL_DIM, letter_spacing=0.2, layer=22))

        # Local health floating above the player's head.
        self.local_hp_bg = self._add(Rectangle2DNode(position=Vector2(-41, 17), width=20, height=4, color=COL_HUD, layer=18))
        self.local_hp_fg = self._add(Rectangle2DNode(position=Vector2(-41, 17), width=18, height=2, color=COL_GREEN, layer=19))
        self.remote_hp_bg = self._add(Rectangle2DNode(position=Vector2(41, 13), width=25, height=4, color=COL_HUD, layer=18))
        self.remote_hp_fg = self._add(Rectangle2DNode(position=Vector2(41, 13), width=23, height=2, color=COL_CYAN, layer=19))

        # The rival's second, boss-style health display at the foot of the screen.
        self.enemy_name = self._add(Text2DNode(position=Vector2(0, 45), text="Reldnahc Kram", color=COL_GOLD, letter_spacing=0.5, layer=22))
        self.boss_hp_bg = self._add(Rectangle2DNode(position=Vector2(0, 54), width=104, height=8, color=COL_HUD, layer=21))
        self.boss_hp_fg = self._add(Rectangle2DNode(position=Vector2(-52, 54), width=100, height=4, color=COL_CYAN, layer=22))
        self.controls_text = self._add(Text2DNode(position=Vector2(0, -34), text="A JUMP  B FIRE", color=COL_DIM, letter_spacing=0.25, layer=22))
        self.match_notice = self._add(Text2DNode(position=Vector2(0, -35), text="", color=COL_GOLD, opacity=0.0, layer=24))

    def _build_menu(self):
        self.menu_shade = self._add(Rectangle2DNode(position=Vector2(0, -5), width=120, height=90, color=COL_HUD, opacity=0.90, layer=30))
        self.menu_title = self._add(Text2DNode(position=Vector2(0, -34), text="SKYLINE ARENA", color=COL_CYAN, letter_spacing=1.0, layer=31))
        self.menu_subtitle = self._add(Text2DNode(position=Vector2(0, -23), text="ROOFTOP DUEL", color=COL_GOLD, letter_spacing=1.0, layer=31))
        self.menu_rows = []
        labels = ("SINGLE PLAYER", "MULTIPLAYER", "FACTORY RESET")
        for i, label in enumerate(labels):
            node = self._add(Text2DNode(position=Vector2(0, -6 + i * 13), text=label, color=COL_WHITE, letter_spacing=0.7, layer=32))
            self.menu_rows.append(node)
        self.menu_detail = self._add(Text2DNode(position=Vector2(0, 35), text="A:SELECT UP/DN", color=COL_DIM, letter_spacing=0.35, layer=32))
        self._refresh_menu()
        self._set_menu_visible(True)

        # Shared modal layer for pause, connecting, and results.
        self.modal_bg = self._add(Rectangle2DNode(position=Vector2(0, -4), width=116, height=74, color=COL_HUD, opacity=0.0, layer=40))
        self.modal_title = self._add(Text2DNode(position=Vector2(0, -25), text="", color=COL_CYAN, opacity=0.0, layer=41))
        self.modal_line1 = self._add(Text2DNode(position=Vector2(0, -8), text="", color=COL_WHITE, opacity=0.0, layer=41))
        self.modal_line2 = self._add(Text2DNode(position=Vector2(0, 7), text="", color=COL_GOLD, opacity=0.0, layer=41))
        self.modal_prompt = self._add(Text2DNode(position=Vector2(0, 24), text="", color=COL_GREEN, opacity=0.0, layer=41))

    def _set_menu_visible(self, visible):
        opacity = 1.0 if visible else 0.0
        for node in [self.menu_shade, self.menu_title, self.menu_subtitle, self.menu_detail] + self.menu_rows:
            node.opacity = opacity

    def _refresh_menu(self):
        for i, node in enumerate(self.menu_rows):
            node.text = ("> " if i == self.title_cursor else "  ") + ("SINGLE PLAYER" if i == 0 else "MULTIPLAYER" if i == 1 else "FACTORY RESET")
            node.color = COL_GOLD if i == self.title_cursor else COL_WHITE
        self.menu_detail.text = "A:SELECT UP/DN"

    def _set_modal(self, title, line1="", line2="", prompt="", color=COL_CYAN):
        self.modal_title.text = title
        self.modal_title.color = color
        self.modal_line1.text = line1
        self.modal_line2.text = line2
        self.modal_prompt.text = prompt
        for node in (self.modal_bg, self.modal_title, self.modal_line1, self.modal_line2, self.modal_prompt):
            node.opacity = 1.0

    def _hide_modal(self):
        for node in (self.modal_bg, self.modal_title, self.modal_line1, self.modal_line2, self.modal_prompt):
            node.opacity = 0.0

    def _sound(self, key):
        snd = self.sounds.get(key)
        if snd is not None:
            try:
                engine_audio.play(snd, 0, False)
            except Exception:
                pass

    def _enter_title(self):
        self.state = STATE_TITLE
        self.title_cursor = 0
        self._set_menu_visible(True)
        self._hide_modal()
        self.match_notice.opacity = 0.0
        self._refresh_menu()

    def _choose_menu(self):
        if self.title_cursor == 0:
            self._start_single()
        elif self.title_cursor == 1:
            self._start_connecting()
        else:
            reset_arena_save(self.save)
            self.menu_notice = "BOT MEMORY RESET"
            self.menu_notice_timer = 2.0
            self.menu_detail.text = self.menu_notice
            self._refresh_menu()
            self.menu_detail.text = self.menu_notice

    def _start_single(self):
        self.is_multiplayer = False
        self.link.stop()
        self._new_match(-41.0, 41.0)
        self.bot = AdaptiveBot(self.save)
        self.opponent.weapon = min(len(WEAPONS) - 1, self.bot.skill // 2)
        self.opponent_name = "Reldnahc Kram"
        self.enemy_name.text = self.opponent_name
        self.player_sprite.texture = self.tex["player"]
        self.player_sprite.frame_count_x = 6
        self.opponent_sprite.texture = self.tex["cyborg"]
        self.opponent_sprite.frame_count_x = 2
        self.opponent_sprite.scale.x = 0.88
        self.opponent_sprite.scale.y = 0.88
        self._set_menu_visible(False)
        self._hide_modal()
        self._render_hud()
        self.state = STATE_PLAYING

    def _start_connecting(self):
        self.is_multiplayer = True
        self.link.start()
        host = self.link.is_host()
        self._new_match(-41.0 if host else 41.0, 41.0 if host else -41.0)
        self.opponent_name = "Player 2"
        self.enemy_name.text = "Player 2"
        self.player_sprite.texture = self.tex["player"] if host else self.tex["player_red"]
        self.player_sprite.frame_count_x = 6
        self.opponent_sprite.texture = self.tex["player_red"] if host else self.tex["player"]
        self.opponent_sprite.frame_count_x = 6
        self.opponent_sprite.scale.x = 1.0
        self.opponent_sprite.scale.y = 1.0
        self._set_menu_visible(False)
        self._set_modal("LINK ARENA", "FINDING PLAYER 2", "PAIR SECOND DEVICE", "MENU: CANCEL", COL_GOLD)
        self.state = STATE_CONNECTING

    def _new_match(self, player_x, opponent_x):
        self.player.reset(player_x, 1 if player_x < 0 else -1)
        self.opponent.reset(opponent_x, -1 if opponent_x > 0 else 1)
        self.projectiles = []
        self.shot_sequence = 0
        self.last_remote_shots = self.link.remote_shots
        self.last_player_button = ""
        self.last_player_button_time = -100.0
        self.bot_action = "approach"
        self._match_recorded = False
        self._link_announced = False
        self.bot = None
        self._render_hud()
        self.player_sprite.opacity = 1.0
        self.opponent_sprite.opacity = 1.0
        set_pos(self.player_sprite, self.player.x, self.player.y)
        set_pos(self.opponent_sprite, self.opponent.x, self.opponent.y)

    def _capture_player_input(self):
        for name in ("LEFT", "RIGHT", "UP", "DOWN", "A", "B", "LB", "RB"):
            btn = getattr(engine_io, name)
            if btn.is_just_pressed:
                self.last_player_button = name
                self.last_player_button_time = self.time_acc
        return {
            "button": self.last_player_button,
            "age": self.time_acc - self.last_player_button_time,
            "firing": engine_io.B.is_pressed,
            "left": engine_io.LEFT.is_pressed,
            "right": engine_io.RIGHT.is_pressed,
        }

    def _spawn_shot(self, source, target, owner):
        projectile = fire_projectile(source, target, owner)
        if projectile is not None:
            self.projectiles.append(projectile)
            self._sound(("pistol", "smg", "shotgun", "plasma", "railgun")[source.weapon])
        return projectile

    def _handle_local_fire(self, dt):
        firing = self.player.update_heat(dt, engine_io.B.is_pressed)
        if firing:
            shot = self._spawn_shot(self.player, self.opponent, "player")
            if shot is not None:
                self.shot_sequence = (self.shot_sequence + 1) & 255

    def _handle_bot(self, dt, context):
        self.bot_action = self.bot.update(dt, self.opponent, self.player, context)
        dx = self.player.x - self.opponent.x
        direction = 0
        jump = False
        hold = False
        if self.bot_action == "approach":
            direction = 1 if dx > 12 else -1 if dx < -12 else 0
            hold = abs(dx) < 53
        elif self.bot_action == "evade":
            direction = -1 if dx > 0 else 1
            jump = self.player.vy < 0.0 or (abs(dx) < 32 and self.player.shield <= 0.0)
            hold = self.bot.skill >= 2 and abs(dx) < 48
        elif self.bot_action == "jump":
            jump = abs(self.opponent.y - 29.0) < 1.0
            hold = abs(dx) < 54
        else:
            hold = abs(dx) < 60
            direction = 1 if dx > 32 else -1 if dx < -32 else 0
        self.opponent.move(dt, direction, jump)
        firing = self.opponent.update_heat(dt, hold)
        if firing:
            self._spawn_shot(self.opponent, self.player, "bot")

    def _receive_link_shots(self):
        if not self.link.remote_seen:
            return
        delta = (self.link.remote_shots - self.last_remote_shots) & 255
        if delta > 3:
            delta = 1
        if delta:
            proxy = Fighter(self.link.remote_x, self.link.remote_facing)
            proxy.y = self.link.remote_y
            proxy.weapon = self.link.remote_weapon
            for _ in range(delta):
                self._spawn_shot(proxy, self.player, "remote")
        self.last_remote_shots = self.link.remote_shots

    def _update_projectiles(self, dt):
        survivors = []
        for bullet in self.projectiles:
            if not bullet.active:
                continue
            bullet.update(dt)
            target = None
            if self.is_multiplayer:
                if bullet.owner == "remote":
                    target = self.player
            elif bullet.owner == "bot":
                target = self.player
            elif bullet.owner == "player":
                target = self.opponent
            if target is not None and bullet.active:
                dx = abs(bullet.x - target.x)
                dy = abs(bullet.y - (target.y + 1.0))
                if dx < 6.5 and dy < 8.0:
                    if target.damage(bullet.damage):
                        self._sound("hurt")
                    bullet.hide()
            if bullet.active:
                survivors.append(bullet)
        self.projectiles = survivors

    def _sync_multiplayer(self):
        buttons = 0
        if engine_io.LEFT.is_pressed:
            buttons |= 1
        if engine_io.RIGHT.is_pressed:
            buttons |= 2
        if engine_io.A.is_pressed or engine_io.UP.is_pressed:
            buttons |= 4
        if engine_io.B.is_pressed:
            buttons |= 8
        self.link.exchange(self.player.x, self.player.y, self.player.facing, self.player.hp,
                           self.player.weapon, self.shot_sequence, buttons)
        if self.link.remote_seen:
            self.opponent.x = max(-55.0, min(55.0, self.link.remote_x))
            self.opponent.y = self.link.remote_y
            self.opponent.facing = self.link.remote_facing
            self.opponent.hp = self.link.remote_hp
            self.opponent.weapon = self.link.remote_weapon
            self._receive_link_shots()

    def _finish_match(self, won):
        self.winner = bool(won)
        self.state = STATE_RESULT
        self._hide_modal()
        self.player_sprite.opacity = 0.60 if not won else 1.0
        self.opponent_sprite.opacity = 0.60 if won else 1.0
        if not self.is_multiplayer and self.bot is not None and not self._match_recorded:
            self.bot.learn_match(not won)
            self._match_recorded = True
        title = "YOU WON!" if won else "YOU LOST."
        self._set_modal(title, "{} HP  /  {} HP".format(max(0, self.player.hp), max(0, self.opponent.hp)),
                        "BOT LV {}".format(self.bot.skill + 1) if self.bot is not None else "PLAYER 2",
                        "A: CONTINUE    MENU: QUIT", COL_GREEN if won else COL_RED)

    def _render_actor(self, sprite, fighter, is_local, dt):
        set_pos(sprite, fighter.x, fighter.y)
        set_scale_x(sprite, 1.0 if fighter.facing >= 0 else -1.0)
        if is_local:
            sprite.frame_current_x = int(fighter.walk_phase) % 6 if abs(fighter.vx) > 4 else 0
        else:
            sprite.frame_current_x = 1 if abs(fighter.vx) > 8 else 0
        if fighter.shield > 0.0 and int(self.time_acc * 24) % 2:
            sprite.opacity = 0.55
        elif self.state not in (STATE_RESULT,):
            sprite.opacity = 1.0

    def _bar(self, bg, fg, fighter, x, y, full_width, foreground_width, color):
        ratio = max(0.0, min(1.0, fighter.hp / float(fighter.max_hp)))
        width = max(1.0, foreground_width * ratio)
        set_pos(bg, x, y)
        set_pos(fg, x - foreground_width / 2.0 + width / 2.0, y)
        bg.width = full_width
        fg.width = width
        fg.color = color if ratio > 0.30 else COL_RED

    def _render_hud(self):
        weapon = WEAPONS[self.player.weapon]
        self.weapon_text.text = weapon["tag"]
        self.weapon_text.color = weapon["color"]
        idx = self.player.weapon
        heat = min(1.0, self.player.heat[idx] / OVERHEAT_AFTER)
        width = max(1.0, 72.0 * heat)
        self.heat_fg.width = width
        set_pos(self.heat_fg, -37.0 + width / 2.0, -47.0)
        self.heat_fg.color = COL_HEAT if heat > 0.72 or self.player.lockouts[idx] > 0.0 else COL_GREEN
        if self.player.lockouts[idx] > 0.0:
            self.heat_label.text = "COOL {:d}".format(int(self.player.lockouts[idx] + 0.99))
            self.heat_label.color = COL_HEAT
        else:
            self.heat_label.text = "HEAT"
            self.heat_label.color = COL_DIM
        self._bar(self.local_hp_bg, self.local_hp_fg, self.player, self.player.x, self.player.y - 12, 20, 18, COL_GREEN)
        self._bar(self.remote_hp_bg, self.remote_hp_fg, self.opponent, self.opponent.x, self.opponent.y - 15, 25, 23, COL_CYAN)
        self._bar(self.boss_hp_bg, self.boss_hp_fg, self.opponent, 0, 54, 104, 100, COL_CYAN)
        self.enemy_name.text = self.opponent_name

    def _render(self, dt):
        self._render_actor(self.player_sprite, self.player, True, dt)
        if not self.is_multiplayer:
            set_pos(self.opponent_sprite, self.opponent.x, self.opponent.y)
            set_scale_x(self.opponent_sprite, 1.0 if self.opponent.facing >= 0 else -1.0)
            self.opponent_sprite.frame_current_x = 1 if self.bot_action in ("evade", "jump") else 0
        else:
            self._render_actor(self.opponent_sprite, self.opponent, False, dt)
        self.player_gun_sprite.texture = self.gun_textures[self.player.weapon]
        set_pos(self.player_gun_sprite, self.player.x + self.player.facing * 6.5, self.player.y + 1.0)
        set_scale_x(self.player_gun_sprite, 1.0 if self.player.facing >= 0 else -1.0)
        self.opponent_gun_sprite.texture = self.gun_textures[self.opponent.weapon]
        set_pos(self.opponent_gun_sprite, self.opponent.x + self.opponent.facing * 6.5, self.opponent.y + 1.0)
        set_scale_x(self.opponent_gun_sprite, 1.0 if self.opponent.facing >= 0 else -1.0)
        self._render_hud()
        self._set_menu_visible(self.state == STATE_TITLE)
        self.top_title.opacity = 1.0 if self.state in (STATE_PLAYING, STATE_PAUSED, STATE_RESULT) else 0.0
        for node in (self.weapon_text, self.heat_bg, self.heat_fg, self.heat_label,
                     self.local_hp_bg, self.local_hp_fg, self.remote_hp_bg, self.remote_hp_fg,
                     self.boss_hp_bg, self.boss_hp_fg, self.enemy_name, self.controls_text):
            node.opacity = 1.0 if self.state in (STATE_PLAYING, STATE_PAUSED, STATE_RESULT) else 0.0
        if self.is_multiplayer and self.state == STATE_PLAYING:
            self.controls_text.text = "P2 LINK - LIVE"
        else:
            self.controls_text.text = "A JUMP  B FIRE"

    def _step_title(self):
        if self.menu_notice_timer > 0.0:
            self.menu_notice_timer -= 1.0 / 60.0
            if self.menu_notice_timer <= 0.0:
                self._refresh_menu()
        if engine_io.UP.is_just_pressed:
            self.title_cursor = (self.title_cursor - 1) % 3
            self._refresh_menu()
        elif engine_io.DOWN.is_just_pressed:
            self.title_cursor = (self.title_cursor + 1) % 3
            self._refresh_menu()
        elif engine_io.A.is_just_pressed:
            self._choose_menu()

    def _step_connecting(self):
        self.link.exchange(self.player.x, self.player.y, self.player.facing, self.player.hp,
                           self.player.weapon, self.shot_sequence, 0)
        if self.link.remote_seen:
            self._hide_modal()
            self.opponent.x = self.link.remote_x
            self.opponent.y = self.link.remote_y
            self.opponent.hp = self.link.remote_hp
            self.opponent.weapon = self.link.remote_weapon
            self.last_remote_shots = self.link.remote_shots
            self.state = STATE_PLAYING
            self._link_announced = True
        elif engine_io.MENU.is_just_pressed:
            self.link.stop()
            self._hide_modal()
            self._enter_title()

    def _step_playing(self, dt):
        # MENU pauses only a local bot match; multiplayer remains live and unpausable.
        if engine_io.MENU.is_just_pressed and not self.is_multiplayer:
            self.state = STATE_PAUSED
            self._set_modal("PAUSED", "SINGLE-PLAYER MATCH", "", "A OR MENU: RESUME", COL_GOLD)
            return
        context = self._capture_player_input()
        if engine_io.RB.is_just_pressed:
            self.player.cycle_weapon(1)
        elif engine_io.LB.is_just_pressed:
            self.player.cycle_weapon(-1)

        direction = (-1 if engine_io.LEFT.is_pressed else 0) + (1 if engine_io.RIGHT.is_pressed else 0)
        jump = engine_io.A.is_just_pressed or engine_io.UP.is_just_pressed
        self.player.move(dt, direction, jump)
        if self.is_multiplayer:
            self._sync_multiplayer()
            if self.link.remote_seen and not self._link_announced:
                self._link_announced = True
                self._set_modal("LINK READY", "PLAYER 2 CONNECTED", "", "", COL_GREEN)
                self.modal_bg.opacity = 0.0
                self.modal_title.opacity = 0.0
                self.modal_line1.opacity = 0.0
                self.modal_line2.opacity = 0.0
                self.modal_prompt.opacity = 0.0
        elif self.bot is not None:
            self._handle_bot(dt, context)

        self._handle_local_fire(dt)
        self._update_projectiles(dt)
        if self.player.hp <= 0:
            self._finish_match(False)
        elif self.opponent.hp <= 0:
            self._finish_match(True)

    def step(self, dt):
        self.frame_count += 1
        dt = max(0.0, min(0.05, dt))
        self.time_acc += dt
        if self.state == STATE_TITLE:
            self._step_title()
        elif self.state == STATE_CONNECTING:
            self._step_connecting()
        elif self.state == STATE_PLAYING:
            self._step_playing(dt)
        elif self.state == STATE_PAUSED:
            if engine_io.MENU.is_just_pressed or engine_io.A.is_just_pressed:
                self._hide_modal()
                self.state = STATE_PLAYING
        elif self.state == STATE_RESULT:
            if engine_io.A.is_just_pressed:
                self.link.stop()
                self.is_multiplayer = False
                self._enter_title()
            elif engine_io.MENU.is_just_pressed:
                self.link.stop()
                self.running = False
        self._render(dt)

    def tick_once(self):
        while not engine.tick():
            pass
        dt = 1.0 / 60.0 if self.headless_fast else engine.dt()
        if dt <= 0.0:
            dt = 1.0 / 60.0
        self.step(dt)

    def run(self, max_frames=0):
        while self.running:
            if not engine.tick():
                continue
            dt = 1.0 / 60.0 if self.headless_fast else engine.dt()
            if dt <= 0.0:
                dt = 1.0 / 60.0
            self.step(dt)
            if max_frames and self.frame_count >= max_frames:
                break
