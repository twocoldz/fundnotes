#!/usr/bin/env python3
"""
Cloud/Local automated post generator for fundnotes ("80号慢巴士").
Supports:
  1. OpenAI-compatible APIs (Tencent Cloud Token Plan / TokenHub / LKEAP / DeepSeek / Hunyuan, etc.)
     via LLM_API_KEY + LLM_BASE_URL + LLM_MODEL
  2. Gemini native REST API (fallback) via GEMINI_API_KEY + GEMINI_MODEL

Zero external Python dependencies (stdlib only). Automatically runs
`scripts/render_post.py` (with self-healing retries on layout overflow or
XHS compliance failures) and updates `README.md` & `showcase.html`.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from build_showcase import (
    COPY_BODY_MAX_LEN,
    COPY_TITLE_MAX_LEN,
    validate_copy_markdown,
)

REPO_ROOT = _SCRIPTS_DIR.parent
POSTS_DIR = REPO_ROOT / "posts"
DOCS_DIR = REPO_ROOT / "docs"
README_PATH = REPO_ROOT / "README.md"

VALID_SLIDE_TYPES = {"cover", "spectrum", "cards", "grid_notes", "table", "formula_calc", "cta"}
VALID_MASCOTS = {"bus_hero", "sloth_pointing", "sloth_tea_calm", "sloth_ticket_guide", "none"}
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

TRANSIENT_HTTP_CODES = {408, 429, 500, 502, 503, 504}


def get_existing_posts() -> list[tuple[int, str, str]]:
    """Return sorted list of (vol_num, dir_name, title) for existing posts."""
    posts: list[tuple[int, str, str]] = []
    if not POSTS_DIR.exists():
        return posts
    for d in sorted(POSTS_DIR.iterdir()):
        if not d.is_dir():
            continue
        m = re.match(r"^(\d+)-(.+)$", d.name)
        if not m:
            continue
        vol = int(m.group(1))
        title = d.name
        slides_file = d / "slides.json"
        if slides_file.exists():
            try:
                data = json.loads(slides_file.read_text(encoding="utf-8"))
                if data.get("slides"):
                    title = str(data["slides"][0].get("title", d.name)).replace("\n", " ")
            except Exception:
                pass
        posts.append((vol, d.name, title))
    return sorted(posts, key=lambda x: x[0])


def get_existing_special_posts() -> list[tuple[int, str, str]]:
    """Return sorted list of (sp_num, dir_name, title) for existing special posts (`spXX-*`)."""
    posts: list[tuple[int, str, str]] = []
    if not POSTS_DIR.exists():
        return posts
    for d in sorted(POSTS_DIR.iterdir()):
        if not d.is_dir():
            continue
        m = re.match(r"^sp(\d+)-(.+)$", d.name, flags=re.IGNORECASE)
        if not m:
            continue
        sp_num = int(m.group(1))
        title = d.name
        slides_file = d / "slides.json"
        if slides_file.exists():
            try:
                data = json.loads(slides_file.read_text(encoding="utf-8"))
                if data.get("slides"):
                    title = str(data["slides"][0].get("title", d.name)).replace("\n", " ")
            except Exception:
                pass
        posts.append((sp_num, d.name, title))
    return sorted(posts, key=lambda x: x[0])


def extract_json_object(raw_text: str) -> dict:
    """Robustly parse a JSON object from LLM output (handles <think> tags & code fences)."""
    text = raw_text.strip()
    # Remove reasoning tags such as <think>...</think>
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    # Strip markdown code fences
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Fallback: locate outermost {...}
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            return json.loads(text[start : end + 1])
        raise


def _read_openai_response(resp, tok_limit: int | None) -> str:
    """Read either SSE stream (`text/event-stream`) or single JSON body from OpenAI-compatible API."""
    content_type = (resp.headers.get("Content-Type") or "").lower()
    raw_lines: list[str] = []
    content_parts: list[str] = []
    reasoning_chars = 0
    finish_reason = ""
    is_sse = "text/event-stream" in content_type
    start_ts = time.monotonic()
    last_log_ts = start_ts

    while True:
        raw_line = resp.readline()
        if not raw_line:
            break
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not is_sse and line.startswith("data:"):
            is_sse = True
        if not is_sse:
            raw_lines.append(line)
            continue

        if not line or line.startswith(":"):
            now = time.monotonic()
            if now - last_log_ts >= 15:
                print(
                    f"  ... streaming: elapsed={int(now - start_ts)}s, "
                    f"reasoning_chars={reasoning_chars}, content_chars={sum(len(p) for p in content_parts)}",
                    flush=True,
                )
                last_log_ts = now
            continue

        if not line.startswith("data:"):
            continue
        payload_str = line[5:].strip()
        if payload_str == "[DONE]":
            break
        try:
            chunk = json.loads(payload_str)
        except json.JSONDecodeError:
            continue

        choices = chunk.get("choices") or []
        if not choices:
            continue
        choice = choices[0]
        if choice.get("finish_reason"):
            finish_reason = str(choice["finish_reason"])
        delta = choice.get("delta") or {}
        if not delta and choice.get("message"):
            delta = choice.get("message") or {}
        r_piece = delta.get("reasoning_content") or delta.get("reasoning") or ""
        if r_piece:
            reasoning_chars += len(r_piece)
        c_piece = delta.get("content") or ""
        if c_piece:
            content_parts.append(c_piece)

        now = time.monotonic()
        if now - last_log_ts >= 15:
            print(
                f"  ... streaming: elapsed={int(now - start_ts)}s, "
                f"reasoning_chars={reasoning_chars}, content_chars={sum(len(p) for p in content_parts)}",
                flush=True,
            )
            last_log_ts = now

    if is_sse:
        content = "".join(content_parts).strip()
        print(
            f"  ... stream finished in {int(time.monotonic() - start_ts)}s "
            f"(reasoning_chars={reasoning_chars}, content_chars={len(content)})",
            flush=True,
        )
        if not content:
            if finish_reason == "length":
                raise RuntimeError(
                    f"模型思考过程耗尽了 max_tokens={tok_limit} 导致正文为空（finish_reason=length）。"
                    "建议改用非深度思考模型，或在 Secrets 中调大 LLM_MAX_TOKENS。"
                )
            raise RuntimeError(
                f"OpenAI-compatible SSE stream returned empty content "
                f"(finish_reason={finish_reason or 'none'}, reasoning_chars={reasoning_chars})."
            )
        return content

    body_text = "\n".join(raw_lines).strip()
    body = json.loads(body_text)
    choices = body.get("choices") or []
    if not choices:
        raise RuntimeError(f"OpenAI-compatible API returned no choices: {body}")
    choice = choices[0]
    content = (choice.get("message") or {}).get("content") or ""
    if not content:
        finish_reason = choice.get("finish_reason", "")
        if finish_reason == "length":
            raise RuntimeError(
                f"模型思考过程耗尽了 max_tokens={tok_limit} 导致正文为空（finish_reason=length）。"
                "建议改用非深度思考模型，或在 Secrets 中调大 LLM_MAX_TOKENS。"
            )
        raise RuntimeError(f"OpenAI-compatible API returned empty content: {body}")
    return content


def call_openai_compatible_json(
    api_key: str,
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
) -> dict:
    endpoint = base_url.rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint = f"{endpoint}/chat/completions"

    raw_max_tokens = (os.environ.get("LLM_MAX_TOKENS") or "").strip()
    max_tokens = int(raw_max_tokens) if raw_max_tokens else 32768
    base_payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.6,
        "max_tokens": max_tokens,
    }

    # Prefer SSE streaming to prevent read timeouts during long reasoning; fall back if rejected
    attempts = [
        (True, True, max_tokens),
        (True, False, max_tokens),
        (True, False, None),
        (False, False, max_tokens),
    ]
    last_exc: Exception | None = None
    for use_stream, use_json_mode, tok_limit in attempts:
        payload = dict(base_payload)
        if use_stream:
            payload["stream"] = True
        if tok_limit is None:
            payload.pop("max_tokens", None)
        else:
            payload["max_tokens"] = tok_limit
        if use_json_mode:
            payload["response_format"] = {"type": "json_object"}

        req_timeout = 180 if use_stream else 600
        for retry in range(3):
            req = urllib.request.Request(
                endpoint,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                    raw_content = _read_openai_response(resp, tok_limit)
                return extract_json_object(raw_content)
            except urllib.error.HTTPError as e:
                err_body = e.read().decode("utf-8", errors="replace")
                lower_err = err_body.lower()
                if use_json_mode and e.code in (400, 422) and "response_format" in lower_err:
                    print("Provider rejected response_format=json_object, retrying without it...", flush=True)
                    break
                if tok_limit is not None and e.code in (400, 422) and "max_tokens" in lower_err:
                    print(f"Provider rejected max_tokens={tok_limit}, retrying without max_tokens...", flush=True)
                    break
                if use_stream and e.code in (400, 422) and "stream" in lower_err:
                    print("Provider rejected stream=true, falling back to non-streaming mode...", flush=True)
                    break
                last_exc = RuntimeError(f"OpenAI-compatible API HTTP {e.code} ({endpoint}): {err_body}")
                if e.code in TRANSIENT_HTTP_CODES and retry < 2:
                    print(f"Transient HTTP {e.code} from OpenAI-compatible API, retrying ({retry + 1}/2)...", flush=True)
                    time.sleep(5)
                    continue
                raise last_exc from e
            except (
                TimeoutError,
                socket.timeout,
                urllib.error.URLError,
                http.client.IncompleteRead,
                http.client.RemoteDisconnected,
            ) as e:
                last_exc = e
                if retry < 2:
                    print(f"OpenAI-compatible transient failure ({type(e).__name__}: {e}), retrying ({retry + 1}/2)...", flush=True)
                    time.sleep(5)
                    continue
                raise RuntimeError(f"OpenAI-compatible API request failed after retries: {e}") from e

    if last_exc:
        raise last_exc
    raise RuntimeError("Failed to call OpenAI-compatible API.")


def call_gemini_json(api_key: str, model: str, system_prompt: str, user_prompt: str) -> dict:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.6,
            "responseMimeType": "application/json",
        },
    }
    for retry in range(3):
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            candidates = body.get("candidates") or []
            if not candidates:
                raise RuntimeError(f"Gemini API returned no candidates: {body}")
            parts = candidates[0].get("content", {}).get("parts") or []
            raw_text = "".join(p.get("text", "") for p in parts).strip()
            return extract_json_object(raw_text)
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            if e.code in TRANSIENT_HTTP_CODES and retry < 2:
                print(f"Gemini HTTP {e.code}, retrying ({retry + 1}/2)...", flush=True)
                time.sleep(5)
                continue
            raise RuntimeError(f"Gemini API HTTP {e.code}: {err_body}") from e
        except (
            TimeoutError,
            socket.timeout,
            urllib.error.URLError,
            http.client.IncompleteRead,
            http.client.RemoteDisconnected,
        ) as e:
            if retry < 2:
                print(f"Gemini transient failure ({type(e).__name__}: {e}), retrying ({retry + 1}/2)...", flush=True)
                time.sleep(5)
                continue
            raise RuntimeError(f"Gemini API failed after retries: {e}") from e

    raise RuntimeError("Failed to call Gemini API.")


def resolve_llm_config(cli_provider: str, cli_model: str, cli_base_url: str) -> tuple[str, str, str, str]:
    """Return (provider, api_key, base_url, model)."""
    llm_key = (
        os.environ.get("LLM_API_KEY")
        or os.environ.get("TENCENT_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()

    provider = cli_provider.lower().strip()
    if provider == "auto":
        provider = "openai" if llm_key else ("gemini" if gemini_key else "openai")

    if provider == "openai":
        if not llm_key:
            raise RuntimeError(
                "未配置 LLM_API_KEY（腾讯云 Token Plan API Key）。请在 GitHub Secrets 添加 LLM_API_KEY、LLM_BASE_URL 和 LLM_MODEL。"
            )
        base_url = (
            cli_base_url
            or os.environ.get("LLM_BASE_URL")
            or os.environ.get("OPENAI_BASE_URL")
            or "https://tokenhub.tencentcloudmaas.com/v1"
        ).strip()
        model = (
            cli_model
            or os.environ.get("LLM_MODEL")
            or os.environ.get("OPENAI_MODEL")
            or "deepseek-v3"
        ).strip()
        return ("openai", llm_key, base_url, model)

    if provider == "gemini":
        if not gemini_key:
            raise RuntimeError("未配置 GEMINI_API_KEY。")
        model = (cli_model or os.environ.get("GEMINI_MODEL") or "gemini-4-neon").strip()
        return ("gemini", gemini_key, "", model)

    raise RuntimeError(f"Unsupported provider: {provider}")


def resolve_fallback_config(
    primary_provider: str,
    cli_provider: str,
    cli_model: str,
    cli_base_url: str,
) -> tuple[str, str, str, str] | None:
    """When cli_provider=='auto', return the other provider's config if its API key exists."""
    if cli_provider.lower().strip() != "auto":
        return None
    alt_cli = "gemini" if primary_provider == "openai" else "openai"
    # Do not pass primary provider's explicit cli_model into alternate provider
    try:
        return resolve_llm_config(alt_cli, "", cli_base_url if alt_cli == "openai" else "")
    except RuntimeError:
        return None


