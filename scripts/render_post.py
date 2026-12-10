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
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
_LOCAL_BROWSERS = REPO_ROOT / ".playwright-browsers"
if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and _LOCAL_BROWSERS.exists():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(_LOCAL_BROWSERS)

from playwright.sync_api import sync_playwright

TEMPLATE_PATH = REPO_ROOT / "templates" / "style-c-notebook.html"
HUMAN_3CARD_TEMPLATE_PATH = REPO_ROOT / "templates" / "style-d-human-3card.html"
HUMAN_3CARD_TYPES = {"hook_cover", "core_sheet", "takeaway_end", "page1_core", "page2_end"}

DEFAULT_ASSETS = {
    "bus_hero": REPO_ROOT / "assets" / "mascot" / "bus_hero.png",
    "sloth_pointing": REPO_ROOT / "assets" / "mascot" / "sloth_pointing.png",
    "sloth_tea_calm": REPO_ROOT / "assets" / "mascot" / "sloth_tea_calm.png",
    "sloth_ticket_guide": REPO_ROOT / "assets" / "mascot" / "sloth_ticket_guide.png",
    "miniprogram_qr": REPO_ROOT / "assets" / "brand" / "miniprogram-qrcode.jpg",
    "fundtrack_logo": REPO_ROOT / "assets" / "brand" / "fundtrack-logo.png",
}

XHS_FORBIDDEN_TERMS = ["微信", "扫码", "二维码", "太阳码", "加微", "wx", "vx"]


def select_template_path(meta: dict, slides: list[dict]) -> Path:
    if meta.get("template") == "human-3card":
        return HUMAN_3CARD_TEMPLATE_PATH
    if slides and all(s.get("type") in HUMAN_3CARD_TYPES for s in slides):
        return HUMAN_3CARD_TEMPLATE_PATH
    return TEMPLATE_PATH


def to_data_uri(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    mime = mime or "application/octet-stream"
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def build_local_fonts_css() -> str:
    fonts_dir = REPO_ROOT / "assets" / "fonts"
    rules: list[str] = []
    candidates = [
        ("LocalHandwriting", fonts_dir / "LXGWWenKai-Bold.ttf", 700),
        ("LocalHandwriting", fonts_dir / "LXGWWenKai-Regular.ttf", 400),
        ("LocalBodySans", fonts_dir / "LXGWWenKai-Regular.ttf", 400),
        ("LocalBodySans", fonts_dir / "LXGWWenKai-Bold.ttf", 700),
    ]
    for family, font_path, weight in candidates:
        if font_path.exists():
            uri = font_path.resolve().as_uri()
            rules.append(
                f"@font-face {{ font-family: '{family}'; src: url('{uri}'); font-weight: {weight}; font-style: normal; }}"
            )
    return "\n".join(rules)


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
    data = json.loads(slides_path.read_text(encoding="utf-8"))
    meta = data.get("meta", {})
    slides = data.get("slides", [])
    if not slides:
        print("Error: no slides defined in slides.json", file=sys.stderr)
        return 1

    template_path = select_template_path(meta, slides)
    if not template_path.exists():
        print(f"Error: template not found at {template_path}", file=sys.stderr)
        return 1

    assets = load_assets(data.get("assets"))
    qr_data_uri = assets.get("miniprogram_qr", "")
    fonts_css = build_local_fonts_css()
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
        page.goto(template_path.resolve().as_uri(), wait_until="load")
        if fonts_css:
            page.evaluate("(css) => window.setLocalFonts(css)", fonts_css)

        for platform in platforms:
            out_dir = post_dir / "dist" / platform
            out_dir.mkdir(parents=True, exist_ok=True)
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
                        return {
                            scrollWidth: app.scrollWidth,
                            scrollHeight: app.scrollHeight,
                            bodyBottom: Math.round(bodyRect.bottom),
                            bodyOverflow: body ? (body.scrollHeight > body.clientHeight + 2) : false,
                            brokenImgs,
                            imgCount: imgs.length,
                            imgSrcs,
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

                if platform == "xhs":
                    if qr_data_uri and any(src == qr_data_uri for src in check["imgSrcs"]):
                        errors.append(f"[xhs/{slide_num}] Compliance FAIL: mini-program QR image appeared in XHS slide!")
                    lower_text = check["text"].lower()
                    hit_terms = [t for t in XHS_FORBIDDEN_TERMS if t in lower_text]
                    if hit_terms:
                        errors.append(f"[xhs/{slide_num}] Compliance FAIL: forbidden XHS terms found: {hit_terms}")

                out_file = out_dir / f"{slide_num}.png"
                page.locator("#app").screenshot(path=str(out_file))
                print(
                    f"  - {slide_num}.png ({slide.get('type')}) | imgs={check['imgCount']} | bodyBottom={check['bodyBottom']}px"
                )

        browser.close()

    if errors:
        print("\nFAILED CHECKS:", file=sys.stderr)
        for err in errors:
            print(f"  * {err}", file=sys.stderr)
        return 1

    print("\nAll slides rendered cleanly: zero overflow, all images loaded, XHS compliance PASS.")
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
