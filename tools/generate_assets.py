#!/usr/bin/env python3
"""
Deterministic pixel-art (.bmp) and retro SFX (.wav) asset generator
for Skyline Strike (Thumby Color 128x128 16-bit RGB565).

Generates:
- 16-bit RGB565 BITMAPV3INFOHEADER .bmp files for 128x128 sky backgrounds & 32x32 icon
- 8-bit indexed .bmp files for crisp pixel-art sprites, guns, enemies, props & parallax layers
- 11025 Hz 8-bit mono .wav sound effects compatible with Thumby Color WaveSoundResource
"""

import math
import os
import random
import struct

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAME_DIR = os.path.join(ROOT_DIR, "Skyline-Strike")
ASSETS_DIR = os.path.join(GAME_DIR, "assets")
os.makedirs(ASSETS_DIR, exist_ok=True)

# Reserved transparency color key: pure magenta (255, 0, 255) -> RGB565 0xF81F
TRANSPARENT_RGB = (255, 0, 255)
TRANSPARENT_565 = 0xF81F


def rgb_to_565(r, g, b, allow_key=False):
    val = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
    if not allow_key and val == TRANSPARENT_565:
        # Nudge green slightly so opaque pixels never accidentally turn transparent
        val = 0xF83F
    return val


def sanitize_rgb(rgb, allow_key=False):
    if allow_key:
        return rgb
    r, g, b = rgb
    if rgb_to_565(r, g, b, allow_key=True) == TRANSPARENT_565:
        return (r, min(255, g + 8), b)
    return rgb


def write_bmp_16bit_565(path, w, h, pixels_rgb):
    """Write a BITMAPV3INFOHEADER (56-byte) 16-bit RGB565 BMP for Thumby Color."""
    row_bytes = ((w * 2 + 3) // 4) * 4
    img_size = row_bytes * h
    offset = 14 + 56
    file_size = offset + img_size
    with open(path, "wb") as f:
        f.write(struct.pack("<2sIHHI", b"BM", file_size, 0, 0, offset))
        f.write(struct.pack("<IIIHHIIIIII", 56, w, h, 1, 16, 3, img_size, 2835, 2835, 0, 0))
        f.write(struct.pack("<IIII", 0xF800, 0x07E0, 0x001F, 0x0000))
        for y in range(h - 1, -1, -1):
            row = bytearray(row_bytes)
            base = y * w
            for x in range(w):
                r, g, b = pixels_rgb[base + x]
                val = rgb_to_565(r, g, b, allow_key=False)
                row[x * 2] = val & 0xFF
                row[x * 2 + 1] = (val >> 8) & 0xFF
            f.write(row)


def write_bmp_8bit(path, w, h, pixels_rgb, transparent_key=True):
    """Write an 8-bit indexed uncompressed BMP with index 0 = TRANSPARENT_RGB."""
    palette = []
    color_to_idx = {}
    if transparent_key:
        palette.append(TRANSPARENT_RGB)
        color_to_idx[TRANSPARENT_RGB] = 0

    indices = bytearray(w * h)
    for i, raw_rgb in enumerate(pixels_rgb):
        is_key = transparent_key and (raw_rgb is None or raw_rgb == TRANSPARENT_RGB)
        rgb = TRANSPARENT_RGB if is_key else sanitize_rgb(raw_rgb, allow_key=False)
        idx = color_to_idx.get(rgb)
        if idx is None:
            idx = len(palette)
            if idx >= 256:
                raise ValueError(f"Palette overflow (>256 colors) in {path}")
            palette.append(rgb)
            color_to_idx[rgb] = idx
        indices[i] = idx

    row_bytes = ((w + 3) // 4) * 4
    img_size = row_bytes * h
    ncolors = len(palette)
    offset = 14 + 40 + 256 * 4
    file_size = offset + img_size
    with open(path, "wb") as f:
        f.write(struct.pack("<2sIHHI", b"BM", file_size, 0, 0, offset))
        f.write(struct.pack("<IIIHHIIIIII", 40, w, h, 1, 8, 0, img_size, 2835, 2835, 256, ncolors))
        for i in range(256):
            r, g, b = palette[i] if i < ncolors else (0, 0, 0)
            f.write(struct.pack("<BBBB", b, g, r, 0))
        for y in range(h - 1, -1, -1):
            row = bytearray(row_bytes)
            start = y * w
            row[0:w] = indices[start:start + w]
            f.write(row)


class Canvas:
    def __init__(self, w, h, fill=None):
        self.w = w
        self.h = h
        self.px = [fill] * (w * h)

    def set(self, x, y, color):
        ix, iy = int(x), int(y)
        if 0 <= ix < self.w and 0 <= iy < self.h:
            self.px[iy * self.w + ix] = color

    def get(self, x, y):
        ix, iy = int(x), int(y)
        if 0 <= ix < self.w and 0 <= iy < self.h:
            return self.px[iy * self.w + ix]
        return None

    def rect(self, x, y, w, h, color):
        for dy in range(h):
            for dx in range(w):
                self.set(x + dx, y + dy, color)

    def hline(self, x, y, length, color):
        for dx in range(length):
            self.set(x + dx, y, color)

    def vline(self, x, y, length, color):
        for dy in range(length):
            self.set(x, y + dy, color)

    def circle(self, cx, cy, r, color):
        r2 = r * r
        for y in range(int(cy - r) - 1, int(cy + r) + 2):
            for x in range(int(cx - r) - 1, int(cx + r) + 2):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r2:
                    self.set(x, y, color)

    def stamp_ascii(self, ox, oy, rows, cmap):
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch in cmap and cmap[ch] is not None:
                    self.set(ox + x, oy + y, cmap[ch])


def lerp_color(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


BAYER_2X2 = ((0.0, 0.5), (0.75, 0.25))


def generate_sky(filename, stops, moon_pos, moon_color, halo_color, seed):
    rng = random.Random(seed)
    c = Canvas(128, 128, (0, 0, 0))
    for y in range(128):
        t = y / 127.0
        # Find stop segment
        seg_col = stops[-1][1]
        for i in range(len(stops) - 1):
            t0, col0 = stops[i]
            t1, col1 = stops[i + 1]
            if t0 <= t <= t1:
                local = (t - t0) / max(1e-6, (t1 - t0))
                for x in range(128):
                    dither = (BAYER_2X2[y & 1][x & 1] - 0.375) * 0.08
                    c.set(x, y, lerp_color(col0, col1, local + dither))
                break
        else:
            for x in range(128):
                c.set(x, y, seg_col)

    # Pixel stars in upper sky
    for _ in range(38):
        sx = rng.randint(2, 125)
        sy = rng.randint(14, 72)
        bright = rng.choice([(190, 210, 255), (255, 245, 210), (150, 175, 225)])
        c.set(sx, sy, bright)
        if rng.random() < 0.2:
            dim = tuple(v // 2 for v in bright)
            c.set(sx - 1, sy, dim)
            c.set(sx + 1, sy, dim)
            c.set(sx, sy - 1, dim)
            c.set(sx, sy + 1, dim)

    # Soft moon halo & crisp pixel moon
    mx, my = moon_pos
    for y in range(my - 18, my + 19):
        for x in range(mx - 18, mx + 19):
            d = math.hypot(x - mx, y - my)
            if 8.5 < d < 16.5 and 0 <= x < 128 and 0 <= y < 128:
                base = c.get(x, y)
                strength = (1.0 - (d - 8.5) / 8.0) * 0.35
                c.set(x, y, lerp_color(base, halo_color, strength))
    c.circle(mx, my, 8.2, moon_color)
    # Subtle craters on moon
    crater = lerp_color(moon_color, halo_color, 0.35)
    c.circle(mx - 3, my - 2, 2.0, crater)
    c.circle(mx + 2, my + 2, 1.5, crater)
    c.set(mx + 3, my - 3, crater)

    # Subtle drifting twilight cloud streaks
    cloud_col = lerp_color(stops[1][1], stops[2][1], 0.55)
    cloud_hi = lerp_color(cloud_col, (255, 220, 200), 0.22)
    for cx, cy, cw in [(22, 42, 26), (76, 54, 30), (10, 66, 22), (96, 36, 20)]:
        c.hline(cx + 3, cy, cw - 6, cloud_hi)
        c.hline(cx, cy + 1, cw, cloud_col)
        c.hline(cx + 2, cy + 2, cw - 4, cloud_col)

    write_bmp_16bit_565(os.path.join(ASSETS_DIR, filename), 128, 128, c.px)


def generate_parallax_far():
    """Seamless 128x56 distant city skyline silhouettes with tiny lit windows."""
    c = Canvas(128, 56, None)
    sil = (22, 22, 46)
    sil_hi = (34, 34, 68)
    win_y = (232, 200, 110)
    win_c = (100, 205, 235)
    win_dim = (72, 66, 108)

    buildings = [
        (0, 14, 18), (16, 26, 14), (28, 8, 16), (42, 20, 18),
        (58, 12, 14), (70, 24, 16), (84, 6, 18), (100, 18, 14), (112, 10, 16),
    ]
    rng = random.Random(101)
    for bx, top, bw in buildings:
        c.rect(bx, top, bw, 56 - top, sil)
        c.hline(bx, top, bw, sil_hi)
        c.vline(bx, top, 56 - top, sil_hi)
        # Spire / stepped crown on tall towers
        if top <= 14:
            mid = bx + bw // 2
            c.rect(bx + 3, top - 3, bw - 6, 3, sil)
            c.vline(mid, max(0, top - 8), 5, sil_hi)
            if top <= 8:
                c.set(mid, max(0, top - 8), (255, 160, 80))
        # Tiny windows
        for wy in range(top + 3, 52, 4):
            for wx in range(bx + 2, bx + bw - 2, 3):
                r = rng.random()
                if r < 0.25:
                    c.set(wx, wy, win_y)
                elif r < 0.36:
                    c.set(wx, wy, win_c)
                elif r < 0.55:
                    c.set(wx, wy, win_dim)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "bg_far.bmp"), 128, 56, c.px)


def generate_parallax_mid():
    """Seamless 128x64 midground skyscrapers with window grids & neon trims."""
    c = Canvas(128, 64, None)
    body = (30, 32, 60)
    shade = (22, 24, 48)
    edge = (54, 60, 98)
    win_warm = (245, 205, 108)
    win_cool = (96, 224, 248)
    win_off = (42, 46, 78)
    neon_c = (60, 235, 255)
    neon_p = (245, 96, 188)

    buildings = [
        (0, 16, 22, neon_c),
        (20, 28, 18, None),
        (36, 10, 24, neon_p),
        (58, 22, 20, None),
        (76, 14, 22, neon_c),
        (96, 26, 16, None),
        (110, 12, 18, neon_p),
    ]
    rng = random.Random(202)
    for bx, top, bw, neon in buildings:
        c.rect(bx, top, bw, 64 - top, body)
        c.rect(bx + bw - 4, top, 4, 64 - top, shade)
        c.hline(bx, top, bw, edge)
        c.vline(bx, top, 64 - top, edge)
        if neon:
            c.hline(bx + 2, top + 2, bw - 5, neon)
        # Water tank / rooftop box silhouette on some
        if bw >= 22:
            c.rect(bx + 4, top - 4, 6, 4, shade)
            c.hline(bx + 4, top - 4, 6, edge)
        # Windows 2x2
        for wy in range(top + 6, 60, 5):
            for wx in range(bx + 3, bx + bw - 5, 4):
                r = rng.random()
                col = win_off
                if r < 0.24:
                    col = win_warm
                elif r < 0.36:
                    col = win_cool
                c.rect(wx, wy, 2, 3, col)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "bg_mid.bmp"), 128, 64, c.px)


