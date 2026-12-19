"""True co-op wire snapshot for Skyline Strike (host-authoritative world sync).

In 2P co-op the USB *host* device runs the entire simulation (enemies, bullets,
pickups, scoring) and streams a compact world snapshot to the *client* every
frame. The client is a terminal: it runs its own player input/physics, sends its
player state to the host, and renders the host's authoritative world. This keeps a
single source of truth so both players share the same enemies and both can damage
(and be damaged by) them.

The world snapshot rides alongside the fixed "SK" player-state packet on the same
CDC byte stream. It is length-prefixed so the link layer can resynchronize on it
exactly like the player packet.

Packet layout (little-endian, all coordinates quantized to signed 16-bit ints):
    magic      "WS"            (2 bytes)
    length     u16             (2 bytes, payload after this field)
    header:
        sector      u8
        host_hp     u8
        host_max_hp u8
        host_facing i8
        host_x      i16
        host_y      i16
        client_hhp  u8          (authoritative client player HP)
        host_weapon u8          (host player's equipped gun, for remote render)
        score       u32
    enemies:  u8 count, then per enemy: x i16, y i16, kind_id u8, hp u8, maxhp u8
    bullets:  u8 count, then per bullet: x i16, y i16, owner u8, pad u8
    pickups:  u8 count, then per pickup: x i16, y i16, kind_id u8
    fx:       u8 count, then per particle: x i16, y i16, w u8, h u8,
              r u8, g u8, b u8, opacity u8  (host-authoritative hit sparks /
              explosions / dust, streamed so the client sees shared combat FX)

Owner ids: 0 = host player bullet, 1 = client player bullet, 2 = enemy bullet.
"""

import struct

WS_MAGIC = b"WS"

# Stable kind tables shared by host and client. ORDER IS THE WIRE CONTRACT and
# must never be reordered; both peers rebuild these identically from the same list.
ENEMY_KINDS = (
    "scout", "drone", "turret", "hopper",
    "bark", "spore", "thorn", "vine",
    "frost", "flurry", "icicle", "snowhop",
    "cinder", "ember", "vent", "maghop",
    "boss", "boss_tank", "boss_grove", "boss_magma", "boss_frost",
)
ENEMY_KIND_ID = {k: i for i, k in enumerate(ENEMY_KINDS)}

PICKUP_KINDS = ("med", "star")
PICKUP_KIND_ID = {k: i for i, k in enumerate(PICKUP_KINDS)}

# Bullet ownership on the wire.
OWNER_HOST_PLAYER = 0
OWNER_CLIENT_PLAYER = 1
OWNER_ENEMY = 2

# Bounds keep one snapshot inside a single CDC send (<= 512 bytes). A frame with
# 24 enemies + 32 bullets + 8 pickups is ~430 bytes, comfortably under the cap.
MAX_ENEMIES = 24
MAX_BULLETS = 32
MAX_PICKUPS = 8
MAX_FX = 18  # matches the host's FxPool size

_HEADER_FMT = "<BBBbhhBBI"
_HEADER_SIZE = struct.calcsize(_HEADER_FMT)
_ENEMY_FMT = "<hhBBB"      # x, y, kind_id, hp, maxhp
_BULLET_FMT = "<hhBB"      # x, y, owner, pad
_PICKUP_FMT = "<hhB"       # x, y, kind_id
_FX_FMT = "<hhBBBBBB"     # x, y, w, h, r, g, b, opacity (per-particle render state)


def _quant(v):
    return max(-32768, min(32767, int(round(v))))


def _clamp_byte(v):
    return max(0, min(255, int(v)))


