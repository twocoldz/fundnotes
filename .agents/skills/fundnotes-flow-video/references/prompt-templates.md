# 「80号慢巴士」Google Flow 提示词模板库

所有模板均遵循 `WeZZard/antigravity-flow` 的 **6 要素电影感公式**（景别与镜头 / 主体 `@handle` / 动作与时长 / 环境 / 光线配色 / 画面内运镜 + 环境音效），并内置 `fundnotes` **Style C 彩铅绘本画风锁定与无文字负向约束**。

> 使用时请确保 Flow 中已关闭 `Flow Agent`（Manual Mode），画幅设为 **`9:16`**，数量设为 **`x1`**，下载选 **`1080p Upscaled`（0 积分）** 或 **`720p Original size`（0 积分）**。

---

## 通用画风尾缀（每条视频提示词建议追加）

```text
Style: warm Japanese picture-book colored-pencil and soft ink-outline illustration on textured cream notebook paper (#F7F3EA), low-saturation palette of deep forest green (#2C5545), warm amber (#A97A32), and dusty slate blue (#4A657A), minimalist dot eyes, cozy gentle hand-drawn wobble. Negative constraints: no text, no letters, no Chinese characters, no numbers, no charts, no logos, no QR codes, no watermarks, no spoken dialogue, no realistic 3D or Pixar CGI render.
```

---

## 模板 1：「80号慢巴士」开场钩子（市场过山车 / 风雨稳行，4–6s，9:16）

- **推荐模型**：草稿 `Omni 1.2 Flash (360p, 4s)` → 定稿 `Omni 1.2 Flash (720p, 6s)`
- **Video Type**：`Ingredients`（绑定 `@slow_bus`）或 `Frames`（首帧上传 `assets/mascot/bus_hero.png`）

```text
Medium wide vertical shot, 35mm storybook illustration lens, gentle depth of field.
@slow_bus, a rounded vintage deep-forest-green and cream-white minibus carrying a spiral sketchbook and a tiny green sprout on its roof rack, drives steadily and calmly forward along a gently curving winding path.
Over 6 seconds, the bus glides smoothly forward as soft pencil-drawn hills and stylized paper clouds drift past; in the distant background, a faint whimsical line-drawn wave and gusting autumn leaves swirl gently before settling behind the bus.
Setting: a serene illustrated landscape reminiscent of textured warm Hobonichi grid paper, subtle hand-drawn road pebbles and small pine trees.
Lighting & color: soft diffused morning sunlight casting warm golden highlights on the cream roof, muted cream (#F7F3EA), deep forest green (#2C5545), and amber (#A97A32) accents.
Camera movement: slow steady tracking shot moving gently beside the front-three-quarter angle of the bus, keeping it centered in the middle third for vertical framing.
Audio: very soft ambient breeze and gentle rhythmic muffled tire hum, no music, no voice.
[append通用画风尾缀]
```

---

## 模板 2：「阿慢车长」淡定喝茶看波动（情绪共鸣 B-roll，4–6s，9:16）

- **推荐模型**：`Omni 1.2 Flash (720p, 5s)` 或 `Veo 3.1 - Lite (6s)`
- **Video Type**：`Ingredients`（绑定 `@aman_tea`）

```text
Medium close-up vertical portrait, 50mm gentle storybook lens, soft bokeh background.
@aman_tea, a gentle sloth conductor wearing a deep forest-green round conductor cap and an amber crossbody ticket satchel, sits calmly by a rounded vintage bus window holding a warm ceramic teacup and a small spiral notebook.
Over 5 seconds, delicate wisps of warm steam curl slowly upward from the teacup; the sloth blinks peacefully once and takes a serene slow glance out the window while giving a faint reassuring smile.
Setting: cozy wooden bus interior facing a bright rounded window where soft pastel landscape hills and gently drifting clouds glide past in slow motion.
Lighting & color: warm golden window light illuminating the sloth's fur texture and steam trails against soft cream and forest-green upholstery.
Camera movement: subtle slow dolly in toward the sloth and steaming teacup, keeping generous breathing room above the cap and below the satchel.
Audio: soft warm ceramic clink and gentle distant rain patter on glass, no dialogue, no music.
[append通用画风尾缀]
```

---

## 模板 3：时间复利 / 四季窗外转场（长周期与再平衡隐喻，4–8s，9:16）

- **推荐模型**：`Omni 1.2 Flash (720p, 6s–8s)`
- **Video Type**：`Ingredients`（绑定 `@slow_bus`）

