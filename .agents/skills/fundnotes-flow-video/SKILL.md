---
name: fundnotes-flow-video
description: >-
  Plan, generate, and composite Google Flow (Veo 3.1, Omni 1.2 Flash, Nano Banana 2.1)
  video B-roll and hand-drawn illustration assets for 「80号慢巴士」 (fundnotes) vertical
  videos alongside the WeZZard/antigravity-flow plugin. Use this skill whenever the user
  asks to create Flow storyboards, generate mascot animation clips, manage Google Flow
  credits for fundnotes, or run scripts/compose_flow_video.py to assemble hybrid or
  standalone Style C videos.
---

# 80号慢巴士 · Google Flow 视频工作流（本地方案 A）

本 Skill 叠加在社区插件 **`WeZZard/antigravity-flow`**（`rules/AGENTS.md`、`flow-director`、`flow-ingredients`、`flow-generate`、`flow-scene-builder`）之上，为 `fundnotes` 仓库提供 **Style C 手账视觉锁定、吉祥物素材映射、1,050 积分/月预算守卫与 FFmpeg 混合合成** 的标准操作流程。

> 适用范围：**本地电脑** Antigravity IDE / App / CLI（通过内置 `browser` 子代理驱动 `https://flow.google.com/`）。不用于远程云端无界面环境或 GitHub Actions。

---

## 一、品牌视觉 DNA 与合规红线（源自 [docs/style-guide.md](../../../docs/style-guide.md)）

在编写任何 Google Flow 视频或生图提示词时，必须同时满足：

1. **画幅与色调**：竖屏 **`9:16`**（目标交付 `1080×1920 @ 30fps`），暖米色 Hobonichi 手账纸感（`#F7F3EA` / `#F4EFE4`）、松烟深绿（`#2C5545`）、暖赭琥珀（`#A97A32`）、朱砂陶红（`#B04E3E`），整体为 **日系绘本彩铅 + 温润手绘钢笔线稿** 风格。
2. **禁止在 Flow 画面内生成的内容**：
   - 严禁生成**中文文字、英文标题、数字百分比、K 线坐标轴或精确净值图表**（精确数据一律交给 `render_video.py` / Pillow + `LXGW WenKai` 渲染）。
   - 严禁出现**产品名（八十分记账 / FundTrack）、Logo、二维码、外部网址**及小红书限流导流词（如 `网页版`、`小工具`、`全平台同名`）。
   - 严禁近似影视动漫角色的标志性服饰或写实/皮克斯 3D 质感；坚持极简豆豆眼、深森绿车长圆帽配金色 `80` 徽章、暖赭石斜挎票袋。
3. **音频铁律**：Flow 生成的镜头默认**无台词（silent / soft ambient foley only）**，避免与仓库统一旁白（`zh-CN-YunxiNeural` + 原创 lo-fi BGM）音色冲突。
4. **V2 前 3 秒钩子与克制 IP 原则**：竖屏视频 **`0–4s` 开场必须优先呈现清晰主题 + 反差硬数据/对比曲线**（禁止用全屏树懒动画开头挡住核心价值）；Flow / 吉祥物镜头仅作短时章节过渡或局部点缀，不挤占数据解读画面。

---

## 二、常驻项目与吉祥物 Ingredients 映射

整个仓库共用 **1 个** 常驻 Google Flow 项目：**`80号慢巴士 · FundNotes`**（避免频繁新建项目触发异常行为风控）。

首次使用时通过 `flow-ingredients` 上传一次本地素材并重命名，后续所有期数直接复用：

| `@handle` | 角色 / 用途 | 本地源文件路径 |
| :--- | :--- | :--- |
| `@slow_bus` | 80号慢巴士主视觉（开场钩子、穿越风浪、转场） | `assets/mascot/bus_hero.png` |
| `@aman_tea` | 阿慢车长 · 淡定喝茶看波动（情绪共鸣 B-roll） | `assets/mascot/sloth_tea_calm.png` |
| `@aman_guide` | 阿慢车长 · 检票迎客（行动清单、收尾彩蛋） | `assets/mascot/sloth_ticket_guide.png` |
| `@aman_point` | 阿慢车长 · 划重点（知识点过渡、敲黑板） | `assets/mascot/sloth_pointing.png` |

