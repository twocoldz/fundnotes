#!/usr/bin/env python3
"""
Reusable Style C (LXGW WenKai notebook) video compositor for Google Flow clips
in the「80号慢巴士」(fundnotes) repository.

Supports two composition modes configured via `<video_dir>/flow/manifest.json`:
  - hybrid:     Splice Flow B-roll clips into an existing Python-rendered MP4
                via `replace_range`, `prepend`, and `append` slots while
                preserving the base video's audio sync and Style C visuals.
  - standalone: Stitch multiple Flow clips with smooth crossfades, Style C
                notebook framing, timed LXGW WenKai subtitle cards, and
                native/file/dual-master/silent audio.

Dependencies: Python 3.11+ stdlib, Pillow, ffmpeg, ffprobe (zero numpy).

Examples:
    python3 scripts/compose_flow_video.py videos/v03-demo --init-template --mode hybrid
    python3 scripts/compose_flow_video.py videos/v03-demo --validate
    python3 scripts/compose_flow_video.py videos/v03-demo --dry-run
    python3 scripts/compose_flow_video.py videos/v03-demo --update-showcase
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = REPO_ROOT / "assets"
FONT_REG_PATH = ASSETS_DIR / "fonts" / "LXGWWenKai-Regular.ttf"
FONT_BOLD_PATH = ASSETS_DIR / "fonts" / "LXGWWenKai-Bold.ttf"

# Canvas & encoding defaults matching videos/*/render_video.py
W, H = 1080, 1920
FPS = 30
SAMPLE_RATE = 44100
DEFAULT_CROSSFADE = 0.35
DEFAULT_POSTER_SEC = 1.2
DEFAULT_DISCLAIMER = "本视频仅作基金通识科普，不构成任何投资建议，市场有风险，投资需谨慎。"

# Style C Palette (warm Hobonichi grid notebook + low-saturation inks)
C_PAPER = (247, 243, 234)
C_GRID = (233, 226, 210)
C_CARD = (252, 249, 242)
C_CARD_ALT = (245, 240, 228)
C_BORDER = (206, 196, 178)
C_DIVIDER = (198, 189, 172)
C_SHADOW = (228, 222, 209)
C_INK = (35, 43, 39)
C_MUTED = (92, 103, 98)
C_FAINT = (138, 147, 142)
C_GREEN = (44, 85, 69)
C_HIGHLIGHT = (242, 224, 174)
C_TAPE = (224, 211, 182, 218)
C_TAPE_EDGE = (198, 183, 152, 230)

# Keep synced with scripts/render_post.py (avoiding Playwright import here)
XHS_FORBIDDEN_TERMS = [
    "微信",
    "扫码",
    "二维码",
    "太阳码",
    "加微",
    "wx",
    "vx",
    "http://",
    "https://",
    "eightypoints.ai.studio",
    "小程序",
    "八十分记账",
    "fundtrack",
    "全平台同名",
    "全平台搜",
    "搜同名",
    "小工具",
    "网页版",
    "主页入口",
    "直达入口",
    "关注不迷路",
]

_FONT_CACHE: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


@dataclass
class MediaInfo:
    path: Path
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool
    codec: str


def check_media_tools() -> tuple[bool, list[str]]:
    missing: list[str] = []
    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            missing.append(tool)
    return (len(missing) == 0, missing)


def ffmpeg_install_hint() -> str:
    return (
        "未找到 ffmpeg/ffprobe，请先安装：\n"
        "  - macOS:   brew install ffmpeg\n"
        "  - Windows: winget install Gyan.FFmpeg\n"
        "  - Linux:   sudo apt-get install -y ffmpeg"
    )


def require_fonts() -> None:
    missing = [str(p) for p in (FONT_REG_PATH, FONT_BOLD_PATH) if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "缺少霞鹜文楷内置字体文件，无法渲染 Style C 标题与字幕：\n  - "
            + "\n  - ".join(missing)
        )


def get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    key = ("B" if bold else "R", size)
    if key not in _FONT_CACHE:
        path = FONT_BOLD_PATH if bold else FONT_REG_PATH
        if not path.exists():
            raise FileNotFoundError(f"Font file not found: {path}")
        _FONT_CACHE[key] = ImageFont.truetype(str(path), size=size)
    return _FONT_CACHE[key]


def parse_fps(raw: str) -> float:
    if not raw or raw == "0/0":
        return 0.0
    if "/" in raw:
        num_s, den_s = raw.split("/", 1)
        try:
            den = float(den_s)
            return float(num_s) / den if den else 0.0
        except ValueError:
            return 0.0
    try:
        return float(raw)
    except ValueError:
        return 0.0


def probe_media(path: Path) -> MediaInfo:
    if not path.exists():
        raise FileNotFoundError(f"Media file not found: {path}")
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_format",
        "-show_streams",
        "-print_format", "json",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {res.stderr.strip()}")
    data = json.loads(res.stdout or "{}")
    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if v_stream is None:
        raise RuntimeError(f"No video stream found in {path}")
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = 0.0
    for cand in (fmt.get("duration"), v_stream.get("duration")):
        if cand is not None:
            try:
                duration = max(duration, float(cand))
            except (TypeError, ValueError):
                pass

    return MediaInfo(
        path=path,
        duration=duration,
        width=int(v_stream.get("width") or 0),
        height=int(v_stream.get("height") or 0),
        fps=parse_fps(str(v_stream.get("r_frame_rate") or v_stream.get("avg_frame_rate") or "0")),
        has_audio=(a_stream is not None),
        codec=str(v_stream.get("codec_name") or ""),
    )


def has_audio_stream(path: Path) -> bool:
    cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "a",
        "-show_entries", "stream=codec_type",
        "-of", "csv=p=0",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return res.returncode == 0 and bool(res.stdout.strip())


def run_ffmpeg(args: list[str], dry_run: bool = False, label: str = "") -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args]
    if dry_run:
        prefix = f"[dry-run:{label}] " if label else "[dry-run] "
        print(prefix + " ".join(cmd))
        return
    if label:
        print(f"  -> {label} ...", flush=True)
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({label or 'step'}):\n{res.stderr.strip()}")


def resolve_path(video_dir: Path, raw: str) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p
    cand = (video_dir / p).resolve()
    if cand.exists():
        return cand
    repo_cand = (REPO_ROOT / p).resolve()
    if repo_cand.exists():
        return repo_cand
    return cand


def find_forbidden_terms(text: str) -> list[str]:
    low = text.lower()
    hits: list[str] = []
    for term in XHS_FORBIDDEN_TERMS:
        t_low = term.lower()
        if t_low in ("wx", "vx"):
            if re.search(rf"(?<![a-z0-9]){re.escape(t_low)}(?![a-z0-9])", low):
                hits.append(term)
        elif t_low in low:
            hits.append(term)
    return hits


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


def parse_srt_time(ts: str) -> float:
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    if len(parts) != 3:
        raise ValueError(f"Invalid SRT timestamp: {ts}")
    h, m, s = float(parts[0]), float(parts[1]), float(parts[2])
    return h * 3600.0 + m * 60.0 + s


def load_subtitles(sub_path: Path | None, inline_subs: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    if inline_subs:
        for item in inline_subs:
            txt = str(item.get("text") or "").strip()
            if txt:
                result.append({
                    "text": txt,
                    "start": float(item.get("start", 0.0)),
                    "end": float(item.get("end", 0.0)),
                })
        return sorted(result, key=lambda s: (s["start"], s["end"]))

    if sub_path is None or not sub_path.exists():
        return []

    raw = sub_path.read_text(encoding="utf-8")
    if sub_path.suffix.lower() == ".json":
        data = json.loads(raw)
        if isinstance(data, list):
            for item in data:
                txt = str(item.get("text") or "").strip()
                if txt:
                    result.append({
                        "text": txt,
                        "start": float(item["start"]),
                        "end": float(item["end"]),
                    })
        elif isinstance(data, dict):
            for sc in data.get("scenes") or []:
                for item in sc.get("subtitles") or []:
                    txt = str(item.get("text") or "").strip()
                    if txt:
                        result.append({
                            "text": txt,
                            "start": float(item["start"]),
                            "end": float(item["end"]),
                        })
    elif sub_path.suffix.lower() == ".srt":
        blocks = re.split(r"\r?\n\s*\r?\n", raw.strip())
        for blk in blocks:
            lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
            if len(lines) < 2:
                continue
            time_idx = 1 if "-->" in lines[1] else (0 if "-->" in lines[0] else -1)
            if time_idx < 0:
                continue
            left, right = lines[time_idx].split("-->", 1)
            txt = " ".join(lines[time_idx + 1:]).strip()
            if txt:
                result.append({
                    "text": txt,
                    "start": parse_srt_time(left),
                    "end": parse_srt_time(right),
                })
    else:
        raise ValueError(f"Unsupported subtitle format: {sub_path.suffix}")

    return sorted(result, key=lambda s: (s["start"], s["end"]))


def get_viewport(has_title: bool) -> tuple[int, int, int, int]:
    """Return (x0, y0, x1, y1) cutout box for notebook frame mode."""
    if has_title:
        return (64, 336, 1016, 1456)  # 952x1120
    return (64, 210, 1016, 1456)      # 952x1246


def _draw_washi_tape(
    canvas: Image.Image,
    cx: int,
    cy: int,
    width: int = 122,
    height: int = 28,
    angle: float = -8.0,
) -> None:
    pad = 24
    tw, th = width + pad * 2, height + pad * 2
    tape = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    td = ImageDraw.Draw(tape)
    x0, y0 = pad, pad
    x1, y1 = pad + width, pad + height
    td.rectangle((x0, y0, x1, y1), fill=C_TAPE, outline=C_TAPE_EDGE, width=1)
    # Subtle paper fiber diagonal lines
    for sx in range(x0 + 10, x1 - 4, 18):
        td.line([(sx, y0 + 2), (sx - 6, y1 - 2)], fill=(255, 252, 245, 55), width=1)
    rot = tape.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    canvas.alpha_composite(rot, (cx - rot.width // 2, cy - rot.height // 2))


def _draw_progress_bar(draw: ImageDraw.ImageDraw, progress: float) -> None:
    bx0, bx1, by0, by1 = 72, W - 72, 1744, 1752
    draw.rounded_rectangle((bx0, by0, bx1, by1), radius=4, fill=(224, 217, 203, 255))
    pw = int((bx1 - bx0) * max(0.0, min(1.0, progress)))
    if pw > 6:
        draw.rounded_rectangle((bx0, by0, bx0 + pw, by1), radius=4, fill=(*C_GREEN, 255))


def _draw_paper_grain(img: Image.Image, seed: int = 82, count: int = 2600) -> None:
    """Lightweight deterministic paper speckle without numpy."""
    rng = random.Random(seed)
    px = img.load()
    if px is None:
        return
    for _ in range(count):
        x = rng.randrange(W)
        y = rng.randrange(H)
        delta = rng.randint(-6, 5)
        r, g, b, a = px[x, y]
        px[x, y] = (
            max(0, min(255, r + delta)),
            max(0, min(255, g + delta)),
            max(0, min(255, b + delta)),
            a,
        )


def render_notebook_overlay_png(
    out_path: Path,
    *,
    tag: str = "Flow 手账短片",
    page_label: str = "FLOW",
    title: str = "",
    highlight: str = "",
    subtitle: str = "",
    disclaimer: str = DEFAULT_DISCLAIMER,
    progress: float | None = None,
) -> tuple[int, int, int, int]:
    """Render static 1080x1920 Style C RGBA overlay with a transparent rounded cutout."""
    has_title = bool(title.strip())
    vx0, vy0, vx1, vy1 = get_viewport(has_title)

    # 1. Warm Hobonichi grid background (opaque RGBA)
    bg = Image.new("RGBA", (W, H), (*C_PAPER, 255))
    d = ImageDraw.Draw(bg)
    step = 36
    for x in range(0, W, step):
        d.line([(x, 0), (x, H)], fill=(*C_GRID, 255), width=1)
    for y in range(0, H, step):
        d.line([(0, y), (W, y)], fill=(*C_GRID, 255), width=1)
    _draw_paper_grain(bg)
    d = ImageDraw.Draw(bg)
    d.line([(56, 178), (W - 56, 178)], fill=(*C_DIVIDER, 255), width=2)

    # 2. Soft drop shadow behind viewport frame
    d.rounded_rectangle((vx0 + 5, vy0 + 7, vx1 + 5, vy1 + 7), radius=28, fill=(*C_SHADOW, 255))

    # 3. Header matching render_video.py
    d.ellipse((56, 122, 92, 158), fill=(*C_GREEN, 255))
    d.text((74, 140), "80", font=get_font(18, bold=True), fill=(252, 249, 242, 255), anchor="mm")
    d.text((104, 140), "80号慢巴士", font=get_font(26, bold=True), fill=(*C_INK, 255), anchor="lm")
    if tag.strip():
        d.text((254, 140), f"/  {tag.strip()}", font=get_font(23, bold=False), fill=(*C_MUTED, 255), anchor="lm")

    pill_text = (page_label or "FLOW").strip()
    f_idx = get_font(22, bold=True)
    pill_w = max(100, int(d.textlength(pill_text, font=f_idx)) + 34)
    px1, py0, py1 = W - 56, 120, 160
    px0 = px1 - pill_w
    d.rounded_rectangle((px0, py0, px1, py1), radius=20, fill=(*C_CARD_ALT, 255), outline=(*C_BORDER, 255), width=2)
    d.text(((px0 + px1) // 2, (py0 + py1) // 2), pill_text, font=f_idx, fill=(*C_GREEN, 255), anchor="mm")

    # 4. Optional heading with marker pen highlight
    if has_title:
        f_title = get_font(48, bold=True)
        f_sub = get_font(25, bold=False)
        title_str = title.strip()
        if highlight and highlight in title_str:
            pre, _ = title_str.split(highlight, 1)
            hx0 = 58 + d.textlength(pre, font=f_title)
            hw = d.textlength(highlight, font=f_title)
            d.rounded_rectangle((hx0 - 4, 244, hx0 + hw + 6, 264), radius=6, fill=(*C_HIGHLIGHT, 255))
        d.text((58, 204), title_str, font=f_title, fill=(*C_INK, 255))
        if subtitle.strip():
            d.text((58, 274), subtitle.strip(), font=f_sub, fill=(*C_MUTED, 255))

    # 5. Bottom disclaimer & optional progress bar
    if disclaimer.strip():
        d.text((W // 2, 1712), disclaimer.strip(), font=get_font(20, bold=False), fill=(*C_FAINT, 255), anchor="mm")
    if progress is not None:
        _draw_progress_bar(d, progress)

    # 6. Punch transparent rounded viewport cutout via alpha mask
    alpha_mask = bg.getchannel("A").copy()
    md = ImageDraw.Draw(alpha_mask)
    md.rounded_rectangle((vx0, vy0, vx1, vy1), radius=26, fill=0)
    bg.putalpha(alpha_mask)

    # 7. Crisp border frame around cutout + asymmetric washi-tape strips
    border_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bd = ImageDraw.Draw(border_layer)
    bd.rounded_rectangle((vx0, vy0, vx1, vy1), radius=26, outline=(*C_CARD, 255), width=6)
    bd.rounded_rectangle((vx0, vy0, vx1, vy1), radius=26, outline=(*C_BORDER, 255), width=3)
    bg.alpha_composite(border_layer)

    _draw_washi_tape(bg, vx0 + 96, vy0 + 2, width=132, height=28, angle=-9.0)
    _draw_washi_tape(bg, vx1 - 92, vy0 + 4, width=116, height=26, angle=7.5)

    bg.save(out_path, format="PNG")
    return (vx0, vy0, vx1, vy1)


def render_full_overlay_png(
    out_path: Path,
    *,
    tag: str = "",
    show_badge: bool = True,
    disclaimer: str = DEFAULT_DISCLAIMER,
    progress: float | None = None,
) -> None:
    """Render minimal transparent 1080x1920 overlay for full-bleed Flow clips."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    if show_badge:
        f_brand = get_font(24, bold=True)
        label = "80号慢巴士" + (f" / {tag.strip()}" if tag.strip() else "")
        tw = int(d.textlength(label, font=f_brand))
        bx0, by0, bx1, by1 = 50, 114, 50 + 56 + tw + 24, 166
        d.rounded_rectangle((bx0 + 2, by0 + 3, bx1 + 2, by1 + 3), radius=26, fill=(35, 43, 39, 55))
        d.rounded_rectangle((bx0, by0, bx1, by1), radius=26, fill=(252, 249, 242, 224), outline=(*C_BORDER, 235), width=2)
        d.ellipse((bx0 + 12, by0 + 9, bx0 + 46, by0 + 43), fill=(*C_GREEN, 255))
        d.text((bx0 + 29, by0 + 26), "80", font=get_font(17, bold=True), fill=(252, 249, 242, 255), anchor="mm")
        d.text((bx0 + 58, (by0 + by1) // 2), label, font=f_brand, fill=(*C_INK, 255), anchor="lm")

    if disclaimer.strip():
        f_disc = get_font(20, bold=False)
        disc_txt = disclaimer.strip()
        dw = int(d.textlength(disc_txt, font=f_disc))
        dx0, dy0, dx1, dy1 = W // 2 - dw // 2 - 18, 1692, W // 2 + dw // 2 + 18, 1732
        d.rounded_rectangle((dx0, dy0, dx1, dy1), radius=14, fill=(35, 43, 39, 115))
        d.text((W // 2, 1712), disc_txt, font=f_disc, fill=(252, 249, 242, 245), anchor="mm")

    if progress is not None:
        _draw_progress_bar(d, progress)

    layer.save(out_path, format="PNG")


def render_subtitle_png(out_path: Path, text: str) -> None:
    """Render one subtitle bar as a transparent 1080x1920 RGBA PNG matching render_video.py."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    f_sub = get_font(28, bold=True)
    max_w = 900
    lines = wrap_cn_text(d, text, f_sub, max_w)[:2]
    line_h = 44
    box_h = 34 + len(lines) * line_h
    cy = 1585
    y0 = cy - box_h // 2
    y1 = cy + box_h // 2
    x0, x1 = 62, W - 62

    d.rounded_rectangle((x0 + 4, y0 + 6, x1 + 4, y1 + 6), radius=24, fill=(35, 43, 39, 48))
    d.rounded_rectangle((x0, y0, x1, y1), radius=24, fill=(252, 249, 242, 246), outline=(188, 178, 158, 255), width=2)
    ty = y0 + 18
    for ln in lines:
        d.text((W // 2, ty + line_h // 2), ln, font=f_sub, fill=(*C_INK, 255), anchor="mm")
        ty += line_h

    layer.save(out_path, format="PNG")


def build_atempo_chain(speed_ratio: float) -> str:
    """Build chained FFmpeg atempo filters for arbitrary positive speed ratios."""
    # speed_ratio > 1 speeds up audio; < 1 slows down audio
    remaining = speed_ratio
    factors: list[float] = []
    while remaining > 2.0:
        factors.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        factors.append(0.5)
        remaining /= 0.5
    factors.append(remaining)
    return ",".join(f"atempo={f:.5f}" for f in factors)


def apply_subtitles_to_video(
    in_mp4: Path,
    out_mp4: Path,
    subtitles: list[dict[str, Any]],
    total_dur: float,
    tmp_dir: Path,
    prefix: str,
    *,
    dry_run: bool = False,
) -> Path:
    active = [
        s for s in subtitles
        if s["text"].strip() and s["end"] > 0.0 and s["start"] < total_dur and s["end"] > s["start"]
    ]
    if not active:
        return in_mp4

    inputs = ["-i", str(in_mp4)]
    filter_parts: list[str] = []
    cur = "0:v"
    for idx, sub in enumerate(active, start=1):
        png = tmp_dir / f"{prefix}_sub_{idx:03d}.png"
        render_subtitle_png(png, sub["text"])
        inputs.extend(["-i", str(png)])
        s_t = max(0.0, sub["start"])
        e_t = min(total_dur, sub["end"])
        nxt = f"vsub{idx}"
        filter_parts.append(
            f"[{cur}][{idx}:v]overlay=0:0:eof_action=repeat:enable='between(t,{s_t:.3f},{e_t:.3f})'[{nxt}]"
        )
        cur = nxt

    filter_complex = ";".join(filter_parts)
    run_ffmpeg(
        [
            *inputs,
            "-filter_complex", filter_complex,
            "-map", f"[{cur}]",
            "-map", "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "copy",
            "-movflags", "+faststart",
            str(out_mp4),
        ],
        dry_run=dry_run,
        label=f"overlay {len(active)} subtitles ({prefix})",
    )
    return out_mp4


def render_styled_segment(
    *,
    clip_path: Path,
    clip_info: MediaInfo,
    out_mp4: Path,
    tmp_dir: Path,
    seg_id: str,
    frame_mode: str = "notebook",
    trim_start: float = 0.0,
    trim_end: float | None = None,
    target_duration: float | None = None,
    speed_fit: str = "trim",
    audio_source: str = "native",
    video_dir: Path | None = None,
    tag: str = "",
    page_label: str = "FLOW",
    title: str = "",
    highlight: str = "",
    subtitle: str = "",
    show_badge: bool = True,
    disclaimer: str = DEFAULT_DISCLAIMER,
    progress: float | None = None,
    subtitles: list[dict[str, Any]] | None = None,
    dry_run: bool = False,
) -> float:
    """Render one Flow clip into a normalized 1080x1920@30fps H.264+AAC MP4 segment."""
    if frame_mode not in ("notebook", "full"):
        raise ValueError(f"[{seg_id}] Invalid frame mode '{frame_mode}' (expected 'notebook' or 'full')")
    if speed_fit not in ("trim", "loop", "stretch"):
        raise ValueError(f"[{seg_id}] Invalid speed_fit '{speed_fit}' (expected 'trim', 'loop', or 'stretch')")

    src_start = max(0.0, float(trim_start))
    if trim_end is not None:
        usable_src = max(0.05, float(trim_end) - src_start)
    else:
        usable_src = max(0.05, clip_info.duration - src_start)

    out_dur = float(target_duration) if target_duration is not None else usable_src
    out_dur = max(0.1, out_dur)

    # Render frame overlay PNG
    overlay_png = tmp_dir / f"{seg_id}_overlay.png"
    if frame_mode == "notebook":
        vx0, vy0, vx1, vy1 = render_notebook_overlay_png(
            overlay_png,
            tag=tag,
            page_label=page_label,
            title=title,
            highlight=highlight,
            subtitle=subtitle,
            disclaimer=disclaimer,
            progress=progress,
        )
        vw, vh = vx1 - vx0, vy1 - vy0
    else:
        render_full_overlay_png(
            overlay_png,
            tag=tag,
            show_badge=show_badge,
            disclaimer=disclaimer,
            progress=progress,
        )
        vx0, vy0, vw, vh = 0, 0, W, H

    # Prepare video input and timing filters
    inputs: list[str] = []
    use_stream_loop = (speed_fit == "loop" and out_dur > usable_src + 0.02 and trim_end is None)
    if use_stream_loop:
        inputs.extend(["-stream_loop", "-1"])
    if src_start > 0.0:
        inputs.extend(["-ss", f"{src_start:.3f}"])
    if trim_end is not None and speed_fit != "loop":
        inputs.extend(["-to", f"{float(trim_end):.3f}"])
    elif not use_stream_loop and target_duration is not None and speed_fit == "trim":
        inputs.extend(["-t", f"{out_dur:.3f}"])
    inputs.extend(["-i", str(clip_path)])

    # Overlay PNG input is index 1
    inputs.extend(["-i", str(overlay_png)])

    # Audio source: index 2 (if external file) or generated silence
    audio_mode = audio_source.strip() if audio_source else "native"
    ext_audio_path: Path | None = None
    use_clip_audio = False
    if audio_mode == "native":
        use_clip_audio = clip_info.has_audio
    elif audio_mode == "silent":
        use_clip_audio = False
    else:
        base_dir = video_dir or clip_path.parent
        ext_audio_path = resolve_path(base_dir, audio_mode)
        if not ext_audio_path.exists():
            raise FileNotFoundError(f"[{seg_id}] Audio file not found: {ext_audio_path}")

    if ext_audio_path is not None:
        inputs.extend(["-i", str(ext_audio_path)])
    elif not use_clip_audio:
        inputs.extend([
            "-f", "lavfi",
            "-t", f"{out_dur:.3f}",
            "-i", f"anullsrc=channel_layout=stereo:sample_rate={SAMPLE_RATE}",
        ])

    # Build video filter chain for clip normalization & duration fitting
    v_ops: list[str] = []
    if trim_end is not None and speed_fit == "loop":
        v_ops.append(f"trim=duration={usable_src:.3f},setpts=PTS-STARTPTS")
        v_ops.append("loop=loop=-1:size=32767:start=0")
        v_ops.append(f"trim=duration={out_dur:.3f},setpts=PTS-STARTPTS")
    elif speed_fit == "stretch" and abs(out_dur - usable_src) > 0.02:
        pts_factor = out_dur / usable_src
        v_ops.append(f"setpts={pts_factor:.6f}*(PTS-STARTPTS)")
        v_ops.append(f"trim=duration={out_dur:.3f}")
    elif speed_fit == "loop" and out_dur > usable_src + 0.02:
        v_ops.append(f"trim=duration={out_dur:.3f},setpts=PTS-STARTPTS")
    else:
        # trim (default): freeze last frame if clip is shorter than target duration
        if out_dur > usable_src + 0.02:
            pad_s = out_dur - usable_src + 0.25
            v_ops.append(f"tpad=stop_mode=clone:stop_duration={pad_s:.3f}")
        v_ops.append(f"trim=duration={out_dur:.3f},setpts=PTS-STARTPTS")

    v_ops.append(f"scale={vw}:{vh}:force_original_aspect_ratio=increase")
    v_ops.append(f"crop={vw}:{vh}")
    v_ops.append(f"fps={FPS},setsar=1,format=yuv420p")

    filter_parts: list[str] = []
    if frame_mode == "notebook":
        hex_bg = "#{:02x}{:02x}{:02x}".format(*C_PAPER)
        filter_parts.append(f"[0:v]{','.join(v_ops)}[clipv]")
        filter_parts.append(
            f"color=c={hex_bg}:s={W}x{H}:r={FPS}:d={out_dur:.3f},format=yuv420p[canvas]"
        )
        filter_parts.append(f"[canvas][clipv]overlay={vx0}:{vy0}:shortest=1[placed]")
        filter_parts.append("[placed][1:v]overlay=0:0:eof_action=repeat[vout]")
    else:
        filter_parts.append(f"[0:v]{','.join(v_ops)}[clipv]")
        filter_parts.append("[clipv][1:v]overlay=0:0:eof_action=repeat[vout]")

    # Audio chain
    a_out_label = "aout"
    if ext_audio_path is not None:
        filter_parts.append(
            f"[2:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
            f"apad=whole_dur={out_dur:.3f},atrim=duration={out_dur:.3f},asetpts=PTS-STARTPTS[{a_out_label}]"
        )
    elif use_clip_audio:
        a_ops = [f"aresample={SAMPLE_RATE}", "aformat=channel_layouts=stereo"]
        if trim_end is not None and speed_fit == "loop":
            a_ops.append(f"atrim=duration={usable_src:.3f},asetpts=PTS-STARTPTS")
            a_ops.append("aloop=loop=-1:size=2147483647")
        elif speed_fit == "stretch" and abs(out_dur - usable_src) > 0.02:
            speed_ratio = usable_src / out_dur
            a_ops.append(build_atempo_chain(speed_ratio))
        if out_dur > usable_src + 0.02 or speed_fit != "stretch":
            a_ops.append(f"apad=whole_dur={out_dur:.3f}")
        a_ops.append(f"atrim=duration={out_dur:.3f},asetpts=PTS-STARTPTS")
        filter_parts.append(f"[0:a]{','.join(a_ops)}[{a_out_label}]")
    else:
        filter_parts.append(
            f"[2:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
            f"atrim=duration={out_dur:.3f},asetpts=PTS-STARTPTS[{a_out_label}]"
        )

    raw_seg = tmp_dir / f"{seg_id}_nosub.mp4" if subtitles else out_mp4
    run_ffmpeg(
        [
            *inputs,
            "-filter_complex", ";".join(filter_parts),
            "-map", "[vout]",
            "-map", f"[{a_out_label}]",
            "-t", f"{out_dur:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2",
            "-movflags", "+faststart",
            str(raw_seg),
        ],
        dry_run=dry_run,
        label=f"render segment {seg_id} ({frame_mode}, {out_dur:.2f}s)",
    )

    if subtitles:
        apply_subtitles_to_video(
            raw_seg,
            out_mp4,
            subtitles,
            out_dur,
            tmp_dir,
            seg_id,
            dry_run=dry_run,
        )
        if not dry_run and not (out_mp4.exists()):
            # No active subtitles overlapped this segment
            shutil.copy2(raw_seg, out_mp4)

    return out_dur


def extract_poster(video_path: Path, poster_path: Path, poster_sec: float, total_dur: float, *, dry_run: bool = False) -> None:
    t = max(0.0, min(poster_sec, max(0.0, total_dur - 0.1)))
    run_ffmpeg(
        ["-ss", f"{t:.3f}", "-i", str(video_path), "-frames:v", "1", "-q:v", "2", str(poster_path)],
        dry_run=dry_run,
        label=f"extract poster @ {t:.2f}s",
    )


def scaffold_template(video_dir: Path, mode: str, force: bool = False) -> None:
    flow_dir = video_dir / "flow"
    clips_dir = flow_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    gitkeep = clips_dir / ".gitkeep"
    if not gitkeep.exists():
        gitkeep.write_text("", encoding="utf-8")

    slug = video_dir.name
    if mode == "hybrid":
        dist_dir = video_dir / "dist"
        base_mp4 = "dist/base-vertical.mp4"
        base_bgm = ""
        if dist_dir.exists():
            cands = sorted(p.name for p in dist_dir.glob("*.mp4") if "bgm-only" not in p.stem and not p.stem.endswith("-flow"))
            bgm_cands = sorted(p.name for p in dist_dir.glob("*-bgm-only.mp4") if not p.stem.endswith("-flow-bgm-only"))
            if cands:
                base_mp4 = f"dist/{cands[0]}"
            if bgm_cands:
                base_bgm = f"dist/{bgm_cands[0]}"

        manifest = {
            "mode": "hybrid",
            "base_video": base_mp4,
            "base_bgm_video": base_bgm,
            "output_stem": f"{slug}-flow",
            "crossfade_sec": 0.35,
            "poster_sec": 1.2,
            "subtitles_file": "",
            "disclaimer": DEFAULT_DISCLAIMER,
            "slots": [
                {
                    "id": "S01_hook",
                    "action": "prepend",
                    "clip": "flow/clips/S01_hook.mp4",
                    "duration": 5.0,
                    "speed_fit": "trim",
                    "frame": "full",
                    "audio": "silent",
                    "show_badge": True,
                    "tag": "开场引子",
                    "page_label": "00 / FLOW",
                    "title": "",
                    "highlight": "",
                    "subtitle": "",
                },
                {
                    "id": "S02_broll",
                    "action": "replace_range",
                    "start": 2.0,
                    "end": 7.0,
                    "clip": "flow/clips/S02_broll.mp4",
                    "speed_fit": "loop",
                    "frame": "notebook",
                    "tag": "市场直觉",
                    "page_label": "01 / 07",
                    "title": "这一年，我们都坐了过山车",
                    "highlight": "过山车",
                    "subtitle": "情绪起伏越大，越需要慢下来",
                    "render_subtitles": True,
                },
            ],
        }
    else:
        manifest = {
            "mode": "standalone",
            "output_stem": f"{slug}-flow",
            "crossfade_sec": 0.35,
            "poster_sec": 1.2,
            "audio_mode": "native",
            "audio_file": "",
            "bgm_audio_file": "",
            "subtitles_file": "",
            "disclaimer": DEFAULT_DISCLAIMER,
            "shots": [
                {
                    "id": "S01_hook",
                    "clip": "flow/clips/S01_hook.mp4",
                    "frame": "notebook",
                    "trim_start": 0.0,
                    "trim_end": None,
                    "duration": None,
                    "speed_fit": "trim",
                    "tag": "开场故事",
                    "page_label": "01 / 02",
                    "title": "市场像过山车？",
                    "highlight": "过山车",
                    "subtitle": "坐稳 80 号慢巴士，慢慢看懂",
                },
                {
                    "id": "S02_tea",
                    "clip": "flow/clips/S02_tea.mp4",
                    "frame": "full",
                    "trim_start": 0.0,
                    "trim_end": None,
                    "duration": None,
                    "speed_fit": "trim",
                    "show_badge": True,
                    "tag": "阿慢车长",
                },
            ],
        }

    manifest_path = flow_dir / "manifest.json"
    if manifest_path.exists() and not force:
        print(f"Skip existing {manifest_path} (use --force to overwrite)")
    else:
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Created -> {manifest_path}")

    storyboard_path = flow_dir / "storyboard.md"
    storyboard_content = f"""# Flow Production Plan: {slug}

- **Project Name**: `80号慢巴士 · FundNotes`
- **Aspect Ratio**: `9:16`
- **Composition Mode**: `{mode}`
- **Default Video Model**: `Omni 1.2 Flash` (draft `360p, 4s` / final `720p, 6s`, `x1`)
- **Default Image Model**: `Nano Banana 2.1` (`Thinking: Medium`, 0 credits)
- **Autonomy Mode**: `checkpoint`（生成前确认实时扣点数）
- **Download Tier**: `1080p Upscaled` (0 credits) 或 `720p Original size` (0 credits)

## Ingredients（常驻项目一次性上传，后续期数复用）

| Handle | Category | Source | Local Path |
| :--- | :--- | :--- | :--- |
| `@slow_bus` | Uploads / Images | upload | `assets/mascot/bus_hero.png` |
| `@aman_tea` | Uploads / Images | upload | `assets/mascot/sloth_tea_calm.png` |
| `@aman_guide` | Uploads / Images | upload | `assets/mascot/sloth_ticket_guide.png` |
| `@aman_point` | Uploads / Images | upload | `assets/mascot/sloth_pointing.png` |

## Shot List（参考 `.agents/skills/fundnotes-flow-video/references/prompt-templates.md`）

### S01_hook — 80号慢巴士开场钩子
- **Video Type**: Ingredients
- **Ingredients / Frames**: `@slow_bus`
- **Model**: Omni 1.2 Flash (720p, 5s, x1)
- **Target File**: `flow/clips/S01_hook.mp4`
- **Status**: pending
- **Prompt**: （在此填入模板 1 提示词，注意严禁文字/数字/图表/Logo/配音）
- **Audio**: soft ambient breeze and muffled tire hum (no dialogue, no music)

### S02_broll — 阿慢车长淡定喝茶看波动
- **Video Type**: Ingredients
- **Ingredients / Frames**: `@aman_tea`
- **Model**: Omni 1.2 Flash (720p, 5s, x1)
- **Target File**: `flow/clips/S02_broll.mp4`
- **Status**: pending
- **Prompt**: （在此填入模板 2 提示词，注意严禁文字/数字/图表/Logo/配音）
- **Audio**: soft warm ceramic clink and distant rain (no dialogue, no music)
"""
    if storyboard_path.exists() and not force:
        print(f"Skip existing {storyboard_path} (use --force to overwrite)")
    else:
        storyboard_path.write_text(storyboard_content, encoding="utf-8")
        print(f"Created -> {storyboard_path}")

    print(f"Initialized Flow directory at {flow_dir}")


def _check_aspect_ratio(label: str, info: MediaInfo, frame_mode: str, warnings: list[str]) -> None:
    if info.width <= 0 or info.height <= 0:
        return
    src_ar = info.width / info.height
    target_ar = (952 / 1120) if frame_mode == "notebook" else (W / H)
    crop_ratio = max(src_ar / target_ar, target_ar / src_ar)
    if crop_ratio > 1.65:
        hint = "建议在 Flow 中改选 9:16 生成。" if src_ar > 0.95 else "请确认关键主体位于画面中央。"
        warnings.append(
            f"[{label}] 画幅比例差异较大：{info.width}×{info.height} (AR={src_ar:.2f}) "
            f"放入 {frame_mode} 视口 (AR={target_ar:.2f}) 将裁剪较多画面，{hint}"
        )


def _check_text_compliance(label: str, text: str, warnings: list[str]) -> None:
    if not text:
        return
    hits = find_forbidden_terms(text)
    if hits:
        warnings.append(f"[{label}] 含小红书限流/违规词 {hits}：{text}")


def _resolve_subtitles_for_manifest(video_dir: Path, manifest: dict[str, Any]) -> tuple[Path | None, list[dict[str, Any]]]:
    inline = manifest.get("subtitles")
    if isinstance(inline, list) and inline:
        return None, load_subtitles(None, inline_subs=inline)

    raw_file = str(manifest.get("subtitles_file") or "").strip()
    if raw_file:
        p = resolve_path(video_dir, raw_file)
        if not p.exists():
            raise FileNotFoundError(f"Configured subtitles_file not found: {p}")
        return p, load_subtitles(p)

    # Auto-detect repo conventions
    for cand in (video_dir / "data" / "timeline.json", video_dir / "dist" / "subtitles.srt"):
        if cand.exists():
            return cand, load_subtitles(cand)
    return None, []


def validate_manifest(video_dir: Path, manifest: dict[str, Any]) -> tuple[list[str], list[str], dict[str, Any]]:
    errors: list[str] = []
    warnings: list[str] = []
    ctx: dict[str, Any] = {"clips": {}, "base_info": None, "base_bgm_info": None, "subtitles": [], "sub_path": None}

    ok_tools, missing = check_media_tools()
    if not ok_tools:
        errors.append(f"缺少依赖工具 {missing}。\n{ffmpeg_install_hint()}")
        return errors, warnings, ctx

    for fp in (FONT_REG_PATH, FONT_BOLD_PATH):
        if not fp.exists():
            errors.append(f"缺少内置字体文件：{fp}")

    mode = str(manifest.get("mode") or "").strip().lower()
    if mode not in ("hybrid", "standalone"):
        errors.append(f"manifest.mode 必须为 'hybrid' 或 'standalone'，当前值：{mode!r}")
        return errors, warnings, ctx

    disclaimer = str(manifest.get("disclaimer", DEFAULT_DISCLAIMER))
    _check_text_compliance("disclaimer", disclaimer, warnings)

    try:
        sub_path, subs = _resolve_subtitles_for_manifest(video_dir, manifest)
        ctx["sub_path"] = sub_path
        ctx["subtitles"] = subs
        for i, s in enumerate(subs, start=1):
            _check_text_compliance(f"subtitle#{i}", s["text"], warnings)
    except Exception as exc:
        errors.append(str(exc))

    if mode == "standalone":
        shots = manifest.get("shots")
        if not isinstance(shots, list) or not shots:
            errors.append("standalone 模式下 manifest.shots 必须为非空数组")
            return errors, warnings, ctx
        audio_mode = str(manifest.get("audio_mode") or "native").strip()
        if audio_mode not in ("native", "dual_masters", "file", "silent"):
            errors.append(f"audio_mode 无效：{audio_mode!r}（支持 native / dual_masters / file / silent）")
        if audio_mode == "file":
            af = str(manifest.get("audio_file") or "").strip()
            if not af or not resolve_path(video_dir, af).exists():
                errors.append(f"audio_mode='file' 但未找到 audio_file：{af!r}")
        if audio_mode == "dual_masters":
            vf = str(manifest.get("audio_file") or "audio/master_voice_bgm.m4a").strip()
            bf = str(manifest.get("bgm_audio_file") or "audio/master_bgm_only.m4a").strip()
            if not resolve_path(video_dir, vf).exists():
                errors.append(f"dual_masters 缺少主音轨：{vf}")
            if not resolve_path(video_dir, bf).exists():
                errors.append(f"dual_masters 缺少纯音乐音轨：{bf}")

        for idx, shot in enumerate(shots):
            sid = str(shot.get("id") or f"S{idx + 1:02d}")
            clip_raw = str(shot.get("clip") or "").strip()
            if not clip_raw:
                errors.append(f"[{sid}] 缺少 clip 路径")
                continue
            clip_path = resolve_path(video_dir, clip_raw)
            if not clip_path.exists():
                errors.append(f"[{sid}] 未找到素材文件：{clip_path}")
                continue
            try:
                info = probe_media(clip_path)
            except Exception as exc:
                errors.append(f"[{sid}] ffprobe 读取失败：{exc}")
                continue
            ctx["clips"][sid] = info
            frame_mode = str(shot.get("frame") or "notebook")
            _check_aspect_ratio(sid, info, frame_mode, warnings)
            trim_start = float(shot.get("trim_start") or 0.0)
            trim_end = float(shot["trim_end"]) if shot.get("trim_end") is not None else None
            if trim_end is not None and trim_end <= trim_start:
                errors.append(f"[{sid}] trim_end ({trim_end}) 必须大于 trim_start ({trim_start})")
            usable = (trim_end - trim_start) if trim_end is not None else (info.duration - trim_start)
            req_dur = float(shot["duration"]) if shot.get("duration") is not None else None
            if req_dur is not None and req_dur > usable + 0.05 and str(shot.get("speed_fit") or "trim") == "trim":
                warnings.append(f"[{sid}] 素材可用时长 {usable:.2f}s 短于目标 {req_dur:.2f}s，将静帧补齐末尾（可改用 loop 或 stretch）。")
            if audio_mode == "native" and not info.has_audio:
                warnings.append(f"[{sid}] 素材无音轨，合成时将自动补静音轨（anullsrc）。")
            for fld in ("tag", "title", "subtitle"):
                _check_text_compliance(f"{sid}.{fld}", str(shot.get(fld) or ""), warnings)

    else:  # hybrid
        base_raw = str(manifest.get("base_video") or "").strip()
        if not base_raw:
            errors.append("hybrid 模式下必须指定 base_video")
            return errors, warnings, ctx
        base_path = resolve_path(video_dir, base_raw)
        if not base_path.exists():
            errors.append(f"未找到基础视频 base_video：{base_path}")
            return errors, warnings, ctx
        try:
            base_info = probe_media(base_path)
            ctx["base_info"] = base_info
        except Exception as exc:
            errors.append(f"base_video ffprobe 失败：{exc}")
            return errors, warnings, ctx

        bgm_raw = str(manifest.get("base_bgm_video") or "").strip()
        if bgm_raw:
            bgm_path = resolve_path(video_dir, bgm_raw)
            if not bgm_path.exists():
                warnings.append(f"未找到 base_bgm_video ({bgm_path})，将跳过纯音乐版输出。")
            else:
                ctx["base_bgm_info"] = probe_media(bgm_path)

        slots = manifest.get("slots")
        if not isinstance(slots, list) or not slots:
            errors.append("hybrid 模式下 manifest.slots 必须为非空数组")
            return errors, warnings, ctx

        replace_ranges: list[tuple[float, float, str]] = []
        for idx, slot in enumerate(slots):
            sid = str(slot.get("id") or f"slot_{idx + 1:02d}")
            action = str(slot.get("action") or "").strip()
            if action not in ("replace_range", "prepend", "append"):
                errors.append(f"[{sid}] action 无效：{action!r}（支持 replace_range / prepend / append）")
                continue
            clip_raw = str(slot.get("clip") or "").strip()
            if not clip_raw:
                errors.append(f"[{sid}] 缺少 clip 路径")
                continue
            clip_path = resolve_path(video_dir, clip_raw)
            if not clip_path.exists():
                errors.append(f"[{sid}] 未找到素材文件：{clip_path}")
                continue
            try:
                info = probe_media(clip_path)
            except Exception as exc:
                errors.append(f"[{sid}] ffprobe 读取失败：{exc}")
                continue
            ctx["clips"][sid] = info
            frame_mode = str(slot.get("frame") or "notebook")
            _check_aspect_ratio(sid, info, frame_mode, warnings)

            if action == "replace_range":
                if slot.get("start") is None or slot.get("end") is None:
                    errors.append(f"[{sid}] replace_range 必须指定 start 和 end")
                    continue
                st, en = float(slot["start"]), float(slot["end"])
                if not (0.0 <= st < en <= base_info.duration + 0.05):
                    errors.append(f"[{sid}] 替换区间 [{st:.2f}, {en:.2f}] 超出基础视频时长 [0, {base_info.duration:.2f}]")
                en_clamped = min(en, base_info.duration)
                replace_ranges.append((st, en_clamped, sid))
                slot_dur = en_clamped - st
                if slot_dur > info.duration + 0.05 and str(slot.get("speed_fit") or "trim") == "trim":
                    warnings.append(f"[{sid}] 素材时长 {info.duration:.2f}s 短于区间 {slot_dur:.2f}s，将静帧补齐末尾。")
            else:
                req_dur = float(slot["duration"]) if slot.get("duration") is not None else info.duration
                if req_dur <= 0.1:
                    errors.append(f"[{sid}] duration 必须 > 0.1s")
                audio_cfg = str(slot.get("audio") or "native").strip()
                if audio_cfg == "native" and not info.has_audio:
                    warnings.append(f"[{sid}] prepend/append 素材无音轨，将自动补静音轨。")
                elif audio_cfg not in ("native", "silent") and not resolve_path(video_dir, audio_cfg).exists():
                    errors.append(f"[{sid}] 指定的音轨文件不存在：{audio_cfg}")

            for fld in ("tag", "title", "subtitle"):
                _check_text_compliance(f"{sid}.{fld}", str(slot.get(fld) or ""), warnings)

        replace_ranges.sort(key=lambda r: (r[0], r[1]))
        for i in range(1, len(replace_ranges)):
            prev_s, prev_e, prev_id = replace_ranges[i - 1]
            cur_s, cur_e, cur_id = replace_ranges[i]
            if cur_s < prev_e - 1e-3:
                errors.append(f"replace_range 区间重叠：{prev_id} [{prev_s:.2f}, {prev_e:.2f}] 与 {cur_id} [{cur_s:.2f}, {cur_e:.2f}]")

    return errors, warnings, ctx


def print_plan(manifest: dict[str, Any], ctx: dict[str, Any]) -> None:
    mode = str(manifest["mode"]).lower()
    print(f"\n=== Flow 合成时间线预览 ({mode}) ===")
    if ctx.get("sub_path"):
        print(f"字幕源: {ctx['sub_path']} ({len(ctx['subtitles'])} 条)")
    elif ctx.get("subtitles"):
        print(f"字幕源: inline ({len(ctx['subtitles'])} 条)")
    else:
        print("字幕源: 无")

    if mode == "standalone":
        shots = manifest["shots"]
        durs: list[float] = []
        for idx, shot in enumerate(shots):
            sid = str(shot.get("id") or f"S{idx + 1:02d}")
            info: MediaInfo = ctx["clips"][sid]
            ts = float(shot.get("trim_start") or 0.0)
            te = float(shot["trim_end"]) if shot.get("trim_end") is not None else info.duration
            d = float(shot["duration"]) if shot.get("duration") is not None else max(0.1, te - ts)
            durs.append(d)
            print(f"  - {sid}: {d:.2f}s | frame={shot.get('frame', 'notebook')} | src={info.width}×{info.height} ({info.duration:.2f}s) | audio={'yes' if info.has_audio else 'no'}")
        cf = float(manifest.get("crossfade_sec", DEFAULT_CROSSFADE))
        if len(durs) > 1:
            cf = max(0.0, min(cf, min(durs) * 0.4))
            total = sum(durs) - (len(durs) - 1) * cf
        else:
            cf = 0.0
            total = durs[0]
        print(f"转场: xfade={cf:.2f}s | 预计总时长: {total:.2f}s")
    else:
        base_info: MediaInfo = ctx["base_info"]
        print(f"基础视频: {base_info.path.name} ({base_info.width}×{base_info.height} @ {base_info.fps:.2f}fps, {base_info.duration:.2f}s, audio={'yes' if base_info.has_audio else 'no'})")
        if ctx.get("base_bgm_info"):
            print(f"纯音乐版基础视频: {ctx['base_bgm_info'].path.name}")
        pre_dur = 0.0
        app_dur = 0.0
        for idx, slot in enumerate(manifest["slots"]):
            sid = str(slot.get("id") or f"slot_{idx + 1:02d}")
            info = ctx["clips"][sid]
            act = slot["action"]
            if act == "replace_range":
                st, en = float(slot["start"]), min(float(slot["end"]), base_info.duration)
                print(f"  - [replace] {sid}: {st:.2f}s → {en:.2f}s ({en - st:.2f}s) | frame={slot.get('frame', 'notebook')} | fit={slot.get('speed_fit', 'trim')}")
            else:
                d = float(slot["duration"]) if slot.get("duration") is not None else info.duration
                if act == "prepend":
                    pre_dur += d
                else:
                    app_dur += d
                print(f"  - [{act}] {sid}: {d:.2f}s | frame={slot.get('frame', 'notebook')} | audio={slot.get('audio', 'native')}")
        print(f"预计成片总时长: {base_info.duration + pre_dur + app_dur:.2f}s（prepend +{pre_dur:.2f}s, append +{app_dur:.2f}s）")


def compose_standalone(
    video_dir: Path,
    manifest: dict[str, Any],
    ctx: dict[str, Any],
    tmp_dir: Path,
    *,
    dry_run: bool = False,
) -> list[Path]:
    dist_dir = video_dir / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    output_stem = str(manifest.get("output_stem") or f"{video_dir.name}-flow").strip()
    disclaimer = str(manifest.get("disclaimer", DEFAULT_DISCLAIMER))
    audio_mode = str(manifest.get("audio_mode") or "native").strip()
    poster_sec = float(manifest.get("poster_sec", DEFAULT_POSTER_SEC))

    shots = manifest["shots"]
    seg_paths: list[Path] = []
    seg_durs: list[float] = []
    for idx, shot in enumerate(shots):
        sid = str(shot.get("id") or f"S{idx + 1:02d}")
        info: MediaInfo = ctx["clips"][sid]
        seg_mp4 = tmp_dir / f"seg_{idx:02d}_{sid}.mp4"
        dur = render_styled_segment(
            clip_path=info.path,
            clip_info=info,
            out_mp4=seg_mp4,
            tmp_dir=tmp_dir,
            seg_id=sid,
            frame_mode=str(shot.get("frame") or "notebook"),
            trim_start=float(shot.get("trim_start") or 0.0),
            trim_end=float(shot["trim_end"]) if shot.get("trim_end") is not None else None,
            target_duration=float(shot["duration"]) if shot.get("duration") is not None else None,
            speed_fit=str(shot.get("speed_fit") or "trim"),
            audio_source="native" if audio_mode == "native" else "silent",
            video_dir=video_dir,
            tag=str(shot.get("tag") or ""),
            page_label=str(shot.get("page_label") or f"{idx + 1:02d} / {len(shots):02d}"),
            title=str(shot.get("title") or ""),
            highlight=str(shot.get("highlight") or ""),
            subtitle=str(shot.get("subtitle") or ""),
            show_badge=bool(shot.get("show_badge", True)),
            disclaimer=disclaimer,
            dry_run=dry_run,
        )
        seg_paths.append(seg_mp4)
        seg_durs.append(dur)

    # Join with xfade / acrossfade
    joined_mp4 = tmp_dir / "joined.mp4"
    if len(seg_paths) == 1:
        total_dur = seg_durs[0]
        if not dry_run:
            shutil.copy2(seg_paths[0], joined_mp4)
    else:
        c = float(manifest.get("crossfade_sec", DEFAULT_CROSSFADE))
        c = max(0.0, min(c, min(seg_durs) * 0.4))
        total_dur = sum(seg_durs) - (len(seg_durs) - 1) * c
        inputs: list[str] = []
        for p in seg_paths:
            inputs.extend(["-i", str(p)])
        fc: list[str] = []
        if c > 0.01:
            v_prev = "0:v"
            a_prev = "0:a"
            acc = 0.0
            for k in range(len(seg_paths) - 1):
                acc += seg_durs[k]
                offset = acc - (k + 1) * c
                v_next = f"vx{k + 1}"
                a_next = f"ax{k + 1}"
                fc.append(f"[{v_prev}][{k + 1}:v]xfade=transition=fade:duration={c:.3f}:offset={offset:.3f}[{v_next}]")
                fc.append(f"[{a_prev}][{k + 1}:a]acrossfade=d={c:.3f}:c1=tri:c2=tri[{a_next}]")
                v_prev = v_next
                a_prev = a_next
            final_v, final_a = v_prev, a_prev
        else:
            pairs = "".join(f"[{i}:v][{i}:a]" for i in range(len(seg_paths)))
            fc.append(f"{pairs}concat=n={len(seg_paths)}:v=1:a=1[vcat][acat]")
            final_v, final_a = "vcat", "acat"

        run_ffmpeg(
            [
                *inputs,
                "-filter_complex", ";".join(fc),
                "-map", f"[{final_v}]",
                "-map", f"[{final_a}]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-pix_fmt", "yuv420p", "-r", str(FPS),
                "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2",
                "-movflags", "+faststart",
                str(joined_mp4),
            ],
            dry_run=dry_run,
            label=f"xfade {len(seg_paths)} shots (c={c:.2f}s, total={total_dur:.2f}s)",
        )

    # Apply subtitles on final timeline
    subbed_mp4 = apply_subtitles_to_video(
        joined_mp4,
        tmp_dir / "joined_sub.mp4",
        ctx["subtitles"],
        total_dur,
        tmp_dir,
        "standalone",
        dry_run=dry_run,
    )

    outputs: list[Path] = []
    main_out = dist_dir / f"{output_stem}.mp4"
    if audio_mode in ("native", "silent"):
        if dry_run:
            print(f"[dry-run] output -> {main_out}")
        else:
            shutil.copy2(subbed_mp4, main_out)
        outputs.append(main_out)
    elif audio_mode == "file":
        af = resolve_path(video_dir, str(manifest["audio_file"]))
        run_ffmpeg(
            [
                "-i", str(subbed_mp4),
                "-i", str(af),
                "-map", "0:v", "-map", "1:a",
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2",
                "-shortest", "-movflags", "+faststart",
                str(main_out),
            ],
            dry_run=dry_run,
            label=f"mux audio file -> {main_out.name}",
        )
        outputs.append(main_out)
    elif audio_mode == "dual_masters":
        vf = resolve_path(video_dir, str(manifest.get("audio_file") or "audio/master_voice_bgm.m4a"))
        bf = resolve_path(video_dir, str(manifest.get("bgm_audio_file") or "audio/master_bgm_only.m4a"))
        bgm_out = dist_dir / f"{output_stem}-bgm-only.mp4"
        for a_path, out_p in ((vf, main_out), (bf, bgm_out)):
            run_ffmpeg(
                [
                    "-i", str(subbed_mp4),
                    "-i", str(a_path),
                    "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2",
                    "-shortest", "-movflags", "+faststart",
                    str(out_p),
                ],
                dry_run=dry_run,
                label=f"mux master -> {out_p.name}",
            )
            outputs.append(out_p)

    extract_poster(main_out, dist_dir / "poster.jpg", poster_sec, total_dur, dry_run=dry_run)
    return outputs


def _build_audio_concat_and_mux(
    *,
    video_src: Path,
    audio_segments: list[tuple[Path, float]],
    out_mp4: Path,
    tmp_dir: Path,
    label: str,
    dry_run: bool = False,
) -> None:
    """Concatenate audio tracks from given media files (generating silence if missing) and mux with video_src."""
    inputs = ["-i", str(video_src)]
    fc: list[str] = []
    a_labels: list[str] = []
    for idx, (seg_path, seg_dur) in enumerate(audio_segments, start=1):
        if dry_run or has_audio_stream(seg_path):
            inputs.extend(["-i", str(seg_path)])
            fc.append(
                f"[{idx}:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
                f"apad=whole_dur={seg_dur:.3f},atrim=duration={seg_dur:.3f},asetpts=PTS-STARTPTS[ac{idx}]"
            )
        else:
            inputs.extend([
                "-f", "lavfi",
                "-t", f"{seg_dur:.3f}",
                "-i", f"anullsrc=channel_layout=stereo:sample_rate={SAMPLE_RATE}",
            ])
            fc.append(f"[{idx}:a]atrim=duration={seg_dur:.3f},asetpts=PTS-STARTPTS[ac{idx}]")
        a_labels.append(f"[ac{idx}]")

    fc.append(f"{''.join(a_labels)}concat=n={len(a_labels)}:v=0:a=1[aout]")
    run_ffmpeg(
        [
            *inputs,
            "-filter_complex", ";".join(fc),
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2",
            "-shortest", "-movflags", "+faststart",
            str(out_mp4),
        ],
        dry_run=dry_run,
        label=label,
    )


def compose_hybrid(
    video_dir: Path,
    manifest: dict[str, Any],
    ctx: dict[str, Any],
    tmp_dir: Path,
    *,
    dry_run: bool = False,
) -> list[Path]:
    dist_dir = video_dir / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    base_info: MediaInfo = ctx["base_info"]
    base_bgm_info: MediaInfo | None = ctx.get("base_bgm_info")
    disclaimer = str(manifest.get("disclaimer", DEFAULT_DISCLAIMER))
    poster_sec = float(manifest.get("poster_sec", DEFAULT_POSTER_SEC))

    default_stem = f"{base_info.path.stem}-flow"
    output_stem = str(manifest.get("output_stem") or default_stem).strip()

    slots = manifest["slots"]
    replace_slots = sorted(
        [s for s in slots if s["action"] == "replace_range"],
        key=lambda s: (float(s["start"]), float(s["end"])),
    )
    prepend_slots = [s for s in slots if s["action"] == "prepend"]
    append_slots = [s for s in slots if s["action"] == "append"]

    # Step 1: Apply replace_range slots on base_video (video-only concat + copy original audio)
    replaced_main = tmp_dir / "base_replaced.mp4"
    if not replace_slots:
        if not dry_run:
            shutil.copy2(base_info.path, replaced_main)
    else:
        pieces: list[tuple[str, float, float, Path | None]] = []
        cursor = 0.0
        for idx, slot in enumerate(replace_slots):
            sid = str(slot.get("id") or f"rep_{idx + 1:02d}")
            st = max(0.0, float(slot["start"]))
            en = min(base_info.duration, float(slot["end"]))
            if st - cursor > 0.02:
                pieces.append(("base", cursor, st, None))

            slot_dur = en - st
            info: MediaInfo = ctx["clips"][sid]
            local_subs: list[dict[str, Any]] = []
            if slot.get("render_subtitles", True):
                for s in ctx["subtitles"]:
                    if s["end"] > st and s["start"] < en:
                        local_subs.append({
                            "text": s["text"],
                            "start": max(0.0, s["start"] - st),
                            "end": min(slot_dur, s["end"] - st),
                        })

            progress_val = ((st + en) * 0.5) / max(base_info.duration, 0.01)
            rep_seg = tmp_dir / f"rep_{idx:02d}_{sid}.mp4"
            render_styled_segment(
                clip_path=info.path,
                clip_info=info,
                out_mp4=rep_seg,
                tmp_dir=tmp_dir,
                seg_id=sid,
                frame_mode=str(slot.get("frame") or "notebook"),
                trim_start=float(slot.get("trim_start") or 0.0),
                trim_end=float(slot["trim_end"]) if slot.get("trim_end") is not None else None,
                target_duration=slot_dur,
                speed_fit=str(slot.get("speed_fit") or "trim"),
                audio_source="silent",
                video_dir=video_dir,
                tag=str(slot.get("tag") or ""),
                page_label=str(slot.get("page_label") or "FLOW"),
                title=str(slot.get("title") or ""),
                highlight=str(slot.get("highlight") or ""),
                subtitle=str(slot.get("subtitle") or ""),
                show_badge=bool(slot.get("show_badge", True)),
                disclaimer=disclaimer,
                progress=progress_val,
                subtitles=local_subs,
                dry_run=dry_run,
            )
            pieces.append(("flow", st, en, rep_seg))
            cursor = en

        if base_info.duration - cursor > 0.02:
            pieces.append(("base", cursor, base_info.duration, None))

        inputs = ["-i", str(base_info.path)]
        fc: list[str] = []
        v_labels: list[str] = []
        next_idx = 1
        for p_idx, (kind, st, en, flow_path) in enumerate(pieces):
            lbl = f"vp{p_idx}"
            if kind == "base":
                fc.append(
                    f"[0:v]trim=start={st:.3f}:end={en:.3f},setpts=PTS-STARTPTS,"
                    f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                    f"fps={FPS},setsar=1,format=yuv420p[{lbl}]"
                )
            else:
                assert flow_path is not None
                inputs.extend(["-i", str(flow_path)])
                fc.append(
                    f"[{next_idx}:v]trim=duration={en - st:.3f},setpts=PTS-STARTPTS,"
                    f"fps={FPS},setsar=1,format=yuv420p[{lbl}]"
                )
                next_idx += 1
            v_labels.append(f"[{lbl}]")

        fc.append(f"{''.join(v_labels)}concat=n={len(v_labels)}:v=1:a=0[vout]")
        run_ffmpeg(
            [
                *inputs,
                "-filter_complex", ";".join(fc),
                "-map", "[vout]",
                "-map", "0:a?",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-pix_fmt", "yuv420p", "-r", str(FPS),
                "-c:a", "copy",
                "-movflags", "+faststart",
                str(replaced_main),
            ],
            dry_run=dry_run,
            label=f"splice {len(replace_slots)} replace_range slot(s) onto base video",
        )

    # Step 2: Render prepend & append slots
    prepend_rendered: list[tuple[Path, float]] = []
    for idx, slot in enumerate(prepend_slots):
        sid = str(slot.get("id") or f"pre_{idx + 1:02d}")
        info = ctx["clips"][sid]
        seg_mp4 = tmp_dir / f"pre_{idx:02d}_{sid}.mp4"
        dur = render_styled_segment(
            clip_path=info.path,
            clip_info=info,
            out_mp4=seg_mp4,
            tmp_dir=tmp_dir,
            seg_id=sid,
            frame_mode=str(slot.get("frame") or "full"),
            trim_start=float(slot.get("trim_start") or 0.0),
            trim_end=float(slot["trim_end"]) if slot.get("trim_end") is not None else None,
            target_duration=float(slot["duration"]) if slot.get("duration") is not None else None,
            speed_fit=str(slot.get("speed_fit") or "trim"),
            audio_source=str(slot.get("audio") or "native"),
            video_dir=video_dir,
            tag=str(slot.get("tag") or ""),
            page_label=str(slot.get("page_label") or "INTRO"),
            title=str(slot.get("title") or ""),
            highlight=str(slot.get("highlight") or ""),
            subtitle=str(slot.get("subtitle") or ""),
            show_badge=bool(slot.get("show_badge", True)),
            disclaimer=disclaimer,
            dry_run=dry_run,
        )
        prepend_rendered.append((seg_mp4, dur))

    append_rendered: list[tuple[Path, float]] = []
    for idx, slot in enumerate(append_slots):
        sid = str(slot.get("id") or f"app_{idx + 1:02d}")
        info = ctx["clips"][sid]
        seg_mp4 = tmp_dir / f"app_{idx:02d}_{sid}.mp4"
        dur = render_styled_segment(
            clip_path=info.path,
            clip_info=info,
            out_mp4=seg_mp4,
            tmp_dir=tmp_dir,
            seg_id=sid,
            frame_mode=str(slot.get("frame") or "full"),
            trim_start=float(slot.get("trim_start") or 0.0),
            trim_end=float(slot["trim_end"]) if slot.get("trim_end") is not None else None,
            target_duration=float(slot["duration"]) if slot.get("duration") is not None else None,
            speed_fit=str(slot.get("speed_fit") or "trim"),
            audio_source=str(slot.get("audio") or "native"),
            video_dir=video_dir,
            tag=str(slot.get("tag") or ""),
            page_label=str(slot.get("page_label") or "OUTRO"),
            title=str(slot.get("title") or ""),
            highlight=str(slot.get("highlight") or ""),
            subtitle=str(slot.get("subtitle") or ""),
            show_badge=bool(slot.get("show_badge", True)),
            disclaimer=disclaimer,
            dry_run=dry_run,
        )
        append_rendered.append((seg_mp4, dur))

    main_out = dist_dir / f"{output_stem}.mp4"
    outputs: list[Path] = []
    total_dur = base_info.duration + sum(d for _, d in prepend_rendered) + sum(d for _, d in append_rendered)

    if not prepend_rendered and not append_rendered:
        if dry_run:
            print(f"[dry-run] output -> {main_out}")
        else:
            shutil.copy2(replaced_main, main_out)
    else:
        ordered = [*prepend_rendered, (replaced_main, base_info.duration), *append_rendered]
        # Clean input-index tracking for concat (handles missing audio safely)
        inputs = []
        fc = []
        pairs = []
        in_idx = 0
        for idx, (seg_p, seg_d) in enumerate(ordered):
            inputs.extend(["-i", str(seg_p)])
            v_i = in_idx
            in_idx += 1
            fc.append(
                f"[{v_i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                f"fps={FPS},setsar=1,format=yuv420p,setpts=PTS-STARTPTS[cv{idx}]"
            )
            if dry_run or has_audio_stream(seg_p):
                fc.append(
                    f"[{v_i}:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
                    f"apad=whole_dur={seg_d:.3f},atrim=duration={seg_d:.3f},asetpts=PTS-STARTPTS[ca{idx}]"
                )
            else:
                inputs.extend([
                    "-f", "lavfi",
                    "-t", f"{seg_d:.3f}",
                    "-i", f"anullsrc=channel_layout=stereo:sample_rate={SAMPLE_RATE}",
                ])
                a_i = in_idx
                in_idx += 1
                fc.append(f"[{a_i}:a]atrim=duration={seg_d:.3f},asetpts=PTS-STARTPTS[ca{idx}]")
            pairs.append(f"[cv{idx}][ca{idx}]")

        fc.append(f"{''.join(pairs)}concat=n={len(ordered)}:v=1:a=1[vout][aout]")
        run_ffmpeg(
            [
                *inputs,
                "-filter_complex", ";".join(fc),
                "-map", "[vout]", "-map", "[aout]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-pix_fmt", "yuv420p", "-r", str(FPS),
                "-c:a", "aac", "-b:a", "192k", "-ar", str(SAMPLE_RATE), "-ac", "2",
                "-movflags", "+faststart",
                str(main_out),
            ],
            dry_run=dry_run,
            label=f"concat prepend({len(prepend_rendered)}) + main + append({len(append_rendered)})",
        )
    outputs.append(main_out)

    # Optional BGM-only master
    if base_bgm_info is not None:
        bgm_out = dist_dir / f"{output_stem}-bgm-only.mp4"
        if not prepend_rendered and not append_rendered:
            run_ffmpeg(
                [
                    "-i", str(main_out),
                    "-i", str(base_bgm_info.path),
                    "-map", "0:v", "-map", "1:a?",
                    "-c:v", "copy", "-c:a", "copy",
                    "-shortest", "-movflags", "+faststart",
                    str(bgm_out),
                ],
                dry_run=dry_run,
                label=f"remux bgm-only -> {bgm_out.name}",
            )
        else:
            audio_segs = [*prepend_rendered, (base_bgm_info.path, base_info.duration), *append_rendered]
            _build_audio_concat_and_mux(
                video_src=main_out,
                audio_segments=audio_segs,
                out_mp4=bgm_out,
                tmp_dir=tmp_dir,
                label=f"mux bgm-only master -> {bgm_out.name}",
                dry_run=dry_run,
            )
        outputs.append(bgm_out)

    extract_poster(main_out, dist_dir / "poster.jpg", poster_sec, total_dur, dry_run=dry_run)
    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Composite Google Flow clips into Style C vertical videos for「80号慢巴士」."
    )
    parser.add_argument("video_dir", help="Target video directory (e.g. videos/v03-my-video)")
    parser.add_argument("--init-template", action="store_true", help="Scaffold flow/storyboard.md, manifest.json, clips/")
    parser.add_argument("--mode", choices=("hybrid", "standalone"), default="hybrid", help="Template mode for --init-template")
    parser.add_argument("--force", action="store_true", help="Overwrite existing template files with --init-template")
    parser.add_argument("--validate", action="store_true", help="Validate manifest, media files, compliance, and print timeline")
    parser.add_argument("--dry-run", action="store_true", help="Print ffmpeg commands without rendering")
    parser.add_argument("--update-showcase", action="store_true", help="Run scripts/build_showcase.py after rendering")
    args = parser.parse_args()

    video_dir = Path(args.video_dir).resolve()
    if args.init_template:
        scaffold_template(video_dir, args.mode, force=args.force)
        return 0

    manifest_path = video_dir / "flow" / "manifest.json"
    if not manifest_path.exists():
        print(f"ERROR: 未找到 {manifest_path}。可先运行：\n  python3 scripts/compose_flow_video.py {args.video_dir} --init-template --mode hybrid", file=sys.stderr)
        return 1

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"ERROR: manifest.json 解析失败：{exc}", file=sys.stderr)
        return 1

    errors, warnings, ctx = validate_manifest(video_dir, manifest)
    for w in warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    if errors:
        for e in errors:
            print(f"ERROR: {e}", file=sys.stderr)
        return 1

    print_plan(manifest, ctx)
    if args.validate:
        print("\nValidation PASS.")
        return 0

    mode = str(manifest["mode"]).lower()
    tmp_parent = video_dir / "flow"
    tmp_parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tmp_compose_", dir=str(tmp_parent)) as td:
        tmp_dir = Path(td)
        if mode == "standalone":
            outputs = compose_standalone(video_dir, manifest, ctx, tmp_dir, dry_run=args.dry_run)
        else:
            outputs = compose_hybrid(video_dir, manifest, ctx, tmp_dir, dry_run=args.dry_run)

    print("\n=== 合成完成 ===")
    for out in outputs:
        if args.dry_run or not out.exists():
            print(f"  - {out}")
        else:
            mb = out.stat().st_size / (1024 * 1024)
            print(f"  - {out} ({mb:.2f} MB)")
    poster = video_dir / "dist" / "poster.jpg"
    if poster.exists() or args.dry_run:
        print(f"  - {poster}")

    if args.update_showcase and not args.dry_run:
        showcase_script = REPO_ROOT / "scripts" / "build_showcase.py"
        if showcase_script.exists():
            print("\nRefreshing showcase.html ...")
            subprocess.check_call([sys.executable, str(showcase_script)])
        else:
            print(f"WARNING: {showcase_script} not found, skipping showcase update.", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
