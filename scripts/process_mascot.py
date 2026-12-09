#!/usr/bin/env python3
"""
Convert solid-background mascot illustrations into clean transparent RGBA PNGs.

Uses edge-seeded BFS flood fill so interior light-colored areas (cream fur,
sketchbook pages, bus roof, teacup, ticket) stay 100% opaque, while smoothly
feathering and decontaminating outer anti-aliased edges.
"""

from __future__ import annotations

import argparse
import math
import statistics
import sys
from collections import deque
from pathlib import Path
from PIL import Image


def estimate_background_rgb(im: Image.Image, patch: int = 18) -> tuple[int, int, int]:
    w, h = im.size
    samples = []
    px = im.load()
    pw = min(patch, w // 4)
    ph = min(patch, h // 4)
    for x in range(pw):
        for y in range(ph):
            samples.append(px[x, y])
            samples.append(px[w - 1 - x, y])
            samples.append(px[x, h - 1 - y])
            samples.append(px[w - 1 - x, h - 1 - y])
    r = int(statistics.median(c[0] for c in samples))
    g = int(statistics.median(c[1] for c in samples))
    b = int(statistics.median(c[2] for c in samples))
    return (r, g, b)


def process_image(
    src_path: Path,
    dst_path: Path,
    low_dist: float = 20.0,
    flood_dist: float = 28.0,
    high_dist: float = 46.0,
    fringe_passes: int = 3,
    margin: int = 14,
) -> tuple[int, int]:
    im = Image.open(src_path).convert("RGB")
    w, h = im.size
    bg_r, bg_g, bg_b = estimate_background_rgb(im)

    raw = im.tobytes()
    n = w * h
    dists = [0.0] * n
    for i in range(n):
        idx = i * 3
        dr = raw[idx] - bg_r
        dg = raw[idx + 1] - bg_g
        db = raw[idx + 2] - bg_b
        dists[i] = math.sqrt(dr * dr + dg * dg + db * db)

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
        y = pos // w
        if x > 0:
            np = pos - 1
            if not bg_core[np] and dists[np] <= flood_dist:
                bg_core[np] = 1
                q.append(np)
        if x + 1 < w:
            np = pos + 1
            if not bg_core[np] and dists[np] <= flood_dist:
                bg_core[np] = 1
                q.append(np)
        if y > 0:
            np = pos - w
            if not bg_core[np] and dists[np] <= flood_dist:
                bg_core[np] = 1
                q.append(np)
        if y + 1 < h:
            np = pos + w
            if not bg_core[np] and dists[np] <= flood_dist:
                bg_core[np] = 1
                q.append(np)

    # 2. Identify short anti-aliased fringe band adjacent to outer background
    fringe = bytearray(bg_core)
    frontier = [i for i, v in enumerate(bg_core) if v]
    for _ in range(fringe_passes):
        next_frontier: list[int] = []
        for pos in frontier:
            x = pos % w
            y = pos // w
            neighbors = []
            if x > 0:
                neighbors.append(pos - 1)
            if x + 1 < w:
                neighbors.append(pos + 1)
            if y > 0:
                neighbors.append(pos - w)
            if y + 1 < h:
                neighbors.append(pos + w)
            for np in neighbors:
                if not fringe[np] and dists[np] <= high_dist:
                    fringe[np] = 1
                    next_frontier.append(np)
        frontier = next_frontier
        if not frontier:
            break

    # 3. Compute alpha + edge color decontamination
    out = bytearray(n * 4)
    span = max(1.0, high_dist - low_dist)
    min_x, min_y, max_x, max_y = w, h, -1, -1

    for i in range(n):
        si = i * 3
        di = i * 4
        r = raw[si]
        g = raw[si + 1]
        b = raw[si + 2]

        if not fringe[i]:
            a = 255
        else:
            d = dists[i]
            if d <= low_dist:
                a = 0
            elif d >= high_dist:
                a = 255
            else:
                t = (d - low_dist) / span
                # Smoothstep for clean transition without harsh stair-stepping
                t = t * t * (3.0 - 2.0 * t)
                a = int(round(t * 255))
                if a > 0:
                    alpha_f = max(0.2, a / 255.0)
                    r = max(0, min(255, int(round((r - (1.0 - alpha_f) * bg_r) / alpha_f))))
                    g = max(0, min(255, int(round((g - (1.0 - alpha_f) * bg_g) / alpha_f))))
                    b = max(0, min(255, int(round((b - (1.0 - alpha_f) * bg_b) / alpha_f))))

        out[di] = r
        out[di + 1] = g
        out[di + 2] = b
        out[di + 3] = a

        if a > 8:
            x = i % w
            y = i // w
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y

    rgba = Image.frombytes("RGBA", (w, h), bytes(out))
    if max_x >= min_x and max_y >= min_y:
        crop_box = (
            max(0, min_x - margin),
            max(0, min_y - margin),
            min(w, max_x + 1 + margin),
            min(h, max_y + 1 + margin),
        )
        rgba = rgba.crop(crop_box)

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    rgba.save(dst_path, format="PNG", optimize=True)
    return rgba.size


def main() -> int:
    parser = argparse.ArgumentParser(description="Cut out solid-background mascot illustrations to RGBA PNGs.")
    parser.add_argument("src", type=Path, help="Source image path")
    parser.add_argument("dst", type=Path, help="Output PNG path")
    parser.add_argument("--low-dist", type=float, default=20.0)
    parser.add_argument("--flood-dist", type=float, default=28.0)
    parser.add_argument("--high-dist", type=float, default=46.0)
    parser.add_argument("--margin", type=int, default=14)
    args = parser.parse_args()

    if not args.src.exists():
        print(f"Error: source image not found: {args.src}", file=sys.stderr)
        return 1

    size = process_image(
        args.src,
        args.dst,
        low_dist=args.low_dist,
        flood_dist=args.flood_dist,
        high_dist=args.high_dist,
        margin=args.margin,
    )
    print(f"Processed {args.src.name} -> {args.dst} ({size[0]}x{size[1]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
