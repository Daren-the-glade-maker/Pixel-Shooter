import math
import random

import engine_io
from engine_draw import Color
from engine_math import Vector2
from engine_nodes import Rectangle2DNode, Sprite2DNode
from weapons import WEAPONS

TRANSPARENT_KEY = Color(1.0, 0.0, 1.0)

# Strictly bloodless mechanical / energy FX colors
COL_SPARK_CYAN = Color(0.28, 0.96, 1.0)
COL_SPARK_GOLD = Color(1.0, 0.86, 0.24)
COL_SPARK_WHITE = Color(1.0, 1.0, 1.0)
COL_SPARK_STEEL = Color(0.68, 0.74, 0.86)
COL_SPARK_PURPLE = Color(0.86, 0.42, 1.0)
COL_DUST = Color(0.76, 0.84, 0.94)

COL_HP_BG = Color(0.08, 0.09, 0.16)
COL_HP_HIGH = Color(0.24, 0.94, 0.56)
COL_HP_MID = Color(1.0, 0.84, 0.22)
COL_HP_LOW = Color(1.0, 0.54, 0.16)

COL_ENEMY_BOLT = Color(1.0, 0.64, 0.18)
COL_ENEMY_DRONE_BOLT = Color(0.32, 0.92, 1.0)
COL_BOSS_BOLT = Color(0.95, 0.48, 1.0)


def set_pos(node, x, y):
    p = node.position
    p.x = x
    p.y = y


def set_scale_x(node, sx):
    s = node.scale
    s.x = sx


class FxParticle:
    def __init__(self, layer=14):
        self.active = False
        self.x = -999.0
        self.y = -999.0
        self.vx = 0.0
        self.vy = 0.0
        self.gravity = 0.0
        self.life = 0.0
        self.max_life = 0.2
        self.node = Rectangle2DNode(
            position=Vector2(-999.0, -999.0),
            width=2,
            height=2,
            color=COL_SPARK_CYAN,
            opacity=0.0,
            layer=layer,
        )

    def spawn(self, x, y, vx, vy, size, color, life, gravity=0.0):
        self.active = True
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.gravity = gravity
        self.life = life
        self.max_life = life
        self.node.width = size
        self.node.height = size
        self.node.color = color
        set_pos(self.node, x, y)
        self.node.opacity = 1.0

    def hide(self):
        self.active = False
        self.node.opacity = 0.0
        set_pos(self.node, -999.0, -999.0)


class FxPool:
    """Pooled mechanical sparks, electric flashes, metallic bolts & landing dust (zero blood)."""

    def __init__(self, count=18):
        self.items = [FxParticle(14) for _ in range(count)]
        self.cursor = 0

    def _next(self):
        p = self.items[self.cursor]
        self.cursor = (self.cursor + 1) % len(self.items)
        return p

    def clear(self):
        for p in self.items:
            p.hide()

    def render_remote(self, fx):
        """Client-only: mirror the host's FX particles through the pooled nodes.

        The client runs no FX simulation; it positions/colors/sizes each pooled
        node from the host's per-frame snapshot. Particles are captured at their
        current render-state, so a fresh snapshot each frame keeps them animated.
        """
        n = len(self.items)
        m = len(fx) if fx else 0
        for i in range(n):
            p = self.items[i]
            if i < m:
                spec = fx[i]
                p.active = True
                p.x = float(spec["x"])
                p.y = float(spec["y"])
                p.node.width = max(1, int(spec.get("w", 2)))
                p.node.height = max(1, int(spec.get("h", 2)))
                p.node.color = Color(spec["r"] / 255.0, spec["g"] / 255.0, spec["b"] / 255.0)
                set_pos(p.node, p.x, p.y)
                p.node.opacity = max(0.0, min(1.0, spec.get("opacity", 255) / 255.0))
            else:
                p.active = False
                p.node.opacity = 0.0
                set_pos(p.node, -999.0, -999.0)

    def spawn_sparks(self, x, y, count=4, col_a=COL_SPARK_CYAN, col_b=COL_SPARK_GOLD):
        for i in range(count):
            ang = random.uniform(0.0, 6.283)
            spd = random.uniform(28.0, 88.0)
            col = col_a if (i % 2 == 0) else col_b
            sz = 2 if (i % 3 != 0) else 3
            self._next().spawn(
                x, y, math.cos(ang) * spd, math.sin(ang) * spd - 14.0,
                sz, col, random.uniform(0.14, 0.28), gravity=160.0
            )

    def spawn_explosion(self, x, y, big=False):
        # Bright energy core flash
        self._next().spawn(x, y, 0.0, 0.0, 12 if big else 8, COL_SPARK_WHITE, 0.09, 0.0)
        self._next().spawn(x, y, 0.0, -4.0, 10 if big else 6, COL_SPARK_GOLD, 0.16, 0.0)
        # Mechanical scrap bolts & electric cyan sparks (100% bloodless!)
        n = 10 if big else 6
        cols = (COL_SPARK_CYAN, COL_SPARK_GOLD, COL_SPARK_STEEL, COL_SPARK_WHITE)
        for i in range(n):
            ang = (6.283 * i) / n + random.uniform(-0.25, 0.25)
            spd = random.uniform(35.0, 110.0 if big else 82.0)
            self._next().spawn(
                x, y, math.cos(ang) * spd, math.sin(ang) * spd - 26.0,
                3 if (i % 2 == 0) else 2, cols[i % 4],
                random.uniform(0.22, 0.44), gravity=220.0
            )

    def spawn_dust(self, x, y):
        for dx in (-3.0, 3.0):
            self._next().spawn(
                x + dx, y, dx * 7.0, random.uniform(-16.0, -6.0),
                2, COL_DUST, 0.16, gravity=40.0
            )

    def update(self, dt):
        for p in self.items:
            if not p.active:
                continue
            p.life -= dt
            if p.life <= 0.0:
                p.hide()
                continue
            p.vy += p.gravity * dt
            p.x += p.vx * dt
            p.y += p.vy * dt
            set_pos(p.node, p.x, p.y)
            ratio = p.life / p.max_life
            p.node.opacity = 1.0 if ratio > 0.35 else ratio / 0.35


class Bullet:
    def __init__(self, layer=12):
        self.active = False
        self.from_player = True
        self.x = -999.0
        self.y = -999.0
        self.vx = 0.0
        self.vy = 0.0
        self.w = 4.0
        self.h = 2.0
        self.damage = 10
        self.life = 0.0
        self.off_camera_time = 0.0
        self.pierce = False
        self.hit_mask = 0
        self.spark_col = COL_SPARK_CYAN
        self.owner = 0  # 0 host player, 1 client player, 2 enemy (co-op wire owner)
        self.node = Rectangle2DNode(
            position=Vector2(-999.0, -999.0),
            width=4,
            height=2,
            color=COL_SPARK_GOLD,
            opacity=0.0,
            layer=layer,
        )

    def spawn(self, x, y, vx, vy, w, h, color, damage, life, from_player=True, pierce=False, spark_col=COL_SPARK_CYAN, owner=None):
        self.active = True
        self.from_player = from_player
        # Derive ownership from the from_player flag unless explicitly given (the
        # host tags client-player bullets as owner 1 so the snapshot can color them).
        self.owner = 0 if owner is None else int(owner)
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.w = float(w)
        self.h = float(h)
        self.damage = damage
        self.life = life
        self.off_camera_time = 0.0
        self.pierce = pierce
        self.hit_mask = 0
        self.spark_col = spark_col
        self.node.width = w
        self.node.height = h
        self.node.color = color
        set_pos(self.node, x, y)
        self.node.opacity = 1.0

    def hide(self):
        self.active = False
        self.node.opacity = 0.0
        set_pos(self.node, -999.0, -999.0)