def _fill_polygon(c, points, color):
    """Fill a small polygon with deterministic integer scanlines."""
    min_y = max(0, int(min(y for _x, y in points)))
    max_y = min(c.h - 1, int(max(y for _x, y in points)))
    for y in range(min_y, max_y + 1):
        hits = []
        for i, (x1, y1) in enumerate(points):
            x2, y2 = points[(i + 1) % len(points)]
            if y1 == y2 or y < min(y1, y2) or y >= max(y1, y2):
                continue
            hits.append(x1 + (y - y1) * (x2 - x1) / float(y2 - y1))
        hits.sort()
        for i in range(0, len(hits) - 1, 2):
            for x in range(max(0, int(math.ceil(hits[i]))), min(c.w, int(math.floor(hits[i + 1])) + 1)):
                c.set(x, y, color)


def _draw_pine(c, cx, base, width, height, colors, trunk=True):
    """Layered pixel fir; x may extend outside the tile for seamless repeats."""
    half = width // 2
    _fill_polygon(c, [(cx, base - height), (cx - half, base), (cx + half, base)], colors[0])
    for branch in range(3):
        y = base - 5 - branch * max(4, height // 4)
        span = max(2, half - branch * 3)
        _fill_polygon(c, [(cx, y - max(3, height // 5)), (cx - span, y), (cx + span, y)], colors[1 + (branch % 2)])
        c.hline(cx - span + 2, y - 1, max(1, span * 2 - 4), colors[-1])
    if trunk:
        c.rect(cx - 1, base - 4, 3, 4, colors[0])


def _draw_volcano(c, cx, base, width, height, rock, edge, lava, snow=None):
    """Angular cone with a notched crater and visible hot/cold seams."""
    half = width // 2
    rim_y = base - height
    points = [
        (cx - half, base), (cx - width * 0.34, base - height * 0.40),
        (cx - width * 0.20, rim_y + 6), (cx - 7, rim_y + 2),
        (cx - 4, rim_y + 6), (cx + 4, rim_y + 6),
        (cx + 8, rim_y), (cx + width * 0.20, rim_y + 8),
        (cx + width * 0.34, base - height * 0.38), (cx + half, base),
    ]
    _fill_polygon(c, points, rock)
    _fill_polygon(c, [(cx - half, base), (cx - width * 0.32, base - height * 0.40),
                      (cx - 7, rim_y + 2), (cx - 4, rim_y + 6), (cx - 1, rim_y + 7),
                      (cx - width * 0.12, base)], edge)
    # Molten river spills from the crater down the near slope.
    for step in range(max(4, height // 5)):
        y = rim_y + 8 + step * 4
        x = int(cx + 4 + step * 2)
        c.hline(x, y, max(2, 5 - step // 3), lava if step % 3 else edge)
    c.hline(cx - 7, rim_y + 5, 12, lava)
    if snow:
        _fill_polygon(c, [(cx - 10, rim_y + 7), (cx - 5, rim_y + 3),
                          (cx - 2, rim_y + 7), (cx + 3, rim_y + 4),
                          (cx + 8, rim_y + 8)], snow)


def _draw_ice_peak(c, cx, base, width, height, rock, shadow, snow, glacier):
    """Faceted alpine peak with bright cap and blue glacier faces."""
    half = width // 2
    peak = base - height
    _fill_polygon(c, [(cx - half, base), (cx - 8, peak + 16), (cx, peak),
                      (cx + 8, peak + 13), (cx + half, base)], rock)
    _fill_polygon(c, [(cx - 8, peak + 16), (cx, peak), (cx + 8, peak + 13),
                      (cx + 3, peak + 11), (cx, peak + 7), (cx - 3, peak + 12)], snow)
    _fill_polygon(c, [(cx - 7, peak + 17), (cx - 1, peak + 9),
                      (cx + 1, base - 8), (cx - 17, base)], glacier)
    _fill_polygon(c, [(cx + 6, peak + 16), (cx + half - 4, base),
                      (cx + 13, base), (cx + 2, peak + 13)], shadow)
    c.vline(cx - 3, peak + 20, max(1, height // 3), snow)
    c.vline(cx + 4, peak + 24, max(1, height // 4), glacier)


def generate_themed_parallax():
    """Theme-matched transparent skyline layers for forest, volcano and ice worlds."""
    # Forest distance: layered fir canopies and trunks instead of any rooftops.
    c = Canvas(128, 56, None)
    far_palettes = [
        ((14, 38, 32), (24, 66, 44), (32, 82, 48), (52, 104, 58)),
        ((12, 32, 30), (20, 54, 42), (30, 76, 52), (42, 90, 54)),
    ]
    for i, base_x in enumerate(range(0, 128, 16)):
        for cx in (base_x - 128, base_x, base_x + 128):
            palette = far_palettes[i % len(far_palettes)]
            _draw_pine(c, cx, 56, 18 + (i % 3) * 3, 24 + (i % 4) * 5, palette, trunk=False)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "bg_forest_far.bmp"), 128, 56, c.px)

    # Forest midground: broadleaf crowns, branching limbs, and hanging vines.
    c = Canvas(128, 64, None)
    leaf_dark, leaf_mid, leaf_light, trunk = (20, 58, 34), (34, 102, 48), (72, 142, 62), (66, 48, 32)
    for i, base_x in enumerate((0, 32, 64, 96, 128)):
        cx = base_x + (i % 2) * 5
        for shift in (-128, 0, 128):
            x = cx + shift
            top = 10 + (i % 3) * 4
            c.rect(x - 2, top + 15, 5, 64 - (top + 15), trunk)
            c.vline(x, top + 17, 64 - (top + 17), (92, 62, 36))
            for ox, oy, radius, col in [
                (-10, 13, 10, leaf_dark), (0, 8, 13, leaf_mid), (11, 13, 10, leaf_dark),
                (-5, 18, 9, leaf_mid), (7, 18, 9, leaf_mid), (1, 4, 5, leaf_light),
            ]:
                c.circle(x + ox, top + oy, radius, col)
            c.hline(x - 12, top + 24, 6, leaf_light)
            c.hline(x + 6, top + 27, 5, leaf_light)
            c.vline(x - 9, top + 24, 5, leaf_dark)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "bg_forest_mid.bmp"), 128, 64, c.px)

    # Volcanic distance: overlapping dark cones, crater notches, lava vents and smoke.
    c = Canvas(128, 56, None)
    for cx, width, height, rock, edge in [
        (0, 76, 48, (48, 28, 36), (72, 38, 38)),
        (64, 66, 40, (38, 26, 34), (58, 34, 38)),
        (128, 76, 48, (48, 28, 36), (72, 38, 38)),
    ]:
        for shift in (-128, 0, 128):
            x = cx + shift
            if -40 <= x <= 168:
                _draw_volcano(c, x, 56, width, height, rock, edge, (242, 92, 24))
    # Pixel smoke puffs float above both crater shapes.
    for cx, cy in ((2, 2), (65, 7), (126, 2)):
        for shift in (-128, 0, 128):
            x = cx + shift
            c.circle(x, cy, 3, (78, 48, 52))
            c.circle(x + 4, cy - 2, 2, (102, 60, 54))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "bg_lava_far.bmp"), 128, 56, c.px)

    # Volcanic midground: near black basalt slopes with bright exposed magma seams.
    c = Canvas(128, 64, None)
    for cx in (0, 64, 128):
        for shift in (-128, 0, 128):
            x = cx + shift
            if -48 <= x <= 176:
                _draw_volcano(c, x, 64, 92, 58 if cx % 128 == 0 else 48,
                              (30, 24, 32), (62, 34, 36), (255, 114, 26), snow=None)
                c.vline(x + 4, 24, 12, (255, 188, 48))
                c.vline(x + 5, 27, 9, (255, 82, 18))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "bg_lava_mid.bmp"), 128, 64, c.px)

    # Ice distance: cold mountain silhouettes with white caps and blue glacier faces.
    c = Canvas(128, 56, None)
    for i, cx in enumerate((0, 48, 96, 128)):
        variant = 0 if cx == 128 else i
        for shift in (-128, 0, 128):
            x = cx + shift
            if -64 <= x <= 192:
                _draw_ice_peak(c, x, 56, 78 if variant % 2 == 0 else 66,
                               50 if variant % 2 == 0 else 40,
                               (38, 70, 106), (28, 54, 86), (224, 246, 255), (82, 160, 204))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "bg_ice_far.bmp"), 128, 56, c.px)

    # Ice midground: closer glacier walls with broken ridges, blue ice and crevasses.
    c = Canvas(128, 64, None)
    for i, cx in enumerate((0, 42, 84, 128)):
        variant = 0 if cx == 128 else i
        for shift in (-128, 0, 128):
            x = cx + shift
            if -68 <= x <= 196:
                _draw_ice_peak(c, x, 64, 94 if variant % 2 == 0 else 76,
                               58 if variant % 2 == 0 else 50,
                               (44, 100, 148), (28, 68, 112), (232, 250, 255), (104, 198, 232))
                c.vline(x - 12, 38, 12, (178, 232, 248))
                c.vline(x + 14, 42, 10, (36, 92, 142))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "bg_ice_mid.bmp"), 128, 64, c.px)


def generate_rooftop_tiles():
    """Three distinct 32x64 playable building facade tiles with crisp roof parapets."""
    # 1) Brick Brownstone
    c = Canvas(32, 64, (58, 40, 48))
    # Crisp walkable concrete parapet cap (top 5 rows)
    c.hline(0, 0, 32, (200, 214, 232))  # bright rooftop rim
    c.hline(0, 1, 32, (148, 162, 186))
    c.hline(0, 2, 32, (98, 108, 132))
    c.hline(0, 3, 32, (40, 30, 38))     # sharp ledge shadow
    # Brick courses
    for y in range(4, 64):
        if y % 4 == 0:
            c.hline(0, y, 32, (46, 31, 38))
        else:
            off = 4 if ((y // 4) % 2) else 0
            for x in range(off, 32, 8):
                c.set(x, y, (46, 31, 38))
            if (y % 4) == 1:
                for x in range(0, 32, 4):
                    c.set(x, y, (72, 50, 58))
    # Lit & dark windows
    rng = random.Random(301)
    for row_y in (9, 23, 37, 51):
        for col_x in (4, 18):
            c.rect(col_x - 1, row_y - 1, 10, 11, (32, 24, 32))
            c.hline(col_x - 1, row_y + 10, 10, (120, 128, 148))  # window sill
            lit = rng.random() < 0.6
            if lit:
                c.rect(col_x, row_y, 8, 9, (242, 196, 98))
                c.rect(col_x, row_y, 8, 3, (255, 228, 148))
                c.vline(col_x + 4, row_y, 9, (92, 68, 52))
                c.hline(col_x, row_y + 4, 8, (92, 68, 52))
            else:
                c.rect(col_x, row_y, 8, 9, (34, 42, 66))
                c.vline(col_x + 4, row_y, 9, (22, 26, 42))
                c.hline(col_x, row_y + 4, 8, (22, 26, 42))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "roof_brick.bmp"), 32, 64, c.px, transparent_key=False)

    # 2) Glass Corporate Tower
    c = Canvas(32, 64, (36, 52, 82))
    c.hline(0, 0, 32, (164, 238, 255))  # bright cyan-steel parapet
    c.hline(0, 1, 32, (108, 178, 212))
    c.hline(0, 2, 32, (62, 102, 142))
    c.hline(0, 3, 32, (24, 34, 56))
    for y in range(4, 64, 12):
        c.rect(0, y, 32, 3, (44, 54, 78))
        c.hline(0, y, 32, (74, 92, 124))
        # Glass ribbon
        for gx in range(2, 30, 7):
            c.rect(gx, y + 3, 5, 8, (48, 86, 126))
            c.vline(gx, y + 3, 8, (76, 134, 178))
            if ((y // 12) + gx) % 3 == 0:
                c.rect(gx + 1, y + 4, 3, 5, (144, 238, 255))
            # Diagonal specular glint
            c.set(gx + 1, y + 4, (200, 250, 255))
            c.set(gx + 2, y + 5, (160, 232, 250))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "roof_glass.bmp"), 32, 64, c.px, transparent_key=False)

    # 3) Industrial Steel Tower
    c = Canvas(32, 64, (50, 56, 72))
    c.hline(0, 0, 32, (230, 224, 198))  # crisp industrial roof rim
    c.hline(0, 1, 32, (168, 166, 154))
    c.hline(0, 2, 32, (98, 104, 118))
    c.hline(0, 3, 32, (32, 36, 48))
    # Hazard yellow-black accent band
    for x in range(32):
        col = (224, 176, 48) if ((x // 4) % 2 == 0) else (36, 38, 48)
        c.set(x, 5, col)
        c.set(x, 6, col)
    # Riveted panels & teal vents
    for y in range(10, 64, 14):
        c.hline(0, y, 32, (36, 40, 54))
        c.hline(0, y + 1, 32, (70, 78, 98))
        for vx in (4, 18):
            c.rect(vx, y + 3, 10, 8, (30, 36, 48))
            for sy in range(y + 4, y + 10, 2):
                c.hline(vx + 1, sy, 8, (88, 188, 196) if (y == 10 or y == 38) else (62, 74, 92))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "roof_steel.bmp"), 32, 64, c.px, transparent_key=False)


def generate_props():
    """Rooftop city props: AC unit, water tower, neon billboard, antenna, extraction beacon."""
    # 1) AC Unit (16x10) - also walkable elevated platform!
    c = Canvas(16, 10, None)
    c.rect(1, 1, 14, 9, (118, 130, 150))
    c.hline(1, 0, 14, (206, 220, 238))  # bright walkable top
    c.hline(0, 1, 16, (164, 178, 198))
    c.rect(12, 2, 3, 8, (76, 86, 104))
    c.rect(3, 3, 7, 5, (36, 42, 56))    # fan recess
    c.hline(4, 4, 5, (72, 84, 102))
    c.hline(4, 6, 5, (72, 84, 102))
    c.set(13, 3, (64, 240, 170))        # green power LED
    c.rect(2, 9, 2, 1, (48, 54, 68))    # feet
    c.rect(12, 9, 2, 1, (48, 54, 68))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "prop_ac.bmp"), 16, 10, c.px)

    # 2) Water Tower (20x28)
    c = Canvas(20, 28, None)
    # Steel legs
    for lx in (4, 9, 14):
        c.vline(lx, 18, 10, (78, 86, 108))
    c.hline(4, 22, 11, (64, 72, 94))
    c.hline(4, 25, 11, (64, 72, 94))
    # Wooden tank barrel
    c.rect(3, 7, 14, 11, (132, 86, 58))
    for bx in (5, 8, 11, 14):
        c.vline(bx, 7, 11, (98, 62, 42))
    c.rect(14, 7, 3, 11, (86, 54, 36))
    # Steel hoops
    c.hline(3, 9, 14, (64, 72, 90))
    c.hline(3, 14, 14, (64, 72, 90))
    c.hline(2, 17, 16, (108, 118, 138))
    # Conical roof
    for i in range(6):
        c.hline(2 + i, 6 - i, 16 - 2 * i, (96, 108, 132) if i < 5 else (170, 184, 208))
    c.vline(9, 0, 2, (190, 204, 226))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "prop_watertower.bmp"), 20, 28, c.px)

    # 3) Neon Sign (22x14)
    c = Canvas(22, 14, None)
    # Support poles
    c.vline(4, 10, 4, (74, 82, 102))
    c.vline(17, 10, 4, (74, 82, 102))
    # Sign frame
    c.rect(1, 1, 20, 10, (24, 20, 44))
    c.hline(1, 1, 20, (56, 232, 255))
    c.hline(1, 10, 20, (56, 232, 255))
    c.vline(1, 1, 10, (56, 232, 255))
    c.vline(20, 1, 10, (56, 232, 255))
    # Glowing cyberpunk wave / glyph bars inside
    pink = (255, 84, 184)
    gold = (255, 220, 76)
    c.rect(4, 3, 3, 5, pink)
    c.set(5, 4, (24, 20, 44))
    c.set(5, 6, (24, 20, 44))
    c.rect(9, 3, 2, 5, gold)
    c.hline(9, 5, 4, gold)
    c.rect(14, 3, 4, 2, pink)
    c.rect(14, 6, 4, 2, (84, 245, 255))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "prop_neon.bmp"), 22, 14, c.px)

    # 4) Antenna Spire (10x22)
    c = Canvas(10, 22, None)
    c.vline(5, 3, 19, (124, 138, 162))
    c.hline(2, 18, 7, (84, 96, 118))
    c.hline(3, 14, 5, (104, 116, 138))
    c.hline(1, 9, 9, (150, 164, 188))
    c.hline(3, 6, 5, (150, 164, 188))
    # Glowing amber aviation beacon tip
    c.rect(4, 1, 3, 3, (255, 190, 56))
    c.set(5, 2, (255, 248, 200))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "prop_antenna.bmp"), 10, 22, c.px)

    # 5) Extraction Beacon (18x26)
    c = Canvas(18, 26, None)
    # Holographic light beam rising up
    for y in range(0, 21):
        c.rect(6, y, 6, 1, (56, 224, 255) if (y % 2 == 0) else (120, 245, 255))
        c.rect(8, y, 2, 1, (235, 255, 255))
    # Base pad
    c.rect(1, 21, 16, 5, (64, 76, 102))
    c.hline(2, 21, 14, (255, 220, 76))
    c.hline(3, 22, 12, (88, 240, 255))
    c.rect(0, 24, 18, 2, (112, 126, 152))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "prop_beacon.bmp"), 18, 26, c.px)


