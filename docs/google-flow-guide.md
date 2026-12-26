# Google Flow 本地视频制作指南（方案 A：`WeZZard/antigravity-flow`）

> 适用场景：**本地电脑**使用 Antigravity IDE / App / CLI + **Google AI Pro 订阅（每月 1,050 Flow 积分）**，为「80号慢巴士」产出高质量竖屏 B-roll 动效与手账插画资产。

---

## 一、架构定位：为什么采用「混合视频管线」

「80号慢巴士」的视频核心价值在于**真实日线回测、精确财务指标与霞鹜文楷（`LXGW WenKai`）手账排版**。AI 视频模型既容易写错数字和中文手写体，也会快速烧光每月 1,050 积分。因此本仓库采用 **分工明确的混合管线**：

- **精确数据主体（保留现有 Python + FFmpeg 管线）**：净值曲线、回撤/波动率柱状图、霞鹜文楷字幕、免责声明与小红书合规门禁继续由 `render_video.py` + `generate_audio.py` 产出。**V2 黄金前 3–4 秒规范**：开场必须直出清晰主题 + 强反差数据与动态对比曲线，**禁止用全屏树懒动画开场遮挡核心信息**。
- **克制使用 IP 情绪动效层（交给 Google Flow）**：仅在中段情绪过渡、片尾氛围点缀等合适节点短时插入 2–4 秒 B-roll 或过场（或使用 **0 积分 Nano Banana** 补充小比例插画），避免吉祥物喧宾夺主、抢走数据与结论的注意力。
- **为什么首选方案 A（`WeZZard/antigravity-flow`）**：
  - 直接通过 Antigravity 本地内置浏览器以真实 UI 方式操作 `https://flow.google.com/`，无需维护非官方逆向接口、Chrome 调试端口或额外 MCP 服务；
  - 默认开启 **Checkpoint 确认模式**，每次生成前读取页面实时扣点数并确认，对 Google AI Pro 主力账号更友好、更省积分；
  - 与仓库内置工作区 Skill [`.agents/skills/fundnotes-flow-video/SKILL.md`](../.agents/skills/fundnotes-flow-video/SKILL.md) 配合，开箱自带品牌画风锁定、合规红线与合成脚本。

---

## 二、本地电脑一次性初始化（约 5 分钟）

### 1. 安装 `WeZZard/antigravity-flow` 插件
在本地电脑终端执行：
```bash
agy plugin install https://github.com/WeZZard/antigravity-flow
```

### 2. 确认插件与项目 Skill 已启用
打开 Antigravity 的 **Customizations / Plugins** 页面：
- 确认全局插件 `antigravity-flow` 为 **Enabled**；
- 在本仓库目录下自动发现项目级 Skill：`fundnotes-flow-video`（位于 [`.agents/skills/fundnotes-flow-video/`](../.agents/skills/fundnotes-flow-video/SKILL.md)）。

### 3. 安装本地 `ffmpeg` / `ffprobe`
合成脚本 [`scripts/compose_flow_video.py`](../scripts/compose_flow_video.py) **仅依赖 Python 3.11+ 标准库、Pillow 和 `ffmpeg`/`ffprobe`**（无需安装 `numpy` 或 `playwright`）：

```bash
# macOS
brew install ffmpeg

# Windows
winget install Gyan.FFmpeg

# Ubuntu / Debian Linux
sudo apt-get update && sudo apt-get install -y ffmpeg
```

验证安装：
```bash
ffmpeg -version | head -n 1 && ffprobe -version | head -n 1
```

### 4. 建立常驻 Flow 项目并上传吉祥物素材（仅做一次）
1. 在本地 Antigravity 内置浏览器中打开并登录 `https://flow.google.com/`；
2. 避免频繁新建项目触发风控，统一新建 **1 个常驻项目**：**`80号慢巴士 · FundNotes`**；
3. 上传以下 4 张本地透明 PNG，并按约定命名以便在提示词中用 `@handle` 引用：

