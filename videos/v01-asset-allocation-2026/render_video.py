#!/usr/bin/env python3
"""
Render 1080x1920 30fps Style C V2 vertical video for「80号慢巴士」V01:
2026 Asset Allocation Real Backtest & 2-Year Rebalance Reveal.

V2 highlights:
  - 80px L/R safe margins (content inside x = 80..1000)
  - Minimal single-line header (no redundant chrome)
  - Data-first 0-4s opening hook with contrast KPIs + live dual-curve teaser
  - Drastically reduced mascot usage so data & conclusions take center stage
  - Larger typography across titles, charts, and subtitles

Usage:
    python3 render_video.py --preview-only    # Render preview keyframes into preview/
    python3 render_video.py                   # Render full 30fps dual MP4 outputs + poster.jpg
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def r1(val: float) -> float:
    return float(Decimal(str(val)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parent.parent

DATA_DIR = BASE_DIR / "data"
AUDIO_DIR = BASE_DIR / "audio"
PREVIEW_DIR = BASE_DIR / "preview"
DIST_DIR = BASE_DIR / "dist"
ASSETS_DIR = REPO_ROOT / "assets"

W, H = 1080, 1920
MARGIN_X = 80
INNER_W = W - MARGIN_X * 2  # 920px safe column
FPS = 30
TRANSITION_SEC = 0.32
SPLIT_FADE_SEC = 0.42

# ---- Style C V2 Palette ----
C_PAPER = (247, 243, 234)
C_GRID = (233, 226, 210)
C_CARD = (252, 249, 242)
C_CARD_ALT = (245, 240, 228)
C_BORDER = (206, 196, 178)

C_INK = (32, 39, 35)
C_MUTED = (84, 92, 87)
C_FAINT = (130, 136, 131)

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
C_HIGHLIGHT = (242, 221, 162) # marker pen highlight

FONT_REG_PATH = ASSETS_DIR / "fonts" / "LXGWWenKai-Regular.ttf"
FONT_BOLD_PATH = ASSETS_DIR / "fonts" / "LXGWWenKai-Bold.ttf"

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    key = ("B" if bold else "R", size)
    if key not in _FONT_CACHE:
        path = FONT_BOLD_PATH if bold else FONT_REG_PATH
        _FONT_CACHE[key] = ImageFont.truetype(str(path), size=size)
    return _FONT_CACHE[key]


def fit_font(
    draw: ImageDraw.ImageDraw,
    text: str,
    max_w: float,
    start_size: int,
    min_size: int = 18,
    bold: bool = True,
) -> ImageFont.FreeTypeFont:
    for sz in range(start_size, min_size - 1, -1):
        f = get_font(sz, bold=bold)
        if draw.textlength(text, font=f) <= max_w:
            return f
    return get_font(min_size, bold=bold)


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
    rng = np.random.default_rng(80)
    arr = np.array(img, dtype=np.int16)
    noise = rng.integers(-4, 5, size=(H, W, 1))
    arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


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
        d.rounded_rectangle((x0 + 4, y0 + 6, x1 + 4, y1 + 6), radius=radius, fill=(228, 222, 209))
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=outline_w)


def draw_tape(draw: ImageDraw.ImageDraw, cx: int, cy: int, w: int = 104, h: int = 20, fill=(224, 211, 182)) -> None:
    draw.rectangle((cx - w // 2, cy - h // 2, cx + w // 2, cy + h // 2), fill=fill, outline=(202, 188, 158), width=1)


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
    """V2 minimal single-line header strictly inside 80px safe margins."""
    d = ImageDraw.Draw(base)
    d.ellipse((MARGIN_X, 114, MARGIN_X + 32, 146), fill=C_GREEN)
    d.text((MARGIN_X + 16, 130), "80", font=get_font(16, bold=True), fill=C_CARD, anchor="mm")
    d.text((MARGIN_X + 44, 130), tag_text, font=get_font(26, bold=True), fill=C_MUTED, anchor="lm")
    d.text((W - MARGIN_X, 130), f"{scene_idx + 1:02d} / {total_scenes:02d}", font=get_font(24, bold=True), fill=C_FAINT, anchor="rm")
    d.line([(MARGIN_X, 164), (W - MARGIN_X, 164)], fill=(202, 193, 176), width=2)


def draw_scene_heading(base: Image.Image, title: str, highlight_word: str, subtitle: str) -> None:
    d = ImageDraw.Draw(base)
    f_title = fit_font(d, title, INNER_W, start_size=58, min_size=40, bold=True)
    if highlight_word and highlight_word in title:
        pre, _ = title.split(highlight_word, 1)
        hx0 = MARGIN_X + d.textlength(pre, font=f_title)
        hw = d.textlength(highlight_word, font=f_title)
        d.rounded_rectangle((hx0 - 4, 232, hx0 + hw + 6, 256), radius=7, fill=C_HIGHLIGHT)
    d.text((MARGIN_X, 190), title, font=f_title, fill=C_INK)
    if subtitle:
        f_sub = fit_font(d, subtitle, INNER_W, start_size=29, min_size=21, bold=False)
        d.text((MARGIN_X, 270), subtitle, font=f_sub, fill=C_MUTED)


def draw_subtitle_bar(base: Image.Image, text: str) -> None:
    if not text:
        return
    d = ImageDraw.Draw(base)
    f_sub = get_font(34, bold=True)
    max_w = 820
    lines = wrap_cn_text(d, text, f_sub, max_w)[:2]
    line_h = 50
    box_h = 34 + len(lines) * line_h
    cy = 1582
    y0 = cy - box_h // 2
    y1 = cy + box_h // 2
    x0, x1 = MARGIN_X, W - MARGIN_X

    draw_round_card(base, (x0, y0, x1, y1), radius=24, fill=C_CARD, outline=(182, 172, 152), outline_w=2, shadow=True)
    d = ImageDraw.Draw(base)
    ty = y0 + 18
    for ln in lines:
        d.text((W // 2, ty + line_h // 2), ln, font=f_sub, fill=C_INK, anchor="mm")
        ty += line_h


def draw_footer(base: Image.Image, progress: float) -> None:
    d = ImageDraw.Draw(base)
    d.text((W // 2, 1712), "仅作资产配置科普，不构成投资建议，回测不代表未来", font=get_font(22, bold=False), fill=C_FAINT, anchor="mm")
    bx0, bx1, by0, by1 = MARGIN_X + 8, W - MARGIN_X - 8, 1744, 1752
    d.rounded_rectangle((bx0, by0, bx1, by1), radius=4, fill=(224, 217, 203))
    pw = int((bx1 - bx0) * max(0.0, min(1.0, progress)))
    if pw > 6:
        d.rounded_rectangle((bx0, by0, bx0 + pw, by1), radius=4, fill=C_GREEN)


def solve_label_positions(targets: list[dict], y_min: float, y_max: float, min_gap: float) -> list[dict]:
    if not targets:
        return []
    items = sorted([dict(t) for t in targets], key=lambda x: x["target_y"])
    for it in items:
        it["label_y"] = max(y_min, min(y_max, it["target_y"]))
    for _ in range(20):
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
    """Render a 2x supersampled anti-aliased dynamic line chart cleanly inside 920px safe card."""
    x0, y0, x1, y1 = card_box
    draw_round_card(base, card_box, radius=22, fill=C_CARD, outline=C_BORDER, outline_w=2, shadow=True)
    cw, ch = x1 - x0, y1 - y0

    S = 2
    hi = Image.new("RGBA", (cw * S, ch * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)

    px0, px1 = 76 * S, (cw - 252) * S
    py0, py1 = 92 * S, (ch - 68) * S
    ymin, ymax = y_bounds

    def tx(idx: int) -> float:
        return px0 + (px1 - px0) * (idx / max(len(dates) - 1, 1))

    def ty(val: float) -> float:
        return py1 - (py1 - py0) * ((val - ymin) / (ymax - ymin))

    if chart_title:
        f_ct = fit_font(d, chart_title, (cw - 310) * S, 26 * S, 20 * S, bold=True)
        d.text((28 * S, 42 * S), chart_title, font=f_ct, fill=C_INK, anchor="lm")

    max_idx = max(1, int(round((len(dates) - 1) * max(0.01, min(1.0, draw_progress)))))
    cur_date = dates[max_idx]
    date_str = f"{dates[0][:7].replace('-', '.')} → {cur_date[:7].replace('-', '.')}"
    pill_w = 236 * S
    rx1, rx0 = (cw - 26) * S, (cw - 26) * S - pill_w
    d.rounded_rectangle((rx0, 22 * S, rx1, 62 * S), radius=20 * S, fill=C_GREEN_SOFT, outline=C_BORDER, width=2)
    d.text(((rx0 + rx1) // 2, 42 * S), date_str, font=get_font(21 * S, bold=True), fill=C_GREEN, anchor="mm")

    f_axis = get_font(22 * S, bold=False)
    for tick in y_ticks:
        yy = ty(tick)
        if tick == 100:
            draw_dashed_line(d, [(px0, yy), (px1, yy)], fill=(140, 148, 142, 180), width=3, dash=14, gap=10)
            d.text((px0 - 10 * S, yy), "100", font=get_font(23 * S, bold=True), fill=C_INK, anchor="rm")
        else:
            d.line([(px0, yy), (px1, yy)], fill=(224, 218, 206, 220), width=2)
            d.text((px0 - 10 * S, yy), f"{int(tick)}", font=f_axis, fill=C_FAINT, anchor="rm")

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
            d.text((xx, py1 + 32 * S), label_map[mm], font=f_axis, fill=C_MUTED, anchor="mm")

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
            if max_idx >= t_idx:
                ax_x = tx(p_idx) + 20 * S
                d.line([(tx(p_idx), peak_y), (tx(end_i), peak_y)], fill=(176, 78, 62, 160), width=2)
                d.line([(ax_x, peak_y + 4 * S), (ax_x, ty(g_vals[t_idx]) - 4 * S)], fill=C_RED + (220,), width=4)
                bx, by = (tx(p_idx) + tx(end_i)) * 0.5 - 10 * S, peak_y - 26 * S
                d.rounded_rectangle((bx - 108 * S, by - 20 * S, bx + 108 * S, by + 20 * S), radius=10 * S, fill=C_RED_SOFT, outline=C_RED, width=2)
                d.text((bx, by), f"黄金回撤 {highlight_gold_mdd['mdd_pct']:.1f}%", font=get_font(21 * S, bold=True), fill=C_RED, anchor="mm")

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
            pct = vals[max_idx] - 100.0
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

    if rebalance_events:
        for ev in rebalance_events:
            ei = ev["index"]
            if ei <= max_idx:
                ex, ey = tx(ei), ty(ev["nav100"])
                d.ellipse((ex - 11 * S, ey - 11 * S, ex + 11 * S, ey + 11 * S), fill=(252, 242, 218, 240), outline=C_GOLD + (255,), width=4)
                d.ellipse((ex - 5 * S, ey - 5 * S, ex + 5 * S, ey + 5 * S), fill=C_GOLD + (255,))

    resolved = solve_label_positions(label_targets, py0 + 22 * S, py1 - 18 * S, min_gap=48 * S)
    lx_start = px1 + 14 * S
    pill_w_r = 220 * S  # strictly stays inside cw - 18px safe edge
    for it in resolved:
        col = it["color"]
        ly = it["label_y"]
        d.line([(it["end_x"] + 6 * S, it["target_y"]), (px1 + 8 * S, ly), (lx_start, ly)], fill=col + (150,), width=2)
        bg = col if it["hero"] else blend_rgba(col, C_CARD, 0.12)
        txt_col = (255, 255, 255) if it["hero"] else C_INK
        pct_col = (255, 244, 214) if it["hero"] else col
        pill_h = 42 * S if it["hero"] else 38 * S
        d.rounded_rectangle((lx_start, ly - pill_h // 2, lx_start + pill_w_r, ly + pill_h // 2), radius=10 * S, fill=bg, outline=col, width=2 if it["hero"] else 1)
        f_lbl = fit_font(d, it["name"], 118 * S, 21 * S, 16 * S, bold=True)
        d.text((lx_start + 10 * S, ly), it["name"], font=f_lbl, fill=txt_col, anchor="lm")
        d.text((lx_start + pill_w_r - 9 * S, ly), it["pct_str"], font=get_font(21 * S, bold=True), fill=pct_col, anchor="rm")

    d.line([(px0, py0), (px0, py1), (px1, py1)], fill=(140, 148, 142, 210), width=3)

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

        sc1 = self.timeline["scenes"][0]
        self.s1_split = float(sc1["subtitles"][1]["start"] - sc1["start"])
        sc6 = self.timeline["scenes"][5]
        self.s6_split = float(sc6["subtitles"][1]["start"] - sc6["start"])

    def _scene_01_intro(self, img: Image.Image, sidx: int, n_sc: int, lt: float, m26: dict) -> None:
        """V2 Data-First 0-4s Opening Hook: big headline + contrast KPI cards + live dual-curve teaser."""
        d = ImageDraw.Draw(img)
        # Minimal single top line (zero bulky pill box)
        d.ellipse((MARGIN_X, 118, MARGIN_X + 30, 148), fill=C_GREEN)
        d.text((MARGIN_X + 15, 133), "80", font=get_font(15, bold=True), fill=C_CARD, anchor="mm")
        d.text((MARGIN_X + 42, 133), "2026 真实日线回测", font=get_font(28, bold=True), fill=C_GREEN, anchor="lm")
        d.text((W - MARGIN_X, 133), "01 / 07", font=get_font(24, bold=True), fill=C_FAINT, anchor="rm")
        d.line([(MARGIN_X, 166), (W - MARGIN_X, 166)], fill=(202, 193, 176), width=2)

        # Giant 2-line hero headline
        f_h = get_font(72, bold=True)
        d.text((MARGIN_X, 196), "2026 实测：", font=f_h, fill=C_INK)
        hl_txt = "怎么把波动降掉 75%？"
        f_h2 = fit_font(d, hl_txt, INNER_W, 72, 56, bold=True)
        hw = d.textlength(hl_txt, font=f_h2)
        d.rounded_rectangle((MARGIN_X - 4, 336, MARGIN_X + hw + 6, 368), radius=10, fill=C_HIGHLIGHT)
        d.text((MARGIN_X, 290), hl_txt, font=f_h2, fill=C_INK)

        # Side-by-side contrast KPI cards
        vol_drop = (1.0 - m26["balanced_q"]["annual_vol_pct"] / m26["gold"]["annual_vol_pct"]) * 100.0
        t_card = ease_out_cubic(min(1.0, lt / 0.45))
        y_off = int((1.0 - t_card) * 28)
        cw = 448
        y0, y1 = 424 + y_off, 738 + y_off

        # Left coral card: single hot asset
        lx0, lx1 = MARGIN_X, MARGIN_X + cw
        draw_round_card(img, (lx0, y0, lx1, y1), radius=24, fill=C_RED_SOFT, outline=C_RED, outline_w=3)
        d = ImageDraw.Draw(img)
        draw_tape(d, (lx0 + lx1) // 2, y0, w=104, h=20, fill=(238, 206, 198))
        d.text(((lx0 + lx1) // 2, y0 + 54), "单押热门资产", font=get_font(30, bold=True), fill=C_RED, anchor="mm")
        d.text(((lx0 + lx1) // 2, y0 + 136), f"{r1(m26['gold']['max_drawdown_pct']):.1f}%", font=get_font(72, bold=True), fill=C_RED, anchor="mm")
        d.text(((lx0 + lx1) // 2, y0 + 210), "国内黄金最大回撤", font=get_font(25, bold=True), fill=C_INK, anchor="mm")
        d.text(((lx0 + lx1) // 2, y0 + 258), f"恒生科技全年 {r1(m26['hstech']['return_pct']):+.1f}%", font=get_font(24, bold=False), fill=C_MUTED, anchor="mm")

        # Right deep-green hero card: balanced portfolio
        rx0, rx1 = W - MARGIN_X - cw, W - MARGIN_X
        draw_round_card(img, (rx0, y0, rx1, y1), radius=24, fill=C_GREEN_SOFT, outline=C_GREEN, outline_w=4)
        d = ImageDraw.Draw(img)
        draw_tape(d, (rx0 + rx1) // 2, y0, w=104, h=20, fill=(196, 220, 208))
        d.text(((rx0 + rx1) // 2, y0 + 54), "均衡配置组合", font=get_font(30, bold=True), fill=C_GREEN, anchor="mm")
        d.text(((rx0 + rx1) // 2, y0 + 136), f"{r1(m26['balanced_q']['max_drawdown_pct']):.1f}%", font=get_font(72, bold=True), fill=C_GREEN, anchor="mm")
        d.text(((rx0 + rx1) // 2, y0 + 210), "2026 最大回撤锁在", font=get_font(25, bold=True), fill=C_INK, anchor="mm")
        d.text(((rx0 + rx1) // 2, y0 + 258), f"年化波动直降 {vol_drop:.0f}%", font=get_font(25, bold=True), fill=C_GREEN, anchor="mm")

        # Live dual-curve teaser sparkline right inside the first 4 seconds
        navs = self.market["y2026"]["nav100"]
        dates = self.market["y2026"]["dates"]
        draw_p = ease_in_out(min(1.0, max(0.08, lt / max(self.s1_split * 0.72, 1.0))))
        render_line_chart_card(
            img,
            (MARGIN_X, 788, W - MARGIN_X, 1438),
            dates=dates,
            series_cfg=[
                {"label": "国内黄金", "vals": navs["gold"], "color": C_GOLD, "width": 5, "alpha": 0.9},
                {"label": "恒生科技", "vals": navs["hstech"], "color": C_PURPLE, "width": 3, "alpha": 0.55},
                {"label": "均衡组合", "vals": navs["balanced_q"], "color": C_GREEN, "width": 7, "hero": True},
            ],
            y_bounds=(58, 134),
            y_ticks=[60, 80, 100, 120],
            draw_progress=draw_p,
            date_label_mode="2026",
            chart_title="2026 过山车 vs 均衡稳步曲线（起点=100）",
        )

    def _scene_06_seasons(self, img: Image.Image, sidx: int, n_sc: int, lt: float, m2y: dict) -> None:
        """V2 Data Chapter Transition Card (replaces full-screen cartoon clip)."""
        draw_header(img, sidx, n_sc, "两年周期反转")
        d = ImageDraw.Draw(img)
        d.text((MARGIN_X, 240), "拉长到 2 年看：", font=get_font(68, bold=True), fill=C_INK)
        hl_txt = "配债会拖后腿吗？"
        f_h2 = get_font(68, bold=True)
        hw = d.textlength(hl_txt, font=f_h2)
        d.rounded_rectangle((MARGIN_X - 4, 384, MARGIN_X + hw + 6, 414), radius=10, fill=C_HIGHLIGHT)
        d.text((MARGIN_X, 338), hl_txt, font=f_h2, fill=C_INK)
        d.text((MARGIN_X, 444), "2025—2026 完整周期 · 8 次季度再平衡实测", font=get_font(30, bold=False), fill=C_MUTED)

        bq = m2y["balanced_q"]
        bb = m2y["balanced_bh"]
        bonus = r1(bq["return_pct"] - bb["return_pct"])
        dd_save = r1(abs(bb["max_drawdown_pct"]) - abs(bq["max_drawdown_pct"]))
        t_in = ease_out_cubic(min(1.0, lt / 0.55))
        yo = int((1.0 - t_in) * 32)

        cards = [
            ("沪深 300（2年）", f"{r1(m2y['csi300']['return_pct']):+.1f}%", f"回撤 {r1(m2y['csi300']['max_drawdown_pct']):.1f}%", C_CSI, C_CARD),
            ("上证国债（2年）", f"{r1(m2y['gov_bond']['return_pct']):+.1f}%", f"回撤 {r1(m2y['gov_bond']['max_drawdown_pct']):.1f}%", C_BOND, C_CARD),
            ("均衡 · 不调仓", f"{r1(bb['return_pct']):+.1f}%", f"回撤 {r1(bb['max_drawdown_pct']):.1f}%", C_MUTED, C_CARD_ALT),
            ("均衡 · 季调", f"{r1(bq['return_pct']):+.1f}%", f"回撤 {r1(bq['max_drawdown_pct']):.1f}%", C_GREEN, C_GREEN_SOFT),
        ]
        cw = 448
        gap = 24
        for idx, (lab, val, sub, col, bg) in enumerate(cards):
            row, col_i = divmod(idx, 2)
            x0 = MARGIN_X + col_i * (cw + gap)
            y0 = 560 + row * 290 + yo
            draw_round_card(img, (x0, y0, x0 + cw, y0 + 256), radius=24, fill=bg, outline=col if idx == 3 else C_BORDER, outline_w=4 if idx == 3 else 2)
            d = ImageDraw.Draw(img)
            d.text((x0 + cw // 2, y0 + 58), lab, font=get_font(29, bold=True), fill=C_INK, anchor="mm")
            d.text((x0 + cw // 2, y0 + 140), val, font=get_font(68, bold=True), fill=col, anchor="mm")
            d.text((x0 + cw // 2, y0 + 210), sub, font=get_font(26, bold=False), fill=C_MUTED, anchor="mm")

        draw_round_card(img, (MARGIN_X, 1188 + yo, W - MARGIN_X, 1384 + yo), radius=24, fill=C_GOLD_SOFT, outline=C_GOLD, outline_w=3)
        d = ImageDraw.Draw(img)
        d.text((W // 2, 1254 + yo), "季度再平衡的意外惊喜", font=get_font(30, bold=True), fill=(122, 82, 16), anchor="mm")
        d.text((W // 2, 1322 + yo), f"多留 +{bonus:.1f}% 收益，回撤再少 {dd_save:.1f} 个百分点", font=get_font(36, bold=True), fill=C_GREEN, anchor="mm")

    def _cache_key(self, scene_id: str, lt: float, dur: float) -> tuple | None:
        if scene_id == "scene_01":
            if lt < self.s1_split:
                return ("s1_a", round(lt * 10) / 10)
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
            if lt < self.s6_split:
                return ("s6_a", round(min(lt, 0.7), 2))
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
            if local_t < self.s1_split:
                self._scene_01_intro(img, scene_idx, n_sc, local_t, m26)
            else:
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
            if local_t < self.s6_split:
                self._scene_06_seasons(img, scene_idx, n_sc, local_t, m2y)
            else:
                self._scene_06(img, scene_idx, n_sc, max(0.0, local_t - self.s6_split), max(sc_dur - self.s6_split, 1.0), m2y)
        elif scene_id == "scene_07":
            self._scene_07(img, scene_idx, n_sc, local_t, prog)

        if ck is not None:
            if len(self._frame_cache) > 160:
                self._frame_cache.clear()
            self._frame_cache[ck] = img.copy()
        return img

    def render_scene_frame(self, scene_id: str, scene_idx: int, local_t: float, sc_dur: float) -> Image.Image:
        if scene_id == "scene_01" and self.s1_split <= local_t < self.s1_split + SPLIT_FADE_SEC:
            alpha = ease_in_out((local_t - self.s1_split) / SPLIT_FADE_SEC)
            part_a = self._render_base_cached(scene_id, scene_idx, self.s1_split - 0.01, sc_dur)
            part_b = self._render_base_cached(scene_id, scene_idx, local_t, sc_dur)
            return Image.blend(part_a, part_b, alpha)
        if scene_id == "scene_06" and self.s6_split <= local_t < self.s6_split + SPLIT_FADE_SEC:
            alpha = ease_in_out((local_t - self.s6_split) / SPLIT_FADE_SEC)
            part_a = self._render_base_cached(scene_id, scene_idx, self.s6_split - 0.01, sc_dur)
            part_b = self._render_base_cached(scene_id, scene_idx, local_t, sc_dur)
            return Image.blend(part_a, part_b, alpha)
        return self._render_base_cached(scene_id, scene_idx, local_t, sc_dur)

    def _scene_01(self, img: Image.Image, sidx: int, n_sc: int, lt: float, prog: float, m26: dict) -> None:
        draw_header(img, sidx, n_sc, "2026 三大震荡")
        draw_scene_heading(
            img,
            "只买单一资产，有多难熬？",
            "有多难熬",
            "沪深300 · 红利 · 恒生 · 国债 · 黄金 实测",
        )

        # 3 big shock KPI cards cleanly inside 80..1000
        cards = [
            ("国内黄金", "年内最大回撤", f"{r1(m26['gold']['max_drawdown_pct']):.1f}%", C_GOLD, C_GOLD_SOFT, 0.05),
            ("恒生科技", "全年累计涨跌", f"{r1(m26['hstech']['return_pct']):+.1f}%", C_PURPLE, (240, 236, 244), 0.35),
            ("沪深 300", "全年累计涨跌", f"{r1(m26['csi300']['return_pct']):+.1f}%", C_RED, C_RED_SOFT, 0.65),
        ]
        card_w = 292
        gap = 22
        for i, (name, sub, val, col, soft, delay) in enumerate(cards):
            t_in = ease_out_cubic((lt - delay) / 0.5)
            if t_in <= 0.01:
                continue
            x0 = MARGIN_X + i * (card_w + gap)
            y_off = int((1.0 - t_in) * 44)
            y0, y1 = 410 + y_off, 706 + y_off
            draw_round_card(img, (x0, y0, x0 + card_w, y1), radius=22, fill=C_CARD, outline=col, outline_w=3)
            d = ImageDraw.Draw(img)
            draw_tape(d, x0 + card_w // 2, y0, w=86, h=18, fill=soft)
            d.text((x0 + card_w // 2, y0 + 62), name, font=get_font(31, bold=True), fill=C_INK, anchor="mm")
            d.text((x0 + card_w // 2, y0 + 114), sub, font=get_font(23, bold=False), fill=C_MUTED, anchor="mm")
            d.text((x0 + card_w // 2, y0 + 206), val, font=fit_font(d, val, card_w - 24, 58, 44, bold=True), fill=col, anchor="mm")

        # Clean visual thesis roadmap card (replaces giant sloth Polaroid!)
        draw_round_card(img, (MARGIN_X, 780, W - MARGIN_X, 1344), radius=24, fill=C_CARD, outline=C_BORDER, outline_w=2)
        d = ImageDraw.Draw(img)
        draw_tape(d, MARGIN_X + 110, 780, w=110, h=22, fill=(224, 211, 182))
        d.text((MARGIN_X + 44, 846), "接下来 2 分钟，用真实日线验证 3 件事：", font=get_font(33, bold=True), fill=C_GREEN)
        d.line([(MARGIN_X + 44, 898), (W - MARGIN_X - 44, 898)], fill=C_GRID, width=2)

        roadmap = [
            ("1", "为什么「各买 25%」依然很颠簸？", "揭开恒生与 A 股高相关的伪分散真相", C_RED),
            ("2", "怎么配比，才能把波动压降 75%？", "5 成国债压舱 + 股债红利黄金各司其职", C_GREEN),
            ("3", "拉长到 2 年看，配债会不会少赚？", "8 次季度再平衡，顺手锁住高位利润", C_GOLD),
        ]
        ry = 950
        for num, head, desc, col in roadmap:
            d.ellipse((MARGIN_X + 44, ry + 8, MARGIN_X + 104, ry + 68), fill=blend_rgba(col, C_CARD, 0.14), outline=col, width=3)
            d.text((MARGIN_X + 74, ry + 38), num, font=get_font(30, bold=True), fill=col, anchor="mm")
            d.text((MARGIN_X + 128, ry + 10), head, font=fit_font(d, head, 690, 32, 24, bold=True), fill=C_INK)
            d.text((MARGIN_X + 128, ry + 58), desc, font=fit_font(d, desc, 690, 26, 20, bold=False), fill=C_MUTED)
            ry += 126

        d.text((W // 2, 1418), "数据区间：2024.12.31 — 2026.12.24（前复权日线）", font=get_font(24, bold=False), fill=C_MUTED, anchor="mm")

    def _scene_02(self, img: Image.Image, sidx: int, n_sc: int, lt: float, dur: float, m26: dict) -> None:
        draw_header(img, sidx, n_sc, "单资产走势")
        draw_scene_heading(
            img,
            "同一片市场，冰火两重天",
            "冰火两重天",
            "2025 年底统一设为 100，逐日回放 6 类资产",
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
            (MARGIN_X, 344, W - MARGIN_X, 1184),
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

        # Full-width clean takeaway card (no sloth crowding the left!)
        draw_round_card(img, (MARGIN_X, 1218, W - MARGIN_X, 1452), radius=22, fill=C_CARD, outline=C_BORDER, outline_w=2)
        d = ImageDraw.Draw(img)
        lines = [
            (f"● 黄金：冲高 +{r1(m26['gold']['high_ret_pct']):.1f}% 后深撤 {r1(m26['gold']['max_drawdown_pct']):.1f}%", C_GOLD, True),
            (f"● 国债：慢涨 +{r1(m26['gov_bond']['return_pct']):.1f}%，最大回撤仅 {r1(m26['gov_bond']['max_drawdown_pct']):.1f}%", C_BOND, True),
            (f"● 红利* {r1(m26['div_tr']['return_pct']):+.1f}% 稳住 ｜ 恒生科技 {r1(m26['hstech']['return_pct']):+.1f}%", C_MUTED, False),
        ]
        ly = 1266
        for txt, col, bold in lines:
            d.text((MARGIN_X + 34, ly), txt, font=fit_font(d, txt, INNER_W - 68, 30, 22, bold=bold), fill=col, anchor="lm")
            ly += 58
        d.text((MARGIN_X + 34, 1426), "*中证红利采用含息全收益代理口径", font=get_font(21, bold=False), fill=C_FAINT, anchor="lm")

    def _scene_03(self, img: Image.Image, sidx: int, n_sc: int, lt: float, dur: float, m26: dict) -> None:
        draw_header(img, sidx, n_sc, "伪分散拆解")
        draw_scene_heading(
            img,
            "各买 25%，为啥还是颠簸？",
            "还是颠簸",
            "钱分了 4 份，风险却扎堆在高波动资产",
        )
        navs = self.market["y2026"]["nav100"]
        dates = self.market["y2026"]["dates"]
        draw_p = ease_in_out(min(1.0, (lt - 0.25) / max(dur * 0.45, 1.0)))

        series = [
            {"label": "上证国债", "vals": navs["gov_bond"], "color": C_BOND, "width": 2, "alpha": 0.26, "show_label": False},
            {"label": "恒生指数", "vals": navs["hsi"], "color": C_BLUE, "width": 2, "alpha": 0.26, "show_label": False},
            {"label": "沪深300", "vals": navs["csi300"], "color": C_CSI, "width": 2, "alpha": 0.26, "show_label": False},
            {"label": "国内黄金", "vals": navs["gold"], "color": C_GOLD, "width": 3, "alpha": 0.36, "show_label": True},
            {"label": "等权25%×4", "vals": navs["equal_25"], "color": C_RED, "width": 6, "dashed": True, "hero": True},
        ]
        render_line_chart_card(
            img,
            (MARGIN_X, 344, W - MARGIN_X, 1028),
            dates=dates,
            series_cfg=series,
            y_bounds=(68, 134),
            y_ticks=[70, 85, 100, 115, 130],
            draw_progress=draw_p,
            date_label_mode="2026",
            chart_title="各买 25% 等权组合（红虚线）仍大起大落",
        )

        rc = self.summary["y2026"]["risk_contribution_pct"]["equal_25"]
        corr2y = self.summary["y2025_2026"]["correlations"]
        corr_hsi_csi = corr2y["csi300"]["hsi"]
        corr_bond_csi = corr2y["csi300"]["gov_bond"]

        draw_round_card(img, (MARGIN_X, 1060, W - MARGIN_X, 1456), radius=22, fill=C_CARD, outline=C_RED, outline_w=2)
        d = ImageDraw.Draw(img)
        d.text((MARGIN_X + 30, 1102), "实际「波动风险占比」", font=get_font(31, bold=True), fill=C_INK, anchor="lm")
        d.text((W - MARGIN_X - 30, 1102), f"回撤 {r1(m26['equal_25']['max_drawdown_pct']):.1f}%", font=get_font(28, bold=True), fill=C_RED, anchor="rm")

        bar_x0, bar_x1, bar_y0, bar_y1 = MARGIN_X + 30, W - MARGIN_X - 30, 1144, 1212
        total_w = bar_x1 - bar_x0
        bar_prog = ease_out_cubic((lt - 0.5) / 0.85)
        segs = [
            ("黄金", rc["gold"], C_GOLD),
            ("恒生", rc["hsi"], C_BLUE),
            ("沪深300", rc["csi300"], C_CSI),
            ("国债", rc["gov_bond"], C_BOND),
        ]
        cx = bar_x0
        for name, pct, col in segs:
            sw = int(round(total_w * (pct / 100.0) * bar_prog))
            if sw > 2:
                d.rectangle((cx, bar_y0, cx + sw, bar_y1), fill=col)
                if sw >= 96:
                    lbl = f"{name} {pct:.0f}%"
                    d.text((cx + sw // 2, (bar_y0 + bar_y1) // 2), lbl, font=fit_font(d, lbl, sw - 10, 23, 17, True), fill=(255, 255, 255), anchor="mm")
                cx += sw
        d.rectangle((bar_x0, bar_y0, bar_x1, bar_y1), outline=C_INK, width=2)

        rc_txt = f"黄金 {rc['gold']:.1f}% ｜ 港股 {rc['hsi']:.1f}% ｜ 300 {rc['csi300']:.1f}% ｜ 国债仅 {rc['gov_bond']:.1f}%"
        d.text((W // 2, 1246), rc_txt, font=fit_font(d, rc_txt, INNER_W - 60, 24, 18, True), fill=C_MUTED, anchor="mm")

        d.rounded_rectangle((MARGIN_X + 30, 1280, W - MARGIN_X - 30, 1336), radius=12, fill=C_CARD_ALT, outline=C_BORDER, width=1)
        corr_txt = f"近两年相关性：沪深300 vs 恒生 {corr_hsi_csi:.2f}（同跌）｜ vs 国债 {corr_bond_csi:.2f}"
        d.text((W // 2, 1308), corr_txt, font=fit_font(d, corr_txt, INNER_W - 84, 24, 18, True), fill=C_BLUE, anchor="mm")

        d.rounded_rectangle((MARGIN_X + 30, 1358, W - MARGIN_X - 30, 1430), radius=16, fill=C_RED_SOFT, outline=C_RED, width=2)
        tip_txt = "结论：港股难避 A 股波动，国债要留够压舱比例。"
        d.text((W // 2, 1394), tip_txt, font=fit_font(d, tip_txt, INNER_W - 84, 28, 21, True), fill=C_RED, anchor="mm")

    def _scene_04(self, img: Image.Image, sidx: int, n_sc: int, lt: float, dur: float, m26: dict) -> None:
        draw_header(img, sidx, n_sc, "均衡组合登场")
        draw_scene_heading(
            img,
            "均衡组合：稳稳穿过风暴",
            "稳稳穿过风暴",
            "按风险分工配比 + 每季度再平衡",
        )
        pills = [
            ("国债 50%", C_BOND),
            ("沪深300 15%", C_CSI),
            ("红利 15%", C_DIV),
            ("恒生 10%", C_BLUE),
            ("黄金 10%", C_GOLD),
        ]
        d = ImageDraw.Draw(img)
        f_pill = get_font(24, bold=True)
        # Auto-wrap neatly centered inside 80..1000
        total_pw = sum(int(d.textlength(lbl, font=f_pill)) + 30 for lbl, _ in pills) + 12 * (len(pills) - 1)
        px = max(MARGIN_X, (W - total_pw) // 2)
        py = 336
        for label, col in pills:
            pw = int(d.textlength(label, font=f_pill)) + 30
            if px + pw > W - MARGIN_X:
                px = MARGIN_X
                py += 50
            d.rounded_rectangle((px, py, px + pw, py + 44), radius=22, fill=blend_rgba(col, C_CARD, 0.14), outline=col, width=2)
            d.text((px + pw // 2, py + 22), label, font=f_pill, fill=col, anchor="mm")
            px += pw + 12

        chart_top = py + 62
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
            (MARGIN_X, chart_top, W - MARGIN_X, 1172),
            dates=dates,
            series_cfg=series,
            y_bounds=(56, 132),
            y_ticks=[60, 80, 100, 120],
            draw_progress=draw_p,
            date_label_mode="2026",
            chart_title="2026 绿粗线 = 均衡组合（季度再平衡）",
        )

        bal = m26["balanced_q"]
        draw_round_card(img, (MARGIN_X, 1204, 528, 1456), radius=22, fill=C_GREEN_SOFT, outline=C_GREEN, outline_w=3)
        draw_round_card(img, (552, 1204, W - MARGIN_X, 1456), radius=22, fill=C_CARD, outline=C_GREEN, outline_w=3)
        d = ImageDraw.Draw(img)
        d.text((304, 1256), "2026 收益", font=get_font(28, bold=True), fill=C_GREEN, anchor="mm")
        d.text((304, 1338), f"{r1(bal['return_pct']):+.1f}%", font=get_font(68, bold=True), fill=C_GREEN, anchor="mm")
        s1 = f"沪深300 {r1(m26['csi300']['return_pct']):+.1f}% / 黄金 {r1(m26['gold']['return_pct']):+.1f}%"
        d.text((304, 1412), s1, font=fit_font(d, s1, 412, 23, 18, False), fill=C_MUTED, anchor="mm")

        d.text((776, 1256), "2026 最大回撤", font=get_font(28, bold=True), fill=C_INK, anchor="mm")
        d.text((776, 1338), f"{r1(bal['max_drawdown_pct']):.1f}%", font=get_font(68, bold=True), fill=C_GREEN, anchor="mm")
        s2 = f"年化波动仅 {r1(bal['annual_vol_pct']):.1f}%"
        d.text((776, 1412), s2, font=get_font(24, bold=False), fill=C_MUTED, anchor="mm")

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
        d.text((x0 + 30, y0 + 44), title, font=get_font(31, bold=True), fill=C_INK, anchor="lm")
        bw = int(d.textlength(badge, font=get_font(22, bold=True))) + 30
        d.rounded_rectangle((x1 - 30 - bw, y0 + 24, x1 - 30, y0 + 64), radius=20, fill=blend_rgba(badge_col, C_CARD, 0.14), outline=badge_col, width=2)
        d.text((x1 - 30 - bw // 2, y0 + 44), badge, font=get_font(22, bold=True), fill=badge_col, anchor="mm")
        d.line([(x0 + 30, y0 + 82), (x1 - 30, y0 + 82)], fill=C_GRID, width=2)

        row_y = y0 + 114
        row_step = 76
        lbl_x = x0 + 220
        bar_x0 = x0 + 238
        bar_max_w = (x1 - 30) - bar_x0 - 120
        for name, val, col, hero in items:
            cy = row_y + 22
            d.text((lbl_x, cy), name, font=fit_font(d, name, 192, 27, 20, bold=hero), fill=C_GREEN if hero else C_INK, anchor="rm")
            d.rounded_rectangle((bar_x0, cy - 18, bar_x0 + bar_max_w, cy + 18), radius=10, fill=(238, 232, 220))
            frac = min(1.0, abs(val) / max_abs) * anim_p
            bw_cur = max(12, int(round(bar_max_w * frac)))
            d.rounded_rectangle((bar_x0, cy - 18, bar_x0 + bw_cur, cy + 18), radius=10, fill=col)
            if hero:
                d.rounded_rectangle((bar_x0 - 3, cy - 21, bar_x0 + bw_cur + 3, cy + 21), radius=12, outline=C_GREEN, width=3)
            disp_v = abs(val) * anim_p
            v_str = f"-{r1(disp_v):.1f}%" if is_negative else f"{r1(disp_v):.1f}%"
            d.text((bar_x0 + bw_cur + 14, cy), v_str, font=get_font(27, bold=True), fill=col, anchor="lm")
            row_y += row_step

    def _scene_05(self, img: Image.Image, sidx: int, n_sc: int, lt: float, dur: float, m26: dict) -> None:
        draw_header(img, sidx, n_sc, "波动与回撤对比")
        draw_scene_heading(
            img,
            "摊在桌上，差距一目了然",
            "一目了然",
            "2026 单资产 vs 组合：波动降超七成",
        )
        p1 = ease_out_cubic(min(1.0, (lt - 0.15) / 1.3))
        p2 = ease_out_cubic(min(1.0, (lt - 0.75) / 1.3))
        vol_drop = (1.0 - m26["balanced_q"]["annual_vol_pct"] / m26["gold"]["annual_vol_pct"]) * 100.0

        vol_items = [
            ("国内黄金", m26["gold"]["annual_vol_pct"], C_GOLD, False),
            ("恒生科技", m26["hstech"]["annual_vol_pct"], C_PURPLE, False),
            ("沪深 300", m26["csi300"]["annual_vol_pct"], C_CSI, False),
            ("等权 25%×4", m26["equal_25"]["annual_vol_pct"], C_RED, False),
            ("均衡(季调)", m26["balanced_q"]["annual_vol_pct"], C_GREEN, True),
        ]
        self._draw_hbar_card(
            img,
            (MARGIN_X, 356, W - MARGIN_X, 868),
            "年化波动率（越短越稳）",
            f"降 {vol_drop:.1f}%",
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
            ("均衡(季调)", m26["balanced_q"]["max_drawdown_pct"], C_GREEN, True),
        ]
        self._draw_hbar_card(
            img,
            (MARGIN_X, 902, W - MARGIN_X, 1414),
            "最大回撤（越短越抗跌）",
            "锁进个位数",
            C_RED,
            mdd_items,
            max_abs=48.0,
            anim_p=p2,
            is_negative=True,
        )

        d = ImageDraw.Draw(img)
        note_txt = f"注：国债波动 {r1(m26['gov_bond']['annual_vol_pct']):.1f}%、回撤 {r1(m26['gov_bond']['max_drawdown_pct']):.1f}%，低相关互补"
        d.text((W // 2, 1448), note_txt, font=fit_font(d, note_txt, INNER_W, 24, 19, False), fill=C_MUTED, anchor="mm")

    def _scene_06(self, img: Image.Image, sidx: int, n_sc: int, lt: float, dur: float, m2y: dict) -> None:
        draw_header(img, sidx, n_sc, "两年周期反转")
        draw_scene_heading(
            img,
            "拉长两年：配债没耽误赚钱",
            "没耽误赚钱",
            "2025—2026 + 8 次金色季度再平衡节点",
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
            (MARGIN_X, 344, W - MARGIN_X, 1180),
            dates=dates,
            series_cfg=series,
            y_bounds=(68, 210),
            y_ticks=[80, 100, 130, 160, 190],
            draw_progress=draw_p,
            date_label_mode="2Y",
            rebalance_events=rebal,
            chart_title="2025–2026（金点=季度再平衡）",
        )

        bq = m2y["balanced_q"]
        bb = m2y["balanced_bh"]
        bonus = bq["return_pct"] - bb["return_pct"]
        dd_save = abs(bb["max_drawdown_pct"]) - abs(bq["max_drawdown_pct"])

        draw_round_card(img, (MARGIN_X, 1212, W - MARGIN_X, 1456), radius=22, fill=C_GOLD_SOFT, outline=C_GOLD, outline_w=2)
        d = ImageDraw.Draw(img)
        d.text((W // 2, 1252), "季度再平衡：高位自动止盈，低位纪律补回", font=get_font(27, bold=True), fill=(122, 82, 16), anchor="mm")
        cols = [
            ("沪深300", f"{r1(m2y['csi300']['return_pct']):+.1f}%", C_CSI),
            ("上证国债", f"{r1(m2y['gov_bond']['return_pct']):+.1f}%", C_BOND),
            ("不调仓", f"{r1(bb['return_pct']):+.1f}%", C_MUTED),
            ("季调组合", f"{r1(bq['return_pct']):+.1f}%", C_GREEN),
        ]
        mc_w = 204
        for i, (lab, val, col) in enumerate(cols):
            cx0 = MARGIN_X + 24 + i * (mc_w + 18)
            draw_round_card(img, (cx0, 1288, cx0 + mc_w, 1392), radius=14, fill=C_CARD, outline=col if i == 3 else C_BORDER, outline_w=3 if i == 3 else 1, shadow=False)
            d = ImageDraw.Draw(img)
            d.text((cx0 + mc_w // 2, 1318), lab, font=get_font(23, bold=False), fill=C_MUTED, anchor="mm")
            d.text((cx0 + mc_w // 2, 1360), val, font=get_font(36, bold=True), fill=col, anchor="mm")
        sum_txt = f"多留 +{r1(bonus):.1f}% 收益，回撤再少 {r1(dd_save):.1f} 个百分点（锁在 {r1(bq['max_drawdown_pct']):.1f}%）"
        d.text((W // 2, 1426), sum_txt, font=fit_font(d, sum_txt, INNER_W - 48, 24, 19, True), fill=C_GREEN, anchor="mm")

    def _scene_07(self, img: Image.Image, sidx: int, n_sc: int, lt: float, prog: float) -> None:
        draw_header(img, sidx, n_sc, "3 句话总结")
        draw_scene_heading(
            img,
            "资产配置，记住这 3 句话",
            "这 3 句话",
            "不赌明年谁第一，稳稳睡得着",
        )

        items = [
            ("1", "纯债压舱稳心态", "给低波动纯债留足核心比例，回调拿得住。", C_BOND),
            ("2", "认清相关做真分散", "恒生与 A 股相关性 0.60，需债与黄金互补。", C_BLUE),
            ("3", "定期再平衡管住手", "涨多止盈、跌深补回，用规则对抗追涨杀跌。", C_GREEN),
        ]
        y = 356
        for idx, (num, title, desc, col) in enumerate(items):
            ti = ease_out_cubic((lt - idx * 0.25) / 0.5)
            yo = int((1.0 - ti) * 30)
            draw_round_card(img, (MARGIN_X, y + yo, W - MARGIN_X, y + 162 + yo), radius=20, fill=C_CARD, outline=C_BORDER, outline_w=2)
            d = ImageDraw.Draw(img)
            d.ellipse((MARGIN_X + 32, y + 48 + yo, MARGIN_X + 98, y + 114 + yo), fill=blend_rgba(col, C_CARD, 0.14), outline=col, width=3)
            d.text((MARGIN_X + 65, y + 81 + yo), num, font=get_font(36, bold=True), fill=col, anchor="mm")
            d.text((MARGIN_X + 124, y + 40 + yo), title, font=get_font(34, bold=True), fill=col)
            d.text((MARGIN_X + 124, y + 98 + yo), desc, font=fit_font(d, desc, INNER_W - 156, 27, 21, False), fill=C_MUTED)
            y += 188

        # Clean full-width poll ticket (NO giant waving sloth!)
        tx0, ty0, tx1, ty1 = MARGIN_X, 956, W - MARGIN_X, 1418
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((tx0, ty0, tx1, ty1), radius=26, fill=(251, 247, 236), outline=C_GREEN, width=3)
        for nx in (tx0, tx1):
            d.ellipse((nx - 18, (ty0 + ty1) // 2 - 18, nx + 18, (ty0 + ty1) // 2 + 18), fill=C_PAPER, outline=C_GREEN, width=3)

        # Tiny subtle 80 brand seal
        d.ellipse((tx0 + 46, ty0 + 42, tx0 + 92, ty0 + 88), fill=C_GREEN)
        d.text((tx0 + 69, ty0 + 65), "80", font=get_font(22, bold=True), fill=C_CARD, anchor="mm")
        d.text((tx0 + 108, ty0 + 65), "互动投票", font=get_font(26, bold=True), fill=C_GOLD, anchor="lm")
        d.line([(tx0 + 46, ty0 + 104), (tx1 - 46, ty0 + 104)], fill=C_GRID, width=2)

        d.text((W // 2, ty0 + 162), "给你 10 万做 2027 配置", font=get_font(44, bold=True), fill=C_INK, anchor="mm")
        d.text((W // 2, ty0 + 226), "你会把几成放进债券里？", font=get_font(44, bold=True), fill=C_GREEN, anchor="mm")

        opts = [
            ("① 5 成稳健派", C_GREEN),
            ("② 3 成均衡派", C_BLUE),
            ("③ 全仓进攻派", C_RED),
        ]
        f_opt = get_font(27, bold=True)
        opt_ws = [int(d.textlength(lbl, font=f_opt)) + 36 for lbl, _ in opts]
        total_ow = sum(opt_ws) + 20 * (len(opts) - 1)
        ox = (W - total_ow) // 2
        for (label, col), ow in zip(opts, opt_ws):
            d.rounded_rectangle((ox, ty0 + 286, ox + ow, ty0 + 348), radius=14, fill=blend_rgba(col, C_CARD, 0.14), outline=col, width=2)
            d.text((ox + ow // 2, ty0 + 317), label, font=f_opt, fill=col, anchor="mm")
            ox += ow + 20

        d.text((W // 2, ty0 + 404), "评论区敲数字聊聊你的想法 →", font=get_font(27, bold=True), fill=C_MUTED, anchor="mm")

    def get_active_subtitle(self, t: float) -> str:
        for sc in self.timeline["scenes"]:
            for sub in sc["subtitles"]:
                if sub["start"] - 0.05 <= t <= sub["end"] + 0.12:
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
        frame = self.render_scene_frame(sc["id"], sidx, t - sc["start"], sc["duration"])

        if sidx > 0 and (t - sc["start"]) < TRANSITION_SEC:
            prev_sc = scenes[sidx - 1]
            alpha = ease_in_out((t - sc["start"]) / TRANSITION_SEC)
            prev_frame = self.render_scene_frame(prev_sc["id"], sidx - 1, prev_sc["duration"], prev_sc["duration"])
            frame = Image.blend(prev_frame, frame, alpha)

        draw_subtitle_bar(frame, self.get_active_subtitle(t))
        draw_footer(frame, t / max(total_dur, 0.01))
        return frame


def render_previews(vr: VideoRenderer) -> None:
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    scenes = vr.timeline["scenes"]

    extra_shots = [
        ("scene_01_intro", 3.2),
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


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview-only", action="store_true")
    args = parser.parse_args()

    vr = VideoRenderer()
    if args.preview_only:
        print("Rendering V2 preview keyframes...")
        render_previews(vr)
        return

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    # Save synced poster directly from the new Data-First opening hook (t=3.2s)
    poster_path = DIST_DIR / "poster.jpg"
    vr.render_at_time(3.2).save(poster_path, format="JPEG", quality=92)
    print(f"Saved poster -> {poster_path}")

    total_dur = vr.timeline["total_duration"]
    total_frames = int(math.ceil(total_dur * FPS))
    print(f"Rendering full V2 video: {W}x{H} @ {FPS}fps, {total_dur:.2f}s ({total_frames} frames)")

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
    print("ALL V01 V2 VIDEO DELIVERABLES DONE.")


if __name__ == "__main__":
    main()
