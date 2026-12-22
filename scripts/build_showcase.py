#!/usr/bin/env python3
"""
Build an interactive local HTML gallery (`showcase.html`) for all posts in `posts/`.
Zero external dependencies (Python stdlib only).

Usage:
    python3 scripts/build_showcase.py
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
POSTS_DIR = REPO_ROOT / "posts"
OUTPUT_HTML = REPO_ROOT / "showcase.html"
COPY_TITLE_MAX_LEN = 20
COPY_BODY_MAX_LEN = 1000


def copy_char_len(text: str) -> int:
    """Return UTF-16 code-unit length (matches JS str.length / XHS & WeChat editors)."""
    return len(text.encode("utf-16-le")) // 2


def file_version_hash(path: Path) -> str:
    """Return short 8-char MD5 hash for cache-busting image URLs."""
    return hashlib.md5(path.read_bytes()).hexdigest()[:8]


def clean_rich_text(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"==(.+?)==", r"\1", s)
    s = re.sub(r"\[\[(.+?)\]\]", r"\1", s)
    s = re.sub(r"\{\{(.+?)\}\}", r"\1", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    return s.replace("\n", " · ").strip()


def strip_markdown(text: str) -> str:
    """Convert Markdown prose to clean plain text ready for Xiaohongshu / WeChat."""
    lines = text.splitlines()
    out_lines: list[str] = []
    for raw in lines:
        line = raw.rstrip()
        # Drop horizontal rules
        if re.match(r"^\s*[-*_]{3,}\s*$", line):
            continue
        # Strip leading blockquote marker
        line = re.sub(r"^\s*>\s?", "", line)
        # Strip heading markers if any remain
        line = re.sub(r"^#{1,6}\s+", "", line)
        # Convert markdown links [text](url) -> text
        line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)
        # Strip inline code backticks
        line = re.sub(r"`([^`]+)`", r"\1", line)
        # Strip bold / italic markers
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        line = re.sub(r"__(.+?)__", r"\1", line)
        # Normalize markdown bullet prefix "- " to "• "
        line = re.sub(r"^\s*[-*]\s+", "• ", line)
        out_lines.append(line)

    cleaned = "\n".join(out_lines).strip()
    # Collapse 3+ consecutive newlines to 2
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned


def parse_title_options(section_body: str) -> list[dict]:
    items: list[dict] = []
    for raw in section_body.splitlines():
        line = raw.strip()
        if not line or re.match(r"^[-*_]{3,}$", line):
            continue
        # Remove leading "1. " / "- "
        line = re.sub(r"^(?:\d+\.\s+|[-*]\s+)", "", line)
        badge = ""
        # Extract trailing recommendation note like （推荐...）
        m = re.search(r"（(推荐[^）]*)）\s*$", line)
        if m:
            badge = m.group(1)
            line = line[: m.start()].strip()
        plain = strip_markdown(line).strip()
        if plain:
            items.append({"text": plain, "badge": badge})
    return items


def parse_reply_templates(section_body: str) -> list[dict]:
    items: list[dict] = []
    for raw in section_body.splitlines():
        line = raw.strip()
        if not line or re.match(r"^[-*_]{3,}$", line):
            continue
        line = re.sub(r"^[-*]\s+", "", line)
        plain = strip_markdown(line)
        label = "回复模板"
        m = re.match(r"^([^：:]+)[：:]\s*(.+)$", plain)
        if m:
            label = m.group(1).strip()
            body = m.group(2).strip()
        else:
            body = plain.strip()
        # Strip surrounding Chinese corner quotes if present
        if body.startswith("「") and body.endswith("」"):
            body = body[1:-1].strip()
        if body:
            items.append({"label": label, "text": body})
    return items


def parse_copy_markdown(md_text: str) -> dict:
    """Split copy-xhs.md or copy-wechat.md into clean plain-text blocks."""
    result: dict = {
        "titles": [],
        "body": "",
        "tags": "",
        "replies": [],
        "extras": [],
    }
    if not md_text.strip():
        return result

    # Split by level-2 headings (## ...)
    parts = re.split(r"(?m)^##\s+(.+)$", md_text)
    # parts = [preamble, heading1, body1, heading2, body2, ...]
    for i in range(1, len(parts), 2):
        heading = parts[i].strip()
        body = parts[i + 1] if i + 1 < len(parts) else ""
        if "标题" in heading:
            result["titles"].extend(parse_title_options(body))
        elif "正文" in heading:
            result["body"] = strip_markdown(body)
        elif "标签" in heading or "Hashtag" in heading:
            # Strip backticks and extra spacing
            tags_plain = strip_markdown(body)
            tags_plain = re.sub(r"\s+", " ", tags_plain).strip()
            result["tags"] = tags_plain
        elif "评论" in heading or "回复" in heading:
            result["replies"].extend(parse_reply_templates(body))
        else:
            plain = strip_markdown(body)
            if plain:
                result["extras"].append({"label": heading, "text": plain})

    return result


def combine_copy_body_and_tags(parsed: dict) -> str:
    """Return exact plain text copied to platform body (body + blank line + tags if present)."""
    body = parsed.get("body", "")
    tags = parsed.get("tags", "")
    return f"{body}\n\n{tags}" if tags else body


def validate_copy_markdown(md_text: str, label: str) -> list[str]:
    """Validate parsed plain-text copy against platform limits (title <= 20, body+tags <= 1000)."""
    issues: list[str] = []
    parsed = parse_copy_markdown(md_text)
    titles = parsed.get("titles") or []
    if not titles:
        issues.append(f"[{label}] 缺少有效的「标题备选」条目")
    for idx, item in enumerate(titles, 1):
        title_text = item["text"]
        t_len = copy_char_len(title_text)
        if t_len > COPY_TITLE_MAX_LEN:
            issues.append(
                f"[{label}] 标题 {idx} 超出 {COPY_TITLE_MAX_LEN} 字上限（当前 {t_len} 字）：{title_text!r}"
            )
    body = parsed.get("body", "")
    if not body:
        issues.append(f"[{label}] 缺少有效的正文内容")
    combined = combine_copy_body_and_tags(parsed)
    c_len = copy_char_len(combined)
    if c_len > COPY_BODY_MAX_LEN:
        tags_len = copy_char_len(parsed.get("tags", ""))
        body_len = copy_char_len(body)
        extra = f"（正文 {body_len} + 换行 2 + 标签 {tags_len}）" if tags_len else ""
        issues.append(
            f"[{label}] 正文（含标签）超出 {COPY_BODY_MAX_LEN} 字上限（当前 {c_len} 字{extra}）"
        )
    return issues


def collect_posts() -> list[dict]:
    items: list[dict] = []
    if not POSTS_DIR.exists():
        return items

    for post_dir in sorted(POSTS_DIR.iterdir()):
        if not post_dir.is_dir():
            continue
        slides_file = post_dir / "slides.json"
        if not slides_file.exists():
            continue

        data = json.loads(slides_file.read_text(encoding="utf-8"))
        meta = data.get("meta", {})
        slides = data.get("slides", [])
        slug = post_dir.name
        vol_match = re.match(r"^(\d+)-", slug)
        sp_match = re.match(r"^sp(\d+)-", slug, flags=re.IGNORECASE)
        is_special = False
        if vol_match:
            vol_num = int(vol_match.group(1))
            vol_label = f"Vol.{vol_num:02d}"
            sort_key = (0, vol_num, slug)
        elif sp_match:
            is_special = True
            sp_num = int(sp_match.group(1))
            vol_label = f"SP.{sp_num:02d}"
            sort_key = (1, sp_num, slug)
        else:
            vol_label = slug
            sort_key = (2, 0, slug)

        cover_title = clean_rich_text(slides[0].get("title", slug)) if slides else slug
        series_tag = meta.get("seriesTag", vol_label)

        wechat_dir = post_dir / "dist" / "wechat"
        xhs_dir = post_dir / "dist" / "xhs"

        slide_entries = []
        wechat_count = 0
        xhs_count = 0
        for idx, s in enumerate(slides):
            num = f"{idx + 1:02d}"
            w_path = wechat_dir / f"{num}.png"
            x_path = xhs_dir / f"{num}.png"
            has_w = w_path.exists()
            has_x = x_path.exists()
            if has_w:
                wechat_count += 1
            if has_x:
                xhs_count += 1

            caption = clean_rich_text(s.get("title", f"P{idx + 1}"))
            slide_entries.append(
                {
                    "index": idx + 1,
                    "num": num,
                    "type": s.get("type", ""),
                    "caption": caption,
                    "wechatImg": f"posts/{slug}/dist/wechat/{num}.png?v={file_version_hash(w_path)}" if has_w else "",
                    "xhsImg": f"posts/{slug}/dist/xhs/{num}.png?v={file_version_hash(x_path)}" if has_x else "",
                }
            )

        xhs_md = post_dir / "copy-xhs.md"
        wc_md = post_dir / "copy-wechat.md"
        copy_xhs_parsed = parse_copy_markdown(xhs_md.read_text(encoding="utf-8")) if xhs_md.exists() else parse_copy_markdown("")
        copy_wechat_parsed = parse_copy_markdown(wc_md.read_text(encoding="utf-8")) if wc_md.exists() else parse_copy_markdown("")

        items.append(
            {
                "slug": slug,
                "volLabel": vol_label,
                "isSpecial": is_special,
                "seriesTag": series_tag,
                "title": cover_title,
                "totalSlides": len(slides),
                "wechatCount": wechat_count,
                "xhsCount": xhs_count,
                "rendered": wechat_count > 0 or xhs_count > 0,
                "published": bool(meta.get("published", False)),
                "updatedAt": int(slides_file.stat().st_mtime),
                "slides": slide_entries,
                "copyXhs": copy_xhs_parsed,
                "copyWechat": copy_wechat_parsed,
                "_sortKey": sort_key,
            }
        )

    items.sort(key=lambda x: x["_sortKey"])
    for item in items:
        item.pop("_sortKey", None)
    return items


HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>80号慢巴士 · 全期成图 Showcase</title>
  <style>
    :root {
      --bg: #121514;
      --surface: #1A1F1D;
      --surface-2: #222926;
      --border: rgba(255, 255, 255, 0.1);
      --text: #ECEEEB;
      --muted: #9AA5A0;
      --green: #5E8773;
      --green-deep: #315C4B;
      --amber: #C8A058;
      --radius: 16px;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Noto Sans CJK SC", sans-serif;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
    }
    .topbar {
      position: sticky;
      top: 0;
      z-index: 20;
      background: rgba(18, 21, 20, 0.92);
      backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border);
      padding: 14px 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      font-size: 16px;
      letter-spacing: 0.3px;
    }
    .brand-badge {
      background: var(--green-deep);
      color: #F6F5F1;
      border: 1px solid var(--green);
      padding: 3px 10px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
    }
    .issue-tabs {
      display: flex;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
    }
    .issue-tab {
      appearance: none;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      padding: 7px 14px;
      border-radius: 999px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: all 0.15s ease;
    }
    .issue-tab:hover { color: var(--text); border-color: rgba(255,255,255,0.25); }
    .issue-tab.active {
      background: var(--green-deep);
      color: #FFFFFF;
      border-color: var(--green);
    }
    .issue-tab.special {
      border-color: rgba(200, 160, 88, 0.45);
      color: #E5C88B;
    }
    .issue-tab.special.active {
      background: #6B4D18;
      color: #FFFFFF;
      border-color: var(--amber);
    }
    .status-dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: #4ADE80;
    }
    .status-dot.pending { background: #64748B; }
    .pub-tag {
      font-size: 10.5px;
      font-weight: 700;
      padding: 1px 6px;
      border-radius: 999px;
      background: rgba(74, 222, 128, 0.16);
      color: #86EFAC;
      border: 1px solid rgba(74, 222, 128, 0.35);
      line-height: 1.3;
    }
    .issue-tab.active .pub-tag {
      background: rgba(255, 255, 255, 0.18);
      color: #FFFFFF;
      border-color: rgba(255, 255, 255, 0.45);
    }
    .pub-status-badge {
      display: inline-block;
      margin-right: 8px;
      padding: 1px 8px;
      border-radius: 999px;
      font-size: 11.5px;
      font-weight: 700;
      vertical-align: middle;
    }
    .pub-status-badge.is-published {
      background: rgba(74, 222, 128, 0.16);
      color: #86EFAC;
      border: 1px solid rgba(74, 222, 128, 0.35);
    }
    .pub-status-badge.is-draft {
      background: rgba(200, 160, 88, 0.18);
      color: #E5C88B;
      border: 1px solid rgba(200, 160, 88, 0.4);
    }

    .controls-bar {
      padding: 16px 24px 0;
      max-width: 1400px;
      width: 100%;
      margin: 0 auto;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
    }
    .post-heading h1 {
      font-size: 20px;
      font-weight: 700;
      margin-bottom: 4px;
    }
    .post-heading p {
      font-size: 13px;
      color: var(--muted);
    }
    .control-group {
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }
    .segmented {
      display: inline-flex;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 3px;
    }
    .segmented button {
      appearance: none;
      border: none;
      background: transparent;
      color: var(--muted);
      padding: 6px 12px;
      border-radius: 7px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.15s ease;
    }
    .segmented button.active {
      background: var(--surface-2);
      color: var(--text);
      box-shadow: 0 1px 3px rgba(0,0,0,0.3);
    }

    .main-layout {
      max-width: 1400px;
      width: 100%;
      margin: 18px auto 36px;
      padding: 0 24px;
      display: grid;
      grid-template-columns: minmax(0, 1.15fr) minmax(360px, 1fr);
      gap: 24px;
      align-items: start;
    }
    @media (max-width: 980px) {
      .main-layout { grid-template-columns: 1fr; }
    }

    .panel {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 20px;
    }

    /* Carousel */
    .carousel-nav {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 16px;
      gap: 12px;
    }
    .nav-btn {
      appearance: none;
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--text);
      padding: 8px 16px;
      border-radius: 999px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.15s ease;
    }
    .nav-btn:hover:not(:disabled) { border-color: var(--green); background: #283530; }
    .nav-btn:disabled { opacity: 0.35; cursor: not-allowed; }
    .dots {
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .dot {
      width: 8px;
      height: 8px;
      border-radius: 999px;
      background: rgba(255,255,255,0.22);
      border: none;
      cursor: pointer;
      padding: 0;
      transition: all 0.18s ease;
    }
    .dot.active {
      width: 24px;
      background: var(--amber);
    }
    .stage {
      display: flex;
      flex-direction: column;
      align-items: center;
    }
    .stage-frame {
      width: 100%;
      max-width: 520px;
      aspect-ratio: 3 / 4;
      background: #0D0F0E;
      border-radius: 14px;
      overflow: hidden;
      border: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: center;
      position: relative;
    }
    .stage-frame img {
      width: 100%;
      height: 100%;
      object-fit: contain;
      display: block;
    }
    .stage-caption {
      margin-top: 12px;
      font-size: 14px;
      color: var(--muted);
      text-align: center;
    }
    .stage-caption strong { color: var(--text); }

    .empty-state {
      text-align: center;
      padding: 40px 24px;
      color: var(--muted);
      line-height: 1.7;
    }
    .empty-state code {
      display: inline-block;
      margin-top: 12px;
      background: #0D0F0E;
      border: 1px solid var(--border);
      color: #86EFAC;
      padding: 8px 14px;
      border-radius: 8px;
      font-size: 12px;
      word-break: break-all;
    }

    /* Grid View */
    .grid-view {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(175px, 1fr));
      gap: 14px;
    }
    .grid-card {
      background: #0D0F0E;
      border: 1px solid var(--border);
      border-radius: 12px;
      overflow: hidden;
      cursor: pointer;
      transition: transform 0.15s ease, border-color 0.15s ease;
    }
    .grid-card:hover { transform: translateY(-2px); border-color: var(--amber); }
    .grid-card img {
      width: 100%;
      aspect-ratio: 3 / 4;
      object-fit: cover;
      display: block;
    }
    .grid-card-meta {
      padding: 8px 10px;
      font-size: 12px;
      color: var(--muted);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    /* Modular Plain-Text Copy Panel */
    .copy-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 16px;
      flex-wrap: wrap;
    }
    .plain-tip {
      font-size: 12px;
      color: var(--muted);
    }
    .copy-sections {
      display: flex;
      flex-direction: column;
      gap: 14px;
    }
    .copy-card {
      background: #121614;
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px;
    }
    .copy-card-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 10px;
      flex-wrap: wrap;
    }
    .copy-card-title {
      font-size: 13px;
      font-weight: 700;
      color: var(--amber);
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .copy-card-actions {
      display: flex;
      align-items: center;
      gap: 6px;
    }
    .copy-btn {
      appearance: none;
      border: 1px solid var(--green);
      background: var(--green-deep);
      color: #FFFFFF;
      padding: 5px 11px;
      border-radius: 7px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
      transition: background 0.15s ease;
    }
    .copy-btn:hover { background: var(--green); }
    .copy-btn.secondary {
      background: var(--surface-2);
      border-color: var(--border);
      color: var(--text);
    }
    .copy-btn.secondary:hover { border-color: var(--amber); }

    .title-list {
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .title-item {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 9px 11px;
    }
    .title-text-wrap {
      flex: 1;
      min-width: 0;
      font-size: 13.5px;
      line-height: 1.45;
      color: var(--text);
    }
    .rec-badge {
      display: inline-block;
      margin-left: 6px;
      padding: 1px 7px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 700;
      background: rgba(200, 160, 88, 0.2);
      color: var(--amber);
      vertical-align: middle;
    }
    .char-badge {
      display: inline-block;
      margin-left: 6px;
      padding: 1px 6px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 600;
      background: rgba(92, 126, 109, 0.22);
      color: #A7F3D0;
      vertical-align: middle;
      font-variant-numeric: tabular-nums;
    }
    .char-badge.over {
      background: rgba(176, 78, 62, 0.28);
      color: #FCA5A5;
    }

    .plain-text-box {
      font-size: 13.5px;
      line-height: 1.7;
      color: #E2E7E4;
      white-space: pre-wrap;
      word-break: break-word;
      max-height: 360px;
      overflow-y: auto;
      padding-right: 4px;
    }
    .tags-box {
      font-size: 13.5px;
      line-height: 1.7;
      color: #93C5FD;
      word-break: break-word;
    }
    .reply-list {
      display: flex;
      flex-direction: column;
      gap: 8px;
    }
    .reply-item {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 9px;
      padding: 10px 12px;
    }
    .reply-item-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 6px;
    }
    .reply-label {
      font-size: 12px;
      font-weight: 700;
      color: var(--muted);
    }
    .reply-text {
      font-size: 13px;
      line-height: 1.55;
      color: #D7DDD9;
    }

    .kbd-hint {
      margin-top: 12px;
      font-size: 12px;
      color: var(--muted);
      text-align: center;
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="brand">
      <span>🚌 80号慢巴士 · Showcase</span>
      <span class="brand-badge">1080×1440 手账画廊</span>
    </div>
    <nav class="issue-tabs" id="issueTabs"></nav>
  </header>

  <section class="controls-bar">
    <div class="post-heading">
      <h1 id="postTitle">加载中...</h1>
      <p id="postMeta"></p>
    </div>
    <div class="control-group">
      <div class="segmented" id="platformSwitch">
        <button data-platform="xhs" class="active">小红书合规版（无码）</button>
        <button data-platform="wechat">微信贴图版（网页二维码）</button>
      </div>
      <div class="segmented" id="viewSwitch">
        <button data-view="carousel" class="active">轮播预览</button>
        <button data-view="grid">全图平铺</button>
      </div>
    </div>
  </section>

  <main class="main-layout">
    <section class="panel" id="viewerPanel"></section>
    <aside class="panel">
      <div class="copy-header">
        <div class="segmented" id="copySwitch">
          <button data-copy="xhs" class="active">小红书文案</button>
          <button data-copy="wechat">公众号文案</button>
        </div>
        <span class="plain-tip">已自动去除 Markdown，点即复制纯文本</span>
      </div>
      <div class="copy-sections" id="copySections"></div>
    </aside>
  </main>

  <script>
    const POSTS = __POSTS_JSON__;

    function pickDefaultPostIdx() {
      let bestUnpubIdx = -1;
      let bestUnpubTs = -1;
      let bestIdx = 0;
      let bestTs = -1;
      POSTS.forEach((p, idx) => {
        if (!p.rendered) return;
        const ts = Number(p.updatedAt || 0);
        if (ts >= bestTs) {
          bestTs = ts;
          bestIdx = idx;
        }
        if (!p.published && ts >= bestUnpubTs) {
          bestUnpubTs = ts;
          bestUnpubIdx = idx;
        }
      });
      return bestUnpubIdx >= 0 ? bestUnpubIdx : bestIdx;
    }

    const state = {
      postIdx: pickDefaultPostIdx(),
      platform: "xhs",
      view: "carousel",
      slideIdx: 0,
      copyTab: "xhs"
    };
    if (state.postIdx < 0) state.postIdx = 0;

    function getCurrentPost() { return POSTS[state.postIdx]; }

    function escapeHtml(str) {
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    async function copyToClipboard(text, btn) {
      const orig = btn.textContent;
      try {
        await navigator.clipboard.writeText(text);
        btn.textContent = "已复制 ✓";
        setTimeout(() => { btn.textContent = orig; }, 1400);
      } catch {
        const ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
        btn.textContent = "已复制 ✓";
        setTimeout(() => { btn.textContent = orig; }, 1400);
      }
    }

    function renderTabs() {
      const el = document.getElementById("issueTabs");
      el.innerHTML = POSTS.map((p, idx) => {
        const label = p.isSpecial ? `${p.volLabel} 特别篇` : `${p.volLabel} Showcase`;
        const pubHtml = p.published ? '<span class="pub-tag">已发</span>' : "";
        return `
        <button class="issue-tab ${p.isSpecial ? "special" : ""} ${idx === state.postIdx ? "active" : ""}" data-idx="${idx}">
          <span class="status-dot ${p.rendered ? "" : "pending"}"></span>
          <span>${escapeHtml(label)}</span>${pubHtml}
        </button>
      `;
      }).join("");
      el.querySelectorAll("button").forEach(btn => {
        btn.onclick = () => {
          state.postIdx = Number(btn.dataset.idx);
          state.slideIdx = 0;
          renderAll();
        };
      });
    }

    function renderViewer() {
      const post = getCurrentPost();
      const panel = document.getElementById("viewerPanel");
      if (!post) {
        panel.innerHTML = '<div class="empty-state">未找到任何期数</div>';
        return;
      }

      const imgKey = state.platform === "wechat" ? "wechatImg" : "xhsImg";
      const hasImgs = post.slides.some(s => Boolean(s[imgKey]));

      if (!hasImgs) {
        panel.innerHTML = `
          <div class="empty-state">
            <div>这一期尚未在本地渲染成图（${state.platform === "wechat" ? "微信版" : "小红书版"}）</div>
            <div>在终端运行下面命令即可生成并自动刷新画廊：</div>
            <code>python3 scripts/render_post.py posts/${escapeHtml(post.slug)} --platform both</code>
          </div>
        `;
        return;
      }

      if (state.view === "grid") {
        panel.innerHTML = `
          <div class="grid-view">
            ${post.slides.map((s, idx) => `
              <div class="grid-card" data-sidx="${idx}">
                <img src="${s[imgKey]}" alt="P${s.index}" loading="lazy" />
                <div class="grid-card-meta">P${s.index} · ${escapeHtml(s.caption)}</div>
              </div>
            `).join("")}
          </div>
        `;
        panel.querySelectorAll(".grid-card").forEach(card => {
          card.onclick = () => {
            state.slideIdx = Number(card.dataset.sidx);
            state.view = "carousel";
            syncSegmentButtons();
            renderViewer();
          };
        });
        return;
      }

      const slide = post.slides[state.slideIdx] || post.slides[0];
      const dots = post.slides.map((_, idx) =>
        `<button class="dot ${idx === state.slideIdx ? "active" : ""}" data-sidx="${idx}" aria-label="P${idx + 1}"></button>`
      ).join("");

      panel.innerHTML = `
        <div class="carousel-nav">
          <button class="nav-btn" id="prevBtn" ${state.slideIdx === 0 ? "disabled" : ""}>← Previous</button>
          <div class="dots">${dots}</div>
          <button class="nav-btn" id="nextBtn" ${state.slideIdx >= post.slides.length - 1 ? "disabled" : ""}>Next →</button>
        </div>
        <div class="stage">
          <div class="stage-frame">
            <img src="${slide[imgKey]}" alt="P${slide.index}" />
          </div>
          <div class="stage-caption">
            <strong>P${slide.index} / ${post.slides.length}</strong>（${escapeHtml(slide.type)}）：${escapeHtml(slide.caption)}
          </div>
        </div>
        <div class="kbd-hint">提示：支持键盘 ← / → 方向键快速翻页</div>
      `;

      document.getElementById("prevBtn").onclick = () => stepSlide(-1);
      document.getElementById("nextBtn").onclick = () => stepSlide(1);
      panel.querySelectorAll(".dot").forEach(d => {
        d.onclick = () => { state.slideIdx = Number(d.dataset.sidx); renderViewer(); };
      });
    }

    function stepSlide(delta) {
      const post = getCurrentPost();
      if (!post) return;
      const next = state.slideIdx + delta;
      if (next >= 0 && next < post.slides.length) {
        state.slideIdx = next;
        renderViewer();
      }
    }

    function renderCopy() {
      const post = getCurrentPost();
      const container = document.getElementById("copySections");
      container.innerHTML = "";
      if (!post) return;

      const data = state.copyTab === "xhs" ? post.copyXhs : post.copyWechat;
      if (!data) return;

      // 1. 备选标题（每条独立复制）
      if (data.titles && data.titles.length > 0) {
        const card = document.createElement("div");
        card.className = "copy-card";
        card.innerHTML = `
          <div class="copy-card-head">
            <div class="copy-card-title">📌 备选标题（点击单条直接复制）</div>
          </div>
          <div class="title-list"></div>
        `;
        const list = card.querySelector(".title-list");
        data.titles.forEach(item => {
          const row = document.createElement("div");
          row.className = "title-item";
          const tLen = item.text.length;
          const badgeHtml = item.badge ? `<span class="rec-badge">${escapeHtml(item.badge)}</span>` : "";
          const lenBadgeHtml = `<span class="char-badge ${tLen > 20 ? "over" : ""}">${tLen}/20字</span>`;
          row.innerHTML = `
            <div class="title-text-wrap">${escapeHtml(item.text)}${lenBadgeHtml}${badgeHtml}</div>
            <button class="copy-btn">复制</button>
          `;
          row.querySelector("button").onclick = (e) => copyToClipboard(item.text, e.target);
          list.appendChild(row);
        });
        container.appendChild(card);
      }

      // 2. 正文内容（纯文本）
      if (data.body) {
        const card = document.createElement("div");
        card.className = "copy-card";
        const hasTags = Boolean(data.tags);
        const combinedText = hasTags ? `${data.body}\n\n${data.tags}` : data.body;
        const totalLen = combinedText.length;
        const bodyLenBadge = `<span class="char-badge ${totalLen > 1000 ? "over" : ""}">${hasTags ? "含标签 " : ""}${totalLen}/1000字</span>`;
        card.innerHTML = `
          <div class="copy-card-head">
            <div class="copy-card-title">📝 正文内容${bodyLenBadge}</div>
            <div class="copy-card-actions">
              <button class="copy-btn" id="copyBodyBtn">复制正文</button>
              ${hasTags ? '<button class="copy-btn secondary" id="copyBodyTagsBtn">正文+标签</button>' : ""}
            </div>
          </div>
          <div class="plain-text-box">${escapeHtml(data.body)}</div>
        `;
        card.querySelector("#copyBodyBtn").onclick = (e) => copyToClipboard(data.body, e.target);
        if (hasTags) {
          card.querySelector("#copyBodyTagsBtn").onclick = (e) =>
            copyToClipboard(combinedText, e.target);
        }
        container.appendChild(card);
      }

      // 3. 推荐标签（纯文本）
      if (data.tags) {
        const card = document.createElement("div");
        card.className = "copy-card";
        card.innerHTML = `
          <div class="copy-card-head">
            <div class="copy-card-title">🏷️ 推荐标签</div>
            <button class="copy-btn">复制标签</button>
          </div>
          <div class="tags-box">${escapeHtml(data.tags)}</div>
        `;
        card.querySelector("button").onclick = (e) => copyToClipboard(data.tags, e.target);
        container.appendChild(card);
      }

      // 4. 评论区回复模板（每条独立复制）
      if (data.replies && data.replies.length > 0) {
        const card = document.createElement("div");
        card.className = "copy-card";
        card.innerHTML = `
          <div class="copy-card-head">
            <div class="copy-card-title">💬 评论区合规回复模板</div>
          </div>
          <div class="reply-list"></div>
        `;
        const list = card.querySelector(".reply-list");
        data.replies.forEach(item => {
          const row = document.createElement("div");
          row.className = "reply-item";
          row.innerHTML = `
            <div class="reply-item-head">
              <span class="reply-label">${escapeHtml(item.label)}</span>
              <button class="copy-btn secondary">复制回复</button>
            </div>
            <div class="reply-text">${escapeHtml(item.text)}</div>
          `;
          row.querySelector("button").onclick = (e) => copyToClipboard(item.text, e.target);
          list.appendChild(row);
        });
        container.appendChild(card);
      }
    }

    function syncSegmentButtons() {
      document.querySelectorAll("#platformSwitch button").forEach(b =>
        b.classList.toggle("active", b.dataset.platform === state.platform)
      );
      document.querySelectorAll("#viewSwitch button").forEach(b =>
        b.classList.toggle("active", b.dataset.view === state.view)
      );
      document.querySelectorAll("#copySwitch button").forEach(b =>
        b.classList.toggle("active", b.dataset.copy === state.copyTab)
      );
    }

    function renderAll() {
      const post = getCurrentPost();
      document.getElementById("postTitle").textContent = post ? `${post.volLabel}｜${post.title}` : "80号慢巴士";
      const metaEl = document.getElementById("postMeta");
      if (post) {
        const badgeClass = post.published ? "is-published" : "is-draft";
        const badgeText = post.published ? "已发布" : "待发布";
        metaEl.innerHTML = `<span class="pub-status-badge ${badgeClass}">${badgeText}</span>${escapeHtml(post.seriesTag)} · 微信版 ${post.wechatCount}/${post.totalSlides} 张 · 小红书版 ${post.xhsCount}/${post.totalSlides} 张`;
      } else {
        metaEl.textContent = "";
      }
      renderTabs();
      syncSegmentButtons();
      renderViewer();
      renderCopy();
    }

    document.querySelectorAll("#platformSwitch button").forEach(b => {
      b.onclick = () => {
        state.platform = b.dataset.platform;
        state.copyTab = state.platform;
        syncSegmentButtons();
        renderViewer();
        renderCopy();
      };
    });
    document.querySelectorAll("#viewSwitch button").forEach(b => {
      b.onclick = () => { state.view = b.dataset.view; syncSegmentButtons(); renderViewer(); };
    });
    document.querySelectorAll("#copySwitch button").forEach(b => {
      b.onclick = () => {
        state.copyTab = b.dataset.copy;
        state.platform = state.copyTab;
        syncSegmentButtons();
        renderViewer();
        renderCopy();
      };
    });

    window.addEventListener("keydown", (e) => {
      if (state.view !== "carousel") return;
      if (e.key === "ArrowLeft") stepSlide(-1);
      if (e.key === "ArrowRight") stepSlide(1);
    });

    renderAll();
  </script>
</body>
</html>
"""


def build_showcase() -> Path:
    posts = collect_posts()
    posts_json = json.dumps(posts, ensure_ascii=False).replace("</script>", "<\\/script>")
    html = HTML_TEMPLATE.replace("__POSTS_JSON__", posts_json)
    OUTPUT_HTML.write_text(html, encoding="utf-8")
    print(f"Showcase built -> {OUTPUT_HTML} ({len(posts)} posts indexed)")
    return OUTPUT_HTML


if __name__ == "__main__":
    build_showcase()