def generate_player():
    """6-frame 16x16 cyberpunk rooftop runner spritesheet (96x16)."""
    c = Canvas(96, 16, None)
    cmap = {
        ".": None,
        "K": (18, 20, 32),      # crisp dark outline
        "H": (42, 54, 88),      # helmet / hood dark blue
        "h": (78, 98, 142),     # helmet highlight
        "V": (52, 248, 255),    # glowing cyan visor
        "v": (200, 255, 255),   # visor specular
        "S": (255, 192, 52),    # gold scarf
        "s": (210, 126, 36),    # scarf shadow
        "W": (228, 236, 248),   # crisp white/silver jacket
        "J": (132, 152, 186),   # jacket mid-tone
        "B": (46, 58, 92),      # tactical vest/pants
        "P": (32, 40, 66),      # dark pants shade
        "F": (244, 246, 255),   # sneaker bright
        "G": (82, 220, 240),    # glove/trim
    }

    frames = [
        # Frame 0: Idle ready stance
        [
            ".....KKKKKK.....",
            "....KhhHHHHK....",
            "....KHHVVvVK....",
            "....KHHVVVVK....",
            "...KssSSSSK.....",
            "..KsSKWWWWJK....",
            "..K.KWWBBWWK....",
            "....KWWBBWWK....",
            "....KJJBBJGK....",
            ".....KBBBBK.....",
            ".....KBPBPK.....",
            ".....KBK.KBK....",
            ".....KPK.KPK....",
            ".....KFK.KFK....",
            "....KFFK.KFFK...",
            "....KKKK.KKKK...",
        ],
        # Frame 1: Run stride A
        [
            ".....KKKKKK.....",
            "....KhhHHHHK....",
            "....KHHVVvVK....",
            "....KHHVVVVK....",
            "..KssSSSSSK.....",
            ".KsSKWWWWJK.....",
            ".K..KWWBBWWK....",
            "....KWWBBWWK....",
            ".....KJJBJGK....",
            ".....KBBBBK.....",
            "....KBP..PBK....",
            "...KPK....KBK...",
            "..KFK......KPK..",
            "..KFK......KFFK.",
            "..KKK.......KKK.",
            "................",
        ],
        # Frame 2: Run passing (slightly elevated)
        [
            ".....KKKKKK.....",
            "....KhhHHHHK....",
            "....KHHVVvVK....",
            "....KHHVVVVK....",
            "...KssSSSSK.....",
            "..KsSKWWWWJK....",
            "....KWWBBWWK....",
            "....KWWBBWWK....",
            ".....KJJBGK.....",
            ".....KBBBBK.....",
            ".....KBBPPK.....",
            ".....KPKBK......",
            ".....KFKFK......",
            ".....KFFKK......",
            ".....KKKK.......",
            "................",
        ],
        # Frame 3: Run stride B
        [
            ".....KKKKKK.....",
            "....KhhHHHHK....",
            "....KHHVVvVK....",
            "....KHHVVVVK....",
            "..KsssSSSSK.....",
            ".KssKWWWWJK.....",
            "....KWWBBWWK....",
            "....KWWBBWWK....",
            ".....KJJBJGK....",
            ".....KBBBBK.....",
            "....KPB..BPK....",
            "...KBK....KPK...",
            "...KPK....KFK...",
            "..KFFK....KFK...",
            "..KKK.....KKK...",
            "................",
        ],
        # Frame 4: Jump upward (tucked athletic leap)
        [
            ".....KKKKKK.....",
            "....KhhHHHHK....",
            "....KHHVVvVK....",
            "....KHHVVVVK....",
            "...KssSSSSK.....",
            "..KsSKWWWWJK....",
            "..K.KWWBBWWK....",
            ".K..KWWBBWGK....",
            "....KJJBBBK.....",
            "....KBBBBBPK....",
            "...KPK..KBBK....",
            "...KFK..KFFK....",
            "...KKK..KKKK....",
            "................",
            "................",
            "................",
        ],
        # Frame 5: Fall downward (scarf trailing up, feet ready)
        [
            "..KK.KKKKKK.....",
            ".KsSKhhHHHHK....",
            "..KsKHHVVvVK....",
            "...KKHHVVVVK....",
            "....KSSSSSK.....",
            "....KWWWWJK.....",
            "....KWWBBWWK....",
            "....KWWBBWWK....",
            "....KJJBBJGK....",
            ".....KBBBBK.....",
            "....KBK..KBK....",
            "....KPK..KPK....",
            "....KFK..KFK....",
            "...KFFK..KFFK...",
            "...KKKK..KKKK...",
            "................",
        ],
    ]

    for i, frows in enumerate(frames):
        c.stamp_ascii(i * 16, 0, frows, cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "player.bmp"), 96, 16, c.px)