def call_llm_json(
    provider: str,
    api_key: str,
    base_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
) -> dict:
    if provider == "openai":
        return call_openai_compatible_json(api_key, base_url, model, system_prompt, user_prompt)
    return call_gemini_json(api_key, model, system_prompt, user_prompt)


def build_generation_prompts(
    next_vol: int,
    existing_posts: list[tuple[int, str, str]],
    topic: str,
    notes: str,
    *,
    is_special: bool = False,
    badge: str = "热点加更",
    source_material: str = "",
    next_main_vol: int | None = None,
    existing_specials: list[tuple[int, str, str]] | None = None,
) -> tuple[str, str]:
    style_guide = (DOCS_DIR / "style-guide.md").read_text(encoding="utf-8")
    sample_slides = (POSTS_DIR / "015-risk-metrics-mdd-sharpe-vol" / "slides.json").read_text(encoding="utf-8")
    sample_xhs = (POSTS_DIR / "015-risk-metrics-mdd-sharpe-vol" / "copy-xhs.md").read_text(encoding="utf-8")
    sample_wechat = (POSTS_DIR / "015-risk-metrics-mdd-sharpe-vol" / "copy-wechat.md").read_text(encoding="utf-8")

    existing_summary = "\n".join(f"- Vol.{v:02d} ({slug}): {title}" for v, slug, title in existing_posts)
    if existing_specials:
        sp_summary = "\n".join(f"- SP.{n:02d} ({slug}): {title}" for n, slug, title in existing_specials)
        existing_summary = f"{existing_summary}\n\n已发布特别篇：\n{sp_summary}"

    if is_special:
        main_next = next_main_vol or ((existing_posts[-1][0] + 1) if existing_posts else 1)
        weekend_rule = (
            "\n  - **周末闲聊风格要求**：整体采用轻松、有共鸣的「周末茶话会」口吻，突出正反两派观点碰撞，"
            "结尾抛出清晰的评论区站队/投票问题，但仍严守事实严谨、不荐基、不限流、V2 大白话减法及双平台 20/1000 字数红线。"
            if badge == "周末闲聊"
            else ""
        )
        plan_section = f"""2. 特别篇（SP）定位与防碰撞约束：
- 本篇属于 **「80号慢巴士 · 特别篇 SP.{next_vol:02d}（{badge}）」**，用于快速拆解市场规则变化、热点事件、周末闲聊或读者点菜。
- **严禁占用主线期号**：主线 `Vol.01`–`Vol.30` 依然按 `docs/content-plan.md` 顺延，主线下一期为 **Vol.{main_next:02d}**。
- `slides.json` 字段规范：
  - `meta.seriesTag` 必须为 `"特别篇 SP.{next_vol:02d} · {badge}"`（精简，勿重复「80号慢巴士」）；
  - 封面 `cover` 仅用 1 行极简顶栏（自动读取 `meta.seriesTag`），**无需填冗余 `eyebrow`**，重点提供 2 行大标题 + 2–3 条 `coverPoints` 核心结论；
  - 尾页 `cta.nextEpisode` 写作 `"特别加更完毕 · 主线下一站：**Vol.{main_next:02d}** 持续更新"`（切勿把本篇写成 Vol 期号）；
  - `copy-xhs.md` 一级标题必须为 `# SP.{next_vol:02d} 小红书图文笔记文案（合规版）`，`copy-wechat.md` 一级标题必须为 `# SP.{next_vol:02d} 微信公众号贴图文案`；
  - **事实严谨性**：如提供了权威参考事实，优先严格围绕该事实展开；如未提供完整细节，重点讲清机制原理与规则影响维度，切勿自行编造未经核实的生效日期、精确阈值或特定产品费率，涉及最新细则处须客观注明“以指数公司或基金公司最新正式公告为准”。{weekend_rule}"""
    else:
        content_plan = (DOCS_DIR / "content-plan.md").read_text(encoding="utf-8")
        plan_section = f"""2. 专栏体系与排期参考：
{content_plan}"""

    system_prompt = f"""你是「80号慢巴士（fundnotes）」的主编与视觉排版策划，负责创作面向普通人的基金通识科普手账内容，同步发布到微信公众号贴图与小红书图文笔记（其中仅微信公众号贴图版在尾页右下角轻量附带「八十分记账」网页版入口 https://eightypoints.ai.studio/）。

请严格遵守以下规范：
1. 风格与合规红线：
{style_guide}

{plan_section}

3. `slides.json` 必须严格兼容模板 `templates/style-c-notebook.html`（V2.1 默认 5 页精华版 + 上下居中聚焦 + 76×88px 安全边距）：
   - **默认共 5 页精华卡片**（题材确需展开时最多 6 页，避免凑页留白）：第 1 页必须是 `cover`（顶栏自动带左上角 `80` Logo），最后 1 页必须是 `cta`，中间 3 页（或 4 页）合理搭配 `formula_calc` / `table` / `grid_notes` / `cards` / `spectrum`。
   - `mascot` 只能从以下值中选择：`bus_hero`（封面居中舞台下方小锚点）、`sloth_pointing`、`sloth_tea_calm`、`sloth_ticket_guide`、`none`（数据/结论页可隐藏吉祥物降低干扰）。
   - **V2.1 大白话减法 & 硬性字数预算**（防止 1080×1440px 大字号溢出、也保持画面饱满不空洞）：
     - 先说人话再放术语；用金额/体感举例子，少堆专业黑话；**禁止副标题 + summary + callout + 底部批注四层重复复读**（不需要的 `subtitle` / `roleBadge` / `callout` / `conductorNote` 可直接留空）。
     - `cover`：标题 2 行内（每行 ≤ 12 字）；`subtitle` ≤ 22 字（可留空）；**必填 `coverPoints`**（2–3 条数组，每条含 `label` ≤ 14 字与 `color`），直给最核心反差或收获；`footerRight` ≤ 10 字（如 `"右滑看图解 →"`）。
     - `cards`：每张卡最多 3 条 bullet，**每条 ≤ 22 字**；`callout` 可省略或 ≤ 22 字。
     - `grid_notes`：4 张便签每张 `body` **28–42 字**（饱满精炼），`footTag` ≤ 10 字。
     - `table`：**严格 3–4 列**（禁止 5 列挤窄），每格 **≤ 14 字**（支持 `strong` + `sub` 补充短注），`goldenRule` ≤ 42 字。
     - `spectrum`：最多 4 项，`desc` **≤ 26 字**。
     - `conductorNote`：可选；如填写须 **≤ 26 字**（优先 `compactNote: true` 或 `mascot: "none"`）。
   - **小红书防限流双平台隔离红线**：
     - 非 `cta` 内页、尾页 `cta` 的小红书专属字段（`xhsTitle`、`xhsSubtitle`、`xhsCardTitle`、`xhsCardSubtitle`、`xhsChecklist`、`xhsTicket`、`nextEpisode`）以及 `copy-xhs.md` 全文（标题 + 正文 + 标签 + 评论区回复模板）**严禁出现任何产品/工具名（`八十分记账`、`FundTrack`、`小工具`、`网页版`）、跨平台导流词（`全平台同名`、`全平台搜`、`搜同名`、`主页入口`、`直达入口`）、诱导词（`关注不迷路`）及站外链接/二维码词（`微信`、`扫码`、`二维码`、`太阳码`、`加微`、`wx`、`vx`、`http://`、`https://`、`eightypoints.ai.studio`、`小程序`）**。
     - **内容优先尾页 `cta`（V2.1）**：公众号与小红书统一展示内容向的 `xhsTitle`/`xhsSubtitle`/`xhsCardTitle`/`xhsChecklist`（3 条行动清单，每条含 `title` 与 ≤ 22 字的 `desc`）和左侧 `xhsTicket` 互动提问；公众号 `wechatTicket` 仅作为右下角轻量附注，填 `{{"subtleLabel": "附：八十分记账 · 免费网页版", "qrCaption": "eightypoints.ai.studio"}}` 即可。
   - 严禁推荐具体基金代码、预测涨跌或承诺收益率。

4. `copy-xhs.md` 必须包含以下 4 个二级标题（方便 showcase 自动拆块纯文本复制）：
   - `## 标题备选（均控制在 20 字以内）`（3 条，第 1 条带 `（推荐）`；**每条去除格式与推荐角标后严格 ≤ {COPY_TITLE_MAX_LEN} 字**，含标点、数字、英文与空格，标题内尽量不用 Emoji）
   - `## 正文文案`（纯个人方法论与手工表格经验分享，绝不提任何工具/软件名）
   - `## 推荐标签（Hashtags）`（**「正文文案」+ 空行 +「推荐标签」去除 Markdown 后的纯文本总字数严格 ≤ {COPY_BODY_MAX_LEN} 字，建议控制在 800–930 字**）
   - `## 评论区高频提问合规回复模板（防限流纯分享版）`（2 条纯方法论/合集更新回复）

5. `copy-wechat.md` 必须包含以下 2 个二级标题：
   - `## 标题备选（图片消息标题，均控制在 20 字以内）`（3 条，第 1 条带 `（推荐）`；**每条去除格式与推荐角标后严格 ≤ {COPY_TITLE_MAX_LEN} 字**，含标点、数字、英文与空格，标题内尽量不用 Emoji）
   - `## 图片消息正文（简练实用版）`（**去除 Markdown 后的纯文本总字数含官网链接、下期预告、免责声明及如有标签严格 ≤ {COPY_BODY_MAX_LEN} 字，建议控制在 800–930 字**）

请仅返回一个合法的 JSON 对象（不要输出任何额外解释文字），结构必须为：
{{
  "slug": "简短英文短横线目录名，如 dividend-index-rule-update（不含期号与 sp 前缀）",
  "title": "本期完整中文标题（用于 README 索引）",
  "column": "对应专栏或角标名称（如 热点加更 / 周末闲聊 / 规则速递 / 基金品类地图 / 费用与份额避坑 / 指数与主动基金）",
  "notes_md": "完整的 notes.md Markdown 字符串",
  "slides_json": {{ ... 完整的 slides.json 对象 ... }},
  "copy_xhs_md": "完整的 copy-xhs.md Markdown 字符串",
  "copy_wechat_md": "完整的 copy-wechat.md Markdown 字符串"
}}
"""

    topic_instruction = (
        f"请围绕指定选题创作本期内容：**{topic}**"
        if topic and topic.lower() != "auto"
        else "请从《内容规划》五大专栏中尚未写过的选题里，自动挑选最适合承接上一期的一篇作为本期主题。"
    )
    extra_notes = f"\n用户补充要求：\n{notes.strip()}\n" if notes.strip() else ""
    source_block = (
        f"\n=== 用户提供的权威参考事实/公告要点（以此为首要事实依据）===\n{source_material.strip()}\n"
        if source_material.strip()
        else ""
    )
    issue_tag = f"特别篇 SP.{next_vol:02d}（{badge}）" if is_special else f"Vol.{next_vol:02d}"

    user_prompt = f"""现在需要创作 **{issue_tag}** 的完整内容包。

已完成的历史期数（请勿重复）：
{existing_summary}

{topic_instruction}{extra_notes}{source_block}

以下是 **Vol.15（V2 大白话极简版）** 的标准结构样例，请保持一致的字段名、简洁克制的字数预算与清晰好懂的表达风格：

=== SAMPLE slides.json ===
{sample_slides}

=== SAMPLE copy-xhs.md ===
{sample_xhs}

=== SAMPLE copy-wechat.md ===
{sample_wechat}
"""
    return system_prompt, user_prompt


