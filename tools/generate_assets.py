#!/usr/bin/env python3
"""
Asset generator for Royal Ultra Slots (720x720 for R36 Ultra).
Runs on the dev machine (requires Pillow). Outputs lightweight zlib-compressed
RGBA .zimg files + JSON font atlas descriptors so the handheld runtime needs
ZERO Pillow / SDL_image / SDL_ttf dependencies!
"""
import json
import math
import os
import struct
import zlib
from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "royal_ultra_slots", "assets")
os.makedirs(OUT_DIR, exist_ok=True)

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_SERIF_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
if not os.path.exists(FONT_BOLD):
    FONT_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"


def save_zimg(img: Image.Image, filename: str):
    """Save RGBA Pillow image as lossless zlib-compressed .zimg."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    raw = rgba.tobytes("raw", "RGBA")
    comp = zlib.compress(raw, level=9)
    path = os.path.join(OUT_DIR, filename)
    with open(path, "wb") as f:
        f.write(b"ZIMG")
        f.write(struct.pack("<HH", w, h))
        f.write(comp)
    return path, len(comp)


def radial_glow(size, color, radius_frac=0.48, power=2.0, max_alpha=210):
    """Create a smooth radial glow RGBA image."""
    w, h = size
    cx, cy = w / 2.0, h / 2.0
    max_r = min(w, h) * radius_frac
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = img.load()
    r0, g0, b0 = color
    for y in range(h):
        dy = y - cy
        for x in range(w):
            dx = x - cx
            d = math.hypot(dx, dy)
            if d < max_r:
                t = 1.0 - (d / max_r)
                a = int(max_alpha * (t ** power))
                px[x, y] = (r0, g0, b0, a)
    return img


def make_tile_base(bg_top, bg_bot, border_col, glow_col):
    """Create a sleek 256x256 (2x supersampled) dark glass tile base with glow."""
    S = 256
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # Subtle rounded card backdrop
    card = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    margin = 14
    rad = 32
    # Vertical gradient fill inside rounded rect
    grad = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(margin, S - margin):
        t = (y - margin) / max(1, (S - 2 * margin))
        c = tuple(int(bg_top[i] * (1 - t) + bg_bot[i] * t) for i in range(3)) + (235,)
        gd.line([(margin, y), (S - margin, y)], fill=c)
    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([margin, margin, S - margin, S - margin], radius=rad, fill=255)
    img.paste(grad, (0, 0), mask)

    # Inner glow
    glow = radial_glow((S, S), glow_col, radius_frac=0.44, power=1.8, max_alpha=115)
    glow_masked = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    glow_masked.paste(glow, (0, 0), mask)
    img = Image.alpha_composite(img, glow_masked)

    # Top glass gloss highlight
    gloss = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gld = ImageDraw.Draw(gloss)
    gld.ellipse([margin - 20, margin - 45, S - margin + 20, S // 2 - 5], fill=(255, 255, 255, 28))
    gloss_masked = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gloss_masked.paste(gloss, (0, 0), mask)
    img = Image.alpha_composite(img, gloss_masked)

    # Metallic border
    bd = ImageDraw.Draw(img)
    bd.rounded_rectangle([margin, margin, S - margin, S - margin], radius=rad, outline=border_col + (210,), width=4)
    bd.rounded_rectangle([margin + 4, margin + 4, S - margin - 4, S - margin - 4], radius=rad - 4, outline=(255, 255, 255, 45), width=2)
    return img


def draw_text_centered(img, text, cx, cy, font, fill, stroke_fill=(20, 10, 0, 255), stroke_width=6, shadow=True):
    d = ImageDraw.Draw(img)
    bbox = d.textbbox((0, 0), text, font=font, stroke_width=stroke_width)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = cx - tw / 2 - bbox[0]
    ty = cy - th / 2 - bbox[1]
    if shadow:
        sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        sd.text((tx, ty + 6), text, font=font, fill=(0, 0, 0, 190), stroke_width=stroke_width + 2, stroke_fill=(0, 0, 0, 190))
        sh = sh.filter(ImageFilter.GaussianBlur(4))
        img.alpha_composite(sh)
    d = ImageDraw.Draw(img)
    d.text((tx, ty), text, font=font, fill=fill, stroke_width=stroke_width, stroke_fill=stroke_fill)


def draw_star_poly(cx, cy, r_outer, r_inner, points=8, rot=0.0):
    pts = []
    for i in range(points * 2):
        ang = rot + i * math.pi / points - math.pi / 2
        r = r_outer if i % 2 == 0 else r_inner
        pts.append((cx + math.cos(ang) * r, cy + math.sin(ang) * r))
    return pts


def draw_glint(img, cx, cy, size=24, color=(255, 255, 240)):
    gl = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(gl)
    pts = draw_star_poly(cx, cy, size, size * 0.22, points=4)
    d.polygon(pts, fill=color + (245,))
    d.ellipse([cx - size * 0.25, cy - size * 0.25, cx + size * 0.25, cy + size * 0.25], fill=(255, 255, 255, 255))
    img.alpha_composite(gl)


def build_symbols():
    """Generate 10 high-craft 128x128 casino symbols."""
    S = 256
    results = {}

    # 1. 777 - Triple Lucky Seven (Jackpot)
    img = make_tile_base((62, 12, 24), (24, 5, 14), (255, 210, 75), (255, 70, 50))
    f_big7 = ImageFont.truetype(FONT_BOLD, 128)
    f_side7 = ImageFont.truetype(FONT_BOLD, 98)
    draw_text_centered(img, "7", 72, 134, f_side7, (255, 75, 60, 255), stroke_fill=(255, 215, 80, 255), stroke_width=7)
    draw_text_centered(img, "7", 184, 134, f_side7, (255, 75, 60, 255), stroke_fill=(255, 215, 80, 255), stroke_width=7)
    draw_text_centered(img, "7", 128, 122, f_big7, (255, 38, 45, 255), stroke_fill=(255, 232, 110, 255), stroke_width=9)
    # Small gold banner at bottom
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([54, 188, 202, 224], radius=12, fill=(180, 24, 34, 245), outline=(255, 220, 95, 255), width=3)
    draw_text_centered(img, "JACKPOT", 128, 206, ImageFont.truetype(FONT_BOLD, 24), (255, 242, 160, 255), stroke_fill=(70, 10, 0, 255), stroke_width=3, shadow=False)
    draw_glint(img, 164, 62, 26)
    draw_glint(img, 86, 86, 16)
    results["sym_777.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_777.zimg")

    # 2. WILD - Radiant Golden Star Emblem
    img = make_tile_base((58, 22, 88), (22, 8, 44), (255, 215, 90), (255, 185, 40))
    d = ImageDraw.Draw(img)
    # Outer star rays
    d.polygon(draw_star_poly(128, 112, 92, 52, points=10), fill=(255, 170, 25, 255), outline=(255, 242, 170, 255))
    d.polygon(draw_star_poly(128, 112, 74, 38, points=5), fill=(255, 228, 85, 255), outline=(255, 255, 220, 255))
    d.ellipse([96, 80, 160, 144], fill=(255, 246, 175, 230))
    # Ribbon banner
    d.rounded_rectangle([30, 166, 226, 222], radius=16, fill=(140, 28, 175, 250), outline=(255, 225, 95, 255), width=5)
    draw_text_centered(img, "WILD", 128, 194, ImageFont.truetype(FONT_BOLD, 44), (255, 244, 155, 255), stroke_fill=(65, 12, 90, 255), stroke_width=5, shadow=False)
    draw_glint(img, 128, 52, 26)
    results["sym_wild.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_wild.zimg")

    # 3. SCATTER - Emerald & Gold Bonus Orb
    img = make_tile_base((12, 56, 48), (6, 26, 26), (95, 255, 195), (30, 235, 165))
    d = ImageDraw.Draw(img)
    # Golden ring frame
    d.ellipse([48, 28, 208, 188], fill=(235, 178, 38, 255), outline=(255, 245, 175, 255), width=5)
    d.ellipse([62, 42, 194, 174], fill=(16, 180, 120, 255), outline=(140, 255, 210, 255), width=4)
    # Inner emerald facets
    d.polygon([(128, 48), (182, 108), (128, 168), (74, 108)], fill=(48, 235, 160, 255), outline=(210, 255, 235, 255))
    d.polygon([(128, 66), (160, 108), (128, 150), (96, 108)], fill=(155, 255, 215, 235))
    # Ribbon
    d.rounded_rectangle([26, 168, 230, 222], radius=16, fill=(10, 95, 65, 250), outline=(255, 225, 95, 255), width=5)
    draw_text_centered(img, "BONUS", 128, 195, ImageFont.truetype(FONT_BOLD, 38), (255, 244, 155, 255), stroke_fill=(4, 48, 30, 255), stroke_width=5, shadow=False)
    draw_glint(img, 102, 74, 24)
    results["sym_scatter.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_scatter.zimg")

    # 4. DIAMOND - Multi-faceted Sapphire/Ice Diamond
    img = make_tile_base((12, 34, 68), (8, 16, 36), (110, 225, 255), (50, 195, 255))
    d = ImageDraw.Draw(img)
    # Top crown
    top_l, top_r = (72, 56), (184, 56)
    mid_l, mid_r = (36, 108), (220, 108)
    bot = (128, 216)
    c_l, c_r = (94, 108), (162, 108)
    t_m = (128, 56)
    # Facets
    d.polygon([top_l, top_r, mid_r, bot, mid_l], fill=(45, 175, 245, 255))
    d.polygon([top_l, t_m, c_l, mid_l], fill=(135, 230, 255, 255))
    d.polygon([t_m, top_r, mid_r, c_r], fill=(90, 205, 255, 255))
    d.polygon([t_m, c_r, c_l], fill=(215, 248, 255, 255))
    d.polygon([mid_l, c_l, bot], fill=(28, 128, 215, 255))
    d.polygon([c_l, c_r, bot], fill=(75, 195, 255, 255))
    d.polygon([c_r, mid_r, bot], fill=(22, 110, 195, 255))
    # Crisp edge lines
    for a, b in [(top_l, top_r), (top_r, mid_r), (mid_r, bot), (bot, mid_l), (mid_l, top_l),
                 (mid_l, mid_r), (top_l, c_l), (t_m, c_l), (t_m, c_r), (top_r, c_r), (c_l, bot), (c_r, bot)]:
        d.line([a, b], fill=(225, 250, 255, 235), width=3)
    draw_glint(img, 128, 80, 28)
    draw_glint(img, 76, 112, 16)
    results["sym_diamond.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_diamond.zimg")

    # 5. CROWN - Royal Gold Crown with Gems
    img = make_tile_base((54, 16, 62), (24, 8, 32), (255, 205, 70), (245, 175, 40))
    d = ImageDraw.Draw(img)
    # Velvet cap behind crown
    d.ellipse([66, 66, 190, 170], fill=(155, 18, 52, 255))
    # Gold crown body
    crown_pts = [(46, 176), (34, 84), (82, 124), (128, 58), (174, 124), (222, 84), (210, 176)]
    d.polygon(crown_pts, fill=(248, 192, 42, 255), outline=(255, 242, 160, 255))
    # Shadow fold on right side
    d.polygon([(128, 58), (174, 124), (222, 84), (210, 176), (128, 176)], fill=(218, 152, 22, 120))
    # Base band
    d.rounded_rectangle([42, 168, 214, 204], radius=12, fill=(225, 162, 25, 255), outline=(255, 240, 155, 255), width=4)
    # Pearls on tips
    for px, py, pr in [(34, 80, 12), (128, 54, 15), (222, 80, 12)]:
        d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(255, 235, 125, 255), outline=(255, 255, 230, 255), width=3)
    # Jewels on band
    for jx, col in [(76, (50, 220, 255)), (128, (255, 45, 75)), (180, (50, 235, 130))]:
        d.ellipse([jx - 12, 174, jx + 12, 198], fill=col + (255,), outline=(255, 250, 210, 255), width=2)
    draw_glint(img, 128, 54, 24)
    results["sym_crown.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_crown.zimg")

    # 6. BELL - Golden Liberty Bell
    img = make_tile_base((58, 38, 12), (26, 16, 6), (255, 210, 85), (255, 185, 35))
    d = ImageDraw.Draw(img)
    # Top loop
    d.ellipse([110, 32, 146, 68], outline=(255, 220, 95, 255), width=8)
    # Clapper
    d.ellipse([108, 180, 148, 220], fill=(185, 120, 18, 255), outline=(255, 225, 110, 255), width=4)
    # Bell dome + flare
    d.pieslice([62, 52, 194, 180], 180, 360, fill=(248, 195, 48, 255))
    d.polygon([(62, 116), (194, 116), (218, 184), (38, 184)], fill=(245, 186, 38, 255))
    # Specular highlight stripe
    d.polygon([(84, 78), (104, 78), (82, 178), (56, 178)], fill=(255, 245, 180, 150))
    # Rim
    d.rounded_rectangle([34, 174, 222, 198], radius=12, fill=(255, 215, 78, 255), outline=(170, 105, 10, 255), width=4)
    # Outline highlight
    d.arc([62, 52, 194, 180], 180, 360, fill=(255, 245, 185, 255), width=4)
    # Red festive ribbon bow at top
    d.ellipse([90, 44, 126, 70], fill=(225, 35, 55, 255), outline=(255, 180, 180, 255), width=2)
    d.ellipse([130, 44, 166, 70], fill=(225, 35, 55, 255), outline=(255, 180, 180, 255), width=2)
    d.ellipse([118, 48, 138, 68], fill=(255, 75, 90, 255))
    draw_glint(img, 94, 96, 22)
    results["sym_bell.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_bell.zimg")

    # 7. BAR - Triple Gold/Obsidian Vegas BAR
    img = make_tile_base((32, 30, 46), (14, 12, 22), (245, 200, 80), (245, 180, 60))
    d = ImageDraw.Draw(img)
    f_bar = ImageFont.truetype(FONT_BOLD, 34)
    for idx, y0 in enumerate([44, 102, 160]):
        x0, x1 = 42, 214
        y1 = y0 + 48
        # Gold ingot bezel
        d.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=(245, 195, 55, 255), outline=(255, 245, 180, 255), width=3)
        d.rounded_rectangle([x0 + 6, y0 + 6, x1 - 6, y1 - 6], radius=6, fill=(22, 20, 32, 255))
        draw_text_centered(img, "BAR", 128, (y0 + y1) // 2, f_bar, (255, 232, 120, 255), stroke_fill=(120, 75, 0, 255), stroke_width=2, shadow=False)
    draw_glint(img, 200, 52, 20)
    results["sym_bar.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_bar.zimg")

    # 8. HORSESHOE - Polished Silver-Gold Lucky Horseshoe
    img = make_tile_base((18, 36, 58), (10, 18, 34), (175, 210, 255), (120, 175, 255))
    d = ImageDraw.Draw(img)
    # Thick U-shape using pieslice/arc technique
    hs = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hs)
    hd.ellipse([44, 38, 212, 206], fill=(225, 235, 248, 255), outline=(255, 255, 255, 255), width=5)
    hd.rectangle([44, 122, 212, 212], fill=(225, 235, 248, 255))
    # Cut inner hole
    hd.ellipse([80, 74, 176, 170], fill=(0, 0, 0, 0))
    hd.rectangle([80, 122, 176, 220], fill=(0, 0, 0, 0))
    # Gold tips at bottom
    hd.rounded_rectangle([40, 186, 84, 216], radius=8, fill=(250, 198, 52, 255), outline=(255, 245, 175, 255), width=3)
    hd.rounded_rectangle([172, 186, 216, 216], radius=8, fill=(250, 198, 52, 255), outline=(255, 245, 175, 255), width=3)
    # Nail studs
    for sx, sy in [(58, 155), (60, 118), (78, 76), (128, 56), (178, 76), (196, 118), (198, 155)]:
        hd.ellipse([sx - 6, sy - 6, sx + 6, sy + 6], fill=(45, 75, 130, 255), outline=(255, 255, 255, 220), width=2)
    img.alpha_composite(hs)
    draw_glint(img, 84, 62, 22)
    results["sym_horseshoe.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_horseshoe.zimg")

    # 9. CLOVER - Emerald 4-Leaf Lucky Clover
    img = make_tile_base((12, 52, 28), (6, 24, 14), (95, 240, 125), (45, 225, 95))
    d = ImageDraw.Draw(img)
    # Stem
    d.line([(128, 132), (138, 190), (160, 218)], fill=(40, 175, 70, 255), width=14, joint="curve")
    d.line([(128, 132), (138, 190), (160, 218)], fill=(120, 245, 140, 255), width=5, joint="curve")
    # 4 heart-like leaves
    leaves = [(128, 78), (178, 122), (128, 166), (78, 122)]
    for lx, ly in leaves:
        d.ellipse([lx - 42, ly - 42, lx + 42, ly + 42], fill=(28, 195, 78, 255), outline=(145, 255, 165, 255), width=4)
        d.ellipse([lx - 26, ly - 28, lx + 12, ly + 8], fill=(95, 245, 135, 125))
    # Center bright gem dot
    d.ellipse([112, 106, 144, 138], fill=(175, 255, 185, 255), outline=(255, 255, 255, 230), width=3)
    draw_glint(img, 108, 70, 20)
    results["sym_clover.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_clover.zimg")

    # 10. CHERRY - Glossy Neon Ruby Cherries
    img = make_tile_base((58, 14, 34), (24, 6, 18), (255, 105, 145), (255, 45, 95))
    d = ImageDraw.Draw(img)
    # Stems
    d.line([(86, 146), (118, 72), (146, 48)], fill=(115, 215, 85, 255), width=10, joint="curve")
    d.line([(168, 158), (154, 86), (146, 48)], fill=(95, 195, 70, 255), width=10, joint="curve")
    # Leaf
    d.polygon([(142, 48), (195, 38), (212, 74), (168, 86)], fill=(45, 205, 85, 255), outline=(165, 255, 175, 255))
    d.line([(146, 52), (196, 66)], fill=(170, 255, 180, 220), width=3)
    # Two glossy cherries
    for cx, cy, r in [(86, 168, 48), (168, 176, 48)]:
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(225, 18, 52, 255), outline=(255, 135, 155, 255), width=4)
        # Deeper lower shadow
        d.pieslice([cx - r + 4, cy - r + 4, cx + r - 4, cy + r - 4], 20, 160, fill=(145, 8, 28, 135))
        # Specular shine oval
        d.ellipse([cx - r + 14, cy - r + 12, cx - r + 38, cy - r + 32], fill=(255, 230, 235, 220))
        d.ellipse([cx - r + 24, cy - r + 36, cx - r + 34, cy - r + 46], fill=(255, 215, 225, 170))
    draw_glint(img, 70, 144, 18)
    results["sym_cherry.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_cherry.zimg")

    # Coin & Spark sprites
    coin = Image.new("RGBA", (72, 72), (0, 0, 0, 0))
    cd = ImageDraw.Draw(coin)
    cd.ellipse([4, 4, 68, 68], fill=(248, 192, 35, 255), outline=(255, 245, 165, 255), width=5)
    cd.ellipse([14, 14, 58, 58], fill=(220, 155, 18, 255), outline=(255, 235, 130, 255), width=3)
    draw_text_centered(coin, "$", 36, 36, ImageFont.truetype(FONT_BOLD, 34), (255, 248, 185, 255), stroke_fill=(140, 85, 0, 255), stroke_width=2, shadow=False)
    results["coin.zimg"] = save_zimg(coin.resize((36, 36), Image.LANCZOS), "coin.zimg")

    spark = radial_glow((64, 64), (255, 240, 180), radius_frac=0.48, power=2.4, max_alpha=240)
    draw_glint(spark, 32, 32, 26, (255, 255, 255))
    results["spark.zimg"] = save_zimg(spark.resize((48, 48), Image.LANCZOS), "spark.zimg")

    return results


def build_cabinet_bg():
    """Generate the luxury 720x720 casino cabinet backdrop."""
    W, H = 720, 720
    img = Image.new("RGBA", (W, H), (14, 10, 28, 255))
    px = img.load()

    # Radial midnight purple/indigo casino backdrop
    cx, cy = W / 2.0, H * 0.42
    for y in range(H):
        for x in range(W):
            d = math.hypot((x - cx) / 480.0, (y - cy) / 480.0)
            t = max(0.0, min(1.0, 1.0 - d * 0.95))
            r = int(14 + 38 * t * t)
            g = int(9 + 14 * t * t)
            b = int(32 + 54 * t * t)
            # Subtle diamond pattern in outer area
            if ((x + y) % 24 == 0) or ((x - y) % 24 == 0):
                r = min(255, r + 5)
                b = min(255, b + 8)
            px[x, y] = (r, g, b, 255)

    d = ImageDraw.Draw(img)

    # Top marquee header panel (y: 8..98)
    d.rounded_rectangle([18, 8, 702, 98], radius=18, fill=(28, 12, 46, 245), outline=(235, 185, 58, 255), width=3)
    d.rounded_rectangle([24, 14, 696, 92], radius=14, outline=(255, 232, 130, 95), width=1)
    # Jackpot gold pill inside top marquee
    d.rounded_rectangle([225, 54, 495, 88], radius=14, fill=(48, 16, 18, 255), outline=(255, 205, 65, 255), width=2)

    # Outer reel cabinet metallic frame (x: 18..702, y: 108..504)
    d.rounded_rectangle([18, 108, 702, 504], radius=18, fill=(38, 24, 14, 255), outline=(245, 198, 68, 255), width=4)
    d.rounded_rectangle([24, 114, 696, 498], radius=14, fill=(10, 8, 20, 255), outline=(145, 98, 24, 255), width=2)

    # Inner reel bay (x: 42..678, y: 120..492 -> width 636, height 372)
    # 5 reels of 124px + 4 gaps of 4px = 620 + 16 = 636px!
    # 3 rows of 124px = 372px!
    bay_x0, bay_y0, bay_x1, bay_y1 = 42, 120, 678, 492
    d.rectangle([bay_x0, bay_y0, bay_x1, bay_y1], fill=(12, 11, 24, 255))

    # Subtle vertical gold reel dividers
    for i in range(1, 5):
        lx = bay_x0 + i * 124 + (i - 1) * 4
        d.rectangle([lx, bay_y0, lx + 3, bay_y1], fill=(95, 70, 26, 255))
        d.line([(lx + 1, bay_y0), (lx + 1, bay_y1)], fill=(235, 190, 75, 180), width=1)

    # Subtle reel drum cylindrical shading (saved separately as overlay so it sits OVER symbols!)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for dy in range(44):
        alpha = int(145 * ((1.0 - dy / 44.0) ** 1.8))
        sd.line([(bay_x0, bay_y0 + dy), (bay_x1, bay_y0 + dy)], fill=(4, 2, 12, alpha))
        sd.line([(bay_x0, bay_y1 - dy), (bay_x1, bay_y1 - dy)], fill=(4, 2, 12, alpha))
    # Subtle glass sheen line
    sd.rectangle([bay_x0, bay_y0, bay_x1, bay_y1], outline=(255, 220, 115, 120), width=2)
    save_zimg(shade, "reel_shade.zimg")

    # Info ticker strip (y: 512..560)
    d.rounded_rectangle([18, 512, 702, 560], radius=12, fill=(16, 12, 32, 245), outline=(145, 112, 220, 195), width=2)

    # Bottom HUD deck (y: 568..680)
    d.rounded_rectangle([18, 568, 702, 680], radius=16, fill=(22, 14, 38, 250), outline=(235, 185, 58, 245), width=3)
    # 4 recessed digital LCD boxes: CREDITS, BET, LINES, WIN
    boxes = [
        (30, 578, 212, 670),   # CREDITS (wider)
        (222, 578, 376, 670),  # BET
        (386, 578, 514, 670),  # LINES
        (524, 578, 690, 670),  # WIN
    ]
    for bx0, by0, bx1, by1 in boxes:
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=10, fill=(10, 9, 20, 255), outline=(135, 98, 32, 220), width=2)

    # Bottom controls legend strip (y: 686..714)
    d.rounded_rectangle([18, 686, 702, 714], radius=8, fill=(14, 10, 26, 230), outline=(85, 70, 130, 160), width=1)

    return save_zimg(img, "bg_cabinet.zimg")


def build_font_atlas(name: str, font_path: str, size: int, stroke_w: int = 0):
    """Render a crisp white anti-aliased bitmap font atlas (.zimg + .json metrics)."""
    chars = (
        " !\"#$%&'()*+,-./0123456789:;<=>?@"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`"
        "abcdefghijklmnopqrstuvwxyz{|}~"
        "ÁÉÍÓÚÜÑáéíóúüñ¡¿€×·•★♥♦♣♠…◄►▲▼"
    )
    font = ImageFont.truetype(font_path, size)
    pad = 4 + stroke_w
    # Measure each glyph
    tmp = Image.new("RGBA", (size * 3, size * 3), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    glyphs = {}
    ascent, descent = font.getmetrics()
    line_h = ascent + descent + pad * 2

    # Pack into rows of width 1024
    atlas_w = 1024
    x, y = 2, 2
    placements = []
    for ch in chars:
        adv = max(1, int(math.ceil(td.textlength(ch, font=font))))
        bbox = td.textbbox((0, 0), ch, font=font, stroke_width=stroke_w)
        gw = max(1, (bbox[2] - bbox[0]) + pad * 2)
        gh = max(1, (bbox[3] - bbox[1]) + pad * 2)
        if x + gw + 2 > atlas_w:
            x = 2
            y += line_h + 4
        placements.append((ch, x, y, gw, gh, bbox[0], bbox[1], adv))
        x += gw + 2

    atlas_h = y + line_h + 4
    # Round height up to next multiple of 16
    atlas_h = ((atlas_h + 15) // 16) * 16
    atlas = Image.new("RGBA", (atlas_w, atlas_h), (0, 0, 0, 0))
    ad = ImageDraw.Draw(atlas)

    for ch, gx, gy, gw, gh, bx0, by0, adv in placements:
        draw_x = gx + pad - bx0
        draw_y = gy + pad - by0
        if stroke_w > 0:
            ad.text((draw_x, draw_y), ch, font=font, fill=(255, 255, 255, 255), stroke_width=stroke_w, stroke_fill=(12, 8, 20, 255))
        else:
            ad.text((draw_x, draw_y), ch, font=font, fill=(255, 255, 255, 255))
        glyphs[ch] = {
            "x": gx, "y": gy, "w": gw, "h": gh,
            "ox": bx0 - pad, "oy": by0 - pad, "adv": adv
        }

    zpath, zlen = save_zimg(atlas, f"{name}.zimg")
    meta = {"size": size, "line_h": ascent + descent, "ascent": ascent, "glyphs": glyphs}
    mpath = os.path.join(OUT_DIR, f"{name}.json")
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))
    return zpath, zlen, (atlas_w, atlas_h)


def main():
    print("Generating Royal Ultra Slots assets...")
    sym_res = build_symbols()
    for k, (p, sz) in sym_res.items():
        print(f"  {k}: {sz:,} bytes")
    bg_p, bg_sz = build_cabinet_bg()
    print(f"  bg_cabinet.zimg: {bg_sz:,} bytes")

    for fname, sz, sw in [
        ("font_small", 15, 0),
        ("font_ui", 21, 0),
        ("font_med", 28, 1),
        ("font_title", 38, 2),
        ("font_big", 56, 3),
    ]:
        zp, zlen, dims = build_font_atlas(fname, FONT_BOLD, sz, stroke_w=sw)
        print(f"  {fname}.zimg ({dims[0]}x{dims[1]}): {zlen:,} bytes")

    print("Done! All assets saved to:", OUT_DIR)


if __name__ == "__main__":
    main()