class BulletPool:
    def __init__(self, count=18):
        self.items = [Bullet(12) for _ in range(count)]
        self.cursor = 0

    def clear(self):
        for b in self.items:
            b.hide()

    def spawn(self, x, y, vx, vy, w, h, color, damage, life, from_player=True, pierce=False, spark_col=COL_SPARK_CYAN, owner=None):
        for b in self.items:
            if not b.active:
                b.spawn(x, y, vx, vy, w, h, color, damage, life, from_player, pierce, spark_col, owner)
                return b
        # Explicit saturation policy: only ever replace the oldest *same-ownership*
        # projectile. Never steal a slot owned by the other side, and if there is no
        # free same-ownership slot, drop the new shot (return None) rather than
        # clobbering an active enemy/player projectile mid-flight.
        victim = None
        for b in self.items:
            if b.from_player == from_player and b.active:
                if victim is None or b.life < victim.life:
                    victim = b
        if victim is None:
            return None
        victim.spawn(x, y, vx, vy, w, h, color, damage, life, from_player, pierce, spark_col, owner)
        return victim

    def update(self, dt, buildings, fx, view_left=None, view_right=None,
               view_top=None, view_bottom=None):
        for b in self.items:
            if not b.active:
                continue
            b.life -= dt
            if b.life <= 0.0:
                b.hide()
                continue
            b.x += b.vx * dt
            b.y += b.vy * dt
            set_pos(b.node, b.x, b.y)
            # Check collision with solid building facades
            hit_wall = False
            for bx, bw, roof_y, _ in buildings:
                if bx <= b.x <= bx + bw and b.y >= roof_y + 1:
                    hit_wall = True
                    break
            if hit_wall:
                fx.spawn_sparks(b.x, b.y, 3, b.spark_col, COL_SPARK_WHITE)
                b.hide()
                continue
            # Off-camera retirement: a bullet that stays outside the visible
            # viewport for 0.1s is despawned so projectiles cannot accumulate
            # forever off-screen. The timer resets the instant the bullet is back
            # in view, so a round that briefly clips the edge is not killed.
            if view_left is not None:
                off = (b.x < view_left or b.x > view_right
                       or b.y < view_top or b.y > view_bottom)
                if off:
                    b.off_camera_time += dt
                    if b.off_camera_time >= 0.1:
                        b.hide()
                else:
                    b.off_camera_time = 0.0

    def render_remote(self, bullets):
        """Client-only: mirror the host's bullet snapshot through the pooled nodes.

        The client runs no bullet simulation; it positions/colors each pooled node
        from the authoritative snapshot. Owner ids: 0 = host player, 1 = client
        player, 2 = enemy -- used only to pick the render color here.
        """
        n = len(self.items)
        m = len(bullets) if bullets else 0
        for i in range(n):
            b = self.items[i]
            if i < m:
                spec = bullets[i]
                b.active = True
                b.x = float(spec["x"])
                b.y = float(spec["y"])
                b.w = 4.0
                b.h = 3.0
                b.node.width = 4
                b.node.height = 3
                owner = spec.get("owner", 0)
                if owner == 1:
                    b.node.color = COL_SPARK_GOLD
                elif owner == 2:
                    b.node.color = COL_ENEMY_BOLT
                else:
                    b.node.color = COL_SPARK_CYAN
                set_pos(b.node, b.x, b.y)
                b.node.opacity = 1.0
            else:
                b.active = False
                b.node.opacity = 0.0
                set_pos(b.node, -999.0, -999.0)


