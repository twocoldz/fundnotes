#!/usr/bin/env python3
"""
Build an interactive local HTML gallery (`showcase.html`) for all posts in `posts/`
and videos in `videos/`.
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
VIDEOS_DIR = REPO_ROOT / "videos"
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
                "kind": "post",
                "isVideo": False,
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


def _move_trailing_hashtags(parsed: dict) -> dict:
    """If tags section is empty and body ends with a standalone #tag line, split it into tags."""
    if parsed.get("tags") or not parsed.get("body"):
        return parsed
    lines = parsed["body"].splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and re.match(r"^(?:#[^\s#]+\s*)+$", lines[-1].strip()):
        tags_line = re.sub(r"\s+", " ", lines.pop()).strip()
        while lines and not lines[-1].strip():
            lines.pop()
        parsed["tags"] = tags_line
        parsed["body"] = "\n".join(lines).strip()
    return parsed


def parse_video_script_copy(script_text: str) -> tuple[dict, dict]:
    """Extract Xiaohongshu and WeChat Video copy blocks from a video script.md."""
    empty_xhs = parse_copy_markdown("")
    empty_wc = parse_copy_markdown("")
    if not script_text.strip():
        return empty_xhs, empty_wc

    xhs_parsed = empty_xhs
    wc_parsed = empty_wc
    parts = re.split(r"(?m)^###\s+(.+)$", script_text)
    for i in range(1, len(parts), 2):
        heading = parts[i].strip()
        body = parts[i + 1] if i + 1 < len(parts) else ""
        # Guard against trailing level-2 headings belonging to a later section
        body = re.split(r"(?m)^##\s+", body, maxsplit=1)[0]
        promoted = re.sub(r"(?m)^####\s+", "## ", body)
        if "小红书" in heading:
            xhs_parsed = _move_trailing_hashtags(parse_copy_markdown(promoted))
        elif "微信" in heading or "视频号" in heading:
            wc_parsed = _move_trailing_hashtags(parse_copy_markdown(promoted))
    return xhs_parsed, wc_parsed


def _extract_video_title_from_script(script_text: str, fallback: str) -> str:
    m = re.search(r"视频标题\*\*\s*[：:]\s*《([^》]+)》", script_text)
    if m:
        return m.group(1).strip()
    m = re.search(r"(?m)^#\s+(.+)$", script_text)
    if m:
        return strip_markdown(m.group(1)).strip()
    return fallback


