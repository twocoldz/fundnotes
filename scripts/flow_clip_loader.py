#!/usr/bin/env python3
"""
Shared loader, RGBA mascot flood-fill matter, seamless loop blender, and
translucent Style C overlay helpers for reusable Google Flow clips in
`assets/flow/`.

Dependencies: Python stdlib, numpy, Pillow, ffmpeg.
"""

from __future__ import annotations

import atexit
import math
import subprocess
import tempfile
from collections import OrderedDict, deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def _estimate_bg_rgb(arr: np.ndarray, patch: int = 12) -> tuple[int, int, int]:
    """Estimate flat cream background RGB from four outer corner patches."""
    h, w, _ = arr.shape
    ph = min(patch, max(2, h // 8))
    pw = min(patch, max(2, w // 8))
    samples = np.concatenate(
        [
            arr[:ph, :pw].reshape(-1, 3),
            arr[:ph, w - pw :].reshape(-1, 3),
            arr[h - ph :, :pw].reshape(-1, 3),
            arr[h - ph :, w - pw :].reshape(-1, 3),
        ],
        axis=0,
    )
    med = np.median(samples, axis=0)
    return (int(med[0]), int(med[1]), int(med[2]))


def matte_cream_frame(
    rgb_img: Image.Image,
    low_dist: float = 18.0,
    flood_dist: float = 26.0,
    high_dist: float = 38.0,
    fringe_passes: int = 2,
    pad: int = 2,
) -> Image.Image:
    """
    Convert a solid-cream-background mascot frame to a clean transparent RGBA
    image using edge-seeded BFS flood fill + anti-aliased fringe decontamination
    (mirroring `scripts/process_mascot.py`).

    Pads `pad` pixels of background RGB before flood fill so open edges near
    cropping borders flow cleanly without eating interior cream fur/cups/tickets.
    """
    arr = np.array(rgb_img.convert("RGB"), dtype=np.uint8)
    h0, w0, _ = arr.shape
    bg_r, bg_g, bg_b = _estimate_bg_rgb(arr)

    padded = np.full((h0 + pad * 2, w0 + pad * 2, 3), (bg_r, bg_g, bg_b), dtype=np.uint8)
    padded[pad : pad + h0, pad : pad + w0] = arr
    h, w, _ = padded.shape

    diff = padded.astype(np.float32) - np.array([bg_r, bg_g, bg_b], dtype=np.float32)
    dists = np.sqrt(np.sum(diff * diff, axis=2)).ravel().tolist()
    n = w * h

    # 1. Edge-seeded BFS flood fill for connected outer background
    bg_core = bytearray(n)
    q: deque[int] = deque()

    def try_seed(pos: int) -> None:
        if not bg_core[pos] and dists[pos] <= flood_dist:
            bg_core[pos] = 1
            q.append(pos)

    for x in range(w):
        try_seed(x)
        try_seed((h - 1) * w + x)
    for y in range(1, h - 1):
        try_seed(y * w)
        try_seed(y * w + (w - 1))

    while q:
        pos = q.popleft()
        x = pos % w
        if x > 0:
            np_i = pos - 1
            if not bg_core[np_i] and dists[np_i] <= flood_dist:
                bg_core[np_i] = 1
                q.append(np_i)
        if x + 1 < w:
            np_i = pos + 1
            if not bg_core[np_i] and dists[np_i] <= flood_dist:
                bg_core[np_i] = 1
                q.append(np_i)
        if pos >= w:
            np_i = pos - w
            if not bg_core[np_i] and dists[np_i] <= flood_dist:
                bg_core[np_i] = 1
                q.append(np_i)
        if pos + w < n:
            np_i = pos + w
            if not bg_core[np_i] and dists[np_i] <= flood_dist:
                bg_core[np_i] = 1
                q.append(np_i)

    # 2. Expand short anti-aliased fringe band adjacent to outer background
    fringe = bytearray(bg_core)
    frontier = [i for i, v in enumerate(bg_core) if v]
    for _ in range(fringe_passes):
        next_frontier: list[int] = []
        for pos in frontier:
            x = pos % w
            if x > 0:
                np_i = pos - 1
                if not fringe[np_i] and dists[np_i] <= high_dist:
                    fringe[np_i] = 1
                    next_frontier.append(np_i)
            if x + 1 < w:
                np_i = pos + 1
                if not fringe[np_i] and dists[np_i] <= high_dist:
                    fringe[np_i] = 1
                    next_frontier.append(np_i)
            if pos >= w:
                np_i = pos - w
                if not fringe[np_i] and dists[np_i] <= high_dist:
                    fringe[np_i] = 1
                    next_frontier.append(np_i)
            if pos + w < n:
                np_i = pos + w
                if not fringe[np_i] and dists[np_i] <= high_dist:
                    fringe[np_i] = 1
                    next_frontier.append(np_i)
        frontier = next_frontier
        if not frontier:
            break

    # 3. Compute alpha + edge color decontamination (vectorized numpy)
    fringe_arr = np.frombuffer(fringe, dtype=np.uint8).reshape(h, w) == 1
    dist_arr = np.array(dists, dtype=np.float32).reshape(h, w)
    alpha = np.full((h, w), 255, dtype=np.uint8)
    span = max(1.0, high_dist - low_dist)

    zero_mask = fringe_arr & (dist_arr <= low_dist)
    alpha[zero_mask] = 0

    ramp_mask = fringe_arr & (dist_arr > low_dist) & (dist_arr < high_dist)
    out_rgb = padded.astype(np.float32)
    if np.any(ramp_mask):
        t = (dist_arr[ramp_mask] - low_dist) / span
        t = t * t * (3.0 - 2.0 * t)
        a_ramp = np.round(t * 255.0).astype(np.uint8)
        alpha[ramp_mask] = a_ramp
        af = np.maximum(0.2, a_ramp.astype(np.float32) / 255.0)[:, None]
        bg_vec = np.array([bg_r, bg_g, bg_b], dtype=np.float32)
        decontam = (out_rgb[ramp_mask] - (1.0 - af) * bg_vec) / af
        out_rgb[ramp_mask] = np.clip(np.round(decontam), 0.0, 255.0)

    rgba = np.dstack([out_rgb.astype(np.uint8), alpha])
    return Image.fromarray(rgba[pad : pad + h0, pad : pad + w0], mode="RGBA")


def _fit_size(src_w: int, src_h: int, max_w: int, max_h: int) -> tuple[int, int]:
    ratio = min(max_w / src_w, max_h / src_h)
    tw = max(2, int(round(src_w * ratio)))
    th = max(2, int(round(src_h * ratio)))
    return tw, th


def _probe_fps(mp4_path: Path, default_fps: float = 24.0) -> float:
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=r_frame_rate",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(mp4_path),
            ],
            text=True,
        ).strip()
        if "/" in out:
            num, den = out.split("/", 1)
            val = float(num) / max(float(den), 1e-6)
        else:
            val = float(out)
        return val if val > 0 else default_fps
    except Exception:
        return default_fps


def _probe_size(mp4_path: Path) -> tuple[int, int]:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=s=x:p=0",
            str(mp4_path),
        ],
        text=True,
    ).strip()
    w_s, h_s = out.split("x", 1)
    return int(w_s), int(h_s)