```text
Elevated vertical wide shot, 28mm storybook illustration lens.
@slow_bus travels steadily left-to-right across a peaceful illustrated countryside path framed by rolling paper hills.
Over 8 seconds, the scenery outside smoothly transitions through gentle seasons: fresh spring sprouts bud beside the road, warm golden autumn leaves drift down, soft light winter flurries pass briefly, and bright sunlit greenery returns as the roof sprout grows slightly perkier.
Setting: handcrafted layered notebook-paper diorama countryside with delicate pencil-shaded trees, subtle dashed winding trail, and open sky occupying the upper frame.
Lighting & color: shifting natural pastel daylight harmonizing spring sage green, autumn amber (#A97A32), slate blue mist (#4A657A), and warm cream sky (#F7F3EA).
Camera movement: smooth slow pan following the bus along the gentle hillside curve without sudden cuts.
Audio: soft rustling leaves and calm distant wind chimes, no voice, no music.
[append通用画风尾缀]
```

---

## 模板 4：检票道别 / 收尾彩蛋（4–6s，9:16）

- **推荐模型**：`Omni 1.2 Flash (720p, 4s–6s)`
- **Video Type**：`Ingredients`（绑定 `@aman_guide`）

```text
Medium vertical shot, 50mm gentle storybook lens, warm uncluttered composition.
@aman_guide, a friendly sloth conductor in a deep forest-green round cap and amber crossbody ticket satchel, stands beside the open cream doorway of a vintage green minibus.
Over 5 seconds, the sloth happily holds up a blank cream paper ticket stub with soft perforated edges, gives a warm gentle nod, and waves slowly with one paw as golden afternoon light glints softly around the doorway.
Setting: quiet sunlit country bus stop with a wooden signpost (completely blank, no lettering), tiny wildflowers, and textured cream notebook-paper background.
Lighting & color: golden-hour soft backlight, warm cream (#F7F3EA), deep forest green (#2C5545), and amber (#A97A32).
Camera movement: locked-off cozy shot with a very subtle slow pull-back revealing the peaceful bus stop horizon.
Audio: soft paper rustle and warm distant birdsong, no speech, no music.
[append通用画风尾缀]
```

---

## 模板 5：Nano Banana 2.1（0 积分）扩绘手账插画模板

适合为图文卡片和视频封面免费扩充「阿慢车长」新姿势，生成后可直接用 `python3 scripts/process_mascot.py` 边缘洪水填充抠图成透明 RGBA 素材：

- **Flow 设置**：`Flow Agent` OFF → `Mode: Image` → `Model: Nano Banana 2.1`（`Thinking: Medium`）→ `Aspect ratio: 1:1` 或 `3:4` → `x2`
- **Prompt**：

```text
Full-body cute hand-drawn spot illustration of @aman_tea, the exact same minimalist sloth conductor wearing a deep forest-green round conductor cap (with no lettering or numbers, only a plain small gold round badge) and an amber crossbody ticket satchel, [ACTION: e.g., holding a tiny brass magnifying glass inspecting a small golden piggy bank / holding a tiny umbrella calmly under a soft rain cloud / watering a small green seedling in a clay pot]. Japanese picture-book colored-pencil and soft brown-charcoal ink-outline style, delicate paper grain shading inside the character. Isolated centered on a completely flat, solid pure white (#FFFFFF) seamless background with generous empty margins around all edges and zero ground shadows for clean cutout extraction. No text, no letters, no numbers, no logos, no 3D render.
```

---

## `storyboard.md` 示例（兼容 `flow-director` / `flow-generate`）

```markdown
# Flow Production Plan: V03 — 80号慢巴士 · <本期主题>

- **Project Name**: `80号慢巴士 · FundNotes`
- **Aspect Ratio**: `9:16`
- **Default Video Model**: `Omni 1.2 Flash` (draft `360p, 4s` / final `720p, 6s`, `x1`)
- **Default Image Model**: `Nano Banana 2.1` (`Thinking: Medium`, 0 credits)
- **Autonomy Mode**: `checkpoint`
- **Target Output Dir**: `videos/<slug>/flow/clips/`
- **Estimated Credits**: ~40–70 credits (download `1080p Upscaled`, 0 credits)

## Ingredients

| Handle | Category | Source | Local Path / Generation Prompt |
| :--- | :--- | :--- | :--- |
| `@slow_bus` | Uploads / Images | upload | `assets/mascot/bus_hero.png` |
| `@aman_tea` | Uploads / Images | upload | `assets/mascot/sloth_tea_calm.png` |
| `@aman_guide` | Uploads / Images | upload | `assets/mascot/sloth_ticket_guide.png` |
| `@aman_point` | Uploads / Images | upload | `assets/mascot/sloth_pointing.png` |

## Shot List

### S01 — 开场：80号慢巴士穿过风浪
- **Video Type**: Ingredients
- **Ingredients / Frames**: `@slow_bus`
- **Model**: Omni 1.2 Flash (720p, 6s, x1)
- **Target File**: `videos/<slug>/flow/clips/S01_hook.mp4`
- **Status**: pending
- **Prompt**: （粘贴模板 1 并按本期主题微调天气/背景隐喻）
- **Audio**: soft ambient breeze and muffled tire hum (no dialogue, no music)
- **Composition Slot**: `hybrid` → `prepend` (or `replace_range` `0.0–6.0s`)
```