| Flow Handle | 本地文件 | 主要用途 |
| :--- | :--- | :--- |
| `@slow_bus` | `assets/mascot/bus_hero.png` | 开场钩子、穿越风浪、转场 |
| `@aman_tea` | `assets/mascot/sloth_tea_calm.png` | 淡定喝茶看波动 B-roll |
| `@aman_guide` | `assets/mascot/sloth_ticket_guide.png` | 检票迎客、收尾彩蛋 |
| `@aman_point` | `assets/mascot/sloth_pointing.png` | 划重点、科普过渡 |

---

## 三、日常制作 4 步 SOP

### 第 1 步：初始化该期 `flow/` 目录
```bash
# 推荐：混合模式（在现有 render_video.py 成品中插入/替换 Flow 片段）
python3 scripts/compose_flow_video.py videos/<slug> --init-template --mode hybrid

# 可选：独立模式（纯 Flow 镜头拼接 + Style C 边框/字幕/配乐）
python3 scripts/compose_flow_video.py videos/<slug> --init-template --mode standalone
```

生成目录结构：
```text
videos/<slug>/flow/
├── storyboard.md      # 给 antigravity-flow 使用的分镜计划
├── manifest.json      # 给 compose_flow_video.py 使用的合成清单
└── clips/             # 存放从 Flow 下载的 mp4（已加入 .gitignore，不污染仓库体积）
    └── .gitkeep
```

### 第 2 步：在本地 Antigravity 中生成并下载片段
直接用自然语言发给本地 Antigravity（会自动触发 `fundnotes-flow-video` 与 `antigravity-flow`）：
> “按 `videos/<slug>/flow/storyboard.md` 和 `fundnotes-flow-video` 规范，使用 Checkpoint 模式在 `80号慢巴士 · FundNotes` 项目里生成 S01–S02 片段（9:16、x1、无台词），生成前先报实时扣点数；定稿后按 `1080p Upscaled`（0 积分）下载到 `videos/<slug>/flow/clips/`。”

可复用提示词模板见 [`.agents/skills/fundnotes-flow-video/references/prompt-templates.md`](../.agents/skills/fundnotes-flow-video/references/prompt-templates.md)。

### 第 3 步：校验 `manifest.json`（不耗积分、不渲染）
```bash
python3 scripts/compose_flow_video.py videos/<slug> --validate
```
预检会自动检查：
- `ffmpeg` / `ffprobe` 与内置霞鹜文楷字体是否就位；
- 所有素材是否存在、分辨率/画幅是否匹配（横向 16:9 放入竖屏视口会给出裁剪警告）；
- `replace_range` 区间是否越界或重叠；
- `tag` / `title` / `subtitle` / `disclaimer` 及字幕内容是否触发小红书限流词；
- 无音轨片段提示（合成时自动补静音轨 `anullsrc`，避免报错）。

### 第 4 步：合成成片并刷新画廊
```bash
# 仅打印 FFmpeg 命令预览
python3 scripts/compose_flow_video.py videos/<slug> --dry-run

# 正式合成并刷新根目录 showcase.html
python3 scripts/compose_flow_video.py videos/<slug> --update-showcase
```

默认产物输出到 `videos/<slug>/dist/`（如 `<output_stem>.mp4`、可选 `<output_stem>-bgm-only.mp4` 及 `poster.jpg`），**不会覆盖**原始纯 Python 渲染的视频文件。

---

## 四、`manifest.json` 常用配置速查

### 1. 混合模式（`hybrid`，推荐）
- `prepend` / `append`：在基础视频开头或结尾追加 Flow 片段（支持 `"audio": "native" | "silent" | "相对音频路径"`）。
- `replace_range`：替换基础视频 `[start, end]` 区间的**画面**，**原音轨无损直通（`-c:a copy`）确保零音画偏移**；若 `render_subtitles: true`，会自动从 `data/timeline.json` 或 `dist/subtitles.srt` 截取对应时间段字幕并以霞鹜文楷叠加，同时绘制一致的底部进度条。
- `speed_fit`：`"trim"`（截断或末尾定格）、`"loop"`（循环填满）、`"stretch"`（变速铺满）。
- `frame`：`"notebook"`（Style C 方格纸 + 不对称胶带圆角视口）或 `"full"`（9:16 满屏 + 可选角落徽标）。