def sanitize_slug(raw_slug: str, next_vol: int, prefix: str = "") -> str:
    s = re.sub(r"[^a-z0-9-]+", "-", raw_slug.lower()).strip("-")
    s = re.sub(r"^(?:sp0*\d+|\d+)-", "", s)
    return s or f"{prefix}post-{next_vol:03d}".strip("-")


def precheck_slides_and_xhs(slides_data: dict, copy_xhs_md: str) -> list[str]:
    issues: list[str] = []
    slides = slides_data.get("slides", [])
    if not slides:
        issues.append("slides.json 缺少 slides 列表")
        return issues
    for idx, s in enumerate(slides, 1):
        if s.get("type") not in VALID_SLIDE_TYPES:
            issues.append(f"第 {idx} 页 type 非法: {s.get('type')}")
        if "mascot" in s and s["mascot"] not in VALID_MASCOTS:
            issues.append(f"第 {idx} 页 mascot 非法: {s['mascot']}")
        cn = s.get("conductorNote")
        if isinstance(cn, dict) and cn.get("mascot") not in VALID_MASCOTS:
            issues.append(f"第 {idx} 页 conductorNote.mascot 非法: {cn.get('mascot')}")

        if s.get("type") == "cta":
            if not s.get("xhsSubtitle"):
                issues.append(f"第 {idx} 页 cta 缺少小红书隔离字段 xhsSubtitle")
            if not s.get("xhsCardTitle"):
                issues.append(f"第 {idx} 页 cta 缺少小红书隔离字段 xhsCardTitle")
            if not s.get("xhsChecklist"):
                issues.append(f"第 {idx} 页 cta 缺少小红书隔离字段 xhsChecklist")
            title_lower = str(s.get("title", "")).lower()
            if any(t in title_lower for t in XHS_FORBIDDEN_TERMS) and not s.get("xhsTitle"):
                issues.append(f"第 {idx} 页 cta.title 含小红书禁词，必须设置 xhsTitle")
            xhs_slice = {
                "title": s.get("xhsTitle") or s.get("title", ""),
                "subtitle": s.get("xhsSubtitle", ""),
                "xhsCardTitle": s.get("xhsCardTitle", ""),
                "xhsCardSubtitle": s.get("xhsCardSubtitle", ""),
                "xhsChecklist": s.get("xhsChecklist", []),
                "nextEpisode": s.get("nextEpisode", ""),
                "xhsTicket": s.get("xhsTicket", {}),
                "disclaimer": s.get("disclaimer", ""),
            }
        else:
            xhs_slice = s

        txt = json.dumps(xhs_slice, ensure_ascii=False).lower()
        hits = [t for t in XHS_FORBIDDEN_TERMS if t in txt]
        if hits:
            issues.append(f"第 {idx} 页包含小红书违禁/限流词: {hits}")
    xhs_lower = copy_xhs_md.lower()
    hits = [t for t in XHS_FORBIDDEN_TERMS if t in xhs_lower]
    if hits:
        issues.append(f"copy-xhs.md 包含小红书违禁/限流词: {hits}")
    return issues