def generate_guns():
    """5 unmistakably distinct 16x8 pixel-art weapons (facing right)."""
    # 1) PULSE PISTOL — sleek silver/white slide + cyan energy strip + compact profile
    c = Canvas(16, 8, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "W": (236, 242, 252),   # chrome top slide
        "S": (152, 166, 188),   # silver frame
        "D": (64, 74, 96),      # grip
        "C": (48, 242, 255),    # bright cyan pulse core
    }
    c.stamp_ascii(0, 0, [
        "................",
        "...KKKKKKKKK....",
        "..KWWWWWWWWWK...",
        "..KSCCCCSSSK....",
        "..KDDKKKKKK.....",
        "..KDDK..........",
        "..KKKK..........",
        "................",
    ], cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "gun_pistol.bmp"), 16, 8, c.px)

    # 2) NEON SMG — bright steel/gunmetal body, neon LIME-GREEN top capacitor & distinct long vertical mag!
    c = Canvas(16, 8, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "D": (88, 100, 124),    # readable slate-gunmetal
        "M": (156, 172, 198),   # bright metallic edge
        "G": (72, 255, 112),    # neon lime-green coil
        "g": (36, 196, 84),     # green shade
    }
    c.stamp_ascii(0, 0, [
        "..KKKKKKKKKK....",
        ".KMGGGGGGMMKKK..",
        ".KMDggggMMMMDDK.",
        ".KDDDDDDDDDKKK..",
        ".KDDKKKDDK......",
        ".KDDK..KMK......",
        ".KKK...KDK......",
        ".......KKK......",
    ], cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "gun_smg.bmp"), 16, 8, c.px)

    # 3) FLAK SHOTGUN — chunky heavy scattergun with warm wood/amber stock & dual thick barrels!
    c = Canvas(16, 8, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "S": (146, 158, 178),   # steel top barrel
        "D": (74, 82, 102),     # dark steel
        "W": (224, 134, 54),    # warm wood/amber stock & pump
        "w": (162, 86, 32),     # wood shadow
        "O": (255, 206, 72),    # hot amber barrel vent
    }
    c.stamp_ascii(0, 0, [
        "................",
        "....KKKKKKKKKKK.",
        ".KKKSSSSOSOSSSK.",
        "KWWKDDDDDDDDDDK.",
        "KwwWKKWWWWWWKK..",
        "KwwwKKwwwwwwK...",
        ".KKKK.KKKKKK....",
        "................",
    ], cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "gun_shotgun.bmp"), 16, 8, c.px)

    # 4) PLASMA RIFLE — bulky futuristic cobalt rifle with glowing MAGENTA-VIOLET energy orb & split prongs!
    c = Canvas(16, 8, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "B": (66, 98, 178),     # cobalt armor
        "b": (42, 62, 122),     # dark cobalt
        "P": (212, 72, 255),    # plasma purple-magenta
        "p": (255, 196, 255),   # plasma core bright white-pink
        "C": (96, 224, 255),    # emitter prongs
    }
    c.stamp_ascii(0, 0, [
        "..KKKKKKKKKKKK..",
        ".KBBBBBPPBBBBKK.",
        "KBBbPPppPPbbCCCK",
        "KbbbPPppPPbbKKK.",
        "KbbBBBBPPBBBCCCK",
        ".KKKbbKKKKKKK...",
        "...KbbK.........",
        "...KKKK.........",
    ], cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "gun_plasma.bmp"), 16, 8, c.px)

    # 5) ION RAILGUN — full 16px long sleek white/silver twin-rail sniper cannon with glowing ice-blue rings & scope!
    c = Canvas(16, 8, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "W": (236, 244, 255),   # crisp white composite
        "S": (140, 156, 182),   # steel rail
        "B": (40, 178, 255),    # glowing cobalt-blue coil
        "I": (180, 248, 255),   # bright ice-blue core
        "D": (54, 66, 92),      # grip
    }
    c.stamp_ascii(0, 0, [
        "...KKKKKK.......",
        "..KBBWWBBKKKKKKK",
        "KKWWWWWIBWIBWIBK",
        "KWWWWWWIIIIIIIIK",
        "KSSSSSSIBWIBWIBK",
        ".KKKDDKKKKKKKKKK",
        "...KDDK.........",
        "...KKKK.........",
    ], cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "gun_railgun.bmp"), 16, 8, c.px)


