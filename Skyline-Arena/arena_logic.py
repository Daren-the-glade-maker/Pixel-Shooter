"""Small, hardware-friendly duel rules and the persistent adaptive bot policy."""

import struct

from engine_draw import Color
from engine_math import Vector2
from engine_nodes import Rectangle2DNode

MAX_HEALTH = 540  # Sky Sentinel's 180 HP, tripled for both duelists.
OVERHEAT_AFTER = 2.15
OVERHEAT_COOLDOWN = 3.0
HEAT_RECOVERY = 0.72
GROUND_Y = 37.0
ARENA_MIN_X = -55.0
ARENA_MAX_X = 55.0
TRANSPARENT_KEY = Color(1.0, 0.0, 1.0)

# Compact values adapted from the original game's five weapon definitions.
WEAPONS = (
    {"name": "PULSE PISTOL", "tag": "PSTL", "damage": 12, "rate": 0.22, "speed": 78.0, "color": Color(1.0, 0.91, 0.34)},
    {"name": "NEON SMG", "tag": "SMG", "damage": 7, "rate": 0.095, "speed": 86.0, "color": Color(0.32, 1.0, 0.56)},
    {"name": "FLAK SHOTGUN", "tag": "SHTG", "damage": 9, "rate": 0.48, "speed": 66.0, "color": Color(1.0, 0.68, 0.22)},
    {"name": "PLASMA RIFLE", "tag": "PLSM", "damage": 24, "rate": 0.36, "speed": 57.0, "color": Color(0.90, 0.40, 1.0)},
    {"name": "ION RAILGUN", "tag": "RAIL", "damage": 34, "rate": 0.62, "speed": 112.0, "color": Color(0.68, 0.96, 1.0)},
)


class Fighter:
    """Runtime state for a player, opponent, or bot."""

    def __init__(self, x=0.0, facing=1):
        self.x = float(x)
        self.y = GROUND_Y - 8.0
        self.vx = 0.0
        self.vy = 0.0
        self.facing = facing
        self.hp = MAX_HEALTH
        self.max_hp = MAX_HEALTH
        self.weapon = 0
        self.shield = 0.0
        self.heat = [0.0] * len(WEAPONS)
        self.cooldowns = [0.0] * len(WEAPONS)
        self.lockouts = [0.0] * len(WEAPONS)
        self.must_release = [False] * len(WEAPONS)
        self.walk_phase = 0.0
        self.firing = False

    def reset(self, x, facing):
        self.__init__(x, facing)

    def cycle_weapon(self, step):
        self.weapon = (self.weapon + step) % len(WEAPONS)

    def move(self, dt, direction, jump=False):
        if direction:
            self.facing = 1 if direction > 0 else -1
            self.vx = float(direction) * 48.0
        else:
            self.vx *= max(0.0, 1.0 - 11.0 * dt)
        if jump and abs(self.y - (GROUND_Y - 8.0)) < 1.0:
            self.vy = -112.0
        self.x += self.vx * dt
        self.x = max(ARENA_MIN_X, min(ARENA_MAX_X, self.x))
        self.vy += 275.0 * dt
        self.y += self.vy * dt
        floor_y = GROUND_Y - 8.0
        if self.y >= floor_y:
            self.y = floor_y
            self.vy = 0.0
        if direction:
            self.walk_phase += dt * 10.0
        if self.shield > 0.0:
            self.shield = max(0.0, self.shield - dt)
        for i in range(len(WEAPONS)):
            if self.cooldowns[i] > 0.0:
                self.cooldowns[i] = max(0.0, self.cooldowns[i] - dt)
            if self.lockouts[i] > 0.0:
                self.lockouts[i] = max(0.0, self.lockouts[i] - dt)

    def update_heat(self, dt, holding_fire):
        """Sustained fire builds weapon-specific heat; each lockout is exactly 3s."""
        idx = self.weapon
        if not holding_fire:
            self.must_release[idx] = False
            self.heat[idx] = max(0.0, self.heat[idx] - HEAT_RECOVERY * dt)
        elif self.lockouts[idx] > 0.0:
            # Lockout runs for a full three seconds even if the trigger stays down.
            self.must_release[idx] = True
        elif self.must_release[idx]:
            # The trigger must be released once the lockout finishes.
            self.heat[idx] = 0.0
        else:
            self.heat[idx] += dt
            if self.heat[idx] >= OVERHEAT_AFTER:
                self.heat[idx] = OVERHEAT_AFTER
                self.lockouts[idx] = OVERHEAT_COOLDOWN
                self.must_release[idx] = True
        self.firing = bool(holding_fire and self.lockouts[idx] <= 0.0 and self.cooldowns[idx] <= 0.0 and not self.must_release[idx])
        return self.firing

    def damage(self, amount):
        if self.hp <= 0 or self.shield > 0.0:
            return False
        self.hp = max(0, self.hp - int(amount))
        self.shield = 0.18
        return True


