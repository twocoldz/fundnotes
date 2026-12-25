#!/usr/bin/env python3
"""
Pure-Pillow Style C notebook card renderer (1080x1440, 3:4) for fundnotes backtests.
Zero numpy / matplotlib / playwright dependencies.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "assets"
FONT_REG_PATH = ASSETS_DIR / "fonts" / "LXGWWenKai-Regular.ttf"
FONT_BOLD_PATH = ASSETS_DIR / "fonts" / "LXGWWenKai-Bold.ttf"

W, H = 1080, 1440

# ---- Style C Palette (docs/style-guide.md) ----
C_PAPER = (244, 239, 228)      # #F4EFE4
C_GRID = (227, 219, 202)
C_CARD = (252, 249, 242)       # #FCF9F2
C_CARD_ALT = (245, 240, 228)
C_BORDER = (206, 196, 178)
C_SHADOW = (82, 70, 52, 26)

C_INK = (38, 43, 40)           # #262B28
C_MUTED = (89, 85, 76)         # #59554C
C_FAINT = (140, 133, 120)      # #8C8578

C_GREEN = (44, 85, 69)         # #2C5545
C_GREEN_SOFT = (231, 240, 235)
C_SAGE = (92, 126, 109)        # #5C7E6D
C_BLUE = (74, 101, 122)        # #4A657A
C_AMBER = (169, 122, 50)       # #A97A32
C_GOLD_SOFT = (251, 241, 216)
C_RED = (176, 78, 62)          # #B04E3E
C_RED_SOFT = (249, 233, 229)
C_BH = (136, 148, 142)

# Keep aligned with scripts/render_post.py (XHS compliance gate)
XHS_FORBIDDEN_TERMS = [
    "微信", "扫码", "二维码", "太阳码", "加微", "wx", "vx",
    "http://", "https://", "eightypoints.ai.studio", "小程序",
    "八十分记账", "fundtrack", "全平台同名", "全平台搜", "搜同名",
    "小工具", "网页版", "主页入口", "直达入口", "关注不迷路",
]

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def r1(val: float) -> float:
    return float(Decimal(str(val)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def hex_to_rgb(hex_color: str, fallback: tuple[int, int, int] = C_BLUE) -> tuple[int, int, int]:
    s = str(hex_color or "").strip().lstrip("#")
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return fallback


def blend_rgb(rgb: tuple[int, int, int], bg: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    return (
        int(round(rgb[0] * alpha + bg[0] * (1.0 - alpha))),
        int(round(rgb[1] * alpha + bg[1] * (1.0 - alpha))),
        int(round(rgb[2] * alpha + bg[2] * (1.0 - alpha))),
    )


def get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    key = ("B" if bold else "R", size)
    if key not in _FONT_CACHE:
        path = FONT_BOLD_PATH if bold else FONT_REG_PATH
        if not path.exists():
            path = FONT_REG_PATH
        _FONT_CACHE[key] = ImageFont.truetype(str(path), size=size)
    return _FONT_CACHE[key]


def fit_font(draw: ImageDraw.ImageDraw, text: str, max_w: float, start_size: int, min_size: int = 16, bold: bool = True) -> ImageFont.FreeTypeFont:
    sz = start_size
    while sz >= min_size:
        f = get_font(sz, bold=bold)
        if draw.textlength(text, font=f) <= max_w:
            return f
        sz -= 2
    return get_font(min_size, bold=bold)


def make_paper_bg() -> Image.Image:
    """Create 1080x1440 Hobonichi-style warm graph paper with subtle spine crease (zero numpy)."""
    img = Image.new("RGBA", (W, H), C_PAPER + (255,))
    draw = ImageDraw.Draw(img)
    step = 30
    for x in range(18, W, step):
        draw.line([(x, 0), (x, H)], fill=C_GRID + (145,), width=1)
    for y in range(18, H, step):
        draw.line([(0, y), (W, y)], fill=C_GRID + (145,), width=1)
    # Subtle left book-spine wash
    spine = Image.new("RGBA", (36, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(spine)
    for x in range(36):
        alpha = int(round(16 * (1.0 - x / 36.0) ** 1.8))
        sd.line([(x, 0), (x, H)], fill=(84, 68, 48, alpha), width=1)
    img.alpha_composite(spine, (0, 0))
    return img.convert("RGB")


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
    if shadow:
        layer = Image.new("RGBA", (x1 - x0 + 24, y1 - y0 + 24), (0, 0, 0, 0))
        sd = ImageDraw.Draw(layer)
        sd.rounded_rectangle((12, 16, x1 - x0 + 12, y1 - y0 + 16), radius=radius, fill=C_SHADOW)
        base.paste(layer, (x0 - 12, y0 - 12), layer)
    d = ImageDraw.Draw(base)
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=outline_w)


def draw_tape(base: Image.Image, cx: int, cy: int, w: int = 104, h: int = 22, angle: float = -3.0) -> None:
    tape = Image.new("RGBA", (w + 16, h + 16), (0, 0, 0, 0))
    td = ImageDraw.Draw(tape)
    td.rectangle((8, 8, w + 8, h + 8), fill=(224, 211, 182, 185), outline=(196, 182, 152, 160), width=1)
    rot = tape.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    base.paste(rot, (cx - rot.width // 2, cy - rot.height // 2), rot)


def load_mascot(filename: str, max_w: int, max_h: int) -> Image.Image | None:
    p = ASSETS_DIR / "mascot" / filename
    if not p.exists():
        return None
    im = Image.open(p).convert("RGBA")
    im.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
    return im


def draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    fill: tuple[int, int, int, int] | tuple[int, int, int],
    width: int,
    dash: int = 16,
    gap: int = 11,
) -> None:
    if len(pts) < 2:
        return
    draw_on = True
    rem = float(dash)
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len < 1e-6:
            continue
        pos = 0.0
        while pos < seg_len:
            step = min(rem, seg_len - pos)
            t0 = pos / seg_len
            t1 = (pos + step) / seg_len
            if draw_on:
                draw.line(
                    [(x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0), (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1)],
                    fill=fill,
                    width=width,
                )
            pos += step
            rem -= step
            if rem <= 1e-6:
                draw_on = not draw_on
                rem = float(dash if draw_on else gap)


def solve_label_positions(targets: list[dict[str, Any]], y_min: float, y_max: float, min_gap: float) -> list[dict[str, Any]]:
    if not targets:
        return []
    items = sorted(targets, key=lambda x: x["target_y"])
    n = len(items)
    for it in items:
        it["label_y"] = max(y_min, min(y_max, it["target_y"]))
    for _ in range(28):
        for i in range(1, n):
            overlap = (items[i - 1]["label_y"] + min_gap) - items[i]["label_y"]
            if overlap > 0:
                items[i - 1]["label_y"] -= overlap * 0.5
                items[i]["label_y"] += overlap * 0.5
        if items[0]["label_y"] < y_min:
            shift = y_min - items[0]["label_y"]
            for it in items:
                it["label_y"] += shift
        if items[-1]["label_y"] > y_max:
            shift = items[-1]["label_y"] - y_max
            for it in items:
                it["label_y"] -= shift
    for it in items:
        it["label_y"] = max(y_min, min(y_max, it["label_y"]))
    return items


def draw_header_footer(
    base: Image.Image,
    page_num: int,
    total_pages: int,
    series_tag: str,
    title: str,
    subtitle: str,
    disclaimer: str,
    source_note: str,
    recorded_texts: list[str],
) -> None:
    d = ImageDraw.Draw(base)
    brand_txt = "80号慢巴士"
    d.text((54, 56), brand_txt, font=get_font(25, bold=True), fill=C_GREEN, anchor="lm")
    bw = d.textlength(brand_txt, font=get_font(25, bold=True))
    d.text((54 + bw + 14, 56), f"/  {series_tag}", font=get_font(21, bold=False), fill=C_MUTED, anchor="lm")
    folio = f"P.0{page_num} / 0{total_pages}"
    d.text((W - 54, 56), folio, font=get_font(21, bold=False), fill=C_MUTED, anchor="rm")
    d.line([(54, 84), (W - 54, 84)], fill=C_GREEN, width=2)
    d.line([(54, 90), (W - 54, 90)], fill=C_BORDER, width=1)

    tf = fit_font(d, title, W - 108, start_size=40, min_size=28, bold=True)
    tw = d.textlength(title, font=tf)
    # Watercolor underline highlight under right half or whole short title
    hl_w = min(tw + 12, W - 108)
    d.rounded_rectangle((52, 148, 52 + hl_w, 166), radius=7, fill=blend_rgb(C_AMBER, C_PAPER, 0.24))
    d.text((54, 138), title, font=tf, fill=C_INK, anchor="lm")

    sf = fit_font(d, subtitle, W - 108, start_size=22, min_size=17, bold=False)
    d.text((54, 198), subtitle, font=sf, fill=C_MUTED, anchor="lm")

    # Footer
    d.line([(54, 1372), (W - 54, 1372)], fill=C_BORDER, width=1)
    foot_line = disclaimer if not source_note else f"{disclaimer}  ｜  {source_note}"
    ff = fit_font(d, foot_line, W - 108, start_size=17, min_size=14, bold=False)
    d.text((W // 2, 1400), foot_line, font=ff, fill=C_FAINT, anchor="mm")

    recorded_texts.extend([brand_txt, series_tag, folio, title, subtitle, foot_line])


def _choose_nice_ticks(ymin: float, ymax: float, target_n: int = 5) -> list[float]:
    span = max(ymax - ymin, 1.0)
    raw_step = span / max(target_n - 1, 1)
    mag = 10 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    if norm <= 1.2:
        step = 1 * mag
    elif norm <= 2.2:
        step = 2 * mag
    elif norm <= 3.5:
        step = 2.5 * mag if mag >= 2 else 5
    elif norm <= 7.0:
        step = 5 * mag
    else:
        step = 10 * mag
    step = max(step, 1.0)
    start = math.ceil(ymin / step) * step
    ticks: list[float] = []
    t = start
    while t <= ymax + 1e-6:
        ticks.append(round(t, 2))
        t += step
    if ymin <= 100.0 <= ymax and all(abs(x - 100.0) > step * 0.25 for x in ticks):
        ticks.append(100.0)
        ticks.sort()
    return ticks


def render_line_chart_card(
    base: Image.Image,
    card_box: tuple[int, int, int, int],
    dates: list[str],
    series_cfg: list[dict[str, Any]],
    chart_title: str,
    rebalance_events: list[dict[str, Any]] | None = None,
    highlight_mdd: dict[str, Any] | None = None,
    recorded_texts: list[str] | None = None,
) -> None:
    x0, y0, x1, y1 = card_box
    draw_round_card(base, card_box, radius=20, fill=C_CARD, outline=C_BORDER, outline_w=2, shadow=True)
    cw, ch = x1 - x0, y1 - y0
    S = 2
    hi = Image.new("RGBA", (cw * S, ch * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)

    px0, px1 = 76 * S, (cw - 246) * S
    py0, py1 = 88 * S, (ch - 62) * S

    all_vals = [v for s in series_cfg for v in s["vals"]]
    lo, hi_v = min(all_vals), max(all_vals)
    pad = max((hi_v - lo) * 0.11, 2.5)
    ymin, ymax = lo - pad, hi_v + pad
    y_ticks = _choose_nice_ticks(ymin, ymax, target_n=5)

    def tx(idx: int) -> float:
        return px0 + (px1 - px0) * (idx / max(len(dates) - 1, 1))

    def ty(val: float) -> float:
        return py1 - (py1 - py0) * ((val - ymin) / (ymax - ymin))

    # Top title & range pill
    d.text((30 * S, 40 * S), chart_title, font=fit_font(d, chart_title, (cw - 320) * S, 23 * S, 17 * S, True), fill=C_INK, anchor="lm")
    date_pill = f"{dates[0][:7].replace('-', '.')} → {dates[-1][:7].replace('-', '.')}"
    pw = 226 * S
    d.rounded_rectangle(((cw - 28) * S - pw, 22 * S, (cw - 28) * S, 58 * S), radius=18 * S, fill=C_GREEN_SOFT, outline=C_BORDER, width=2)
    d.text(((cw - 28) * S - pw // 2, 40 * S), date_pill, font=get_font(19 * S, bold=True), fill=C_GREEN, anchor="mm")
    if recorded_texts is not None:
        recorded_texts.extend([chart_title, date_pill])

    # Y ticks
    f_ax = get_font(18 * S, bold=False)
    for tick in y_ticks:
        yy = ty(tick)
        if abs(tick - 100.0) < 0.01:
            draw_dashed_line(d, [(px0, yy), (px1, yy)], fill=(130, 140, 134, 180), width=3, dash=14, gap=10)
            d.text((px0 - 10 * S, yy), "100", font=get_font(19 * S, bold=True), fill=C_INK, anchor="rm")
        else:
            d.line([(px0, yy), (px1, yy)], fill=(224, 218, 206, 220), width=2)
            lbl = f"{int(round(tick))}" if abs(tick - round(tick)) < 0.05 else f"{tick:.1f}"
            d.text((px0 - 10 * S, yy), lbl, font=f_ax, fill=C_FAINT, anchor="rm")

    # X ticks (5 evenly spaced)
    tick_idxs = sorted({int(round(i * (len(dates) - 1) / 4)) for i in range(5)})
    multi_year = dates[0][:4] != dates[-1][:4]
    for xi in tick_idxs:
        xx = tx(xi)
        d.line([(xx, py1), (xx, py1 + 7 * S)], fill=C_BORDER, width=2)
        dt_lbl = dates[xi][2:7].replace("-", ".") if multi_year else f"{int(dates[xi][5:7])}月"
        d.text((xx, py1 + 28 * S), dt_lbl, font=f_ax, fill=C_MUTED, anchor="mm")

    # Optional hero MDD shading
    if highlight_mdd and highlight_mdd.get("mdd_pct", 0) < -1.0:
        vals = highlight_mdd["vals"]
        p_dt = highlight_mdd["peak_date"]
        t_dt = highlight_mdd["trough_date"]
        p_idx = next((i for i, dt in enumerate(dates) if dt >= p_dt), 0)
        t_idx = next((i for i, dt in enumerate(dates) if dt >= t_dt), len(dates) - 1)
        if t_idx > p_idx + 1:
            peak_y = ty(vals[p_idx])
            poly = [(tx(p_idx), peak_y)] + [(tx(i), ty(vals[i])) for i in range(p_idx, t_idx + 1)] + [(tx(t_idx), peak_y)]
            d.polygon(poly, fill=C_GREEN + (26,))
            d.line([(tx(p_idx), peak_y), (tx(t_idx), peak_y)], fill=C_GREEN + (140,), width=2)

    # Lines
    label_targets: list[dict[str, Any]] = []
    for cfg in series_cfg:
        vals = cfg["vals"]
        col = cfg["color"]
        alpha = int(round(cfg.get("alpha", 1.0) * 255))
        width = int(round(cfg.get("width", 3.5) * S))
        pts = [(tx(i), ty(vals[i])) for i in range(len(vals))]
        if cfg.get("dashed", False):
            draw_dashed_line(d, pts, fill=col + (alpha,), width=width, dash=14, gap=10)
        else:
            d.line(pts, fill=col + (alpha,), width=width, joint="curve")

        if cfg.get("show_label", True):
            ex, ey = pts[-1]
            pct = vals[-1] - 100.0
            r_dot = (7 if cfg.get("hero") else 5) * S
            d.ellipse((ex - r_dot, ey - r_dot, ex + r_dot, ey + r_dot), fill=col + (255,), outline=C_CARD + (255,), width=3)
            label_targets.append({
                "name": cfg["label"],
                "pct_str": f"{r1(round(pct, 2)):+.1f}%",
                "color": col,
                "target_y": ey,
                "end_x": ex,
                "hero": bool(cfg.get("hero")),
            })
            if recorded_texts is not None:
                recorded_texts.append(cfg["label"])

    # Golden rebalance dots
    if rebalance_events:
        for ev in rebalance_events:
            ei = ev["index"]
            if 0 <= ei < len(dates):
                ex, ey = tx(ei), ty(ev["nav100"])
                d.ellipse((ex - 9 * S, ey - 9 * S, ex + 9 * S, ey + 9 * S), fill=C_GOLD_SOFT + (240,), outline=C_AMBER + (255,), width=4)
                d.ellipse((ex - 4 * S, ey - 4 * S, ex + 4 * S, ey + 4 * S), fill=C_AMBER + (255,))

    # Right floating labels (collision resolved)
    resolved = solve_label_positions(label_targets, py0 + 18 * S, py1 - 14 * S, min_gap=40 * S)
    lx0 = px1 + 16 * S
    pill_w_r = 212 * S
    for it in resolved:
        col = it["color"]
        ly = it["label_y"]
        d.line([(it["end_x"] + 5 * S, it["target_y"]), (px1 + 10 * S, ly), (lx0, ly)], fill=col + (150,), width=2)
        bg = col if it["hero"] else blend_rgb(col, C_CARD, 0.13)
        txt_col = (255, 255, 255) if it["hero"] else C_INK
        pct_col = (255, 244, 214) if it["hero"] else col
        ph = (36 if it["hero"] else 32) * S
        d.rounded_rectangle((lx0, ly - ph // 2, lx0 + pill_w_r, ly + ph // 2), radius=9 * S, fill=bg, outline=col, width=2 if it["hero"] else 1)
        f_lbl = fit_font(d, it["name"], 114 * S, 17 * S, 13 * S, bold=True)
        d.text((lx0 + 9 * S, ly), it["name"], font=f_lbl, fill=txt_col, anchor="lm")
        d.text((lx0 + pill_w_r - 9 * S, ly), it["pct_str"], font=get_font(17 * S, bold=True), fill=pct_col, anchor="rm")

    # Axis lines
    d.line([(px0, py0), (px0, py1), (px1, py1)], fill=(135, 140, 134, 220), width=3)

    smooth = hi.resize((cw, ch), Image.Resampling.LANCZOS)
    patch = base.crop((x0, y0, x1, y1)).convert("RGBA")
    patch.alpha_composite(smooth)
    base.paste(patch.convert("RGB"), (x0, y0))


def _render_card_01(result: dict[str, Any], platform: str, disclaimer: str, source_note: str) -> tuple[Image.Image, list[str]]:
    texts: list[str] = []
    img = make_paper_bg()
    cfg = result["config"]
    prim = result["primary"]
    ps = result["primary_series"]
    labels = result["asset_short_labels"]
    colors = {k: hex_to_rgb(v) for k, v in result["asset_colors"].items()}
    hm = prim["metrics"]["hero"]

    title = cfg.get("title") or "资产配置实测回测"
    subtitle = cfg.get("subtitle") or f"{prim['start_date']} 至 {prim['end_date']} · 起点统一设为 100"
    draw_header_footer(img, 1, 4, "回测实录 · 曲线总览", title, subtitle, disclaimer, source_note, texts)

    # Weight pills row (wrapping up to 2 tidy rows)
    d = ImageDraw.Draw(img)
    px, py = 54, 240
    pill_f = get_font(19, bold=True)
    for k, pct in prim["hero_weights_pct"].items():
        txt = f"{labels.get(k, k)} {pct:.0f}%"
        pw = int(d.textlength(txt, font=pill_f)) + 26
        if px + pw > W - 54:
            px = 54
            py += 42
        col = colors.get(k, C_BLUE)
        d.rounded_rectangle((px, py, px + pw, py + 34), radius=17, fill=blend_rgb(col, C_CARD, 0.14), outline=col, width=2)
        d.text((px + pw // 2, py + 17), txt, font=pill_f, fill=col, anchor="mm")
        texts.append(txt)
        px += pw + 10

    chart_top = py + 52
    chart_bottom = 1020

    # Pick series: up to 4 constituents/compare + benchmark + hero
    compare_pool = list(cfg.get("compare_assets") or list(prim["hero_weights_pct"].keys()))
    shown_assets = [k for k in compare_pool if k in ps["nav100"]][:4]
    series_cfg: list[dict[str, Any]] = []
    for k in shown_assets:
        series_cfg.append({
            "label": labels.get(k, k),
            "vals": ps["nav100"][k],
            "color": colors.get(k, C_BLUE),
            "width": 2.4,
            "alpha": 0.45,
            "show_label": True,
        })
    if "benchmark" in ps["nav100"]:
        series_cfg.append({
            "label": labels.get("benchmark", "基准对照"),
            "vals": ps["nav100"]["benchmark"],
            "color": C_RED,
            "width": 3.5,
            "dashed": True,
            "alpha": 0.88,
            "show_label": True,
        })
    series_cfg.append({
        "label": result["hero_label"],
        "vals": ps["nav100"]["hero"],
        "color": C_GREEN,
        "width": 6.0,
        "hero": True,
        "show_label": True,
    })

    rebal_note = f" · 金点={len(prim['rebalance_events'])}次再平衡" if prim["rebalance_events"] else ""
    render_line_chart_card(
        img,
        (52, chart_top, W - 52, chart_bottom),
        dates=ps["dates"],
        series_cfg=series_cfg,
        chart_title=f"归一化净值走势（起点=100{rebal_note}）",
        rebalance_events=prim["rebalance_events"],
        highlight_mdd={"vals": ps["nav100"]["hero"], "peak_date": hm["mdd_peak_date"], "trough_date": hm["mdd_trough_date"], "mdd_pct": hm["max_drawdown_pct"]},
        recorded_texts=texts,
    )
    draw_tape(img, 148, chart_top + 2, w=96, h=20, angle=-4.0)

    # Bottom twin KPI cards
    kpi_y0, kpi_y1 = 1044, 1244
    draw_round_card(img, (52, kpi_y0, 526, kpi_y1), radius=20, fill=C_GREEN_SOFT, outline=C_GREEN, outline_w=3)
    draw_round_card(img, (554, kpi_y0, W - 52, kpi_y1), radius=20, fill=C_CARD, outline=C_GREEN, outline_w=3)
    d = ImageDraw.Draw(img)

    if cfg.get("dca_monthly", 0) > 0 and hm.get("xirr_pct") is not None:
        k1_t = f"{result['hero_label']} · 定投 XIRR"
        k1_v = f"{r1(hm['xirr_pct']):+.1f}%"
        k1_sub = f"总盈利 {hm['profit_pct']:+.1f}% ｜ 单位净值 {hm['return_pct']:+.1f}%"
    else:
        k1_t = f"{result['hero_label']} · 累计收益"
        k1_v = f"{r1(hm['return_pct']):+.1f}%"
        k1_sub = f"年化 CAGR {hm['cagr_pct']:+.1f}% ｜ 月胜率 {hm['win_month_pct']:.1f}%"
    d.text((289, kpi_y0 + 42), k1_t, font=fit_font(d, k1_t, 420, 23, 18, True), fill=C_GREEN, anchor="mm")
    d.text((289, kpi_y0 + 108), k1_v, font=get_font(58, bold=True), fill=C_GREEN, anchor="mm")
    d.text((289, kpi_y0 + 168), k1_sub, font=fit_font(d, k1_sub, 430, 19, 15, False), fill=C_MUTED, anchor="mm")

    k2_t = f"{result['hero_label']} · 最大回撤"
    k2_v = f"{r1(hm['max_drawdown_pct']):.1f}%"
    rec_txt = f"{hm['mdd_recovery_days']}交易日修复" if hm["mdd_recovery_days"] is not None else "暂未完全修复"
    k2_sub = f"年化波动 {hm['annual_vol_pct']:.1f}% ｜ 夏普 {hm['sharpe']:.2f} ｜ {rec_txt}"
    d.text((791, kpi_y0 + 42), k2_t, font=fit_font(d, k2_t, 420, 23, 18, True), fill=C_INK, anchor="mm")
    d.text((791, kpi_y0 + 108), k2_v, font=get_font(58, bold=True), fill=C_GREEN, anchor="mm")
    d.text((791, kpi_y0 + 168), k2_sub, font=fit_font(d, k2_sub, 430, 19, 15, False), fill=C_MUTED, anchor="mm")

    # Mascot callout strip
    draw_round_card(img, (186, 1268, W - 52, 1348), radius=16, fill=C_GOLD_SOFT, outline=C_AMBER, outline_w=2, shadow=False)
    mascot = load_mascot("sloth_tea_calm.png", 122, 122)
    if mascot:
        img.paste(mascot, (52, 1234), mascot)
    d = ImageDraw.Draw(img)
    bm_txt = ""
    if "benchmark" in prim["metrics"]:
        bm = prim["metrics"]["benchmark"]
        diff_vol = (1.0 - hm["annual_vol_pct"] / bm["annual_vol_pct"]) * 100.0 if bm["annual_vol_pct"] > 0 else 0.0
        bm_txt = f"对比「{result['benchmark_label']}」：波动 {hm['annual_vol_pct']:.1f}% vs {bm['annual_vol_pct']:.1f}%（降 {diff_vol:.0f}%），回撤 {hm['max_drawdown_pct']:.1f}% vs {bm['max_drawdown_pct']:.1f}%"
    else:
        bm_txt = f"区间高点 {hm['high_ret_pct']:+.1f}%（{hm['high_date']}），低点 {hm['low_ret_pct']:+.1f}%（{hm['low_date']}）"
    d.text(((186 + W - 52) // 2, 1308), bm_txt, font=fit_font(d, bm_txt, 790, 21, 16, True), fill=(116, 78, 18), anchor="mm")
    texts.extend([k1_t, k1_sub, k2_t, k2_sub, bm_txt])
    return img, texts


def _draw_stacked_bar(
    d: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    segments: list[tuple[str, float, tuple[int, int, int]]],
    label_prefix: str,
) -> None:
    x0, y0, x1, y1 = box
    d.text((x0, y0 - 16), label_prefix, font=get_font(19, bold=True), fill=C_MUTED, anchor="lm")
    total_w = x1 - x0
    pos_sum = sum(max(0.0, v) for _, v, _ in segments) or 1.0
    cx = x0
    for idx, (name, val, col) in enumerate(segments):
        frac = max(0.0, val) / pos_sum
        sw = int(round(total_w * frac)) if idx < len(segments) - 1 else (x1 - cx)
        if sw > 1:
            d.rectangle((cx, y0, cx + sw, y1), fill=col)
            if sw >= 106:
                txt = f"{name} {val:.0f}%"
                d.text((cx + sw // 2, (y0 + y1) // 2), txt, font=fit_font(d, txt, sw - 10, 17, 13, True), fill=(255, 255, 255), anchor="mm")
            elif sw >= 54:
                d.text((cx + sw // 2, (y0 + y1) // 2), f"{val:.0f}%", font=get_font(16, bold=True), fill=(255, 255, 255), anchor="mm")
            cx += sw
    d.rectangle(box, outline=C_INK, width=2)


def _render_card_02(result: dict[str, Any], platform: str, disclaimer: str, source_note: str) -> tuple[Image.Image, list[str]]:
    texts: list[str] = []
    img = make_paper_bg()
    prim = result["primary"]
    labels = result["asset_short_labels"]
    colors = {k: hex_to_rgb(v) for k, v in result["asset_colors"].items()}
    draw_header_footer(
        img, 2, 4, "识破伪分散 · 风险与相关",
        "钱分开了，风险真的分散了吗？",
        f"资金权重 vs 欧拉方差风险贡献 · {prim['start_date']} 至 {prim['end_date']}",
        disclaimer, source_note, texts,
    )

    # Upper card: Risk contribution comparison
    has_bm_rc = bool(prim["risk_contribution_pct"].get("benchmark"))
    rc_y1 = 656 if has_bm_rc else 520
    draw_round_card(img, (52, 244, W - 52, rc_y1), radius=20, fill=C_CARD, outline=C_BORDER, outline_w=2)
    d = ImageDraw.Draw(img)
    d.text((82, 282), "一、资金占比 vs 实际波动风险占比", font=get_font(26, bold=True), fill=C_INK, anchor="lm")
    texts.append("一、资金占比 vs 实际波动风险占比")

    hero_w = prim["hero_weights_pct"]
    hero_rc = prim["risk_contribution_pct"]["hero"]
    h_keys = sorted(hero_w.keys(), key=lambda k: hero_rc.get(k, 0.0), reverse=True)
    _draw_stacked_bar(d, (82, 338, W - 82, 386), [(labels.get(k, k), hero_w[k], colors.get(k, C_BLUE)) for k in h_keys], f"{result['hero_label']} · 资金占比")
    _draw_stacked_bar(d, (82, 424, W - 82, 472), [(labels.get(k, k), hero_rc.get(k, 0.0), colors.get(k, C_BLUE)) for k in h_keys], f"{result['hero_label']} · 波动风险占比")
    rc_summary = "风险分布：" + " ｜ ".join(f"{labels.get(k, k)} {hero_rc.get(k, 0.0):.1f}%" for k in h_keys)
    d.text((82, 498), rc_summary, font=fit_font(d, rc_summary, W - 164, 18, 14, False), fill=C_MUTED, anchor="lm")
    texts.append(rc_summary)

    if has_bm_rc:
        bm_w = prim["benchmark_weights_pct"]
        bm_rc = prim["risk_contribution_pct"]["benchmark"]
        b_keys = sorted(bm_w.keys(), key=lambda k: bm_rc.get(k, 0.0), reverse=True)
        d.line([(82, 524), (W - 82, 524)], fill=C_GRID, width=2)
        _draw_stacked_bar(d, (82, 560, W - 82, 606), [(labels.get(k, k), bm_rc.get(k, 0.0), colors.get(k, C_RED)) for k in b_keys], f"{result['benchmark_label']} · 波动风险占比对照")
        b_sum = "基准风险：" + " ｜ ".join(f"{labels.get(k, k)} {bm_rc.get(k, 0.0):.1f}%" for k in b_keys)
        d.text((82, 632), b_sum, font=fit_font(d, b_sum, W - 164, 18, 14, False), fill=C_RED, anchor="lm")
        texts.append(b_sum)

    # Lower card: Correlation heatmap
    hm_y0 = rc_y1 + 26
    hm_y1 = 1192
    draw_round_card(img, (52, hm_y0, W - 52, hm_y1), radius=20, fill=C_CARD, outline=C_BORDER, outline_w=2)
    draw_tape(img, W - 150, hm_y0 + 2, w=94, h=20, angle=3.2)
    d = ImageDraw.Draw(img)
    d.text((82, hm_y0 + 40), "二、日收益相关性热力图（越红越容易同涨同跌）", font=get_font(26, bold=True), fill=C_INK, anchor="lm")
    texts.append("二、日收益相关性热力图")

    ckeys = prim["corr_keys"][:7]
    corr = prim["correlations"]
    n = len(ckeys)
    grid_x0, grid_y0 = 200, hm_y0 + 126
    grid_x1, grid_y1 = W - 84, hm_y1 - 54
    cell_w = (grid_x1 - grid_x0) / max(n, 1)
    cell_h = (grid_y1 - grid_y0) / max(n, 1)
    lbl_f = get_font(18 if n <= 6 else 16, bold=True)
    val_f = get_font(22 if n <= 6 else 19, bold=True)

    for idx, k in enumerate(ckeys):
        name = labels.get(k, k)
        cx = grid_x0 + cell_w * (idx + 0.5)
        cy = grid_y0 + cell_h * (idx + 0.5)
        d.text((cx, grid_y0 - 24), name, font=fit_font(d, name, cell_w - 6, 18, 13, True), fill=C_INK, anchor="mm")
        d.text((grid_x0 - 14, cy), name, font=fit_font(d, name, 128, 18, 14, True), fill=C_INK, anchor="rm")

    for r_i, rk in enumerate(ckeys):
        for c_i, ck in enumerate(ckeys):
            val = corr[rk][ck]
            cx0 = grid_x0 + c_i * cell_w + 3
            cy0 = grid_y0 + r_i * cell_h + 3
            cx1 = grid_x0 + (c_i + 1) * cell_w - 3
            cy1 = grid_y0 + (r_i + 1) * cell_h - 3
            if r_i == c_i:
                bg = (232, 226, 214)
                fg = C_FAINT
            elif val >= 0:
                t = min(1.0, val)
                bg = blend_rgb(C_RED, C_CARD, 0.08 + 0.58 * t)
                fg = (255, 255, 255) if t >= 0.62 else C_INK
            else:
                t = min(1.0, abs(val))
                bg = blend_rgb(C_GREEN, C_CARD, 0.12 + 0.55 * t)
                fg = (255, 255, 255) if t >= 0.55 else C_INK
            d.rounded_rectangle((cx0, cy0, cx1, cy1), radius=8, fill=bg, outline=C_BORDER, width=1)
            d.text(((cx0 + cx1) / 2, (cy0 + cy1) / 2), f"{val:+.2f}" if r_i != c_i else "1.00", font=val_f, fill=fg, anchor="mm")

    d.text((W // 2, hm_y1 - 26), "图例：深红 ≥ +0.6（高度联动） ｜ 浅米 ≈ 0（低相关） ｜ 深绿 ≤ 0（负相关对冲）", font=get_font(17, bold=False), fill=C_MUTED, anchor="mm")

    # Coach conclusion box
    best_pair = None
    worst_pair = None
    for i in range(n):
        for j in range(i + 1, n):
            v = corr[ckeys[i]][ckeys[j]]
            if worst_pair is None or v > worst_pair[2]:
                worst_pair = (ckeys[i], ckeys[j], v)
            if best_pair is None or v < best_pair[2]:
                best_pair = (ckeys[i], ckeys[j], v)

    draw_round_card(img, (186, 1220, W - 52, 1348), radius=18, fill=C_RED_SOFT, outline=C_RED, outline_w=2, shadow=False)
    mascot = load_mascot("sloth_pointing.png", 128, 128)
    if mascot:
        img.paste(mascot, (48, 1218), mascot)
    d = ImageDraw.Draw(img)
    line1 = f"阿慢划重点：{labels.get(worst_pair[0], '')} 与 {labels.get(worst_pair[1], '')} 相关性高达 {worst_pair[2]:+.2f}，回调易同步起伏；" if worst_pair else "阿慢划重点：高相关资产叠加并不是真分散。"
    line2 = f"而 {labels.get(best_pair[0], '')} 与 {labels.get(best_pair[1], '')} 相关性仅 {best_pair[2]:+.2f}，更适合做互补缓冲垫。" if best_pair else ""
    d.text((212, 1264), line1, font=fit_font(d, line1, 780, 21, 16, True), fill=C_RED, anchor="lm")
    d.text((212, 1308), line2, font=fit_font(d, line2, 780, 21, 16, True), fill=C_GREEN, anchor="lm")
    texts.extend([line1, line2])
    return img, texts


def _draw_hbar_card(
    base: Image.Image,
    box: tuple[int, int, int, int],
    title: str,
    badge: str,
    badge_col: tuple[int, int, int],
    items: list[tuple[str, float, tuple[int, int, int], bool]],
    is_negative: bool = False,
) -> None:
    x0, y0, x1, y1 = box
    draw_round_card(base, box, radius=20, fill=C_CARD, outline=C_BORDER, outline_w=2)
    d = ImageDraw.Draw(base)
    d.text((x0 + 30, y0 + 38), title, font=get_font(26, bold=True), fill=C_INK, anchor="lm")
    bw = int(d.textlength(badge, font=get_font(19, bold=True))) + 28
    d.rounded_rectangle((x1 - 30 - bw, y0 + 20, x1 - 30, y0 + 56), radius=18, fill=blend_rgb(badge_col, C_CARD, 0.14), outline=badge_col, width=2)
    d.text((x1 - 30 - bw // 2, y0 + 38), badge, font=get_font(19, bold=True), fill=badge_col, anchor="mm")
    d.line([(x0 + 30, y0 + 68), (x1 - 30, y0 + 68)], fill=C_GRID, width=2)

    max_abs = max((abs(v) for _, v, _, _ in items), default=10.0) * 1.15 or 10.0
    avail_h = (y1 - y0) - 86
    step = avail_h / max(len(items), 1)
    lbl_x = x0 + 206
    bar_x0 = x0 + 224
    bar_max_w = (x1 - 32) - bar_x0 - 110

    for i, (name, val, col, hero) in enumerate(items):
        cy = int(y0 + 78 + step * (i + 0.5))
        d.text((lbl_x, cy), name, font=fit_font(d, name, 178, 22, 16, bold=hero), fill=C_GREEN if hero else C_INK, anchor="rm")
        d.rounded_rectangle((bar_x0, cy - 14, bar_x0 + bar_max_w, cy + 14), radius=8, fill=(238, 232, 220))
        b_len = max(10, int(round(bar_max_w * min(1.0, abs(val) / max_abs))))
        d.rounded_rectangle((bar_x0, cy - 14, bar_x0 + b_len, cy + 14), radius=8, fill=col)
        if hero:
            d.rounded_rectangle((bar_x0 - 3, cy - 17, bar_x0 + b_len + 3, cy + 17), radius=10, outline=C_GREEN, width=3)
        v_str = f"-{r1(abs(val)):.1f}%" if is_negative else f"{r1(abs(val)):.1f}%"
        d.text((bar_x0 + b_len + 14, cy), v_str, font=get_font(22, bold=True), fill=col, anchor="lm")


def _render_card_03(result: dict[str, Any], platform: str, disclaimer: str, source_note: str) -> tuple[Image.Image, list[str]]:
    texts: list[str] = []
    img = make_paper_bg()
    cfg = result["config"]
    prim = result["primary"]
    labels = result["asset_short_labels"]
    colors = {k: hex_to_rgb(v) for k, v in result["asset_colors"].items()}
    metrics = prim["metrics"]

    draw_header_footer(
        img, 3, 4, "双维大考 · 波动与回撤",
        "把数字摊在桌上，差距一目了然",
        f"单资产 vs 组合对比（{prim['start_date']} 至 {prim['end_date']}）",
        disclaimer, source_note, texts,
    )

    # Pick up to 4 reference assets + benchmark (if exists) + hero
    pick = []
    for k in (cfg.get("compare_assets") or list(prim["hero_weights_pct"].keys())):
        if k in metrics and k not in pick:
            pick.append(k)
        if len(pick) >= 4:
            break
    if "benchmark" in metrics:
        pick.append("benchmark")
    pick.append("hero")

    vol_items = sorted(
        [(labels.get(k, k), metrics[k]["annual_vol_pct"], colors.get(k, C_BLUE), k == "hero") for k in pick],
        key=lambda x: x[1], reverse=True,
    )
    max_vol = max(x[1] for x in vol_items) or 1.0
    hero_vol = metrics["hero"]["annual_vol_pct"]
    vol_drop = (1.0 - hero_vol / max_vol) * 100.0
    _draw_hbar_card(
        img, (52, 246, W - 52, 650),
        "年化波动率对比（越短越稳）", f"较最高降 {vol_drop:.1f}%", C_GREEN,
        vol_items, is_negative=False,
    )

    mdd_items = sorted(
        [(labels.get(k, k), metrics[k]["max_drawdown_pct"], colors.get(k, C_BLUE), k == "hero") for k in pick],
        key=lambda x: abs(x[1]), reverse=True,
    )
    _draw_hbar_card(
        img, (52, 676, W - 52, 1080),
        "最大回撤对比（越短越抗跌）", f"组合仅 {r1(metrics['hero']['max_drawdown_pct']):.1f}%", C_RED,
        mdd_items, is_negative=True,
    )
    texts.extend([x[0] for x in vol_items])

    # Calendar year ledger card
    draw_round_card(img, (52, 1106, W - 52, 1348), radius=20, fill=C_CARD, outline=C_BORDER, outline_w=2)
    d = ImageDraw.Draw(img)
    d.text((82, 1142), "三、逐年收益账本（含最大回撤）", font=get_font(24, bold=True), fill=C_INK, anchor="lm")
    years = [y["year"] for y in metrics["hero"]["calendar_years"]][-5:]
    row_keys = ["hero"] + (["benchmark"] if "benchmark" in metrics else []) + [k for k in pick if k not in ("hero", "benchmark")][:1]
    if len(row_keys) < 3 and "hero_bh" in metrics:
        row_keys.append("hero_bh")
    # Header row
    col_x_lbl = 82
    data_x0, data_x1 = 278, W - 82
    cw = (data_x1 - data_x0) / max(len(years), 1)
    hy = 1184
    d.line([(82, hy - 18), (W - 82, hy - 18)], fill=C_INK, width=2)
    d.text((col_x_lbl, hy), "标的 / 组合", font=get_font(19, bold=True), fill=C_MUTED, anchor="lm")
    for yi, yr in enumerate(years):
        d.text((data_x0 + cw * (yi + 0.5), hy), f"{yr}年", font=get_font(19, bold=True), fill=C_MUTED, anchor="mm")
    d.line([(82, hy + 18), (W - 82, hy + 18)], fill=C_BORDER, width=1)

    for ri, rk in enumerate(row_keys):
        ry = 1226 + ri * 40
        yr_map = {it["year"]: it for it in metrics[rk]["calendar_years"]}
        is_h = rk == "hero"
        d.text((col_x_lbl, ry), labels.get(rk, rk), font=fit_font(d, labels.get(rk, rk), 184, 20, 15, bold=is_h), fill=C_GREEN if is_h else C_INK, anchor="lm")
        for yi, yr in enumerate(years):
            it = yr_map.get(yr)
            if not it:
                continue
            txt = f"{it['return_pct']:+.1f}% ({it['max_drawdown_pct']:.0f}%)"
            col = C_GREEN if it["return_pct"] >= 0 else C_RED
            d.text((data_x0 + cw * (yi + 0.5), ry), txt, font=fit_font(d, txt, cw - 8, 18, 13, bold=is_h), fill=col, anchor="mm")
        if ri < len(row_keys) - 1:
            d.line([(82, ry + 20), (W - 82, ry + 20)], fill=C_GRID, width=1)

    texts.append("逐年收益账本")
    return img, texts


def _render_card_04(
    result: dict[str, Any],
    platform: str,
    disclaimer: str,
    source_note: str,
    with_qr: bool = False,
) -> tuple[Image.Image, list[str]]:
    texts: list[str] = []
    img = make_paper_bg()
    cfg = result["config"]
    extra_keys = list(result.get("extra_summaries", {}).keys())
    # Prefer longest extra window (e.g. y2025_2026) if available for richer rebalance reveal
    use_sm = result["primary"]
    use_ser = result["primary_series"]
    win_label = "主回测窗口"
    if extra_keys:
        best_k = max(extra_keys, key=lambda k: result["extra_summaries"][k]["n_days"])
        if result["extra_summaries"][best_k]["n_days"] > use_sm["n_days"]:
            use_sm = result["extra_summaries"][best_k]
            use_ser = result["extra_series"][best_k]
            win_label = use_sm.get("label", best_k)

    labels = result["asset_short_labels"]
    colors = {k: hex_to_rgb(v) for k, v in result["asset_colors"].items()}
    draw_header_footer(
        img, 4, 4, "纪律复利 · 再平衡彩蛋",
        "再平衡，帮你在高位自动止盈",
        f"{win_label}（{use_sm['start_date']} 至 {use_sm['end_date']}）· 共 {len(use_sm['rebalance_events'])} 次调仓",
        disclaimer, source_note, texts,
    )

    series_cfg: list[dict[str, Any]] = []
    ctx_keys = [k for k in (cfg.get("compare_assets") or list(use_sm["hero_weights_pct"].keys())) if k in use_ser["nav100"]][:2]
    for k in ctx_keys:
        series_cfg.append({
            "label": labels.get(k, k),
            "vals": use_ser["nav100"][k],
            "color": colors.get(k, C_BLUE),
            "width": 2.4,
            "alpha": 0.42,
            "show_label": True,
        })
    series_cfg.append({
        "label": "不调仓",
        "vals": use_ser["nav100"]["hero_bh"],
        "color": C_BH,
        "width": 3.4,
        "dashed": True,
        "alpha": 0.92,
        "show_label": True,
    })
    series_cfg.append({
        "label": result["hero_label"],
        "vals": use_ser["nav100"]["hero"],
        "color": C_GREEN,
        "width": 6.0,
        "hero": True,
        "show_label": True,
    })

    render_line_chart_card(
        img, (52, 246, W - 52, 868),
        dates=use_ser["dates"],
        series_cfg=series_cfg,
        chart_title="金色圆点 = 再平衡触发日（自动卖出涨多资产）",
        rebalance_events=use_sm["rebalance_events"],
        recorded_texts=texts,
    )
    draw_tape(img, 146, 248, w=96, h=20, angle=-2.8)

    # 4 mini comparison cards
    draw_round_card(img, (52, 892, W - 52, 1074), radius=20, fill=C_GOLD_SOFT, outline=C_AMBER, outline_w=2)
    d = ImageDraw.Draw(img)
    d.text((84, 926), f"● {win_label} · 再平衡 vs 不调仓", font=get_font(23, bold=True), fill=(116, 78, 18), anchor="lm")
    hm = use_sm["metrics"]["hero"]
    bm = use_sm["metrics"]["hero_bh"]
    bonus = use_sm["rebalance_bonus_pct"]
    dd_save = use_sm["rebalance_mdd_saved_pct"]
    mini_cards = [
        ("不调仓收益", f"{bm['return_pct']:+.1f}%", C_MUTED),
        ("再平衡收益", f"{hm['return_pct']:+.1f}%", C_GREEN),
        ("收益差值", f"{bonus:+.2f}%", C_GREEN if bonus >= 0 else C_RED),
        ("回撤减少", f"{dd_save:+.2f}个点", C_GREEN if dd_save >= 0 else C_RED),
    ]
    mc_w = 216
    for i, (lab, val, col) in enumerate(mini_cards):
        mx0 = 78 + i * (mc_w + 18)
        draw_round_card(img, (mx0, 956, mx0 + mc_w, 1050), radius=14, fill=C_CARD, outline=C_GREEN if i == 1 else C_BORDER, outline_w=3 if i == 1 else 1, shadow=False)
        d = ImageDraw.Draw(img)
        d.text((mx0 + mc_w // 2, 984), lab, font=get_font(18, bold=False), fill=C_MUTED, anchor="mm")
        d.text((mx0 + mc_w // 2, 1022), val, font=fit_font(d, val, mc_w - 18, 29, 20, True), fill=col, anchor="mm")

    # Bottom ticket card (XHS pure checklist vs optional WeChat QR)
    draw_round_card(img, (52, 1098, W - 52, 1348), radius=20, fill=C_CARD, outline=C_GREEN, outline_w=3)
    d = ImageDraw.Draw(img)
    ticket_mascot = load_mascot("sloth_ticket_guide.png", 172, 205)
    if ticket_mascot:
        img.paste(ticket_mascot, (76, 1128), ticket_mascot)

    right_edge = W - 84
    if platform == "wechat" and with_qr:
        qr_path = ASSETS_DIR / "brand" / "webapp-qrcode.png"
        if qr_path.exists():
            qr = Image.open(qr_path).convert("RGB").resize((172, 172), Image.Resampling.LANCZOS)
            d.rounded_rectangle((W - 266, 1130, W - 78, 1318), radius=12, fill=(255, 255, 255), outline=C_BORDER, width=1)
            img.paste(qr, (W - 258, 1138))
            right_edge = W - 284

    d = ImageDraw.Draw(img)
    tx0 = 266
    d.text((tx0, 1142), "80号慢巴士 · 本期三步行动清单", font=get_font(26, bold=True), fill=C_GREEN, anchor="lm")
    rules = [
        "①  先留足固收压舱，把回撤控制在你睡得着觉的范围",
        "②  买前先看相关性，别把同涨同跌误当成真分散",
        "③  设好再平衡周期，用规则替代情绪追涨杀跌",
    ]
    for ri, r_txt in enumerate(rules):
        d.text((tx0, 1200 + ri * 46), r_txt, font=fit_font(d, r_txt, right_edge - tx0, 21, 16, False), fill=C_INK, anchor="lm")
    texts.extend(["80号慢巴士 · 本期三步行动清单"] + rules)
    return img, texts


def validate_xhs_compliance(all_texts: list[str]) -> list[str]:
    joined = "\n".join(all_texts).lower()
    violations: list[str] = []
    for term in XHS_FORBIDDEN_TERMS:
        if term.lower() in joined:
            violations.append(f"触发小红书禁用词：{term}")
    # Also ensure no raw ticker/code pattern appears (e.g. sh510300, sz159915, hkHSI)
    code_hits = re.findall(r"\b(?:sh|sz|hk)[0-9a-zA-Z]{3,8}\b", joined)
    if code_hits:
        violations.append(f"触发证券代码泄露：{sorted(set(code_hits))}")
    return violations


def render_backtest_cards(
    result: dict[str, Any],
    out_dir: Path,
    platform: str = "xhs",
    with_qr: bool = False,
) -> list[Path]:
    """Render 4 Style C 1080x1440 PNG cards into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    disclaimer = result.get("disclaimer") or "历史数据与回测工具可能存在误差，仅供资产配置科普参考，不构成任何投资建议，过往表现不代表未来。"
    source_note = ""
    if platform == "wechat":
        source_note = "数据来源：Yahoo Finance 含息复权日线（全收益代理）"

    card_specs = [
        ("01-curves.png", lambda: _render_card_01(result, platform, disclaimer, source_note)),
        ("02-risk-corr.png", lambda: _render_card_02(result, platform, disclaimer, source_note)),
        ("03-vol-mdd.png", lambda: _render_card_03(result, platform, disclaimer, source_note)),
        ("04-rebalance.png", lambda: _render_card_04(result, platform, disclaimer, source_note, with_qr=with_qr)),
    ]

    all_texts: list[str] = []
    saved: list[Path] = []
    for fname, renderer in card_specs:
        img, texts = renderer()
        all_texts.extend(texts)
        dest = out_dir / fname
        img.save(dest, format="PNG", optimize=True)
        saved.append(dest)

    if platform == "xhs":
        violations = validate_xhs_compliance(all_texts)
        if violations:
            raise ValueError(f"XHS compliance check failed: {'; '.join(violations)}")
    return saved