def generate_enemies():
    """5 distinct robotic enemies (100% mechanical, zero blood!)."""
    # 1) SCOUT BOT (2 frames of 14x14 = 28x14) — wheeled patrol robot with amber visor
    c = Canvas(28, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "T": (84, 148, 142),    # teal-olive armor
        "t": (50, 96, 96),      # armor shadow
        "H": (152, 214, 206),   # top highlight
        "A": (255, 198, 52),    # amber visor glow
        "a": (255, 245, 180),   # visor center
        "G": (96, 106, 126),    # metal treads/arm
        "D": (42, 48, 64),      # tread dark
    }
    f0 = [
        ".....KKKK.....",
        "....KHHHHK....",
        "...KTTTTTTK...",
        "..KTTAAaaTTK..",
        "..KTTAAAATTK..",
        "..KttttttttK..",
        ".KKTTGGGGTTK..",
        ".KGGtTTTTttK..",
        "..KKttttttK...",
        "...KGGGGGGK...",
        "..KGDGDGDGDK..",
        "..KDGDGDGDGK..",
        "...KKKKKKKK...",
        "..............",
    ]
    f1 = [
        ".....KKKK.....",
        "....KHHHHK....",
        "...KTTTTTTK...",
        "..KTTaaAATTK..",
        "..KTTAAAATTK..",
        "..KttttttttK..",
        ".KKTTGGGGTTK..",
        ".KGGtTTTTttK..",
        "..KKttttttK...",
        "...KGGGGGGK...",
        "..KDGDGDGDGK..",
        "..KGDGDGDGDK..",
        "...KKKKKKKK...",
        "..............",
    ]
    c.stamp_ascii(0, 0, f0, cmap)
    c.stamp_ascii(14, 0, f1, cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_scout.bmp"), 28, 14, c.px)

    # 2) HOVER DRONE (2 frames of 14x12 = 28x12) — floating sky-drone with spinning rotor & cyan optic
    c = Canvas(28, 12, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "R": (196, 214, 236),   # spinning rotor
        "B": (74, 114, 174),    # slate-blue hull
        "b": (44, 68, 116),     # hull shade
        "L": (132, 182, 236),   # hull sheen
        "C": (48, 245, 255),    # optic eye
        "W": (240, 255, 255),   # optic glint
        "F": (255, 198, 56),    # hover thruster flame
    }
    d0 = [
        ".RRRRRRRRRRRR.",
        "......KK......",
        "...KKLLLLKK...",
        "..KLLBBBBBBK..",
        ".KLBBCWCCBBbK.",
        ".KBBBCWCCBBbK.",
        ".KBBBBBBBBbbK.",
        "..KbbbbbbbbK..",
        "...KKKKKKKK...",
        ".....KFFK.....",
        "......FF......",
        "..............",
    ]
    d1 = [
        "....RRRRRR....",
        "......KK......",
        "...KKLLLLKK...",
        "..KLLBBBBBBK..",
        ".KLBBCCWCBBbK.",
        ".KBBBCCWCBBbK.",
        ".KBBBBBBBBbbK.",
        "..KbbbbbbbbK..",
        "...KKKKKKKK...",
        "......FF......",
        ".....FFFF.....",
        "......FF......",
    ]
    c.stamp_ascii(0, 0, d0, cmap)
    c.stamp_ascii(14, 0, d1, cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_drone.bmp"), 28, 12, c.px)

    # 3) HEAVY TURRET (2 frames of 16x14 = 32x14) — armored purple/steel gun turret (frame 1 = charge glow!)
    c = Canvas(32, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "P": (118, 78, 168),    # purple armor
        "p": (72, 46, 112),     # armor shade
        "L": (176, 142, 224),   # armor highlight
        "S": (136, 150, 174),   # cannon steel
        "D": (62, 70, 90),      # dark steel base
        "C": (52, 240, 255),    # idle cyan sensor
        "O": (255, 210, 62),    # charging gold telegraph
        "W": (255, 255, 220),   # charge core
    }
    t0 = [
        ".....KKKKKKK....",
        "....KLLLLLLLK...",
        "...KPPPPPPPPPK..",
        "KKKSPPCcPPPPpK..",
        "KSSSPPccPPPPpK..",
        "KKKSPPPPPPPppK..",
        "...KpppppppppK..",
        "....KKDDDDDKK...",
        "...KDDDDDDDDDK..",
        "..KDDKDDDDDKDDK.",
        "..KDK.KDDDK.KDK.",
        ".KDDK.KDDDK.KDDK",
        ".KKKK.KKKKK.KKKK",
        "................",
    ]
    t1 = [
        ".....KKKKKKK....",
        "....KLLLLLLLK...",
        "...KPPPPPPPPPK..",
        "KWWOPPWwPPPPpK..",
        "KOOOPPWwPPPPpK..",
        "KWWOPPPPPPPppK..",
        "...KpppppppppK..",
        "....KKDDDDDKK...",
        "...KDDDDDDDDDK..",
        "..KDDKDDDDDKDDK.",
        "..KDK.KDDDK.KDK.",
        ".KDDK.KDDDK.KDDK",
        ".KKKK.KKKKK.KKKK",
        "................",
    ]
    c.stamp_ascii(0, 0, t0, cmap)
    c.stamp_ascii(16, 0, t1, cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_turret.bmp"), 32, 14, c.px)

    # 4) HOPPER BOT (2 frames of 14x14 = 28x14) — spring-legged amber/graphite jumper bot
    c = Canvas(28, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "O": (244, 138, 42),    # bright industrial orange
        "o": (176, 86, 26),     # orange shade
        "Y": (255, 212, 92),    # highlight
        "G": (64, 72, 94),      # graphite frame
        "S": (184, 198, 220),   # steel spring
        "C": (56, 245, 255),    # visor / jump spark
    }
    h0 = [
        "..............",
        "..............",
        "...KKKKKKKK...",
        "..KYYYYYYYYK..",
        ".KYOOOOOOOOoK.",
        ".KOCCOOOOCCoK.",
        ".KOOOOOOOOooK.",
        "..KooooooooK..",
        "...KGGGGGGK...",
        "..KSSKKKKSSK..",
        "..K.KSSSSK.K..",
        ".KGGK....KGGK.",
        ".KKKK....KKKK.",
        "..............",
    ]
    h1 = [
        "...KKKKKKKK...",
        "..KYYYYYYYYK..",
        ".KYOOOOOOOOoK.",
        ".KOCCOOOOCCoK.",
        ".KOOOOOOOOooK.",
        "..KooooooooK..",
        "...KGGGGGGK...",
        "....KS..SK....",
        "...KS....SK...",
        "...K.S..S.K...",
        "..KGK.CC.KGK..",
        "..KKK.CC.KKK..",
        "..............",
        "..............",
    ]
    c.stamp_ascii(0, 0, h0, cmap)
    c.stamp_ascii(14, 0, h1, cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_hopper.bmp"), 28, 14, c.px)

    # 5) SKY SENTINEL BOSS (2 frames of 28x24 = 56x24) — armored hover-mech boss
    c = Canvas(56, 24, None)
    for fi in range(2):
        ox = fi * 28
        # Armor hull
        c.rect(ox + 5, 2, 18, 15, (64, 56, 108))
        c.rect(ox + 6, 3, 16, 13, (96, 82, 154))
        c.hline(ox + 6, 2, 16, (176, 164, 226))
        c.rect(ox + 4, 5, 20, 9, (74, 84, 118))
        c.rect(ox + 6, 6, 16, 7, (112, 126, 166))
        # Dark outline border
        c.hline(ox + 5, 1, 18, (18, 20, 32))
        c.hline(ox + 5, 17, 18, (18, 20, 32))
        c.vline(ox + 3, 5, 10, (18, 20, 32))
        c.vline(ox + 24, 5, 10, (18, 20, 32))
        # Dual shoulder cannons
        c.rect(ox + 0, 7, 5, 4, (150, 166, 192))
        c.rect(ox + 0, 8, 2, 2, (255, 210, 62) if fi == 1 else (52, 240, 255))
        c.rect(ox + 23, 7, 5, 4, (150, 166, 192))
        c.rect(ox + 26, 8, 2, 2, (255, 210, 62) if fi == 1 else (52, 240, 255))
        # Glowing central reactor core
        core_outer = (255, 196, 56) if fi == 1 else (52, 232, 255)
        core_inner = (255, 252, 220)
        c.rect(ox + 10, 7, 8, 5, (24, 28, 48))
        c.rect(ox + 11, 8, 6, 3, core_outer)
        c.rect(ox + 13, 8, 2, 3, core_inner)
        # Wing fins
        c.rect(ox + 2, 3, 3, 3, (124, 92, 186))
        c.rect(ox + 23, 3, 3, 3, (124, 92, 186))
        # Bottom hover thrusters (animated pulse)
        fl_h = 5 if fi == 0 else 3
        for tx in (7, 17):
            c.rect(ox + tx, 17, 4, 2, (54, 62, 86))
            c.rect(ox + tx + 1, 19, 2, fl_h, (60, 235, 255))
            c.set(ox + tx + 1, 19, (240, 255, 255))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_boss.bmp"), 56, 24, c.px)


def stamp_frames(c, frames, cmap, fw, fh, name):
    """Stamp a validated 2-frame spritesheet (frame0 at x=0, frame1 at x=fw)."""
    assert len(frames) == 2, f"{name}: expected 2 frames, got {len(frames)}"
    for fi, rows in enumerate(frames):
        assert len(rows) == fh, f"{name} frame {fi}: {len(rows)} rows != {fh}"
        for y, row in enumerate(rows):
            assert len(row) == fw, (
                f"{name} frame {fi} row {y}: len {len(row)} != {fw}: {row!r}"
            )
        c.stamp_ascii(fi * fw, 0, rows, cmap)


def generate_theme_enemies():
    """12 themed robotic enemies (4 per non-city theme), 2 frames each.

    Forest = tree/nature bots, Ice = cryo bots, Volcano = magma bots.
    All strictly mechanical/bloodless like the classic city set.
    """
    # ---------------------------------------------------------------- FOREST
    # 1) BARK WALKER (2 frames of 14x14 = 28x14) — moss-capped trunk patrol bot
    c = Canvas(28, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "M": (86, 168, 70),     # moss highlight
        "m": (44, 110, 46),     # moss shade
        "b": (142, 98, 58),     # bark plates
        "d": (98, 64, 38),      # bark shadow
        "G": (120, 240, 100),   # green visor glow
        "W": (230, 255, 215),   # visor glint
        "R": (140, 152, 170),   # steel joints (rogue security robot)
    }
    f0 = [
        "....KKKKKK....",
        "...KMMMMMMK...",
        "..KMbbbbbbmK..",
        "..KMbGGGGbmK..",
        "..KMbGWWGbmK..",
        "..KddddddddK..",
        ".RKdRRRRRRdKR.",
        ".KRRddddddRRK.",
        "..KddRRRRddK..",
        "...KRRRRRRK...",
        "..KRRKKKRRK...",
        ".KRK.....KRK..",
        ".KRRK...KRRK..",
        "..KKK.....KKK.",
    ]
    f1 = [
        "....KKKKKK....",
        "...KMMMMMMK...",
        "..KMbbbbbbmK..",
        "..KMbGGGGbmK..",
        "..KMbWWGGbmK..",
        "..KddddddddK..",
        ".RKdRRRRRRdKR.",
        ".KRRddddddRRK.",
        "..KddRRRRddK..",
        "...KRRRRRRK...",
        "..KRRKKKRRK...",
        "...KRK..KRK...",
        "..KRRK..KRRK..",
        "..KKK....KKK..",
    ]
    stamp_frames(c, [f0, f1], cmap, 14, 14, "enemy_bark")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_bark.bmp"), 28, 14, c.px)

    # 2) SPORE DRONE (2 frames of 14x12 = 28x12) — floating mushroom spotter
    c = Canvas(28, 12, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "P": (224, 110, 150),   # cap pink
        "p": (160, 70, 110),    # cap shade
        "S": (245, 225, 180),   # gills / spores cream
        "G": (140, 235, 110),   # spore-glow optic
        "C": (90, 105, 130),    # steel chassis
        "F": (255, 210, 90),    # thruster flame
    }
    f0 = [
        "..KKKKKKKKKK..",
        ".KPPPPPPPPPPK.",
        "KPPPPPPPPPPPPK",
        "KpPPSSPPSSpPPK",
        ".KpSSSSSSSSpK.",
        "..KKKKKKKKKK..",
        "...KCCCCCCK...",
        "..KCGGCCGGCK..",
        "..KCCCCCCCCK..",
        "...KKKKKKKK...",
        ".....KFFK.....",
        "......FF......",
    ]
    f1 = [
        "..KKKKKKKKKK..",
        ".KPPPPPPPPPPK.",
        "KPPPPPPPPPPPPK",
        "KpPPSSPPSSpPPK",
        ".KpSSSSSSSSpK.",
        "..KKKKKKKKKK..",
        "...KCCCCCCK...",
        "..KCCGGCCGCK..",
        "..KCCCCCCCCK..",
        "...KKKKKKKK...",
        "....KFFFFK....",
        ".....FFFF.....",
    ]
    stamp_frames(c, [f0, f1], cmap, 14, 12, "enemy_spore")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_spore.bmp"), 28, 12, c.px)

    # 3) THORN TURRET (2 frames of 16x14 = 32x14) — rooted bud cannon (frame1 = charge)
    c = Canvas(32, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "L": (140, 220, 110),   # leaf highlight
        "l": (70, 150, 60),     # leaf
        "d": (46, 104, 48),     # dark leaf
        "S": (120, 175, 90),    # stem
        "G": (130, 245, 110),   # bud glow idle
        "O": (255, 240, 130),   # charging gold
        "W": (255, 255, 235),   # charge core
        "R": (130, 142, 160),   # steel root plate
    }
    f0 = [
        ".....KKKKKK.....",
        "....KLLLLLLK....",
        "...KllllllllK...",
        "...KlGGGGGGlK...",
        "...KlGGWWGGlK...",
        "...KllllllllK...",
        "..KSSSSSSSSSSK..",
        ".KlSSSSSSSSSSlK.",
        "..KSSKSSSSKSSK..",
        "...KKDDDDDDKK...",
        "..KRRRRRRRRRRK..",
        ".KRKRRRRRRRRKRK.",
        ".KRK.RRRRRR.KRK.",
        ".KKK..KKKK..KKK.",
    ]
    f1 = [
        ".....KKKKKK.....",
        "....KLLLLLLK....",
        "...KllllllllK...",
        "...KlOOOOOOlK...",
        "...KlOOWWOOlK...",
        "...KllllllllK...",
        "..KSSSSSSSSSSK..",
        ".KlSSSSSSSSSSlK.",
        "..KSSKSSSSKSSK..",
        "...KKDDDDDDKK...",
        "..KRRRRRRRRRRK..",
        ".KRKRRRRRRRRKRK.",
        ".KRK.RRRRRR.KRK.",
        ".KKK..KKKK..KKK.",
    ]
    stamp_frames(c, [f0, f1], cmap, 16, 14, "enemy_thorn")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_thorn.bmp"), 32, 14, c.px)

    # 4) VINE HOPPER (2 frames of 14x14 = 28x14) — coiled seed-pod jumper
    c = Canvas(28, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "V": (96, 190, 80),     # vine highlight
        "v": (52, 130, 54),     # vine coil
        "G": (150, 240, 110),   # seed-glow eyes
        "W": (235, 255, 220),   # eye glint
        "B": (176, 130, 70),    # seed pod shell
        "S": (150, 160, 175),   # steel spring
    }
    f0 = [
        "..............",
        "..............",
        "...KKKKKKKK...",
        "..KVVVVVVVVK..",
        ".KVBBBBBBBBVK.",
        ".KVBGGWWGGBVK.",
        ".KVBBBBBBBBVK.",
        ".KvvvvvvvvvvK.",
        "..KvvvvvvvvK..",
        "...KSSKKSSK...",
        "..KSSK..KSSK..",
        ".K.KSSSSK.K...",
        ".KKK....KKK...",
        "..............",
    ]
    f1 = [
        "...KKKKKKKK...",
        "..KVVVVVVVVK..",
        ".KVBBBBBBBBVK.",
        ".KVBGGWWGGBVK.",
        ".KVBBBBBBBBVK.",
        ".KvvvvvvvvvvK.",
        "..KvvvvvvvvK..",
        "...KSSKKSSK...",
        "..KS......SK..",
        "..KS......SK..",
        ".KKSS....SSKK.",
        ".KK.....KK....",
        "..............",
        "..............",
    ]
    stamp_frames(c, [f0, f1], cmap, 14, 14, "enemy_vine")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_vine.bmp"), 28, 14, c.px)

    # ------------------------------------------------------------------ ICE
    # 5) FROST WALKER (2 frames of 14x14 = 28x14) — crystal-armored patrol bot
    c = Canvas(28, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "C": (240, 252, 255),   # crystal horns
        "I": (200, 240, 255),   # ice highlight
        "i": (120, 190, 235),   # ice mid
        "d": (60, 120, 180),    # ice dark
        "V": (90, 230, 255),    # visor glow
        "W": (255, 255, 255),   # visor glint
        "G": (150, 165, 185),   # steel tread
    }
    f0 = [
        "...CKKKKKKC...",
        "...KIIIIIIK...",
        "..KIIiiiiIIK..",
        "..KIIVVVVVIK..",
        "..KIIVWWVVIK..",
        "..KddddddddK..",
        ".KKIIiiiiIIK..",
        ".KGIiIIIIiIGK.",
        "..KiiiiiiiiK..",
        "...KGGGGGGK...",
        "..KGDGDGDGDK..",
        "..KDGDGDGDGK..",
        "...KKKKKKKK...",
        "..............",
    ]
    f1 = [
        "...CKKKKKKC...",
        "...KIIIIIIK...",
        "..KIIiiiiIIK..",
        "..KIIVWWVVIK..",
        "..KIIVVVVVIK..",
        "..KddddddddK..",
        ".KKIIiiiiIIK..",
        ".KGIiIIIIiIGK.",
        "..KiiiiiiiiK..",
        "...KGGGGGGK...",
        "..KDGDGDGDGK..",
        "..KGDGDGDGDK..",
        "...KKKKKKKK...",
        "..............",
    ]
    stamp_frames(c, [f0, f1], cmap, 14, 14, "enemy_frost")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_frost.bmp"), 28, 14, c.px)

    # 6) FLURRY DRONE (2 frames of 14x12 = 28x12) — snowflake-rotor floater
    c = Canvas(28, 12, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "R": (235, 248, 255),   # rotor white
        "B": (150, 205, 240),   # hull light blue
        "b": (90, 150, 205),    # hull shade
        "L": (210, 238, 255),   # hull sheen
        "C": (120, 245, 255),   # optic
        "W": (255, 255, 255),   # optic glint
        "F": (170, 230, 255),   # frost thruster
    }
    f0 = [
        ".RRRRRRRRRRRR.",
        "......KK......",
        "...KKLLLLKK...",
        "..KLLBBBBBBK..",
        ".KLBBBCWCBBbK.",
        ".KBBBCWCBBbbK.",
        ".KBBBBBBBBbbK.",
        "..KbbbbbbbbK..",
        "...KKKKKKKK...",
        ".....KFFK.....",
        "......FF......",
        "..............",
    ]
    f1 = [
        "....RRRRRR....",
        "......KK......",
        "...KKLLLLKK...",
        "..KLLBBBBBBK..",
        ".KLBBCCWCBBbK.",
        ".KBBBCCWCBBbK.",
        ".KBBBBBBBBbbK.",
        "..KbbbbbbbbK..",
        "...KKKKKKKK...",
        "......FF......",
        ".....FFFF.....",
        "......FF......",
    ]
    stamp_frames(c, [f0, f1], cmap, 14, 12, "enemy_flurry")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_flurry.bmp"), 28, 12, c.px)

    # 7) ICICLE TURRET (2 frames of 16x14 = 32x14) — crystal emplacement (frame1 = charge)
    c = Canvas(32, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "C": (250, 254, 255),   # crystal tip
        "I": (210, 245, 255),   # ice highlight
        "i": (130, 195, 240),   # ice mid
        "d": (60, 120, 180),    # dark ice
        "V": (110, 235, 255),   # sensor idle
        "W": (255, 255, 240),   # charge core
        "G": (150, 165, 185),   # steel base
    }
    f0 = [
        ".....KKKKKK.....",
        "....KIIIIIIK....",
        "...KIiiiiiiIK...",
        "...KIVVVVVVIK...",
        "...KIVVWWVVIK...",
        "...KddddddddK...",
        "..KIiddddddiIK..",
        ".KKIiIIIIiIKK...",
        "...KIiIIIIiIK...",
        "..KGGGGGGGGGGK..",
        ".KGGKGGGGGGGGKGK",
        ".KGGK.GGGGGG.KGK",
        ".KKK..GGGG..KKK.",
        "................",
    ]
    f1 = [
        ".....KKKKKK.....",
        "....KIIIIIIK....",
        "...KIiiiiiiIK...",
        "...KIWWWWWWIK...",
        "...KIWWWWWWIK...",
        "...KddddddddK...",
        "..KIiddddddiIK..",
        ".KKIiIIIIiIKK...",
        "...KIiIIIIiIK...",
        "..KGGGGGGGGGGK..",
        ".KGGKGGGGGGGGKGK",
        ".KGGK.GGGGGG.KGK",
        ".KKK..GGGG..KKK.",
        "................",
    ]
    stamp_frames(c, [f0, f1], cmap, 16, 14, "enemy_icicle")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_icicle.bmp"), 32, 14, c.px)

    # 8) SNOW HOPPER (2 frames of 14x14 = 28x14) — snowball jumper w/ icicle fangs
    c = Canvas(28, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "S": (245, 252, 255),   # snow highlight
        "s": (200, 226, 245),   # snow shade
        "i": (150, 200, 235),   # icicle
        "V": (90, 220, 255),    # visor
        "W": (255, 255, 255),   # visor glint
        "C": (170, 185, 205),   # steel feet
    }
    f0 = [
        "..............",
        "..............",
        "...KKKKKKKK...",
        "..KSSSSSSSSK..",
        ".KSSSSSSSSSSK.",
        ".KSSVVVVVVSSK.",
        ".KSSVWWWWVSSK.",
        ".KSSSSSSSSSSK.",
        ".KsiCiiiiCisK.",
        "..KsiiiiiisK..",
        "...KiiKKiiK...",
        "..KCCK..KCCK..",
        ".KCCC....KCCK.",
        ".KKKK....KKKK.",
    ]
    f1 = [
        "...KKKKKKKK...",
        "..KSSSSSSSSK..",
        ".KSSSSSSSSSSK.",
        ".KSSVVVVVVSSK.",
        ".KSSVWWWWVSSK.",
        ".KSSSSSSSSSSK.",
        ".KsiCiiiiCisK.",
        "..KsiiiiiisK..",
        "...KiiKKiiK...",
        "..KC......CK..",
        "..KC......CK..",
        ".KCC......CCK.",
        ".KKK......KKK.",
        "..............",
    ]
    stamp_frames(c, [f0, f1], cmap, 14, 14, "enemy_snowhop")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_snowhop.bmp"), 28, 14, c.px)

    # --------------------------------------------------------------- LAVA
    # 9) CINDER WALKER (2 frames of 14x14 = 28x14) — obsidian patrol bot w/ magma veins
    c = Canvas(28, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "O": (235, 120, 40),    # magma bright
        "V": (255, 160, 60),    # visor
        "R": (255, 200, 90),    # magma hot
        "D": (54, 44, 52),      # obsidian
        "d": (34, 28, 36),      # obsidian dark
        "C": (140, 150, 170),   # steel
    }
    f0 = [
        "....KKKKKK....",
        "...KddddddK...",
        "..KdOOOOOOdK..",
        "..KdOVVRRVdK..",
        "..KdOVVRRVdK..",
        "..KddddddddK..",
        ".KKdOOOOOOdK..",
        ".KCddDDDDddCK.",
        "..KDDDDDDDDK..",
        "...KCCCCCCK...",
        "..KDCDCDCDCDK.",
        "..KCDCDCDCDCK.",
        "...KKKKKKKK...",
        "..............",
    ]
    f1 = [
        "....KKKKKK....",
        "...KddddddK...",
        "..KdOOOOOOdK..",
        "..KdORRRRRdK..",
        "..KdORRRRRdK..",
        "..KddddddddK..",
        ".KKdOOOOOOdK..",
        ".KCddDDDDddCK.",
        "..KDDDDDDDDK..",
        "...KCCCCCCK...",
        "..KCDCDCDCDCK.",
        "..KDCDCDCDCDK.",
        "...KKKKKKKK...",
        "..............",
    ]
    stamp_frames(c, [f0, f1], cmap, 14, 14, "enemy_cinder")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_cinder.bmp"), 28, 14, c.px)

    # 10) EMBER DRONE (2 frames of 14x12 = 28x12) — heated basalt flyer
    c = Canvas(28, 12, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "R": (220, 180, 120),   # hot steel rotor
        "B": (70, 56, 66),      # basalt hull
        "b": (44, 36, 44),      # hull shade
        "L": (120, 96, 100),    # hull sheen
        "C": (255, 150, 50),    # magma optic
        "W": (255, 235, 180),   # optic glint
        "F": (255, 130, 40),    # flame
        "f": (255, 90, 30),     # flame core
    }
    f0 = [
        ".RRRRRRRRRRRR.",
        "......KK......",
        "...KKLLLLKK...",
        "..KLLBBBBBBK..",
        ".KLBBCWCBBbbK.",
        ".KBBBCWCBBbbK.",
        ".KBBBBBBBBbbK.",
        "..KbbbbbbbbK..",
        "...KKKKKKKK...",
        ".....KFFK.....",
        "......FF......",
        "..............",
    ]
    f1 = [
        "....RRRRRR....",
        "......KK......",
        "...KKLLLLKK...",
        "..KLLBBBBBBK..",
        ".KLBBCCWCBBbK.",
        ".KBBBCCWCBBbK.",
        ".KBBBBBBBBbbK.",
        "..KbbbbbbbbK..",
        "...KKKKKKKK...",
        "......FF......",
        ".....FFFF.....",
        "......ff......",
    ]
    stamp_frames(c, [f0, f1], cmap, 14, 12, "enemy_ember")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_ember.bmp"), 28, 12, c.px)

    # 11) MAGMA VENT (2 frames of 16x14 = 32x14) — basalt vent turret (frame1 = erupt)
    c = Canvas(32, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "B": (78, 60, 62),      # basalt
        "b": (50, 38, 44),      # basalt shade
        "d": (34, 26, 32),      # dark base
        "O": (255, 140, 40),    # magma
        "o": (220, 80, 30),     # magma shade
        "R": (255, 220, 120),   # hot core
        "W": (255, 255, 240),   # white-hot
        "C": (140, 150, 170),   # steel vents
    }
    f0 = [
        "................",
        "....KKKKKKKK....",
        "...KBBBBBBBBK...",
        "..KBBBooooBBBK..",
        "..KBBoORROoBBK..",
        "..KBBBooooBBBK..",
        "..KBBBBBBBBBBK..",
        ".KBbBBBBBBBBbBK.",
        "..KBCCBBBBCCBK..",
        "..KddddddddddK..",
        ".KddKKKKKKKKddK.",
        ".KdK.KKKKKK.KdK.",
        ".KKK..KKKK..KKK.",
        "................",
    ]
    f1 = [
        ".....OORROO.....",
        "....KKKKKKKK....",
        "...KBBBBBBBBK...",
        "..KBBRRRRRRBBK..",
        "..KBRRWWWWRRBK..",
        "..KBBRRRRRRBBK..",
        "..KBBBBBBBBBBK..",
        ".KBbBBBBBBBBbBK.",
        "..KBCCBBBBCCBK..",
        "..KddddddddddK..",
        ".KddKKKKKKKKddK.",
        ".KdK.KKKKKK.KdK.",
        ".KKK..KKKK..KKK.",
        "................",
    ]
    stamp_frames(c, [f0, f1], cmap, 16, 14, "enemy_vent")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_vent.bmp"), 32, 14, c.px)

    # 12) MAGMA HOPPER (2 frames of 14x14 = 28x14) — basalt lava-core jumper
    c = Canvas(28, 14, None)
    cmap = {
        ".": None,
        "K": (16, 18, 28),
        "D": (66, 52, 58),      # basalt shell
        "d": (42, 34, 40),      # basalt shade
        "O": (255, 140, 40),    # lava
        "R": (255, 225, 130),   # hot core
        "G": (255, 180, 70),    # visor
        "C": (150, 160, 178),   # steel spring
    }
    f0 = [
        "..............",
        "..............",
        "...KKKKKKKK...",
        "..KDDDDDDDDK..",
        ".KDDOOOOOODDK.",
        ".KDOOGRGGOODK.",
        ".KDDOOOOOODDK.",
        ".KddddddddddK.",
        "..KddddddddK..",
        "...KCCKKCCK...",
        "..KCCK..KCCK..",
        ".K.KCCCCK.K...",
        ".KKK....KKK...",
        "..............",
    ]
    f1 = [
        "...KKKKKKKK...",
        "..KDDDDDDDDK..",
        ".KDDOOOOOODDK.",
        ".KDOOGRGGOODK.",
        ".KDDOOOOOODDK.",
        ".KddddddddddK.",
        "..KddddddddK..",
        "...KCCKKCCK...",
        "..KCC....CCK..",
        "..KC......CK..",
        ".KCC......CCK.",
        ".KKK......KKK.",
        "..............",
        "..............",
    ]
    stamp_frames(c, [f0, f1], cmap, 14, 14, "enemy_maghop")
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_maghop.bmp"), 28, 14, c.px)


def generate_theme_bosses():
    """4 themed cyborg bosses (2 frames of 28x24 = 56x24 each).

    Every boss is an enlarged, cyborg-ified normal enemy of its world:
    - boss_tank  (city S4):      giant purple Auto-Turret on treads
    - boss_grove (forest S6):    elder bark-walker mech, steel plated
    - boss_magma (volcano S8):   obsidian cinder colossus w/ hydraulics
    - boss_frost (ice S10):      glacier flurry mech on steel endoskeleton
    All keep rogue-security-robot DNA: steel, rivets, glowing cores (nod to world 1).
    """
    def _rivets(x0, x1, y, col):
        for rx in range(x0, x1 + 1, 4):
            c.set(ox + rx, y, col)

    # -------------------------------------------------- BOSS: SIEGE TITAN
    # Giant purple tank-turret (the classic Auto-Turret cyborg-ified & enlarged)
    c = Canvas(56, 24, None)
    for fi in range(2):
        ox = fi * 28
        outline = (16, 18, 28)
        purple = (118, 78, 168)
        purple_hi = (158, 120, 210)
        purple_lo = (72, 46, 112)
        steel = (136, 150, 174)
        steel_hi = (210, 220, 238)
        dark = (48, 52, 70)
        # Track chassis
        c.rect(ox + 2, 17, 24, 6, dark)
        c.hline(ox + 2, 17, 24, outline)
        c.hline(ox + 2, 22, 24, outline)
        for wx in (4, 10, 16, 22):
            c.circle(ox + wx, 20, 2.4, (96, 106, 130))
            c.circle(ox + wx, 20, 1.1, (30, 34, 48))
        # Hull armor
        c.rect(ox + 5, 9, 19, 8, purple)
        c.hline(ox + 5, 9, 19, purple_hi)
        c.rect(ox + 5, 15, 19, 2, purple_lo)
        c.hline(ox + 4, 8, 21, outline)
        _rivets(7, 21, 11, steel_hi)
        # Turret ring + dome
        c.rect(ox + 9, 4, 12, 6, purple)
        c.hline(ox + 9, 4, 12, purple_hi)
        c.rect(ox + 9, 9, 12, 1, purple_lo)
        c.hline(ox + 8, 3, 14, outline)
        # Heavy cannon barrel (left-facing; sprite mirrors with facing)
        c.rect(ox + 0, 10, 10, 4, steel)
        c.hline(ox + 0, 10, 10, steel_hi)
        c.rect(ox + 0, 13, 10, 1, (88, 98, 120))
        c.rect(ox + 8, 9, 3, 6, purple_lo)   # mantlet
        # Cyan sensor eye (world-1 rogue robot nod) / gold telegraph when charging
        eye = (255, 210, 62) if fi == 1 else (52, 240, 255)
        c.rect(ox + 12, 5, 5, 3, (24, 28, 48))
        c.rect(ox + 13, 6, 3, 1, eye)
        # Muzzle glow frame1
        if fi == 1:
            c.rect(ox + 0, 11, 2, 2, (255, 252, 220))
        # Reactor core port on hull
        core = (52, 232, 255) if fi == 0 else (255, 196, 56)
        c.rect(ox + 18, 11, 4, 4, (24, 28, 48))
        c.rect(ox + 19, 12, 2, 2, core)
        # Rear exhaust
        c.rect(ox + 24, 11, 4, 3, steel)
        c.set(ox + 26, 12, (255, 170, 60) if fi == 1 else (90, 100, 125))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_boss_tank.bmp"), 56, 24, c.px)

    # ------------------------------------------------- BOSS: GROVE WARDEN
    # Elder bark-walker: mossy canopy over a plated steel trunk, glowing core
    c = Canvas(56, 24, None)
    for fi in range(2):
        ox = fi * 28
        outline = (16, 18, 28)
        bark = (142, 98, 58)
        bark_lo = (98, 64, 38)
        moss = (70, 150, 60)
        moss_hi = (120, 210, 96)
        steel = (140, 152, 170)
        steel_hi = (210, 222, 238)
        # Canopy crown (nature) with steel spine tips (cyborg nod)
        c.rect(ox + 4, 2, 20, 4, moss)
        c.hline(ox + 4, 2, 20, moss_hi)
        c.rect(ox + 6, 0, 16, 2, moss)
        for sx in (7, 13, 19):
            c.vline(ox + sx, 0, 2, steel_hi)   # metal thorn spines
        c.hline(ox + 3, 6, 22, outline)
        # Trunk torso: bark plates over steel endoskeleton
        c.rect(ox + 6, 7, 16, 12, bark)
        c.vline(ox + 6, 7, 12, bark_lo)
        c.vline(ox + 21, 7, 12, bark_lo)
        c.hline(ox + 6, 7, 16, (196, 150, 96))
        # Steel banding riveted across the trunk
        c.hline(ox + 6, 11, 16, steel)
        c.hline(ox + 6, 16, 16, steel)
        for rx in (8, 12, 16, 20):
            c.set(ox + rx, 11, steel_hi)
            c.set(ox + rx, 16, steel_hi)
        # Glowing green reactor heart
        c.rect(ox + 11, 12, 6, 4, (24, 28, 48))
        heart = (255, 245, 130) if fi == 1 else (120, 240, 100)
        c.rect(ox + 12, 13, 4, 2, heart)
        # Cyber visor slit (world-1 nod)
        eye = (255, 245, 130) if fi == 1 else (52, 240, 255)
        c.rect(ox + 8, 8, 5, 2, (24, 28, 48))
        c.rect(ox + 9, 8, 3, 1, eye)
        # Mechanical root legs
        for lx in (7, 13, 17):
            c.rect(ox + lx, 19, 3, 4, steel)
            c.hline(ox + lx, 19, 3, steel_hi)
            c.rect(ox + lx, 22, 3, 1, (70, 78, 96))
        c.hline(ox + 6, 23, 16, outline)
        # Armored shoulder stubs with cyan status lamps
        c.rect(ox + 2, 9, 4, 6, bark_lo)
        c.rect(ox + 22, 9, 4, 6, bark_lo)
        c.hline(ox + 2, 9, 4, steel)
        c.hline(ox + 22, 9, 4, steel)
        lamp = (255, 210, 62) if fi == 1 else (52, 240, 255)
        c.set(ox + 3, 11, lamp)
        c.set(ox + 24, 11, lamp)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_boss_grove.bmp"), 56, 24, c.px)

    # ------------------------------------------------ BOSS: OBSIDIAN MAW
    # Giant cinder walker: obsidian plates, magma veins, hydraulic piston arms
    c = Canvas(56, 24, None)
    for fi in range(2):
        ox = fi * 28
        outline = (16, 18, 28)
        rock = (54, 44, 52)
        rock_lo = (34, 28, 36)
        magma = (235, 120, 40)
        magma_hi = (255, 200, 90)
        steel = (140, 150, 170)
        steel_hi = (214, 224, 240)
        # Angular obsidian crown / horns
        c.rect(ox + 7, 1, 14, 4, rock)
        c.rect(ox + 5, 3, 4, 3, rock_lo)
        c.rect(ox + 19, 3, 4, 3, rock_lo)
        c.hline(ox + 7, 1, 14, (96, 80, 88))
        c.hline(ox + 6, 0, 3, magma)      # molten horn tips
        c.hline(ox + 19, 0, 3, magma)
        # Massive torso
        c.rect(ox + 5, 7, 18, 12, rock)
        c.hline(ox + 5, 7, 18, (96, 80, 88))
        c.vline(ox + 5, 7, 12, rock_lo)
        c.vline(ox + 22, 7, 12, rock_lo)
        # Glowing magma veins
        c.vline(ox + 8, 9, 8, magma)
        c.vline(ox + 19, 9, 8, magma)
        c.hline(ox + 9, 13, 9, magma)
        # Chest reactor maw
        c.rect(ox + 11, 9, 6, 5, (24, 20, 26))
        core = (255, 252, 220) if fi == 1 else (255, 150, 50)
        c.rect(ox + 12, 10, 4, 3, core)
        # Hydraulic piston arms (steel = cyborg DNA)
        for ax, dirn in ((1, 1), (23, -1)):
            c.rect(ox + ax, 10, 4, 5, steel)
            c.hline(ox + ax, 10, 4, steel_hi)
            c.rect(ox + ax + (0 if dirn > 0 else 0), 15, 4, 3, (88, 98, 120))
        c.rect(ox + 0, 12, 3, 4, steel_hi)      # left fist
        c.rect(ox + 25, 12, 3, 4, steel_hi)     # right fist
        # Magenta-ish cyan sensor eyes (world-1 nod)
        eye = (255, 210, 62) if fi == 1 else (52, 240, 255)
        c.rect(ox + 8, 4, 4, 2, (24, 20, 26))
        c.rect(ox + 16, 4, 4, 2, (24, 20, 26))
        c.rect(ox + 9, 4, 2, 1, eye)
        c.rect(ox + 17, 4, 2, 1, eye)
        # Tread-feet slabs
        c.rect(ox + 6, 19, 7, 4, rock_lo)
        c.rect(ox + 15, 19, 7, 4, rock_lo)
        c.hline(ox + 6, 22, 7, magma)
        c.hline(ox + 15, 22, 7, magma)
        c.hline(ox + 5, 23, 18, outline)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_boss_magma.bmp"), 56, 24, c.px)

    # -------------------------------------------------- BOSS: CRYO TITAN
    # Glacier flurry mech: ice armor plates over a steel endoskeleton, rotor fins
    c = Canvas(56, 24, None)
    for fi in range(2):
        ox = fi * 28
        outline = (16, 18, 28)
        ice = (200, 240, 255)
        ice_lo = (120, 190, 235)
        ice_dk = (60, 120, 180)
        steel = (150, 165, 185)
        steel_hi = (224, 232, 244)
        # Rotor fins on top (flurry-drone heritage)
        rotor = (235, 248, 255) if fi == 0 else (190, 230, 255)
        c.hline(ox + 1, 1, 26, rotor)
        c.hline(ox + 4, 2, 20, rotor)
        c.rect(ox + 12, 2, 4, 3, steel)
        # Ice-crystal crown
        c.rect(ox + 7, 3, 14, 3, ice)
        c.hline(ox + 7, 3, 14, (245, 253, 255))
        for cxp in (8, 13, 18):
            c.vline(ox + cxp, 1, 2, (250, 254, 255))
        # Steel endoskeleton torso (visible cyborg plating)
        c.rect(ox + 6, 6, 16, 13, steel)
        c.hline(ox + 6, 6, 16, steel_hi)
        c.vline(ox + 6, 6, 13, (98, 110, 130))
        c.vline(ox + 21, 6, 13, (98, 110, 130))
        # Layered ice armor plates
        c.rect(ox + 7, 7, 14, 4, ice)
        c.hline(ox + 7, 7, 14, (245, 253, 255))
        c.rect(ox + 8, 15, 12, 3, ice_lo)
        c.hline(ox + 8, 15, 12, ice)
        # Rivets
        for rx in (9, 13, 17):
            c.set(ox + rx, 10, steel_hi)
            c.set(ox + rx, 17, steel_hi)
        # Glowing cryo core
        c.rect(ox + 11, 11, 6, 4, (24, 28, 48))
        core = (255, 255, 255) if fi == 1 else (110, 235, 255)
        c.rect(ox + 12, 12, 4, 2, core)
        # Cyan visor (world-1 rogue robot nod)
        eye = (255, 245, 160) if fi == 1 else (52, 240, 255)
        c.rect(ox + 8, 4, 5, 2, (24, 28, 48))
        c.rect(ox + 9, 4, 3, 1, eye)
        # Piston legs w/ ice boot spurs
        for lx in (8, 15):
            c.rect(ox + lx, 19, 4, 4, steel)
            c.hline(ox + lx, 19, 4, steel_hi)
            c.rect(ox + lx, 22, 4, 1, ice_dk)
        c.hline(ox + 6, 23, 16, outline)
        # Shoulder icicle cannons
        c.rect(ox + 2, 8, 4, 6, ice_lo)
        c.rect(ox + 22, 8, 4, 6, ice_lo)
        c.hline(ox + 2, 8, 4, ice)
        c.hline(ox + 22, 8, 4, ice)
        c.rect(ox + 0, 10, 3, 2, steel_hi)
        c.rect(ox + 25, 10, 3, 2, steel_hi)
        muzzle = (255, 252, 220) if fi == 1 else (110, 235, 255)
        c.set(ox + 0, 11, muzzle)
        c.set(ox + 26, 11, muzzle)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "enemy_boss_frost.bmp"), 56, 24, c.px)


def generate_pickups():
    # 1) Shield Med-Cell (10x10) — emerald/white energy shield repair cell
    c = Canvas(10, 10, None)
    cmap = {
        ".": None,
        "K": (16, 24, 30),
        "G": (48, 232, 146),
        "g": (28, 154, 98),
        "W": (244, 255, 250),
    }
    c.stamp_ascii(0, 0, [
        "..KKKKKK..",
        ".KGGGGGGK.",
        "KGGWGGWGGK",
        "KGWWGGWWGK",
        "KGGWWWWGGK",
        "KGGWWWWGGK",
        "KGgWGGWgGK",
        "KggWGGWggK",
        ".KggggggK.",
        "..KKKKKK..",
    ], cmap)
    # Clean bright '+' inside
    c.rect(4, 2, 2, 6, (244, 255, 250))
    c.rect(2, 4, 6, 2, (244, 255, 250))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "pickup_med.bmp"), 10, 10, c.px)

    # 2) Cyber Energy Core (10x10) — radiant gold diamond core (+score & overcharge!)
    c = Canvas(10, 10, None)
    cmap = {
        ".": None,
        "K": (28, 22, 14),
        "Y": (255, 214, 56),
        "O": (230, 144, 34),
        "W": (255, 252, 216),
    }
    c.stamp_ascii(0, 0, [
        "....KK....",
        "...KYYK...",
        "..KYWWYK..",
        ".KYWWWWYK.",
        "KYWWYYWWYK",
        "KOYYOOYYOK",
        ".KOYOOYOK.",
        "..KOOOOK..",
        "...KOOK...",
        "....KK....",
    ], cmap)
    write_bmp_8bit(os.path.join(ASSETS_DIR, "pickup_star.bmp"), 10, 10, c.px)