class AnimatedMascotLoop:
    """
    Decode a static-camera cream-background Flow mascot clip directly at target
    card size, matte every frame to RGBA with BFS flood fill, and expose a
    seamless forward crossfade loop.
    """

    def __init__(
        self,
        mp4_path: Path,
        crop_box: tuple[int, int, int, int],
        max_w: int,
        max_h: int,
        fade_sec: float = 0.5,
        fps: float | None = None,
        low_dist: float = 18.0,
        flood_dist: float = 26.0,
        high_dist: float = 38.0,
    ) -> None:
        self.mp4_path = Path(mp4_path)
        self.fps = fps if fps is not None else _probe_fps(self.mp4_path)
        x0, y0, x1, y1 = crop_box
        cw, ch = x1 - x0, y1 - y0
        self.width, self.height = _fit_size(cw, ch, max_w, max_h)

        vf = f"crop={cw}:{ch}:{x0}:{y0},scale={self.width}:{self.height}:flags=lanczos"
        raw = subprocess.check_output(
            [
                "ffmpeg", "-v", "error",
                "-i", str(self.mp4_path),
                "-vf", vf,
                "-f", "rawvideo", "-pix_fmt", "rgb24",
                "-",
            ]
        )
        frame_bytes = self.width * self.height * 3
        n_frames = len(raw) // frame_bytes
        if n_frames < 4:
            raise RuntimeError(f"{self.mp4_path.name}: decoded only {n_frames} frames")

        self.frames: list[Image.Image] = []
        for i in range(n_frames):
            chunk = raw[i * frame_bytes : (i + 1) * frame_bytes]
            rgb = Image.frombytes("RGB", (self.width, self.height), chunk)
            self.frames.append(
                matte_cream_frame(
                    rgb,
                    low_dist=low_dist,
                    flood_dist=flood_dist,
                    high_dist=high_dist,
                )
            )

        self.fade_frames = max(2, min(int(round(fade_sec * self.fps)), len(self.frames) // 4))
        self.loop_frames = len(self.frames) - self.fade_frames

    def frame_at(self, t: float) -> Image.Image:
        """Return an RGBA frame using seamless tail-to-head crossfade looping."""
        pos = (max(0.0, t) * self.fps) % self.loop_frames
        idx = int(pos)
        if idx < self.fade_frames:
            alpha = idx / float(self.fade_frames)
            alpha = alpha * alpha * (3.0 - 2.0 * alpha)
            tail = self.frames[self.loop_frames + idx]
            head = self.frames[idx]
            return Image.blend(tail, head, alpha)
        return self.frames[idx]


class FullFrameFlowClip:
    """
    Extract a Flow MP4 clip into temporary JPEG frames with small LRU cache for
    fast random/sequential access at low memory footprint.
    """

    def __init__(
        self,
        mp4_path: Path,
        crop_box: tuple[int, int, int, int] | None = None,
        target_size: tuple[int, int] | None = None,
        max_size: tuple[int, int] | None = None,
        preserve_aspect: bool = True,
        lru_size: int = 6,
    ) -> None:
        if target_size is not None and max_size is not None:
            raise ValueError("Specify at most one of target_size or max_size")

        self.mp4_path = Path(mp4_path)
        self.fps = _probe_fps(self.mp4_path)
        self.lru_size = lru_size
        self._cache: OrderedDict[int, Image.Image] = OrderedDict()
        self._tmpdir = tempfile.TemporaryDirectory(prefix="flow_frames_")
        atexit.register(self.close)

        filters: list[str] = []
        if crop_box is not None:
            x0, y0, x1, y1 = crop_box
            src_w, src_h = x1 - x0, y1 - y0
            filters.append(f"crop={src_w}:{src_h}:{x0}:{y0}")
        else:
            src_w, src_h = _probe_size(self.mp4_path)

        if max_size is not None:
            tw, th = _fit_size(src_w, src_h, max_size[0], max_size[1])
            filters.append(f"scale={tw}:{th}:flags=lanczos")
        elif target_size is not None:
            tw, th = target_size
            if preserve_aspect:
                src_ar = src_w / src_h
                dst_ar = tw / th
                if abs(src_ar / dst_ar - 1.0) > 0.02:
                    raise ValueError(
                        f"{self.mp4_path.name}: aspect ratio mismatch "
                        f"src={src_w}x{src_h} ({src_ar:.4f}) vs target={tw}x{th} ({dst_ar:.4f})"
                    )
            filters.append(f"scale={tw}:{th}:flags=lanczos")

        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(self.mp4_path)]
        if filters:
            cmd += ["-vf", ",".join(filters)]
        cmd += ["-q:v", "2", str(Path(self._tmpdir.name) / "f_%04d.jpg")]
        subprocess.check_call(cmd)

        self.frame_paths = sorted(Path(self._tmpdir.name).glob("f_*.jpg"))
        if not self.frame_paths:
            raise RuntimeError(f"No frames extracted from {self.mp4_path}")
        self.n_frames = len(self.frame_paths)
        self.duration = self.n_frames / max(self.fps, 1e-6)
        with Image.open(self.frame_paths[0]) as first_frame:
            self.width, self.height = first_frame.size

    def _get(self, idx: int) -> Image.Image:
        idx = max(0, min(self.n_frames - 1, idx))
        if idx in self._cache:
            self._cache.move_to_end(idx)
            return self._cache[idx]
        im = Image.open(self.frame_paths[idx]).convert("RGB")
        self._cache[idx] = im
        while len(self._cache) > self.lru_size:
            self._cache.popitem(last=False)
        return im

    def frame_at_time(self, sec: float) -> Image.Image:
        idx = int(round(max(0.0, sec) * self.fps))
        return self._get(idx).copy()

    def frame_at_progress(self, p: float) -> Image.Image:
        p = max(0.0, min(1.0, p))
        idx = int(round(p * (self.n_frames - 1)))
        return self._get(idx).copy()

    def frame_at_loop(self, sec: float, fade_sec: float = 0.5) -> Image.Image:
        fade_frames = max(2, min(int(round(fade_sec * self.fps)), self.n_frames // 4))
        loop_frames = self.n_frames - fade_frames
        pos = (max(0.0, sec) * self.fps) % loop_frames
        idx = int(pos)
        if idx < fade_frames:
            alpha = idx / float(fade_frames)
            alpha = alpha * alpha * (3.0 - 2.0 * alpha)
            return Image.blend(self._get(loop_frames + idx), self._get(idx), alpha)
        return self._get(idx).copy()

    def close(self) -> None:
        try:
            self._tmpdir.cleanup()
        except Exception:
            pass


def draw_translucent_card(
    base: Image.Image,
    box: tuple[int, int, int, int],
    radius: int = 24,
    fill_rgba: tuple[int, int, int, int] = (252, 249, 242, 226),
    outline_rgb: tuple[int, int, int] = (196, 186, 166),
    outline_w: int = 2,
) -> None:
    """Alpha-composite a translucent Style C card strictly within `box`."""
    x0, y0, x1, y1 = box
    cw, ch = x1 - x0, y1 - y0
    if cw <= 0 or ch <= 0:
        return
    overlay = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rounded_rectangle(
        (0, 0, cw - 1, ch - 1),
        radius=radius,
        fill=fill_rgba,
        outline=outline_rgb + (235,),
        width=outline_w,
    )
    patch = base.crop(box).convert("RGBA")
    patch.alpha_composite(overlay)
    base.paste(patch.convert("RGB"), (x0, y0))


def draw_bottom_scrim(
    base: Image.Image,
    y0: int = 1655,
    y1: int = 1790,
    color: tuple[int, int, int] = (247, 243, 234),
    max_alpha: int = 228,
) -> None:
    """Soft warm-cream bottom scrim so footer disclaimer & progress bar stay sharp."""
    w, h = base.size
    y0 = max(0, y0)
    y1 = min(h, y1)
    if y1 <= y0:
        return
    span = y1 - y0
    ys = np.arange(span, dtype=np.float32) / max(span - 1, 1)
    ramp = np.minimum(1.0, ys / 0.36)
    alpha_1d = np.round(np.sin(ramp * math.pi * 0.5) * max_alpha).astype(np.uint8)
    alpha_2d = np.repeat(alpha_1d[:, None], w, axis=1)
    rgba = np.empty((span, w, 4), dtype=np.uint8)
    rgba[:, :, 0] = color[0]
    rgba[:, :, 1] = color[1]
    rgba[:, :, 2] = color[2]
    rgba[:, :, 3] = alpha_2d

    patch = base.crop((0, y0, w, y1)).convert("RGBA")
    patch.alpha_composite(Image.fromarray(rgba, mode="RGBA"))
    base.paste(patch.convert("RGB"), (0, y0))
