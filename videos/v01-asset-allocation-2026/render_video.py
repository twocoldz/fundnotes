#!/usr/bin/env python3
"""
Render 1080x1920 30fps Style C vertical video for「80号慢巴士」V01:
2026 Asset Allocation Real Backtest & 2-Year Rebalance Reveal.

Usage:
    python3 render_video.py --preview-only    # Render 7 keyframe PNGs into preview/
    python3 render_video.py                   # Render full 30fps dual MP4 outputs into dist/
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
from decimal import Decimal, ROUND_HALF_UP
import sys


def r1(val: float) -> float:
    return float(Decimal(str(val)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP))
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
TRANSITION_SEC = 0.32
SPLIT_FADE_SEC = 0.42

# ---- Style C Palette (warm grid notebook + low-saturation inks) ----
C_PAPER = (247, 243, 234)
C_GRID = (233, 226, 210)
C_CARD = (252, 249, 242)
C_CARD_ALT = (245, 240, 228)
C_BORDER = (206, 196, 178)
C_SHADOW = (82, 70, 52, 24)

C_INK = (35, 43, 39)
C_MUTED = (92, 103, 98)
C_FAINT = (138, 147, 142)

C_GREEN = (44, 85, 69)        # balanced_q (hero)
C_GREEN_SOFT = (231, 240, 235)
C_DIV = (90, 130, 104)        # div_tr
C_RED = (176, 78, 62)         # equal_25 / warning
C_RED_SOFT = (249, 234, 230)
C_CSI = (194, 93, 72)         # csi300
C_BLUE = (74, 101, 122)       # hsi
C_PURPLE = (107, 88, 118)     # hstech
C_GOLD = (194, 139, 44)       # gold
C_GOLD_SOFT = (252, 242, 218)
C_BOND = (94, 107, 100)       # gov_bond
C_BH = (136, 148, 142)        # balanced_bh dashed
C_HIGHLIGHT = (242, 224, 174) # marker pen highlight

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


def blend_rgba(rgb: tuple[int, int, int], bg: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    return tuple(int(round(rgb[i] * alpha + bg[i] * (1.0 - alpha))) for i in range(3))  # type: ignore[return-value]


def make_paper_background() -> Image.Image:
    """Create cached 1080x1920 warm notebook grid paper with subtle organic grain."""
    img = Image.new("RGB", (W, H), C_PAPER)
    draw = ImageDraw.Draw(img)
    step = 36
    for x in range(0, W, step):
        draw.line([(x, 0), (x, H)], fill=C_GRID, width=1)
    for y in range(0, H, step):
        draw.line([(0, y), (W, y)], fill=C_GRID, width=1)
    # Subtle grain
    rng = np.random.default_rng(80)
    arr = np.array(img, dtype=np.int16)
    noise = rng.integers(-4, 5, size=(H, W, 1))
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    bg = Image.fromarray(arr, mode="RGB")
    # Faint top & bottom edge warmth vignette
    d = ImageDraw.Draw(bg)
    d.line([(56, 178), (W - 56, 178)], fill=(198, 189, 172), width=2)
    return bg


def load_mascot(name: str, max_w: int, max_h: int) -> Image.Image:
    path = ASSETS_DIR / "mascot" / f"{name}.png"
    im = Image.open(path).convert("RGBA")
    ratio = min(max_w / im.width, max_h / im.height)
    nw, nh = max(1, int(im.width * ratio)), max(1, int(im.height * ratio))
    return im.resize((nw, nh), Image.Resampling.LANCZOS)


def draw_round_card(
    base: Image.Image,
    box: tuple[int, int, int, int],
    radius: int = 20,
    fill: tuple[int, int, int] = C_CARD,
    outline: tuple[int, int, int] = C_BORDER,
    outline_w: int = 2,
    shadow: bool = True,
) -> None:
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(base)
    if shadow:
        d.rounded_rectangle((x0 + 4, y0 + 6, x1 + 4, y1 + 6), radius=radius, fill=(228, 222, 209))
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=outline_w)


def draw_tape(draw: ImageDraw.ImageDraw, cx: int, cy: int, w: int = 110, h: int = 24, fill=(224, 211, 182)) -> None:
    draw.rectangle((cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2), fill=fill, outline=(202, 188, 158), width=1)


def wrap_cn_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    import re
    if draw.textlength(text, font=font) <= max_w:
        return [text]
    # Prefer balanced 2-line split at natural Chinese punctuation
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
    # Fallback: token-safe greedy wrap (never splits decimals/percent)
    tokens = re.findall(r"[A-Za-z0-9.+%-]+|.", text)
    lines: list[str] = []
    cur_toks: list[str] = []
    for tok in tokens:
        cand = "".join(cur_toks) + tok
        if draw.textlength(cand, font=font) <= max_w or not cur_toks:
            cur_toks.append(tok)
        else:
            if tok in "，。；：！？、）%" and len(cur_toks) > 1:
                moved = cur_toks.pop()
                lines.append("".join(cur_toks))
                cur_toks = [moved, tok]
            else:
                lines.append("".join(cur_toks))
                cur_toks = [tok]
    if cur_toks:
        lines.append("".join(cur_toks))
    return lines


def draw_header(base: Image.Image, scene_idx: int, total_scenes: int, tag_text: str) -> None:
    d = ImageDraw.Draw(base)
    f_brand = get_font(26, bold=True)
    f_tag = get_font(23, bold=False)
    f_idx = get_font(24, bold=True)
    # Minimal hand-drawn bus badge circle
    d.ellipse((56, 122, 92, 158), fill=C_GREEN)
    d.text((74, 140), "80", font=get_font(18, bold=True), fill=(252, 249, 242), anchor="mm")
    d.text((104, 140), "80号慢巴士", font=f_brand, fill=C_INK, anchor="lm")
    d.text((254, 140), f"/  {tag_text}", font=f_tag, fill=C_MUTED, anchor="lm")
    # Scene indicator pill
    px0, py0, px1, py1 = W - 156, 120, W - 56, 160
    d.rounded_rectangle((px0, py0, px1, py1), radius=20, fill=C_CARD_ALT, outline=C_BORDER, width=2)
    d.text(((px0 + px1) // 2, (py0 + py1) // 2), f"{scene_idx + 1:02d} / {total_scenes:02d}", font=f_idx, fill=C_GREEN, anchor="mm")


def draw_scene_heading(base: Image.Image, title: str, highlight_word: str, subtitle: str) -> None:
    d = ImageDraw.Draw(base)
    f_title = get_font(50, bold=True)
    f_sub = get_font(26, bold=False)

    # Marker highlight behind target substring
    if highlight_word and highlight_word in title:
        pre, _ = title.split(highlight_word, 1)
        hx0 = 58 + d.textlength(pre, font=f_title)
        hw = d.textlength(highlight_word, font=f_title)
        d.rounded_rectangle((hx0 - 4, 246, hx0 + hw + 6, 266), radius=6, fill=C_HIGHLIGHT)

    d.text((58, 206), title, font=f_title, fill=C_INK)
    d.text((58, 276), subtitle, font=f_sub, fill=C_MUTED)


def draw_subtitle_bar(base: Image.Image, text: str) -> None:
    if not text:
        return
    d = ImageDraw.Draw(base)
    f_sub = get_font(29, bold=True)
    max_w = 900
    lines = wrap_cn_text(d, text, f_sub, max_w)[:2]
    line_h = 46
    box_h = 34 + len(lines) * line_h
    cy = 1585
    y0 = cy - box_h // 2
    y1 = cy + box_h // 2
    x0, x1 = 62, W - 62

    draw_round_card(base, (x0, y0, x1, y1), radius=24, fill=(252, 249, 242), outline=(188, 178, 158), outline_w=2, shadow=True)
    d = ImageDraw.Draw(base)
    ty = y0 + 18
    for ln in lines:
        d.text((W // 2, ty + line_h // 2), ln, font=f_sub, fill=C_INK, anchor="mm")
        ty += line_h


def draw_footer(base: Image.Image, progress: float) -> None:
    d = ImageDraw.Draw(base)
    f_disc = get_font(20, bold=False)
    d.text((W // 2, 1712), "本视频仅作资产配置通识科普，不构成任何投资建议，历史回测不代表未来表现", font=f_disc, fill=C_FAINT, anchor="mm")
    # Thin progress bar
    bx0, bx1, by0, by1 = 72, W - 72, 1744, 1752
    d.rounded_rectangle((bx0, by0, bx1, by1), radius=4, fill=(224, 217, 203))
    pw = int((bx1 - bx0) * max(0.0, min(1.0, progress)))
    if pw > 6:
        d.rounded_rectangle((bx0, by0, bx0 + pw, by1), radius=4, fill=C_GREEN)


def solve_label_positions(targets: list[dict], y_min: float, y_max: float, min_gap: float) -> list[dict]:
    """Repel floating right-side chart labels vertically so they never collide."""
    if not targets:
        return []
    items = sorted([dict(t) for t in targets], key=lambda x: x["target_y"])
    for it in items:
        it["label_y"] = max(y_min, min(y_max, it["target_y"]))
    # Multiple relaxation passes
    for _ in range(18):
        for i in range(1, len(items)):
            diff = items[i]["label_y"] - items[i - 1]["label_y"]
            if diff < min_gap:
                shift = (min_gap - diff) * 0.5
                items[i - 1]["label_y"] -= shift
                items[i]["label_y"] += shift
        if items[0]["label_y"] < y_min:
            items[0]["label_y"] = y_min
            for i in range(1, len(items)):
                items[i]["label_y"] = max(items[i]["label_y"], items[i - 1]["label_y"] + min_gap)
        if items[-1]["label_y"] > y_max:
            items[-1]["label_y"] = y_max
            for i in range(len(items) - 2, -1, -1):
                items[i]["label_y"] = min(items[i]["label_y"], items[i + 1]["label_y"] - min_gap)
    return items


def draw_dashed_line(draw: ImageDraw.ImageDraw, pts: list[tuple[float, float]], fill, width: int, dash: int = 18, gap: int = 12) -> None:
    if len(pts) < 2:
        return
    draw_on = True
    rem = float(dash)
    for i in range(1, len(pts)):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len < 1e-6:
            continue
        pos = 0.0
        while pos < seg_len:
            take = min(rem, seg_len - pos)
            if draw_on:
                t0 = pos / seg_len
                t1 = (pos + take) / seg_len
                draw.line(
                    [(x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0), (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1)],
                    fill=fill,
                    width=width,
                )
            pos += take
            rem -= take
            if rem <= 1e-3:
                draw_on = not draw_on
                rem = float(dash if draw_on else gap)


def render_line_chart_card(
    base: Image.Image,
    card_box: tuple[int, int, int, int],
    dates: list[str],
    series_cfg: list[dict],
    y_bounds: tuple[float, float],
    y_ticks: list[float],
    draw_progress: float,
    date_label_mode: str = "2026",
    highlight_gold_mdd: dict | None = None,
    rebalance_events: list[dict] | None = None,
    chart_title: str = "",
) -> None:
    """Render a 2x supersampled anti-aliased dynamic line chart inside a notebook card."""
    x0, y0, x1, y1 = card_box
    draw_round_card(base, card_box, radius=22, fill=C_CARD, outline=C_BORDER, outline_w=2, shadow=True)
    cw, ch = x1 - x0, y1 - y0

    S = 2  # 2x supersampling for crisp smooth curves
    hi = Image.new("RGBA", (cw * S, ch * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)

    px0, px1 = 82 * S, (cw - 252) * S
    py0, py1 = 92 * S, (ch - 66) * S
    ymin, ymax = y_bounds

    def tx(idx: int) -> float:
        return px0 + (px1 - px0) * (idx / max(len(dates) - 1, 1))

    def ty(val: float) -> float:
        return py1 - (py1 - py0) * ((val - ymin) / (ymax - ymin))

    # Top bar inside card: title & rolling date capsule
    if chart_title:
        d.text((34 * S, 42 * S), chart_title, font=get_font(24 * S, bold=True), fill=C_INK, anchor="lm")

    max_idx = max(1, int(round((len(dates) - 1) * max(0.01, min(1.0, draw_progress)))))
    cur_date = dates[max_idx]
    date_str = f"起点 {dates[0][:7].replace('-', '.')} → {cur_date[:7].replace('-', '.')}"
    pill_w = 276 * S
    rx1, rx0 = (cw - 32) * S, (cw - 32) * S - pill_w
    d.rounded_rectangle((rx0, 22 * S, rx1, 62 * S), radius=20 * S, fill=C_GREEN_SOFT, outline=C_BORDER, width=2)
    d.text(((rx0 + rx1) // 2, 42 * S), date_str, font=get_font(20 * S, bold=True), fill=C_GREEN, anchor="mm")

    # Y grid & labels
    f_axis = get_font(20 * S, bold=False)
    for tick in y_ticks:
        yy = ty(tick)
        if tick == 100:
            draw_dashed_line(d, [(px0, yy), (px1, yy)], fill=(140, 148, 142, 180), width=3, dash=14, gap=10)
            d.text((px0 - 12 * S, yy), "100", font=get_font(21 * S, bold=True), fill=C_INK, anchor="rm")
        else:
            d.line([(px0, yy), (px1, yy)], fill=(224, 218, 206, 220), width=2)
            d.text((px0 - 12 * S, yy), f"{int(tick)}", font=f_axis, fill=C_FAINT, anchor="rm")

    # X axis ticks
    if date_label_mode == "2026":
        month_marks = ["2026-01", "2026-03", "2026-06", "2026-09", "2026-12"]
        label_map = {"2026-01": "1月", "2026-03": "3月", "2026-06": "6月", "2026-09": "9月", "2026-12": "12月"}
    else:
        month_marks = ["2025-01", "2025-07", "2026-01", "2026-07", "2026-12"]
        label_map = {"2025-01": "25.01", "2025-07": "25.07", "2026-01": "26.01", "2026-07": "26.07", "2026-12": "26.12"}
    for mm in month_marks:
        hits = [i for i, dt in enumerate(dates) if dt.startswith(mm)]
        if hits:
            xi = hits[0] if mm != "2026-12" else hits[-1]
            xx = tx(xi)
            d.line([(xx, py1), (xx, py1 + 8 * S)], fill=C_BORDER, width=2)
            d.text((xx, py1 + 30 * S), label_map[mm], font=f_axis, fill=C_MUTED, anchor="mm")

    # Optional Gold MDD shaded zone (Scene 2)
    if highlight_gold_mdd:
        g_vals = highlight_gold_mdd["vals"]
        p_dt = highlight_gold_mdd["peak_date"]
        t_dt = highlight_gold_mdd["trough_date"]
        p_idx = next((i for i, dt in enumerate(dates) if dt >= p_dt), 0)
        t_idx = next((i for i, dt in enumerate(dates) if dt >= t_dt), len(dates) - 1)
        if max_idx > p_idx + 2:
            end_i = min(max_idx, t_idx)
            peak_y = ty(g_vals[p_idx])
            poly = [(tx(p_idx), peak_y)] + [(tx(i), ty(g_vals[i])) for i in range(p_idx, end_i + 1)] + [(tx(end_i), peak_y)]
            d.polygon(poly, fill=(194, 139, 44, 34))
            # Draw peak-to-trough drop arrow once trough reached
            if max_idx >= t_idx:
                ax_x = tx(p_idx) + 22 * S
                d.line([(tx(p_idx), peak_y), (tx(end_i), peak_y)], fill=(176, 78, 62, 160), width=2)
                d.line([(ax_x, peak_y + 4 * S), (ax_x, ty(g_vals[t_idx]) - 4 * S)], fill=C_RED + (220,), width=4)
                # Label pill
                bx, by = (tx(p_idx) + tx(end_i)) * 0.5 - 20 * S, peak_y - 26 * S
                d.rounded_rectangle((bx - 102 * S, by - 18 * S, bx + 102 * S, by + 18 * S), radius=10 * S, fill=C_RED_SOFT, outline=C_RED, width=2)
                d.text((bx, by), f"黄金回撤 {highlight_gold_mdd['mdd_pct']:.1f}%", font=get_font(19 * S, bold=True), fill=C_RED, anchor="mm")

    # Plot curves (draw background/faded first, hero last)
    label_targets: list[dict] = []
    for cfg in series_cfg:
        vals = cfg["vals"]
        col = cfg["color"]
        alpha = int(round(cfg.get("alpha", 1.0) * 255))
        width = cfg.get("width", 4) * S
        pts = [(tx(i), ty(vals[i])) for i in range(max_idx + 1)]
        if len(pts) >= 2:
            if cfg.get("dashed", False):
                draw_dashed_line(d, pts, fill=col + (alpha,), width=width, dash=18 * S // 2, gap=12 * S // 2)
            else:
                d.line(pts, fill=col + (alpha,), width=width, joint="curve")

        if cfg.get("show_label", True):
            ex, ey = pts[-1]
            cur_v = vals[max_idx]
            pct = cur_v - 100.0
            dot_r = (8 if cfg.get("hero") else 6) * S
            d.ellipse((ex - dot_r, ey - dot_r, ex + dot_r, ey + dot_r), fill=col + (255,), outline=(252, 249, 242, 255), width=3)
            label_targets.append({
                "name": cfg["label"],
                "pct_str": f"{r1(round(pct, 2)):+.1f}%",
                "color": col,
                "target_y": ey,
                "end_x": ex,
                "hero": cfg.get("hero", False),
            })

    # Optional quarterly rebalance golden nodes (Scene 6)
    if rebalance_events:
        for ev in rebalance_events:
            ei = ev["index"]
            if ei <= max_idx:
                ex, ey = tx(ei), ty(ev["nav100"])
                d.ellipse((ex - 11 * S, ey - 11 * S, ex + 11 * S, ey + 11 * S), fill=(252, 242, 218, 240), outline=C_GOLD + (255,), width=4)
                d.ellipse((ex - 5 * S, ey - 5 * S, ex + 5 * S, ey + 5 * S), fill=C_GOLD + (255,))

    # Anti-collision floating right labels
    resolved = solve_label_positions(label_targets, py0 + 18 * S, py1 - 14 * S, min_gap=44 * S)
    lx_start = px1 + 18 * S
    for it in resolved:
        col = it["color"]
        ly = it["label_y"]
        # Connector hairline
        d.line([(it["end_x"] + 6 * S, it["target_y"]), (px1 + 12 * S, ly), (lx_start, ly)], fill=col + (150,), width=2)
        bg = col if it["hero"] else blend_rgba(col, C_CARD, 0.12)
        txt_col = (255, 255, 255) if it["hero"] else C_INK
        pct_col = (255, 244, 214) if it["hero"] else col
        pill_h = 38 * S if it["hero"] else 34 * S
        pill_w_r = 218 * S
        d.rounded_rectangle((lx_start, ly - pill_h // 2, lx_start + pill_w_r, ly + pill_h // 2), radius=10 * S, fill=bg, outline=col, width=2 if it["hero"] else 1)
        f_lbl = get_font(18 * S, bold=True)
        d.text((lx_start + 10 * S, ly), it["name"], font=f_lbl, fill=txt_col, anchor="lm")
        d.text((lx_start + pill_w_r - 10 * S, ly), it["pct_str"], font=f_lbl, fill=pct_col, anchor="rm")

    # Axis frame
    d.line([(px0, py0), (px0, py1), (px1, py1)], fill=(140, 148, 142, 210), width=3)

    # Downsample back to 1x smoothly & composite strictly within card_box
    smooth = hi.resize((cw, ch), Image.Resampling.LANCZOS)
    patch = base.crop((x0, y0, x1, y1)).convert("RGBA")
    patch.alpha_composite(smooth)
    base.paste(patch.convert("RGB"), (x0, y0))


class VideoRenderer:
    def __init__(self) -> None:
        self.market = json.loads((DATA_DIR / "market_data_2025_2026.json").read_text(encoding="utf-8"))
        self.summary = json.loads((DATA_DIR / "summary_metrics.json").read_text(encoding="utf-8"))
        self.timeline = json.loads((DATA_DIR / "timeline.json").read_text(encoding="utf-8"))
        self.bg = make_paper_background()
        self._frame_cache: dict[tuple, Image.Image] = {}

        # Compute split points aligned to narration cues
        sc1 = self.timeline["scenes"][0]
        self.s1_split = float(sc1["subtitles"][1]["start"] - sc1["start"])
        sc6 = self.timeline["scenes"][5]
        self.s6_split = float(sc6["subtitles"][1]["start"] - sc6["start"])

        print("Loading Google Flow clips & matting mascot loops...")
        self.flow_opening = FullFrameFlowClip(FLOW_DIR / "slow_bus_opening.mp4")
        self.flow_opening_card = FullFrameFlowClip(
            FLOW_DIR / "slow_bus_opening.mp4",
            crop_box=(0, 500, 1080, 1500),
            max_size=(690, 504),
        )
        pw, ph = self.flow_opening_card.width, self.flow_opening_card.height
        self.polaroid_photo_x0 = (W - pw) // 2
        self.polaroid_photo_y0 = 768
        self.flow_seasons = FullFrameFlowClip(FLOW_DIR / "slow_bus_seasons.mp4")
        self.anim_tea = AnimatedMascotLoop(
            FLOW_DIR / "aman_tea_loop.mp4", (30, 320, 1045, 1580), max_w=192, max_h=212
        )
        self.anim_point = AnimatedMascotLoop(
            FLOW_DIR / "aman_point_loop.mp4", (20, 220, 1080, 1745), max_w=120, max_h=120
        )
        self.anim_guide = AnimatedMascotLoop(
            FLOW_DIR / "aman_guide_loop.mp4", (10, 240, 1070, 1690), max_w=246, max_h=276
        )

    @staticmethod
    def _paste_centered(base: Image.Image, sprite: Image.Image, box: tuple[int, int, int, int]) -> None:
        x0, y0, x1, y1 = box
        px = x0 + ((x1 - x0) - sprite.width) // 2
        py = y0 + ((y1 - y0) - sprite.height) // 2
        base.paste(sprite, (px, py), sprite)

    def _draw_sky_header_card(
        self,
        img: Image.Image,
        box: tuple[int, int, int, int],
        scene_idx: int,
        total_scenes: int,
        tag_text: str,
        title_line1: str,
        title_line2: str | None,
        highlight_word: str,
        subtitle: str,
    ) -> None:
        draw_translucent_card(img, box, radius=26, fill_rgba=(252, 249, 242, 226), outline_rgb=(196, 186, 166), outline_w=2)
        x0, y0, x1, y1 = box
        d = ImageDraw.Draw(img)
        # Top eyebrow brand row
        cy_top = y0 + 44
        d.ellipse((x0 + 34, cy_top - 17, x0 + 68, cy_top + 17), fill=C_GREEN)
        d.text((x0 + 51, cy_top), "80", font=get_font(17, bold=True), fill=(252, 249, 242), anchor="mm")
        d.text((x0 + 80, cy_top), "80号慢巴士", font=get_font(25, bold=True), fill=C_INK, anchor="lm")
        d.text((x0 + 224, cy_top), f"/  {tag_text}", font=get_font(22, bold=False), fill=C_MUTED, anchor="lm")
        # Scene pill
        px0, py0, px1, py1 = x1 - 134, cy_top - 19, x1 - 34, cy_top + 19
        d.rounded_rectangle((px0, py0, px1, py1), radius=19, fill=C_CARD_ALT, outline=C_BORDER, width=2)
        d.text(((px0 + px1) // 2, cy_top), f"{scene_idx + 1:02d} / {total_scenes:02d}", font=get_font(22, bold=True), fill=C_GREEN, anchor="mm")
        d.line([(x0 + 34, y0 + 80), (x1 - 34, y0 + 80)], fill=(214, 206, 190), width=2)

        if title_line2:
            f_title = get_font(56, bold=True)
            d.text((x0 + 34, y0 + 100), title_line1, font=f_title, fill=C_INK)
            if highlight_word and highlight_word in title_line2:
                pre, _ = title_line2.split(highlight_word, 1)
                hx0 = x0 + 34 + d.textlength(pre, font=f_title)
                hw = d.textlength(highlight_word, font=f_title)
                d.rounded_rectangle((hx0 - 4, y0 + 206, hx0 + hw + 6, y0 + 234), radius=8, fill=C_HIGHLIGHT)
            d.text((x0 + 34, y0 + 170), title_line2, font=f_title, fill=C_INK)
            d.text((x0 + 34, y0 + 248), subtitle, font=get_font(23, bold=False), fill=C_MUTED)
        else:
            f_title = get_font(52, bold=True)
            if highlight_word and highlight_word in title_line1:
                pre, _ = title_line1.split(highlight_word, 1)
                hx0 = x0 + 34 + d.textlength(pre, font=f_title)
                hw = d.textlength(highlight_word, font=f_title)
                d.rounded_rectangle((hx0 - 4, y0 + 138, hx0 + hw + 6, y0 + 162), radius=7, fill=C_HIGHLIGHT)
            d.text((x0 + 34, y0 + 102), title_line1, font=f_title, fill=C_INK)
            d.text((x0 + 34, y0 + 190), subtitle, font=get_font(25, bold=False), fill=C_MUTED)

    def _scene_01_intro(self, sidx: int, n_sc: int, lt: float) -> Image.Image:
        img = self.flow_opening.frame_at_time(lt)
        self._draw_sky_header_card(
            img,
            (48, 86, W - 48, 394),
            scene_idx=sidx,
            total_scenes=n_sc,
            tag_text="2026 年度实测",
            title_line1="跌宕 2026 年",
            title_line2="如何把波动降掉 75%？",
            highlight_word="如何把波动降掉 75%？",
            subtitle="沪深300 · 中证红利 · 恒生 · 国债 · 国内黄金 真实曲线实测",
        )
        draw_bottom_scrim(img, y0=1660, y1=1790)
        return img

    def _scene_06_seasons(self, sidx: int, n_sc: int, lt: float) -> Image.Image:
        prog = min(1.0, max(0.0, lt / max(self.s6_split, 0.01)))
        img = self.flow_seasons.frame_at_progress(prog)
        self._draw_sky_header_card(
            img,
            (48, 92, W - 48, 366),
            scene_idx=sidx,
            total_scenes=n_sc,
            tag_text="两年周期反转彩蛋",
            title_line1="拉长两年看：穿越四季震荡",
            title_line2=None,
            highlight_word="穿越四季",
            subtitle="2025 — 2026 完整周期 · 8 次季度再平衡实测",
        )
        draw_bottom_scrim(img, y0=1660, y1=1790)
        return img

    def _cache_key(self, scene_id: str, lt: float, dur: float) -> tuple | None:
        if scene_id == "scene_01":
            bt = max(0.0, lt - self.s1_split)
            return ("s1_b", round(bt, 2)) if bt < 1.6 else ("s1_b_done",)
        if scene_id == "scene_02":
            n = len(self.market["y2026"]["dates"]) - 1
            dp = ease_in_out(min(1.0, max(0.0, (lt - 0.3) / max(dur * 0.68, 1.0))))
            return ("s2", max(1, int(round(n * max(0.01, dp)))))
        if scene_id == "scene_03":
            n = len(self.market["y2026"]["dates"]) - 1
            dp = ease_in_out(min(1.0, max(0.0, (lt - 0.25) / max(dur * 0.45, 1.0))))
            bp = ease_out_cubic(min(1.0, max(0.0, (lt - 0.5) / 0.85)))
            return ("s3", max(1, int(round(n * max(0.01, dp)))), round(bp, 2))
        if scene_id == "scene_04":
            n = len(self.market["y2026"]["dates"]) - 1
            dp = ease_in_out(min(1.0, max(0.0, (lt - 0.2) / max(dur * 0.55, 1.0))))
            return ("s4", max(1, int(round(n * max(0.01, dp)))))
        if scene_id == "scene_05":
            p1 = ease_out_cubic(min(1.0, max(0.0, (lt - 0.15) / 1.3)))
            p2 = ease_out_cubic(min(1.0, max(0.0, (lt - 0.75) / 1.3)))
            return ("s5", round(p1, 2), round(p2, 2))
        if scene_id == "scene_06":
            bt = max(0.0, lt - self.s6_split)
            n = len(self.market["y2025_2026"]["dates"]) - 1
            dp = ease_in_out(min(1.0, max(0.0, (bt - 0.15) / max((dur - self.s6_split) * 0.65, 1.0))))
            return ("s6_b", max(1, int(round(n * max(0.01, dp)))))
        if scene_id == "scene_07":
            return ("s7_done",) if lt > 1.1 else ("s7", round(lt, 2))
        return None

    def _render_base_cached(self, scene_id: str, scene_idx: int, local_t: float, sc_dur: float) -> Image.Image:
        ck = self._cache_key(scene_id, local_t, sc_dur)
        if ck is not None and ck in self._frame_cache:
            return self._frame_cache[ck].copy()

        img = self.bg.copy()
        prog = max(0.0, min(1.0, local_t / max(sc_dur, 0.01)))
        m26 = self.summary["y2026"]["metrics"]
        m2y = self.summary["y2025_2026"]["metrics"]
        n_sc = len(self.timeline["scenes"])

        if scene_id == "scene_01":
            self._scene_01(img, scene_idx, n_sc, max(0.0, local_t - self.s1_split), prog, m26)
        elif scene_id == "scene_02":
            self._scene_02(img, scene_idx, n_sc, local_t, sc_dur, m26)
        elif scene_id == "scene_03":
            self._scene_03(img, scene_idx, n_sc, local_t, sc_dur, m26)
        elif scene_id == "scene_04":
            self._scene_04(img, scene_idx, n_sc, local_t, sc_dur, m26)
        elif scene_id == "scene_05":
            self._scene_05(img, scene_idx, n_sc, local_t, sc_dur, m26)
        elif scene_id == "scene_06":
            self._scene_06(img, scene_idx, n_sc, max(0.0, local_t - self.s6_split), max(sc_dur - self.s6_split, 1.0), m2y)
        elif scene_id == "scene_07":
            self._scene_07(img, scene_idx, n_sc, local_t, prog)

        if ck is not None:
            if len(self._frame_cache) > 120:
                self._frame_cache.clear()
            self._frame_cache[ck] = img.copy()
        return img

    def render_scene_frame(self, scene_id: str, scene_idx: int, local_t: float, sc_dur: float) -> Image.Image:
        n_sc = len(self.timeline["scenes"])

        if scene_id == "scene_01":
            if local_t < self.s1_split:
                return self._scene_01_intro(scene_idx, n_sc, local_t)
            part_b = self._render_base_cached(scene_id, scene_idx, local_t, sc_dur)
            live_bus = self.flow_opening_card.frame_at_loop(local_t)
            part_b.paste(live_bus, (self.polaroid_photo_x0, self.polaroid_photo_y0))
            if local_t < self.s1_split + SPLIT_FADE_SEC:
                alpha = ease_in_out((local_t - self.s1_split) / SPLIT_FADE_SEC)
                part_a = self._scene_01_intro(scene_idx, n_sc, local_t)
                return Image.blend(part_a, part_b, alpha)
            return part_b

        if scene_id == "scene_06":
            if local_t < self.s6_split:
                return self._scene_06_seasons(scene_idx, n_sc, local_t)
            part_b = self._render_base_cached(scene_id, scene_idx, local_t, sc_dur)
            if local_t < self.s6_split + SPLIT_FADE_SEC:
                alpha = ease_in_out((local_t - self.s6_split) / SPLIT_FADE_SEC)
                part_a = self._scene_06_seasons(scene_idx, n_sc, self.s6_split)
                return Image.blend(part_a, part_b, alpha)
            return part_b

        img = self._render_base_cached(scene_id, scene_idx, local_t, sc_dur)
        if scene_id == "scene_02":
            self._paste_centered(img, self.anim_tea.frame_at(local_t), (72, 1252, 264, 1462))
        elif scene_id == "scene_03":
            self._paste_centered(img, self.anim_point.frame_at(local_t), (78, 1334, 198, 1454))
        elif scene_id == "scene_07":
            self._paste_centered(img, self.anim_guide.frame_at(local_t), (88, 1022, 334, 1298))
        return img

    def _scene_01(self, img: Image.Image, sidx: int, n_sc: int, lt: float, prog: float, m26: dict) -> None:
        draw_header(img, sidx, n_sc, "资产配置实测 · 2026年度回测")
        d = ImageDraw.Draw(img)
        # Eyebrow pill
        d.rounded_rectangle((58, 212, 376, 258), radius=23, fill=C_GREEN_SOFT, outline=C_GREEN, width=2)
        d.text((217, 235), "● 真实日线回测 · 含2年彩蛋", font=get_font(22, bold=True), fill=C_GREEN, anchor="mm")

        # Main hero title
        d.text((58, 286), "跌宕 2026 年", font=get_font(62, bold=True), fill=C_INK)
        d.rounded_rectangle((56, 404, 718, 434), radius=8, fill=C_HIGHLIGHT)
        d.text((58, 368), "如何把波动降掉 75%？", font=get_font(62, bold=True), fill=C_INK)
        d.text((58, 458), "沪深300 · 中证红利 · 恒生 · 国债 · 国内黄金 真实曲线实测", font=get_font(26, bold=False), fill=C_MUTED)

        # 3 staggered shock KPI cards (relative to Part B start)
        cards = [
            ("国内黄金", "2026 年内最大回撤", f"{m26['gold']['max_drawdown_pct']:.1f}%", C_GOLD, C_GOLD_SOFT, 0.05),
            ("恒生科技", "2026 全年累计涨跌", f"{m26['hstech']['return_pct']:.1f}%", C_PURPLE, (240, 236, 244), 0.45),
            ("沪深 300", "2026 全年累计涨跌", f"{m26['csi300']['return_pct']:.1f}%", C_RED, C_RED_SOFT, 0.85),
        ]
        card_w = 304
        gap = 24
        start_x = 58
        for i, (name, sub, val, col, soft, delay) in enumerate(cards):
            t_in = ease_out_cubic((lt - delay) / 0.55)
            if t_in <= 0.01:
                continue
            x0 = start_x + i * (card_w + gap)
            y_off = int((1.0 - t_in) * 55)
            y0, y1 = 522 + y_off, 726 + y_off
            draw_round_card(img, (x0, y0, x0 + card_w, y1), radius=20, fill=C_CARD, outline=col, outline_w=3)
            d = ImageDraw.Draw(img)
            draw_tape(d, x0 + card_w // 2, y0, w=88, h=18, fill=soft)
            d.text((x0 + card_w // 2, y0 + 48), name, font=get_font(29, bold=True), fill=C_INK, anchor="mm")
            d.text((x0 + card_w // 2, y0 + 90), sub, font=get_font(20, bold=False), fill=C_MUTED, anchor="mm")
            d.text((x0 + card_w // 2, y0 + 146), val, font=get_font(48, bold=True), fill=col, anchor="mm")

        # Taped Style C Polaroid frame (live Flow bus clip pasted dynamically after cache)
        pw, ph = self.flow_opening_card.width, self.flow_opening_card.height
        pad_x, pad_top, pad_bottom = 14, 14, 48
        card_x0 = self.polaroid_photo_x0 - pad_x
        card_y0 = self.polaroid_photo_y0 - pad_top
        card_x1 = self.polaroid_photo_x0 + pw + pad_x
        card_y1 = self.polaroid_photo_y0 + ph + pad_bottom
        draw_round_card(img, (card_x0, card_y0, card_x1, card_y1), radius=18, fill=C_CARD, outline=C_BORDER, outline_w=2, shadow=True)
        d = ImageDraw.Draw(img)
        d.rectangle(
            (self.polaroid_photo_x0 - 1, self.polaroid_photo_y0 - 1, self.polaroid_photo_x0 + pw, self.polaroid_photo_y0 + ph),
            outline=(218, 210, 194),
            width=1,
        )
        draw_tape(d, card_x0 + 84, card_y0, w=88, h=20, fill=(224, 211, 182))
        draw_tape(d, card_x1 - 84, card_y0, w=88, h=20, fill=(224, 211, 182))
        d.text((W // 2, self.polaroid_photo_y0 + ph + 25), "80号慢巴士 · 穿越震荡，稳步前行", font=get_font(19, bold=True), fill=C_MUTED, anchor="mm")

        # Bottom summary sticker strip
        draw_round_card(img, (118, 1352, W - 118, 1464), radius=22, fill=C_CARD_ALT, outline=C_BORDER, outline_w=2)
        d = ImageDraw.Draw(img)
        d.text((W // 2, 1392), "实测数据：2024.12.31 — 2026.12.24（腾讯前复权日线）", font=get_font(24, bold=True), fill=C_GREEN, anchor="mm")
        d.text((W // 2, 1432), "含：等权伪分散反面教材  ·  季度再平衡两年反转彩蛋", font=get_font(22, bold=False), fill=C_MUTED, anchor="mm")

    def _scene_02(self, img: Image.Image, sidx: int, n_sc: int, lt: float, dur: float, m26: dict) -> None:
        draw_header(img, sidx, n_sc, "2026 单资产走势回放")
        draw_scene_heading(
            img,
            "同一片市场，冰火两重天",
            "冰火两重天",
            "起点 2025.12.31 统一设为 100，逐日回放 6 类代表资产",
        )
        navs = self.market["y2026"]["nav100"]
        dates = self.market["y2026"]["dates"]
        draw_p = ease_in_out(min(1.0, (lt - 0.3) / max(dur * 0.68, 1.0)))

        series = [
            {"label": "上证国债", "vals": navs["gov_bond"], "color": C_BOND, "width": 4},
            {"label": "中证红利*", "vals": navs["div_tr"], "color": C_DIV, "width": 4},
            {"label": "恒生指数", "vals": navs["hsi"], "color": C_BLUE, "width": 3},
            {"label": "沪深300", "vals": navs["csi300"], "color": C_CSI, "width": 4},
            {"label": "恒生科技", "vals": navs["hstech"], "color": C_PURPLE, "width": 4},
            {"label": "国内黄金", "vals": navs["gold"], "color": C_GOLD, "width": 5},
        ]
        render_line_chart_card(
            img,
            (50, 344, W - 50, 1210),
            dates=dates,
            series_cfg=series,
            y_bounds=(56, 136),
            y_ticks=[60, 80, 100, 120],
            draw_progress=draw_p,
            date_label_mode="2026",
            highlight_gold_mdd={
                "vals": navs["gold"],
                "peak_date": m26["gold"]["mdd_peak_date"],
                "trough_date": m26["gold"]["mdd_trough_date"],
                "mdd_pct": m26["gold"]["max_drawdown_pct"],
            },
            chart_title="2026 净值曲线（起点=100）",
        )

        # Bottom insight strip (animated aman_tea overlaid after cache)
        draw_round_card(img, (50, 1244, W - 50, 1456), radius=22, fill=C_CARD, outline=C_BORDER, outline_w=2)
        d = ImageDraw.Draw(img)
        d.text((284, 1280), "车长观察：*中证红利采用含息回报代理口径", font=get_font(22, bold=True), fill=C_GREEN)
        d.text((284, 1324), f"● 国内黄金：1月29日冲高 +{m26['gold']['high_ret_pct']:.1f}%，随后深撤 {m26['gold']['max_drawdown_pct']:.1f}%", font=get_font(25, bold=True), fill=C_GOLD)
        d.text((284, 1368), f"● 上证国债：全年慢涨 +{m26['gov_bond']['return_pct']:.1f}%，最大回撤仅 {m26['gov_bond']['max_drawdown_pct']:.1f}%", font=get_font(25, bold=True), fill=C_BOND)
        d.text((284, 1410), f"● 恒生科技：全年 {m26['hstech']['return_pct']:.1f}%，高弹性背后同样藏着深坑", font=get_font(23, bold=False), fill=C_MUTED)

    def _scene_03(self, img: Image.Image, sidx: int, n_sc: int, lt: float, dur: float, m26: dict) -> None:
        draw_header(img, sidx, n_sc, "反面教材 · 伪分散")
        draw_scene_heading(
            img,
            "各买 25%，为什么还是很颠簸？",
            "还是很颠簸",
            "资金各占 1/4，但港股与 A 股相关性偏高，且风险集中在高波资产",
        )
        navs = self.market["y2026"]["nav100"]
        dates = self.market["y2026"]["dates"]
        draw_p = ease_in_out(min(1.0, (lt - 0.25) / max(dur * 0.45, 1.0)))

        series = [
            {"label": "上证国债", "vals": navs["gov_bond"], "color": C_BOND, "width": 2, "alpha": 0.26, "show_label": False},
            {"label": "恒生指数", "vals": navs["hsi"], "color": C_BLUE, "width": 2, "alpha": 0.26, "show_label": False},
            {"label": "沪深300", "vals": navs["csi300"], "color": C_CSI, "width": 2, "alpha": 0.26, "show_label": False},
            {"label": "国内黄金", "vals": navs["gold"], "color": C_GOLD, "width": 3, "alpha": 0.34, "show_label": True},
            {"label": "等权25%×4", "vals": navs["equal_25"], "color": C_RED, "width": 6, "dashed": True, "hero": True},
        ]
        render_line_chart_card(
            img,
            (50, 344, W - 50, 1054),
            dates=dates,
            series_cfg=series,
            y_bounds=(68, 134),
            y_ticks=[70, 85, 100, 115, 130],
            draw_progress=draw_p,
            date_label_mode="2026",
            chart_title="各买 25% 等权组合（红虚线）仍剧烈起伏",
        )

        # Risk contribution stacked bar + correlation insight card
        rc = self.summary["y2026"]["risk_contribution_pct"]["equal_25"]
        corr2y = self.summary["y2025_2026"]["correlations"]
        corr_hsi_csi = corr2y["csi300"]["hsi"]
        corr_bond_csi = corr2y["csi300"]["gov_bond"]

        draw_round_card(img, (50, 1084, W - 50, 1456), radius=22, fill=C_CARD, outline=C_RED, outline_w=2)
        d = ImageDraw.Draw(img)
        d.text((84, 1118), "真相揭秘：2026 等权组合「波动风险占比」", font=get_font(27, bold=True), fill=C_INK)
        d.text((W - 84, 1122), f"最大回撤 {m26['equal_25']['max_drawdown_pct']:.1f}%", font=get_font(24, bold=True), fill=C_RED, anchor="rm")

        bar_x0, bar_x1, bar_y0, bar_y1 = 84, W - 84, 1168, 1230
        total_w = bar_x1 - bar_x0
        bar_prog = ease_out_cubic((lt - 0.5) / 0.85)
        segs = [
            ("国内黄金", rc["gold"], C_GOLD),
            ("恒生指数", rc["hsi"], C_BLUE),
            ("沪深300", rc["csi300"], C_CSI),
            ("上证国债", rc["gov_bond"], C_BOND),
        ]
        cx = bar_x0
        for name, pct, col in segs:
            sw = int(round(total_w * (pct / 100.0) * bar_prog))
            if sw > 2:
                d.rectangle((cx, bar_y0, cx + sw, bar_y1), fill=col)
                if sw >= 100:
                    d.text((cx + sw // 2, (bar_y0 + bar_y1) // 2), f"{name} {pct:.1f}%", font=get_font(21, bold=True), fill=(255, 255, 255), anchor="mm")
                cx += sw
        d.rectangle((bar_x0, bar_y0, bar_x1, bar_y1), outline=C_INK, width=2)

        d.text((84, 1248), f"● 资金各占 25%  →  风险占比：黄金 {rc['gold']:.1f}% | 港股 {rc['hsi']:.1f}% | 300 {rc['csi300']:.1f}% | 国债 {rc['gov_bond']:.1f}%", font=get_font(20, bold=True), fill=C_MUTED)

        # Correlation comparison pill row (HSI vs CSI300 high vs GovBond negative)
        d.rounded_rectangle((84, 1286, W - 84, 1334), radius=12, fill=C_CARD_ALT, outline=C_BORDER, width=1)
        d.text(
            (W // 2, 1310),
            f"近两年日收益相关性：沪深300 vs 恒生 {corr_hsi_csi:.2f}（易同步）   |   vs 上证国债 {corr_bond_csi:.2f}（真低相关）",
            font=get_font(21, bold=True),
            fill=C_BLUE,
            anchor="mm",
        )

        d = ImageDraw.Draw(img)
        d.rounded_rectangle((216, 1356, W - 84, 1432), radius=16, fill=C_RED_SOFT, outline=C_RED, width=2)
        d.text(((216 + W - 84) // 2, 1394), "车长划重点：港股难避 A 股波动，要给国债留够压舱比例。", font=get_font(23, bold=True), fill=C_RED, anchor="mm")

    def _scene_04(self, img: Image.Image, sidx: int, n_sc: int, lt: float, dur: float, m26: dict) -> None:
        draw_header(img, sidx, n_sc, "均衡组合登场")
        draw_scene_heading(
            img,
            "均衡示范组合：平稳穿越风暴",
            "平稳穿越风暴",
            "按风险分工配比 + 每季度再平衡，把情绪拉回舒服区间",
        )
        # Weight pills strip
        pills = [
            ("上证国债 50%", C_BOND),
            ("沪深300 15%", C_CSI),
            ("中证红利 15%", C_DIV),
            ("恒生 10%", C_BLUE),
            ("黄金 10%", C_GOLD),
        ]
        d = ImageDraw.Draw(img)
        px = 50
        for label, col in pills:
            pw = int(d.textlength(label, font=get_font(22, bold=True))) + 34
            d.rounded_rectangle((px, 336, px + pw, 382), radius=23, fill=blend_rgba(col, C_CARD, 0.14), outline=col, width=2)
            d.text((px + pw // 2, 359), label, font=get_font(22, bold=True), fill=col, anchor="mm")
            px += pw + 12

        navs = self.market["y2026"]["nav100"]
        dates = self.market["y2026"]["dates"]
        draw_p = ease_in_out(min(1.0, (lt - 0.2) / max(dur * 0.55, 1.0)))

        series = [
            {"label": "恒生科技", "vals": navs["hstech"], "color": C_PURPLE, "width": 2, "alpha": 0.22, "show_label": False},
            {"label": "国内黄金", "vals": navs["gold"], "color": C_GOLD, "width": 2, "alpha": 0.28, "show_label": False},
            {"label": "沪深300", "vals": navs["csi300"], "color": C_CSI, "width": 2, "alpha": 0.28, "show_label": False},
            {"label": "等权25%×4", "vals": navs["equal_25"], "color": C_RED, "width": 3, "dashed": True, "alpha": 0.72, "show_label": True},
            {"label": "上证国债", "vals": navs["gov_bond"], "color": C_BOND, "width": 3, "alpha": 0.85, "show_label": True},
            {"label": "均衡组合", "vals": navs["balanced_q"], "color": C_GREEN, "width": 7, "hero": True},
        ]
        render_line_chart_card(
            img,
            (50, 404, W - 50, 1180),
            dates=dates,
            series_cfg=series,
            y_bounds=(56, 132),
            y_ticks=[60, 80, 100, 120],
            draw_progress=draw_p,
            date_label_mode="2026",
            chart_title="2026 实测：森林绿粗线 = 均衡组合（季度再平衡）",
        )

        # Bottom twin KPI highlight cards
        bal = m26["balanced_q"]
        draw_round_card(img, (50, 1212, 524, 1456), radius=22, fill=C_GREEN_SOFT, outline=C_GREEN, outline_w=3)
        draw_round_card(img, (556, 1212, W - 50, 1456), radius=22, fill=C_CARD, outline=C_GREEN, outline_w=3)
        d = ImageDraw.Draw(img)
        d.text((287, 1262), "均衡组合 · 2026 收益", font=get_font(25, bold=True), fill=C_GREEN, anchor="mm")
        d.text((287, 1344), f"{r1(bal['return_pct']):+.1f}%", font=get_font(62, bold=True), fill=C_GREEN, anchor="mm")
        d.text((287, 1412), f"同期沪深300 {r1(m26['csi300']['return_pct']):+.1f}% / 黄金 {r1(m26['gold']['return_pct']):+.1f}%", font=get_font(21, bold=False), fill=C_MUTED, anchor="mm")

        d.text((793, 1262), "均衡组合 · 2026 最大回撤", font=get_font(25, bold=True), fill=C_INK, anchor="mm")
        d.text((793, 1344), f"{r1(bal['max_drawdown_pct']):.1f}%", font=get_font(62, bold=True), fill=C_GREEN, anchor="mm")
        d.text((793, 1412), f"年化波动率仅 {bal['annual_vol_pct']:.1f}%（低波体验）", font=get_font(21, bold=False), fill=C_MUTED, anchor="mm")

    def _draw_hbar_card(
        self,
        base: Image.Image,
        box: tuple[int, int, int, int],
        title: str,
        badge: str,
        badge_col: tuple[int, int, int],
        items: list[tuple[str, float, tuple[int, int, int], bool]],
        max_abs: float,
        anim_p: float,
        is_negative: bool = False,
    ) -> None:
        x0, y0, x1, y1 = box
        draw_round_card(base, box, radius=22, fill=C_CARD, outline=C_BORDER, outline_w=2)
        d = ImageDraw.Draw(base)
        d.text((x0 + 34, y0 + 44), title, font=get_font(30, bold=True), fill=C_INK, anchor="lm")
        # Badge pill
        bw = int(d.textlength(badge, font=get_font(21, bold=True))) + 34
        d.rounded_rectangle((x1 - 34 - bw, y0 + 24, x1 - 34, y0 + 64), radius=20, fill=blend_rgba(badge_col, C_CARD, 0.14), outline=badge_col, width=2)
        d.text((x1 - 34 - bw // 2, y0 + 44), badge, font=get_font(21, bold=True), fill=badge_col, anchor="mm")
        d.line([(x0 + 34, y0 + 82), (x1 - 34, y0 + 82)], fill=C_GRID, width=2)

        row_y = y0 + 114
        row_step = 76
        lbl_x = x0 + 228
        bar_x0 = x0 + 248
        bar_max_w = (x1 - 34) - bar_x0 - 118
        for name, val, col, hero in items:
            cy = row_y + 22
            f_lbl = get_font(26, bold=hero)
            d.text((lbl_x, cy), name, font=f_lbl, fill=C_GREEN if hero else C_INK, anchor="rm")
            # Track
            d.rounded_rectangle((bar_x0, cy - 18, bar_x0 + bar_max_w, cy + 18), radius=10, fill=(238, 232, 220))
            frac = min(1.0, abs(val) / max_abs) * anim_p
            bw_cur = max(12, int(round(bar_max_w * frac)))
            d.rounded_rectangle((bar_x0, cy - 18, bar_x0 + bw_cur, cy + 18), radius=10, fill=col)
            if hero:
                d.rounded_rectangle((bar_x0 - 3, cy - 21, bar_x0 + bw_cur + 3, cy + 21), radius=12, outline=C_GREEN, width=3)
            disp_v = abs(val) * anim_p
            v_str = f"-{r1(disp_v):.1f}%" if is_negative else f"{r1(disp_v):.1f}%"
            d.text((bar_x0 + bw_cur + 16, cy), v_str, font=get_font(26, bold=True), fill=col, anchor="lm")
            row_y += row_step

    def _scene_05(self, img: Image.Image, sidx: int, n_sc: int, lt: float, dur: float, m26: dict) -> None:
        draw_header(img, sidx, n_sc, "波动率与回撤对比")
        draw_scene_heading(
            img,
            "把数字摊在桌上，差距一目了然",
            "一目了然",
            "2026 年单资产 vs 组合：波动降幅最高超七成",
        )
        p1 = ease_out_cubic(min(1.0, (lt - 0.15) / 1.3))
        p2 = ease_out_cubic(min(1.0, (lt - 0.75) / 1.3))
        vol_drop = (1.0 - m26["balanced_q"]["annual_vol_pct"] / m26["gold"]["annual_vol_pct"]) * 100.0

        vol_items = [
            ("国内黄金", m26["gold"]["annual_vol_pct"], C_GOLD, False),
            ("恒生科技", m26["hstech"]["annual_vol_pct"], C_PURPLE, False),
            ("沪深 300", m26["csi300"]["annual_vol_pct"], C_CSI, False),
            ("等权 25%×4", m26["equal_25"]["annual_vol_pct"], C_RED, False),
            ("均衡组合(季调)", m26["balanced_q"]["annual_vol_pct"], C_GREEN, True),
        ]
        self._draw_hbar_card(
            img,
            (50, 356, W - 50, 868),
            "2026 年化波动率（越短越稳）",
            f"较黄金降 {vol_drop:.1f}%",
            C_GREEN,
            vol_items,
            max_abs=35.0,
            anim_p=p1,
            is_negative=False,
        )

        mdd_items = [
            ("恒生科技", m26["hstech"]["max_drawdown_pct"], C_PURPLE, False),
            ("国内黄金", m26["gold"]["max_drawdown_pct"], C_GOLD, False),
            ("沪深 300", m26["csi300"]["max_drawdown_pct"], C_CSI, False),
            ("等权 25%×4", m26["equal_25"]["max_drawdown_pct"], C_RED, False),
            ("均衡组合(季调)", m26["balanced_q"]["max_drawdown_pct"], C_GREEN, True),
        ]
        self._draw_hbar_card(
            img,
            (50, 902, W - 50, 1414),
            "2026 最大回撤（越短越抗跌）",
            "锁进个位数",
            C_RED,
            mdd_items,
            max_abs=48.0,
            anim_p=p2,
            is_negative=True,
        )

        d = ImageDraw.Draw(img)
        d.text((W // 2, 1446), "注：2026 上证国债年化波动率 0.6%、最大回撤 -0.2%，与股票低相关互补", font=get_font(22, bold=False), fill=C_MUTED, anchor="mm")

    def _scene_06(self, img: Image.Image, sidx: int, n_sc: int, lt: float, dur: float, m2y: dict) -> None:
        draw_header(img, sidx, n_sc, "两年周期反转彩蛋")
        draw_scene_heading(
            img,
            "拉长两年看：配债没耽误赚钱",
            "没耽误赚钱",
            "2025—2026 完整周期 + 8 个金色季度再平衡节点",
        )
        navs = self.market["y2025_2026"]["nav100"]
        dates = self.market["y2025_2026"]["dates"]
        rebal = self.market["y2025_2026"]["rebalance_events"]
        draw_p = ease_in_out(min(1.0, max(0.0, (lt - 0.15) / max(dur * 0.65, 1.0))))

        series = [
            {"label": "国内黄金", "vals": navs["gold"], "color": C_GOLD, "width": 3, "alpha": 0.48},
            {"label": "恒生科技", "vals": navs["hstech"], "color": C_PURPLE, "width": 3, "alpha": 0.55},
            {"label": "沪深300", "vals": navs["csi300"], "color": C_CSI, "width": 3, "alpha": 0.65},
            {"label": "上证国债", "vals": navs["gov_bond"], "color": C_BOND, "width": 3, "alpha": 0.85},
            {"label": "均衡(不调)", "vals": navs["balanced_bh"], "color": C_BH, "width": 3, "dashed": True, "alpha": 0.9},
            {"label": "均衡(季调)", "vals": navs["balanced_q"], "color": C_GREEN, "width": 6, "hero": True},
        ]
        render_line_chart_card(
            img,
            (50, 344, W - 50, 1188),
            dates=dates,
            series_cfg=series,
            y_bounds=(68, 210),
            y_ticks=[80, 100, 130, 160, 190],
            draw_progress=draw_p,
            date_label_mode="2Y",
            rebalance_events=rebal,
            chart_title="2025–2026 两年周期（金色圆点=季度再平衡）",
        )

        # Bottom summary comparison cards
        bq = m2y["balanced_q"]
        bb = m2y["balanced_bh"]
        bonus = bq["return_pct"] - bb["return_pct"]
        dd_save = abs(bb["max_drawdown_pct"]) - abs(bq["max_drawdown_pct"])

        draw_round_card(img, (50, 1220, W - 50, 1456), radius=22, fill=C_GOLD_SOFT, outline=C_GOLD, outline_w=2)
        d = ImageDraw.Draw(img)
        d.text((84, 1254), "● 金色彩蛋：季度再平衡帮你在高位自动止盈", font=get_font(26, bold=True), fill=(122, 82, 16))
        cols = [
            ("沪深300(2年)", f"{m2y['csi300']['return_pct']:+.1f}%", C_CSI),
            ("上证国债(2年)", f"{m2y['gov_bond']['return_pct']:+.1f}%", C_BOND),
            ("均衡·不调仓", f"{bb['return_pct']:+.1f}%", C_MUTED),
            ("均衡·季调", f"{bq['return_pct']:+.1f}%", C_GREEN),
        ]
        cw = 216
        for i, (lab, val, col) in enumerate(cols):
            cx0 = 76 + i * (cw + 18)
            draw_round_card(img, (cx0, 1296, cx0 + cw, 1396), radius=14, fill=C_CARD, outline=col if i == 3 else C_BORDER, outline_w=3 if i == 3 else 1, shadow=False)
            d = ImageDraw.Draw(img)
            d.text((cx0 + cw // 2, 1326), lab, font=get_font(20, bold=False), fill=C_MUTED, anchor="mm")
            d.text((cx0 + cw // 2, 1366), val, font=get_font(34, bold=True), fill=col, anchor="mm")
        d.text((W // 2, 1428), f"季度再平衡多留 +{r1(bonus):.1f}% 收益，最大回撤再少 {r1(dd_save):.1f} 个百分点（锁在 {r1(bq['max_drawdown_pct']):.1f}%）", font=get_font(22, bold=True), fill=C_GREEN, anchor="mm")

    def _scene_07(self, img: Image.Image, sidx: int, n_sc: int, lt: float, prog: float) -> None:
        draw_header(img, sidx, n_sc, "行动清单与收尾")
        draw_scene_heading(
            img,
            "资产配置，记住这 3 句话",
            "这 3 句话",
            "不赌明年谁涨第一，稳稳做 80 分投资者",
        )

        # 3 checklist cards
        items = [
            ("1", "纯债压舱稳心态", "给低波动纯债留够核心比例，遇股市回调才能睡得着、拿得住。", C_BOND),
            ("2", "认清相关性做真分散", "恒生与 A 股相关性达 0.60，需靠纯债、红利与黄金真正互补。", C_BLUE),
            ("3", "定期再平衡管住手", "涨多自动止盈、跌深纪律补回，用规则对抗追涨杀跌的人性。", C_GREEN),
        ]
        y = 356
        for idx, (num, title, desc, col) in enumerate(items):
            ti = ease_out_cubic((lt - idx * 0.25) / 0.5)
            yo = int((1.0 - ti) * 30)
            draw_round_card(img, (54, y + yo, W - 54, y + 158 + yo), radius=20, fill=C_CARD, outline=C_BORDER, outline_w=2)
            d = ImageDraw.Draw(img)
            d.ellipse((86, y + 46 + yo, 152, y + 112 + yo), fill=blend_rgba(col, C_CARD, 0.14), outline=col, width=3)
            d.text((119, y + 79 + yo), num, font=get_font(34, bold=True), fill=col, anchor="mm")
            d.text((178, y + 42 + yo), title, font=get_font(32, bold=True), fill=col)
            d.text((178, y + 96 + yo), desc, font=get_font(23, bold=False), fill=C_MUTED)
            y += 182

        # Vintage bus ticket closing card (zero forbidden terms)
        tx0, ty0, tx1, ty1 = 54, 938, W - 54, 1424
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((tx0, ty0, tx1, ty1), radius=26, fill=(251, 247, 236), outline=C_GREEN, width=3)
        # Ticket side notches
        for nx in (tx0, tx1):
            d.ellipse((nx - 20, (ty0 + ty1) // 2 - 20, nx + 20, (ty0 + ty1) // 2 + 20), fill=C_PAPER, outline=C_GREEN, width=3)
        # Animated aman_guide overlaid post-cache
        d = ImageDraw.Draw(img)
        d.text((366, 1002), "80号慢巴士 · 车厢投票", font=get_font(24, bold=True), fill=C_GOLD)
        d.line([(366, 1040), (636, 1040)], fill=C_GOLD, width=2)
        d.text((366, 1068), "给你 10 万做 2027 配置", font=get_font(38, bold=True), fill=C_INK)
        d.text((366, 1122), "你会把几成放进债券里？", font=get_font(38, bold=True), fill=C_GREEN)

        opts = [
            ("① 5 成稳健派", C_GREEN),
            ("② 3 成均衡派", C_BLUE),
            ("③ 全仓进攻派", C_RED),
        ]
        ox = 366
        for label, col in opts:
            ow = int(d.textlength(label, font=get_font(23, bold=True))) + 32
            d.rounded_rectangle((ox, 1200, ox + ow, 1254), radius=12, fill=blend_rgba(col, C_CARD, 0.14), outline=col, width=2)
            d.text((ox + ow // 2, 1227), label, font=get_font(23, bold=True), fill=col, anchor="mm")
            ox += ow + 14

        d.text((366, 1298), "评论区敲数字聊聊你的配置想法 →", font=get_font(25, bold=True), fill=C_MUTED)
        d.text((366, 1348), "做 80 分投资者，过满分生活", font=get_font(24, bold=False), fill=C_FAINT)

    def get_active_subtitle(self, t: float) -> str:
        for sc in self.timeline["scenes"]:
            for sub in sc["subtitles"]:
                if sub["start"] - 0.05 <= t <= sub["end"] + 0.12:
                    return sub["text"]
        return ""

    def render_at_time(self, t: float) -> Image.Image:
        scenes = self.timeline["scenes"]
        total_dur = self.timeline["total_duration"]
        # Find active scene
        sidx = len(scenes) - 1
        for i, sc in enumerate(scenes):
            if sc["start"] <= t < sc["end"]:
                sidx = i
                break
        sc = scenes[sidx]
        frame = self.render_scene_frame(sc["id"], sidx, t - sc["start"], sc["duration"])

        # Smooth cross-fade transition with previous scene
        if sidx > 0 and (t - sc["start"]) < TRANSITION_SEC:
            prev_sc = scenes[sidx - 1]
            alpha = ease_in_out((t - sc["start"]) / TRANSITION_SEC)
            prev_frame = self.render_scene_frame(prev_sc["id"], sidx - 1, prev_sc["duration"], prev_sc["duration"])
            frame = Image.blend(prev_frame, frame, alpha)

        # Draw subtitle & footer on top so they remain razor sharp across fades
        draw_subtitle_bar(frame, self.get_active_subtitle(t))
        draw_footer(frame, t / max(total_dur, 0.01))
        return frame


def render_previews(vr: VideoRenderer) -> None:
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    scenes = vr.timeline["scenes"]

    # Extra Flow full-bleed hook & seasons bridge previews
    extra_shots = [
        ("scene_01_intro", 3.5),
        ("scene_06_seasons", scenes[5]["start"] + vr.s6_split * 0.78),
    ]
    for name, t in extra_shots:
        img = vr.render_at_time(t)
        out = PREVIEW_DIR / f"{name}.png"
        img.save(out, format="PNG")
        print(f"  Preview saved -> {out} (t={t:.2f}s)")

    for sc in scenes:
        if sc["id"] == "scene_01":
            t = 15.0
        else:
            sub = sc["subtitles"][-1] if sc["subtitles"] else None
            t = (sub["start"] + sub["end"]) * 0.5 if sub else (sc["start"] + sc["duration"] * 0.85)
            t = max(sc["start"] + sc["duration"] * 0.82, min(t, sc["end"] - 0.15))
        img = vr.render_at_time(t)
        out = PREVIEW_DIR / f"{sc['id']}.png"
        img.save(out, format="PNG")
        print(f"  Preview saved -> {out} (t={t:.2f}s)")


def encode_mp4(vr: VideoRenderer, audio_path: Path, out_mp4: Path, total_frames: int) -> None:
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-i", str(audio_path),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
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

    vr = VideoRenderer()
    if args.preview_only:
        print("Rendering 7 preview keyframes...")
        render_previews(vr)
        return

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    total_dur = vr.timeline["total_duration"]
    total_frames = int(math.ceil(total_dur * FPS))
    print(f"Rendering full video: {W}x{H} @ {FPS}fps, {total_dur:.2f}s ({total_frames} frames)")

    # Render main video once as silent H.264 stream, then fast-mux both audio masters!
    video_only = DIST_DIR / "_video_silent.mp4"
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(video_only),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None
    for f in range(total_frames):
        t = f / FPS
        frame = vr.render_at_time(t)
        proc.stdin.write(frame.tobytes())
        if f % 300 == 0 or f == total_frames - 1:
            print(f"  Encoding frame {f + 1}/{total_frames} ({(f + 1) / total_frames * 100:.1f}%)", flush=True)
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("Video encoding failed")

    # Fast-mux two deliverables (stream copy video -> instantaneous & lossless)
    main_mp4 = DIST_DIR / "asset-allocation-2026-vertical.mp4"
    bgm_mp4 = DIST_DIR / "asset-allocation-2026-bgm-only.mp4"
    for audio_file, out_mp4 in [
        (AUDIO_DIR / "master_voice_bgm.m4a", main_mp4),
        (AUDIO_DIR / "master_bgm_only.m4a", bgm_mp4),
    ]:
        subprocess.check_call([
            "ffmpeg", "-y", "-loglevel", "error",
            "-i", str(video_only),
            "-i", str(audio_file),
            "-c:v", "copy", "-c:a", "copy",
            "-shortest", "-movflags", "+faststart",
            str(out_mp4),
        ])
        size_mb = out_mp4.stat().st_size / (1024 * 1024)
        print(f"Muxed -> {out_mp4} ({size_mb:.2f} MB)")

    video_only.unlink(missing_ok=True)
    print("ALL VIDEO DELIVERABLES DONE.")


if __name__ == "__main__":
    main()