def generate_launcher_icon():
    """32x32 16-bit RGB565 Thumby Color Launcher icon."""
    c = Canvas(32, 32, (20, 22, 54))
    for y in range(32):
        col = lerp_color((16, 18, 48), (112, 54, 96), y / 31.0)
        c.hline(0, y, 32, col)
    # Moon
    c.circle(25, 7, 3.2, (255, 242, 190))
    # Distant silhouette
    c.rect(12, 12, 8, 20, (32, 30, 62))
    c.rect(21, 15, 11, 17, (26, 26, 54))
    # Foreground rooftop left + gap + right
    c.rect(0, 21, 16, 11, (56, 42, 54))
    c.hline(0, 21, 16, (190, 218, 240))
    c.rect(22, 23, 10, 9, (40, 56, 86))
    c.hline(22, 23, 10, (144, 232, 255))
    # Lit building windows
    for wx, wy in [(3, 24), (9, 24), (3, 28), (25, 26)]:
        c.rect(wx, wy, 3, 2, (255, 216, 100))
    # Hero silhouette + cyan visor + blaster + bright energy beam!
    c.rect(5, 13, 5, 8, (22, 26, 44))
    c.rect(6, 14, 4, 2, (56, 248, 255))   # visor
    c.rect(5, 16, 4, 2, (255, 194, 56))   # scarf
    c.rect(10, 16, 5, 2, (224, 236, 250)) # gun
    c.rect(16, 16, 4, 2, (56, 248, 255))  # laser bolt 1
    c.rect(22, 16, 5, 2, (255, 232, 110)) # laser bolt 2
    write_bmp_16bit_565(os.path.join(GAME_DIR, "icon.bmp"), 32, 32, c.px)


