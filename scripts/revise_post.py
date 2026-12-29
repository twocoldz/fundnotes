#!/usr/bin/env python3
"""
Cloud/Local automated post reviser for fundnotes ("80号慢巴士").
Revises an existing post in `posts/` based on user instructions, re-renders
cards when needed (with self-healing retries), and refreshes `showcase.html`.

Reuses LLM providers (Tencent Cloud Token Plan OpenAI-compatible API & Gemini)
and validation utilities from `scripts/generate_post.py`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from build_showcase import COPY_BODY_MAX_LEN, COPY_TITLE_MAX_LEN
from generate_post import (
    DOCS_DIR,
    POSTS_DIR,
    README_PATH,
    REPO_ROOT,
    XHS_FORBIDDEN_TERMS,
    call_llm_json,
    get_existing_posts,
    get_existing_special_posts,
    precheck_copy,
    precheck_slides_and_xhs,
    repair_copy_with_llm,
    repair_slides_with_llm,
    resolve_llm_config,
)


def _all_post_entries() -> list[tuple[str, str, str]]:
    """Return list of (vol_label, dir_name, title) covering both regular Vol.XX and special SP.XX."""
    entries: list[tuple[str, str, str]] = []
    for vol, dir_name, title in get_existing_posts():
        entries.append((f"Vol.{vol:02d}", dir_name, title))
    for sp_num, dir_name, title in get_existing_special_posts():
        entries.append((f"SP.{sp_num:02d}", dir_name, title))
    return entries


def resolve_target_post(target: str) -> tuple[str, Path]:
    """Resolve 'latest', '7', 'Vol.07', 'SP.01', 'sp1', or dir name to (vol_label, Path)."""
    entries = _all_post_entries()
    if not entries:
        raise RuntimeError("posts/ 目录下没有任何可修改的期数。")

    raw = (target or "latest").strip()
    if not raw or raw.lower() == "latest":
        def _mtime(entry: tuple[str, str, str]) -> float:
            sf = POSTS_DIR / entry[1] / "slides.json"
            return sf.stat().st_mtime if sf.exists() else 0.0

        label, dir_name, _ = max(entries, key=_mtime)
        return label, POSTS_DIR / dir_name

    cleaned = re.sub(r"^posts/", "", raw).strip("/")

    # Match special post formats: "sp1", "sp01", "SP.01", "sp 1"
    m_sp = re.match(r"^sp\.?\s*0*(\d+)$", cleaned, flags=re.IGNORECASE)
    if m_sp:
        wanted = f"SP.{int(m_sp.group(1)):02d}"
        for label, dir_name, _ in entries:
            if label == wanted:
                return label, POSTS_DIR / dir_name

    # Match regular volume number formats: "7", "07", "007", "Vol.07", "vol 7", "Vol07"
    m_vol = re.match(r"^(?:vol\.?\s*)?0*(\d+)$", cleaned, flags=re.IGNORECASE)
    if m_vol:
        wanted = f"Vol.{int(m_vol.group(1)):02d}"
        for label, dir_name, _ in entries:
            if label == wanted:
                return label, POSTS_DIR / dir_name

    # Exact or substring directory name match
    for label, dir_name, _ in entries:
        if cleaned == dir_name or cleaned.lower() == dir_name.lower():
            return label, POSTS_DIR / dir_name
    for label, dir_name, _ in entries:
        if cleaned.lower() in dir_name.lower():
            return label, POSTS_DIR / dir_name

    available = ", ".join(f"{label} ({d})" for label, d, _ in entries)
    raise RuntimeError(f"未找到目标期数 {target!r}。当前可用期数：{available}")


def build_revision_prompts(
    vol_label: str,
    post_dir: Path,
    scope: str,
    instruction: str,
) -> tuple[str, str]:
    style_guide = (DOCS_DIR / "style-guide.md").read_text(encoding="utf-8")
    notes_md = (post_dir / "notes.md").read_text(encoding="utf-8") if (post_dir / "notes.md").exists() else ""
    slides_text = (post_dir / "slides.json").read_text(encoding="utf-8")
    copy_xhs_md = (post_dir / "copy-xhs.md").read_text(encoding="utf-8") if (post_dir / "copy-xhs.md").exists() else ""
    copy_wechat_md = (
        (post_dir / "copy-wechat.md").read_text(encoding="utf-8") if (post_dir / "copy-wechat.md").exists() else ""
    )

    if scope == "slides":
        schema_desc = """{
  "title": "修改后的本期中文标题（若封面标题未变则保持原样）",
  "slides_json": { ... 修改后的完整 slides.json 对象 ... }
}"""
        scope_rule = "本次仅修改 `slides.json`（图文卡片）。请精准落实用户的修改意见，未提及的页面与字段保持原样。"
    elif scope == "copy":
        schema_desc = """{
  "copy_xhs_md": "修改后的完整 copy-xhs.md Markdown 字符串",
  "copy_wechat_md": "修改后的完整 copy-wechat.md Markdown 字符串"
}"""
        scope_rule = "本次仅修改 `copy-xhs.md` 和 `copy-wechat.md`（双平台发布文案）。请保持与当前卡片内容一致，并精准落实用户的修改意见。"
    else:
        schema_desc = """{
  "title": "修改后的本期中文标题（若主题未变则保持原样）",
  "notes_md": "修改后的完整 notes.md Markdown 字符串",
  "slides_json": { ... 修改后的完整 slides.json 对象 ... },
  "copy_xhs_md": "修改后的完整 copy-xhs.md Markdown 字符串",
  "copy_wechat_md": "修改后的完整 copy-wechat.md Markdown 字符串"
}"""
        scope_rule = "本次同步修改全套内容（`notes.md`、`slides.json`、`copy-xhs.md`、`copy-wechat.md`），确保图文卡片、备忘笔记与双平台文案前后一致，未提及的部分保持原有水准与结构。"

    system_prompt = f"""你是「80号慢巴士（fundnotes）」的主编与视觉排版编辑，负责对已生成的基金通识科普手账内容进行精准修改。