class Player:
    RUN_SPEED = 78.0
    GRAVITY = 420.0
    JUMP_VEL = -168.0
    HALF_W = 4.5
    HALF_H = 7.5

    def __init__(self, player_tex, gun_textures, weapons):
        self.weapons = weapons
        self.gun_textures = gun_textures
        self.weapon_idx = 0

        self.x = 0.0
        self.y = 16.0
        self.vx = 0.0
        self.vy = 0.0
        self.facing = 1
        self.on_ground = False
        self.coyote_timer = 0.0
        self.jump_buffer = 0.0

        self.max_hp = 5
        self.hp = 5
        self.invuln_timer = 0.0
        # Per-weapon cooldown timers. Switching weapons never resets or shortens
        # another weapon's cooldown (which previously let players alternate fire to
        # bypass slow weapons like the railgun). See the `fire_timer` property.
        self.cooldowns = [0.0] * len(self.weapons)
        self.fire_timer = 0.0
        self.overcharge_timer = 0.0
        self.recoil_offset = 0.0
        self.muzzle_timer = 0.0
        self.anim_timer = 0.0
        self.safe_x = 0.0
        self.safe_y = 16.0
        self._rumbling = False

        self.sprite = Sprite2DNode(
            position=Vector2(self.x, self.y),
            texture=player_tex,
            transparent_color=TRANSPARENT_KEY,
            frame_count_x=6,
            frame_count_y=1,
            playing=False,
            layer=10,
        )
        self.gun_sprite = Sprite2DNode(
            position=Vector2(self.x + 6, self.y + 1),
            texture=gun_textures[0],
            transparent_color=TRANSPARENT_KEY,
            playing=False,
            layer=11,
        )
        self.muzzle_node = Rectangle2DNode(
            position=Vector2(-999.0, -999.0),
            width=4,
            height=4,
            color=COL_SPARK_CYAN,
            opacity=0.0,
            layer=13,
        )

    def reset(self, spawn_x, spawn_y, keep_hp=False):
        self.x = spawn_x
        self.y = spawn_y
        self.safe_x = spawn_x
        self.safe_y = spawn_y
        self.vx = 0.0
        self.vy = 0.0
        self.facing = 1
        self.on_ground = False
        self.coyote_timer = 0.0
        self.jump_buffer = 0.0
        if not keep_hp:
            self.hp = self.max_hp
        self.invuln_timer = 0.5
        self.cooldowns = [0.0] * len(self.weapons)
        self.overcharge_timer = 0.0
        self.recoil_offset = 0.0
        self.muzzle_timer = 0.0
        # Hide the muzzle flash: reset() is also called on sector transitions and
        # restarts, and the normal expiry branch only runs while muzzle_timer > 0,
        # so leaving the node visible here would leave a stale flash on screen.
        self.muzzle_node.opacity = 0.0
        set_pos(self.muzzle_node, -999.0, 999.0)
        self.sync_visuals(visible=True)

    def equip(self, idx):
        self.weapon_idx = idx % len(self.weapons)
        self.gun_sprite.texture = self.gun_textures[self.weapon_idx]
        self.recoil_offset = 2.0
        # NOTE: switching weapons does NOT reset or shorten any weapon's cooldown.
        # Each weapon tracks its own timer (see the `fire_timer` property), so swapping
        # away from a slow weapon (e.g. the railgun) and back can never bypass its
        # cooldown by alternating fire.
        self.sync_visuals(visible=True)
        return self.weapons[self.weapon_idx]

    @property
    def fire_timer(self):
        return self.cooldowns[self.weapon_idx]

    @fire_timer.setter
    def fire_timer(self, value):
        self.cooldowns[self.weapon_idx] = value

    def current_weapon(self):
        return self.weapons[self.weapon_idx]

    def take_damage(self, amount, fx, play_sfx):
        if self.invuln_timer > 0.0 or self.hp <= 0:
            return False
        self.hp = max(0, self.hp - amount)
        self.invuln_timer = 1.15
        # Bloodless blue/gold shield shatter sparks
        fx.spawn_sparks(self.x, self.y, 6, COL_SPARK_CYAN, COL_SPARK_GOLD)
        play_sfx("hurt", 2)
        try:
            engine_io.rumble(0.35)
            self._rumbling = True
        except Exception:
            pass
        return True

    def stop_rumble(self):
        if self._rumbling:
            self._rumbling = False
            try:
                engine_io.rumble(0.0)
            except Exception:
                pass

    def try_fire(self, bullets, fx, play_sfx, rate_mult=1.0, dmg_bonus=0, bh_bonus=0):
        if self.fire_timer > 0.0:
            return 0.0
        w = self.current_weapon()
        cd = w["cooldown"] * rate_mult * (0.65 if self.overcharge_timer > 0.0 else 1.0)
        self.fire_timer = cd
        self.recoil_offset = w["recoil"]
        self.muzzle_timer = 0.055

        gun_x = self.x + self.facing * (6.0 - self.recoil_offset)
        gun_y = self.y + 1.0
        mx = gun_x + self.facing * w["muzzle_x"]
        my = gun_y + w["muzzle_y"]

        self.muzzle_node.color = w["muzzle_color"]
        self.muzzle_node.width = 5 if w["pellets"] > 1 or w["pierce"] else 4
        self.muzzle_node.height = 5 if w["pellets"] > 1 else 3
        set_pos(self.muzzle_node, mx, my)
        self.muzzle_node.opacity = 1.0

        pellets = w["pellets"]
        spread = w["spread"]
        for i in range(pellets):
            if pellets > 1:
                frac = (i / float(pellets - 1)) - 0.5
                vy = frac * spread * 2.0 + random.uniform(-6.0, 6.0)
            elif spread > 0.0:
                vy = random.uniform(-spread, spread)
            else:
                vy = 0.0
            vx = self.facing * w["speed"]
            bullets.spawn(
                mx, my, vx, vy,
                w["bw"], w["bh"] + bh_bonus,
                w["bullet_color"],
                w["damage"] + dmg_bonus,
                w["life"],
                True,
                w["pierce"],
                w["accent"],
            )

        play_sfx(w["id"], 0)
        return w["shake"]

    def update(self, dt, buildings, ac_platforms, fx, play_sfx, min_x=-26.0, max_x=900.0):
        # Timers
        if self.invuln_timer > 0.0:
            self.invuln_timer = max(0.0, self.invuln_timer - dt)
            if self._rumbling and self.invuln_timer < 0.95:
                self._rumbling = False
                try:
                    engine_io.rumble(0.0)
                except Exception:
                    pass
        if self.fire_timer > 0.0:
            self.fire_timer = max(0.0, self.fire_timer - dt)
        if self.overcharge_timer > 0.0:
            self.overcharge_timer = max(0.0, self.overcharge_timer - dt)
        if self.recoil_offset > 0.0:
            self.recoil_offset = max(0.0, self.recoil_offset - 18.0 * dt)
        if self.muzzle_timer > 0.0:
            self.muzzle_timer -= dt
            if self.muzzle_timer <= 0.0:
                self.muzzle_node.opacity = 0.0

        # Horizontal input
        move = 0
        if engine_io.LEFT.is_pressed:
            move -= 1
        if engine_io.RIGHT.is_pressed:
            move += 1
        if move != 0:
            self.facing = move
            target_vx = move * self.RUN_SPEED
            accel = 640.0 if self.on_ground else 420.0
            if self.vx < target_vx:
                self.vx = min(target_vx, self.vx + accel * dt)
            else:
                self.vx = max(target_vx, self.vx - accel * dt)
        else:
            friction = 620.0 if self.on_ground else 220.0
            if self.vx > 0.0:
                self.vx = max(0.0, self.vx - friction * dt)
            elif self.vx < 0.0:
                self.vx = min(0.0, self.vx + friction * dt)

        # Jump buffering + coyote time
        if engine_io.A.is_just_pressed or engine_io.UP.is_just_pressed:
            self.jump_buffer = 0.11
        elif self.jump_buffer > 0.0:
            self.jump_buffer = max(0.0, self.jump_buffer - dt)

        if self.on_ground:
            self.coyote_timer = 0.10
        elif self.coyote_timer > 0.0:
            self.coyote_timer = max(0.0, self.coyote_timer - dt)

        if self.jump_buffer > 0.0 and self.coyote_timer > 0.0:
            self.vy = self.JUMP_VEL
            self.on_ground = False
            self.coyote_timer = 0.0
            self.jump_buffer = 0.0
            fx.spawn_dust(self.x, self.y + self.HALF_H)
            play_sfx("jump", 1)

        # Variable jump height on early button release
        if self.vy < -60.0 and not (engine_io.A.is_pressed or engine_io.UP.is_pressed):
            self.vy *= 0.84

        # Apply horizontal movement + building side-wall resolution
        prev_bottom = self.y + self.HALF_H
        self.x += self.vx * dt
        if self.x < min_x:
            self.x = min_x
            self.vx = 0.0
        elif self.x > max_x:
            self.x = max_x
            self.vx = 0.0

        for bx, bw, roof_y, _ in buildings:
            if prev_bottom > roof_y + 4.0:
                if self.x + self.HALF_W > bx and self.x - self.HALF_W < bx + bw:
                    if self.vx > 0.0:
                        self.x = bx - self.HALF_W
                        self.vx = 0.0
                    elif self.vx < 0.0:
                        self.x = bx + bw + self.HALF_W
                        self.vx = 0.0

        # Apply gravity + vertical landing
        was_ground = self.on_ground
        self.on_ground = False
        self.vy = min(240.0, self.vy + self.GRAVITY * dt)
        self.y += self.vy * dt
        new_bottom = self.y + self.HALF_H

        if self.vy >= 0.0:
            for bx, bw, roof_y, _ in buildings:
                if self.x + self.HALF_W > bx + 1.0 and self.x - self.HALF_W < bx + bw - 1.0:
                    if prev_bottom <= roof_y + 5.0 and new_bottom >= roof_y:
                        self.y = roof_y - self.HALF_H
                        self.vy = 0.0
                        self.on_ground = True
                        self.safe_x = max(bx + 12.0, min(bx + bw - 12.0, self.x))
                        self.safe_y = roof_y - self.HALF_H - 2.0
                        break
            if not self.on_ground and not engine_io.DOWN.is_pressed:
                for ax, ay in ac_platforms:
                    top_y = ay - 10.0
                    if self.x + self.HALF_W > ax - 7.5 and self.x - self.HALF_W < ax + 7.5:
                        if prev_bottom <= top_y + 4.0 and new_bottom >= top_y:
                            self.y = top_y - self.HALF_H
                            self.vy = 0.0
                            self.on_ground = True
                            break

        if self.on_ground and not was_ground:
            fx.spawn_dust(self.x, self.y + self.HALF_H)

        # Falling into city chasm -> recover on last rooftop (-1 HP)
        fell = False
        if self.y > 92.0:
            fell = True
            # The chasm penalty is unconditional and must not be swallowed by combat
            # invulnerability (take_damage() early-returns while invuln_timer > 0),
            # otherwise a fall immediately after being hit costs no shield.
            if self.hp > 0:
                self.hp = self.hp - 1
            if self.hp > 0:
                self.x = self.safe_x
                self.y = self.safe_y
                self.vx = 0.0
                self.vy = 0.0
                fx.spawn_sparks(self.x, self.y, 6, COL_SPARK_CYAN, COL_SPARK_WHITE)

        # Animation frame selection
        if not self.on_ground:
            self.sprite.frame_current_x = 4 if self.vy < 0.0 else 5
        elif abs(self.vx) > 8.0:
            self.anim_timer += dt * 11.0
            run_seq = (1, 2, 3, 2)
            self.sprite.frame_current_x = run_seq[int(self.anim_timer) & 3]
        else:
            self.sprite.frame_current_x = 0

        self.sync_visuals(visible=True)
        return fell

    def sync_visuals(self, visible=True):
        if not visible:
            self.sprite.opacity = 0.0
            self.gun_sprite.opacity = 0.0
            self.muzzle_node.opacity = 0.0
            return
        blink_off = (self.invuln_timer > 0.0) and (int(self.invuln_timer * 18) & 1)
        op = 0.35 if blink_off else 1.0
        set_pos(self.sprite, self.x, self.y)
        set_scale_x(self.sprite, float(self.facing))
        self.sprite.opacity = op

        gx = self.x + self.facing * (6.0 - self.recoil_offset)
        gy = self.y + 1.0
        set_pos(self.gun_sprite, gx, gy)
        set_scale_x(self.gun_sprite, float(self.facing))
        self.gun_sprite.opacity = op