def encode_world(state):
    """Serialize the host world to a length-prefixed WS frame (bytes)."""
    out = bytearray()
    out += WS_MAGIC
    out += struct.pack("<H", 0)  # length placeholder
    out += struct.pack(
        _HEADER_FMT,
        int(state["sector"]) & 0xFF,
        _clamp_byte(state["host_hp"]),
        _clamp_byte(state["host_max_hp"]),
        1 if state["host_facing"] >= 0 else -1,
        _quant(state["host_x"]),
        _quant(state["host_y"]),
        _clamp_byte(state["client_hp"]),
        _clamp_byte(state.get("host_weapon", 0)),
        int(state["score"]) & 0xFFFFFFFF,
    )

    enemies = state["enemies"][:MAX_ENEMIES]
    out += struct.pack("<B", len(enemies))
    for e in enemies:
        out += struct.pack(
            _ENEMY_FMT,
            _quant(e["x"]), _quant(e["y"]),
            ENEMY_KIND_ID.get(e["kind"], 0),
            _clamp_byte(e["hp"]), _clamp_byte(e["maxhp"]),
        )

    bullets = state["bullets"][:MAX_BULLETS]
    out += struct.pack("<B", len(bullets))
    for b in bullets:
        out += struct.pack(
            _BULLET_FMT,
            _quant(b["x"]), _quant(b["y"]),
            max(0, min(2, int(b["owner"]))), 0,
        )

    pickups = state["pickups"][:MAX_PICKUPS]
    out += struct.pack("<B", len(pickups))
    for p in pickups:
        out += struct.pack(
            _PICKUP_FMT,
            _quant(p["x"]), _quant(p["y"]),
            PICKUP_KIND_ID.get(p["kind"], 0),
        )

    # FX: stream the host's authoritative particle render-state so the client sees
    # shared hit sparks / explosions / dust. Each particle is captured at its
    # current position/color/opacity; re-snapshotted every frame it stays animated.
    fx = state.get("fx") or []
    fx = fx[:MAX_FX]
    out += struct.pack("<B", len(fx))
    for f in fx:
        out += struct.pack(
            _FX_FMT,
            _quant(f["x"]), _quant(f["y"]),
            max(0, min(255, int(f["w"]))), max(0, min(255, int(f["h"]))),
            max(0, min(255, int(f["r"]))), max(0, min(255, int(f["g"]))),
            max(0, min(255, int(f["b"]))), max(0, min(255, int(f["opacity"]))),
        )

    length = len(out) - 4
    out[2:4] = struct.pack("<H", length)
    return bytes(out)


def decode_world(data):
    """Parse a WS frame (bytes) into a dict, or None if incomplete/garbage."""
    if len(data) < 4 or data[0:2] != WS_MAGIC:
        return None
    (length,) = struct.unpack_from("<H", data, 2)
    if len(data) < 4 + length:
        return None
    body = data[4:4 + length]
    if len(body) < _HEADER_SIZE:
        return None
    try:
        idx = 0

        (sector, host_hp, host_max_hp, host_facing, host_x, host_y,
         client_hp, host_weapon, score) = struct.unpack_from(_HEADER_FMT, body, idx)
        idx += _HEADER_SIZE

        (n_enemies,) = struct.unpack_from("<B", body, idx)
        idx += 1
        enemies = []
        for _ in range(n_enemies):
            x, y, kind_id, hp, maxhp = struct.unpack_from(_ENEMY_FMT, body, idx)
            idx += struct.calcsize(_ENEMY_FMT)
            enemies.append({
                "kind": ENEMY_KINDS[kind_id] if 0 <= kind_id < len(ENEMY_KINDS) else "scout",
                "x": x, "y": y, "hp": hp, "maxhp": maxhp, "facing": -1,
            })

        (n_bullets,) = struct.unpack_from("<B", body, idx)
        idx += 1
        bullets = []
        for _ in range(n_bullets):
            x, y, owner, _pad = struct.unpack_from(_BULLET_FMT, body, idx)
            idx += struct.calcsize(_BULLET_FMT)
            bullets.append({"x": x, "y": y, "owner": owner})

        (n_pickups,) = struct.unpack_from("<B", body, idx)
        idx += 1
        pickups = []
        for _ in range(n_pickups):
            x, y, kind_id = struct.unpack_from(_PICKUP_FMT, body, idx)
            idx += struct.calcsize(_PICKUP_FMT)
            pickups.append({
                "x": x, "y": y,
                "kind": PICKUP_KINDS[kind_id] if 0 <= kind_id < len(PICKUP_KINDS) else "star",
            })

        (n_fx,) = struct.unpack_from("<B", body, idx)
        idx += 1
        fx = []
        for _ in range(n_fx):
            x, y, w, h, r, g, b, op = struct.unpack_from(_FX_FMT, body, idx)
            idx += struct.calcsize(_FX_FMT)
            fx.append({
                "x": x, "y": y, "w": w, "h": h,
                "r": r, "g": g, "b": b, "opacity": op,
            })

        return {
            "sector": sector,
            "host_hp": host_hp,
            "host_max_hp": host_max_hp,
            "host_x": host_x,
            "host_y": host_y,
            "host_facing": host_facing,
            "client_hp": client_hp,
            "host_weapon": host_weapon,
            "score": score,
            "enemies": enemies,
            "bullets": bullets,
            "pickups": pickups,
            "fx": fx,
        }
    except (struct.error, IndexError, ValueError):
        # Truncated or corrupted frame: never crash the render loop on it.
        return None