def collect_videos() -> list[dict]:
    items: list[dict] = []
    if not VIDEOS_DIR.exists():
        return items

    for video_dir in sorted(VIDEOS_DIR.iterdir()):
        if not video_dir.is_dir():
            continue
        dist_dir = video_dir / "dist"
        mp4_files = sorted(dist_dir.glob("*.mp4")) if dist_dir.exists() else []
        meta_file = video_dir / "meta.json"
        script_file = video_dir / "script.md"
        timeline_file = video_dir / "data" / "timeline.json"

        if not (mp4_files or script_file.exists() or meta_file.exists()):
            continue

        slug = video_dir.name
        v_match = re.match(r"^v(\d+)-", slug, flags=re.IGNORECASE)
        if v_match:
            v_num = int(v_match.group(1))
            default_label = f"V{v_num:02d}"
            sort_key = (2, v_num, slug)
        else:
            default_label = slug
            sort_key = (3, 0, slug)

        meta: dict = {}
        if meta_file.exists():
            meta = json.loads(meta_file.read_text(encoding="utf-8"))

        script_text = script_file.read_text(encoding="utf-8") if script_file.exists() else ""
        vol_label = str(meta.get("id") or default_label).strip()
        title = str(meta.get("title") or _extract_video_title_from_script(script_text, slug)).strip()
        series_tag = str(meta.get("seriesTag") or f"80号慢巴士 · {vol_label} 竖屏视频").strip()
        resolution = str(meta.get("resolution") or "1080×1920").strip()
        fps = int(meta.get("fps") or 30)

        tracks_raw: list[tuple[int, dict]] = []
        for mp4 in mp4_files:
            stem_lower = mp4.stem.lower()
            if "bgm-only" in stem_lower:
                key, label, order = "bgm", "纯 BGM 无旁白版", 1
            else:
                # Primary voice+BGM track
                key, label, order = ("voice", "AI 旁白完整版", 0) if not any(t[1]["key"] == "voice" for t in tracks_raw) else (mp4.stem, mp4.stem, 2)
            tracks_raw.append(
                (
                    order,
                    {
                        "key": key,
                        "label": label,
                        "filename": mp4.name,
                        "src": f"videos/{slug}/dist/{mp4.name}?v={file_version_hash(mp4)}",
                        "sizeMb": round(mp4.stat().st_size / (1024 * 1024), 2),
                    },
                )
            )
        tracks_raw.sort(key=lambda t: (t[0], t[1]["filename"]))
        tracks = [t[1] for t in tracks_raw]

        poster = ""
        for p_name in ("poster.jpg", "poster.png"):
            p_path = dist_dir / p_name
            if p_path.exists():
                poster = f"videos/{slug}/dist/{p_name}?v={file_version_hash(p_path)}"
                break

        srt_path = dist_dir / "subtitles.srt"
        srt_url = f"videos/{slug}/dist/subtitles.srt?v={file_version_hash(srt_path)}" if srt_path.exists() else ""

        duration_sec = 0.0
        voice = ""
        rate = ""
        chapters: list[dict] = []
        if timeline_file.exists():
            tl = json.loads(timeline_file.read_text(encoding="utf-8"))
            duration_sec = float(tl.get("total_duration") or 0.0)
            voice = str(tl.get("voice") or "")
            rate = str(tl.get("rate") or "")
            for scene in tl.get("scenes") or []:
                chapters.append(
                    {
                        "id": str(scene.get("id") or ""),
                        "title": str(scene.get("title") or ""),
                        "start": float(scene.get("start") or 0.0),
                        "end": float(scene.get("end") or 0.0),
                        "duration": float(scene.get("duration") or 0.0),
                    }
                )

        xhs_md = video_dir / "copy-xhs.md"
        wc_md = video_dir / "copy-wechat.md"
        script_xhs, script_wc = parse_video_script_copy(script_text)
        copy_xhs_parsed = parse_copy_markdown(xhs_md.read_text(encoding="utf-8")) if xhs_md.exists() else script_xhs
        copy_wechat_parsed = parse_copy_markdown(wc_md.read_text(encoding="utf-8")) if wc_md.exists() else script_wc

        mtimes = [p.stat().st_mtime for p in mp4_files]
        for extra_file in (meta_file, script_file):
            if extra_file.exists():
                mtimes.append(extra_file.stat().st_mtime)
        updated_at = int(max(mtimes)) if mtimes else 0

        items.append(
            {
                "kind": "video",
                "isVideo": True,
                "isSpecial": False,
                "slug": slug,
                "volLabel": vol_label,
                "seriesTag": series_tag,
                "title": title,
                "totalSlides": 0,
                "wechatCount": 0,
                "xhsCount": 0,
                "rendered": len(tracks) > 0,
                "published": bool(meta.get("published", False)),
                "updatedAt": updated_at,
                "slides": [],
                "resolution": resolution,
                "fps": fps,
                "durationSec": round(duration_sec, 3),
                "voice": voice,
                "rate": rate,
                "poster": poster,
                "srtUrl": srt_url,
                "tracks": tracks,
                "chapters": chapters,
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
  <meta name="robots" content="noindex, nofollow" />
  <title>80号慢巴士 · 图文与视频 Showcase</title>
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
      --teal: #5FB3D4;
      --teal-deep: #1E4E63;
      --radius: 16px;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    [hidden] { display: none !important; }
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
    .issue-tab.video {
      border-color: rgba(95, 179, 212, 0.5);
      color: #9DD5EC;
    }
    .issue-tab.video.active {
      background: var(--teal-deep);
      color: #FFFFFF;
      border-color: var(--teal);
    }
    .archive-toggle {
      appearance: none;
      border: 1px dashed rgba(255, 255, 255, 0.28);
      background: rgba(26, 31, 29, 0.72);
      color: var(--muted);
      padding: 7px 13px;
      border-radius: 999px;
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 5px;
      transition: all 0.15s ease;
    }
    .archive-toggle:hover {
      color: var(--text);
      border-color: rgba(255, 255, 255, 0.48);
    }
    .archive-toggle.expanded {
      border-style: solid;
      border-color: rgba(255, 255, 255, 0.34);
      background: var(--surface-2);
      color: var(--text);
    }
    .archive-toggle.has-active {
      border-style: solid;
      border-color: rgba(74, 222, 128, 0.55);
      background: rgba(49, 92, 75, 0.55);
      color: #DCFCE7;
    }
    .published-drawer {
      background: #151918;
      border-bottom: 1px solid var(--border);
      padding: 12px 24px;
    }
    .published-drawer-inner {
      max-width: 1400px;
      margin: 0 auto;
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }
    .published-drawer-label {
      font-size: 12px;
      font-weight: 700;
      color: var(--muted);
      margin-right: 4px;
      white-space: nowrap;
    }
    .published-drawer .issue-tab:not(.active) {
      opacity: 0.8;
      padding: 6px 12px;
      font-size: 12.5px;
    }
    .published-drawer .issue-tab:not(.active):hover { opacity: 1; }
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
    .dl-btn {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      text-decoration: none;
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--text);
      padding: 7px 12px;
      border-radius: 9px;
      font-size: 12.5px;
      font-weight: 600;
      white-space: nowrap;
      transition: all 0.15s ease;
    }
    .dl-btn:hover {
      border-color: var(--teal);
      background: #1B333E;
      color: #FFFFFF;
    }
    .dl-btn.primary {
      border-color: var(--teal);
      background: var(--teal-deep);
      color: #FFFFFF;
    }
    .dl-btn.primary:hover { background: #266079; }

    /* Video Player */
    .video-stage {
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 14px;
    }
    .video-frame {
      width: 100%;
      max-width: 390px;
      aspect-ratio: 9 / 16;
      max-height: 74vh;
      background: #0D0F0E;
      border-radius: 14px;
      overflow: hidden;
      border: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .video-frame video {
      width: 100%;
      height: 100%;
      object-fit: contain;
      display: block;
      background: #0D0F0E;
    }
    .video-toolbar {
      width: 100%;
      max-width: 560px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
      background: #121614;
      border: 1px solid var(--border);
      border-radius: 11px;
      padding: 8px 12px;
    }
    .speed-switch {
      display: inline-flex;
      align-items: center;
      gap: 4px;
    }
    .speed-switch button {
      appearance: none;
      border: 1px solid transparent;
      background: transparent;
      color: var(--muted);
      padding: 4px 8px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.15s ease;
    }
    .speed-switch button:hover { color: var(--text); }
    .speed-switch button.active {
      background: var(--surface-2);
      border-color: var(--teal);
      color: #CBEAF7;
    }
    .video-stats {
      display: inline-flex;
      align-items: center;
      gap: 10px;
      font-size: 12px;
      color: var(--muted);
      font-variant-numeric: tabular-nums;
    }
    .chapter-section {
      width: 100%;
      max-width: 560px;
      background: #121614;
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 14px;
    }
    .chapter-head {
      font-size: 12.5px;
      font-weight: 700;
      color: var(--teal);
      margin-bottom: 10px;
    }
    .chapter-list {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    .chapter-pill {
      appearance: none;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      padding: 6px 10px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
      transition: all 0.15s ease;
    }
    .chapter-pill:hover {
      color: var(--text);
      border-color: rgba(95, 179, 212, 0.55);
    }
    .chapter-pill.active {
      background: var(--teal-deep);
      border-color: var(--teal);
      color: #FFFFFF;
    }
    .ch-time {
      font-variant-numeric: tabular-nums;
      opacity: 0.85;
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
      touch-action: manipulation;
      min-height: 30px;
      transition: background 0.15s ease, border-color 0.15s ease, color 0.15s ease;
    }
    .copy-btn:hover { background: var(--green); }
    .copy-btn.secondary {
      background: var(--surface-2);
      border-color: var(--border);
      color: var(--text);
    }
    .copy-btn.secondary:hover { border-color: var(--amber); }
    .copy-btn.copied,
    .copy-btn.copied:hover {
      background: #2D7A58;
      border-color: #4ADE80;
      color: #FFFFFF;
    }
    .copy-btn.copy-failed,
    .copy-btn.copy-failed:hover {
      background: #6B3B2B;
      border-color: #F59E0B;
      color: #FDE68A;
    }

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

    .notice-banner {
      padding: 9px 24px;
      font-size: 12.5px;
      line-height: 1.55;
      border-bottom: 1px solid var(--border);
      background: rgba(26, 31, 29, 0.88);
      color: var(--muted);
    }
    .notice-banner.is-draft {
      background: rgba(107, 77, 24, 0.24);
      border-bottom-color: rgba(200, 160, 88, 0.4);
      color: #EBD4A2;
    }
    .notice-banner strong {
      color: var(--text);
      font-weight: 600;
    }
    .notice-banner.is-draft strong {
      color: #F6E6BF;
    }
    .notice-banner a {
      color: #9DD5EC;
      text-decoration: underline;
      text-underline-offset: 2px;
    }
    .notice-contact {
      margin-left: 8px;
      white-space: nowrap;
    }
    .site-footer {
      margin-top: auto;
      border-top: 1px solid var(--border);
      background: rgba(18, 21, 20, 0.94);
      padding: 16px 24px 26px;
      font-size: 12px;
      color: var(--muted);
      line-height: 1.7;
    }
    .site-footer-inner {
      max-width: 1440px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .site-footer strong {
      color: var(--text);
      font-weight: 600;
    }
    .site-footer a {
      color: #9DD5EC;
      text-decoration: none;
    }
    .site-footer a:hover {
      text-decoration: underline;
    }

    .showcase-toast {
      position: fixed;
      bottom: 22px;
      left: 50%;
      transform: translateX(-50%) translateY(14px);
      max-width: calc(100vw - 32px);
      padding: 9px 16px;
      border-radius: 999px;
      background: rgba(26, 36, 32, 0.96);
      border: 1px solid rgba(74, 222, 128, 0.45);
      color: #DCFCE7;
      font-size: 13px;
      font-weight: 600;
      text-align: center;
      box-shadow: 0 10px 28px rgba(0, 0, 0, 0.45);
      opacity: 0;
      pointer-events: none;
      transition: opacity 0.18s ease, transform 0.18s ease;
      z-index: 80;
    }
    .showcase-toast.show {
      opacity: 1;
      transform: translateX(-50%) translateY(0);
    }
    .showcase-toast.is-warn {
      background: rgba(58, 38, 20, 0.97);
      border-color: rgba(245, 158, 11, 0.55);
      color: #FDE68A;
    }

    .copy-modal-backdrop {
      position: fixed;
      inset: 0;
      z-index: 90;
      background: rgba(8, 11, 10, 0.72);
      backdrop-filter: blur(4px);
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 16px;
    }
    .copy-modal {
      width: min(560px, 100%);
      max-height: calc(100vh - 32px);
      overflow-y: auto;
      background: var(--surface);
      border: 1px solid rgba(255, 255, 255, 0.16);
      border-radius: 16px;
      padding: 18px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.55);
      display: flex;
      flex-direction: column;
      gap: 12px;
    }
    .copy-modal-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }
    .copy-modal-head h2 {
      font-size: 15.5px;
      font-weight: 700;
      color: var(--amber);
    }
    .copy-modal-close {
      appearance: none;
      border: 1px solid var(--border);
      background: var(--surface-2);
      color: var(--muted);
      width: 30px;
      height: 30px;
      border-radius: 8px;
      font-size: 16px;
      line-height: 1;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      touch-action: manipulation;
    }
    .copy-modal-close:hover {
      color: var(--text);
      border-color: rgba(255, 255, 255, 0.35);
    }
    .copy-modal-hint {
      font-size: 12.5px;
      line-height: 1.55;
      color: var(--muted);
    }
    .copy-modal-textarea {
      width: 100%;
      min-height: 160px;
      max-height: 45vh;
      padding: 12px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: #0F1311;
      color: #F0F4F2;
      font-family: inherit;
      font-size: 16px;
      line-height: 1.6;
      resize: vertical;
      user-select: text;
      -webkit-user-select: text;
    }
    .copy-modal-textarea:focus {
      outline: none;
      border-color: var(--amber);
    }
    .copy-modal-actions {
      display: flex;
      align-items: center;
      justify-content: flex-end;
      gap: 8px;
      flex-wrap: wrap;
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="brand">
      <span>🚌 80号慢巴士 · Showcase</span>
      <span class="brand-badge">图文 · 视频画廊</span>
      <a class="dl-btn" href="backtest.html" style="margin-left:6px;">📊 回测工具</a>
    </div>
    <nav class="issue-tabs" id="issueTabs"></nav>
  </header>

  <section class="published-drawer" id="publishedDrawer" hidden>
    <div class="published-drawer-inner" id="publishedDrawerInner"></div>
  </section>

  <div class="notice-banner" id="noticeBanner" role="note"></div>

  <section class="controls-bar">
    <div class="post-heading">
      <h1 id="postTitle">加载中...</h1>
      <p id="postMeta"></p>
    </div>
    <div class="control-group" id="postControls">
      <div class="segmented" id="platformSwitch">
        <button data-platform="xhs" class="active">小红书合规版（无码）</button>
        <button data-platform="wechat">微信贴图版（网页二维码）</button>
      </div>
      <div class="segmented" id="viewSwitch">
        <button data-view="carousel" class="active">轮播预览</button>
        <button data-view="grid">全图平铺</button>
      </div>
    </div>
    <div class="control-group" id="videoControls" hidden>
      <div class="segmented" id="videoTrackSwitch"></div>
      <a class="dl-btn primary" id="downloadMp4Btn" href="#" download>⬇ 下载 MP4</a>
      <a class="dl-btn" id="downloadSrtBtn" href="#" download hidden>⬇ 字幕 SRT</a>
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

  <footer class="site-footer">
    <div class="site-footer-inner">
      <div>© 2026 <strong>80号慢巴士</strong> · 原创图文/视频/文案及「80号慢巴士 / 阿慢车长」素材（含待发布预览稿）遵循 <a href="https://creativecommons.org/licenses/by-nc-nd/4.0/" target="_blank" rel="noopener noreferrer"><strong>CC BY-NC-ND 4.0</strong></a>，代码与工具遵循 <a href="https://polyformproject.org/licenses/noncommercial/1.0.0" target="_blank" rel="noopener noreferrer"><strong>PolyForm Noncommercial 1.0.0</strong></a>。未经授权禁止商用、洗稿或二次改写分发；非商用分享/引用请清晰注明出处「<strong>80号慢巴士</strong>」并附原链接。商用与授权联系：<a href="mailto:eightypoints@hotmail.com">eightypoints@hotmail.com</a> · <a href="https://github.com/twocoldz/fundnotes/blob/main/LICENSE" target="_blank" rel="noopener noreferrer">查看完整 LICENSE</a></div>
      <div>免责声明：本站内容、公开市场数据及配套统计工具均可能存在延迟、疏漏或计算误差，仅作基金通识科普与研究参考，<strong>不构成任何投资建议或风险保证</strong>；历史回测不代表未来表现，投资决策与风险由使用者自行核验并承担。</div>
    </div>
  </footer>

  <div class="showcase-toast" id="showcaseToast" role="status" aria-live="polite"></div>

  <div class="copy-modal-backdrop" id="copyFallbackModal" hidden role="dialog" aria-modal="true" aria-labelledby="copyModalTitle">
    <div class="copy-modal">
      <div class="copy-modal-head">
        <h2 id="copyModalTitle">📋 手动复制文本</h2>
        <button class="copy-modal-close" id="copyModalCloseBtn" type="button" aria-label="关闭">×</button>
      </div>
      <p class="copy-modal-hint">当前浏览器或内置窗口限制了自动写入剪贴板。你可以点击「重试一键复制」，或直接全选后长按 / Ctrl+C（⌘+C）复制下方文本：</p>
      <textarea class="copy-modal-textarea" id="copyFallbackText" readonly rows="8"></textarea>
      <div class="copy-modal-actions">
        <button class="copy-btn secondary" id="copyModalSelectBtn" type="button">全选文本</button>
        <button class="copy-btn" id="copyModalRetryBtn" type="button">重试一键复制</button>
        <button class="copy-btn secondary" id="copyModalDoneBtn" type="button">关闭</button>
      </div>
    </div>
  </div>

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

    const allPublished = POSTS.length > 0 && POSTS.every(p => p.published);
    const defaultIdx = Math.max(0, pickDefaultPostIdx());
    const defaultItem = POSTS[defaultIdx];

    const state = {
      postIdx: defaultIdx,
      platform: "xhs",
      view: "carousel",
      slideIdx: 0,
      copyTab: "xhs",
      showPublished: allPublished,
      videoTrackKey: (defaultItem && defaultItem.kind === "video" && defaultItem.tracks && defaultItem.tracks[0]) ? defaultItem.tracks[0].key : "",
      playbackRate: 1
    };

    function getCurrentPost() { return POSTS[state.postIdx]; }

    function escapeHtml(str) {
      return String(str || "")
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function formatTime(sec) {
      const s = Math.max(0, Math.floor(Number(sec) || 0));
      const mm = String(Math.floor(s / 60)).padStart(2, "0");
      const ss = String(s % 60).padStart(2, "0");
      return `${mm}:${ss}`;
    }

    function getActiveVideoTrack(item) {
      if (!item || !item.tracks || !item.tracks.length) return null;
      return item.tracks.find(t => t.key === state.videoTrackKey) || item.tracks[0];
    }

    let clipboardApiUnavailable = false;
    const copyBtnTimers = new WeakMap();
    let toastTimer = null;

    function showShowcaseToast(msg, isWarn = false) {
      const el = document.getElementById("showcaseToast");
      if (!el) return;
      el.textContent = msg;
      el.classList.toggle("is-warn", Boolean(isWarn));
      el.classList.add("show");
      clearTimeout(toastTimer);
      toastTimer = setTimeout(() => el.classList.remove("show"), isWarn ? 2800 : 1800);
    }

    function isIOSDevice() {
      const ua = navigator.userAgent || "";
      return /iPad|iPhone|iPod/i.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    }

    function selectTextareaContents(ta) {
      if (!ta) return;
      try {
        ta.focus({ preventScroll: true });
      } catch {
        try { ta.focus(); } catch {}
      }
      const len = ta.value.length;
      if (isIOSDevice()) {
        const prevEditable = ta.contentEditable;
        const prevReadOnly = ta.readOnly;
        ta.contentEditable = "true";
        ta.readOnly = false;
        try {
          const range = document.createRange();
          range.selectNodeContents(ta);
          const sel = window.getSelection();
          if (sel) {
            sel.removeAllRanges();
            sel.addRange(range);
          }
          ta.setSelectionRange(0, len);
        } catch {
          try { ta.select(); } catch {}
        } finally {
          ta.contentEditable = prevEditable;
          ta.readOnly = prevReadOnly;
        }
      } else {
        try { ta.select(); } catch {}
        try { ta.setSelectionRange(0, len); } catch {}
      }
    }

    function execCopyFallback(text) {
      const prevActive = document.activeElement;
      const scrollX = window.scrollX;
      const scrollY = window.scrollY;
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.setAttribute("aria-hidden", "true");
      ta.style.position = "fixed";
      ta.style.top = "0";
      ta.style.left = "0";
      ta.style.width = "2em";
      ta.style.height = "2em";
      ta.style.padding = "0";
      ta.style.border = "none";
      ta.style.outline = "none";
      ta.style.boxShadow = "none";
      ta.style.background = "transparent";
      ta.style.opacity = "0";
      ta.style.fontSize = "16px";
      ta.style.pointerEvents = "none";
      document.body.appendChild(ta);

      let ok = false;
      try {
        selectTextareaContents(ta);
        ok = Boolean(document.execCommand("copy"));
      } catch {
        ok = false;
      } finally {
        const sel = window.getSelection ? window.getSelection() : null;
        if (sel && sel.removeAllRanges) {
          try { sel.removeAllRanges(); } catch {}
        }
        document.body.removeChild(ta);
        if (prevActive && prevActive !== document.body && typeof prevActive.focus === "function") {
          try {
            prevActive.focus({ preventScroll: true });
          } catch {
            try { prevActive.focus(); } catch {}
          }
        }
        if (window.scrollX !== scrollX || window.scrollY !== scrollY) {
          window.scrollTo(scrollX, scrollY);
        }
      }
      return ok;
    }

    function writeClipboardAsync(text, timeoutMs = 1500) {
      return new Promise((resolve, reject) => {
        let settled = false;
        const timer = setTimeout(() => {
          if (settled) return;
          settled = true;
          reject(new Error("Clipboard write timeout"));
        }, timeoutMs);
        try {
          Promise.resolve(navigator.clipboard.writeText(text)).then(
            () => {
              if (settled) return;
              settled = true;
              clearTimeout(timer);
              resolve();
            },
            (err) => {
              if (settled) return;
              settled = true;
              clearTimeout(timer);
              reject(err);
            }
          );
        } catch (err) {
          if (settled) return;
          settled = true;
          clearTimeout(timer);
          reject(err);
        }
      });
    }

    function shouldPreferSyncFallback() {
      const ua = navigator.userAgent || "";
      return (
        clipboardApiUnavailable ||
        !window.isSecureContext ||
        !navigator.clipboard ||
        typeof navigator.clipboard.writeText !== "function" ||
        (window.location && window.location.protocol === "file:") ||
        /MicroMessenger|QQ\/|Weibo|DingTalk|Lark|Feishu|xhs/i.test(ua)
      );
    }

    function setCopyBtnFeedback(btn, success) {
      if (!btn) return;
      if (!btn.dataset.origLabel) btn.dataset.origLabel = btn.textContent;
      const prevTimer = copyBtnTimers.get(btn);
      if (prevTimer) clearTimeout(prevTimer);
      btn.classList.remove("copied", "copy-failed");
      if (success) {
        btn.textContent = "已复制 ✓";
        btn.classList.add("copied");
      } else {
        btn.textContent = "请手动复制";
        btn.classList.add("copy-failed");
      }
      const nextTimer = setTimeout(() => {
        btn.textContent = btn.dataset.origLabel;
        btn.classList.remove("copied", "copy-failed");
        copyBtnTimers.delete(btn);
      }, 1500);
      copyBtnTimers.set(btn, nextTimer);
    }

    function openCopyFallbackModal(text) {
      const modal = document.getElementById("copyFallbackModal");
      const ta = document.getElementById("copyFallbackText");
      if (!modal || !ta) return;
      ta.value = text;
      modal.hidden = false;
      requestAnimationFrame(() => selectTextareaContents(ta));
    }

    function closeCopyFallbackModal() {
      const modal = document.getElementById("copyFallbackModal");
      if (modal) modal.hidden = true;
    }

    (function bindCopyFallbackModal() {
      const modal = document.getElementById("copyFallbackModal");
      const ta = document.getElementById("copyFallbackText");
      const closeBtn = document.getElementById("copyModalCloseBtn");
      const doneBtn = document.getElementById("copyModalDoneBtn");
      const selectBtn = document.getElementById("copyModalSelectBtn");
      const retryBtn = document.getElementById("copyModalRetryBtn");
      if (!modal || !ta) return;
      if (closeBtn) closeBtn.onclick = closeCopyFallbackModal;
      if (doneBtn) doneBtn.onclick = closeCopyFallbackModal;
      modal.addEventListener("click", (e) => {
        if (e.target === modal) closeCopyFallbackModal();
      });
      if (selectBtn) {
        selectBtn.onclick = () => {
          selectTextareaContents(ta);
          showShowcaseToast("已全选，请长按或按 Ctrl+C / ⌘+C 复制");
        };
      }
      if (retryBtn) {
        retryBtn.onclick = () => {
          const ok = execCopyFallback(ta.value);
          if (ok) {
            closeCopyFallbackModal();
            showShowcaseToast("已复制到剪贴板 ✓");
          } else {
            selectTextareaContents(ta);
            showShowcaseToast("仍受浏览器限制，请手动长按或按 Ctrl+C / ⌘+C 复制", true);
          }
        };
      }
    })();

    async function copyToClipboard(text, btn) {
      const value = String(text ?? "");
      if (!value) return false;
      const canUseAsyncApi = Boolean(
        window.isSecureContext &&
        navigator.clipboard &&
        typeof navigator.clipboard.writeText === "function"
      );

      let ok = false;
      if (shouldPreferSyncFallback()) {
        ok = execCopyFallback(value);
        if (!ok && canUseAsyncApi) {
          try {
            await writeClipboardAsync(value);
            ok = true;
          } catch {
            ok = false;
          }
        }
      } else {
        try {
          await writeClipboardAsync(value);
          ok = true;
        } catch {
          clipboardApiUnavailable = true;
          ok = execCopyFallback(value);
        }
      }

      if (ok) {
        setCopyBtnFeedback(btn, true);
        showShowcaseToast("已复制到剪贴板 ✓");
        return true;
      }
      setCopyBtnFeedback(btn, false);
      showShowcaseToast("浏览器限制自动复制，请在弹窗中复制", true);
      openCopyFallbackModal(value);
      return false;
    }

    function buildTabHtml(p, idx) {
      let label = p.volLabel;
      let typeClass = "";
      if (p.kind === "video") {
        label = `🎬 ${p.volLabel} 视频`;
        typeClass = "video";
      } else if (p.isSpecial) {
        label = `${p.volLabel} 特别篇`;
        typeClass = "special";
      }
      const pubHtml = p.published ? '<span class="pub-tag">已发</span>' : "";
      return `
        <button class="issue-tab ${typeClass} ${idx === state.postIdx ? "active" : ""}" data-idx="${idx}">
          <span class="status-dot ${p.rendered ? "" : "pending"}"></span>
          <span>${escapeHtml(label)}</span>${pubHtml}
        </button>
      `;
    }

    function bindTabClicks(container) {
      container.querySelectorAll("button.issue-tab[data-idx]").forEach(btn => {
        btn.onclick = () => {
          const nextIdx = Number(btn.dataset.idx);
          const prevEl = document.getElementById("showcaseVideo");
          if (prevEl) prevEl.pause();
          state.postIdx = nextIdx;
          state.slideIdx = 0;
          const nextItem = getCurrentPost();
          if (nextItem && nextItem.kind === "video") {
            state.videoTrackKey = (nextItem.tracks && nextItem.tracks[0]) ? nextItem.tracks[0].key : "";
          }
          renderAll();
        };
      });
    }

    function renderTabs() {
      const topEl = document.getElementById("issueTabs");
      const drawer = document.getElementById("publishedDrawer");
      const drawerInner = document.getElementById("publishedDrawerInner");

      const unpublished = [];
      const published = [];
      POSTS.forEach((p, idx) => {
        if (p.published) published.push({ p, idx });
        else unpublished.push({ p, idx });
      });

      const cur = getCurrentPost();
      const curIsPublished = Boolean(cur && cur.published);

      let topHtml = unpublished.map(entry => buildTabHtml(entry.p, entry.idx)).join("");
      if (published.length > 0) {
        const cls = ["archive-toggle"];
        if (state.showPublished) cls.push("expanded");
        if (curIsPublished) cls.push("has-active");
        let toggleLabel = state.showPublished
          ? `📦 收起已发布 (${published.length}) ▾`
          : `📦 已发布 (${published.length}) ▸`;
        if (!state.showPublished && curIsPublished && cur) {
          toggleLabel = `📦 已发布 (${published.length}) · 当前 ${cur.volLabel} ▸`;
        }
        topHtml += `<button class="${cls.join(" ")}" id="archiveToggle" type="button" aria-expanded="${state.showPublished ? "true" : "false"}">${escapeHtml(toggleLabel)}</button>`;
      }
      topEl.innerHTML = topHtml;
      bindTabClicks(topEl);

      const toggleBtn = document.getElementById("archiveToggle");
      if (toggleBtn) {
        toggleBtn.onclick = () => {
          state.showPublished = !state.showPublished;
          renderTabs();
        };
      }

      if (published.length > 0 && state.showPublished) {
        drawer.hidden = false;
        drawerInner.innerHTML = `<span class="published-drawer-label">已发布归档（${published.length} 期）</span>` +
          published.map(entry => buildTabHtml(entry.p, entry.idx)).join("");
        bindTabClicks(drawerInner);
      } else {
        drawer.hidden = true;
        drawerInner.innerHTML = "";
      }
    }

    function syncVideoDownloadLinks(item, track) {
      const mp4Btn = document.getElementById("downloadMp4Btn");
      const srtBtn = document.getElementById("downloadSrtBtn");
      if (track) {
        mp4Btn.hidden = false;
        mp4Btn.href = track.src;
        mp4Btn.download = track.filename;
      } else {
        mp4Btn.hidden = true;
      }
      if (item && item.srtUrl) {
        srtBtn.hidden = false;
        srtBtn.href = item.srtUrl;
        srtBtn.download = `${item.slug}-subtitles.srt`;
      } else {
        srtBtn.hidden = true;
      }
    }

    function syncVideoTrackButtons(item, activeTrack) {
      const sw = document.getElementById("videoTrackSwitch");
      if (!item || !item.tracks || !item.tracks.length) {
        sw.innerHTML = "";
        return;
      }
      sw.innerHTML = item.tracks.map(t => `
        <button type="button" data-track="${escapeHtml(t.key)}" class="${activeTrack && t.key === activeTrack.key ? "active" : ""}">${escapeHtml(t.label)}</button>
      `).join("");
      sw.querySelectorAll("button").forEach(btn => {
        btn.onclick = () => switchVideoTrack(btn.dataset.track);
      });
    }

    function updateChapterHighlight(item, currentTime) {
      const chapters = (item && item.chapters) || [];
      let activeIdx = -1;
      for (let i = 0; i < chapters.length; i++) {
        const ch = chapters[i];
        const isLast = i === chapters.length - 1;
        if (currentTime >= ch.start && (isLast || currentTime < ch.end)) {
          activeIdx = i;
          break;
        }
      }
      document.querySelectorAll(".chapter-pill[data-ch-idx]").forEach(btn => {
        btn.classList.toggle("active", Number(btn.dataset.chIdx) === activeIdx);
      });
    }

    function switchVideoTrack(trackKey) {
      const item = getCurrentPost();
      if (!item || item.kind !== "video") return;
      const track = (item.tracks || []).find(t => t.key === trackKey);
      if (!track || track.key === state.videoTrackKey) return;

      state.videoTrackKey = track.key;
      const video = document.getElementById("showcaseVideo");
      if (!video) {
        renderViewer();
        return;
      }

      const prevTime = video.currentTime || 0;
      const prevRate = video.playbackRate || state.playbackRate || 1;
      const wasPlaying = !video.paused && !video.ended;

      video.addEventListener("loadedmetadata", () => {
        const target = Number.isFinite(video.duration) ? Math.min(prevTime, video.duration) : prevTime;
        if (target > 0) video.currentTime = target;
        video.playbackRate = prevRate;
        if (wasPlaying) video.play().catch(() => {});
      }, { once: true });

      video.src = track.src;
      video.load();

      document.querySelectorAll("#videoTrackSwitch button").forEach(b => {
        b.classList.toggle("active", b.dataset.track === track.key);
      });
      const sizeEl = document.getElementById("videoFileSize");
      if (sizeEl) sizeEl.textContent = `${track.sizeMb.toFixed(2)} MB`;
      syncVideoDownloadLinks(item, track);
    }

    function renderVideoViewer(item, panel) {
      const track = getActiveVideoTrack(item);
      syncVideoTrackButtons(item, track);
      syncVideoDownloadLinks(item, track);

      if (!track) {
        panel.innerHTML = `
          <div class="empty-state">
            <div>该视频目录暂未检测到已导出的 MP4 文件</div>
            <code>videos/${escapeHtml(item.slug)}/dist/</code>
          </div>
        `;
        return;
      }

      const chapters = item.chapters || [];
      const chapterHtml = chapters.length ? `
        <div class="chapter-section">
          <div class="chapter-head">🎬 章节跳转（${chapters.length} 幕）</div>
          <div class="chapter-list">
            ${chapters.map((ch, idx) => `
              <button type="button" class="chapter-pill" data-ch-idx="${idx}" data-start="${ch.start}">
                <span class="ch-time">${formatTime(ch.start)}</span>
                <span>${escapeHtml(ch.title)}</span>
              </button>
            `).join("")}
          </div>
        </div>
      ` : "";

      const speeds = [0.75, 1, 1.25, 1.5];
      panel.innerHTML = `
        <div class="video-stage">
          <div class="video-frame">
            <video id="showcaseVideo" controls playsinline preload="metadata"${item.poster ? ` poster="${item.poster}"` : ""} src="${track.src}"></video>
          </div>
          <div class="video-toolbar">
            <div class="speed-switch" id="speedSwitch">
              ${speeds.map(sp => `<button type="button" data-rate="${sp}" class="${sp === state.playbackRate ? "active" : ""}">${sp.toFixed(sp === 1 ? 1 : 2).replace(/\.00$/, ".0").replace(/(\.\d)0$/, "$1")}x</button>`).join("")}
            </div>
            <div class="video-stats">
              <span id="videoTimecode">00:00 / ${formatTime(item.durationSec)}</span>
              <span>·</span>
              <span id="videoFileSize">${track.sizeMb.toFixed(2)} MB</span>
            </div>
          </div>
          ${chapterHtml}
        </div>
      `;

      const video = document.getElementById("showcaseVideo");
      const timecodeEl = document.getElementById("videoTimecode");
      video.playbackRate = state.playbackRate || 1;

      const syncTimecode = () => {
        const total = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : item.durationSec;
        timecodeEl.textContent = `${formatTime(video.currentTime)} / ${formatTime(total)}`;
        updateChapterHighlight(item, video.currentTime || 0);
      };

      video.addEventListener("loadedmetadata", syncTimecode);
      video.addEventListener("timeupdate", syncTimecode);
      video.addEventListener("ratechange", () => {
        state.playbackRate = video.playbackRate;
        panel.querySelectorAll("#speedSwitch button").forEach(b => {
          b.classList.toggle("active", Math.abs(Number(b.dataset.rate) - state.playbackRate) < 0.01);
        });
      });

      panel.querySelectorAll("#speedSwitch button").forEach(b => {
        b.onclick = () => {
          const rate = Number(b.dataset.rate);
          state.playbackRate = rate;
          video.playbackRate = rate;
          panel.querySelectorAll("#speedSwitch button").forEach(btn => {
            btn.classList.toggle("active", btn === b);
          });
        };
      });

      panel.querySelectorAll(".chapter-pill[data-start]").forEach(btn => {
        btn.onclick = () => {
          const start = Number(btn.dataset.start) || 0;
          video.currentTime = start;
          video.play().catch(() => {});
          updateChapterHighlight(item, start);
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

      if (post.kind === "video") {
        renderVideoViewer(post, panel);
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
      if (!post || post.kind !== "post") return;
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
            <button type="button" class="copy-btn">复制</button>
          `;
          const btn = row.querySelector("button");
          btn.onclick = () => copyToClipboard(item.text, btn);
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
              <button type="button" class="copy-btn" id="copyBodyBtn">复制正文</button>
              ${hasTags ? '<button type="button" class="copy-btn secondary" id="copyBodyTagsBtn">正文+标签</button>' : ""}
            </div>
          </div>
          <div class="plain-text-box">${escapeHtml(data.body)}</div>
        `;
        const copyBodyBtn = card.querySelector("#copyBodyBtn");
        copyBodyBtn.onclick = () => copyToClipboard(data.body, copyBodyBtn);
        if (hasTags) {
          const copyBodyTagsBtn = card.querySelector("#copyBodyTagsBtn");
          copyBodyTagsBtn.onclick = () => copyToClipboard(combinedText, copyBodyTagsBtn);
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
            <button type="button" class="copy-btn">复制标签</button>
          </div>
          <div class="tags-box">${escapeHtml(data.tags)}</div>
        `;
        const copyTagsBtn = card.querySelector("button");
        copyTagsBtn.onclick = () => copyToClipboard(data.tags, copyTagsBtn);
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
              <button type="button" class="copy-btn secondary">复制回复</button>
            </div>
            <div class="reply-text">${escapeHtml(item.text)}</div>
          `;
          const replyBtn = row.querySelector("button");
          replyBtn.onclick = () => copyToClipboard(item.text, replyBtn);
          list.appendChild(row);
        });
        container.appendChild(card);
      }
    }

    function syncCopySwitchLabels(item) {
      const isVideo = Boolean(item && item.kind === "video");
      const xhsBtn = document.querySelector('#copySwitch button[data-copy="xhs"]');
      const wcBtn = document.querySelector('#copySwitch button[data-copy="wechat"]');
      if (xhsBtn) xhsBtn.textContent = isVideo ? "小红书视频文案" : "小红书文案";
      if (wcBtn) wcBtn.textContent = isVideo ? "微信视频号文案" : "公众号文案";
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
      const isVideo = Boolean(post && post.kind === "video");
      document.getElementById("postControls").hidden = isVideo;
      document.getElementById("videoControls").hidden = !isVideo;

      document.getElementById("postTitle").textContent = post ? `${post.volLabel}｜${post.title}` : "80号慢巴士";
      const metaEl = document.getElementById("postMeta");
      if (post) {
        const badgeClass = post.published ? "is-published" : "is-draft";
        const badgeText = post.published ? "已发布" : "待发布";
        if (isVideo) {
          const trackCount = (post.tracks || []).length;
          metaEl.innerHTML = `<span class="pub-status-badge ${badgeClass}">${badgeText}</span>${escapeHtml(post.seriesTag)} · ${escapeHtml(post.resolution)} · ${post.fps}fps · ${formatTime(post.durationSec)} · ${trackCount} 个音轨版本`;
        } else {
          metaEl.innerHTML = `<span class="pub-status-badge ${badgeClass}">${badgeText}</span>${escapeHtml(post.seriesTag)} · 微信版 ${post.wechatCount}/${post.totalSlides} 张 · 小红书版 ${post.xhsCount}/${post.totalSlides} 张`;
        }
      } else {
        metaEl.textContent = "";
      }
      const noticeEl = document.getElementById("noticeBanner");
      if (noticeEl) {
        const isDraft = Boolean(post && !post.published);
        noticeEl.classList.toggle("is-draft", isDraft);
        if (isDraft) {
          noticeEl.innerHTML = '⚠️ <strong>待发布预览稿</strong>：版权归 <strong>80号慢巴士</strong> 所有（CC BY-NC-ND 4.0），未经授权禁止提前搬运、洗稿或商用；非商用引用须注明出处「80号慢巴士」。内容与数据可能存在误差，仅作科普参考，不构成任何投资建议。<span class="notice-contact">授权联系：<a href="mailto:eightypoints@hotmail.com">eightypoints@hotmail.com</a></span>';
        } else {
          noticeEl.innerHTML = '📌 <strong>版权与免责声明</strong>：本站内容遵循 <strong>CC BY-NC-ND 4.0</strong>（未经授权禁止商用与二改，非商用请注明出处「80号慢巴士」）。数据与工具可能存在误差，仅作科普参考，不构成任何投资建议。<span class="notice-contact">授权联系：<a href="mailto:eightypoints@hotmail.com">eightypoints@hotmail.com</a></span>';
        }
      }
      renderTabs();
      syncCopySwitchLabels(post);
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
        const cur = getCurrentPost();
        if (cur && cur.kind === "video") {
          syncSegmentButtons();
          renderCopy();
          return;
        }
        state.platform = state.copyTab;
        syncSegmentButtons();
        renderViewer();
        renderCopy();
      };
    });

    window.addEventListener("keydown", (e) => {
      const modal = document.getElementById("copyFallbackModal");
      if (e.key === "Escape" && modal && !modal.hidden) {
        closeCopyFallbackModal();
        return;
      }
      if (modal && !modal.hidden) return;
      const activeTag = document.activeElement ? document.activeElement.tagName : "";
      if (activeTag === "INPUT" || activeTag === "TEXTAREA") return;
      const cur = getCurrentPost();
      if (!cur || cur.kind !== "post" || state.view !== "carousel") return;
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
    videos = collect_videos()
    items = posts + videos
    posts_json = json.dumps(items, ensure_ascii=False).replace("</script>", "<\\/script>")
    html = HTML_TEMPLATE.replace("__POSTS_JSON__", posts_json)
    OUTPUT_HTML.write_text(html, encoding="utf-8")
    print(f"Showcase built -> {OUTPUT_HTML} ({len(posts)} posts, {len(videos)} videos indexed)")
    return OUTPUT_HTML


if __name__ == "__main__":
    build_showcase()
