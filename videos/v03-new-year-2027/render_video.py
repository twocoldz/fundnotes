#!/usr/bin/env python3
"""
Render 1080x1920 30fps Style C festive vertical video for「80号慢巴士」V03:
2027 New Year Greeting — pure heartwarming life-first message featuring
Conductor Aman (sloth IP) and all 5 reusable Google Flow clips.

Usage:
    python3 render_video.py --preview-only    # Render 5 scene PNGs + poster.jpg
    python3 render_video.py                   # Render full 30fps dual MP4 outputs
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent.parent
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from flow_clip_loader import (
    AnimatedMascotLoop,
    FullFrameFlowClip,
    draw_bottom_scrim,
    draw_translucent_card,
)

DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = BASE_DIR / "audio"
PREVIEW_DIR = BASE_DIR / "preview"
DIST_DIR = BASE_DIR / "dist"
ASSETS_DIR = REPO_ROOT / "assets"
FLOW_DIR = ASSETS_DIR / "flow"

W, H = 1080, 1920
FPS = 30
TRANSITION_SEC = 0.40
SAFE_X0, SAFE_X1 = 76, W - 76

# ---- Style C New Year Palette (warm notebook + crimson + lantern gold + pine) ----
C_PAPER = (247, 243, 234)
C_GRID = (233, 226, 210)
C_CARD = (252, 249, 242)
C_CARD_ALT = (245, 240, 228)
C_BORDER = (206, 196, 178)

C_INK = (35, 43, 39)
C_MUTED = (92, 103, 98)
C_FAINT = (138, 147, 142)

C_GREEN = (44, 85, 69)
C_GREEN_SOFT = (231, 240, 235)
C_FEST_RED = (184, 67, 51)
C_FEST_RED_SOFT = (251, 236, 232)
C_GOLD = (200, 146, 46)
C_GOLD_DEEP = (146, 98, 22)
C_GOLD_SOFT = (252, 242, 218)
C_HIGHLIGHT = (246, 222, 166)
C_BLUE = (74, 101, 122)

FONT_REG_PATH = ASSETS_DIR / "fonts" / "LXGWWenKai-Regular.ttf"
FONT_BOLD_PATH = ASSETS_DIR / "fonts" / "LXGWWenKai-Bold.ttf"

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    key = ("B" if bold else "R", size)
    if key not in _FONT_CACHE:
        path = FONT_BOLD_PATH if bold else FONT_REG_PATH
        _FONT_CACHE[key] = ImageFont.truetype(str(path), size=size)
    return _FONT_CACHE[key]


def ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def ease_in_out(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def blend_rgb(rgb: tuple[int, int, int], bg: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    return tuple(int(round(rgb[i] * alpha + bg[i] * (1.0 - alpha))) for i in range(3))  # type: ignore[return-value]


def make_paper_background() -> Image.Image:
    """Warm Hobonichi notebook grid paper with subtle organic fiber grain."""
    img = Image.new("RGB", (W, H), C_PAPER)
    draw = ImageDraw.Draw(img)
    step = 36
    for x in range(0, W, step):
        draw.line([(x, 0), (x, H)], fill=C_GRID, width=1)
    for y in range(0, H, step):
        draw.line([(0, y), (W, y)], fill=C_GRID, width=1)
    rng = np.random.default_rng(2027)
    arr = np.array(img, dtype=np.int16)
    noise = rng.integers(-4, 5, size=(H, W, 1))
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    bg = Image.fromarray(arr, mode="RGB")
    d = ImageDraw.Draw(bg)
    d.line([(SAFE_X0, 178), (SAFE_X1, 178)], fill=(202, 192, 174), width=2)
    return bg


def make_lantern_sprite(w: int = 58, h: int = 86) -> Image.Image:
    """Hand-drawn 2x-supersampled red New Year paper lantern with gold caps & tassel."""
    S = 2
    cw, ch = w * S, h * S
    im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = cw // 2
    # Hanging string
    d.line([(cx, 0), (cx, 14 * S)], fill=C_GOLD_DEEP + (235,), width=2 * S)
    # Lantern body
    bx0, by0, bx1, by1 = 8 * S, 18 * S, cw - 8 * S, 62 * S
    d.ellipse((bx0, by0, bx1, by1), fill=C_FEST_RED + (242,), outline=(146, 46, 36, 245), width=2 * S)
    # Warm inner glow + curved ribs
    d.ellipse((cx - 12 * S, 24 * S, cx + 12 * S, 56 * S), fill=(214, 92, 64, 120))
    d.arc((cx - 11 * S, by0, cx + 11 * S, by1), 270, 90, fill=(236, 172, 118, 160), width=S)
    d.arc((cx - 11 * S, by0, cx + 11 * S, by1), 90, 270, fill=(236, 172, 118, 160), width=S)
    # Gold caps
    d.rounded_rectangle((cx - 10 * S, 13 * S, cx + 10 * S, 21 * S), radius=3 * S, fill=C_GOLD + (255,), outline=C_GOLD_DEEP + (255,), width=S)
    d.rounded_rectangle((cx - 9 * S, 59 * S, cx + 9 * S, 66 * S), radius=3 * S, fill=C_GOLD + (255,), outline=C_GOLD_DEEP + (255,), width=S)
    # Tassel
    for dx in (-3, 0, 3):
        d.line([(cx + dx * S, 66 * S), (cx + dx * S * 1.4, (h - 3) * S)], fill=C_GOLD + (230,), width=2 * S)
    return im.resize((w, h), Image.Resampling.LANCZOS)


def make_stamp_sprite(top_txt: str, bot_txt: str, size: int = 148, angle: float = -7.0, color=C_FEST_RED) -> Image.Image:
    """Hand-crafted 2x-supersampled vintage crimson double-border seal stamp."""
    S = 2
    cs = size * S
    im = Image.new("RGBA", (cs, cs), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pad = 8 * S
    d.rounded_rectangle((pad, pad, cs - pad, cs - pad), radius=14 * S, fill=(252, 246, 238, 225), outline=color + (235,), width=5 * S)
    d.rounded_rectangle((pad + 10 * S, pad + 10 * S, cs - pad - 10 * S, cs - pad - 10 * S), radius=9 * S, outline=color + (195,), width=2 * S)
    # Horizontal divider
    d.line([(pad + 18 * S, int(cs * 0.48)), (cs - pad - 18 * S, int(cs * 0.48))], fill=color + (150,), width=2 * S)
    d.text((cs // 2, int(cs * 0.30)), top_txt, font=get_font(int(size * 0.24) * S, bold=True), fill=color + (242,), anchor="mm")
    bot_font_sz = int(size * (0.165 if len(bot_txt) >= 4 else 0.32)) * S
    d.text((cs // 2, int(cs * 0.70)), bot_txt, font=get_font(bot_font_sz, bold=True), fill=color + (242,), anchor="mm")
    rotated = im.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    tw, th = rotated.size
    return rotated.resize((tw // S, th // S), Image.Resampling.LANCZOS)


def make_sparkle_points(seed: int = 2027, count: int = 22) -> list[dict]:
    rng = np.random.default_rng(seed)
    pts: list[dict] = []
    for _ in range(count):
        pts.append({
            "x0": float(rng.uniform(40, W - 40)),
            "y0": float(rng.uniform(0, H)),
            "speed": float(rng.uniform(14.0, 34.0)),
            "amp": float(rng.uniform(8.0, 22.0)),
            "freq": float(rng.uniform(0.6, 1.3)),
            "phase": float(rng.uniform(0, 6.283)),
            "r": float(rng.uniform(3.0, 6.5)),
            "is_star": bool(rng.random() < 0.48),
            "alpha": float(rng.uniform(0.28, 0.58)),
            "is_red": bool(rng.random() < 0.20),
        })
    return pts


def draw_stardust(base: Image.Image, pts: list[dict], t: float) -> None:
    """Gentle floating golden/crimson festive stardust specks."""
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for p in pts:
        y = (p["y0"] + p["speed"] * t) % (H - 120)
        x = p["x0"] + math.sin(t * p["freq"] + p["phase"]) * p["amp"]
        pulse = 0.72 + 0.28 * math.sin(t * 2.1 + p["phase"])
        a = int(round(p["alpha"] * pulse * 255))
        col = (C_FEST_RED if p["is_red"] else (228, 178, 72)) + (a,)
        r = p["r"]
        if p["is_star"]:
            d.polygon(
                [
                    (x, y - r * 1.9), (x + r * 0.48, y - r * 0.48),
                    (x + r * 1.9, y), (x + r * 0.48, y + r * 0.48),
                    (x, y + r * 1.9), (x - r * 0.48, y + r * 0.48),
                    (x - r * 1.9, y), (x - r * 0.48, y - r * 0.48),
                ],
                fill=col,
            )
        else:
            d.ellipse((x - r, y - r, x + r, y + r), fill=col)
    rgba = base.convert("RGBA")
    rgba.alpha_composite(overlay)
    base.paste(rgba.convert("RGB"), (0, 0))


def draw_round_card(
    base: Image.Image,
    box: tuple[int, int, int, int],
    radius: int = 22,
    fill: tuple[int, int, int] = C_CARD,
    outline: tuple[int, int, int] = C_BORDER,
    outline_w: int = 2,
    shadow: bool = True,
) -> None:
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(base)
    if shadow:
        d.rounded_rectangle((x0 + 4, y0 + 6, x1 + 4, y1 + 6), radius=radius, fill=(228, 221, 207))
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=outline_w)


def draw_washi_tape(base: Image.Image, cx: int, cy: int, w: int = 112, h: int = 24, angle: float = -4.0, fill=(232, 209, 174)) -> None:
    S = 2
    im = Image.new("RGBA", ((w + 8) * S, (h + 8) * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((4 * S, 4 * S, (w + 4) * S, (h + 4) * S), fill=fill + (210,), outline=(196, 174, 138, 190), width=S)
    rot = im.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    rw, rh = rot.size
    rot = rot.resize((rw // S, rh // S), Image.Resampling.LANCZOS)
    base.paste(rot, (cx - rot.width // 2, cy - rot.height // 2), rot)


def wrap_cn_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    if draw.textlength(text, font=font) <= max_w:
        return [text]
    candidates = []
    for m in re.finditer(r"[，；：？。！]", text[:-1]):
        idx = m.end()
        left, right = text[:idx], text[idx:]
        lw, rw = draw.textlength(left, font=font), draw.textlength(right, font=font)
        if lw <= max_w and rw <= max_w:
            candidates.append((abs(lw - rw), left, right))
    if candidates:
        candidates.sort(key=lambda x: x[0])
        return [candidates[0][1], candidates[0][2]]
    tokens = re.findall(r"[A-Za-z0-9.+%-]+|.", text)
    lines: list[str] = []
    cur: list[str] = []
    for tok in tokens:
        cand = "".join(cur) + tok
        if draw.textlength(cand, font=font) <= max_w or not cur:
            cur.append(tok)
        else:
            if tok in "，。；：！？、）" and len(cur) > 1:
                moved = cur.pop()
                lines.append("".join(cur))
                cur = [moved, tok]
            else:
                lines.append("".join(cur))
                cur = [tok]
    if cur:
        lines.append("".join(cur))
    return lines


def draw_header(base: Image.Image, scene_idx: int, total_scenes: int, tag_text: str) -> None:
    d = ImageDraw.Draw(base)
    d.ellipse((SAFE_X0, 122, SAFE_X0 + 36, 158), fill=C_GREEN)
    d.text((SAFE_X0 + 18, 140), "80", font=get_font(18, bold=True), fill=C_CARD, anchor="mm")
    d.text((SAFE_X0 + 48, 140), "80号慢巴士", font=get_font(26, bold=True), fill=C_INK, anchor="lm")
    d.text((SAFE_X0 + 196, 140), f"/  {tag_text}", font=get_font(23, bold=False), fill=C_MUTED, anchor="lm")
    px0, py0, px1, py1 = SAFE_X1 - 102, 120, SAFE_X1, 160
    d.rounded_rectangle((px0, py0, px1, py1), radius=20, fill=C_FEST_RED_SOFT, outline=C_FEST_RED, width=2)
    d.text(((px0 + px1) // 2, (py0 + py1) // 2), f"{scene_idx + 1:02d} / {total_scenes:02d}", font=get_font(22, bold=True), fill=C_FEST_RED, anchor="mm")


def draw_scene_heading(base: Image.Image, title: str, highlight_word: str, subtitle: str, title_size: int = 50) -> None:
    d = ImageDraw.Draw(base)
    f_title = get_font(title_size, bold=True)
    f_sub = get_font(26, bold=False)
    if highlight_word and highlight_word in title:
        pre, _ = title.split(highlight_word, 1)
        hx0 = SAFE_X0 + d.textlength(pre, font=f_title)
        hw = d.textlength(highlight_word, font=f_title)
        d.rounded_rectangle((hx0 - 5, 246, hx0 + hw + 6, 267), radius=7, fill=C_HIGHLIGHT)
    d.text((SAFE_X0, 206), title, font=f_title, fill=C_INK)
    d.text((SAFE_X0, 276), subtitle, font=f_sub, fill=C_MUTED)


def draw_subtitle_bar(base: Image.Image, text: str) -> None:
    if not text:
        return
    d = ImageDraw.Draw(base)
    f_sub = get_font(32, bold=True)
    max_w = 856
    lines = wrap_cn_text(d, text, f_sub, max_w)[:2]
    line_h = 48
    box_h = 34 + len(lines) * line_h
    cy = 1585
    y0 = cy - box_h // 2
    y1 = cy + box_h // 2
    draw_translucent_card(
        base,
        (SAFE_X0, y0, SAFE_X1, y1),
        radius=24,
        fill_rgba=(252, 249, 242, 238),
        outline_rgb=(198, 182, 152),
        outline_w=2,
    )
    d = ImageDraw.Draw(base)
    ty = y0 + 18
    for ln in lines:
        d.text((W // 2, ty + line_h // 2), ln, font=f_sub, fill=C_INK, anchor="mm")
        ty += line_h


def draw_footer(base: Image.Image, progress: float) -> None:
    d = ImageDraw.Draw(base)
    d.text((W // 2, 1712), "80号慢巴士 · 阿慢车长 2027 新年特别篇｜慢一点，好好生活", font=get_font(21, bold=False), fill=C_FAINT, anchor="mm")
    bx0, bx1, by0, by1 = SAFE_X0, SAFE_X1, 1744, 1752
    d.rounded_rectangle((bx0, by0, bx1, by1), radius=4, fill=(224, 217, 203))
    pw = int((bx1 - bx0) * max(0.0, min(1.0, progress)))
    if pw > 6:
        d.rounded_rectangle((bx0, by0, bx0 + pw, by1), radius=4, fill=C_FEST_RED)
        if pw > 24:
            d.rounded_rectangle((bx0 + pw - 22, by0, bx0 + pw, by1), radius=4, fill=C_GOLD)


class NewYearVideoRenderer:
    def __init__(self) -> None:
        self.timeline = json.loads((DATA_DIR / "timeline.json").read_text(encoding="utf-8"))
        self.bg = make_paper_background()
        self.lantern_sm = make_lantern_sprite(50, 76)
        self.lantern_md = make_lantern_sprite(64, 96)
        self.stamp_fu = make_stamp_sprite("2027", "福", size=128, angle=-8.0)
        self.stamp_peace = make_stamp_sprite("2027", "顺遂平安", size=148, angle=-8.0)
        self.stamp_happy = make_stamp_sprite("2027", "新年快乐", size=148, angle=7.0)
        self.stardust = make_sparkle_points(seed=2027, count=22)

        print("Loading all 5 Google Flow clips & matting Aman sloth loops...")
        self.flow_opening = FullFrameFlowClip(FLOW_DIR / "slow_bus_opening.mp4")
        self.flow_seasons = FullFrameFlowClip(FLOW_DIR / "slow_bus_seasons.mp4")
        self.anim_tea = AnimatedMascotLoop(
            FLOW_DIR / "aman_tea_loop.mp4", (30, 320, 1045, 1580), max_w=320, max_h=350
        )
        self.anim_point = AnimatedMascotLoop(
            FLOW_DIR / "aman_point_loop.mp4", (20, 220, 1080, 1745), max_w=300, max_h=340
        )
        self.anim_guide = AnimatedMascotLoop(
            FLOW_DIR / "aman_guide_loop.mp4", (10, 240, 1070, 1690), max_w=320, max_h=360
        )

    @staticmethod
    def _paste_centered(base: Image.Image, sprite: Image.Image, box: tuple[int, int, int, int]) -> None:
        x0, y0, x1, y1 = box
        px = x0 + ((x1 - x0) - sprite.width) // 2
        py = y0 + ((y1 - y0) - sprite.height) // 2
        base.paste(sprite, (px, py), sprite)

    def _draw_sky_card_shell(
        self,
        img: Image.Image,
        box: tuple[int, int, int, int],
        scene_idx: int,
        total_scenes: int,
        tag_text: str,
    ) -> None:
        draw_translucent_card(img, box, radius=28, fill_rgba=(252, 249, 242, 232), outline_rgb=(204, 184, 148), outline_w=2)
        x0, y0, x1, _ = box
        d = ImageDraw.Draw(img)
        cy_top = y0 + 44
        d.ellipse((x0 + 34, cy_top - 17, x0 + 68, cy_top + 17), fill=C_GREEN)
        d.text((x0 + 51, cy_top), "80", font=get_font(17, bold=True), fill=C_CARD, anchor="mm")
        d.text((x0 + 80, cy_top), "80号慢巴士", font=get_font(25, bold=True), fill=C_INK, anchor="lm")
        d.text((x0 + 224, cy_top), f"/  {tag_text}", font=get_font(23, bold=False), fill=C_MUTED, anchor="lm")
        px0, py0, px1, py1 = x1 - 134, cy_top - 19, x1 - 34, cy_top + 19
        d.rounded_rectangle((px0, py0, px1, py1), radius=19, fill=C_FEST_RED_SOFT, outline=C_FEST_RED, width=2)
        d.text(((px0 + px1) // 2, cy_top), f"{scene_idx + 1:02d} / {total_scenes:02d}", font=get_font(22, bold=True), fill=C_FEST_RED, anchor="mm")
        d.line([(x0 + 34, y0 + 82), (x1 - 34, y0 + 82)], fill=(216, 204, 184), width=2)

    def _scene_01(self, sidx: int, n_sc: int, lt: float, dur: float, total_t: float) -> Image.Image:
        prog = max(0.0, min(1.0, lt / max(dur, 0.01)))
        img = self.flow_opening.frame_at_progress(prog)
        box = (SAFE_X0, 108, SAFE_X1, 412)
        self._draw_sky_card_shell(img, box, sidx, n_sc, "2027 新年贺岁")
        d = ImageDraw.Draw(img)
        x0, y0, x1, y1 = box
        # Title with gold marker highlight
        f_title = get_font(68, bold=True)
        title = "2027 新年快乐！"
        pre = "2027 "
        hw = d.textlength("新年快乐", font=f_title)
        hx0 = x0 + 36 + d.textlength(pre, font=f_title)
        d.rounded_rectangle((hx0 - 5, y0 + 162, hx0 + hw + 6, y0 + 194), radius=9, fill=C_HIGHLIGHT)
        d.text((x0 + 36, y0 + 114), title, font=f_title, fill=C_INK)
        d.text((x0 + 38, y0 + 220), "阿慢车长开着慢巴士，祝你好好生活", font=get_font(28, bold=False), fill=C_MUTED)
        # Crimson 2027 福 stamp inside right edge of card
        img.paste(self.stamp_fu, (x1 - self.stamp_fu.width - 28, y0 + 106), self.stamp_fu)
        # Subtle swaying small red lanterns hanging under card edges
        img.paste(self.lantern_sm, (x0 + 26, y1 - 8), self.lantern_sm)
        img.paste(self.lantern_sm, (x1 - 26 - self.lantern_sm.width, y1 - 8), self.lantern_sm)
        draw_stardust(img, self.stardust, total_t)
        draw_bottom_scrim(img, y0=1490, y1=1790, max_alpha=226)
        return img

    def _scene_02(self, sidx: int, n_sc: int, lt: float, dur: float, total_t: float) -> Image.Image:
        prog = max(0.0, min(1.0, lt / max(dur, 0.01)))
        img = self.flow_seasons.frame_at_progress(prog)
        box = (SAFE_X0, 108, SAFE_X1, 396)
        self._draw_sky_card_shell(img, box, sidx, n_sc, "告别 2026 四季")
        d = ImageDraw.Draw(img)
        x0, y0, x1, _ = box
        f_title = get_font(56, bold=True)
        title = "穿过四季，谢谢自己"
        pre = "穿过四季，"
        hx0 = x0 + 36 + d.textlength(pre, font=f_title)
        hw = d.textlength("谢谢自己", font=f_title)
        d.rounded_rectangle((hx0 - 5, y0 + 142, hx0 + hw + 6, y0 + 168), radius=8, fill=C_HIGHLIGHT)
        d.text((x0 + 36, y0 + 100), title, font=f_title, fill=C_INK)
        d.text((x0 + 38, y0 + 178), "平平安安走到岁末，就已经很了不起", font=get_font(26, bold=False), fill=C_MUTED)

        # 4 Season progress pills synced to clip progression
        seasons = [
            ("春芽", C_GREEN),
            ("夏荫", (68, 126, 92)),
            ("秋叶", C_GOLD),
            ("冬雪", C_BLUE),
        ]
        active_i = min(3, int(prog * 4.0))
        pill_w = 176
        gap = 36
        sx = x0 + 38
        sy0, sy1 = y0 + 224, y0 + 270
        for i, (lab, col) in enumerate(seasons):
            is_act = i == active_i
            is_done = i < active_i
            fill = col if is_act else (blend_rgb(col, C_CARD, 0.16) if is_done else C_CARD_ALT)
            outline = col if (is_act or is_done) else C_BORDER
            txt_col = C_CARD if is_act else (col if is_done else C_FAINT)
            d.rounded_rectangle((sx, sy0, sx + pill_w, sy1), radius=23, fill=fill, outline=outline, width=2)
            d.text((sx + pill_w // 2, (sy0 + sy1) // 2), lab, font=get_font(24, bold=True), fill=txt_col, anchor="mm")
            if i < 3:
                d.text((sx + pill_w + gap // 2, (sy0 + sy1) // 2), "→", font=get_font(22, bold=True), fill=C_FAINT, anchor="mm")
            sx += pill_w + gap

        draw_stardust(img, self.stardust, total_t)
        draw_bottom_scrim(img, y0=1490, y1=1790, max_alpha=226)
        return img

    def _scene_03(self, sidx: int, n_sc: int, lt: float, total_t: float, subs: list[dict], sc_start: float) -> Image.Image:
        img = self.bg.copy()
        draw_header(img, sidx, n_sc, "2027 生活小愿望")
        draw_scene_heading(img, "新的一年，三个小愿望", "三个小愿望", "慢下来喝杯热茶，把日子过得暖融融")

        # Cozy Polaroid hero stage for animated Aman drinking tea (320x350)
        pbox = (290, 336, 790, 748)
        draw_round_card(img, pbox, radius=24, fill=C_CARD, outline=C_BORDER, outline_w=2, shadow=True)
        draw_washi_tape(img, 338, 342, w=96, h=22, angle=-12, fill=(238, 212, 174))
        draw_washi_tape(img, 742, 342, w=96, h=22, angle=11, fill=(214, 228, 216))
        d = ImageDraw.Draw(img)
        # Soft warm cream inner backdrop
        d.rounded_rectangle((312, 358, 768, 704), radius=18, fill=(252, 245, 230), outline=(232, 220, 196), width=2)
        d.ellipse((388, 386, 692, 686), fill=(252, 237, 204))
        tea_sprite = self.anim_tea.frame_at(lt)
        self._paste_centered(img, tea_sprite, (316, 356, 764, 704))
        d = ImageDraw.Draw(img)
        d.text((540, 725), "阿慢车长 · 暖茶时间", font=get_font(22, bold=True), fill=C_GOLD_DEEP, anchor="mm")

        # 3 life wish cards revealed cleanly with narration cues
        wishes = [
            ("01", "好好吃饭，早点睡觉", "照顾好暖暖的身体，比什么都重要", C_FEST_RED, C_FEST_RED_SOFT),
            ("02", "放下手机，看云吹风", "留一点发呆的空隙，听听傍晚的风", C_GREEN, C_GREEN_SOFT),
            ("03", "多陪在乎的人吃热饭", "把最好的温柔与耐心，留给身边人", C_GOLD, C_GOLD_SOFT),
        ]
        # Cue timings relative to scene start
        cue_starts = [
            (subs[1]["start"] - sc_start) if len(subs) > 1 else 3.5,
            (subs[2]["start"] - sc_start) if len(subs) > 2 else 7.2,
            (subs[3]["start"] - sc_start) if len(subs) > 3 else 11.2,
        ]
        y = 796
        for i, (num, title, desc, col, soft_bg) in enumerate(wishes):
            ti = ease_out_cubic((lt - (cue_starts[i] - 0.35)) / 0.55)
            yo = int((1.0 - ti) * 28)
            is_lit = lt >= cue_starts[i] - 0.35
            outline = col if is_lit else C_BORDER
            draw_round_card(img, (SAFE_X0, y + yo, SAFE_X1, y + 178 + yo), radius=24, fill=C_CARD, outline=outline, outline_w=3 if is_lit else 2)
            d = ImageDraw.Draw(img)
            d.ellipse((SAFE_X0 + 36, y + 48 + yo, SAFE_X0 + 118, y + 130 + yo), fill=soft_bg, outline=col, width=3)
            d.text((SAFE_X0 + 77, y + 89 + yo), num, font=get_font(34, bold=True), fill=col, anchor="mm")
            d.text((SAFE_X0 + 150, y + 44 + yo), title, font=get_font(36, bold=True), fill=C_INK)
            d.text((SAFE_X0 + 150, y + 104 + yo), desc, font=get_font(25, bold=False), fill=C_MUTED)
            # Subtle decorative accent bar on left
            if is_lit:
                d.rounded_rectangle((SAFE_X0 + 6, y + 36 + yo, SAFE_X0 + 14, y + 142 + yo), radius=4, fill=col)
            y += 210

        draw_stardust(img, self.stardust, total_t)
        return img

    def _scene_04(self, sidx: int, n_sc: int, lt: float, total_t: float, subs: list[dict], sc_start: float) -> Image.Image:
        img = self.bg.copy()
        draw_header(img, sidx, n_sc, "慢一点也很好")
        draw_scene_heading(img, "不必事事满分，允许慢半拍", "慢半拍", "写给 2027 年的一封手账小信", title_size=48)

        # Warm letter card with double hairline frame & hanging lanterns
        lbox = (SAFE_X0, 340, SAFE_X1, 1432)
        draw_round_card(img, lbox, radius=28, fill=C_CARD, outline=C_GOLD, outline_w=3, shadow=True)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((SAFE_X0 + 18, 358, SAFE_X1 - 18, 1414), radius=20, outline=(228, 214, 188), width=2)
        # Subtle notebook horizontal lines in lower quote zone
        for ly in range(790, 1390, 56):
            d.line([(SAFE_X0 + 48, ly), (SAFE_X1 - 48, ly)], fill=(238, 232, 218), width=2)

        # Delicate red lantern charm on inner top-left corner + crimson stamp top-right
        img.paste(self.lantern_sm, (SAFE_X0 + 28, 344), self.lantern_sm)
        img.paste(self.stamp_peace, (SAFE_X1 - self.stamp_peace.width - 36, 384), self.stamp_peace)

        # Animated Aman pointing mascot (300x340) + letter greeting
        pt_sprite = self.anim_point.frame_at(lt)
        self._paste_centered(img, pt_sprite, (SAFE_X0 + 54, 388, SAFE_X0 + 364, 738))
        d = ImageDraw.Draw(img)
        d.text((456, 446), "致亲爱的乘客：", font=get_font(26, bold=False), fill=C_GOLD_DEEP)
        d.text((456, 496), "2027 · 新年慢信", font=get_font(40, bold=True), fill=C_FEST_RED)
        d.line([(456, 558), (746, 558)], fill=(218, 200, 168), width=2)
        d.text((456, 586), "做 80 分的自己", font=get_font(34, bold=True), fill=C_GREEN)
        d.text((456, 638), "过满分的生活", font=get_font(34, bold=True), fill=C_GREEN)

        # 3 gentle quote strips synced to subtitles
        quotes = [
            ("“不必追着别人的速度往前赶”", "每个人都有自己的花期与节奏", C_FEST_RED),
            ("“允许自己偶尔慢半拍、发发呆”", "晒晒午后的太阳，也是认真生活", C_GOLD_DEEP),
            ("“生活不是赶路，而是看风景”", "愿你眼里有光，心里有暖，岁岁常安", C_GREEN),
        ]
        cue_starts = [
            (subs[0]["start"] - sc_start) if len(subs) > 0 else 0.4,
            (subs[1]["start"] - sc_start) if len(subs) > 1 else 4.8,
            (subs[2]["start"] - sc_start) if len(subs) > 2 else 8.8,
        ]
        qy = 796
        for i, (q_main, q_sub, col) in enumerate(quotes):
            ti = ease_out_cubic((lt - (cue_starts[i] - 0.25)) / 0.55)
            yo = int((1.0 - ti) * 24)
            draw_round_card(img, (SAFE_X0 + 48, qy + yo, SAFE_X1 - 48, qy + 154 + yo), radius=20, fill=(250, 246, 236), outline=blend_rgb(col, C_BORDER, 0.5), outline_w=2, shadow=False)
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((SAFE_X0 + 68, qy + 34 + yo, SAFE_X0 + 76, qy + 120 + yo), radius=4, fill=col)
            d.text((SAFE_X0 + 104, qy + 36 + yo), q_main, font=get_font(34, bold=True), fill=C_INK)
            d.text((SAFE_X0 + 108, qy + 96 + yo), q_sub, font=get_font(24, bold=False), fill=C_MUTED)
            qy += 192

        draw_stardust(img, self.stardust, total_t)
        return img

    def _scene_05(self, sidx: int, n_sc: int, lt: float, total_t: float) -> Image.Image:
        img = self.bg.copy()
        draw_header(img, sidx, n_sc, "检票登车 2027")
        draw_scene_heading(img, "2027 专属车票已备好", "专属车票", "座位还是靠窗晒太阳的好位置")

        # Giant vintage New Year ticket card
        tx0, ty0, tx1, ty1 = SAFE_X0, 352, SAFE_X1, 1020
        d = ImageDraw.Draw(img)
        # Ticket shadow & body
        d.rounded_rectangle((tx0 + 5, ty0 + 7, tx1 + 5, ty1 + 7), radius=30, fill=(224, 214, 196))
        d.rounded_rectangle((tx0, ty0, tx1, ty1), radius=30, fill=(252, 248, 238), outline=C_FEST_RED, width=4)
        d.rounded_rectangle((tx0 + 14, ty0 + 14, tx1 - 14, ty1 - 14), radius=22, outline=(218, 178, 112), width=2)
        # Side notches
        mid_y = (ty0 + ty1) // 2
        for nx in (tx0, tx1):
            d.ellipse((nx - 22, mid_y - 22, nx + 22, mid_y + 22), fill=C_PAPER, outline=C_FEST_RED, width=4)
        # Perforated vertical tear line between mascot stub & ticket body
        px = 442
        for py in range(ty0 + 34, ty1 - 34, 22):
            d.line([(px, py), (px, min(py + 12, ty1 - 34))], fill=(208, 178, 134), width=3)

        # Animated Aman waving ticket (320x360) in left stub
        guide_sprite = self.anim_guide.frame_at(lt)
        self._paste_centered(img, guide_sprite, (tx0 + 22, ty0 + 122, px - 14, ty1 - 122))
        d = ImageDraw.Draw(img)
        d.text(((tx0 + px) // 2 + 4, ty1 - 78), "阿慢车长 · 检票迎客", font=get_font(22, bold=True), fill=C_GOLD_DEEP, anchor="mm")

        # Ticket right details
        rx = px + 36
        d.text((rx, ty0 + 66), "80号慢巴士 · 新年专列", font=get_font(24, bold=True), fill=C_GOLD_DEEP)
        d.line([(rx, ty0 + 106), (tx1 - 44, ty0 + 106)], fill=C_GOLD, width=2)
        d.text((rx, ty0 + 138), "2026 岁末  →", font=get_font(34, bold=True), fill=C_MUTED)
        d.text((rx, ty0 + 194), "2027 满分生活", font=get_font(44, bold=True), fill=C_FEST_RED)

        info_rows = [
            ("目标站", "好好生活 · 平安喜乐"),
            ("车厢座", "靠窗晒太阳好位置"),
            ("票  号", "NO.20270101"),
        ]
        iy = ty0 + 296
        for k, v in info_rows:
            d.line([(rx, iy + 54), (tx1 - 44, iy + 54)], fill=(230, 220, 200), width=2)
            d.text((rx, iy + 22), k, font=get_font(24, bold=False), fill=C_FAINT, anchor="lm")
            d.text((rx + 108, iy + 22), v, font=get_font(26, bold=True), fill=C_INK, anchor="lm")
            iy += 74

        # Tilted crimson 新年快乐 seal stamp
        img.paste(self.stamp_happy, (tx1 - self.stamp_happy.width - 26, ty1 - self.stamp_happy.height - 20), self.stamp_happy)
        # Tiny corner red lantern on top-left of ticket
        img.paste(self.lantern_sm, (tx0 + 18, ty0 + 6), self.lantern_sm)

        # Bottom wishing wall interactive card
        wbox = (SAFE_X0, 1076, SAFE_X1, 1434)
        draw_round_card(img, wbox, radius=26, fill=C_CARD, outline=C_GREEN, outline_w=3, shadow=True)
        draw_washi_tape(img, 208, 1076, w=116, h=24, angle=-3, fill=(238, 212, 174))
        draw_washi_tape(img, W - 208, 1076, w=116, h=24, angle=3, fill=(214, 228, 216))
        d = ImageDraw.Draw(img)
        d.text((W // 2, 1136), "2027 新年许愿墙", font=get_font(28, bold=True), fill=C_GREEN, anchor="mm")
        d.text((W // 2, 1206), "新的一年，你最想完成哪件生活小事？", font=get_font(34, bold=True), fill=C_INK, anchor="mm")

        tags = [("# 早睡早起", C_FEST_RED, C_FEST_RED_SOFT), ("# 多陪家人", C_GOLD_DEEP, C_GOLD_SOFT), ("# 去吹晚风", C_GREEN, C_GREEN_SOFT)]
        tw_list = [int(d.textlength(t, font=get_font(25, bold=True))) + 44 for t, _, _ in tags]
        total_w = sum(tw_list) + 22 * (len(tags) - 1)
        ox = (W - total_w) // 2
        for (txt, col, bg), tw in zip(tags, tw_list):
            d.rounded_rectangle((ox, 1264, ox + tw, 1320), radius=28, fill=bg, outline=col, width=2)
            d.text((ox + tw // 2, 1292), txt, font=get_font(25, bold=True), fill=col, anchor="mm")
            ox += tw + 22

        d.text((W // 2, 1378), "评论区许个愿 · 我们 2027 见", font=get_font(27, bold=True), fill=C_FEST_RED, anchor="mm")

        draw_stardust(img, self.stardust, total_t)
        return img

    def render_poster(self) -> Image.Image:
        """Clean festive New Year cover poster (zero subtitle bar)."""
        img = self.flow_opening.frame_at_time(2.8)
        draw_stardust(img, self.stardust, 1.2)
        box = (SAFE_X0, 126, SAFE_X1, 520)
        draw_translucent_card(img, box, radius=32, fill_rgba=(252, 249, 242, 236), outline_rgb=(208, 174, 114), outline_w=3)
        d = ImageDraw.Draw(img)
        x0, y0, x1, y1 = box
        # Brand row
        cy_top = y0 + 50
        d.ellipse((x0 + 42, cy_top - 18, x0 + 78, cy_top + 18), fill=C_GREEN)
        d.text((x0 + 60, cy_top), "80", font=get_font(18, bold=True), fill=C_CARD, anchor="mm")
        d.text((x0 + 92, cy_top), "80号慢巴士 · 2027 新年贺岁特别篇", font=get_font(26, bold=True), fill=C_GREEN, anchor="lm")
        d.line([(x0 + 42, y0 + 92), (x1 - 42, y0 + 92)], fill=(218, 200, 168), width=2)

        f_big = get_font(86, bold=True)
        pre_p = "2027 "
        hl_p = "新年快乐"
        hx0 = x0 + 44 + d.textlength(pre_p, font=f_big)
        hw = d.textlength(hl_p, font=f_big)
        d.rounded_rectangle((hx0 - 6, y0 + 196, hx0 + hw + 6, y0 + 234), radius=10, fill=C_HIGHLIGHT)
        d.text((x0 + 44, y0 + 128), "2027 新年快乐！", font=f_big, fill=C_INK)
        d.text((x0 + 46, y0 + 266), "阿慢车长祝你：新的一年，好好生活", font=get_font(31, bold=True), fill=C_FEST_RED)
        d.text((x0 + 46, y0 + 318), "慢下来喝杯热茶，把温柔留给日常", font=get_font(26, bold=False), fill=C_MUTED)

        img.paste(self.lantern_md, (x0 + 24, y1 - 12), self.lantern_md)
        img.paste(self.lantern_md, (x1 - 24 - self.lantern_md.width, y1 - 12), self.lantern_md)
        img.paste(self.stamp_happy, (x1 - self.stamp_happy.width - 28, y0 + 226), self.stamp_happy)

        # Bottom festive badge (no subtitles)
        draw_bottom_scrim(img, y0=1610, y1=1790, max_alpha=210)
        d = ImageDraw.Draw(img)
        bx0, by0, bx1, by1 = 230, 1666, W - 230, 1732
        d.rounded_rectangle((bx0, by0, bx1, by1), radius=33, fill=C_FEST_RED, outline=C_GOLD, width=3)
        d.text((W // 2, 1699), "不聊复杂的事 · 只祝你平安喜乐", font=get_font(28, bold=True), fill=C_CARD, anchor="mm")
        return img

    def render_scene_frame(self, sc: dict, sidx: int, lt: float, total_t: float) -> Image.Image:
        n_sc = len(self.timeline["scenes"])
        sid = sc["id"]
        if sid == "scene_01":
            return self._scene_01(sidx, n_sc, lt, sc["duration"], total_t)
        if sid == "scene_02":
            return self._scene_02(sidx, n_sc, lt, sc["duration"], total_t)
        if sid == "scene_03":
            return self._scene_03(sidx, n_sc, lt, total_t, sc["subtitles"], sc["start"])
        if sid == "scene_04":
            return self._scene_04(sidx, n_sc, lt, total_t, sc["subtitles"], sc["start"])
        return self._scene_05(sidx, n_sc, lt, total_t)

    def get_active_subtitle(self, t: float) -> str:
        for sc in self.timeline["scenes"]:
            for sub in sc["subtitles"]:
                if sub["start"] - 0.06 <= t <= sub["end"] + 0.16:
                    return sub["text"]
        return ""

    def render_at_time(self, t: float) -> Image.Image:
        scenes = self.timeline["scenes"]
        total_dur = self.timeline["total_duration"]
        sidx = len(scenes) - 1
        for i, sc in enumerate(scenes):
            if sc["start"] <= t < sc["end"]:
                sidx = i
                break
        sc = scenes[sidx]
        frame = self.render_scene_frame(sc, sidx, t - sc["start"], t)

        if sidx > 0 and (t - sc["start"]) < TRANSITION_SEC:
            prev_sc = scenes[sidx - 1]
            alpha = ease_in_out((t - sc["start"]) / TRANSITION_SEC)
            prev_frame = self.render_scene_frame(prev_sc, sidx - 1, prev_sc["duration"], t)
            frame = Image.blend(prev_frame, frame, alpha)

        draw_subtitle_bar(frame, self.get_active_subtitle(t))
        draw_footer(frame, t / max(total_dur, 0.01))
        return frame


def render_previews(vr: NewYearVideoRenderer) -> None:
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    poster = vr.render_poster()
    poster_path = DIST_DIR / "poster.jpg"
    poster.save(poster_path, format="JPEG", quality=92)
    print(f"  Poster saved  -> {poster_path}")

    for sc in vr.timeline["scenes"]:
        sub = sc["subtitles"][-1] if sc["subtitles"] else None
        if sc["id"] == "scene_02":
            t = sc["start"] + sc["duration"] * 0.62
        elif sub:
            t = (sub["start"] + sub["end"]) * 0.5
        else:
            t = sc["start"] + sc["duration"] * 0.7
        img = vr.render_at_time(t)
        out = PREVIEW_DIR / f"{sc['id']}.png"
        img.save(out, format="PNG")
        print(f"  Preview saved -> {out} (t={t:.2f}s)")


def encode_mp4(vr: NewYearVideoRenderer, audio_path: Path, out_mp4: Path, total_frames: int) -> None:
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-i", str(audio_path),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "copy", "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for f in range(total_frames):
            t = f / FPS
            frame = vr.render_at_time(t)
            proc.stdin.write(frame.tobytes())
            if f % 300 == 0 or f == total_frames - 1:
                print(f"    Frame {f + 1}/{total_frames} ({(f + 1) / total_frames * 100:.1f}%)")
        proc.stdin.close()
    finally:
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"ffmpeg failed with code {ret}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview-only", action="store_true")
    args = parser.parse_args()

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    vr = NewYearVideoRenderer()
    render_previews(vr)
    if args.preview_only:
        return

    total_dur = float(vr.timeline["total_duration"])
    total_frames = int(round(total_dur * FPS))
    print(f"Rendering {total_frames} frames ({total_dur:.2f}s @ {FPS}fps)...")

    out_full = DIST_DIR / "new-year-2027-vertical.mp4"
    out_bgm = DIST_DIR / "new-year-2027-bgm-only.mp4"
    encode_mp4(vr, AUDIO_DIR / "master_voice_bgm.m4a", out_full, total_frames)
    print(f"  Full version -> {out_full} ({out_full.stat().st_size / (1024 * 1024):.2f} MB)")

    # Remux silent video stream with bgm-only audio (fast & exact!)
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(out_full),
            "-i", str(AUDIO_DIR / "master_bgm_only.m4a"),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "copy", "-c:a", "copy", "-shortest", "-movflags", "+faststart",
            str(out_bgm),
        ]
    )
    print(f"  BGM version  -> {out_bgm} ({out_bgm.stat().st_size / (1024 * 1024):.2f} MB)")


if __name__ == "__main__":
    main()