def repair_slides_with_llm(
    provider: str,
    api_key: str,
    base_url: str,
    model: str,
    slides_data: dict,
    error_report: str,
) -> dict:
    sys_prompt = (
        "你是「80号慢巴士」的卡片排版修复助手。请根据渲染校验报错信息，精简溢出页面的文字字数、"
        "修正非法字段或移除小红书限流/违禁词（含产品名 八十分记账/FundTrack/小工具/网页版、跨平台导流词 全平台同名/全平台搜/搜同名/主页入口/直达入口、"
        "关注不迷路 以及 微信/扫码/二维码/太阳码/加微/wx/vx/http:// /https:// /eightypoints.ai.studio/小程序），"
        "并在 cta 页补齐 xhsTitle/xhsSubtitle/xhsCardTitle/xhsCardSubtitle/xhsChecklist 隔离字段，保持 JSON 结构与其余正常页面不变。"
        "仅返回修复后的完整 slides.json JSON 对象。"
    )
    user_prompt = f"""渲染校验未通过，报错如下：
{error_report}

当前 slides.json：
{json.dumps(slides_data, ensure_ascii=False, indent=2)}

请修复上述问题并返回完整的 slides.json 对象。"""
    return call_llm_json(provider, api_key, base_url, model, sys_prompt, user_prompt)