---

## 三、Google AI Pro（1,050 积分/月）预算与安全守卫

1. **默认 Checkpoint 模式**：严格遵守 `antigravity-flow` 的默认确认模式。每次点击 `Start generation` 前，必须读取 Flow 页面实时显示的 **`Generating will use <N> credits`**，向用户确认后再继续（除非用户明确说“全自动模式 / auto mode”）。
2. **输出规格默认值**：
   - 画幅：**`9:16`**
   - 数量：**`x1`**（仅主视觉开场钩子可按需 `x2` 抽卡）
   - 试错草稿：`Omni 1.2 Flash (360p, 4s–6s)` 或 `Veo 3.1 - Lite (4s–6s)`
   - 正式定稿：`Omni 1.2 Flash (720p, 4s–8s)`
3. **零积分下载铁律**：在 `More options` → `Download` 中，**默认选择 `1080p Upscaled`（0 积分）或 `720p Original size`（0 积分）**；**严禁点击 `4K Upscaled · 50 credits`**，除非用户明确指定。
4. **0 积分生图扩资产**：需要阿慢车长新姿势或手账插画时，使用 `Nano Banana 2.1`（`Mode: Image`，浅米白纯色底），下载后配合 `scripts/process_mascot.py` 抠图复用。
5. **硬暂停边界**：遇到 Google 登录、CAPTCHA 验证码或额度/付款提示时立即暂停，交由用户在内置浏览器或桌面端手动处理。

---

## 四、端到端 6 步工作流

### Step 1：初始化期数 Flow 目录
```bash
# 混合模式（推荐：在现有 render_video.py 数据视频中插入/替换 Flow 片段）
python3 scripts/compose_flow_video.py videos/<slug> --init-template --mode hybrid

# 独立模式（纯 Flow 镜头拼接 + Style C 边框/字幕/配乐）
python3 scripts/compose_flow_video.py videos/<slug> --init-template --mode standalone
```
生成文件：`videos/<slug>/flow/storyboard.md`、`videos/<slug>/flow/manifest.json`、`videos/<slug>/flow/clips/.gitkeep`。

### Step 2：编写分镜脚本 `videos/<slug>/flow/storyboard.md`
参照 `flow-director` 格式与 [prompt-templates.md](./references/prompt-templates.md) 的 6 要素公式（景别镜头、主体 `@handle`、动作与时长、环境、光线配色、运镜 + 负向约束），每期建议控制在 **3–5 个镜头（约 30–100 积分）**。

### Step 3：上传或复用吉祥物 Ingredients
调用 `flow-ingredients`，打开常驻项目 `80号慢巴士 · FundNotes`（通过 `https://flow.google.com/` 直达，复用同一 `browser` 子代理会话），确认 `@slow_bus`、`@aman_tea`、`@aman_guide`、`@aman_point` 已就绪。

### Step 4：生成并下载片段
调用 `flow-generate`，关闭 `Flow Agent`（切至 Manual Mode），按分镜配置 `Video` → `Ingredients` 或 `Frames`、`9:16`、`x1`。每镜在确认实时积分后生成，审看画面无畸变/无乱码文字后，通过 **`1080p Upscaled`（0 积分）** 或 **`720p Original size`（0 积分）** 下载并保存到：
```text
videos/<slug>/flow/clips/<shot_id>.mp4
```

### Step 5：配置 `manifest.json` 并校验
填写 `videos/<slug>/flow/manifest.json` 中的镜头路径、画框模式（`"notebook"` 方格手账画框 / `"full"` 满屏）、时间区间及字幕源，运行预检：
```bash
python3 scripts/compose_flow_video.py videos/<slug> --validate
```
确认 `ffmpeg`/`ffprobe` 可用、无时间区间重叠、无小红书违规词、无异常画幅裁剪。

### Step 6：合成成片并刷新画廊
```bash
python3 scripts/compose_flow_video.py videos/<slug> --update-showcase
```
产出位于 `videos/<slug>/dist/`（默认输出 `<output_stem>.mp4`、可选 `<output_stem>-bgm-only.mp4` 及 `poster.jpg`，**不覆盖**原始纯 Python 渲染成片），同时刷新根目录 `showcase.html`。