class Projectile:
    def __init__(self, x, y, vx, vy, damage, color, owner):
        self.x = float(x)
        self.y = float(y)
        self.vx = float(vx)
        self.vy = float(vy)
        self.damage = int(damage)
        self.owner = owner
        self.life = 1.25
        self.active = True
        self.node = Rectangle2DNode(
            position=Vector2(x, y), width=4, height=2,
            color=color, layer=12,
        )

    def update(self, dt):
        self.life -= dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        p = self.node.position
        p.x, p.y = self.x, self.y
        if self.life <= 0.0 or self.x < ARENA_MIN_X - 10 or self.x > ARENA_MAX_X + 10 or self.y < -45 or self.y > GROUND_Y:
            self.active = False
            self.node.opacity = 0.0

    def hide(self):
        self.active = False
        self.node.opacity = 0.0


def fire_projectile(source, target, owner):
    """Create an aimed shot; returns None if the selected gun is still cooling."""
    idx = source.weapon
    if source.cooldowns[idx] > 0.0 or source.lockouts[idx] > 0.0:
        return None
    weapon = WEAPONS[idx]
    source.cooldowns[idx] = weapon["rate"]
    source.firing = True
    dx = target.x - source.x
    dy = (target.y + 1.0) - (source.y + 1.0)
    if abs(dx) < 1.0:
        dx = float(source.facing)
    speed = weapon["speed"]
    mag = (dx * dx + dy * dy) ** 0.5
    return Projectile(source.x + source.facing * 5.0, source.y + 1.0,
                      speed * dx / mag, speed * dy / mag,
                      weapon["damage"], weapon["color"], owner)