{scope_rule}

请严格遵守以下规范：
1. 风格与合规红线：
{style_guide}

2. `slides.json` 模板兼容规范（`templates/style-c-notebook.html`，V2.1 标准 7 页版 + 上下居中聚焦 + 76×88px 安全边距）：
   - 保持合法的 `type`（`cover` / `spectrum` / `cards` / `grid_notes` / `table` / `formula_calc` / `cta`）和 `mascot`（`bus_hero` / `sloth_pointing` / `sloth_tea_calm` / `sloth_ticket_guide` / `none`）。
   - **默认 7 页标准版**（按题材可为 6–7 页，保留完整干货密度），封面顶栏自动带左上角 `80` Logo，内页内容自动上下居中；尾页双平台统一展示内容向的 `xhsTitle`/`xhsSubtitle`/`xhsCardTitle`/`xhsChecklist` 与 `xhsTicket` 互动提问，公众号 `wechatTicket` 仅填右下角轻量附注（`subtleLabel` + `qrCaption`）。
   - **V2.1 大白话减法 & 字数预算**：先说人话再放术语，避免重复复读（无需 `subtitle`/`roleBadge`/`callout`/`conductorNote` 时可直接留空）；`cover` 用 `coverPoints`（2–3 条，≤ 14 字）；`cards` bullets 每条 ≤ 22 字，`grid_notes` 便签 body 28–42 字，`table` **严格 3–4 列**且每格 ≤ 14 字，`spectrum` 最多 4 项且 desc ≤ 26 字，`conductorNote` ≤ 26 字（可用 `mascot: "none"`）。
   - **小红书防限流双平台隔离红线**：非 `cta` 内页、`cta` 页的小红书专属字段（`xhsTitle`、`xhsSubtitle`、`xhsCardTitle`、`xhsCardSubtitle`、`xhsChecklist`、`xhsTicket`、`nextEpisode`）以及 `copy-xhs.md`（标题 + 正文 + 标签 + 评论区回复模板）中**严禁出现任何产品/工具名（`八十分记账`、`FundTrack`、`小工具`、`网页版`）、跨平台导流词（`全平台同名`、`全平台搜`、`搜同名`、`主页入口`、`直达入口`）、诱导词（`关注不迷路`）及站外链接/二维码词（`微信`/`扫码`/`二维码`/`太阳码`/`加微`/`wx`/`vx`/`http://`/`https://`/`eightypoints.ai.studio`/`小程序`）**；仅 `cta` 页 `wechatTicket` 及 `copy-wechat.md` 末尾可轻量附带「八十分记账」网页版入口。
   - 严禁推荐具体基金代码、预测涨跌或承诺收益率。

3. `copy-xhs.md` 必须保留 4 个二级标题（`## 标题备选（均控制在 20 字以内）`、`## 正文文案`、`## 推荐标签（Hashtags）`、`## 评论区高频提问合规回复模板（防限流纯分享版）`）；`copy-wechat.md` 必须保留 2 个二级标题（`## 标题备选（图片消息标题，均控制在 20 字以内）`、`## 图片消息正文（简练实用版）`）。
4. **双平台标题与正文字数硬限制（小红书 & 公众号贴图号通用）**：两个文案文件的每条备选标题（去除格式与推荐角标后）必须 **严格 ≤ {COPY_TITLE_MAX_LEN} 字**（含标点/数字/英文，标题尽量不用 Emoji）；去除 Markdown 后的正文总字数（小红书含「正文文案 + 空行 + 推荐标签」，微信含官网链接/预告/免责声明及如有标签）必须 **严格 ≤ {COPY_BODY_MAX_LEN} 字**（建议 800–930 字）。

