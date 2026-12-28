#!/usr/bin/env python3
"""
Asset generator for Royal Ultra 2027 — Giant 2D New Year Edition (720x720 for R36 Ultra).
Removes the top marquee banner so the 5x3 2D reel window is HUGE (666x492 px,
cells 130x160 px natively rendered at 2x supersampling = 260x320 -> 130x160 with
zero stretching distortion!).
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
if not os.path.exists(FONT_BOLD):
    FONT_BOLD = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

# Giant 2D symbol native size: 130x160 (generated at 2x = 260x320 for razor-sharp AA)
SYM_W, SYM_H = 130, 160
SW, SH = SYM_W * 2, SYM_H * 2  # 260 x 320


def save_zimg(img: Image.Image, filename: str):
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


def radial_glow(size, color, radius_frac=0.48, power=2.0, max_alpha=215):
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


def make_2d_tile_base(bg_top, bg_bot, border_col, glow_col):
    """Create a bright, high-contrast 260x320 2D tile base for giant 5x3 reels."""
    img = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    margin = 10
    rad = 30

    grad = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(margin, SH - margin):
        t = (y - margin) / max(1, (SH - 2 * margin))
        c = tuple(int(bg_top[i] * (1 - t) + bg_bot[i] * t) for i in range(3)) + (248,)
        gd.line([(margin, y), (SW - margin, y)], fill=c)

    mask = Image.new("L", (SW, SH), 0)
    ImageDraw.Draw(mask).rounded_rectangle([margin, margin, SW - margin, SH - margin], radius=rad, fill=255)
    img.paste(grad, (0, 0), mask)

    glow = radial_glow((SW, SH), glow_col, radius_frac=0.52, power=1.7, max_alpha=125)
    gm = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    gm.paste(glow, (0, 0), mask)
    img = Image.alpha_composite(img, gm)

    gloss = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    ImageDraw.Draw(gloss).ellipse([margin - 20, margin - 60, SW - margin + 20, SH // 2 - 10], fill=(255, 255, 255, 34))
    glm = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    glm.paste(gloss, (0, 0), mask)
    img = Image.alpha_composite(img, glm)

    bd = ImageDraw.Draw(img)
    bd.rounded_rectangle([margin, margin, SW - margin, SH - margin], radius=rad, outline=border_col + (235,), width=5)
    bd.rounded_rectangle([margin + 5, margin + 5, SW - margin - 5, SH - margin - 5], radius=rad - 5, outline=(255, 255, 255, 55), width=2)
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
        ImageDraw.Draw(sh).text(
            (tx, ty + 6), text, font=font, fill=(0, 0, 0, 190),
            stroke_width=stroke_width + 2, stroke_fill=(0, 0, 0, 190)
        )
        sh = sh.filter(ImageFilter.GaussianBlur(4))
        img.alpha_composite(sh)
    ImageDraw.Draw(img).text((tx, ty), text, font=font, fill=fill, stroke_width=stroke_width, stroke_fill=stroke_fill)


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
    d.polygon(draw_star_poly(cx, cy, size, size * 0.22, points=4), fill=color + (245,))
    d.ellipse([cx - size * 0.24, cy - size * 0.24, cx + size * 0.24, cy + size * 0.24], fill=(255, 255, 255, 255))
    img.alpha_composite(gl)


def build_symbols():
    """Generate 10 giant crisp 2D New Year 2026-2027 symbols (130x160)."""
    cx, cy = SW // 2, SH // 2  # 130, 160
    results = {}

    # 1. sym_777 -> "2027" GRAND JACKPOT
    img = make_2d_tile_base((84, 16, 30), (30, 6, 18), (255, 220, 82), (255, 145, 42))
    d = ImageDraw.Draw(img)
    for i in range(12):
        ang = i * math.tau / 12
        x1, y1 = cx + math.cos(ang) * 34, 134 + math.sin(ang) * 34
        x2, y2 = cx + math.cos(ang) * 102, 134 + math.sin(ang) * 102
        d.line([(x1, y1), (x2, y2)], fill=(255, 218, 98, 140), width=4)
        d.ellipse([x2 - 5, y2 - 5, x2 + 5, y2 + 5], fill=(255, 248, 180, 225))
    draw_text_centered(img, "2027", cx, 136, ImageFont.truetype(FONT_BOLD, 80), (255, 234, 94, 255), stroke_fill=(150, 18, 24, 255), stroke_width=8)
    d.rounded_rectangle([34, 222, SW - 34, 276], radius=16, fill=(190, 22, 40, 252), outline=(255, 230, 108, 255), width=4)
    draw_text_centered(img, "JACKPOT", cx, 249, ImageFont.truetype(FONT_BOLD, 30), (255, 248, 180, 255), stroke_fill=(70, 8, 8, 255), stroke_width=3, shadow=False)
    draw_glint(img, 54, 72, 24)
    draw_glint(img, SW - 54, 72, 26)
    results["sym_777.zimg"] = save_zimg(img.resize((SYM_W, SYM_H), Image.LANCZOS), "sym_777.zimg")

    # 2. sym_wild -> Fuegos Artificiales WILD 2027
    img = make_2d_tile_base((48, 18, 92), (18, 6, 44), (255, 222, 95), (255, 170, 58))
    d = ImageDraw.Draw(img)
    colors_fw = [(255, 225, 75), (90, 240, 255), (255, 95, 195), (110, 255, 165)]
    for i in range(16):
        ang = i * math.tau / 16
        col = colors_fw[i % len(colors_fw)]
        r_end = 98 if i % 2 == 0 else 76
        x2, y2 = cx + math.cos(ang) * r_end, 132 + math.sin(ang) * r_end
        d.line([(cx, 132), (x2, y2)], fill=col + (248,), width=6 if i % 2 == 0 else 4)
        d.ellipse([x2 - 8, y2 - 8, x2 + 8, y2 + 8], fill=(255, 255, 240, 255), outline=col + (255,), width=2)
    d.polygon(draw_star_poly(cx, 132, 50, 24, points=5), fill=(255, 240, 122, 255), outline=(255, 255, 240, 255))
    d.rounded_rectangle([26, 218, SW - 26, 280], radius=18, fill=(140, 26, 180, 252), outline=(255, 230, 102, 255), width=5)
    draw_text_centered(img, "WILD", cx, 249, ImageFont.truetype(FONT_BOLD, 46), (255, 248, 165, 255), stroke_fill=(55, 8, 82, 255), stroke_width=5, shadow=False)
    draw_glint(img, cx, 56, 24)
    results["sym_wild.zimg"] = save_zimg(img.resize((SYM_W, SYM_H), Image.LANCZOS), "sym_wild.zimg")

    # 3. sym_scatter -> Reloj de Medianoche 12:00 BONUS
    img = make_2d_tile_base((12, 58, 62), (6, 24, 36), (108, 255, 208), (42, 238, 188))
    d = ImageDraw.Draw(img)
    d.ellipse([cx - 18, 26, cx + 18, 56], outline=(255, 222, 95, 255), width=7)
    d.ellipse([cx - 86, 46, cx + 86, 218], fill=(244, 188, 44, 255), outline=(255, 248, 185, 255), width=5)
    d.ellipse([cx - 72, 60, cx + 72, 204], fill=(248, 245, 232, 255), outline=(170, 115, 20, 255), width=3)
    for i in range(12):
        ang = i * math.tau / 12 - math.pi / 2
        r0 = 54 if i % 3 == 0 else 61
        d.line([(cx + math.cos(ang) * r0, 132 + math.sin(ang) * r0),
                (cx + math.cos(ang) * 67, 132 + math.sin(ang) * 67)],
               fill=(35, 22, 48, 255), width=5 if i % 3 == 0 else 3)
    d.line([(cx, 132), (cx, 76)], fill=(205, 22, 42, 255), width=8)
    d.line([(cx, 132), (cx - 10, 82)], fill=(28, 18, 45, 255), width=8)
    d.ellipse([cx - 10, 122, cx + 10, 142], fill=(228, 168, 25, 255), outline=(80, 45, 0, 255), width=2)
    d.rounded_rectangle([24, 222, SW - 24, 282], radius=18, fill=(10, 108, 76, 252), outline=(255, 230, 102, 255), width=5)
    draw_text_centered(img, "BONUS", cx, 252, ImageFont.truetype(FONT_BOLD, 38), (255, 248, 168, 255), stroke_fill=(4, 48, 32, 255), stroke_width=5, shadow=False)
    draw_glint(img, cx + 56, 74, 24)
    results["sym_scatter.zimg"] = save_zimg(img.resize((SYM_W, SYM_H), Image.LANCZOS), "sym_scatter.zimg")

    # 4. sym_diamond -> Copas de Champaña (Brindis 2027)
    img = make_2d_tile_base((18, 42, 78), (8, 18, 40), (255, 228, 128), (115, 218, 255))
    d = ImageDraw.Draw(img)
    for i in range(8):
        ang = i * math.tau / 8
        d.line([(cx + math.cos(ang) * 16, 66 + math.sin(ang) * 16),
                (cx + math.cos(ang) * 38, 66 + math.sin(ang) * 38)], fill=(255, 242, 148, 240), width=4)
    d.polygon([(52, 92), (108, 78), (104, 178), (72, 184)], fill=(255, 218, 92, 235), outline=(238, 250, 255, 255))
    d.polygon([(56, 90), (106, 78), (105, 108), (62, 118)], fill=(238, 252, 255, 170))
    d.line([(88, 182), (72, 260)], fill=(228, 248, 255, 255), width=8)
    d.line([(44, 260), (102, 268)], fill=(238, 250, 255, 255), width=9)
    d.polygon([(152, 78), (208, 92), (188, 184), (156, 178)], fill=(255, 210, 80, 235), outline=(238, 250, 255, 255))
    d.polygon([(154, 78), (204, 90), (198, 118), (155, 108)], fill=(238, 252, 255, 170))
    d.line([(172, 182), (188, 260)], fill=(228, 248, 255, 255), width=8)
    d.line([(158, 268), (216, 260)], fill=(238, 250, 255, 255), width=9)
    for bx, by, br in [(82, 126, 6), (92, 148, 5), (176, 124, 6), (166, 146, 5), (cx, 44, 6), (112, 54, 5), (148, 54, 5)]:
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=(255, 255, 238, 245))
    draw_glint(img, cx, 72, 26)
    results["sym_diamond.zimg"] = save_zimg(img.resize((SYM_W, SYM_H), Image.LANCZOS), "sym_diamond.zimg")

    # 5. sym_crown -> Corona Dorada VIP 2027
    img = make_2d_tile_base((62, 20, 72), (24, 8, 36), (255, 216, 80), (248, 186, 48))
    d = ImageDraw.Draw(img)
    d.ellipse([60, 86, SW - 60, 212], fill=(170, 22, 58, 255))
    crown_pts = [(42, 220), (30, 108), (82, 156), (cx, 74), (SW - 82, 156), (SW - 30, 108), (SW - 42, 220)]
    d.polygon(crown_pts, fill=(252, 200, 48, 255), outline=(255, 248, 178, 255))
    d.polygon([(cx, 74), (SW - 82, 156), (SW - 30, 108), (SW - 42, 220), (cx, 220)], fill=(215, 148, 20, 125))
    d.rounded_rectangle([38, 210, SW - 38, 254], radius=14, fill=(232, 170, 28, 255), outline=(255, 246, 168, 255), width=4)
    for px, py, pr in [(30, 104, 14), (cx, 70, 17), (SW - 30, 104, 14)]:
        d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(255, 240, 134, 255), outline=(255, 255, 238, 255), width=3)
    for jx, col in [(74, (50, 228, 255)), (cx, (255, 45, 78)), (SW - 74, (55, 242, 138))]:
        d.ellipse([jx - 14, 218, jx + 14, 246], fill=col + (255,), outline=(255, 252, 215, 255), width=2)
    draw_glint(img, cx, 70, 26)
    results["sym_crown.zimg"] = save_zimg(img.resize((SYM_W, SYM_H), Image.LANCZOS), "sym_crown.zimg")

    # 6. sym_bell -> Campana de las 12 Campanadas
    img = make_2d_tile_base((66, 42, 14), (28, 16, 6), (255, 218, 90), (255, 192, 42))
    d = ImageDraw.Draw(img)
    d.ellipse([cx - 20, 40, cx + 20, 80], outline=(255, 226, 100, 255), width=9)
    d.ellipse([cx - 24, 226, cx + 24, 274], fill=(188, 122, 18, 255), outline=(255, 230, 118, 255), width=4)
    d.pieslice([56, 66, SW - 56, 216], 180, 360, fill=(252, 200, 52, 255))
    d.polygon([(56, 142), (SW - 56, 142), (SW - 32, 228), (32, 228)], fill=(248, 190, 40, 255))
    d.polygon([(82, 98), (104, 98), (80, 222), (52, 222)], fill=(255, 248, 192, 160))
    d.rounded_rectangle([28, 218, SW - 28, 246], radius=14, fill=(255, 220, 82, 255), outline=(170, 105, 10, 255), width=4)
    d.arc([56, 66, SW - 56, 216], 180, 360, fill=(255, 248, 195, 255), width=4)
    d.ellipse([86, 56, 126, 86], fill=(235, 35, 58, 255), outline=(255, 190, 190, 255), width=2)
    d.ellipse([134, 56, 174, 86], fill=(235, 35, 58, 255), outline=(255, 190, 190, 255), width=2)
    d.ellipse([118, 60, 142, 84], fill=(255, 80, 95, 255))
    draw_glint(img, 92, 120, 24)
    results["sym_bell.zimg"] = save_zimg(img.resize((SYM_W, SYM_H), Image.LANCZOS), "sym_bell.zimg")

    # 7. sym_bar -> Lingote VIP Fin de Año (2026 / VIP / 2027)
    img = make_2d_tile_base((36, 32, 54), (14, 12, 26), (250, 208, 86), (248, 188, 68))
    d = ImageDraw.Draw(img)
    f_bar = ImageFont.truetype(FONT_BOLD, 38)
    for label, y0, col_txt in [("2026", 54, (200, 228, 255, 255)), ("VIP", 130, (255, 234, 118, 255)), ("2027", 206, (125, 255, 188, 255))]:
        x0, x1, y1 = 36, SW - 36, y0 + 60
        d.rounded_rectangle([x0, y0, x1, y1], radius=12, fill=(246, 200, 60, 255), outline=(255, 248, 190, 255), width=3)
        d.rounded_rectangle([x0 + 7, y0 + 7, x1 - 7, y1 - 7], radius=7, fill=(20, 16, 34, 255))
        draw_text_centered(img, label, cx, (y0 + y1) // 2, f_bar, col_txt, stroke_fill=(35, 20, 0, 255), stroke_width=2, shadow=False)
    draw_glint(img, SW - 48, 64, 22)
    results["sym_bar.zimg"] = save_zimg(img.resize((SYM_W, SYM_H), Image.LANCZOS), "sym_bar.zimg")

    # 8. sym_horseshoe -> 12 Uvas de la Suerte
    img = make_2d_tile_base((48, 20, 72), (18, 8, 36), (208, 138, 255), (170, 88, 255))
    d = ImageDraw.Draw(img)
    d.line([(cx, 82), (cx, 40), (cx + 28, 30)], fill=(128, 90, 48, 255), width=11, joint="curve")
    d.polygon([(cx, 54), (cx + 58, 34), (cx + 76, 76), (cx + 24, 90)], fill=(48, 208, 92, 255), outline=(172, 255, 188, 255))
    grapes = [
        (74, 116), (110, 116), (148, 116), (186, 116),
        (92, 154), (130, 154), (168, 154),
        (104, 192), (156, 192), (130, 198),
        (116, 234), (144, 234),
    ]
    for gx, gy in grapes:
        r = 25
        d.ellipse([gx - r, gy - r, gx + r, gy + r], fill=(142, 40, 215, 255), outline=(224, 170, 255, 255), width=3)
        d.ellipse([gx - 13, gy - 15, gx - 2, gy - 4], fill=(248, 228, 255, 215))
    d.ellipse([176, 220, 230, 274], fill=(244, 188, 36, 255), outline=(255, 248, 188, 255), width=3)
    draw_text_centered(img, "12", 203, 247, ImageFont.truetype(FONT_BOLD, 28), (45, 12, 65, 255), stroke_fill=(255, 246, 188, 255), stroke_width=2, shadow=False)
    draw_glint(img, 94, 108, 20)
    results["sym_horseshoe.zimg"] = save_zimg(img.resize((SYM_W, SYM_H), Image.LANCZOS), "sym_horseshoe.zimg")

    # 9. sym_clover -> Trébol Dorado 2027
    img = make_2d_tile_base((14, 58, 32), (6, 26, 16), (118, 250, 148), (58, 235, 108))
    d = ImageDraw.Draw(img)
    d.line([(cx, 166), (cx + 12, 238), (cx + 38, 274)], fill=(48, 184, 78, 255), width=16, joint="curve")
    d.line([(cx, 166), (cx + 12, 238), (cx + 38, 274)], fill=(138, 252, 158, 255), width=6, joint="curve")
    for lx, ly in [(cx, 102), (cx + 54, 154), (cx, 206), (cx - 54, 154)]:
        d.ellipse([lx - 46, ly - 46, lx + 46, ly + 46], fill=(30, 204, 84, 255), outline=(255, 228, 108, 255), width=4)
        d.ellipse([lx - 28, ly - 30, lx + 14, ly + 10], fill=(115, 252, 150, 135))
    d.ellipse([cx - 18, 136, cx + 18, 172], fill=(255, 230, 108, 255), outline=(255, 255, 238, 240), width=3)
    draw_glint(img, cx - 22, 90, 22)
    results["sym_clover.zimg"] = save_zimg(img.resize((SYM_W, SYM_H), Image.LANCZOS), "sym_clover.zimg")

    # 10. sym_cherry -> Gorro de Fiesta & Confeti 2027
    img = make_2d_tile_base((66, 18, 48), (24, 8, 24), (255, 128, 178), (255, 68, 138))
    d = ImageDraw.Draw(img)
    d.polygon([(cx, 54), (50, 256), (SW - 50, 256)], fill=(236, 34, 80, 255), outline=(255, 230, 108, 255))
    d.line([(92, 144), (174, 164)], fill=(255, 220, 74, 255), width=16)
    d.line([(68, 206), (194, 230)], fill=(65, 228, 255, 255), width=16)
    for bx in range(58, SW - 46, 24):
        d.ellipse([bx - 13, 242, bx + 13, 268], fill=(255, 220, 78, 255), outline=(255, 252, 208, 255), width=2)
    d.polygon(draw_star_poly(cx, 56, 32, 16, points=8), fill=(255, 238, 98, 255), outline=(255, 255, 242, 255))
    for px, py, col in [(50, 96, (90, 240, 255)), (SW - 50, 102, (255, 228, 78)), (46, 174, (110, 255, 168)), (SW - 46, 180, (255, 108, 238))]:
        d.ellipse([px - 9, py - 9, px + 9, py + 9], fill=col + (248,))
    draw_glint(img, cx, 56, 24)
    results["sym_cherry.zimg"] = save_zimg(img.resize((SYM_W, SYM_H), Image.LANCZOS), "sym_cherry.zimg")

    # Coin & Spark
    coin = Image.new("RGBA", (72, 72), (0, 0, 0, 0))
    cd = ImageDraw.Draw(coin)
    cd.ellipse([4, 4, 68, 68], fill=(250, 196, 38, 255), outline=(255, 248, 175, 255), width=5)
    cd.ellipse([14, 14, 58, 58], fill=(224, 158, 18, 255), outline=(255, 238, 135, 255), width=3)
    draw_text_centered(coin, "$", 36, 36, ImageFont.truetype(FONT_BOLD, 34), (255, 248, 190, 255), stroke_fill=(140, 85, 0, 255), stroke_width=2, shadow=False)
    results["coin.zimg"] = save_zimg(coin.resize((36, 36), Image.LANCZOS), "coin.zimg")

    spark = radial_glow((64, 64), (255, 242, 195), radius_frac=0.48, power=2.3, max_alpha=245)
    draw_glint(spark, 32, 32, 26, (255, 255, 255))
    results["spark.zimg"] = save_zimg(spark.resize((48, 48), Image.LANCZOS), "spark.zimg")

    # Action Button Sprites: AUTO START (green/gold) & AUTO STOP (pulsing red)
    def make_btn(fname, label, top_col, bot_col, rim_col, pressed=False):
        bw, bh = 218, 92
        bimg = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bimg)
        bd.rounded_rectangle([2, 6, bw - 2, bh - 2], radius=22, fill=(32, 22, 12, 255), outline=rim_col + (255,), width=3)
        y_off = 6 if pressed else 0
        cap = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        cd2 = ImageDraw.Draw(cap)
        for y in range(6 + y_off, bh - 12 + y_off):
            t = (y - (6 + y_off)) / max(1, (bh - 18))
            c = tuple(int(top_col[i] * (1 - t) + bot_col[i] * t) for i in range(3)) + (255,)
            cd2.line([(8, y), (bw - 8, y)], fill=c)
        cmask = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(cmask).rounded_rectangle([8, 6 + y_off, bw - 8, bh - 12 + y_off], radius=18, fill=255)
        bimg.paste(cap, (0, 0), cmask)
        gl = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        ImageDraw.Draw(gl).ellipse([16, 0 + y_off, bw - 16, 40 + y_off], fill=(255, 255, 255, 70))
        glm = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        glm.paste(gl, (0, 0), cmask)
        bimg = Image.alpha_composite(bimg, glm)
        ImageDraw.Draw(bimg).rounded_rectangle([8, 6 + y_off, bw - 8, bh - 12 + y_off], radius=18, outline=rim_col + (255,), width=3)
        draw_text_centered(bimg, label, bw // 2, 42 + y_off, ImageFont.truetype(FONT_BOLD, 25), (255, 252, 215, 255), stroke_fill=(35, 10, 12, 255), stroke_width=4, shadow=True)
        results[fname] = save_zimg(bimg, fname)

    make_btn("btn_spin_up.zimg", "[A] INICIAR", (36, 195, 112), (16, 122, 68), (150, 255, 198), pressed=False)
    make_btn("btn_spin_down.zimg", "[A] DETENER", (245, 58, 72), (168, 18, 34), (255, 224, 118), pressed=True)

    return results


def build_giant_2d_cabinet_bg():
    """
    Generate the frameless-top 720x720 2D cabinet with MAXIMIZED 5x3 reel bay!
    - NO top marquee sign -> Giant 5x3 Reel Bay starts at y=14..506 (666x492 px!)
      5 reels x 130px + 4 gaps of 4px = 666px (x: 27..693)
      3 rows x 160px + 2 gaps of 4px = 488px (y: 16..504)
    - Info ticker strip: y=514..556
    - Compact HUD + [A] button deck: y=564..682
    - Thin footer bar: y=688..714
    """
    W, H = 720, 720
    img = Image.new("RGBA", (W, H), (10, 7, 24, 255))
    px = img.load()

    cx, cy = W / 2.0, H * 0.45
    for y in range(H):
        for x in range(W):
            d = math.hypot((x - cx) / 500.0, (y - cy) / 500.0)
            t = max(0.0, min(1.0, 1.0 - d * 0.92))
            r = int(10 + 28 * t * t)
            g = int(8 + 14 * t * t)
            b = int(26 + 48 * t * t)
            px[x, y] = (r, g, b, 255)

    d = ImageDraw.Draw(img)

    # Outer gold frame around the GIANT 5x3 2D reel bay (x: 4..716, y: 8..510)
    d.rounded_rectangle([4, 8, 716, 510], radius=16, fill=(28, 18, 14, 255), outline=(248, 204, 76, 255), width=4)
    # Inner dark 2D reel bay (x: 27..693, y: 16..504 -> 666x488)
    bay_x0, bay_y0, bay_x1, bay_y1 = 27, 16, 693, 504
    d.rectangle([bay_x0, bay_y0, bay_x1, bay_y1], fill=(10, 8, 22, 255))

    # Crisp flat 2D vertical gold dividers between the 5 reels
    for i in range(1, 5):
        lx = bay_x0 + i * 130 + (i - 1) * 4
        d.rectangle([lx, bay_y0, lx + 3, bay_y1], fill=(110, 82, 28, 255))
        d.line([(lx + 1, bay_y0), (lx + 1, bay_y1)], fill=(248, 208, 92, 185), width=1)

    # Light subtle 2D edge vignette (keeps all 3 rows 100% bright & crisp!)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for dy in range(18):
        alpha = int(75 * ((1.0 - dy / 18.0) ** 1.8))
        sd.line([(bay_x0, bay_y0 + dy), (bay_x1, bay_y0 + dy)], fill=(4, 2, 12, alpha))
        sd.line([(bay_x0, bay_y1 - dy), (bay_x1, bay_y1 - dy)], fill=(4, 2, 12, alpha))
    sd.rectangle([bay_x0, bay_y0, bay_x1, bay_y1], outline=(255, 224, 118, 165), width=2)
    save_zimg(shade, "reel_shade.zimg")

    # Info Ticker Strip (y: 516..556)
    d.rounded_rectangle([10, 516, 710, 556], radius=10, fill=(18, 12, 36, 248), outline=(175, 138, 245, 215), width=2)

    # Bottom HUD Deck (y: 564..682)
    d.rounded_rectangle([10, 564, 710, 682], radius=14, fill=(22, 14, 42, 252), outline=(245, 198, 72, 250), width=3)
    # 3 recessed LED HUD boxes + right bay for [A] button
    d.rounded_rectangle([20, 574, 196, 672], radius=10, fill=(10, 8, 22, 255), outline=(155, 112, 38, 230), width=2)   # CREDITS
    d.rounded_rectangle([206, 574, 342, 672], radius=10, fill=(10, 8, 22, 255), outline=(155, 112, 38, 230), width=2)  # APUESTA
    d.rounded_rectangle([352, 574, 476, 672], radius=10, fill=(10, 8, 22, 255), outline=(155, 112, 38, 230), width=2)  # PREMIO

    # Footer bar (y: 688..714)
    d.rounded_rectangle([10, 688, 710, 714], radius=7, fill=(12, 8, 24, 240), outline=(95, 78, 145, 170), width=1)

    return save_zimg(img, "bg_cabinet.zimg")


def build_font_atlas(name: str, font_path: str, size: int, stroke_w: int = 0):
    chars = (
        " !\"#$%&'()*+,-./0123456789:;<=>?@"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`"
        "abcdefghijklmnopqrstuvwxyz{|}~"
        "ÁÉÍÓÚÜÑáéíóúüñ¡¿€×·•★♥♦♣♠…◄►▲▼→"
    )
    font = ImageFont.truetype(font_path, size)
    pad = 4 + stroke_w
    tmp = Image.new("RGBA", (size * 3, size * 3), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    glyphs = {}
    ascent, descent = font.getmetrics()
    line_h = ascent + descent + pad * 2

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

    atlas_h = ((y + line_h + 4 + 15) // 16) * 16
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
            "ox": bx0 - pad, "oy": by0 - pad, "adv": adv,
        }

    zpath, zlen = save_zimg(atlas, f"{name}.zimg")
    meta = {"size": size, "line_h": ascent + descent, "ascent": ascent, "glyphs": glyphs}
    with open(os.path.join(OUT_DIR, f"{name}.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, separators=(",", ":"))
    return zpath, zlen, (atlas_w, atlas_h)


def main():
    print("Generating Royal Ultra 2027 (Giant 2D Edition) assets...")
    for k, (p, sz) in build_symbols().items():
        print(f"  {k}: {sz:,} bytes")
    _, bg_sz = build_giant_2d_cabinet_bg()
    print(f"  bg_cabinet.zimg: {bg_sz:,} bytes")

    for fname, sz, sw in [
        ("font_small", 15, 0),
        ("font_ui", 21, 0),
        ("font_med", 28, 1),
        ("font_title", 38, 2),
        ("font_big", 54, 3),
    ]:
        _, zlen, dims = build_font_atlas(fname, FONT_BOLD, sz, stroke_w=sw)
        print(f"  {fname}.zimg ({dims[0]}x{dims[1]}): {zlen:,} bytes")

    print("Done! All Giant 2D 2027 assets saved to:", OUT_DIR)


if __name__ == "__main__":
    main()