def precheck_copy(copy_xhs_md: str, copy_wechat_md: str) -> list[str]:
    """Check copy-xhs.md & copy-wechat.md for title <= 20, body+tags <= 1000, and XHS compliance."""
    issues: list[str] = []
    xhs_lower = copy_xhs_md.lower()
    hits = [t for t in XHS_FORBIDDEN_TERMS if t in xhs_lower]
    if hits:
        issues.append(f"[copy-xhs.md] 包含小红书违禁/限流词: {hits}")
    issues.extend(validate_copy_markdown(copy_xhs_md, "copy-xhs.md"))
    issues.extend(validate_copy_markdown(copy_wechat_md, "copy-wechat.md"))
    return issues


def repair_copy_with_llm(
    provider: str,
    api_key: str,
    base_url: str,
    model: str,
    copy_xhs_md: str,
    copy_wechat_md: str,
    error_report: str,
) -> tuple[str, str]:
    sys_prompt = f"""你是「80号慢巴士」的双平台文案字数与合规精简编辑。请根据报错精准压缩/修复小红书与微信贴图文案，同时保留全部核心事实与数字：
1. `copy-xhs.md` 与 `copy-wechat.md` 的每条备选标题（去除加粗与末尾 `（推荐）` 后）必须 **严格 ≤ {COPY_TITLE_MAX_LEN} 字**（建议 14–18 字，含标点/数字/英文，标题内避免使用 Emoji）。
2. 两平台去除 Markdown 后的正文总字数（小红书为「正文文案 + 空行 + 推荐标签」合计，微信公众号贴图号为「图片消息正文」含网址、下期预告与免责声明）必须 **严格 ≤ {COPY_BODY_MAX_LEN} 字**（建议控制在 800–920 字以留足安全余量）。
3. 必须完整保留二级标题结构：
   - `copy-xhs.md`：`## 标题备选（均控制在 20 字以内）`、`## 正文文案`、`## 推荐标签（Hashtags）`、`## 评论区高频提问合规回复模板（防限流纯分享版）`
   - `copy-wechat.md`：`## 标题备选（图片消息标题，均控制在 20 字以内）`、`## 图片消息正文（简练实用版）`
4. `copy-xhs.md` 严禁出现产品名（八十分记账/FundTrack/小工具/网页版）、导流词（全平台同名/全平台搜/搜同名/主页入口/直达入口/关注不迷路）或站外/微信/二维码词汇。
5. `copy-wechat.md` 须保留「八十分记账」、网址 `https://eightypoints.ai.studio/` 与底部免责声明。

请仅返回合法 JSON 对象：
{{
  "copy_xhs_md": "修复后的完整 copy-xhs.md Markdown 字符串",
  "copy_wechat_md": "修复后的完整 copy-wechat.md Markdown 字符串"
}}"""
    user_prompt = f"""双平台文案校验未通过，报错如下：
{error_report}

=== 当前 copy-xhs.md ===
{copy_xhs_md}

=== 当前 copy-wechat.md ===
{copy_wechat_md}

请严格按字数与合规红线精简修复后返回上述 JSON 对象。"""
    repaired = call_llm_json(provider, api_key, base_url, model, sys_prompt, user_prompt)
    new_xhs = str(repaired.get("copy_xhs_md", "")).strip()
    new_wc = str(repaired.get("copy_wechat_md", "")).strip()
    return (
        (new_xhs + "\n") if new_xhs else copy_xhs_md,
        (new_wc + "\n") if new_wc else copy_wechat_md,
    )