# ---------------------------------------------------------------------------
# Theme -> enemy set. Each environment/world field its own robotic roster
# (different sprites AND different attacks), while the city keeps the classic
# four foes the game shipped with:
#   CITY   : scout / drone / turret / hopper
#   FOREST : bark  / spore  / thorn  / vine      (tree & nature themed)
#   ICE    : frost / flurry / icicle / snowhop   (snow & cryo themed)
#   LAVA   : cinder/ ember  / vent  / maghop     (volcano & magma themed)
# Each set maps onto the same four combat archetypes (walker / flyer /
# turret / hopper) so level layouts stay balanced, but every kind has its own
# stats, bullet patterns and colors.
# ---------------------------------------------------------------------------
WALKER_KINDS = ("scout", "bark", "frost", "cinder")
FLYER_KINDS = ("drone", "spore", "flurry", "ember")
TURRET_KINDS = ("turret", "thorn", "icicle", "vent")
HOPPER_KINDS = ("hopper", "vine", "snowhop", "maghop")

# All boss kinds. Every boss is an enlarged, cyborg-ified normal enemy:
#   boss       (city S3)    Sky Sentinel  - classic hover mech
#   boss_tank  (city S4)    Siege Titan   - giant purple Auto-Turret on treads
#   boss_grove (forest S6)  Grove Warden  - elder bark-walker mech
#   boss_magma (volcano S8) Obsidian Maw  - giant cinder walker w/ pistons
#   boss_frost (ice S10)    Cryo Titan    - glacier flurry mech
BOSS_KINDS = ("boss", "boss_tank", "boss_grove", "boss_magma", "boss_frost")
# Bosses that fight grounded: they spawn standing on the rooftop instead of
# hovering above it (used by level & endless spawn placement).
GROUND_BOSS_KINDS = ("boss_tank", "boss_magma")
# Sine-sweep bosses share the classic Sky-Sentinel swoop + charged aimed fan;
# per-boss params (speed/spread/color/cadence) give each its own attack feel.
# boss_tank uses yamp=0, so it slides along the rooftop like a siege engine.
SINE_BOSS_KINDS = ("boss", "boss_tank", "boss_grove", "boss_frost")

# Strictly bloodless projectile colors per theme
COL_ENEMY_THORN = Color(0.35, 0.95, 0.38)    # seed/thorn green
COL_ENEMY_ICE = Color(0.62, 0.93, 1.0)       # frost pale-cyan
COL_ENEMY_MAGMA = Color(1.0, 0.45, 0.12)     # magma orange