def write_wav_8bit(path, samples_float, sample_rate=11025):
    data = bytes([max(0, min(255, int(128 + s * 112))) for s in samples_float])
    with open(path, "wb") as f:
        f.write(b"RIFF")
        f.write(struct.pack("<I", 36 + len(data)))
        f.write(b"WAVEfmt ")
        f.write(struct.pack("<IHHIIHH", 16, 1, 1, sample_rate, sample_rate, 1, 8))
        f.write(b"data")
        f.write(struct.pack("<I", len(data)))
        f.write(data)


def generate_sfx():
    sr = 11025
    rng = random.Random(777)

    def synth_sweep(dur, f0, f1, wave="square", amp=0.75, noise_mix=0.0):
        n = int(sr * dur)
        out = []
        phase = 0.0
        for i in range(n):
            t = i / max(1, n - 1)
            freq = f0 * ((f1 / max(1.0, f0)) ** t)
            phase += 2.0 * math.pi * freq / sr
            if wave == "square":
                s = 1.0 if math.sin(phase) >= 0 else -1.0
            elif wave == "saw":
                s = 2.0 * ((phase / (2.0 * math.pi)) % 1.0) - 1.0
            else:
                s = math.sin(phase)
            if noise_mix > 0.0:
                s = s * (1.0 - noise_mix) + rng.uniform(-1.0, 1.0) * noise_mix
            env = (1.0 - t) ** 1.2
            out.append(s * env * amp)
        return out

    # Distinct SFX per weapon + gameplay actions
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_pistol.wav"), synth_sweep(0.08, 1250, 340, "square", 0.65))
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_smg.wav"), synth_sweep(0.05, 1650, 720, "square", 0.55))
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_shotgun.wav"), synth_sweep(0.14, 340, 75, "saw", 0.85, noise_mix=0.55))
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_plasma.wav"), synth_sweep(0.13, 620, 210, "sine", 0.80, noise_mix=0.12))
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_railgun.wav"), synth_sweep(0.16, 2200, 180, "saw", 0.85, noise_mix=0.25))
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_jump.wav"), synth_sweep(0.10, 260, 740, "square", 0.55))
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_hit.wav"), synth_sweep(0.055, 900, 1400, "square", 0.50))
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_boom.wav"), synth_sweep(0.20, 220, 52, "saw", 0.80, noise_mix=0.65))
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_swap.wav"), synth_sweep(0.06, 540, 980, "square", 0.45))
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_hurt.wav"), synth_sweep(0.16, 300, 110, "saw", 0.75, noise_mix=0.2))

    # Ascending 2-tone pickup chime
    p1 = synth_sweep(0.055, 660, 660, "square", 0.55)
    p2 = synth_sweep(0.09, 990, 1320, "square", 0.55)
    write_wav_8bit(os.path.join(ASSETS_DIR, "sfx_pickup.wav"), p1 + p2)