```json
{
  "mode": "hybrid",
  "base_video": "dist/us-asset-allocation-2026-vertical.mp4",
  "base_bgm_video": "dist/us-asset-allocation-2026-bgm-only.mp4",
  "output_stem": "us-asset-allocation-2026-flow",
  "poster_sec": 1.2,
  "slots": [
    {
      "id": "S01_hook",
      "action": "prepend",
      "clip": "flow/clips/S01_hook.mp4",
      "duration": 5.0,
      "frame": "full",
      "audio": "silent",
      "show_badge": true,
      "tag": "开场引子"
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
      "render_subtitles": true
    }
  ]
}
```

### 2. 独立模式（`standalone`）
适合制作纯故事向预告片或 15–30 秒 IP 短片：`shots[]` 自动通过 `xfade` / `acrossfade` 平滑转场，`audio_mode` 支持 `"native"` / `"file"` / `"dual_masters"` / `"silent"`，并自动叠压 `dist/subtitles.srt`（或 `subtitles_file` / 内联 `subtitles`）。

---

## 五、1,050 积分/月预算规划与合规红线

| 阶段 / 用途 | 推荐模型与参数 | 参考消耗 | 策略建议 |
| :--- | :--- | :---: | :--- |
| 扩展 IP 新姿势 / 手账插画 | `Nano Banana 2.1`（`Mode: Image`） | **0 积分** | 白色纯底生成后用 `scripts/process_mascot.py` 抠图 |
| 镜头构图与动态试错 | `Omni 1.2 Flash (360p, 4s–6s)` 或 `Veo 3.1 - Lite` | 约 8–10 积分/条 | 先验动作与构图，避免直接烧高档位 |
| 正式出片定稿 | `Omni 1.2 Flash (720p, 4s–8s, x1)` | 约 15–25 积分/条 | 每期 3–5 镜（约 40–100 积分），**够跑 10–25 期/月** |
| 本地下载导出版 | **`1080p Upscaled`** 或 **`720p Original size`** | **0 积分** | **禁止误点 `4K Upscaled · 50 credits`**（竖屏小红书/视频号无需 4K） |

**双平台合规红线**：
- Flow 画面内**不要**生成具体基金代码、收益率数字、产品名（八十分记账 / FundTrack）、网址或二维码；
- 所有导流信息与合规免责声明统一由仓库渲染管线控制（小红书版保持纯科普、零导流）。

---

## 六、常见问题排查

1. **Google Flow 网页改版导致插件找不到按钮**：
   在本地 Antigravity 中输入 `/flow-sync`，触发 `antigravity-flow` 的只读零积分页面巡检与同步修复。
2. **提示 `LOGIN_REQUIRED` / 登录态失效**：
   在 Antigravity 内置浏览器中直接访问 `https://flow.google.com/` 手动完成 Google 登录，再继续当前对话（插件会自动复用同一个标签页会话）。
3. **运行 `--validate` 报错 `未找到 ffmpeg/ffprobe`**：
   按本文第二节第 3 步安装对应系统的 `ffmpeg` 并重开终端。
4. **为什么 `flow/clips/*.mp4` 没有被 Git 提交？**：
   原始 Flow 分镜片段体积较大且属于中间素材，已写入 `.gitignore`；仓库只保留轻量的 `storyboard.md`、`manifest.json`（及最终精选并入 `dist/` 的成片，按需提交）。
5. **想改用无人值守的远程/GitHub Actions 自动生成视频？**：
   `antigravity-flow` 依赖本地图形界面登录，不适用于 CI 或无界面云端环境；届时可另接官方 Gemini API（`gemini-omni-1.2-flash`），直接使用 Google AI Pro 每月附带的 API 额度。