def append_to_readme(vol: int, dir_name: str, title: str, column: str, rendered: bool) -> None:
    if not README_PATH.exists():
        return
    content = README_PATH.read_text(encoding="utf-8")
    vol_tag = f"Vol.{vol:02d}"
    if f"posts/{dir_name}/notes.md" in content or f"[{vol_tag}]" in content:
        return
    status = "**已完成样稿**" if rendered else "已完成文稿（待渲染）"
    new_row = f"| [{vol_tag}](posts/{dir_name}/notes.md) | {title} | {column} | {status} |\n"

    # Prefer inserting right before planned range rows in Section 4 (e.g. | `Vol.09`–`Vol.14` ...)
    sec5_match = re.search(r"(?m)^##\s+五、", content)
    sec4_end = sec5_match.start() if sec5_match else len(content)
    sec4_slice = content[:sec4_end]

    summary_row = re.search(r"(?m)^\| `Vol\.\d+`", sec4_slice)
    if summary_row:
        insert_pos = summary_row.start()
        updated = content[:insert_pos] + new_row + content[insert_pos:]
    elif sec5_match:
        hr_match = re.search(r"\n---\s*\n\s*$", sec4_slice)
        insert_pos = hr_match.start() + 1 if hr_match else sec4_end
        prefix = content[:insert_pos]
        if not prefix.endswith("\n"):
            prefix += "\n"
        updated = prefix + new_row + content[insert_pos:]
    else:
        prefix = content if content.endswith("\n") else (content + "\n")
        updated = prefix + new_row
    README_PATH.write_text(updated, encoding="utf-8")