# Attack params:
#   walkers/flyers : n aimed/horizontal bolts, vspread/spread in rads or px,
#                    interval = seconds between volleys
#   turrets        : charge wind-up then a volley at fixed vy offsets
#   hoppers        : pellet(s) fired the instant the hop begins
#   hover bosses   : sine swoop + charge -> aimed fan (chg/int per phase)
ENEMY_STATS = {
    # ---------------------------------------------------------- CITY (classic)
    "scout": {
        "hp": 30, "w": 12, "h": 13, "points": 100, "bar_w": 14,
        "n": 1, "vspread": 0.0, "speed": 92, "bw": 4, "bh": 3,
        "interval": 1.45, "color": COL_ENEMY_BOLT, "spark": COL_SPARK_GOLD,
    },
    "drone": {
        "hp": 24, "w": 12, "h": 11, "points": 120, "bar_w": 14,
        "n": 1, "spread": 0.0, "speed": 86, "bw": 4, "bh": 4,
        "interval": 1.85, "color": COL_ENEMY_DRONE_BOLT, "spark": COL_SPARK_CYAN,
    },
    "turret": {
        "hp": 55, "w": 14, "h": 13, "points": 160, "bar_w": 16,
        "charge": 0.50, "interval": 1.75, "offsets": (0.0, -14.0),
        "speed": 108, "bw": 5, "bh": 3,
        "color": COL_ENEMY_BOLT, "spark": COL_SPARK_GOLD,
    },
    "hopper": {
        "hp": 36, "w": 12, "h": 13, "points": 140, "bar_w": 14,
        "n": 0, "vspread": 0.0, "speed": 0.0, "bw": 0, "bh": 0,
        "interval": 0.95, "color": COL_ENEMY_BOLT, "spark": COL_SPARK_GOLD,
    },
    # ---------------------------------------------------------- FOREST (nature)
    "bark": {   # Bark Walker: twin thorn bolts while patrolling
        "hp": 32, "w": 12, "h": 13, "points": 110, "bar_w": 14,
        "n": 2, "vspread": 16.0, "speed": 86, "bw": 4, "bh": 3,
        "interval": 1.60, "color": COL_ENEMY_THORN, "spark": COL_SPARK_GOLD,
    },
    "spore": {  # Spore Drone: slow double aimed spore glob
        "hp": 26, "w": 12, "h": 11, "points": 130, "bar_w": 14,
        "n": 2, "spread": 0.14, "speed": 78, "bw": 4, "bh": 4,
        "interval": 2.00, "color": COL_ENEMY_THORN, "spark": COL_SPARK_CYAN,
    },
    "thorn": {  # Thorn Turret: charging 3-way seed fan
        "hp": 50, "w": 14, "h": 13, "points": 170, "bar_w": 16,
        "charge": 0.55, "interval": 1.90, "offsets": (0.0, -16.0, 16.0),
        "speed": 96, "bw": 4, "bh": 3,
        "color": COL_ENEMY_THORN, "spark": COL_SPARK_GOLD,
    },
    "vine": {   # Vine Hopper: fires twin seed pellets as it leaps
        "hp": 34, "w": 12, "h": 13, "points": 150, "bar_w": 14,
        "n": 2, "vspread": 14.0, "speed": 88, "bw": 4, "bh": 3,
        "interval": 1.05, "color": COL_ENEMY_THORN, "spark": COL_SPARK_CYAN,
    },
    # ------------------------------------------------------------- ICE (cryo)
    "frost": {  # Frost Walker: tight twin ice shards, quicker trigger
        "hp": 34, "w": 12, "h": 13, "points": 110, "bar_w": 14,
        "n": 2, "vspread": 20.0, "speed": 96, "bw": 4, "bh": 3,
        "interval": 1.35, "color": COL_ENEMY_ICE, "spark": COL_SPARK_CYAN,
    },
    "flurry": { # Flurry Drone: 3-way aimed frost fan
        "hp": 24, "w": 12, "h": 11, "points": 130, "bar_w": 14,
        "n": 3, "spread": 0.16, "speed": 84, "bw": 4, "bh": 4,
        "interval": 1.70, "color": COL_ENEMY_ICE, "spark": COL_SPARK_CYAN,
    },
    "icicle": { # Icicle Turret: fast-charge 3-way icicle volley
        "hp": 58, "w": 14, "h": 13, "points": 170, "bar_w": 16,
        "charge": 0.45, "interval": 1.70, "offsets": (0.0, -14.0, 14.0),
        "speed": 104, "bw": 4, "bh": 3,
        "color": COL_ENEMY_ICE, "spark": COL_SPARK_CYAN,
    },
    "snowhop": {  # Snow Hopper: 3-way frost fan on takeoff
        "hp": 38, "w": 12, "h": 13, "points": 150, "bar_w": 14,
        "n": 3, "vspread": 13.0, "speed": 84, "bw": 4, "bh": 3,
        "interval": 1.15, "color": COL_ENEMY_ICE, "spark": COL_SPARK_CYAN,
    },
    # ------------------------------------------------------- LAVA (volcanic)
    "cinder": { # Cinder Walker: fast single magma bolt
        "hp": 36, "w": 12, "h": 13, "points": 120, "bar_w": 14,
        "n": 1, "vspread": 0.0, "speed": 104, "bw": 4, "bh": 3,
        "interval": 1.15, "color": COL_ENEMY_MAGMA, "spark": COL_SPARK_GOLD,
    },
    "ember": {  # Ember Drone: quicker aimed ember glob
        "hp": 22, "w": 12, "h": 11, "points": 140, "bar_w": 14,
        "n": 1, "spread": 0.0, "speed": 96, "bw": 4, "bh": 4,
        "interval": 1.40, "color": COL_ENEMY_MAGMA, "spark": COL_SPARK_GOLD,
    },
    "vent": {   # Magma Vent: long charge, wide 3-way eruption
        "hp": 54, "w": 14, "h": 13, "points": 180, "bar_w": 16,
        "charge": 0.65, "interval": 2.10, "offsets": (0.0, -22.0, 22.0),
        "speed": 88, "bw": 5, "bh": 4,
        "color": COL_ENEMY_MAGMA, "spark": COL_SPARK_GOLD,
    },
    "maghop": { # Magma Hopper: single hot pellet on takeoff
        "hp": 40, "w": 12, "h": 13, "points": 160, "bar_w": 14,
        "n": 1, "vspread": 0.0, "speed": 96, "bw": 4, "bh": 3,
        "interval": 1.25, "color": COL_ENEMY_MAGMA, "spark": COL_SPARK_GOLD,
    },
    # ---------------------------------------------------------------- BOSSES
    # Sky Sentinel (S3): classic hover mech, 180 HP, aimed 3-way fan.
    "boss": {
        "hp": 180, "w": 26, "h": 22, "points": 1000, "bar_w": 26,
        "xspeed": 1.15, "xspeed2": 1.6, "yspeed": 2.3, "yamp": 8.0,
        "n": 3, "spread": 0.56, "speed": 96, "bw": 5, "bh": 5,
        "chg1": 0.55, "chg2": 0.38, "int1": 1.45, "int2": 1.05, "anim": 5.0,
        "color": COL_BOSS_BOLT, "spark": COL_SPARK_PURPLE,
    },
    # Siege Titan (S4): the purple tank/turret enemy cyborg-ified & enlarged.
    # Ground-heavy: slides the arena and lobs a charged 3-way heavy volley.
    "boss_tank": {
        "hp": 180, "w": 26, "h": 22, "points": 1000, "bar_w": 26,
        "xspeed": 0.6, "xspeed2": 0.9, "yspeed": 0.0, "yamp": 0.0,
        "n": 3, "spread": 0.40, "speed": 104, "bw": 5, "bh": 4,
        "chg1": 0.50, "chg2": 0.35, "int1": 1.55, "int2": 1.15, "anim": 4.0,
        "color": COL_BOSS_BOLT, "spark": COL_SPARK_PURPLE,
    },
    # Grove Warden (S6): elder bark-walker mech, wide green seed fan.
    "boss_grove": {
        "hp": 165, "w": 26, "h": 22, "points": 1000, "bar_w": 26,
        "xspeed": 1.0, "xspeed2": 1.35, "yspeed": 2.7, "yamp": 7.0,
        "n": 3, "spread": 0.72, "speed": 92, "bw": 5, "bh": 5,
        "chg1": 0.45, "chg2": 0.30, "int1": 1.50, "int2": 1.00, "anim": 8.0,
        "color": COL_ENEMY_THORN, "spark": COL_SPARK_GOLD,
    },
    # Obsidian Maw (S8): giant cinder walker — grounded hop + landing burst.
    "boss_magma": {
        "hp": 175, "w": 26, "h": 22, "points": 1000, "bar_w": 26,
        "interval": 1.75, "interval2": 1.35, "hop": 48.0, "hop2": 58.0,
        "n": 4, "speed": 96, "bw": 5, "bh": 4,
        "color": COL_ENEMY_MAGMA, "spark": COL_SPARK_GOLD,
    },
    # Cryo Titan (S10): glacier flurry mech — tight fast ice fan.
    "boss_frost": {
        "hp": 170, "w": 26, "h": 22, "points": 1000, "bar_w": 26,
        "xspeed": 0.9, "xspeed2": 1.25, "yspeed": 3.2, "yamp": 6.0,
        "n": 3, "spread": 0.32, "speed": 110, "bw": 5, "bh": 4,
        "chg1": 0.42, "chg2": 0.28, "int1": 1.30, "int2": 0.90, "anim": 7.0,
        "color": COL_ENEMY_ICE, "spark": COL_SPARK_CYAN,
    },
}


