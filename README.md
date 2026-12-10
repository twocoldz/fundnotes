# 80号慢巴士（fundnotes）

> **做 80 分投资者，过满分生活** ——「八十分记账」配套基金知识科普手账库，面向 **微信公众号贴图** 与 **小红书图文笔记** 双平台同步输出。

---

## 一、项目定位与双向闭环

**80号慢巴士** 是一套以「轻手绘纸感笔记」为视觉载体的基金通识与理性养基分享项目，与微信小程序 **八十分记账（FundTrack）** 深度咬合：

1. **内容反哺工具**：每期科普拆解一个真实的养基认知误区或规则痛点（如基金 5 大类、A/C 类选择、隐性三费、宽基编制规则等），自然对应到「八十分记账」中的**四笔钱分桶、7 大类资产视图、费率成本汇总（`R = A + B - C`）、XIRR 真实年化**与**买入初心记录**。
2. **双平台合规引流闭环**：
   - **微信贴图（`dist/wechat/`）**：尾页附「八十分记账」小程序高清太阳码，读者长按即可直达记账；同时「八十分记账」内置的 **「八十分书架」** 支持通过 `wx.openOfficialAccountArticle` 直接回跳阅读本系列公众号文章，形成双向闭环。
   - **小红书图文（`dist/xhs/`）**：自动剥离太阳码与站外引流敏感词，通过统一品牌名 **「80号慢巴士」** 建立跨平台心智，由同名公众号与小程序承接。

---

## 二、仓库结构

```text
fundnotes/
├── README.md                  # 项目概览与渲染快速上手
├── .gitignore                 # 忽略临时与缓存文件
├── assets/
│   ├── brand/                 # 「八十分记账」小程序 Logo 与太阳码原图
│   ├── mascot/                # 原创手绘 IP「80号慢巴士」与「阿慢车长」多姿态透明素材
│   └── fonts/                 # 可选离线手写字体目录（见内附说明）
├── docs/
│   ├── content-plan.md        # 5 大专栏体系、Season 1 排期与产品功能映射
│   └── style-guide.md         # 风格 C 手账规范、配色表、IP 设定与双平台合规红线
├── templates/
│   └── style-c-notebook.html  # 3:4 轻手绘笔记卡片模板（1080×1440，100% 离线渲染）
├── scripts/
│   ├── process_mascot.py      # 边缘洪水填充抠图脚本（生成透明 RGBA 吉祥物素材）
│   └── render_post.py         # 一键双平台渲染器（含溢出检测与小红书合规校验）
└── posts/
    └── 001-fund-categories/   # Vol.01 完整样稿（笔记底稿 / 卡片配置 / 双平台文案 / 导出成图）
```

---

## 三、快速出图

环境依赖：`python3`、`playwright`（需本地 Chrome/Chromium）、`Pillow`。渲染过程 **100% 离线运行**，不依赖外部 CDN。

```bash
# 同时导出微信公众号贴图版（wechat/ 带太阳码）与小红书合规版（xhs/ 无码）
python3 scripts/render_post.py posts/001-fund-categories --platform both

# 仅导出单平台
python3 scripts/render_post.py posts/001-fund-categories --platform wechat
python3 scripts/render_post.py posts/001-fund-categories --platform xhs
```

渲染脚本会自动执行三项校验：
1. **零溢出检查**：确保每张卡片严格控制在 `1080×1440px` 内不被裁切；
2. **资源完整性检查**：确保所有插画、Logo、太阳码图片均成功加载（`naturalWidth > 0`）；
3. **小红书合规门禁**：自动扫描 `xhs` 输出页，禁止出现太阳码图片及“微信 / 扫码 / 二维码 / 太阳码 / 加微”等引流敏感词。

---

## 四、已上线 / 规划内容索引（3 图极简真人版 · 第一季 12 期）

| 期号 | 标题 | 对应专栏 | 状态 |
| :--- | :--- | :--- | :--- |
| [Vol.01](posts/001-fund-categories-safe/notes.md) | 基金分类（上）：货币和债券基金，放稳健钱前先分清这两类 | 基金品类地图 | 3 图文稿完成（待渲染） |
| [Vol.02](posts/002-fund-categories-equity/notes.md) | 基金分类（下）：混合、股票和 QDII，长钱到底该放哪一类？ | 基金品类地图 | 3 图文稿完成（待渲染） |
| [Vol.03](posts/003-ac-class-bond/notes.md) | A/C 类怎么选（上）：纯债买 C 图个免申购，拿满 4 个月就已经亏了 | 费用与份额避坑 | 3 图文稿完成（待渲染） |
| [Vol.04](posts/004-ac-class-equity/notes.md) | A/C 类怎么选（下）：偏股基算上赎回费阶梯，1 年才是真分界 | 费用与份额避坑 | 3 图文稿完成（待渲染） |
| [Vol.05](posts/005-fund-hidden-fees/notes.md) | 费用账本（上）：账单没扣钱，净值却每天变少？算清隐性三费 | 费用与份额避坑 | 3 图文稿完成（待渲染） |
| [Vol.06](posts/006-fund-7day-rule/notes.md) | 费用账本（下）：不到 7 天卖基金扣 1.5%，天数到底从哪天算？ | 费用与份额避坑 | 3 图文稿完成（待渲染） |
| [Vol.07](posts/007-index-vs-active/notes.md) | 指数还是主动基？算完 R=A+B-C，我把长钱底仓换成了宽基 | 指数与主动基金 | 3 图文稿完成（待渲染） |
| [Vol.08](posts/008-broad-index-size/notes.md) | 宽基图鉴（上）：沪深 300、中证 500、中证 1000 其实就差在公司大小 | 指数与主动基金 | 3 图文稿完成（待渲染） |
| [Vol.09](posts/009-broad-index-a500/notes.md) | 宽基图鉴（下）：都在说中证 A500，它和沪深 300 到底差在哪？ | 指数与主动基金 | 3 图文稿完成（待渲染） |
| [Vol.10](posts/010-xirr-and-review/notes.md) | 记账与复盘：平台显示的收益率，为什么总和我的体感不一样？ | 养基实操与复盘 | 3 图文稿完成（待渲染） |
| [Vol.11](posts/011-trading-time-1500/notes.md) | 交易规则：周五三点后买基金，钱真的在账户里白躺了 4 天 | 费用与份额避坑 | 3 图文稿完成（待渲染） |
| [Vol.12](posts/012-dividend-cash-vs-reinvest/notes.md) | 交易规则：基金分红不是白捡钱，但选错方式真的会多交手续费 | 费用与份额避坑 | 3 图文稿完成（待渲染） |
