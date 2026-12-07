#!/usr/bin/env python3
"""Astral Age — procedural 80s New Age space-magic pilot (40 s vertical video).

Everything in the video is generated from scratch on this machine with
numpy + Pillow: nebula skies, a ringed planet, chrome geometry, crystal
spires, a star gate, a hooded traveller and a synth-pad soundtrack are all
drawn / synthesised procedurally. No downloaded assets, no network, no
generative-model calls, no borrowed footage, art, music or characters.
Fixed seed -> the output is fully deterministic.

Structure: five 8-second shots with 0.5 s dissolves between them:
  1. The traveller beneath the nebula (opening grab, ringed planet)
  2. Chrome geometry over a neon grid floor (the journey)
  3. Crystal spire valley under aurora light
  4. The star gate (sigil circle, swirling portal)
  5. The traveller returns, lit by starlight, orb raised (finale)

Run:  python3 generate_video.py
Writes video.mp4 (720x1280, 24 fps, 40 s, H.264 + AAC) next to this file.
"""

import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

SEED = 42
W, H = 720, 1280
FPS = 24
DUR = 40
NFRAMES = DUR * FPS
HERE = os.path.dirname(os.path.abspath(__file__))
VIDEO_TMP = os.path.join(HERE, "video_nosound.mp4")
VIDEO_OUT = os.path.join(HERE, "video.mp4")
AUDIO_WAV = os.path.join(HERE, "audio.wav")
SR = 44100


# ---------------------------------------------------------------- skies ----