class EnemySlot:
    """One pooled scripted robotic enemy with its own floating pixel health bar."""

    def __init__(self, eid, default_tex):
        self.eid = eid
        self.bit = 1 << eid
        self.alive = False
        self.kind = "scout"
        self.x = -999.0
        self.y = -999.0
        self.base_y = 0.0
        self.vx = 0.0
        self.vy = 0.0
        self.min_x = 0.0
        self.max_x = 0.0
        self.facing = -1
        self.hp = 30
        self.max_hp = 30
        self.w = 12.0
        self.h = 13.0
        self.points = 100
        self.bar_w = 14.0
        self.ai_timer = 0.0
        self.fire_timer = 1.0
        self.charge_timer = 0.0
        self.anim_timer = 0.0
        self.hit_flash = 0.0

        self.sprite = Sprite2DNode(
            position=Vector2(-999.0, -999.0),
            texture=default_tex,
            transparent_color=TRANSPARENT_KEY,
            frame_count_x=2,
            frame_count_y=1,
            playing=False,
            opacity=0.0,
            layer=9,
        )
        self.hp_bg = Rectangle2DNode(
            position=Vector2(-999.0, -999.0),
            width=16,
            height=4,
            color=COL_HP_BG,
            opacity=0.0,
            layer=16,
        )
        self.hp_fg = Rectangle2DNode(
            position=Vector2(-999.0, -999.0),
            width=14,
            height=2,
            color=COL_HP_HIGH,
            opacity=0.0,
            layer=17,
        )

    def spawn(self, kind, x, y, min_x, max_x, tex):
        st = ENEMY_STATS[kind]
        self.alive = True
        self.kind = kind
        self.x = float(x)
        self.y = float(y)
        self.base_y = float(y)
        self.vx = -22.0 if kind in WALKER_KINDS else 0.0
        self.vy = 0.0
        self.min_x = float(min_x)
        self.max_x = float(max_x)
        self.facing = -1
        self.hp = st["hp"]
        self.max_hp = st["hp"]
        self.w = float(st["w"])
        self.h = float(st["h"])
        self.points = st["points"]
        self.bar_w = float(st["bar_w"])
        self.ai_timer = random.uniform(0.0, 2.0)
        self.fire_timer = random.uniform(0.7, 1.4)
        self.charge_timer = 0.0
        self.anim_timer = 0.0
        self.hit_flash = 0.0

        self.sprite.texture = tex
        self.sprite.frame_count_x = 2
        self.sprite.frame_current_x = 0
        self.sprite.opacity = 1.0
        self.hp_bg.width = self.bar_w + 2
        self.hp_bg.opacity = 1.0
        self.hp_fg.opacity = 1.0
        self._sync()

    def hide(self):
        self.alive = False
        self.sprite.opacity = 0.0
        set_pos(self.sprite, -999.0, -999.0)
        self.hp_bg.opacity = 0.0
        set_pos(self.hp_bg, -999.0, -999.0)
        self.hp_fg.opacity = 0.0
        set_pos(self.hp_fg, -999.0, -999.0)

    def take_damage(self, dmg, fx, play_sfx):
        if not self.alive:
            return 0
        self.hp -= dmg
        self.hit_flash = 0.10
        fx.spawn_sparks(self.x, self.y, 4, COL_SPARK_CYAN, COL_SPARK_GOLD)
        if self.hp <= 0:
            self.hp = 0
            ex, ey = self.x, self.y
            big = self.kind in BOSS_KINDS
            pts = self.points
            self.hide()
            fx.spawn_explosion(ex, ey, big=big)
            play_sfx("boom", 2)
            return pts
        play_sfx("hit", 1)
        self._sync()
        return 0

    def _sync(self):
        set_pos(self.sprite, self.x, self.y)
        set_scale_x(self.sprite, 1.0 if self.facing <= 0 else -1.0)
        self.sprite.opacity = 0.45 if self.hit_flash > 0.0 else 1.0

        ratio = max(0.0, self.hp / float(self.max_hp))
        fill_w = max(1.0, self.bar_w * ratio)
        bar_y = self.y - (self.h * 0.5) - 5.0
        set_pos(self.hp_bg, self.x, bar_y)
        left_x = self.x - (self.bar_w * 0.5)
        self.hp_fg.width = fill_w
        set_pos(self.hp_fg, left_x + fill_w * 0.5, bar_y)
        if ratio > 0.6:
            self.hp_fg.color = COL_HP_HIGH
        elif ratio > 0.3:
            self.hp_fg.color = COL_HP_MID
        else:
            self.hp_fg.color = COL_HP_LOW

    def update(self, dt, player, buildings, bullets, fx):
        if not self.alive:
            return
        if self.hit_flash > 0.0:
            self.hit_flash = max(0.0, self.hit_flash - dt)
        self.ai_timer += dt
        self.anim_timer += dt

        dx = player.x - self.x
        dy = player.y - self.y
        in_range = abs(dx) < 94.0

        if self.kind in WALKER_KINDS:
            # Ground patrol bot: keep mid distance & fire themed bolts
            # (scout = single amber bolt; bark/frost = twin; cinder = fast single)
            self.sprite.frame_current_x = int(self.anim_timer * 6.0) & 1
            self.fire_timer -= dt
            if in_range:
                self.facing = -1 if dx < 0.0 else 1
                if self.fire_timer <= 0.0:
                    atk = ENEMY_STATS[self.kind]
                    n = atk["n"]
                    vsp = atk["vspread"]
                    for i in range(n):
                        vy = (i - (n - 1) * 0.5) * vsp
                        bullets.spawn(
                            self.x + self.facing * 7.0, self.y - 1.0,
                            self.facing * atk["speed"], vy,
                            atk["bw"], atk["bh"], atk["color"], 1, 1.2,
                            False, False, atk["spark"],
                        )
                    self.fire_timer = atk["interval"]
                elif abs(dx) > 42.0:
                    self.x += self.facing * 26.0 * dt
                elif abs(dx) < 22.0:
                    self.x -= self.facing * 20.0 * dt
                if self.x < self.min_x:
                    self.x = self.min_x
                elif self.x > self.max_x:
                    self.x = self.max_x
            else:
                self.x += self.vx * dt
                if self.x <= self.min_x:
                    self.x = self.min_x
                    self.vx = abs(self.vx)
                elif self.x >= self.max_x:
                    self.x = self.max_x
                    self.vx = -abs(self.vx)
                self.facing = -1 if self.vx < 0.0 else 1

        elif self.kind in FLYER_KINDS:
            # Sinusoidal hover flyer firing aimed shots
            # (drone = single cyan; spore = double green; flurry = 3-way ice;
            #  ember = fast single magma)
            self.sprite.frame_current_x = int(self.anim_timer * 14.0) & 1
            self.y = self.base_y + math.sin(self.ai_timer * 3.4) * 6.0
            if in_range:
                self.facing = -1 if dx < 0.0 else 1
                if abs(dx) > 34.0:
                    self.x += self.facing * 18.0 * dt
                    self.x = max(self.min_x, min(self.max_x, self.x))
                self.fire_timer -= dt
                if self.fire_timer <= 0.0:
                    atk = ENEMY_STATS[self.kind]
                    n = atk["n"]
                    sp = atk["spread"]
                    base_ang = math.atan2(dy, dx)
                    for i in range(n):
                        a = base_ang + ((i - (n - 1) * 0.5) * sp if n > 1 else 0.0)
                        bullets.spawn(
                            self.x, self.y + 3.0,
                            math.cos(a) * atk["speed"], math.sin(a) * atk["speed"],
                            atk["bw"], atk["bh"], atk["color"], 1, 1.4,
                            False, False, atk["spark"],
                        )
                    self.fire_timer = atk["interval"]
            else:
                self.x = (self.min_x + self.max_x) * 0.5 + math.sin(self.ai_timer * 1.1) * ((self.max_x - self.min_x) * 0.45)

        elif self.kind in TURRET_KINDS:
            # Rooted emplacement: telegraph (frame 1) then a themed volley
            # (turret = twin; thorn/icicle = 3-way; vent = wide magma spray)
            self.facing = -1 if dx < 0.0 else 1
            if in_range:
                if self.charge_timer > 0.0:
                    self.charge_timer -= dt
                    self.sprite.frame_current_x = 1
                    if self.charge_timer <= 0.0:
                        atk = ENEMY_STATS[self.kind]
                        for offset in atk["offsets"]:
                            bullets.spawn(
                                self.x + self.facing * 8.0, self.y - 2.0,
                                self.facing * atk["speed"], offset,
                                atk["bw"], atk["bh"], atk["color"], 1, 1.25,
                                False, False, atk["spark"],
                            )
                        self.fire_timer = atk["interval"]
                        self.sprite.frame_current_x = 0
                else:
                    self.sprite.frame_current_x = 0
                    self.fire_timer -= dt
                    if self.fire_timer <= 0.0:
                        self.charge_timer = ENEMY_STATS[self.kind]["charge"]
            else:
                self.charge_timer = 0.0
                self.sprite.frame_current_x = 0

        elif self.kind in HOPPER_KINDS:
            # Spring-legged jumper. The classic city hopper is a pure contact
            # hazard (n == 0); themed hoppers spit pellets as they leap.
            if self.vy == 0.0 and abs(self.y - self.base_y) < 0.5:
                self.sprite.frame_current_x = 0
                self.fire_timer -= dt
                if in_range and self.fire_timer <= 0.0:
                    self.facing = -1 if dx < 0.0 else 1
                    self.vx = self.facing * 46.0
                    self.vy = -142.0
                    fx.spawn_dust(self.x, self.y + 6.5)
                    atk = ENEMY_STATS[self.kind]
                    self.fire_timer = atk["interval"]
                    n = atk["n"]
                    if n > 0:
                        vsp = atk["vspread"]
                        for i in range(n):
                            vy = (i - (n - 1) * 0.5) * vsp
                            bullets.spawn(
                                self.x, self.y - 2.0,
                                self.facing * atk["speed"], vy,
                                atk["bw"], atk["bh"], atk["color"], 1, 1.2,
                                False, False, atk["spark"],
                            )
            else:
                self.sprite.frame_current_x = 1
                self.vy += 380.0 * dt
                self.x += self.vx * dt
                self.y += self.vy * dt
                if self.x < self.min_x:
                    self.x = self.min_x
                    self.vx = abs(self.vx) * 0.5
                elif self.x > self.max_x:
                    self.x = self.max_x
                    self.vx = -abs(self.vx) * 0.5
                if self.y >= self.base_y:
                    self.y = self.base_y
                    self.vy = 0.0
                    self.vx = 0.0
                    fx.spawn_dust(self.x, self.y + 6.5)

        elif self.kind in SINE_BOSS_KINDS:
            # Sky Sentinel-style bosses: sine sweep + telegraphed aimed fan.
            # Each boss's params (arc, spread, color, charge & cadence) give it
            # its own attack signature; boss_tank (yamp 0) slides on the roof.
            atk = ENEMY_STATS[self.kind]
            phase2 = self.hp <= (self.max_hp >> 1)
            mid_x = (self.min_x + self.max_x) * 0.5
            span_x = (self.max_x - self.min_x) * 0.45
            spd = atk["xspeed2"] if phase2 else atk["xspeed"]
            self.x = mid_x + math.sin(self.ai_timer * spd) * span_x
            if atk["yamp"] > 0.0:
                self.y = self.base_y + math.sin(self.ai_timer * atk["yspeed"]) * atk["yamp"]
            else:
                self.y = self.base_y
            self.facing = -1 if dx < 0.0 else 1
            if abs(dx) < 130.0:
                if self.charge_timer > 0.0:
                    self.charge_timer -= dt
                    self.sprite.frame_current_x = 1
                    if self.charge_timer <= 0.0:
                        base_ang = math.atan2(dy, dx)
                        n = atk["n"]
                        sp = atk["spread"]
                        for i in range(n):
                            a = base_ang + ((i - (n - 1) * 0.5) * sp if n > 1 else 0.0)
                            bullets.spawn(
                                self.x, self.y + 4.0,
                                math.cos(a) * atk["speed"], math.sin(a) * atk["speed"],
                                atk["bw"], atk["bh"], atk["color"], 1, 1.7,
                                False, False, atk["spark"],
                            )
                        self.fire_timer = atk["int2"] if phase2 else atk["int1"]
                        self.sprite.frame_current_x = 0
                else:
                    self.sprite.frame_current_x = int(self.anim_timer * atk["anim"]) & 1
                    self.fire_timer -= dt
                    if self.fire_timer <= 0.0:
                        self.charge_timer = atk["chg2"] if phase2 else atk["chg1"]

        elif self.kind == "boss_magma":
            # Obsidian Maw: grounded hopper-colossus. Leaps at the player and
            # detonates a 4-way magma burst where it lands (phase 2 = faster).
            atk = ENEMY_STATS[self.kind]
            phase2 = self.hp <= (self.max_hp >> 1)
            if self.vy == 0.0 and abs(self.y - self.base_y) < 0.5:
                self.sprite.frame_current_x = 0
                self.facing = -1 if dx < 0.0 else 1
                self.fire_timer -= dt
                if self.fire_timer <= 0.0 and abs(dx) < 150.0:
                    self.vx = self.facing * (atk["hop2"] if phase2 else atk["hop"])
                    self.vy = -150.0
                    self.fire_timer = atk["interval2"] if phase2 else atk["interval"]
                    fx.spawn_dust(self.x, self.y + 11.0)
            else:
                self.sprite.frame_current_x = 1
                self.vy += 380.0 * dt
                self.x += self.vx * dt
                self.y += self.vy * dt
                if self.x < self.min_x:
                    self.x = self.min_x
                    self.vx = abs(self.vx) * 0.5
                elif self.x > self.max_x:
                    self.x = self.max_x
                    self.vx = -abs(self.vx) * 0.5
                if self.y >= self.base_y:
                    self.y = self.base_y
                    self.vy = 0.0
                    self.vx = 0.0
                    fx.spawn_dust(self.x, self.y + 11.0)
                    # Landing burst: toward / up-diagonals / straight up
                    for vx_b, vy_b in (
                        (self.facing * 96.0, -14.0),
                        (self.facing * 74.0, -66.0),
                        (-self.facing * 64.0, -66.0),
                        (0.0, -96.0),
                    ):
                        bullets.spawn(
                            self.x, self.y - 4.0, vx_b, vy_b,
                            atk["bw"], atk["bh"], atk["color"], 1, 1.6,
                            False, False, atk["spark"],
                        )

        self._sync()


