# 80号慢巴士（fundnotes）

> **做 80 分投资者，过满分生活** ——「八十分记账」配套基金知识科普手账库，面向 **微信公众号贴图** 与 **小红书图文笔记** 双平台同步输出。

---

## 一、项目定位与双向闭环

**80号慢巴士** 是一套以 **霞鹜文楷（LXGW WenKai）轻手绘方格手账** 为视觉载体的基金通识与理性养基分享项目，与网页版记账工具 **八十分记账（[`https://eightypoints.ai.studio/`](https://eightypoints.ai.studio/)）** 深度咬合：

1. **内容反哺工具**：规划全 **30 期** 系列科普，目前已上线/完成样稿 **`Vol.01`–`Vol.20`** 与特别篇 **`SP.01`–`SP.05`**（其中 **`Vol.01`–`Vol.12`**、特别篇 **`SP.01`–`SP.02` / `SP.05`** 及视频 **`V01`–`V02`** 已发布），每期拆解一个真实的养基认知误区或最新监管规则，自然对应到「八十分记账」的**四笔钱分桶、7 大类资产视图、费率成本汇总（`R = A + B - C`）、XIRR 真实年化**与**买入初心记录**。
2. **双平台合规隔离**：
   - **微信贴图（`dist/wechat/`）**：尾页展示「八十分记账」网页版功能介绍、Logo 与高清二维码（直达 `https://eightypoints.ai.studio/`），读者扫码或浏览器打开即可使用（纯本地存储优先、无需下载安装）。
   - **小红书图文（`dist/xhs/`）**：彻底剥离产品名（「八十分记账」/ Logo 文字）、二维码、外部网址及跨平台导流词，P7 尾页自动切换为纯干货 **「80号慢巴士 · 本期行动清单」**，`copy-xhs.md` 仅分享纯方法论与手工复盘思路，规避平台软广与导流限流。

---

## 二、仓库结构

```text
fundnotes/
├── README.md                              # 项目概览、Vol.01–30 总索引与出图说明
├── .gitignore                             # 忽略临时与构建缓存文件
├── .github/workflows/                     # 自动渲染、画廊刷新及移动端主线/特别篇生成与修订工作流
├── .agents/skills/fundnotes-flow-video/   # 项目级 Google Flow（方案 A）视频工作流 Skill 与提示词模板
├── showcase.html                          # 全期图文与视频交互式画廊（已发布默认收折 + 一键复制文案）
├── assets/
│   ├── brand/                             # 「八十分记账」Logo 与网页版二维码（webapp-qrcode.png）
│   ├── mascot/                            # 原创手绘 IP「80号慢巴士」与「阿慢车长」透明素材
│   └── fonts/                             # 内置霞鹜文楷（LXGWWenKai-Regular/Bold.ttf）
├── docs/
│   ├── content-plan.md                    # 30 期完整课表、爆款复盘方法论与功能映射
│   ├── style-guide.md                     # Style C 霞鹜文楷手账视觉规范、配色与双平台合规红线
│   └── google-flow-guide.md               # 本地电脑 Google Flow（antigravity-flow）初始化与混合合成手册
├── templates/
│   └── style-c-notebook.html              # 3:4 霞鹜文楷轻手绘方格手账模板（1080×1440，100% 离线）
├── scripts/
│   ├── process_mascot.py                  # 边缘洪水填充抠图脚本（生成透明 RGBA 吉祥物素材）
│   ├── render_post.py                     # 双平台渲染器（字体检查、溢出校验、小红书合规与字数门禁）
│   ├── build_showcase.py                  # 生成与刷新交互式 showcase.html（图文/视频双支持、已发布收折）
│   ├── compose_flow_video.py              # Google Flow 片段 Style C 混合/独立 FFmpeg 合成器（零 numpy）
│   ├── generate_post.py / revise_post.py  # 自动化内容生成与修订脚本
└── posts/
    ├── 001-fund-categories/               # Vol.01：基金 5 大类别（已发布）
    ├── 002-fund-class-a-vs-c/             # Vol.02：2026 销售新规选 A 还是 C（已发布）
    ├── 003-fund-fees-breakdown/           # Vol.03：基金费用全景账单与三阶段降费（已发布）
    ├── 004-index-vs-active-funds/         # Vol.04：指数基金 vs 主动基金（已发布）
    ├── 005-broad-index-rules/             # Vol.05：常见宽基指数编制规则拆解（已发布 · 高表现）
    ├── 006-xirr-and-monthly-review/       # Vol.06：真实年化 XIRR 与月度复盘（已发布）
    ├── 007-fund-trading-time-guide/       # Vol.07：15:00 与 7 个自然日交易时间规则（已发布）
    ├── 008-fund-dividend-cash-vs-reinvest/# Vol.08：现金分红 vs 红利再投资（已发布）
    ├── 009-bond-fund-spectrum/            # Vol.09：债基 5 级光谱（已发布）
    ├── 010-hybrid-fund-suffix-guide/      # Vol.10：混合基金 4 种后缀避坑（已发布）
    ├── 011-growth-and-overseas-indexes/   # Vol.11：成长与海外 5 大宽基横评（已发布）
    ├── 012-dividend-low-vol-guide/        # Vol.12：红利与红利低波 4 大流派横评（已发布）
    ├── 013-etf-vs-feeder-fund/            # Vol.13：场内 ETF vs 场外联接基金 1 万元实算
    ├── 014-enhanced-index-vs-plain-index/ # Vol.14：指数增强 vs 纯宽基 5 年复利实算
    ├── 015-risk-metrics-mdd-sharpe-vol/   # Vol.15：最大回撤 / 夏普 / 波动率说人话横评
    ├── 016-fund-scale-sweet-spot/         # Vol.16：基金规模甜点区红绿灯（5000万 vs 百亿）
    ├── 017-read-quarterly-report/         # Vol.17：3 分钟读懂基金季报 4 大必看模块
    ├── 018-valuation-pe-pb-erp/           # Vol.18：PE / PB / 股债性价比与低 PE 陷阱
    ├── 019-spot-fake-diversification/     # Vol.19：3 招揪出伪分散与实仓体检表
    ├── 020-portfolio-health-checkup/      # Vol.20：半年持仓体检红黄绿清单（Season 3 收官）
    ├── sp01-dividend-index-rule-update/   # SP.01：上证红利 2026.12.14 规则修订（已发布）
    ├── sp02-personal-pension-year-end/    # SP.02：个人养老金年底闲聊（已发布 · 高表现）
    ├── sp03-morningstar-2026-investor-experience/ # SP.03：晨星 2026 报告精读（上）
    ├── sp04-morningstar-2026-managers-and-etf/    # SP.04：晨星 2026 报告精读（下）
    └── sp05-2026-fund-ranking-reversal/         # SP.05：2026 基金排位赛反转（周末闲聊 · 已发布）
```

---

## 三、快速出图

环境依赖：`python3`、`playwright`（需本地 Chrome/Chromium）、`Pillow`，仓库已在 `assets/fonts/` 内置离线手写字体 `LXGWWenKai`。渲染过程 **100% 离线运行**，并自动更新根目录 [`showcase.html`](showcase.html)。

```bash
# 同时导出微信公众号贴图版（wechat/ 带网页版二维码）与小红书合规版（xhs/ 无码）
python3 scripts/render_post.py posts/009-bond-fund-spectrum --platform both

# 仅导出单平台 / 单独刷新画廊
python3 scripts/render_post.py posts/009-bond-fund-spectrum --platform xhs
python3 scripts/build_showcase.py
```

渲染脚本会自动执行五项校验：
1. **字体就位校验**：自动优先加载 `assets/fonts/` 下的 `LXGWWenKai` 字体，并在 `document.fonts` 中确认真实生效；
2. **零溢出检查**：确保每张卡片严格控制在 `1080×1440px` 内不被裁切；
3. **资源完整性检查**：确保所有插画、Logo、网页版二维码图片均成功加载（`naturalWidth > 0`）；
4. **小红书合规门禁**：自动扫描 `xhs` 输出页的 DOM 文本与图片资产及 `copy-xhs.md` 全文，禁止出现二维码、含产品名的 Logo、外部网址、软广工具词及跨平台导流触发词；
5. **双平台字数校验**：自动校验 `copy-xhs.md` 与 `copy-wechat.md` 的所有标题均 **≤ 20 字**、正文（含标签）均 **≤ 1000 字**（UTF-16 口径）。

---

## 四、已上线 / 30 期规划内容索引（详见 [30 期全景计划](docs/content-plan.md)）

| 期号 | 标题 | 对应专栏 | 状态 |
| :--- | :--- | :--- | :--- |
| [Vol.01](posts/001-fund-categories/notes.md) | 一图看懂基金 5 大类别：货币 / 债券 / 混合 / 股票 / QDII | 基金品类地图 | **已发布** |
| [Vol.02](posts/002-fund-class-a-vs-c/notes.md) | 2026 销售新规后，买基金选 A 还是 C？新版临界天数全变了 | 费用与份额避坑 | **已发布** |
| [Vol.03](posts/003-fund-fees-breakdown/notes.md) | 基金费用全景账单：除了 7 天 1.5%，每天从净值里暗扣哪些钱？ | 费用与份额避坑 | **已发布** |
| [Vol.04](posts/004-index-vs-active-funds/notes.md) | 指数基金 vs 主动基金：普通人怎么拿稳市场 Beta？ | 指数与主动基金 | **已发布** |
| [Vol.05](posts/005-broad-index-rules/notes.md) | 常见宽基指数编制规则拆解：沪深 300 / 中证 A500 / 中证 500 / 中证 1000 | 指数与主动基金 | **已发布 · 高表现** |
| [Vol.06](posts/006-xirr-and-monthly-review/notes.md) | 为什么平台收益率常骗了你？用 XIRR 与初心记录做月度复盘 | 养基实操与复盘 | **已发布** |
| [Vol.07](posts/007-fund-trading-time-guide/notes.md) | 基金买入时间：为什么周五 15:00 后买，收益晚整整 4 天？ | 费用与份额避坑 | **已发布** |
| [Vol.08](posts/008-fund-dividend-cash-vs-reinvest/notes.md) | 现金分红 vs 红利再投资：基金分红真的是白赚的吗？ | 费用与份额避坑 | **已发布** |
| [Vol.09](posts/009-bond-fund-spectrum/notes.md) | 债券基金内部拆解：短债 / 中长纯债 / 一级债 / 二级债 / 可转债基，波动差 10 倍 | 品类深潜与指数进阶 | **已发布** |
| [Vol.10](posts/010-hybrid-fund-suffix-guide/notes.md) | 混合基金避坑指南：偏股 / 偏债 / 平衡 / 灵活配置，别被名字蒙蔽双眼 | 品类深潜与指数进阶 | **已发布** |
| [Vol.11](posts/011-growth-and-overseas-indexes/notes.md) | 成长与海外宽基地图：创业板 / 科创 50 / 恒生科技 / 标普 500 / 纳指 100 | 品类深潜与指数进阶 | **已发布** |
| [Vol.12](posts/012-dividend-low-vol-guide/notes.md) | 红利与红利低波指数：股息率加权的秘密与 4 大红利流派横评 | 品类深潜与指数进阶 | **已发布** |
| [Vol.13](posts/013-etf-vs-feeder-fund/notes.md) | 场内 ETF vs 场外联接基金：1 万元实算差多少钱？渠道、溢价与定投二选一 | 品类深潜与指数进阶 | **已完成 · 待发布** |
| [Vol.14](posts/014-enhanced-index-vs-plain-index/notes.md) | 指数增强 vs 纯宽基：收更贵管理费，真能稳赚超额（Alpha）吗？ | 品类深潜与指数进阶 | **已完成 · 待发布** |
| [Vol.15](posts/015-risk-metrics-mdd-sharpe-vol/notes.md) | 别只看近 1 年涨幅！3 个说人话风控指标横评（回撤 / 夏普 / 波动率） | 看懂指标与持仓体检 | **已完成 · 待发布** |
| [Vol.16](posts/016-fund-scale-sweet-spot/notes.md) | 基金规模“甜点区”红绿灯：5000 万清盘线 vs 百亿船大难掉头 | 看懂指标与持仓体检 | **已完成 · 待发布** |
| [Vol.17](posts/017-read-quarterly-report/notes.md) | 3 分钟读懂基金季报：只看这 4 个模块就能避开 90% 的踩坑盲区 | 看懂指标与持仓体检 | **已完成 · 待发布** |
| [Vol.18](posts/018-valuation-pe-pb-erp/notes.md) | 估值百分位（PE / PB / 股债性价比）横评：为什么周期股越低 PE 越危险？ | 看懂指标与持仓体检 | **已完成 · 待发布** |
| [Vol.19](posts/019-spot-fake-diversification/notes.md) | 买了 10 只基金还是同涨同跌？3 招揪出“伪分散”（附 Vol.05 实仓体检表） | 看懂指标与持仓体检 | **已完成 · 待发布** |
| [Vol.20](posts/020-portfolio-health-checkup/notes.md) | 经理离任、漂移与清盘预警：半年持仓体检 3 档红黄绿清单 | 看懂指标与持仓体检 | **已完成 · 待发布** |
| `Vol.21`–`Vol.25` | 四笔钱实操 / 股债低相关性 / 黄金定位 / 养老金 Y 类与 FOF / 跨平台对账模板 | 组合配置与四笔钱 | 规划中 |
| `Vol.26`–`Vol.30` | 微笑曲线与钝化 / 止盈与再平衡 / 亏 20% 体检法 / 正负 Gamma 行为税 / 年度复盘总索引 | 穿越牛熊与正 Gamma | 规划中 |

---

## 五、特别篇 / 热点加更索引（`SP` 系列，不占用 `Vol.01–30` 主线排期）

> 通过独立工作流 `Mobile Generate Special Post (特别篇)` 生成到 `posts/spXX-<slug>/`，专门响应近期市场规则调整、突发热点、周末闲聊或读者点菜，完全不打乱主线 30 期编号。

| 期号 | 标题 | 分类角标 | 状态 |
| :--- | :--- | :--- | :--- |
| [SP.01](posts/sp01-dividend-index-rule-update/notes.md) | 上证红利改规则了！一图看懂 2026.12.14 编制修订改了啥 | 热点加更 | **已发布** |
| [SP.02](posts/sp02-personal-pension-year-end/notes.md) | 最后两周！1.2 万个人养老金，今年到底交不交？ | 周末闲聊 | **已发布 · 高表现** |
| [SP.03](posts/sp03-morningstar-2026-investor-experience/notes.md) | 晨星 2026 报告精读（上）：买基金别只看大牌的 4 个反常识数据 | 热点加更 | **已完成 · 待发布** |
| [SP.04](posts/sp04-morningstar-2026-managers-and-etf/notes.md) | 晨星 2026 报告精读（下）：经理任期不足 4 年，ETF 时代怎么选？ | 热点加更 | **已完成 · 待发布** |
| [SP.05](posts/sp05-2026-fund-ranking-reversal/notes.md) | 2026 基金排位赛反转：246 只“翻倍基”集体清零！ | 周末闲聊 | **已发布** |

---

## 六、动态数据视频索引（`videos/`，竖屏 9:16）

> 延续「80号慢巴士」霞鹜文楷 Style C 手账风，基于真实日线行情与 Python + FFmpeg 自动化管线产出（支持 `AI 旁白 + 原创纯音乐` 与 `无旁白纯音乐` 双版导出）。

| 编号 | 主题 | 时长 / 规格 | 交付文件 | 状态 |
| :--- | :--- | :--- | :--- | :--- |
| **V01** | 2026 资产配置实测：跌宕一年里，如何把波动降掉 75%？（含 Google Flow 片头/四季转场/动态阿慢、相关性与两年再平衡） | `148.99s` · `1080×1920` · 30fps | [脚本与双平台文案](videos/v01-asset-allocation-2026/script.md) · [主成片（旁白+配乐）](videos/v01-asset-allocation-2026/dist/asset-allocation-2026-vertical.mp4) · [纯音乐版](videos/v01-asset-allocation-2026/dist/asset-allocation-2026-bgm-only.mp4) · [字幕 SRT](videos/v01-asset-allocation-2026/dist/subtitles.srt) | **已发布** |
| **V02** | 2026 美股资产配置实测：避开伪分散，把波动降掉 75%！（含 Google Flow 片头/四季转场/动态阿慢、标普/纳指高相关与长短美债） | `174.56s` · `1080×1920` · 30fps | [脚本与双平台文案](videos/v02-us-asset-allocation-2026/script.md) · [主成片（旁白+配乐）](videos/v02-us-asset-allocation-2026/dist/us-asset-allocation-2026-vertical.mp4) · [纯音乐版](videos/v02-us-asset-allocation-2026/dist/us-asset-allocation-2026-bgm-only.mp4) · [字幕 SRT](videos/v02-us-asset-allocation-2026/dist/subtitles.srt) | **已发布** |
| **V03** | 2027 新年快乐！阿慢车长祝你：新的一年，好好生活（纯贺岁无理财说教，复用全部 5 段 Google Flow 动态素材） | `63.60s` · `1080×1920` · 30fps | [脚本与双平台文案](videos/v03-new-year-2027/script.md) · [主成片（旁白+配乐）](videos/v03-new-year-2027/dist/new-year-2027-vertical.mp4) · [纯音乐版](videos/v03-new-year-2027/dist/new-year-2027-bgm-only.mp4) · [字幕 SRT](videos/v03-new-year-2027/dist/subtitles.srt) | **已完成 · 待发布** |

> **共享 Flow 动效加载器**：[`scripts/flow_clip_loader.py`](scripts/flow_clip_loader.py) 负责将 [`assets/flow/`](assets/flow/) 中的常驻素材（开场钩子、四季转场与 3 段 `#FCF9F2` 纯底阿慢循环）做自动洪水填充抠像、无缝淡入循环及半透明手账卡片叠层，供 `V01` / `V02` 及后续视频 `render_video.py` 直接复用。

> **Google Flow 混合 B-roll 扩展（本地电脑 · 方案 A）**：支持在本地 Antigravity IDE/App 中配合 `WeZZard/antigravity-flow` 插件与项目 Skill [`.agents/skills/fundnotes-flow-video/`](.agents/skills/fundnotes-flow-video/SKILL.md) 生成「80号慢巴士 / 阿慢车长」动效短片，再由 [`scripts/compose_flow_video.py`](scripts/compose_flow_video.py) 无损合入现有 Style C 数据视频（详见 [本地初始化与操作手册](docs/google-flow-guide.md)）：
>
> ```bash
> python3 scripts/compose_flow_video.py videos/<slug> --init-template --mode hybrid
> python3 scripts/compose_flow_video.py videos/<slug> --validate
> python3 scripts/compose_flow_video.py videos/<slug> --update-showcase
> ```

---

## 七、资产配置回测工具（Web 交互版 + CLI 内容生产版）

将 V01 / V02 视频中的真实日线回测管线抽离为共享工具，统一使用 **Yahoo Finance 含息复权日线（全收益代理）**，覆盖 **人民币（A 股 / 港股 / QDII 共 18 只，含中证 A500、30 年国债、日经 225 QDII）** 与 **美元（美股 / 美债 / 黄金 / 比特币现货 ETF 共 11 只）** 两个 5 年期资产池：

### 1. 交互式 Web 回测实验室（方案 A · [`backtest.html`](backtest.html)）
- **在线访问（GitHub Pages）**：[`https://twocoldz.github.io/fundnotes/backtest.html`](https://twocoldz.github.io/fundnotes/backtest.html)（也可在本地直接双击打开，零 `fetch()` 依赖、离线可用）。
- **核心能力**：自由调配权重与基准对照、切换 1/2/3/5 年及自定义区间（支持晚上市标的自动对齐起点并顶部提示）、支持一次性投入与**每月定投（XIRR）**、5 种再平衡策略与交易摩擦成本、实时展示**净值/金额/水下回撤曲线、波动风险贡献拆解、相关性热力图与「阿慢车长诊断」**，并支持 URL 链接分享、`隐藏代码（小红书合规）` 开关以及一键导出 Style C `1080×1440` 手账图 PNG / CLI 配置 JSON / Markdown 核验表 / 日线 CSV。
- **每日自动更新**：[`.github/workflows/update-backtest-data.yml`](.github/workflows/update-backtest-data.yml) 于每个工作日 `22:30 UTC`（北京时间次日 `06:30`）运行 `sync-data` 刷新 `tools/backtest/data/market_bundle.{json,js}`（休市或无新数据时自动跳过重写；有更新时自动触发 GitHub Pages 部署）。

### 2. 内容生产 CLI 工具（方案 B · [`scripts/backtest_tool.py`](scripts/backtest_tool.py)）
> 零 `numpy` / `matplotlib` / `pyyaml` 依赖（纯 Python 3.12 标准库 + Pillow）。

```bash
# 刷新 5 年日线共享数据包（market_bundle.json / market_bundle.js）
python3 scripts/backtest_tool.py sync-data

# 查看内置资产池（CN/HK/QDII + US）
python3 scripts/backtest_tool.py list-assets

# 按 JSON 配置运行回测，输出核验报告、对齐 CSV 与 4 张 Style C 1080×1440 卡片
python3 scripts/backtest_tool.py run tools/backtest/configs/v01-cn-2026.json --out out/v01 --platform both
python3 scripts/backtest_tool.py run tools/backtest/configs/v02-us-2026.json --out out/v02 --platform both
python3 scripts/backtest_tool.py run tools/backtest/configs/cn-5y-cycle.json --out out/cn5y --platform both
```

- 资产池与预设方案：[`tools/backtest/catalog.json`](tools/backtest/catalog.json)（CLI 配置模板位于 `tools/backtest/configs/`）。
- 核心模块：[`scripts/backtest_engine.py`](scripts/backtest_engine.py)（与 [`tools/backtest/engine.js`](tools/backtest/engine.js) 保持一致算法口径）、[`scripts/backtest_cards.py`](scripts/backtest_cards.py)（纯 Pillow 手账卡片渲染，自动执行小红书禁用词与代码泄露检查）。

---

## 八、版权许可与免责声明

本项目采用**内容 / IP 素材与代码双轨非商用许可**，完整法律文本见根目录 [`LICENSE`](LICENSE)：

- **原创内容与 IP 素材（含待发布预览稿）**：`posts/`、`videos/`、`docs/`、`assets/mascot/`、`assets/flow/`、`assets/brand/` 等遵循 **[CC BY-NC-ND 4.0](https://creativecommons.org/licenses/by-nc-nd/4.0/)**。未经书面授权**禁止任何商业用途**，**禁止去水印、洗稿或二次改写分发**；非商业性转发或引用请清晰注明出处 **`80号慢巴士`** 并附原页面或仓库链接。
- **源代码、脚本、模板与网页工具**：`scripts/`、`tools/`、`templates/`、`backtest.html`、`showcase.html` 等遵循 **[PolyForm Noncommercial 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0)**（全仓禁止未经授权商用；非商用再分发须保留 `LICENSE` 顶部的 `Required Notice:` 声明）。
- **第三方字体与公开行情数据**：[`assets/fonts/`](assets/fonts/README.md) 中的霞鹜文楷（`LXGWWenKai`）沿用原 **SIL OFL 1.1** 开源字体协议；公开行情数据（Yahoo Finance、腾讯财经等）权利归各原数据提供方所有。
- **数据误差与投资风险免责声明**：本仓库全部内容、页面与回测工具均按「现状」提供，公开行情数据、复权口径、交易日对齐及计算程序均可能存在延迟、疏漏或出错的可能；所有输出仅作基金通识科普参考，**不构成任何投资建议或风险保证**，历史回测不代表未来表现，投资决策与盈亏风险由使用者自行核验并承担。
- **商用与授权联系**：[`eightypoints@hotmail.com`](mailto:eightypoints@hotmail.com)