def make_sky(palette, blobs, cloud_seed, star_seed, horizon_y=0.72):
    """Vectorised nebula sky: vertical gradient + gaussian colour blobs
    + two octaves of upscaled value noise as clouds + baked faint stars."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn = (yy / H)[..., None]
    top = np.array(palette["top"], np.float32)
    mid = np.array(palette["mid"], np.float32)
    bot = np.array(palette["bot"], np.float32)
    t1 = np.clip(yn / 0.55, 0, 1)
    t2 = np.clip((yn - 0.55) / 0.45, 0, 1)
    img = top * (1 - t1) + mid * t1
    img = img * (1 - t2) + bot * t2
    band = np.exp(-((yn - horizon_y) ** 2) / (2 * 0.06 ** 2))
    img += band * np.array(palette.get("horizon", [70, 25, 80]), np.float32)
    for (bx, by, sig, col, amp) in blobs:
        d2 = ((xx - bx * W) ** 2 + (yy - by * H) ** 2) / (2 * (sig * W) ** 2)
        img += amp * np.exp(-d2)[..., None] * np.array(col, np.float32)
    rngc = np.random.default_rng(cloud_seed)
    for (sh, sw, amp) in [(18, 32, 16.0), (36, 64, 10.0)]:
        small = rngc.random((sh, sw)).astype(np.float32)
        im = Image.fromarray((small * 255).astype(np.uint8)).resize(
            (W, H), Image.BICUBIC)
        n = np.asarray(im, np.float32) / 255.0
        n = (n - n.mean()) / (n.std() + 1e-6)
        img += (np.clip(n, -1, 1) * amp)[..., None]
    pil = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")
    rngs = np.random.default_rng(star_seed)
    d = ImageDraw.Draw(pil, "RGBA")
    for _ in range(220):
        x = rngs.uniform(0, W)
        y = rngs.uniform(0, H * 0.85)
        r = rngs.uniform(0.6, 1.8)
        a = int(rngs.uniform(60, 200))
        col = [(255, 255, 255), (200, 230, 255), (255, 220, 180)][
            int(rngs.integers(0, 3))]
        d.ellipse([x - r, y - r, x + r, y + r], fill=col + (a,))
    return pil


def make_stars(seed, n=70, y_max=0.9):
    rng = np.random.default_rng(seed)
    stars = []
    for _ in range(n):
        x = float(rng.uniform(10, W - 10))
        y = float(rng.uniform(10, H * y_max))
        r = float(rng.uniform(1.2, 3.0))
        col = [(255, 255, 255), (190, 225, 255), (255, 215, 160)][
            int(rng.integers(0, 3))]
        stars.append((x, y, r, float(rng.uniform(0, 6.28)),
                      float(rng.uniform(0.4, 1.6)), col))
    return stars


def draw_stars(img, t, stars):
    d = ImageDraw.Draw(img, "RGBA")
    for (x, y, r, phase, freq, col) in stars:
        tw = 0.55 + 0.45 * math.sin(2 * math.pi * freq * t + phase)
        a = int(90 + 165 * tw)
        d.ellipse([x - r, y - r, x + r, y + r], fill=col + (a,))
        if r >= 2.6:
            fa = int(a * 0.45)
            d.line([x - r * 3, y, x + r * 3, y], fill=col + (fa,), width=1)
            d.line([x, y - r * 3, x, y + r * 3], fill=col + (fa,), width=1)


def apply_glow(base, glow_rgb, blur=6):
    """Screen-composite a blurred glow layer (drawn on black) over base."""
    g = glow_rgb.resize((W // 2, H // 2)).filter(ImageFilter.GaussianBlur(blur))
    g = g.resize(base.size, Image.BILINEAR)
    return ImageChops.screen(base, g)


# ------------------------------------------------------------- vignette ----

def make_vignette():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx = (xx - W / 2) / (W / 2)
    dy = (yy - H / 2) / (H / 2)
    dist = np.sqrt(dx * dx + dy * dy)
    alpha = np.clip((dist - 0.62) * 1.5, 0, 1) * 110
    return Image.fromarray(alpha.astype(np.uint8), "L")


VIGNETTE = make_vignette()
BLACK = Image.new("RGB", (W, H), (0, 0, 0))
GRAIN = []
for _gi in range(4):
    _gr = np.random.default_rng(100 + _gi)
    GRAIN.append(Image.fromarray(
        _gr.integers(0, 256, size=(H, W, 3), dtype=np.uint8), "RGB"))


def finish_frame(img, frame_idx):
    """Vignette + a whisper of film grain, for an airbrushed 80s finish."""
    img = Image.composite(BLACK, img, VIGNETTE)
    img = Image.blend(img, GRAIN[frame_idx % 4], 0.025)
    return img


def camera(img, zoom=1.0, cx_off=0.0, cy_off=0.0):
    """Slow push-in / pan: upscale then crop a window that drifts."""
    w2, h2 = int(W * zoom), int(H * zoom)
    big = img.resize((w2, h2), Image.BILINEAR)
    x0 = (w2 - W) // 2 + int(cx_off)
    y0 = (h2 - H) // 2 + int(cy_off)
    return big.crop((x0, y0, x0 + W, y0 + H))


# ------------------------------------------------------------ primitives ----

def planet_disc(r, col_a, col_b):
    """Banded planet disc (numpy radial gradient + horizontal bands)."""
    s = 2 * r
    yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
    d = np.sqrt((xx - r) ** 2 + (yy - r) ** 2) / r
    mask = (d <= 1.0).astype(np.float32)
    band = 0.5 + 0.5 * np.sin(yy / r * 9.0 + np.sin(yy / r * 3.0) * 1.5)
    c0 = np.array(col_a, np.float32)
    c1 = np.array(col_b, np.float32)
    col = c0[None, None, :] * (1 - band[..., None]) + \
        c1[None, None, :] * band[..., None]
    col *= (1 - 0.42 * d ** 2)[..., None]
    rgba = np.dstack([np.clip(col, 0, 255).astype(np.uint8),
                      (mask * 255).astype(np.uint8)])
    return Image.fromarray(rgba, "RGBA")


def ring_layer(r, col, width, arc_only=False):
    """A tilted ellipse ring on its own layer, centred for pasting."""
    wdt, hgt = int(5.4 * r), int(2.1 * r)
    lay = Image.new("RGBA", (wdt, hgt), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    box = [int(0.08 * r), int(0.22 * hgt), int(wdt - 0.08 * r),
           int(0.78 * hgt)]
    if arc_only:
        d.arc(box, start=8, end=172, fill=col + (235,), width=width)
    else:
        d.ellipse(box, outline=col + (215,), width=width)
    return lay.rotate(-18, resample=Image.BICUBIC, center=(wdt / 2, hgt / 2))


def draw_planet(img, glow, cx, cy, r):
    ring = ring_layer(r, (210, 190, 255), 9)
    img.paste(ring, (int(cx - ring.width / 2), int(cy - ring.height / 2)), ring)
    disc = planet_disc(r, (235, 170, 120), (150, 90, 160))
    img.paste(disc, (int(cx - r), int(cy - r)), disc)
    front = ring_layer(r, (235, 220, 255), 9, arc_only=True)
    img.paste(front, (int(cx - front.width / 2), int(cy - front.height / 2)),
              front)
    gd = ImageDraw.Draw(glow)
    gd.ellipse([cx - r * 1.5, cy - r * 1.5, cx + r * 1.5, cy + r * 1.5],
               fill=(90, 60, 140))


def draw_sigil(draw, gdraw, cx, cy, r, ang, col, lw=4):
    """Rotating magic circle: rings, radial ticks, rune marks, pentagram."""
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=lw)
    draw.ellipse([cx - r * 0.72, cy - r * 0.72, cx + r * 0.72, cy + r * 0.72],
                 outline=col, width=max(2, lw - 1))
    for k in range(12):
        a = math.radians(ang + k * 30)
        x1 = cx + math.cos(a) * r * 0.78
        y1 = cy + math.sin(a) * r * 0.78
        x2 = cx + math.cos(a) * r * 0.94
        y2 = cy + math.sin(a) * r * 0.94
        draw.line([x1, y1, x2, y2], fill=col, width=max(2, lw - 1))
    for k in range(8):
        a = math.radians(ang * 1.7 + k * 45)
        x = cx + math.cos(a) * r * 0.58
        y = cy + math.sin(a) * r * 0.58
        s = r * 0.07
        draw.line([x - s, y, x + s, y], fill=col, width=2)
        draw.line([x, y - s, x, y + s], fill=col, width=2)
    pts = []
    for k in range(5):
        a = math.radians(ang - 90 + k * 72)
        pts.append((cx + math.cos(a) * r * 0.5, cy + math.sin(a) * r * 0.5))
    order = [0, 2, 4, 1, 3, 0]
    for a, b in zip(order, order[1:]):
        draw.line([pts[a], pts[b]], fill=col, width=max(2, lw - 1))
    if gdraw is not None:
        gdraw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=col, width=8)


def draw_crystal(draw, gdraw, x, base_y, hgt, wdt, lean, light, dark,
                 tip=(190, 245, 255)):
    top = (x + lean, base_y - hgt)
    lb = (x - wdt / 2, base_y)
    rb = (x + wdt / 2, base_y)
    cb = (x + lean * 0.25, base_y)
    draw.polygon([top, cb, lb], fill=light)
    draw.polygon([top, rb, cb], fill=dark)
    draw.line([top, lb], fill=(255, 255, 255), width=3)
    gdraw.ellipse([top[0] - 26, top[1] - 26, top[0] + 26, top[1] + 26],
                  fill=tip)
    gdraw.polygon([top, cb, lb], outline=None, fill=light)


def draw_octa(draw, gdraw, cx, cy, r, t):
    """Chrome octahedron: four facets, four shades, slow spin wobble."""
    wob = math.sin(t * 0.9) * 0.18
    rx = r * (0.72 + wob)
    top = (cx, cy - r)
    right = (cx + rx, cy)
    bot = (cx, cy + r)
    left = (cx - rx, cy)
    draw.polygon([top, right, (cx, cy)], fill=(225, 238, 252))
    draw.polygon([top, (cx, cy), left], fill=(150, 175, 210))
    draw.polygon([left, (cx, cy), bot], fill=(58, 74, 110))
    draw.polygon([(cx, cy), right, bot], fill=(96, 116, 158))
    draw.line([top, right, bot, left, top], fill=(255, 255, 255), width=2)
    gdraw.ellipse([cx - r * 0.4, cy - r * 0.4, cx + r * 0.4, cy + r * 0.4],
                  fill=(120, 160, 220))


def draw_traveller(draw, gdraw, cx, base_y, s, t, rim=(255, 205, 130),
                   cloak=(14, 9, 30), view="front", arm_up=False,
                   orb=(140, 240, 255)):
    """The hooded traveller: cloak, pointed hood, glowing eyes (front),
    staff with a glowing orb. Silhouette + rim light."""
    sway = math.sin(t * 1.25) * 5 * s
    y0 = base_y - 235 * s
    cloak_pts = [(-20 * s, y0), (20 * s, y0), (34 * s, base_y - 120 * s),
                 (58 * s + sway, base_y), (30 * s, base_y + 6 * s),
                 (0, base_y + 10 * s), (-30 * s, base_y + 6 * s),
                 (-58 * s + sway, base_y), (-34 * s, base_y - 120 * s)]
    pts = [(cx + px, py) for (px, py) in cloak_pts]
    draw.polygon(pts, fill=cloak)
    # shoulders + hood
    draw.ellipse([cx - 26 * s, y0 - 22 * s, cx + 26 * s, y0 + 14 * s],
                 fill=cloak)
    hy = base_y - 258 * s
    draw.polygon([(cx - 30 * s, hy + 12 * s), (cx, hy - 48 * s),
                  (cx + 30 * s, hy + 12 * s)], fill=cloak)
    draw.ellipse([cx - 30 * s, hy - 34 * s, cx + 30 * s, hy + 34 * s],
                 fill=cloak)
    if view == "front":
        draw.ellipse([cx - 17 * s, hy - 22 * s, cx + 17 * s, hy + 22 * s],
                     fill=(4, 3, 10))
        for ex in (-7 * s, 7 * s):
            draw.ellipse([cx + ex - 2.6 * s, hy - 4 * s,
                          cx + ex + 2.6 * s, hy + 4 * s],
                         fill=(170, 240, 255))
            gdraw.ellipse([cx + ex - 7 * s, hy - 9 * s,
                           cx + ex + 7 * s, hy + 9 * s],
                          fill=(80, 180, 230))
    # rim light on the lit edge
    rim_pts = [(18 * s, y0), (24 * s, y0), (40 * s, base_y - 120 * s),
               (64 * s, base_y), (56 * s, base_y),
               (34 * s, base_y - 120 * s)]
    draw.polygon([(cx + px, py) for (px, py) in rim_pts],
                 fill=rim + (210,) if len(rim) == 3 else rim)
    draw.arc([cx - 30 * s, hy - 34 * s, cx + 30 * s, hy + 34 * s],
             start=-75, end=55, fill=rim, width=max(3, int(4 * s)))
    # staff + orb
    if arm_up:
        hand = (cx + 44 * s, base_y - 262 * s)
        orb_p = (cx + 62 * s, base_y - 392 * s)
    else:
        hand = (cx + 40 * s, base_y - 150 * s)
        orb_p = (cx + 56 * s, base_y - 332 * s)
    draw.line([(cx + 46 * s, base_y - 6 * s), orb_p],
              fill=(52, 36, 24), width=max(4, int(5 * s)))
    draw.line([hand, (cx + 30 * s, base_y - 200 * s)], fill=cloak,
              width=max(8, int(12 * s)))
    draw.ellipse([orb_p[0] - 13 * s, orb_p[1] - 13 * s,
                  orb_p[0] + 13 * s, orb_p[1] + 13 * s], fill=orb)
    draw.ellipse([orb_p[0] - 5 * s, orb_p[1] - 5 * s,
                  orb_p[0] + 5 * s, orb_p[1] + 5 * s],
                 fill=(255, 255, 255))
    gdraw.ellipse([orb_p[0] - 42 * s, orb_p[1] - 42 * s,
                   orb_p[0] + 42 * s, orb_p[1] + 42 * s], fill=orb)
    return orb_p

def draw_traveller_dark(draw, cx, base_y, s, t, rim=(255, 205, 130),
                        view="front", arm_up=False, orb=(140, 240, 255)):
    """Re-draw of the traveller as a crisp dark silhouette (cloak, hood,
    face, rim light, staff + orb) with no glow-layer side effects. Used
    after a glow composite so a bright halo behind the figure cannot
    wash the cloak out into a golden cone."""
    sway = math.sin(t * 1.25) * 5 * s
    y0 = base_y - 235 * s
    cloak = (14, 9, 30)
    cloak_pts = [(-20 * s, y0), (20 * s, y0), (34 * s, base_y - 120 * s),
                 (58 * s + sway, base_y), (30 * s, base_y + 6 * s),
                 (0, base_y + 10 * s), (-30 * s, base_y + 6 * s),
                 (-58 * s + sway, base_y), (-34 * s, base_y - 120 * s)]
    draw.polygon([(cx + px, py) for (px, py) in cloak_pts], fill=cloak)
    draw.ellipse([cx - 26 * s, y0 - 22 * s, cx + 26 * s, y0 + 14 * s],
                 fill=cloak)
    hy = base_y - 258 * s
    draw.polygon([(cx - 30 * s, hy + 12 * s), (cx, hy - 48 * s),
                  (cx + 30 * s, hy + 12 * s)], fill=cloak)
    draw.ellipse([cx - 30 * s, hy - 34 * s, cx + 30 * s, hy + 34 * s],
                 fill=cloak)
    if view == "front":
        draw.ellipse([cx - 17 * s, hy - 22 * s, cx + 17 * s, hy + 22 * s],
                     fill=(4, 3, 10))
        for ex in (-7 * s, 7 * s):
            draw.ellipse([cx + ex - 2.6 * s, hy - 4 * s,
                          cx + ex + 2.6 * s, hy + 4 * s],
                         fill=(170, 240, 255))
    rim_pts = [(18 * s, y0), (24 * s, y0), (40 * s, base_y - 120 * s),
               (64 * s, base_y), (56 * s, base_y),
               (34 * s, base_y - 120 * s)]
    draw.polygon([(cx + px, py) for (px, py) in rim_pts], fill=rim)
    draw.arc([cx - 30 * s, hy - 34 * s, cx + 30 * s, hy + 34 * s],
             start=-75, end=55, fill=rim, width=max(3, int(4 * s)))
    if arm_up:
        orb_p = (cx + 62 * s, base_y - 392 * s)
    else:
        orb_p = (cx + 56 * s, base_y - 332 * s)
    draw.line([(cx + 46 * s, base_y - 6 * s), orb_p],
              fill=(52, 36, 24), width=max(4, int(5 * s)))
    draw.ellipse([orb_p[0] - 13 * s, orb_p[1] - 13 * s,
                  orb_p[0] + 13 * s, orb_p[1] + 13 * s], fill=orb)
    draw.ellipse([orb_p[0] - 5 * s, orb_p[1] - 5 * s,
                  orb_p[0] + 5 * s, orb_p[1] + 5 * s],
                 fill=(255, 255, 255))


# ------------------------------------------------------------------ skies ----

SKY1 = make_sky(
    {"top": (10, 12, 46), "mid": (58, 22, 96), "bot": (120, 40, 90),
     "horizon": (255, 120, 90)},
    [(0.22, 0.28, 0.22, (190, 70, 160), 0.85),
     (0.78, 0.20, 0.18, (70, 170, 220), 0.7),
     (0.55, 0.45, 0.26, (140, 60, 180), 0.6),
     (0.85, 0.62, 0.15, (255, 140, 110), 0.55)],
    cloud_seed=11, star_seed=21)
SKY2 = make_sky(
    {"top": (8, 16, 44), "mid": (30, 30, 90), "bot": (70, 30, 100),
     "horizon": (40, 200, 200)},
    [(0.25, 0.25, 0.20, (40, 160, 200), 0.8),
     (0.75, 0.30, 0.18, (190, 70, 170), 0.7),
     (0.5, 0.55, 0.24, (90, 60, 170), 0.55)],
    cloud_seed=12, star_seed=22)
SKY3 = make_sky(
    {"top": (12, 10, 50), "mid": (52, 26, 110), "bot": (96, 44, 110),
     "horizon": (90, 220, 170)},
    [(0.20, 0.30, 0.20, (150, 80, 200), 0.8),
     (0.80, 0.22, 0.16, (255, 120, 160), 0.65),
     (0.55, 0.50, 0.24, (80, 120, 200), 0.55)],
    cloud_seed=13, star_seed=23)
SKY4 = make_sky(
    {"top": (6, 8, 30), "mid": (26, 18, 70), "bot": (60, 28, 84),
     "horizon": (255, 190, 90)},
    [(0.5, 0.35, 0.22, (200, 150, 70), 0.6),
     (0.15, 0.25, 0.16, (120, 60, 180), 0.7),
     (0.85, 0.28, 0.16, (200, 70, 140), 0.65)],
    cloud_seed=14, star_seed=24)
SKY5 = make_sky(
    {"top": (16, 12, 56), "mid": (80, 30, 120), "bot": (150, 55, 110),
     "horizon": (255, 170, 120)},
    [(0.5, 0.30, 0.26, (255, 130, 170), 0.9),
     (0.18, 0.55, 0.18, (90, 180, 230), 0.7),
     (0.85, 0.55, 0.18, (255, 190, 110), 0.75)],
    cloud_seed=15, star_seed=25)

STARS1 = make_stars(31)
STARS2 = make_stars(32)
STARS3 = make_stars(33)
STARS4 = make_stars(34)
STARS5 = make_stars(35)


# ------------------------------------------------------------------ shots ----

def shot1(t, lt, frame_idx):
    """The traveller beneath the nebula — opening grab."""
    img = SKY1.copy()
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    draw_planet(img, glow, 520 - lt * 10, 300, 105)
    draw_stars(img, t, STARS1)
    d = ImageDraw.Draw(img, "RGBA")
    gd = ImageDraw.Draw(glow)
    # horizon glow behind the traveller
    gd.ellipse([180, 880, 540, 1080], fill=(255, 110, 90))
    # far ridge, then near ridge
    d.polygon([(0, 960), (90, 905), (180, 950), (300, 900), (420, 945),
               (540, 905), (640, 950), (720, 915), (720, 1280), (0, 1280)],
              fill=(24, 14, 46))
    d.polygon([(0, 1010), (120, 965), (260, 1015), (400, 968), (540, 1020),
               (660, 975), (720, 1005), (720, 1280), (0, 1280)],
              fill=(10, 7, 24))
    draw_sigil(d, gd, 360, 1050, 92, lt * 6,
               (255, 190, 120, 140), lw=3)
    draw_traveller(d, gd, 360, 1010, 1.0, t, rim=(255, 190, 110),
                   view="front")
    img = apply_glow(img, glow, blur=6)
    img = finish_frame(img, frame_idx)
    return camera(img, zoom=1.0 + lt * 0.022, cy_off=-lt * 3)


def shot2(t, lt, frame_idx):
    """Chrome geometry over a neon grid floor — the journey."""
    img = SKY2.copy()
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    draw_stars(img, t, STARS2)
    d = ImageDraw.Draw(img, "RGBA")
    gd = ImageDraw.Draw(glow)
    # neon perspective grid floor
    vx, vy = 360, 640
    for k in range(-6, 7):
        x_bot = vx + k * 190
        d.line([vx, vy, x_bot, 1280], fill=(70, 230, 240, 150), width=3)
        gd.line([vx, vy, x_bot, 1280], fill=(30, 140, 160), width=3)
    for k in range(7):
        y = vy + (k + 1) ** 2 * 13
        if y > 1280:
            break
        d.line([0, y, 720, y], fill=(255, 100, 190, 120), width=3)
    d.polygon([(0, 640), (720, 640), (720, 1280), (0, 1280)],
              fill=(8, 10, 30, 60))
    # floating chrome geometry
    draw_octa(d, gd, 175, 420 + math.sin(t) * 12, 88, t)
    draw_octa(d, gd, 545, 370 - math.sin(t * 0.8) * 10, 70, t + 2)
    draw_octa(d, gd, 300, 545 + math.sin(t * 1.1) * 8, 34, t + 4)
    d.ellipse([300, 210, 420, 330], outline=(220, 235, 255), width=10)
    d.ellipse([312, 222, 408, 318], outline=(120, 150, 200), width=4)
    gd.ellipse([300, 210, 420, 330], outline=(140, 180, 240), width=14)
    draw_sigil(d, gd, 175, 540, 52, -lt * 10, (120, 240, 255, 200), lw=3)
    draw_sigil(d, gd, 545, 500, 44, lt * 12, (255, 140, 200, 200), lw=3)
    # traveller walking the grid, seen from behind
    bob = math.sin(t * 6) * 4
    draw_traveller(d, gd, 360, 1000 + bob, 0.92, t, rim=(120, 230, 255),
                   view="back", orb=(150, 235, 255))
    img = apply_glow(img, glow, blur=6)
    img = finish_frame(img, frame_idx)
    return camera(img, zoom=1.0 + lt * 0.008, cy_off=lt * 2)


def shot3(t, lt, frame_idx):
    """Crystal spire valley under aurora light."""
    img = SKY3.copy()
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    draw_stars(img, t, STARS3)
    d = ImageDraw.Draw(img, "RGBA")
    gd = ImageDraw.Draw(glow)
    # aurora bands
    aur = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ad = ImageDraw.Draw(aur)
    for (y0, amp, col, ph) in [(300, 46, (90, 230, 180, 46), 0.0),
                               (380, 60, (120, 200, 255, 38), 1.4),
                               (230, 38, (200, 120, 255, 30), 2.6)]:
        pts = [(x, y0 + math.sin(x / 130 + ph + t * 0.25) * amp)
               for x in range(0, 721, 24)]
        pts += [(720, y0 + 130), (0, y0 + 130)]
        ad.polygon(pts, fill=col)
    aur = aur.filter(ImageFilter.GaussianBlur(10))
    img.paste(aur, (0, 0), aur)
    # crystal spires, back to front
    draw_crystal(d, gd, 130, 1280, 640, 170, -30, (120, 220, 255),
                 (40, 80, 160))
    draw_crystal(d, gd, 610, 1280, 780, 200, 34, (255, 140, 210),
                 (120, 50, 140))
    draw_crystal(d, gd, 300, 1280, 470, 130, -12, (170, 235, 255),
                 (60, 100, 180))
    draw_crystal(d, gd, 480, 1280, 560, 150, 18, (255, 170, 220),
                 (130, 60, 150))
    # ground
    d.polygon([(0, 1120), (720, 1120), (720, 1280), (0, 1280)],
              fill=(10, 8, 28))
    draw_sigil(d, gd, 360, 1150, 130, lt * 5, (140, 240, 255, 190), lw=3)
    draw_traveller(d, gd, 360, 1120, 0.86, t, rim=(150, 230, 255),
                   view="back", orb=(150, 235, 255))
    draw_crystal(d, gd, 60, 1280, 380, 120, -16, (140, 225, 255),
                 (50, 90, 170))
    draw_crystal(d, gd, 680, 1280, 430, 130, 20, (255, 150, 215),
                 (125, 55, 145))
    img = apply_glow(img, glow, blur=6)
    img = finish_frame(img, frame_idx)
    return camera(img, zoom=1.02, cx_off=-30 + lt * 7.5, cy_off=0)


def shot4(t, lt, frame_idx):
    """The star gate — sigil circle, swirling portal."""
    img = SKY4.copy()
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    draw_stars(img, t, STARS4)
    d = ImageDraw.Draw(img, "RGBA")
    gd = ImageDraw.Draw(glow)
    cx, cy, r = 360, 600, 290
    # portal glow: a bright core only, so the interior stays dark and
    # the swirling arcs read as a vortex instead of a flat orange disc
    gd.ellipse([cx - r * 0.55, cy - r * 0.55, cx + r * 0.55, cy + r * 0.55],
               fill=(255, 170, 80))
    gd.ellipse([cx - r * 0.30, cy - r * 0.30, cx + r * 0.30, cy + r * 0.30],
               fill=(200, 235, 255))
    d.ellipse([cx - r + 26, cy - r + 26, cx + r - 26, cy + r - 26],
              fill=(10, 5, 28))
    for k in range(8):
        rr = 36 + k * 30
        d.arc([cx - rr, cy - rr, cx + rr, cy + rr],
              start=lt * 55 + k * 40, end=lt * 55 + k * 40 + 210,
              fill=(170, 238, 255) if k % 2 == 0 else (255, 155, 210),
              width=9)
    gd.ellipse([cx - 70, cy - 70, cx + 70, cy + 70], fill=(190, 230, 255))
    # gate ring with rune ticks
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 205, 120),
              width=22)
    d.ellipse([cx - r - 12, cy - r - 12, cx + r + 12, cy + r + 12],
              outline=(255, 240, 200), width=4)
    for k in range(16):
        a = math.radians(lt * 8 + k * 22.5)
        x1 = cx + math.cos(a) * (r + 26)
        y1 = cy + math.sin(a) * (r + 26)
        x2 = cx + math.cos(a) * (r + 48)
        y2 = cy + math.sin(a) * (r + 48)
        d.line([x1, y1, x2, y2], fill=(255, 220, 140), width=5)
    # light rays from the gate
    for k in range(9):
        a = math.radians(-160 + k * 20)
        x2 = cx + math.cos(a) * 620
        y2 = cy + math.sin(a) * 620
        d.polygon([(cx, cy), (x2 - 14, y2), (x2 + 14, y2)],
                  fill=(255, 210, 130, 26))
    # ground + sigil circle + traveller approaching
    d.polygon([(0, 1060), (720, 1060), (720, 1280), (0, 1280)],
              fill=(12, 8, 26))
    draw_sigil(d, gd, 360, 1150, 150, lt * 7, (255, 205, 120, 200), lw=4)
    scale = 0.80 + lt * 0.035
    draw_traveller(d, gd, 360, 1110, scale, t, rim=(255, 205, 130),
                   view="back", orb=(255, 215, 140))
    img = apply_glow(img, glow, blur=7)
    img = finish_frame(img, frame_idx)
    return camera(img, zoom=1.0 + lt * 0.01, cy_off=-lt * 2)


def shot5(t, lt, frame_idx):
    """The traveller returns, lit by starlight — finale."""
    img = SKY5.copy()
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    draw_stars(img, t, STARS5)
    d = ImageDraw.Draw(img, "RGBA")
    gd = ImageDraw.Draw(glow)
    cx, base_y = 360, 1060
    # starburst halo behind the traveller's head
    hx, hy = cx, base_y - 258 * 1.15
    for k in range(16):
        a = math.radians(k * 22.5 + lt * 3)
        ln = 300 + (70 if k % 2 == 0 else 0) + lt * 22
        x2 = hx + math.cos(a) * ln
        y2 = hy + math.sin(a) * ln
        d.line([hx, hy, x2, y2], fill=(255, 220, 150, 45), width=5)
    hr = 150 + lt * 6
    gd.ellipse([hx - hr, hy - hr, hx + hr, hy + hr],
               fill=(215, 145, 85))
    # flanking crystals
    draw_crystal(d, gd, 110, 1280, 520, 150, -22, (150, 230, 255),
                 (55, 95, 175))
    draw_crystal(d, gd, 615, 1280, 560, 160, 24, (255, 160, 215),
                 (130, 60, 150))
    d.polygon([(0, 1100), (720, 1100), (720, 1280), (0, 1280)],
              fill=(12, 8, 30))
    draw_sigil(d, gd, 360, 1150, 185, lt * 6, (150, 240, 255, 220), lw=5)
    draw_sigil(d, gd, 360, 1150, 120, -lt * 9, (255, 205, 120, 200), lw=3)
    draw_traveller(d, gd, cx, base_y, 1.15 + lt * 0.01, t,
                   rim=(255, 215, 140),
                   view="front", arm_up=True, orb=(160, 245, 255))
    img = apply_glow(img, glow, blur=6)
    # Re-draw the traveller as a crisp dark silhouette over the glow so
    # the halo behind cannot wash the cloak into a golden cone.
    d2 = ImageDraw.Draw(img, "RGBA")
    draw_traveller_dark(d2, cx, base_y, 1.15 + lt * 0.01, t,
                        rim=(255, 215, 140),
                        view="front", arm_up=True, orb=(160, 245, 255))
    img = finish_frame(img, frame_idx)
    return camera(img, zoom=1.0 + lt * 0.008, cy_off=-lt * 2)


SHOTS = [shot1, shot2, shot3, shot4, shot5]
BOUNDS = [0, 8, 16, 24, 32, 40]
FADE = 0.5  # dissolve length (seconds) centred on each shot boundary


def frame_at(t, frame_idx):
    """Render frame at global time t (seconds), with dissolves."""
    idx = 4
    for k in range(5):
        if BOUNDS[k] <= t < BOUNDS[k + 1]:
            idx = k
            break
    for b in range(1, 5):
        edge = BOUNDS[b]
        if edge - FADE / 2 <= t < edge + FADE / 2:
            a = SHOTS[b - 1](t, t - BOUNDS[b - 1], frame_idx)
            c = SHOTS[b](t, t - BOUNDS[b], frame_idx)
            return Image.blend(a, c, (t - (edge - FADE / 2)) / FADE)
    return SHOTS[idx](t, t - BOUNDS[idx], frame_idx)


# ------------------------------------------------------------------ audio ----

def _note(freq, dur, kind="sine"):
    n = int(dur * SR)
    tt = np.arange(n) / SR
    if kind == "sine":
        return np.sin(2 * np.pi * freq * tt)
    # warm pad voice: fundamental + soft harmonics, slight detune pair
    sig = np.sin(2 * np.pi * freq * tt)
    sig += 0.5 * np.sin(2 * np.pi * freq * 2 * tt)
    sig += 0.25 * np.sin(2 * np.pi * freq * 3 * tt)
    sig += 0.4 * np.sin(2 * np.pi * freq * 1.0017 * tt)
    return sig / 2.15


def _adsr(n, attack, release):
    env = np.ones(n)
    a = int(attack * SR)
    r = int(release * SR)
    env[:a] = np.linspace(0, 1, a)
    env[-r:] = np.linspace(1, 0, r)
    return env


def _lowpass(x, alpha=0.06):
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc += alpha * (v - acc)
        y[i] = acc
    return y


def make_audio():
    """Synth-pad soundtrack: slow chord pads, pentatonic arpeggio with
    echo, soft bass root. All synthesised with numpy."""
    n = int(DUR * SR)
    mix = np.zeros(n)
    chords = [
        [110.00, 164.81, 196.00, 246.94, 261.63],   # Am9
        [87.31, 110.00, 130.81, 164.81, 196.00],   # Fmaj7
        [130.81, 164.81, 196.00, 246.94, 293.66],  # Cmaj7
        [98.00, 123.47, 146.83, 164.81, 196.00],   # G6
    ]
    chord_len = DUR / len(chords)
    for ci, freqs in enumerate(chords):
        start = int(ci * chord_len * SR)
        end = int(min((ci + 1) * chord_len + 2.0, DUR) * SR)
        seg = np.zeros(end - start)
        for f in freqs:
            seg += _note(f, (end - start) / SR, kind="pad")
        seg *= _adsr(len(seg), 2.0, 2.0)
        mix[start:end] += seg * 0.16
    # bass roots
    roots = [55.00, 43.65, 65.41, 49.00]
    for ci, root in enumerate(roots):
        start = int(ci * chord_len * SR)
        end = int(min((ci + 1) * chord_len + 1.0, DUR) * SR)
        seg = _note(root, (end - start) / SR)
        seg *= _adsr(len(seg), 1.0, 1.0)
        mix[start:end] += seg * 0.22
    # pentatonic arpeggio with echo
    scale = [220.00, 261.63, 293.66, 329.63, 392.00, 440.00, 523.25, 587.33]
    arp = np.zeros(n)
    step = 0.5
    rng = np.random.default_rng(7)
    idx = 0
    pos = 0.0
    pattern = [0, 2, 4, 7, 5, 3, 1, 4, 6, 5, 3, 2]
    while pos < DUR - 1.0:
        f = scale[pattern[idx % len(pattern)]]
        dur_note = 1.4
        nn = int(dur_note * SR)
        s = int(pos * SR)
        env = np.exp(-np.arange(nn) / (SR * 0.45))
        note = _note(f, dur_note) * env
        arp[s:s + nn] += note * 0.30
        pos += step
        idx += 1
    # simple feedback echo: 0.375 s delay, 0.35 feedback, 3 taps
    echo = arp.copy()
    dly = int(0.375 * SR)
    for tap in range(1, 4):
        shift = dly * tap
        echo[shift:] += arp[:-shift] * (0.35 ** tap)
    mix += echo * 0.5
    # gentle shimmer: high octave sparkle, very quiet
    shimmer = np.sin(2 * np.pi * 880 * np.arange(n) / SR) * 0.02
    shimmer *= 0.5 + 0.5 * np.sin(2 * np.pi * 0.07 * np.arange(n) / SR)
    mix += shimmer
    mix = _lowpass(mix, alpha=0.10)
    # master: fade in/out + normalise
    mix *= _adsr(n, 1.5, 2.0)
    peak = np.max(np.abs(mix))
    if peak > 0:
        mix *= 0.85 / peak
    stereo = np.stack([mix, mix], axis=1)
    pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(AUDIO_WAV, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    print(f"audio: {AUDIO_WAV} ({DUR}s)")


# ------------------------------------------------------------------ render ----

def render_video():
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-",
           "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-crf", "20", "-preset", "medium",
           "-movflags", "+faststart", VIDEO_TMP]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(NFRAMES):
            t = i / FPS
            frame = frame_at(t, i)
            proc.stdin.write(frame.convert("RGB").tobytes())
            if i % 120 == 0:
                print(f"frame {i}/{NFRAMES} ({t:.1f}s)", flush=True)
    finally:
        proc.stdin.close()
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg video encode failed (rc={rc})")
    print(f"video (no sound): {VIDEO_TMP}")


def mux_audio():
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-i", VIDEO_TMP, "-i", AUDIO_WAV,
           "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
           "-shortest", VIDEO_OUT]
    subprocess.run(cmd, check=True)
    print(f"video: {VIDEO_OUT}")


def main():
    make_audio()
    render_video()
    mux_audio()
    print(VIDEO_OUT)


if __name__ == "__main__":
    main()