class AdaptiveBot:
    """On-device contextual bandit. Match rewards train persistent action values.

    Player button edges and their ages are exposed to the policy as context, letting
    the cyborg react quickly to firing, jumps, and directional feints. Four small Q
    values are stored via engine_save; no model download or runtime training library.
    """

    ACTIONS = ("approach", "evade", "jump", "shoot")
    SAVE_KEYS = ("q_approach", "q_evade", "q_jump", "q_shoot")

    def __init__(self, save):
        self.save = save
        self.rounds = max(0, int(self._load("matches", 0)))
        self.q = [float(self._load(key, 0)) / 1000.0 for key in self.SAVE_KEYS]
        self.action_counts = [0, 0, 0, 0]
        self.last_action = 0
        self.decide_timer = 0.0
        self.action = "approach"
        self.reaction = max(0.07, 0.30 - min(self.rounds, 18) * 0.010)

    def _load(self, key, default):
        try:
            return self.save.load(key, default)
        except Exception:
            return default

    @property
    def skill(self):
        return min(10, self.rounds // 2)

    def update(self, dt, bot, player, context):
        self.decide_timer -= dt
        if self.decide_timer > 0.0:
            return self.action
        self.decide_timer = self.reaction
        dx = player.x - bot.x
        distance = abs(dx)
        bot.facing = 1 if dx >= 0 else -1
        # The most recent edge is the precise button and timestamp of the player's
        # input, not just a sampled held state. B/A edges trigger a sharper response.
        edge = context.get("button", "")
        edge_age = context.get("age", 99.0)
        recent_attack = edge == "B" and edge_age < self.reaction + 0.12
        recent_jump = edge in ("A", "UP") and edge_age < 0.20
        if recent_attack or context.get("firing", False):
            preferred = 1 if distance < 37 else 2
        elif recent_jump or (context.get("left", False) or context.get("right", False)):
            preferred = 3 if distance < 51 else 0
        elif distance > 45:
            preferred = 0
        elif distance < 17:
            preferred = 1
        else:
            preferred = 3
        # RL value and a small deterministic tactical prior allow learned play to
        # improve while preserving coherent spacing and timely attacks.
        scores = [self.q[i] for i in range(4)]
        scores[preferred] += 0.42
        if distance > 25:
            scores[0] += 0.12
            scores[3] += 0.08
        if distance < 21:
            scores[1] += 0.16
        choice = max(range(4), key=lambda i: scores[i])
        self.last_action = choice
        self.action_counts[choice] += 1
        self.action = self.ACTIONS[choice]
        return self.action

    def learn_match(self, bot_won):
        """Apply a bounded reward update and persist the new policy snapshot."""
        reward = 1.0 if bot_won else -0.35
        seen = [i for i, count in enumerate(self.action_counts) if count]
        if not seen:
            seen = [self.last_action]
        rate = 0.18
        for i in seen:
            self.q[i] = max(-1.0, min(1.0, self.q[i] + rate * (reward - self.q[i])))
        self.rounds += 1
        try:
            self.save.save("matches", int(self.rounds))
            for key, value in zip(self.SAVE_KEYS, self.q):
                self.save.save(key, int(value * 1000.0))
        except Exception:
            pass


def reset_arena_save(save):
    """Factory reset only this game's save namespace."""
    try:
        save.set_location("skyline_arena.save")
        save.save("matches", 0)
        for key in AdaptiveBot.SAVE_KEYS:
            save.save(key, 0)
    except Exception:
        pass


# Multiplayer wire packet: magic, x*10, y*10, facing, hp(0..540), weapon, shot sequence, held buttons.
PACKET_FORMAT = "<2shhbhBBB"
PACKET_SIZE = struct.calcsize(PACKET_FORMAT)


class ArenaLink:
    """Thin engine_link byte-stream wrapper for peer position, health, and shot events."""

    def __init__(self, module=None):
        if module is None:
            try:
                import engine_link as module
            except Exception:
                module = None
        self.module = module
        self.enabled = False
        self.rx = bytearray()
        self.remote_seen = False
        self.remote_x = 42.0
        self.remote_y = GROUND_Y - 8.0
        self.remote_facing = -1
        self.remote_hp = MAX_HEALTH
        self.remote_weapon = 0
        self.remote_shots = 0
        self.remote_buttons = 0
        self.last_error = ""

    def start(self):
        self.enabled = True
        self.rx = bytearray()
        self.remote_seen = False
        if self.module is None:
            return
        try:
            if not self.module.is_started():
                self.module.start()
        except Exception as exc:
            self.last_error = str(exc)

    def stop(self):
        self.enabled = False
        self.remote_seen = False
        self.rx = bytearray()
        if self.module is not None:
            try:
                if self.module.is_started():
                    self.module.stop()
            except Exception:
                pass

    def is_connected(self):
        if not self.enabled or self.module is None:
            return False
        try:
            return bool(self.module.connected())
        except Exception:
            return False

    def is_host(self):
        if self.module is None:
            return True
        try:
            return bool(self.module.is_host())
        except Exception:
            return True

    def exchange(self, x, y, facing, hp, weapon, shots, buttons):
        if not self.enabled or self.module is None:
            return
        try:
            connected = self.is_connected()
            if connected:
                pkt = bytearray(struct.pack(PACKET_FORMAT, b"SA", int(x * 10), int(y * 10),
                                            1 if facing >= 0 else -1,
                                            max(0, min(65535, int(hp))), weapon & 255, shots & 255, buttons & 255))
                self.module.send(pkt)
            available = self.module.available()
            if available > 0:
                data = self.module.read(min(available, 128))
                if data:
                    self.rx.extend(bytes(data))
            self._drain()
            if not connected:
                self.remote_seen = False
        except Exception as exc:
            text = str(exc)
            if text != self.last_error:
                print("WARN: Skyline Arena link:", text)
                self.last_error = text

    def _drain(self):
        while len(self.rx) >= PACKET_SIZE:
            idx = self.rx.find(b"SA")
            if idx < 0:
                self.rx = self.rx[-(PACKET_SIZE - 1):]
                return
            if idx + PACKET_SIZE > len(self.rx):
                self.rx = self.rx[idx:]
                return
            pkt = bytes(self.rx[idx:idx + PACKET_SIZE])
            self.rx = self.rx[idx + PACKET_SIZE:]
            try:
                _, x, y, facing, hp, weapon, shots, buttons = struct.unpack(PACKET_FORMAT, pkt)
            except Exception:
                continue
            if facing not in (-1, 1) or hp > MAX_HEALTH or weapon >= len(WEAPONS):
                continue
            self.remote_x = x / 10.0
            self.remote_y = y / 10.0
            self.remote_facing = facing
            self.remote_hp = hp
            self.remote_weapon = weapon
            self.remote_shots = shots
            self.remote_buttons = buttons
            self.remote_seen = True
