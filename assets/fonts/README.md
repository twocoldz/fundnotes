# 本地字体说明

为保证在任何离线环境下稳定渲染、`100%` 无外部 CDN 依赖，[手账风渲染模板](../../templates/style-c-notebook.html) 默认优先加载本地字体文件（若存在），并平滑回退到系统内置 CJK 字体：

- **标题与重点手写感**：优先读取本目录下的 `LXGWWenKai-Bold.ttf` / `LXGWWenKai-Regular.ttf`（霞鹜文楷，开源免费商用）；若未放置，自动回退至系统 `Noto Serif CJK SC`（思源宋体）配合手写装饰线与荧光笔高亮，同样具备杂志手账质感。
- **正文、数据与表格**：使用系统 `Noto Sans CJK SC`（思源黑体）并开启 `tabular-nums`，确保费率、百分比与持有天数对齐清晰、手机小屏易读。

如需启用霞鹜文楷手写字体，只需将以下文件放入本目录并重新运行渲染脚本即可，无需改动模板代码：

```text
assets/fonts/
├── LXGWWenKai-Bold.ttf
└── LXGWWenKai-Regular.ttf
```
