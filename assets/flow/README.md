# 「80号慢巴士」常驻 Google Flow 视频素材库

本目录存放通过常驻 Google Flow 项目生成、并经 **`1080p Upscaled`（0 积分）** 导出的全期数可复用竖屏视频素材。

- **常驻 Flow 项目**：`80号慢巴士 · FundNotes`
- **项目地址**：https://flow.google.com/project/9bfce5b3-b582-45db-8834-16a9a40d9d13
- **生成模型与规格**：`Omni 1.2 Flash` · `Video → Ingredients` · `9:16` · `720p` 生成 → `1080p Upscaled`（0 积分）导出
- **统一编码参数**：`1080×1920`（H.264）+ AAC 音轨 · `24 fps` · `6.016s`
- **积分消耗记录**：当前定稿 5 段各 18 积分（90 积分），导出阶段 **0 积分**（含此前迭代重生成/试修共耗 144 积分，剩余 **906 / 1,050**）。

---

## 素材清单

| 文件名 | 复用场景 / 用途 | `@handle` | 分辨率 / 时长 / 帧率 | 文件大小 | Flow Clip ID |
| :--- | :--- | :--- | :--- | :---: | :--- |
| [`slow_bus_opening.mp4`](./slow_bus_opening.mp4) | 片头行驶钩子（林间小路、云雾过山车起伏远山、阿慢稳扶窗沿向前行驶） | `@slow_bus` | `1080×1920` / `6.016s` / `24 fps` | 6.2 MB (`6,525,067 B`) | `5ec9753e-2194-46a2-82d3-c66acd5bda00` |
| [`aman_tea_loop.mp4`](./aman_tea_loop.mp4) | Scene 2 阿慢观察员微动作循环（喝茶吹热气） | `@aman_tea` | `1080×1920` / `6.016s` / `24 fps` | 3.0 MB (`3,149,420 B`) | `073576dc-f4a8-4f1a-8eee-5b184cee9e1c` |
| [`aman_point_loop.mp4`](./aman_point_loop.mp4) | Scene 3 阿慢划重点微动作循环（轻点手指、歪头微笑） | `@aman_point` | `1080×1920` / `6.016s` / `24 fps` | 3.3 MB (`3,457,525 B`) | `be41a602-dd76-4c01-907f-18cb97b2f95e` |
| [`slow_bus_seasons.mp4`](./slow_bus_seasons.mp4) | Scene 5 → 6 四季穿越转场（春芽 → 夏荫 → 秋叶 → 冬雪，车头朝左向前行驶） | `@slow_bus` | `1080×1920` / `6.016s` / `24 fps` | 7.4 MB (`7,743,738 B`) | `9705a7c3-3b6c-4640-9ac9-8990196d0cae` |
| [`aman_guide_loop.mp4`](./aman_guide_loop.mp4) | Scene 7 阿慢检票收尾微动作循环（挥手道别、晃车票） | `@aman_guide` | `1080×1920` / `6.016s` / `24 fps` | 3.9 MB (`4,058,895 B`) | `3d78bc3c-f45f-44f7-8ff1-80e2b6b345ca` |

---

## 在合成脚本中引用

[`scripts/compose_flow_video.py`](../../scripts/compose_flow_video.py) 的 `resolve_path()` 会自动回退到仓库根目录解析相对路径，因此在任意期数的 `videos/<slug>/flow/manifest.json` 中可直接引用：

```json
{
  "id": "S02_aman_tea",
  "action": "replace_range",
  "start": 2.0,
  "end": 8.0,
  "clip": "assets/flow/aman_tea_loop.mp4",
  "speed_fit": "loop",
  "frame": "full"
}
```

- **音频提示**：素材内置轻柔环境音轨（AAC），如需与统一旁白（`zh-CN-YunxiNeural` + 原创 BGM）叠加或避免干扰，请在 `prepend` / `append` 槽位设置 `"audio": "silent"`；`replace_range` 会默认无损保留原视频音轨（`-c:a copy`）。
- **备注**：[`slow_bus_opening.mp4`](./slow_bus_opening.mp4) 与 [`slow_bus_seasons.mp4`](./slow_bus_seasons.mp4) 均已修正为顺着 `@slow_bus` 原图**车头朝左、向前（从右向左）行驶**，且背景风景从左向右平稳后退、无倒车或多余肢体瑕疵；3 段阿慢微动作循环均为 `#FCF9F2` 暖米纸色纯底、完全固定机位。