class EnemyManager:
    def __init__(self, enemy_textures, pool_size=10):
        self.textures = enemy_textures
        self.slots = [EnemySlot(i, enemy_textures["scout"]) for i in range(pool_size)]
        self.boss_slot = None

    def clear(self):
        self.boss_slot = None
        for s in self.slots:
            s.hide()

    def load_sector(self, enemy_defs):
        self.clear()
        for i, (kind, x, y, min_x, max_x) in enumerate(enemy_defs):
            if i >= len(self.slots):
                break
            slot = self.slots[i]
            slot.spawn(kind, x, y, min_x, max_x, self.textures[kind])
            if kind in BOSS_KINDS:
                self.boss_slot = slot

    def alive_count(self):
        c = 0
        for s in self.slots:
            if s.alive:
                c += 1
        return c

    def boss_alive(self):
        return self.boss_slot is not None and self.boss_slot.alive

    def update(self, dt, players, buildings, bullets, fx, play_sfx):
        """Co-op aware combat step.

        ``players`` is the list of live combatants (host player is always present;
        the client's remote avatar is appended on the host). Each enemy now targets
        the nearest player, contact damage is checked against every player, and
        enemy bullets collide with every player. Player-vs-enemy bullet collisions
        keep the existing per-slot logic. ``bullets`` may be a single pool or a list
        of pools (host passes [host_pool, remote_pool]); enemy bullets in any pool
        hit any player, while only the host's player-bullet pool damages enemies
        (so each co-op player's shots still count).
        """
        gained_score = 0
        kills = 0
        is_list = isinstance(players, (list, tuple))
        livelist = list(players) if is_list else [players]
        # Enemy AI only knows how to spawn into a single pool, so pick the host's
        # pool as the enemy-bullet sink. Player bullets from every pool still
        # damage enemies below, and enemy bullets from this pool still hit every
        # player (explained in the collision loop).
        enemy_pool = bullets[0] if isinstance(bullets, (list, tuple)) else bullets

        for s in self.slots:
            if not s.alive:
                continue
            target = nearest_player(s.x, s.y, livelist)
            s.update(dt, target, buildings, enemy_pool, fx)
            for p in livelist:
                if (
                    abs(p.x - s.x) < (Player.HALF_W + s.w * 0.42)
                    and abs(p.y - s.y) < (Player.HALF_H + s.h * 0.42)
                ):
                    p.take_damage(1, fx, play_sfx)

        pools = bullets if isinstance(bullets, (list, tuple)) else [bullets]
        host_pool = pools[0] if pools else None
        for b in (pb for pool in pools for pb in pool.items):
            if not b.active:
                continue
            if b.from_player:
                for s in self.slots:
                    if not s.alive:
                        continue
                    if b.pierce and (b.hit_mask & s.bit):
                        continue
                    if (
                        abs(b.x - s.x) < (b.w * 0.5 + s.w * 0.5)
                        and abs(b.y - s.y) < (b.h * 0.5 + s.h * 0.5)
                    ):
                        pts = s.take_damage(b.damage, fx, play_sfx)
                        if pts > 0:
                            gained_score += pts
                            kills += 1
                        if b.pierce:
                            b.hit_mask |= s.bit
                        else:
                            b.hide()
                            break
            else:
                for p in livelist:
                    if (
                        abs(b.x - p.x) < (b.w * 0.5 + Player.HALF_W)
                        and abs(b.y - p.y) < (b.h * 0.5 + Player.HALF_H)
                    ):
                        p.take_damage(b.damage, fx, play_sfx)
                        b.hide()
                        break

        return gained_score, kills

    def apply_remote(self, world, textures):
        """Client only: rebuild every enemy slot from the host's snapshot.

        The client runs no enemy AI; it trusts the host's authoritative positions,
        kind and HP. Returns the number of live enemies placed (for HUD/sector
        clear checks the host drives the actual sector advance via remote_sector).
        """
        enemies = world.get("enemies") or []
        for i, s in enumerate(self.slots):
            if i < len(enemies):
                spec = enemies[i]
                kind = spec.get("kind", "scout")
                tex = textures.get(kind)
                if not s.alive or s.kind != kind:
                    s.spawn(kind, float(spec["x"]), float(spec["y"]), 0, 0, tex)
                else:
                    s.x = float(spec["x"])
                    s.y = float(spec["y"])
                    s.hp = spec["hp"]
                    s.max_hp = spec["maxhp"]
                    s._sync()
                    s.sprite.opacity = 1.0
            else:
                s.alive = False
                s.sprite.opacity = 0.0
                set_pos(s.sprite, -999.0, -999.0)
        self.boss_slot = next((s for s in self.slots if s.alive and s.kind in BOSS_KINDS), None)
        return self.alive_count()


