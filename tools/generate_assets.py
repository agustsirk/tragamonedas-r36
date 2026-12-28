#!/usr/bin/env python3
"""
Asset generator for Royal Ultra 2027 — Fin de Año 2026 / Feliz Año Nuevo 2027 Edition.
Generates 3D-shaded casino cabinet art, cylindrical glass reflection overlay,
3D arcade spin button (up/down), 10 festive New Year 2026-2027 HD symbols,
and crisp anti-aliased bitmap font atlases in lossless compressed .zimg format.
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


def make_3d_tile_base(bg_top, bg_bot, border_col, glow_col):
    """Create a 256x256 3D-beveled ivory/midnight drum face tile (2x supersampled)."""
    S = 256
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    margin = 10
    rad = 28

    # Vertical glossy gradient inside rounded drum panel
    grad = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grad)
    for y in range(margin, S - margin):
        t = (y - margin) / max(1, (S - 2 * margin))
        # Subtle curved sheen brighter near middle
        curve = 1.0 + 0.14 * math.sin(t * math.pi)
        c = tuple(min(255, int((bg_top[i] * (1 - t) + bg_bot[i] * t) * curve)) for i in range(3)) + (248,)
        gd.line([(margin, y), (S - margin, y)], fill=c)

    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([margin, margin, S - margin, S - margin], radius=rad, fill=255)
    img.paste(grad, (0, 0), mask)

    # Radial center glow
    glow = radial_glow((S, S), glow_col, radius_frac=0.45, power=1.7, max_alpha=128)
    gm = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gm.paste(glow, (0, 0), mask)
    img = Image.alpha_composite(img, gm)

    # Top curved specular highlight (3D enamel look)
    gloss = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(gloss).ellipse([margin - 24, margin - 52, S - margin + 24, S // 2 - 4], fill=(255, 255, 255, 36))
    glm = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    glm.paste(gloss, (0, 0), mask)
    img = Image.alpha_composite(img, glm)

    # 3D beveled metallic rim
    bd = ImageDraw.Draw(img)
    bd.rounded_rectangle([margin, margin, S - margin, S - margin], radius=rad, outline=border_col + (235,), width=5)
    bd.rounded_rectangle([margin + 5, margin + 5, S - margin - 5, S - margin - 5], radius=rad - 5, outline=(255, 255, 255, 65), width=2)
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
            (tx, ty + 6), text, font=font, fill=(0, 0, 0, 195),
            stroke_width=stroke_width + 2, stroke_fill=(0, 0, 0, 195)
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
    """Generate 10 festive Fin de Año 2026 / Feliz Año Nuevo 2027 HD symbols."""
    S = 256
    results = {}

    # 1. sym_777 -> "2027" GRAND JACKPOT (Fiery Gold & Ruby 3D Emblem)
    img = make_3d_tile_base((78, 14, 28), (28, 5, 16), (255, 218, 82), (255, 140, 40))
    d = ImageDraw.Draw(img)
    # Festive radial firework burst behind 2027
    for i in range(12):
        ang = i * math.tau / 12
        x1, y1 = 128 + math.cos(ang) * 32, 108 + math.sin(ang) * 32
        x2, y2 = 128 + math.cos(ang) * 96, 108 + math.sin(ang) * 96
        d.line([(x1, y1), (x2, y2)], fill=(255, 215, 95, 130), width=4)
        d.ellipse([x2 - 5, y2 - 5, x2 + 5, y2 + 5], fill=(255, 245, 175, 220))
    draw_text_centered(img, "2027", 128, 114, ImageFont.truetype(FONT_BOLD, 74), (255, 232, 92, 255), stroke_fill=(145, 18, 22, 255), stroke_width=8)
    d.rounded_rectangle([38, 176, 218, 222], radius=14, fill=(185, 20, 38, 250), outline=(255, 228, 105, 255), width=4)
    draw_text_centered(img, "JACKPOT", 128, 199, ImageFont.truetype(FONT_BOLD, 28), (255, 246, 175, 255), stroke_fill=(70, 8, 8, 255), stroke_width=3, shadow=False)
    draw_glint(img, 58, 68, 22)
    draw_glint(img, 198, 68, 24)
    results["sym_777.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_777.zimg")

    # 2. sym_wild -> Fuegos Artificiales WILD 2027
    img = make_3d_tile_base((44, 16, 86), (16, 6, 40), (255, 220, 95), (255, 165, 55))
    d = ImageDraw.Draw(img)
    # Multi-color firework burst rays
    colors_fw = [(255, 225, 75), (90, 240, 255), (255, 95, 195), (110, 255, 165)]
    for i in range(16):
        ang = i * math.tau / 16
        col = colors_fw[i % len(colors_fw)]
        r_end = 92 if i % 2 == 0 else 72
        x2, y2 = 128 + math.cos(ang) * r_end, 104 + math.sin(ang) * r_end
        d.line([(128, 104), (x2, y2)], fill=col + (245,), width=6 if i % 2 == 0 else 4)
        d.ellipse([x2 - 7, y2 - 7, x2 + 7, y2 + 7], fill=(255, 255, 240, 255), outline=col + (255,), width=2)
    d.polygon(draw_star_poly(128, 104, 46, 22, points=5), fill=(255, 238, 120, 255), outline=(255, 255, 240, 255))
    d.rounded_rectangle([28, 166, 228, 222], radius=16, fill=(135, 24, 175, 252), outline=(255, 228, 100, 255), width=5)
    draw_text_centered(img, "WILD", 128, 194, ImageFont.truetype(FONT_BOLD, 44), (255, 246, 160, 255), stroke_fill=(55, 8, 82, 255), stroke_width=5, shadow=False)
    draw_glint(img, 128, 48, 22)
    results["sym_wild.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_wild.zimg")

    # 3. sym_scatter -> Reloj de Medianoche 12:00 BONUS
    img = make_3d_tile_base((12, 54, 58), (6, 22, 32), (105, 255, 205), (40, 235, 185))
    d = ImageDraw.Draw(img)
    # Pocket watch crown loop at top
    d.ellipse([112, 18, 144, 46], outline=(255, 220, 95, 255), width=6)
    # Outer gold clock rim
    d.ellipse([48, 34, 208, 194], fill=(242, 185, 42, 255), outline=(255, 248, 185, 255), width=5)
    d.ellipse([60, 46, 196, 182], fill=(245, 242, 228, 255), outline=(170, 115, 20, 255), width=3)
    # Clock hour ticks
    for i in range(12):
        ang = i * math.tau / 12 - math.pi / 2
        r0 = 52 if i % 3 == 0 else 58
        d.line([
            (128 + math.cos(ang) * r0, 114 + math.sin(ang) * r0),
            (128 + math.cos(ang) * 63, 114 + math.sin(ang) * 63),
        ], fill=(35, 22, 48, 255), width=5 if i % 3 == 0 else 3)
    # Clock hands striking 12:00 midnight!
    d.line([(128, 114), (128, 62)], fill=(195, 22, 42, 255), width=7)
    d.line([(128, 114), (120, 68)], fill=(28, 18, 45, 255), width=7)
    d.ellipse([119, 105, 137, 123], fill=(225, 165, 25, 255), outline=(80, 45, 0, 255), width=2)
    # Ribbon
    d.rounded_rectangle([24, 170, 232, 224], radius=16, fill=(10, 105, 75, 252), outline=(255, 228, 100, 255), width=5)
    draw_text_centered(img, "BONUS", 128, 197, ImageFont.truetype(FONT_BOLD, 36), (255, 246, 165, 255), stroke_fill=(4, 48, 32, 255), stroke_width=5, shadow=False)
    draw_glint(img, 176, 62, 22)
    results["sym_scatter.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_scatter.zimg")

    # 4. sym_diamond -> Copas de Champaña (Brindis 2027)
    img = make_3d_tile_base((16, 38, 72), (8, 18, 38), (255, 225, 125), (110, 215, 255))
    d = ImageDraw.Draw(img)
    # Sparkling golden clink burst at top center
    for i in range(8):
        ang = i * math.tau / 8
        d.line([(128 + math.cos(ang) * 14, 52 + math.sin(ang) * 14),
                (128 + math.cos(ang) * 34, 52 + math.sin(ang) * 34)], fill=(255, 240, 145, 235), width=4)
    # Left flute (tilted right)
    d.polygon([(60, 74), (108, 62), (104, 142), (76, 148)], fill=(255, 215, 90, 225), outline=(235, 248, 255, 255))
    d.polygon([(64, 72), (106, 62), (105, 86), (69, 94)], fill=(235, 250, 255, 165))
    d.line([(90, 145), (76, 206)], fill=(225, 245, 255, 255), width=7)
    d.line([(50, 206), (102, 214)], fill=(235, 248, 255, 255), width=8)
    # Right flute (tilted left)
    d.polygon([(148, 62), (196, 74), (180, 148), (152, 142)], fill=(255, 208, 78, 225), outline=(235, 248, 255, 255))
    d.polygon([(150, 62), (192, 72), (187, 94), (151, 86)], fill=(235, 250, 255, 165))
    d.line([(166, 145), (180, 206)], fill=(225, 245, 255, 255), width=7)
    d.line([(154, 214), (206, 206)], fill=(235, 248, 255, 255), width=8)
    # Rising champagne bubbles
    for bx, by, br in [(84, 98, 5), (94, 118, 4), (170, 96, 5), (160, 116, 4), (128, 34, 5), (112, 42, 4), (144, 42, 4)]:
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=(255, 255, 235, 240))
    draw_glint(img, 128, 56, 24)
    results["sym_diamond.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_diamond.zimg")

    # 5. sym_crown -> Corona Dorada VIP 2027
    img = make_3d_tile_base((58, 18, 66), (24, 8, 34), (255, 212, 78), (245, 182, 45))
    d = ImageDraw.Draw(img)
    d.ellipse([66, 66, 190, 170], fill=(165, 20, 56, 255))
    crown_pts = [(46, 176), (34, 84), (82, 124), (128, 56), (174, 124), (222, 84), (210, 176)]
    d.polygon(crown_pts, fill=(250, 198, 46, 255), outline=(255, 245, 175, 255))
    d.polygon([(128, 56), (174, 124), (222, 84), (210, 176), (128, 176)], fill=(215, 148, 20, 125))
    d.rounded_rectangle([42, 168, 214, 206], radius=12, fill=(230, 168, 28, 255), outline=(255, 244, 165, 255), width=4)
    for px, py, pr in [(34, 80, 12), (128, 52, 15), (222, 80, 12)]:
        d.ellipse([px - pr, py - pr, px + pr, py + pr], fill=(255, 238, 130, 255), outline=(255, 255, 235, 255), width=3)
    for jx, col in [(76, (50, 225, 255)), (128, (255, 45, 78)), (180, (55, 240, 135))]:
        d.ellipse([jx - 12, 175, jx + 12, 199], fill=col + (255,), outline=(255, 252, 215, 255), width=2)
    draw_glint(img, 128, 52, 24)
    results["sym_crown.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_crown.zimg")

    # 6. sym_bell -> Campana de las 12 Campanadas
    img = make_3d_tile_base((62, 40, 12), (26, 16, 6), (255, 215, 88), (255, 190, 40))
    d = ImageDraw.Draw(img)
    d.ellipse([110, 30, 146, 66], outline=(255, 224, 98, 255), width=8)
    d.ellipse([108, 180, 148, 220], fill=(185, 120, 18, 255), outline=(255, 228, 115, 255), width=4)
    d.pieslice([62, 52, 194, 180], 180, 360, fill=(250, 198, 50, 255))
    d.polygon([(62, 116), (194, 116), (218, 184), (38, 184)], fill=(246, 188, 38, 255))
    d.polygon([(84, 78), (104, 78), (82, 178), (56, 178)], fill=(255, 248, 190, 155))
    d.rounded_rectangle([34, 174, 222, 198], radius=12, fill=(255, 218, 80, 255), outline=(170, 105, 10, 255), width=4)
    d.arc([62, 52, 194, 180], 180, 360, fill=(255, 248, 195, 255), width=4)
    d.ellipse([90, 44, 126, 70], fill=(230, 35, 58, 255), outline=(255, 185, 185, 255), width=2)
    d.ellipse([130, 44, 166, 70], fill=(230, 35, 58, 255), outline=(255, 185, 185, 255), width=2)
    d.ellipse([118, 48, 138, 68], fill=(255, 78, 92, 255))
    draw_glint(img, 94, 96, 22)
    results["sym_bell.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_bell.zimg")

    # 7. sym_bar -> Lingote VIP Fin de Año (2026 / VIP / 2027)
    img = make_3d_tile_base((34, 30, 50), (14, 12, 24), (248, 205, 85), (248, 185, 65))
    d = ImageDraw.Draw(img)
    f_bar = ImageFont.truetype(FONT_BOLD, 32)
    for label, y0, col_txt in [("2026", 42, (200, 225, 255, 255)), ("VIP", 102, (255, 232, 115, 255)), ("2027", 162, (125, 255, 185, 255))]:
        x0, x1, y1 = 40, 216, y0 + 48
        d.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=(245, 198, 58, 255), outline=(255, 248, 188, 255), width=3)
        d.rounded_rectangle([x0 + 6, y0 + 6, x1 - 6, y1 - 6], radius=6, fill=(20, 16, 32, 255))
        draw_text_centered(img, label, 128, (y0 + y1) // 2, f_bar, col_txt, stroke_fill=(35, 20, 0, 255), stroke_width=2, shadow=False)
    draw_glint(img, 202, 50, 20)
    results["sym_bar.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_bar.zimg")

    # 8. sym_horseshoe -> 12 Uvas de la Suerte (Tradición Fin de Año!)
    img = make_3d_tile_base((44, 18, 66), (18, 8, 34), (205, 135, 255), (165, 85, 255))
    d = ImageDraw.Draw(img)
    # Vine stem & emerald leaf
    d.line([(128, 64), (128, 32), (154, 24)], fill=(125, 88, 45, 255), width=10, joint="curve")
    d.polygon([(128, 44), (182, 26), (198, 62), (150, 74)], fill=(45, 205, 90, 255), outline=(170, 255, 185, 255))
    # 12 glossy grapes arranged in a lush triangular cluster (4 + 3 + 3 + 2 -> 12!)
    grapes = [
        (78, 92), (112, 92), (144, 92), (178, 92),
        (94, 124), (128, 124), (162, 124),
        (106, 156), (150, 156), (128, 160),
        (116, 188), (140, 188),
    ]
    for gx, gy in grapes:
        r = 22
        d.ellipse([gx - r, gy - r, gx + r, gy + r], fill=(138, 38, 210, 255), outline=(220, 165, 255, 255), width=3)
        d.ellipse([gx - 12, gy - 14, gx - 2, gy - 4], fill=(245, 225, 255, 210))
    # Tiny golden "12" badge
    d.ellipse([172, 168, 220, 216], fill=(240, 185, 35, 255), outline=(255, 248, 185, 255), width=3)
    draw_text_centered(img, "12", 196, 192, ImageFont.truetype(FONT_BOLD, 24), (45, 12, 65, 255), stroke_fill=(255, 245, 185, 255), stroke_width=2, shadow=False)
    draw_glint(img, 96, 84, 18)
    results["sym_horseshoe.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_horseshoe.zimg")

    # 9. sym_clover -> Trébol Dorado de la Suerte 2027
    img = make_3d_tile_base((12, 54, 30), (6, 24, 14), (115, 248, 145), (55, 232, 105))
    d = ImageDraw.Draw(img)
    d.line([(128, 132), (138, 190), (160, 218)], fill=(45, 180, 75, 255), width=14, joint="curve")
    d.line([(128, 132), (138, 190), (160, 218)], fill=(135, 250, 155, 255), width=5, joint="curve")
    for lx, ly in [(128, 78), (178, 122), (128, 166), (78, 122)]:
        d.ellipse([lx - 42, ly - 42, lx + 42, ly + 42], fill=(28, 200, 82, 255), outline=(255, 225, 105, 255), width=4)
        d.ellipse([lx - 26, ly - 28, lx + 12, ly + 8], fill=(110, 250, 145, 130))
    d.ellipse([112, 106, 144, 138], fill=(255, 228, 105, 255), outline=(255, 255, 235, 240), width=3)
    draw_glint(img, 108, 70, 20)
    results["sym_clover.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_clover.zimg")

    # 10. sym_cherry -> Gorro de Fiesta & Confeti 2027
    img = make_3d_tile_base((62, 16, 44), (24, 8, 24), (255, 125, 175), (255, 65, 135))
    d = ImageDraw.Draw(img)
    # Party cone hat
    d.polygon([(128, 42), (56, 204), (200, 204)], fill=(232, 32, 78, 255), outline=(255, 228, 105, 255))
    # Festive diagonal gold stripes clipped via overlay lines
    d.line([(96, 114), (168, 132)], fill=(255, 218, 72, 255), width=14)
    d.line([(74, 164), (186, 186)], fill=(65, 225, 255, 255), width=14)
    # Brim frill balls
    for bx in range(62, 202, 22):
        d.ellipse([bx - 12, 192, bx + 12, 216], fill=(255, 218, 75, 255), outline=(255, 252, 205, 255), width=2)
    # Sparkling pom-pom on tip
    d.polygon(draw_star_poly(128, 44, 28, 14, points=8), fill=(255, 235, 95, 255), outline=(255, 255, 240, 255))
    # Confetti dots around hat
    for cx, cy, col in [(56, 76, (90, 240, 255)), (198, 80, (255, 225, 75)), (52, 138, (110, 255, 165)), (204, 144, (255, 105, 235))]:
        d.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], fill=col + (245,))
    draw_glint(img, 128, 44, 22)
    results["sym_cherry.zimg"] = save_zimg(img.resize((128, 128), Image.LANCZOS), "sym_cherry.zimg")

    # Coin & Spark sprites
    coin = Image.new("RGBA", (72, 72), (0, 0, 0, 0))
    cd = ImageDraw.Draw(coin)
    cd.ellipse([4, 4, 68, 68], fill=(250, 196, 38, 255), outline=(255, 248, 175, 255), width=5)
    cd.ellipse([14, 14, 58, 58], fill=(224, 158, 18, 255), outline=(255, 238, 135, 255), width=3)
    draw_text_centered(coin, "$", 36, 36, ImageFont.truetype(FONT_BOLD, 34), (255, 248, 190, 255), stroke_fill=(140, 85, 0, 255), stroke_width=2, shadow=False)
    results["coin.zimg"] = save_zimg(coin.resize((36, 36), Image.LANCZOS), "coin.zimg")

    spark = radial_glow((64, 64), (255, 242, 195), radius_frac=0.48, power=2.3, max_alpha=245)
    draw_glint(spark, 32, 32, 26, (255, 255, 255))
    results["spark.zimg"] = save_zimg(spark.resize((48, 48), Image.LANCZOS), "spark.zimg")

    # 3D Illuminated Physical Spin Button (UP and PRESSED states)
    for pressed, fname in [(False, "btn_spin_up.zimg"), (True, "btn_spin_down.zimg")]:
        bw, bh = 216, 86
        bimg = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        bd = ImageDraw.Draw(bimg)
        # 3D chrome housing bezel
        bd.rounded_rectangle([2, 8, bw - 2, bh - 2], radius=24, fill=(48, 34, 16, 255), outline=(245, 202, 82, 255), width=3)
        # Button 3D side extrusion
        y_off = 8 if pressed else 0
        if not pressed:
            bd.rounded_rectangle([10, 16, bw - 10, bh - 8], radius=20, fill=(145, 18, 32, 255))
        # Glossy dome top cap
        cap_top = (255, 92, 65) if pressed else (255, 65, 72)
        cap_bot = (205, 22, 42) if pressed else (175, 14, 34)
        cap = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        cd2 = ImageDraw.Draw(cap)
        for y in range(6 + y_off, bh - 16 + y_off):
            t = (y - (6 + y_off)) / max(1, (bh - 22))
            c = tuple(int(cap_top[i] * (1 - t) + cap_bot[i] * t) for i in range(3)) + (255,)
            cd2.line([(10, y), (bw - 10, y)], fill=c)
        cmask = Image.new("L", (bw, bh), 0)
        ImageDraw.Draw(cmask).rounded_rectangle([10, 6 + y_off, bw - 10, bh - 16 + y_off], radius=20, fill=255)
        bimg.paste(cap, (0, 0), cmask)
        # Glossy curved reflection on top of 3D button
        gl = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        ImageDraw.Draw(gl).ellipse([18, 2 + y_off, bw - 18, 42 + y_off], fill=(255, 255, 255, 85))
        glm = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        glm.paste(gl, (0, 0), cmask)
        bimg = Image.alpha_composite(bimg, glm)
        ImageDraw.Draw(bimg).rounded_rectangle([10, 6 + y_off, bw - 10, bh - 16 + y_off], radius=20, outline=(255, 232, 125, 255), width=3)
        draw_text_centered(bimg, "[A] GIRAR", bw // 2, 36 + y_off, ImageFont.truetype(FONT_BOLD, 27), (255, 248, 190, 255), stroke_fill=(95, 10, 16, 255), stroke_width=4, shadow=True)
        results[fname] = save_zimg(bimg, fname)

    return results


def build_3d_cabinet_bg():
    """Generate the 3D-perspective New Year 2026-2027 luxury slot cabinet backdrop & curved glass overlay."""
    W, H = 720, 720
    img = Image.new("RGBA", (W, H), (8, 6, 20, 255))
    px = img.load()

    # Festive midnight New Year sky gradient with subtle golden champagne zenith glow
    cx, cy = W / 2.0, H * 0.34
    for y in range(H):
        for x in range(W):
            d = math.hypot((x - cx) / 500.0, (y - cy) / 480.0)
            t = max(0.0, min(1.0, 1.0 - d * 0.92))
            r = int(8 + 38 * t * t)
            g = int(7 + 20 * t * t)
            b = int(26 + 56 * t * t)
            px[x, y] = (r, g, b, 255)

    d = ImageDraw.Draw(img)

    # Subtle 3D cabinet outer body silhouette (tapered perspective sides)
    d.polygon([(30, 8), (690, 8), (710, 118), (10, 118)], fill=(34, 20, 52, 235), outline=(245, 202, 82, 255))
    # 3D Top Marquee Canopy (y: 8..100)
    d.rounded_rectangle([24, 10, 696, 100], radius=20, fill=(24, 12, 44, 248), outline=(252, 210, 88, 255), width=4)
    d.rounded_rectangle([30, 16, 690, 94], radius=15, outline=(255, 242, 165, 110), width=1)
    # Gold Jackpot pill inside marquee
    d.rounded_rectangle([216, 56, 504, 90], radius=15, fill=(58, 14, 24, 255), outline=(255, 215, 78, 255), width=2)

    # 3D Side Metallic Pilasters flanking the drum chamber (extruded beveled gold/obsidian)
    # Left 3D pillar
    d.polygon([(8, 106), (40, 118), (40, 496), (8, 508)], fill=(68, 46, 18, 255), outline=(245, 200, 75, 255))
    d.line([(16, 112), (16, 502)], fill=(255, 236, 145, 140), width=2)
    # Right 3D pillar
    d.polygon([(712, 106), (680, 118), (680, 496), (712, 508)], fill=(68, 46, 18, 255), outline=(245, 200, 75, 255))
    d.line([(704, 112), (704, 502)], fill=(255, 236, 145, 140), width=2)

    # Top & Bottom 3D Cabinet Overhang Bevels casting depth into the drum bay
    d.polygon([(8, 106), (712, 106), (680, 120), (40, 120)], fill=(115, 82, 26, 255), outline=(255, 224, 108, 255))
    d.polygon([(40, 492), (680, 492), (712, 508), (8, 508)], fill=(92, 64, 20, 255), outline=(245, 198, 72, 255))

    # Deep recessed 3D drum cavity (x: 42..678, y: 120..492 -> 636x372)
    bay_x0, bay_y0, bay_x1, bay_y1 = 42, 120, 678, 492
    d.rectangle([bay_x0, bay_y0, bay_x1, bay_y1], fill=(8, 6, 18, 255))

    # 3D cylindrical curved column dividers (bright metallic highlight in middle, dark at top/bot)
    for i in range(1, 5):
        lx = bay_x0 + i * 124 + (i - 1) * 4
        for y in range(bay_y0, bay_y1):
            frac = (y - bay_y0) / float(bay_y1 - bay_y0)
            lum = 0.28 + 0.72 * math.sin(frac * math.pi)
            c_dark = (int(95 * lum), int(70 * lum), int(25 * lum), 255)
            c_hi = (int(255 * lum), int(225 * lum), int(115 * lum), 255)
            d.line([(lx, y), (lx + 3, y)], fill=c_dark)
            px[lx + 1, y] = c_hi

    # 3D Curved Cylindrical Glass & Ambient Occlusion Overlay (drawn OVER spinning 3D reels!)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    # Deep top & bottom cylinder shadow arcs (gives intense 3D curved drum illusion)
    for dy in range(74):
        t = 1.0 - dy / 74.0
        alpha = int(205 * (t ** 2.1))
        sd.line([(bay_x0, bay_y0 + dy), (bay_x1, bay_y0 + dy)], fill=(4, 2, 12, alpha))
        sd.line([(bay_x0, bay_y1 - dy), (bay_x1, bay_y1 - dy)], fill=(4, 2, 12, alpha))
    # Subtle vertical side shadows inside each reel drum for 3D cylindrical curvature
    for col in range(5):
        rx0 = bay_x0 + col * 128
        rx1 = rx0 + 124
        for dx in range(10):
            a = int(75 * ((1.0 - dx / 10.0) ** 1.6))
            sd.line([(rx0 + dx, bay_y0), (rx0 + dx, bay_y1)], fill=(0, 0, 0, a))
            sd.line([(rx1 - dx, bay_y0), (rx1 - dx, bay_y1)], fill=(0, 0, 0, a))
    # Curved glass specular reflection band across upper-middle of drums
    for dy in range(26):
        t = math.sin((dy / 26.0) * math.pi)
        sd.line([(bay_x0 + 4, bay_y0 + 76 + dy), (bay_x1 - 4, bay_y0 + 76 + dy)], fill=(255, 250, 230, int(24 * t)))
    # Crisp gold inner glass bezel
    sd.rectangle([bay_x0, bay_y0, bay_x1, bay_y1], outline=(255, 224, 120, 175), width=2)
    save_zimg(shade, "reel_shade.zimg")

    # Info Ticker Bar (y: 514..558)
    d.rounded_rectangle([18, 514, 702, 558], radius=12, fill=(18, 12, 36, 248), outline=(175, 138, 245, 210), width=2)

    # 3D Perspective Lower Console Deck (angled trapezoid jutting forward toward player!)
    d.polygon([(18, 566), (702, 566), (716, 686), (4, 686)], fill=(26, 16, 46, 252), outline=(245, 198, 72, 255))
    d.line([(20, 568), (700, 568)], fill=(255, 240, 165, 175), width=2)
    # Recessed LED HUD boxes (left: CREDITS & BET, center-right: WIN, far-right: 3D Physical Spin Button!)
    # Box 1: CREDITS (22..196)
    d.rounded_rectangle([22, 578, 194, 672], radius=12, fill=(10, 8, 22, 255), outline=(155, 112, 38, 230), width=2)
    # Box 2: APUESTA / LINEAS (204..342)
    d.rounded_rectangle([204, 578, 342, 672], radius=12, fill=(10, 8, 22, 255), outline=(155, 112, 38, 230), width=2)
    # Box 3: PREMIO (352..478)
    d.rounded_rectangle([352, 578, 478, 672], radius=12, fill=(10, 8, 22, 255), outline=(155, 112, 38, 230), width=2)
    # Right bay (486..702) holds the gleaming 3D illuminated [A] GIRAR physical button!

    # Bottom status footer strip (y: 690..716)
    d.rounded_rectangle([14, 690, 706, 716], radius=8, fill=(12, 8, 24, 240), outline=(95, 78, 145, 170), width=1)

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
    print("Generating Royal Ultra 2027 (3D New Year Edition) assets...")
    for k, (p, sz) in build_symbols().items():
        print(f"  {k}: {sz:,} bytes")
    _, bg_sz = build_3d_cabinet_bg()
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

    print("Done! All 2027 3D assets saved to:", OUT_DIR)


if __name__ == "__main__":
    main()