请仅返回一个合法的 JSON 对象（不要输出任何额外解释文字），结构必须为：
{schema_desc}
"""

    sections = [
        f"当前待修改期数：**{vol_label}**（目录：`posts/{post_dir.name}`）",
        f"用户的修改要求：\n{instruction.strip()}",
        f"=== 当前 slides.json ===\n{slides_text}",
    ]
    if scope in ("all", "copy"):
        sections.append(f"=== 当前 copy-xhs.md ===\n{copy_xhs_md}")
        sections.append(f"=== 当前 copy-wechat.md ===\n{copy_wechat_md}")
    if scope == "all":
        sections.append(f"=== 当前 notes.md ===\n{notes_md}")

    user_prompt = "\n\n".join(sections)
    return system_prompt, user_prompt


def update_readme_title(vol_label: str, dir_name: str, new_title: str) -> None:
    if not README_PATH.exists() or not new_title:
        return
    content = README_PATH.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"^(\|\s*\[{re.escape(vol_label)}\]\(posts/{re.escape(dir_name)}/notes\.md\)\s*\|\s*)([^|]+?)(\s*\|.*)$",
        flags=re.MULTILINE,
    )
    updated, count = pattern.subn(rf"\g<1>{new_title}\g<3>", content, count=1)
    if count and updated != content:
        README_PATH.write_text(updated, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Revise an existing fundnotes post via LLM and re-render.")
    parser.add_argument("--target", default="latest", help="Target post ('latest', '7', 'Vol.07', 'SP.01', or dir name)")
    parser.add_argument("--instruction", required=True, help="Revision instructions describing what to change")
    parser.add_argument("--scope", default="all", choices=["all", "slides", "copy"], help="Revision scope")
    parser.add_argument("--provider", default="auto", choices=["auto", "openai", "gemini"], help="LLM provider")
    parser.add_argument("--base-url", default="", help="OpenAI-compatible Base URL")
    parser.add_argument("--model", default="", help="Model ID (overrides LLM_MODEL / GEMINI_MODEL)")
    parser.add_argument("--max-retries", type=int, default=2, help="Max auto-repair retries on render failure")
    parser.add_argument("--skip-render", action="store_true", help="Write files without running render_post.py")
    args = parser.parse_args()

    if not args.instruction.strip():
        print("Error: --instruction 不能为空，请填写具体修改要求。", file=sys.stderr)
        return 1

    try:
        provider, api_key, base_url, model = resolve_llm_config(args.provider, args.model, args.base_url)
        vol_label, post_dir = resolve_target_post(args.target)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Revising {vol_label} ({post_dir.name}, scope={args.scope}, provider={provider}, model={model})...", flush=True)
    sys_prompt, user_prompt = build_revision_prompts(vol_label, post_dir, args.scope, args.instruction)
    result = call_llm_json(provider, api_key, base_url, model, sys_prompt, user_prompt)

    current_slides = json.loads((post_dir / "slides.json").read_text(encoding="utf-8"))
    current_xhs = (post_dir / "copy-xhs.md").read_text(encoding="utf-8") if (post_dir / "copy-xhs.md").exists() else ""
    current_wechat = (
        (post_dir / "copy-wechat.md").read_text(encoding="utf-8") if (post_dir / "copy-wechat.md").exists() else ""
    )

    slides_data = result.get("slides_json", current_slides) if args.scope in ("all", "slides") else current_slides
    copy_xhs_md = (
        (str(result.get("copy_xhs_md") or current_xhs).strip() + "\n")
        if args.scope in ("all", "copy")
        else current_xhs
    )
    copy_wechat_md = (
        (str(result.get("copy_wechat_md") or current_wechat).strip() + "\n")
        if args.scope in ("all", "copy")
        else current_wechat
    )
    notes_md = str(result.get("notes_md", "")).strip() + "\n" if args.scope == "all" else ""

    # Compliance, length & structure precheck
    if args.scope in ("all", "slides"):
        slide_issues = precheck_slides_and_xhs(slides_data, "")
        if slide_issues:
            print(f"Pre-check found slide issues, requesting auto-repair: {slide_issues}", flush=True)
            slides_data = repair_slides_with_llm(provider, api_key, base_url, model, slides_data, "\n".join(slide_issues))

    if args.scope in ("all", "copy"):
        copy_issues = precheck_copy(copy_xhs_md, copy_wechat_md)
        copy_max_retries = max(args.max_retries, 2)
        for copy_attempt in range(copy_max_retries):
            if not copy_issues:
                break
            print(
                f"Pre-check found copy issues (attempt {copy_attempt + 1}/{copy_max_retries}), "
                f"requesting auto-repair: {copy_issues}",
                flush=True,
            )
            copy_xhs_md, copy_wechat_md = repair_copy_with_llm(
                provider, api_key, base_url, model, copy_xhs_md, copy_wechat_md, "\n".join(copy_issues)
            )
            copy_issues = precheck_copy(copy_xhs_md, copy_wechat_md)
        if copy_issues:
            for bad in XHS_FORBIDDEN_TERMS:
                copy_xhs_md = re.sub(re.escape(bad), "", copy_xhs_md, flags=re.IGNORECASE)
            copy_issues = precheck_copy(copy_xhs_md, copy_wechat_md)
        if copy_issues:
            print("Error: Revised copy validation failed after auto-repair retries:", file=sys.stderr)
            for ci in copy_issues:
                print(f"  * {ci}", file=sys.stderr)
            return 1

    # Write modified files
    if args.scope == "all" and notes_md.strip():
        (post_dir / "notes.md").write_text(notes_md, encoding="utf-8")
    if args.scope in ("all", "slides"):
        (post_dir / "slides.json").write_text(json.dumps(slides_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.scope in ("all", "copy"):
        if copy_xhs_md.strip():
            (post_dir / "copy-xhs.md").write_text(copy_xhs_md, encoding="utf-8")
        if copy_wechat_md.strip():
            (post_dir / "copy-wechat.md").write_text(copy_wechat_md, encoding="utf-8")

    print(f"Updated files in posts/{post_dir.name}/ (scope={args.scope})", flush=True)

    # Re-render cards or refresh showcase
    if not args.skip_render:
        if args.scope in ("all", "slides"):
            rendered_ok = False
            for attempt in range(args.max_retries + 1):
                print(f"Running render_post.py (attempt {attempt + 1}/{args.max_retries + 1})...", flush=True)
                proc = subprocess.run(
                    [sys.executable, str(REPO_ROOT / "scripts" / "render_post.py"), str(post_dir), "--platform", "both"],
                    capture_output=True,
                    text=True,
                )
                print(proc.stdout)
                if proc.returncode == 0:
                    rendered_ok = True
                    break
                print(proc.stderr, file=sys.stderr)
                if attempt < args.max_retries:
                    err_text = proc.stderr or proc.stdout
                    needs_copy = args.scope == "all" and ("copy-xhs.md" in err_text or "copy-wechat.md" in err_text)
                    needs_slides = bool(re.search(r"\[(?:wechat|xhs)/\d+", err_text)) or not needs_copy
                    if needs_slides:
                        print("Attempting automatic slide repair via LLM...", flush=True)
                        slides_data = repair_slides_with_llm(provider, api_key, base_url, model, slides_data, err_text)
                        (post_dir / "slides.json").write_text(
                            json.dumps(slides_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                        )
                    if needs_copy:
                        print("Attempting automatic copy repair via LLM...", flush=True)
                        copy_xhs_md, copy_wechat_md = repair_copy_with_llm(
                            provider, api_key, base_url, model, copy_xhs_md, copy_wechat_md, err_text
                        )
                        (post_dir / "copy-xhs.md").write_text(copy_xhs_md, encoding="utf-8")
                        (post_dir / "copy-wechat.md").write_text(copy_wechat_md, encoding="utf-8")
            if not rendered_ok:
                print("Error: Rendering failed after auto-repair retries.", file=sys.stderr)
                return 1
        else:
            print("Copy-only revision: refreshing showcase.html without re-rendering PNGs...", flush=True)
            proc = subprocess.run(
                [sys.executable, str(REPO_ROOT / "scripts" / "build_showcase.py")],
                capture_output=True,
                text=True,
            )
            print(proc.stdout)
            if proc.returncode != 0:
                print(proc.stderr, file=sys.stderr)
                return 1

    new_title = str(result.get("title", "")).strip()
    if not new_title and slides_data.get("slides"):
        new_title = str(slides_data["slides"][0].get("title", post_dir.name)).replace("\n", " ").strip()
    if args.scope in ("all", "slides") and new_title:
        update_readme_title(vol_label, post_dir.name, new_title)

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"vol={vol_label}\n")
            f.write(f"post_dir=posts/{post_dir.name}\n")
            f.write(f"title={new_title}\n")
            f.write(f"scope={args.scope}\n")

    print(f"\nDONE: Revised {vol_label} ({new_title}) -> posts/{post_dir.name}/", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