def nearest_player(x, y, players):
    best = None
    best_d = None
    for p in players:
        if not getattr(p, "alive", True):
            continue
        d = (p.x - x) ** 2 + (p.y - y) ** 2
        if best_d is None or d < best_d:
            best_d = d
            best = p
    return best if best is not None else (players[0] if players else None)


class RemotePlayer:
    """A co-op peer rendered on the *opposite* machine.

    On the host this wraps the client's avatar, driven by the client's SK packet
    (position/facing/weapon/hp/firing) so the host can simulate shared combat.
    On the client this wraps the host's avatar, driven by the host's world snapshot
    ('host_x'/'host_y'/'host_facing'). It exposes the same minimal surface the
    combat code needs: position, facing, half-extents, alive/take_damage, and a
    Sprite2DNode for rendering. It never reads engine_io, so it never competes with
    the local player for input.
    """

    HALF_W = 7.0
    HALF_H = 9.0

    def __init__(self, tex, gun_textures):
        # tex / gun_textures are accepted for API symmetry with Player; the peer
        # sprite is rendered by game.py via the shared remote_sprite node, so this
        # object deliberately owns no Sprite2DNode of its own.
        self.tex = tex
        self.gun_textures = gun_textures
        self.x = 0.0
        self.y = 0.0
        self.facing = 1
        self.weapon_idx = 0
        self.hp = 5
        self.max_hp = 5
        self.alive = True
        self.invuln_timer = 0.0
        self.fire_timer = 0.0
        self.overcharge_timer = 0.0
        self.recoil_offset = 0.0
        self.bullet_pool = None
        self.fx_pool = None
        self.play_sfx = None

    def reset(self, spawn_x, spawn_y, keep_hp=False):
        self.x = spawn_x
        self.y = spawn_y
        self.facing = 1
        self.alive = True
        if not keep_hp:
            self.hp = self.max_hp
        self.invuln_timer = 0.5
        self.fire_timer = 0.0
        self.overcharge_timer = 0.0

    def set_pose(self, x, y, facing, weapon_idx):
        # Position/facing/weapon come from the peer's SK packet. HP is deliberately
        # NOT copied here: the host simulates the peer's HP and owns it. Copying the
        # peer's self-reported HP would let a client override host-authoritative damage.
        self.x = float(x)
        self.y = float(y)
        self.facing = 1 if facing >= 0 else -1
        self.weapon_idx = int(weapon_idx)

    def tick_timers(self, dt):
        if self.invuln_timer > 0.0:
            self.invuln_timer = max(0.0, self.invuln_timer - dt)
        if self.fire_timer > 0.0:
            self.fire_timer = max(0.0, self.fire_timer - dt)
        if self.overcharge_timer > 0.0:
            self.overcharge_timer = max(0.0, self.overcharge_timer - dt)

    def take_damage(self, dmg, fx=None, play_sfx=None):
        if self.invuln_timer > 0.0 or not self.alive:
            return False
        self.hp = max(0, self.hp - dmg)
        self.invuln_timer = 1.15
        if fx is not None:
            fx.spawn_sparks(self.x, self.y, 6, COL_SPARK_CYAN, COL_SPARK_GOLD)
        if play_sfx is not None:
            play_sfx("hurt", 2)
        if self.hp <= 0:
            self.alive = False
            if fx is not None:
                fx.spawn_explosion(self.x, self.y)
            if play_sfx is not None:
                play_sfx("hit")
        return True

    def try_fire(self, bullets, fx, play_sfx, rate_mult=1.0, dmg_bonus=0, bh_bonus=0):
        """Mirror Player.try_fire, spawning into the host's *client* bullet pool
        with owner=1 so the snapshot colors it gold. Returns shake magnitude."""
        if self.fire_timer > 0.0 or not self.alive:
            return 0.0
        w = WEAPONS[self.weapon_idx]
        cd = w["cooldown"] * rate_mult * (0.65 if self.overcharge_timer > 0.0 else 1.0)
        self.fire_timer = cd
        mx = self.x + self.facing * (6.0 + w["muzzle_x"])
        my = self.y + 1.0 + w["muzzle_y"]
        pellets = w["pellets"]
        spread = w["spread"]
        for i in range(pellets):
            if pellets > 1:
                frac = (i / float(pellets - 1)) - 0.5
                vy = frac * spread * 2.0 + random.uniform(-6.0, 6.0)
            elif spread > 0.0:
                vy = random.uniform(-spread, spread)
            else:
                vy = 0.0
            bullets.spawn(
                mx, my, self.facing * w["speed"], vy,
                w["bw"], w["bh"] + bh_bonus, w["bullet_color"],
                w["damage"] + dmg_bonus, w["life"], True, w["pierce"], w["accent"],
                owner=1,
            )
        if play_sfx is not None:
            play_sfx(w["id"], 0)
        return w["shake"]
