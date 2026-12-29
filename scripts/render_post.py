#!/usr/bin/env python3
"""
Render a fundnotes post (slides.json) into 1080x1440 Style C PNG cards
for both WeChat Image-Text (`dist/wechat/`) and Xiaohongshu (`dist/xhs/`).

Usage:
    python3 scripts/render_post.py posts/001-fund-categories [--platform both|wechat|xhs]
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
_LOCAL_BROWSERS = REPO_ROOT / ".playwright-browsers"
if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and _LOCAL_BROWSERS.exists():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(_LOCAL_BROWSERS)

from playwright.sync_api import sync_playwright

from build_showcase import validate_copy_markdown

TEMPLATE_PATH = REPO_ROOT / "templates" / "style-c-notebook.html"

DEFAULT_ASSETS = {
    "bus_hero": REPO_ROOT / "assets" / "mascot" / "bus_hero.png",
    "sloth_pointing": REPO_ROOT / "assets" / "mascot" / "sloth_pointing.png",
    "sloth_tea_calm": REPO_ROOT / "assets" / "mascot" / "sloth_tea_calm.png",
    "sloth_ticket_guide": REPO_ROOT / "assets" / "mascot" / "sloth_ticket_guide.png",
    "webapp_qr": REPO_ROOT / "assets" / "brand" / "webapp-qrcode.png",
    "miniprogram_qr": REPO_ROOT / "assets" / "brand" / "webapp-qrcode.png",
    "fundtrack_logo": REPO_ROOT / "assets" / "brand" / "fundtrack-logo.png",
}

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


def to_data_uri(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    mime = mime or "application/octet-stream"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def find_font_file(names: list[str]) -> Path | None:
    search_dirs = [
        REPO_ROOT / "assets" / "fonts",
        Path.home() / ".local" / "share" / "fonts" / "lxgw-wenkai",
        Path("/usr/share/fonts/truetype/lxgw-wenkai"),
    ]
    for directory in search_dirs:
        if not directory.exists():
            continue
        for name in names:
            candidate = directory / name
            if candidate.exists():
                return candidate
    return None


def build_local_fonts_css() -> tuple[str, dict[str, Path]]:
    regular = find_font_file(["LXGWWenKai-Regular.ttf", "LXGWWenKaiMono-Regular.ttf"])
    bold = find_font_file(
        ["LXGWWenKai-Bold.ttf", "LXGWWenKai-Medium.ttf", "LXGWWenKai-Regular.ttf"]
    )
    rules: list[str] = []
    resolved: dict[str, Path] = {}

    if regular:
        uri = regular.resolve().as_uri()
        rules.append(
            f"@font-face {{ font-family: 'LXGW WenKai'; src: url('{uri}'); font-weight: 400; font-style: normal; }}"
        )
        rules.append(
            f"@font-face {{ font-family: 'LXGW WenKai'; src: url('{uri}'); font-weight: 500; font-style: normal; }}"
        )
        resolved["Regular"] = regular

    if bold:
        uri = bold.resolve().as_uri()
        rules.append(
            f"@font-face {{ font-family: 'LXGW WenKai'; src: url('{uri}'); font-weight: 600; font-style: normal; }}"
        )
        rules.append(
            f"@font-face {{ font-family: 'LXGW WenKai'; src: url('{uri}'); font-weight: 700; font-style: normal; }}"
        )
        resolved["Bold"] = bold

    return "\n".join(rules), resolved


def load_assets(custom_assets: dict[str, str] | None) -> dict[str, str]:
    asset_paths = dict(DEFAULT_ASSETS)
    if custom_assets:
        for key, rel in custom_assets.items():
            p = Path(rel)
            asset_paths[key] = p if p.is_absolute() else (REPO_ROOT / p)

    encoded: dict[str, str] = {}
    for key, path in asset_paths.items():
        if not path.exists():
            raise FileNotFoundError(f"Missing required asset '{key}' at {path}")
        encoded[key] = to_data_uri(path)
    return encoded


def render_post(post_dir: Path, platforms: list[str]) -> int:
    slides_path = post_dir / "slides.json"
    if not slides_path.exists():
        print(f"Error: slides.json not found in {post_dir}", file=sys.stderr)
        return 1
    if not TEMPLATE_PATH.exists():
        print(f"Error: template not found at {TEMPLATE_PATH}", file=sys.stderr)
        return 1

    data = json.loads(slides_path.read_text(encoding="utf-8"))
    meta = data.get("meta", {})
    slides = data.get("slides", [])
    if not slides:
        print("Error: no slides defined in slides.json", file=sys.stderr)
        return 1

    assets = load_assets(data.get("assets"))
    qr_data_uri = assets.get("webapp_qr") or assets.get("miniprogram_qr", "")
    logo_data_uri = assets.get("fundtrack_logo", "")
    fonts_css, font_files = build_local_fonts_css()
    if font_files:
        print(
            f"Loaded LXGW WenKai fonts: Regular={font_files.get('Regular')}, Bold={font_files.get('Bold')}"
        )
    else:
        print(
            "Warning: LXGWWenKai font files not found; falling back to system CJK fonts.",
            file=sys.stderr,
        )

    total = len(slides)
    errors: list[str] = []

    chrome_exe = Path("/usr/bin/google-chrome")
    launch_kwargs = {"headless": True}
    if chrome_exe.exists():
        launch_kwargs["executable_path"] = str(chrome_exe)

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)
        context = browser.new_context(
            viewport={"width": 1080, "height": 1440},
            device_scale_factor=1,
        )
        page = context.new_page()
        page.goto(TEMPLATE_PATH.resolve().as_uri(), wait_until="load")
        if fonts_css:
            page.evaluate("(css) => window.setLocalFonts(css)", fonts_css)

        for platform in platforms:
            out_dir = post_dir / "dist" / platform
            out_dir.mkdir(parents=True, exist_ok=True)
            for stale_png in sorted(out_dir.glob("*.png")):
                m = re.match(r"^(\d+)\.png$", stale_png.name)
                if m and int(m.group(1)) > total:
                    stale_png.unlink()
                    print(f"  - Removed stale slide PNG: {stale_png}")
            print(f"\nRendering {total} slides for [{platform}] -> {out_dir}")

            for idx, slide in enumerate(slides):
                page.evaluate(
                    "([slide, meta, assets, platform, idx, total]) => window.renderSlide(slide, meta, assets, platform, idx, total)",
                    [slide, meta, assets, platform, idx, total],
                )

                # Wait for fonts and all images to settle
                check = page.evaluate(
                    """async () => {
                        await document.fonts.ready;
                        const imgs = Array.from(document.querySelectorAll('img'));
                        await Promise.all(imgs.map(img => {
                            if (img.complete) return Promise.resolve();
                            return new Promise(res => {
                                img.addEventListener('load', res, { once: true });
                                img.addEventListener('error', res, { once: true });
                            });
                        }));
                        const app = document.getElementById('app');
                        const body = document.querySelector('.slide-body');
                        const appRect = app.getBoundingClientRect();
                        const bodyRect = body ? body.getBoundingClientRect() : appRect;
                        const brokenImgs = imgs.filter(i => i.naturalWidth === 0).map(i => i.alt || 'img');
                        const imgSrcs = imgs.map(i => i.getAttribute('src') || '');
                        const loadedFonts = Array.from(document.fonts)
                            .filter(f => f.status === 'loaded')
                            .map(f => `${f.family.replace(/['"]/g, '')}:${f.weight}`);
                        return {
                            scrollWidth: app.scrollWidth,
                            scrollHeight: app.scrollHeight,
                            bodyBottom: Math.round(bodyRect.bottom),
                            bodyOverflow: body ? (body.scrollHeight > body.clientHeight + 2) : false,
                            brokenImgs,
                            imgCount: imgs.length,
                            imgSrcs,
                            loadedFonts,
                            text: app.innerText || ''
                        };
                    }"""
                )

                slide_num = f"{idx + 1:02d}"
                if check["brokenImgs"]:
                    errors.append(f"[{platform}/{slide_num}] Broken images: {check['brokenImgs']}")
                if check["scrollHeight"] > 1440 or check["scrollWidth"] > 1080 or check["bodyOverflow"]:
                    errors.append(
                        f"[{platform}/{slide_num}] Layout overflow: slide=({check['scrollWidth']}x{check['scrollHeight']}), bodyOverflow={check['bodyOverflow']}, bodyBottom={check['bodyBottom']}"
                    )
                if font_files and not any("LXGW WenKai" in f for f in check.get("loadedFonts", [])):
                    errors.append(
                        f"[{platform}/{slide_num}] Font FAIL: LXGW WenKai expected but loadedFonts={check.get('loadedFonts')}"
                    )

                if platform == "xhs":
                    if qr_data_uri and any(src == qr_data_uri for src in check["imgSrcs"]):
                        errors.append(f"[xhs/{slide_num}] Compliance FAIL: web QR image appeared in XHS slide!")
                    if logo_data_uri and any(src == logo_data_uri for src in check["imgSrcs"]):
                        errors.append(f"[xhs/{slide_num}] Compliance FAIL: fundtrack logo (contains product text) appeared in XHS slide!")
                    lower_text = check["text"].lower()
                    hit_terms = [t for t in XHS_FORBIDDEN_TERMS if t in lower_text]
                    if hit_terms:
                        errors.append(f"[xhs/{slide_num}] Compliance FAIL: forbidden XHS terms found: {hit_terms}")

                out_file = out_dir / f"{slide_num}.png"
                page.locator("#app").screenshot(path=str(out_file))
                fonts_summary = ",".join(sorted(set(check.get("loadedFonts", [])))) or "system"
                print(
                    f"  - {slide_num}.png ({slide.get('type')}) | imgs={check['imgCount']} | bodyBottom={check['bodyBottom']}px | fonts=[{fonts_summary}]"
                )

            if platform == "xhs":
                copy_xhs_path = post_dir / "copy-xhs.md"
                if copy_xhs_path.exists():
                    copy_xhs_text = copy_xhs_path.read_text(encoding="utf-8")
                    copy_xhs_lower = copy_xhs_text.lower()
                    hit_copy_terms = [t for t in XHS_FORBIDDEN_TERMS if t in copy_xhs_lower]
                    if hit_copy_terms:
                        errors.append(f"[xhs/copy-xhs.md] Compliance FAIL: forbidden XHS terms found: {hit_copy_terms}")
                    errors.extend(validate_copy_markdown(copy_xhs_text, "xhs/copy-xhs.md"))
            elif platform == "wechat":
                copy_wc_path = post_dir / "copy-wechat.md"
                if copy_wc_path.exists():
                    copy_wc_text = copy_wc_path.read_text(encoding="utf-8")
                    errors.extend(validate_copy_markdown(copy_wc_text, "wechat/copy-wechat.md"))

        browser.close()

    if errors:
        print("\nFAILED CHECKS:", file=sys.stderr)
        for err in errors:
            print(f"  * {err}", file=sys.stderr)
        return 1

    print("\nAll slides rendered cleanly: zero overflow, all images loaded, XHS compliance & copy limits PASS.")
    try:
        from build_showcase import build_showcase
        build_showcase()
    except Exception as exc:
        print(f"Warning: failed to refresh showcase.html: {exc}", file=sys.stderr)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Render fundnotes slides.json into PNG images.")
    parser.add_argument("post_dir", type=Path, help="Path to post directory containing slides.json")
    parser.add_argument(
        "--platform",
        choices=["both", "wechat", "xhs"],
        default="both",
        help="Target platform(s) to render",
    )
    args = parser.parse_args()

    post_dir = args.post_dir
    if not post_dir.is_absolute():
        post_dir = (Path.cwd() / post_dir).resolve()
        if not post_dir.exists():
            post_dir = (REPO_ROOT / args.post_dir).resolve()

    platforms = ["wechat", "xhs"] if args.platform == "both" else [args.platform]
    return render_post(post_dir, platforms)


if __name__ == "__main__":
    raise SystemExit(main())