def append_special_to_readme(sp_num: int, dir_name: str, title: str, badge: str, rendered: bool) -> None:
    if not README_PATH.exists():
        return
    content = README_PATH.read_text(encoding="utf-8")
    sp_tag = f"SP.{sp_num:02d}"
    if f"posts/{dir_name}/notes.md" in content or f"[{sp_tag}]" in content:
        return
    status = "**已完成样稿**" if rendered else "已完成文稿（待渲染）"
    new_row = f"| [{sp_tag}](posts/{dir_name}/notes.md) | {title} | {badge} | {status} |\n"

    sec5_match = re.search(r"(?m)^##\s+五、", content)
    if not sec5_match:
        prefix = content if content.endswith("\n") else (content + "\n")
        extra = (
            "\n---\n\n## 五、特别篇 / 热点加更索引（`SP` 系列，不占用 `Vol.01–30` 主线排期）\n\n"
            "| 期号 | 标题 | 分类角标 | 状态 |\n| :--- | :--- | :--- | :--- |\n"
            + new_row
        )
        README_PATH.write_text(prefix + extra, encoding="utf-8")
        return

    sec5_tail = content[sec5_match.start() :]
    placeholder_match = re.search(r"(?m)^\|[^\n]*\*暂无特别篇\*[^\n]*\n?", sec5_tail)
    if placeholder_match:
        start = sec5_match.start() + placeholder_match.start()
        end = sec5_match.start() + placeholder_match.end()
        updated = content[:start] + new_row + content[end:]
    else:
        next_sec = re.search(r"(?m)^##\s+", sec5_tail[1:])
        insert_pos = (sec5_match.start() + 1 + next_sec.start()) if next_sec else len(content)
        prefix = content[:insert_pos]
        if not prefix.endswith("\n"):
            prefix += "\n"
        updated = prefix + new_row + content[insert_pos:]
    README_PATH.write_text(updated, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate a new fundnotes post via OpenAI-compatible (Tencent Token Plan) or Gemini API.")
    parser.add_argument("--topic", default="auto", help="Post topic or 'auto' to pick next planned topic")
    parser.add_argument("--notes", default="", help="Optional extra requirements or key points")
    parser.add_argument("--special", action="store_true", help="Generate an out-of-band special post (`posts/spXX-<slug>/`) without consuming Vol numbers")
    parser.add_argument("--badge", default="热点加更", help="Category badge for special posts (e.g. 热点加更 / 周末闲聊 / 规则速递 / 读者点菜)")
    parser.add_argument("--source", default="", help="Authoritative facts / announcement excerpts for special posts")
    parser.add_argument("--provider", default="auto", choices=["auto", "openai", "gemini"], help="LLM provider")
    parser.add_argument("--base-url", default="", help="OpenAI-compatible Base URL (e.g. Tencent Cloud Token Plan URL)")
    parser.add_argument("--model", default="", help="Model ID (overrides LLM_MODEL / GEMINI_MODEL)")
    parser.add_argument("--max-retries", type=int, default=2, help="Max auto-repair retries on render failure")
    parser.add_argument("--skip-render", action="store_true", help="Only write files without running render_post.py")
    args = parser.parse_args()

    if args.special and (not args.topic.strip() or args.topic.strip().lower() == "auto"):
        print("Error: 特别篇模式 (--special) 必须指定具体选题 --topic，不能为 auto。", file=sys.stderr)
        return 1

    try:
        provider, api_key, base_url, model = resolve_llm_config(args.provider, args.model, args.base_url)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    existing = get_existing_posts()
    existing_specials = get_existing_special_posts()
    next_main_vol = (existing[-1][0] + 1) if existing else 1

    if args.special:
        next_num = (existing_specials[-1][0] + 1) if existing_specials else 1
        issue_label = f"SP.{next_num:02d}"
        dir_prefix = f"sp{next_num:02d}"
    else:
        next_num = next_main_vol
        issue_label = f"Vol.{next_num:02d}"
        dir_prefix = f"{next_num:03d}"

    print(f"Preparing {issue_label} (provider={provider}, model={model}, topic={args.topic!r}, special={args.special})...", flush=True)

    sys_prompt, user_prompt = build_generation_prompts(
        next_num,
        existing,
        args.topic,
        args.notes,
        is_special=args.special,
        badge=args.badge,
        source_material=args.source,
        next_main_vol=next_main_vol,
        existing_specials=existing_specials,
    )

    try:
        result = call_llm_json(provider, api_key, base_url, model, sys_prompt, user_prompt)
    except Exception as primary_exc:
        fallback = resolve_fallback_config(provider, args.provider, args.model, args.base_url)
        if not fallback:
            raise
        fb_provider, fb_key, fb_url, fb_model = fallback
        print(
            f"Primary provider ({provider}) failed: {primary_exc}\n"
            f"Auto-falling back to alternate provider ({fb_provider}, model={fb_model})...",
            flush=True,
        )
        provider, api_key, base_url, model = fb_provider, fb_key, fb_url, fb_model
        result = call_llm_json(provider, api_key, base_url, model, sys_prompt, user_prompt)

    slug = sanitize_slug(str(result.get("slug", "")), next_num, prefix=("sp-" if args.special else ""))
    dir_name = f"{dir_prefix}-{slug}"
    post_dir = POSTS_DIR / dir_name
    post_dir.mkdir(parents=True, exist_ok=True)

    title = str(result.get("title", dir_name)).strip()
    column = str(result.get("column", args.badge if args.special else "基金通识")).strip()
    notes_md = str(result.get("notes_md", "")).strip() + "\n"
    slides_data = result.get("slides_json", {})
    copy_xhs_md = str(result.get("copy_xhs_md", "")).strip() + "\n"
    copy_wechat_md = str(result.get("copy_wechat_md", "")).strip() + "\n"

    slide_issues = precheck_slides_and_xhs(slides_data, "")
    if slide_issues:
        print(f"Pre-check found slide issues, requesting auto-repair: {slide_issues}", flush=True)
        slides_data = repair_slides_with_llm(provider, api_key, base_url, model, slides_data, "\n".join(slide_issues))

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
        print("Error: Copy validation failed after auto-repair retries:", file=sys.stderr)
        for ci in copy_issues:
            print(f"  * {ci}", file=sys.stderr)
        return 1

    (post_dir / "notes.md").write_text(notes_md, encoding="utf-8")
    (post_dir / "slides.json").write_text(json.dumps(slides_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (post_dir / "copy-xhs.md").write_text(copy_xhs_md, encoding="utf-8")
    (post_dir / "copy-wechat.md").write_text(copy_wechat_md, encoding="utf-8")
    print(f"Written content files -> posts/{dir_name}/", flush=True)

    rendered_ok = False
    if not args.skip_render:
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
                needs_copy = "copy-xhs.md" in err_text or "copy-wechat.md" in err_text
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

    if args.special:
        append_special_to_readme(next_num, dir_name, title, args.badge, rendered_ok)
    else:
        append_to_readme(next_num, dir_name, title, column, rendered_ok)

    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as f:
            f.write(f"vol={issue_label}\n")
            f.write(f"post_dir=posts/{dir_name}\n")
            f.write(f"title={title}\n")
            f.write(f"kind={'special' if args.special else 'regular'}\n")

    print(f"\nDONE: {issue_label} ({title}) -> posts/{dir_name}/", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