def generate_forest_and_p2_assets():
    # Mossy treetop canopy platform (32x64)
    c = Canvas(32, 64, None)
    # Tree trunk / bark base
    c.rect(0, 6, 32, 58, (64, 42, 28))
    for y in range(8, 64, 6):
        c.vline(4 + (y % 5), y, 4, (82, 54, 36))
        c.vline(20 - (y % 4), y, 4, (48, 30, 20))
    # Lush mossy canopy top
    c.rect(0, 0, 32, 8, (44, 138, 56))
    c.hline(0, 0, 32, (112, 214, 92))
    c.hline(0, 1, 32, (78, 178, 74))
    c.hline(0, 7, 32, (28, 88, 38))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "roof_canopy.bmp"), 32, 64, c.px)

    # Volcanic Obsidian & Magma platform (32x64)
    c = Canvas(32, 64, None)
    c.rect(0, 6, 32, 58, (32, 24, 28))
    for y in range(10, 64, 8):
        c.hline(2, y, 10, (180, 56, 20))
        c.hline(18, y + 3, 12, (210, 78, 24))
    c.rect(0, 0, 32, 6, (58, 42, 46))
    c.hline(0, 0, 32, (255, 132, 44))
    c.hline(0, 1, 32, (210, 72, 24))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "roof_lava.bmp"), 32, 64, c.px)

    # Cryo Glacier Ice platform (32x64)
    c = Canvas(32, 64, None)
    c.rect(0, 6, 32, 58, (36, 78, 122))
    for y in range(8, 64, 7):
        c.vline(6 + (y % 6), y, 5, (72, 134, 184))
        c.vline(22 - (y % 5), y, 5, (28, 58, 96))
    c.rect(0, 0, 32, 7, (118, 202, 240))
    c.hline(0, 0, 32, (220, 248, 255))
    c.hline(0, 1, 32, (164, 228, 252))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "roof_ice.bmp"), 32, 64, c.px)

    # Gold Coin pickup (10x10)
    c = Canvas(10, 10, None)
    c.rect(2, 1, 6, 8, (255, 204, 44))
    c.rect(1, 2, 8, 6, (255, 204, 44))
    c.rect(3, 2, 4, 6, (255, 238, 120))
    c.vline(4, 3, 4, (210, 140, 20))
    write_bmp_8bit(os.path.join(ASSETS_DIR, "pickup_coin.bmp"), 10, 10, c.px)

    # Player 2 Red sprite (copy player.bmp and swap blue suit pixels to red)
    p1_path = os.path.join(ASSETS_DIR, "player.bmp")
    p2_path = os.path.join(ASSETS_DIR, "player_red.bmp")
    with open(p1_path, "rb") as f:
        data = bytearray(f.read())
    # 8-bit BMP palette starts at byte 54 (256 * 4 bytes: B, G, R, 0)
    for i in range(256):
        off = 54 + i * 4
        b, g, r = data[off], data[off + 1], data[off + 2]
        # Swap blue-dominant suit colors to red-dominant
        if b > r + 25 and b > 90:
            data[off] = r
            data[off + 2] = b
    with open(p2_path, "wb") as f:
        f.write(data)


def main():
    # Sector 1: Dusk City Skyline (deep indigo -> twilight violet -> warm dusk horizon)
    generate_sky(
        "sky_dusk.bmp",
        [(0.0, (14, 16, 44)), (0.45, (42, 26, 74)), (0.80, (108, 52, 92)), (1.0, (158, 92, 86))],
        moon_pos=(104, 28),
        moon_color=(255, 244, 200),
        halo_color=(210, 160, 210),
        seed=11,
    )
    # Sector 2: Neon Downtown (midnight navy -> cyber teal-indigo -> electric horizon)
    generate_sky(
        "sky_neon.bmp",
        [(0.0, (8, 16, 36)), (0.50, (18, 32, 76)), (0.82, (28, 72, 114)), (1.0, (56, 128, 152))],
        moon_pos=(26, 30),
        moon_color=(216, 248, 255),
        halo_color=(84, 200, 240),
        seed=22,
    )
    # Sector 3: Apex Spire Dawn (deep storm navy -> crimson-violet -> warm amber sunrise)
    generate_sky(
        "sky_spire.bmp",
        [(0.0, (12, 14, 34)), (0.45, (38, 32, 72)), (0.78, (112, 58, 78)), (1.0, (186, 124, 68))],
        moon_pos=(100, 26),
        moon_color=(255, 232, 184),
        halo_color=(255, 164, 110),
        seed=33,
    )
    generate_sky(
        "sky_forest.bmp",
        [(0.0, (14, 42, 34)), (0.45, (28, 78, 52)), (0.78, (54, 118, 66)), (1.0, (110, 168, 86))],
        moon_pos=(28, 22),
        moon_color=(230, 255, 210),
        halo_color=(140, 220, 150),
        seed=44,
    )
    generate_sky(
        "sky_lava.bmp",
        [(0.0, (24, 8, 12)), (0.45, (68, 18, 16)), (0.78, (142, 42, 18)), (1.0, (224, 108, 28))],
        moon_pos=(96, 20),
        moon_color=(255, 210, 120),
        halo_color=(255, 110, 40),
        seed=55,
    )
    generate_sky(
        "sky_ice.bmp",
        [(0.0, (10, 26, 52)), (0.45, (24, 64, 108)), (0.78, (64, 132, 178)), (1.0, (160, 220, 245))],
        moon_pos=(36, 24),
        moon_color=(230, 248, 255),
        halo_color=(120, 200, 255),
        seed=66,
    )

    generate_parallax_far()
    generate_parallax_mid()
    generate_themed_parallax()
    generate_rooftop_tiles()
    generate_props()
    generate_player()
    generate_guns()
    generate_enemies()
    generate_theme_enemies()
    generate_theme_bosses()
    generate_pickups()
    generate_forest_and_p2_assets()
    generate_launcher_icon()
    generate_sfx()

    total_bytes = 0
    count = 0
    for root, _, files in os.walk(ASSETS_DIR):
        for fn in sorted(files):
            sz = os.path.getsize(os.path.join(root, fn))
            total_bytes += sz
            count += 1
    icon_sz = os.path.getsize(os.path.join(GAME_DIR, "icon.bmp"))
    print(f"Generated {count} assets in game/assets/ ({total_bytes / 1024:.1f} KB) + icon.bmp ({icon_sz} bytes)")


if __name__ == "__main__":
    main()
