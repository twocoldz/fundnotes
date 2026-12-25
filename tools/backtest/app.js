/* Interactive app controller for backtest.html (works seamlessly on file:// & GitHub Pages). */
(function () {
  "use strict";

  const Engine = window.BacktestEngine;
  const Charts = window.BacktestCharts;

  let BUNDLE = window.FUNDNOTES_MARKET_BUNDLE || null;
  let LAST_RESULT = null;
  let _toastTimer = null;
  let clipboardApiUnavailable = false;

  const state = {
    market: "cn",
    presetId: "v01_balanced",
    heroLabel: "V01 均衡示范组合",
    weights: {},
    startDate: "2025-12-31",
    endDate: "latest",
    rangeKey: "y2026",
    investMode: "lump", // lump | dca
    initialCapital: 100000,
    dcaMonthly: 3000,
    rebalance: "quarterly",
    thresholdPct: 5,
    feeBps: 0,
    benchMode: "custom", // custom | asset | no_rebalance | none
    benchCustomLabel: "等权伪分散(25%×4)",
    benchCustomWeights: {},
    benchAsset: "",
    viewMode: "nav", // nav | wealth | drawdown
    hideCodes: true,
    visibleSeries: new Set(),
  };

  const $ = (id) => document.getElementById(id);

  function showToast(msg, isWarn = false) {
    const el = $("toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle("warn", Boolean(isWarn));
    el.classList.add("show");
    clearTimeout(_toastTimer);
    _toastTimer = setTimeout(() => el.classList.remove("show"), isWarn ? 2800 : 2000);
  }

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtPct(v, d = 2) {
    const n = Number(v || 0);
    return `${n >= 0 ? "+" : ""}${n.toFixed(d)}%`;
  }

  function fmtMoney(v, sym) {
    const n = Math.round(Number(v || 0));
    return `${n < 0 ? "-" : ""}${sym}${Math.abs(n).toLocaleString()}`;
  }

  function marketCfg() {
    return BUNDLE.catalog.markets[state.market];
  }

  function assetByKey(k) {
    return marketCfg().assets.find((a) => a.key === k);
  }

  function getRangeStartFor(key) {
    const md = BUNDLE.markets[state.market];
    const end = md.end_date;
    const endY = parseInt(end.slice(0, 4), 10);
    if (key === "y2026") return `${endY - 1}-12-31`;
    if (key === "y2") return `${endY - 2}-12-31`;
    if (key === "y3") return `${endY - 3}-12-31`;
    return md.start_date;
  }

  function loadPreset(presetId, keepRange) {
    const list = BUNDLE.catalog.presets[state.market] || [];
    const preset = list.find((p) => p.id === presetId) || list[0];
    if (!preset) return;
    state.presetId = preset.id;
    state.heroLabel = preset.label;
    state.weights = { ...preset.weights };
    state.rebalance = preset.rebalance || "quarterly";

    const bm = preset.benchmark || { mode: "none" };
    state.benchMode = bm.mode || "none";
    if (bm.mode === "custom") {
      state.benchCustomLabel = bm.label || "等权伪分散";
      state.benchCustomWeights = { ...bm.weights };
    } else if (bm.mode === "asset") {
      state.benchAsset = bm.asset || marketCfg().default_benchmark_asset;
    } else {
      state.benchAsset = marketCfg().default_benchmark_asset;
    }
    if (!keepRange) {
      state.rangeKey = "y2026";
      state.startDate = getRangeStartFor("y2026");
      state.endDate = BUNDLE.markets[state.market].end_date;
    }
    resetVisibleSeries();
  }

  function resetVisibleSeries() {
    const set = new Set(["hero", "hero_bh", "benchmark", "invested"]);
    Object.keys(state.weights).slice(0, 4).forEach((k) => set.add(k));
    state.visibleSeries = set;
  }

  function buildBenchmarkParam() {
    if (state.benchMode === "custom" && Object.keys(state.benchCustomWeights).length) {
      return { label: state.benchCustomLabel || "基准对照", weights: state.benchCustomWeights, rebalance: "none" };
    }
    if (state.benchMode === "asset") {
      const aKey = state.benchAsset || marketCfg().default_benchmark_asset;
      const meta = assetByKey(aKey);
      if (meta) return { label: `单买${meta.short_label}`, weights: { [aKey]: 100 }, rebalance: "none" };
    }
    return null;
  }

  function syncInputsFromState() {
    $("startDateInput").value = state.startDate;
    $("endDateInput").value = state.endDate === "latest" ? BUNDLE.markets[state.market].end_date : state.endDate;
    $("startDateInput").min = BUNDLE.markets[state.market].start_date;
    $("startDateInput").max = BUNDLE.markets[state.market].end_date;
    $("endDateInput").min = BUNDLE.markets[state.market].start_date;
    $("endDateInput").max = BUNDLE.markets[state.market].end_date;

    $("initialCapitalInput").value = state.initialCapital;
    $("dcaMonthlyInput").value = state.dcaMonthly;
    $("dcaFieldWrap").hidden = state.investMode !== "dca";
    $("thresholdWrap").hidden = state.rebalance !== "threshold";
    $("thresholdInput").value = state.thresholdPct;
    $("feeSelect").value = String(state.feeBps);
    $("benchModeSelect").value = state.benchMode;
    $("hideCodesToggle").checked = state.hideCodes;
    $("heroNameInput").value = state.heroLabel;

    document.querySelectorAll("#marketSwitch button").forEach((b) => {
      b.classList.toggle("active", b.dataset.market === state.market);
    });
    document.querySelectorAll("#rangePills button").forEach((b) => {
      b.classList.toggle("active", b.dataset.range === state.rangeKey);
    });
    document.querySelectorAll("#investModeSwitch button").forEach((b) => {
      b.classList.toggle("active", b.dataset.mode === state.investMode);
    });
    document.querySelectorAll("#rebalancePills button").forEach((b) => {
      b.classList.toggle("active", b.dataset.rebal === state.rebalance);
    });
    document.querySelectorAll("#chartViewSwitch button").forEach((b) => {
      b.classList.toggle("active", b.dataset.view === state.viewMode);
    });

    const bmLabel = state.benchMode === "custom" ? state.benchCustomLabel : state.benchMode === "asset" ? `单买${(assetByKey(state.benchAsset || marketCfg().default_benchmark_asset) || {}).short_label || ""}` : "";
    $("benchModeCustomOpt").textContent = state.benchCustomLabel || "预设基准组合";
    $("benchModeCustomOpt").hidden = !Object.keys(state.benchCustomWeights).length;
    $("benchAssetWrap").hidden = state.benchMode !== "asset";
    const baSel = $("benchAssetSelect");
    baSel.innerHTML = marketCfg()
      .assets.map((a) => `<option value="${a.key}" ${a.key === (state.benchAsset || marketCfg().default_benchmark_asset) ? "selected" : ""}>${escapeHtml(a.label)}${state.hideCodes ? "" : ` (${escapeHtml(a.code)})`}</option>`)
      .join("");
    void bmLabel;
  }

  function renderPresets() {
    const wrap = $("presetPills");
    const list = BUNDLE.catalog.presets[state.market] || [];
    wrap.innerHTML = list
      .map(
        (p) =>
          `<button class="pill-btn ${p.id === state.presetId ? "active" : ""}" data-preset="${p.id}" title="${escapeHtml(p.description)}">${escapeHtml(p.label)}</button>`
      )
      .join("");
    wrap.querySelectorAll("button").forEach((btn) => {
      btn.onclick = () => {
        loadPreset(btn.dataset.preset, true);
        renderControlsAndRun();
      };
    });
  }

  function renderWeightEditor() {
    const mkt = marketCfg();
    const listEl = $("weightList");
    const keys = Object.keys(state.weights);
    const total = keys.reduce((s, k) => s + Number(state.weights[k] || 0), 0);

    const statusEl = $("weightTotalStatus");
    if (Math.abs(total - 100) <= 0.15) {
      statusEl.textContent = `合计 ${total.toFixed(1)}% ✓`;
      statusEl.className = "weight-status ok num";
    } else {
      statusEl.textContent = `合计 ${total.toFixed(1)}%（计算时自动归一化）`;
      statusEl.className = "weight-status warn num";
    }

    const barEl = $("weightBarTrack");
    const denom = total > 0 ? total : 1;
    barEl.innerHTML = keys
      .map((k) => {
        const a = assetByKey(k);
        const w = (Math.max(0, state.weights[k]) / denom) * 100;
        return `<div class="weight-bar-seg" style="width:${w}%;background:${a.color}" title="${escapeHtml(a.short_label)} ${Number(state.weights[k]).toFixed(1)}%"></div>`;
      })
      .join("");

    listEl.innerHTML = keys
      .map((k) => {
        const a = assetByKey(k);
        const val = Number(state.weights[k] || 0);
        const codeHtml = state.hideCodes ? "" : `<span class="code-tag">${escapeHtml(a.code)}</span>`;
        return `<div class="weight-row" data-key="${k}">
          <div class="weight-row-top">
            <span class="weight-name"><i class="swatch" style="background:${a.color}"></i>${escapeHtml(a.label)}${codeHtml}</span>
            <span class="weight-num-wrap">
              <input type="number" class="num" min="0" max="100" step="1" value="${val}" data-winput="${k}" aria-label="${escapeHtml(a.label)} 占比" />
              <span>%</span>
              <button class="remove-btn" data-remove="${k}" title="移除该资产" ${keys.length <= 1 ? "disabled" : ""}>×</button>
            </span>
          </div>
          <input type="range" class="weight-slider" min="0" max="100" step="1" value="${Math.min(100, val)}" data-wslider="${k}" aria-label="${escapeHtml(a.label)} 滑块" />
        </div>`;
      })
      .join("");

    listEl.querySelectorAll("[data-wslider]").forEach((sl) => {
      sl.oninput = () => {
        const k = sl.dataset.wslider;
        const v = Number(sl.value);
        state.weights[k] = v;
        state.presetId = "";
        const numIn = listEl.querySelector(`[data-winput="${k}"]`);
        if (numIn) numIn.value = v;
        updateWeightBarOnly();
        runAndRenderResults();
      };
    });

    listEl.querySelectorAll("[data-winput]").forEach((inp) => {
      inp.onchange = () => {
        const k = inp.dataset.winput;
        const v = Math.max(0, Math.min(100, Number(inp.value) || 0));
        state.weights[k] = v;
        state.presetId = "";
        inp.value = v;
        const sl = listEl.querySelector(`[data-wslider="${k}"]`);
        if (sl) sl.value = v;
        updateWeightBarOnly();
        runAndRenderResults();
      };
    });

    listEl.querySelectorAll("[data-remove]").forEach((btn) => {
      btn.onclick = () => {
        const k = btn.dataset.remove;
        if (Object.keys(state.weights).length <= 1) return;
        delete state.weights[k];
        state.presetId = "";
        renderControlsAndRun();
      };
    });

    // Grouped add-asset chips
    const groups = {};
    for (const a of mkt.assets) {
      if (state.weights[a.key] !== undefined) continue;
      if (!groups[a.group]) groups[a.group] = [];
      groups[a.group].push(a);
    }
    const groupWrap = $("addAssetGroups");
    const gNames = Object.keys(groups);
    if (!gNames.length) {
      groupWrap.innerHTML = `<p class="section-note">当前市场全部资产均已加入组合。</p>`;
    } else {
      groupWrap.innerHTML = gNames
        .map(
          (g) => `<div>
            <div class="asset-group-label">${escapeHtml(g)}</div>
            <div class="pill-row">
              ${groups[g]
                .map((a) => {
                  const md = BUNDLE.markets[state.market];
                  const incDt = md.inception_dates && md.inception_dates[a.key];
                  const incTag =
                    incDt && incDt > md.start_date
                      ? `<span class="inc-tag num">${incDt.slice(2, 7).replace("-", ".")}起</span>`
                      : "";
                  return `<button class="pill-btn" data-add="${a.key}"><i class="swatch" style="background:${a.color};display:inline-block;margin-right:5px;vertical-align:middle;"></i>${escapeHtml(a.short_label)}${state.hideCodes ? "" : ` (${escapeHtml(a.code)})`}${incTag}</button>`;
                })
                .join("")}
            </div>
          </div>`
        )
        .join("");
      groupWrap.querySelectorAll("[data-add]").forEach((btn) => {
        btn.onclick = () => {
          const k = btn.dataset.add;
          state.weights[k] = 10;
          state.presetId = "";
          state.visibleSeries.add(k);
          renderControlsAndRun();
          showToast(`已添加 ${assetByKey(k).label}`);
        };
      });
    }
  }

  function updateWeightBarOnly() {
    const keys = Object.keys(state.weights);
    const total = keys.reduce((s, k) => s + Number(state.weights[k] || 0), 0);
    const statusEl = $("weightTotalStatus");
    if (Math.abs(total - 100) <= 0.15) {
      statusEl.textContent = `合计 ${total.toFixed(1)}% ✓`;
      statusEl.className = "weight-status ok num";
    } else {
      statusEl.textContent = `合计 ${total.toFixed(1)}%（计算时自动归一化）`;
      statusEl.className = "weight-status warn num";
    }
    const denom = total > 0 ? total : 1;
    $("weightBarTrack").innerHTML = keys
      .map((k) => {
        const a = assetByKey(k);
        const w = (Math.max(0, state.weights[k]) / denom) * 100;
        return `<div class="weight-bar-seg" style="width:${w}%;background:${a.color}"></div>`;
      })
      .join("");
    renderPresets();
  }

  function encodeShareHash() {
    const payload = {
      m: state.market,
      w: state.weights,
      s: state.startDate,
      e: state.endDate,
      im: state.investMode,
      ic: state.initialCapital,
      dm: state.dcaMonthly,
      r: state.rebalance,
      th: state.thresholdPct,
      f: state.feeBps,
      l: state.heroLabel,
      h: state.hideCodes ? 1 : 0,
    };
    const json = JSON.stringify(payload);
    const b64 = btoa(unescape(encodeURIComponent(json))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    return `#state=${b64}`;
  }

  function tryLoadFromHash() {
    const h = window.location.hash || "";
    if (!h.startsWith("#state=")) return false;
    try {
      const b64 = h.slice(7).replace(/-/g, "+").replace(/_/g, "/");
      const json = decodeURIComponent(escape(atob(b64)));
      const p = JSON.parse(json);
      if (!p || !BUNDLE.catalog.markets[p.m] || !p.w || !Object.keys(p.w).length) return false;
      state.market = p.m;
      const validKeys = new Set(BUNDLE.catalog.markets[p.m].assets.map((a) => a.key));
      const cleanW = {};
      for (const [k, v] of Object.entries(p.w)) {
        if (validKeys.has(k) && Number(v) >= 0) cleanW[k] = Number(v);
      }
      if (!Object.keys(cleanW).length) return false;
      state.weights = cleanW;
      state.presetId = "";
      state.heroLabel = String(p.l || "分享组合").slice(0, 24);
      state.startDate = String(p.s || getRangeStartFor("y2026"));
      state.endDate = String(p.e || BUNDLE.markets[state.market].end_date);
      state.rangeKey = "custom";
      state.investMode = p.im === "dca" ? "dca" : "lump";
      state.initialCapital = Number(p.ic || 100000);
      state.dcaMonthly = Number(p.dm || 3000);
      state.rebalance = p.r || "quarterly";
      state.thresholdPct = Number(p.th || 5);
      state.feeBps = Number(p.f || 0);
      state.hideCodes = p.h !== 0;
      state.benchMode = "asset";
      state.benchAsset = BUNDLE.catalog.markets[p.m].default_benchmark_asset;
      resetVisibleSeries();
      return true;
    } catch (_e) {
      return false;
    }
  }

  function runAndRenderResults() {
    const activeWeights = {};
    for (const [k, v] of Object.entries(state.weights)) {
      if (Number(v) > 0) activeWeights[k] = Number(v);
    }
    if (!Object.keys(activeWeights).length) {
      showToast("请至少给 1 类资产分配大于 0% 的权重");
      return;
    }

    const params = {
      market: state.market,
      heroLabel: state.heroLabel || "我的组合",
      weights: activeWeights,
      startDate: state.startDate,
      endDate: state.endDate,
      rebalance: state.rebalance,
      thresholdPct: state.thresholdPct,
      feeBps: state.feeBps,
      initialCapital: state.investMode === "dca" ? state.initialCapital : state.initialCapital,
      dcaMonthly: state.investMode === "dca" ? state.dcaMonthly : 0,
      benchmark: buildBenchmarkParam(),
    };

    try {
      LAST_RESULT = Engine.runBacktest(BUNDLE, params);
    } catch (err) {
      showToast(`回测参数错误：${err.message}`);
      return;
    }

    renderHeroSummary(LAST_RESULT);
    renderKpis(LAST_RESULT);
    renderChartAndLegend(LAST_RESULT);
    renderInsights(LAST_RESULT);
    Charts.renderRiskContribution($("riskContribWrap"), LAST_RESULT);
    Charts.renderCorrelationMatrix($("corrMatrixWrap"), LAST_RESULT);
    Charts.renderVolMddBars($("volBarsWrap"), $("mddBarsWrap"), LAST_RESULT);
    renderLedgerTable(LAST_RESULT);
    renderYearlyTable(LAST_RESULT);

    // Update source stamp respecting compliance toggle
    $("sourceStamp").textContent = state.hideCodes
      ? `数据截至 ${LAST_RESULT.end_date} · ${LAST_RESULT.n_days} 个交易日（代码已隐藏）`
      : `截至 ${LAST_RESULT.end_date} · Yahoo Finance 含息复权 (${LAST_RESULT.currency})`;
  }

  function renderHeroSummary(res) {
    $("heroTitle").innerHTML = `${escapeHtml(res.hero_label)}：<span class="hl-mark">波动降噪实测</span>`;
    $("heroMeta").textContent = `区间 ${res.start_date} 至 ${res.end_date}（${res.n_days} 个交易日） · 计价货币 ${res.currency} · 触发再平衡 ${res.rebalance_events.length} 次`;
    const noticeEl = $("clampNotice");
    if (noticeEl) {
      if (res.start_clamped) {
        const names = (res.clamped_by || [])
          .map((k) => (res.assetMetaByKey[k] ? res.assetMetaByKey[k].short_label : k))
          .join("、");
        noticeEl.textContent = `提示：所选「${names}」于 ${res.start_date} 上市，本次回测起点已自动从 ${res.requested_start_date} 对齐至 ${res.start_date}。`;
        noticeEl.hidden = false;
      } else {
        noticeEl.hidden = true;
      }
    }
  }

  function renderKpis(res) {
    const hm = res.metrics.hero;
    const isDca = res.params.dcaMonthly > 0 && hm.xirr_pct !== null;
    const sym = res.currency_symbol;
    const recTxt = hm.mdd_recovery_days !== null ? `${hm.mdd_recovery_days} 个交易日修复` : "暂未完全修复";

    const tiles = [
      {
        hero: true,
        label: isDca ? "定投年化 (XIRR)" : "累计总收益",
        val: isDca ? fmtPct(hm.xirr_pct, 2) : fmtPct(hm.return_pct, 2),
        cls: (isDca ? hm.xirr_pct : hm.return_pct) >= 0 ? "pos" : "neg",
        sub: isDca
          ? `投入 ${fmtMoney(hm.total_invested, sym)} → 期末 ${fmtMoney(hm.end_wealth, sym)}`
          : `年化 CAGR ${fmtPct(hm.cagr_pct, 2)} ｜ 月胜率 ${hm.win_month_pct.toFixed(1)}%`,
      },
      {
        hero: false,
        label: "最大回撤",
        val: `${hm.max_drawdown_pct.toFixed(2)}%`,
        cls: hm.max_drawdown_pct <= -15 ? "neg" : "pos",
        sub: `${hm.mdd_peak_date.slice(2)} → ${hm.mdd_trough_date.slice(2)} · ${recTxt}`,
      },
      {
        hero: false,
        label: "年化波动率 / 夏普",
        val: `${hm.annual_vol_pct.toFixed(2)}%`,
        cls: "",
        sub: `夏普比率 ${hm.sharpe.toFixed(2)} ｜ 卡玛 ${hm.calmar.toFixed(2)}`,
      },
      {
        hero: false,
        label: "再平衡对比（vs 不调）",
        val: fmtPct(res.rebalance_bonus_pct, 2),
        cls: res.rebalance_bonus_pct >= 0 ? "pos" : "neg",
        sub: `回撤 ${res.rebalance_mdd_saved_pct >= 0 ? "减少" : "增加"} ${Math.abs(res.rebalance_mdd_saved_pct).toFixed(2)} 个点`,
      },
    ];

    $("kpiGrid").innerHTML = tiles
      .map(
        (t) => `<div class="kpi-tile ${t.hero ? "hero-tile" : ""}">
          <span class="kpi-label">${escapeHtml(t.label)}</span>
          <strong class="kpi-value num ${t.cls}">${t.val}</strong>
          <span class="kpi-sub num">${escapeHtml(t.sub)}</span>
        </div>`
      )
      .join("");
  }

  function renderChartAndLegend(res) {
    Charts.renderMainChart($("mainChartCanvas"), $("chartTooltip"), res, state.viewMode, state.visibleSeries);

    const items = [];
    if (state.viewMode === "wealth") {
      items.push({ key: "hero", label: res.hero_label, color: "#2C5545" });
      items.push({ key: "hero_bh", label: `${res.hero_label}(不调)`, color: "#88948E" });
      if (res.wealth.benchmark) items.push({ key: "benchmark", label: res.benchmark_label, color: "#B04E3E" });
      items.push({ key: "invested", label: "累计投入本金", color: "#A97A32" });
    } else {
      items.push({ key: "hero", label: res.hero_label, color: "#2C5545" });
      items.push({ key: "hero_bh", label: `${res.hero_label}(不调)`, color: "#88948E" });
      if (res.nav100.benchmark) items.push({ key: "benchmark", label: res.benchmark_label, color: "#B04E3E" });
      Object.keys(res.hero_weights_pct).forEach((k) => {
        const a = res.assetMetaByKey[k];
        items.push({ key: k, label: a.short_label, color: a.color });
      });
    }

    const strip = $("legendStrip");
    strip.innerHTML = items
      .map((it) => {
        const on = state.visibleSeries.has(it.key);
        return `<button class="legend-chip ${on ? "" : "off"}" data-series="${it.key}"><i class="swatch" style="background:${it.color}"></i>${escapeHtml(it.label)}</button>`;
      })
      .join("");
    strip.querySelectorAll("button").forEach((btn) => {
      btn.onclick = () => {
        const k = btn.dataset.series;
        if (state.visibleSeries.has(k)) state.visibleSeries.delete(k);
        else state.visibleSeries.add(k);
        renderChartAndLegend(res);
      };
    });
  }

  function renderInsights(res) {
    $("insightsList").innerHTML = (res.insights || [])
      .map(
        (ins) => `<div class="insight-item ${ins.tone}">
          <div class="insight-title">${escapeHtml(ins.title)}</div>
          <div class="insight-detail">${escapeHtml(ins.detail)}</div>
        </div>`
      )
      .join("");
  }

  function renderLedgerTable(res) {
    const order = ["hero", "hero_bh"];
    if (res.metrics.benchmark) order.push("benchmark");
    Object.keys(res.hero_weights_pct).forEach((k) => {
      if (!order.includes(k)) order.push(k);
    });
    const rows = order
      .map((k) => {
        const m = res.metrics[k];
        const a = res.assetMetaByKey[k];
        const name = k === "hero" ? res.hero_label : k === "hero_bh" ? `${res.hero_label}(不调仓)` : k === "benchmark" ? res.benchmark_label : `${a.label}${state.hideCodes ? "" : ` (${a.code})`}`;
        const rowCls = k === "hero" ? "hero-row" : k === "benchmark" ? "bench-row" : "";
        return `<tr class="${rowCls}">
          <td>${escapeHtml(name)}</td>
          <td class="num ${m.return_pct >= 0 ? "val-pos" : "val-neg"}">${fmtPct(m.return_pct)}</td>
          <td class="num">${fmtPct(m.cagr_pct)}</td>
          <td class="num val-neg">${m.max_drawdown_pct.toFixed(2)}%</td>
          <td class="num">${m.annual_vol_pct.toFixed(2)}%</td>
          <td class="num">${m.sharpe.toFixed(2)}</td>
          <td class="num">${m.win_month_pct.toFixed(1)}%</td>
        </tr>`;
      })
      .join("");
    $("ledgerTableBody").innerHTML = rows;
  }

  function renderYearlyTable(res) {
    const years = res.metrics.hero.calendar_years.map((x) => x.year);
    const head = `<tr><th>标的 / 组合</th>${years.map((y) => `<th>${y}年</th>`).join("")}</tr>`;
    const rowKeys = ["hero", "hero_bh"];
    if (res.metrics.benchmark) rowKeys.push("benchmark");
    Object.keys(res.hero_weights_pct).slice(0, 2).forEach((k) => {
      if (!rowKeys.includes(k)) rowKeys.push(k);
    });

    const body = rowKeys
      .map((k) => {
        const a = res.assetMetaByKey[k];
        const name = k === "hero" ? res.hero_label : k === "hero_bh" ? "不调仓对照" : k === "benchmark" ? res.benchmark_label : a.short_label;
        const ym = {};
        res.metrics[k].calendar_years.forEach((it) => (ym[it.year] = it));
        const cells = years
          .map((y) => {
            const it = ym[y];
            if (!it) return `<td class="num">—</td>`;
            return `<td class="num ${it.return_pct >= 0 ? "val-pos" : "val-neg"}">${fmtPct(it.return_pct, 1)} <span style="font-size:11px;color:var(--faint);font-weight:400;">(${it.max_drawdown_pct.toFixed(0)}%)</span></td>`;
          })
          .join("");
        return `<tr class="${k === "hero" ? "hero-row" : ""}"><td>${escapeHtml(name)}</td>${cells}</tr>`;
      })
      .join("");
    $("yearlyTable").innerHTML = `<thead>${head}</thead><tbody>${body}</tbody>`;
  }

  function renderControlsAndRun() {
    syncInputsFromState();
    renderPresets();
    renderWeightEditor();
    runAndRenderResults();
  }

  function downloadBlob(content, filename, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function isIOSDevice() {
    const ua = navigator.userAgent || "";
    return /iPad|iPhone|iPod/i.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  }

  function selectTextareaContents(ta) {
    if (!ta) return;
    try {
      ta.focus({ preventScroll: true });
    } catch (_e) {
      try { ta.focus(); } catch (_e2) {}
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
      } catch (_e) {
        try { ta.select(); } catch (_e2) {}
      } finally {
        ta.contentEditable = prevEditable;
        ta.readOnly = prevReadOnly;
      }
    } else {
      try { ta.select(); } catch (_e) {}
      try { ta.setSelectionRange(0, len); } catch (_e) {}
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
    } catch (_e) {
      ok = false;
    } finally {
      const sel = window.getSelection ? window.getSelection() : null;
      if (sel && sel.removeAllRanges) {
        try { sel.removeAllRanges(); } catch (_e) {}
      }
      document.body.removeChild(ta);
      if (prevActive && prevActive !== document.body && typeof prevActive.focus === "function") {
        try {
          prevActive.focus({ preventScroll: true });
        } catch (_e) {
          try { prevActive.focus(); } catch (_e2) {}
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

  function openCopyFallbackModal(text) {
    const modal = $("copyFallbackModal");
    const ta = $("copyFallbackText");
    if (!modal || !ta) return;
    ta.value = text;
    modal.hidden = false;
    requestAnimationFrame(() => selectTextareaContents(ta));
  }

  function closeCopyFallbackModal() {
    const modal = $("copyFallbackModal");
    if (modal) modal.hidden = true;
  }

  async function copyText(text, okMsg) {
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
        } catch (_e) {
          ok = false;
        }
      }
    } else {
      try {
        await writeClipboardAsync(value);
        ok = true;
      } catch (_e) {
        clipboardApiUnavailable = true;
        ok = execCopyFallback(value);
      }
    }

    if (ok) {
      showToast(okMsg);
      return true;
    }
    showToast("浏览器限制自动复制，请在弹窗中复制", true);
    openCopyFallbackModal(value);
    return false;
  }

  function bindEvents() {
    document.querySelectorAll("#marketSwitch button").forEach((b) => {
      b.onclick = () => {
        if (b.dataset.market === state.market) return;
        state.market = b.dataset.market;
        loadPreset(marketCfg().default_preset, false);
        renderControlsAndRun();
      };
    });

    document.querySelectorAll("#rangePills button").forEach((b) => {
      b.onclick = () => {
        state.rangeKey = b.dataset.range;
        state.startDate = getRangeStartFor(state.rangeKey);
        state.endDate = BUNDLE.markets[state.market].end_date;
        renderControlsAndRun();
      };
    });

    $("startDateInput").onchange = (e) => {
      state.startDate = e.target.value;
      state.rangeKey = "custom";
      renderControlsAndRun();
    };
    $("endDateInput").onchange = (e) => {
      state.endDate = e.target.value;
      state.rangeKey = "custom";
      renderControlsAndRun();
    };

    document.querySelectorAll("#investModeSwitch button").forEach((b) => {
      b.onclick = () => {
        state.investMode = b.dataset.mode;
        renderControlsAndRun();
      };
    });
    $("initialCapitalInput").onchange = (e) => {
      state.initialCapital = Math.max(0, Number(e.target.value) || 0);
      runAndRenderResults();
    };
    $("dcaMonthlyInput").onchange = (e) => {
      state.dcaMonthly = Math.max(0, Number(e.target.value) || 0);
      runAndRenderResults();
    };

    document.querySelectorAll("#rebalancePills button").forEach((b) => {
      b.onclick = () => {
        state.rebalance = b.dataset.rebal;
        renderControlsAndRun();
      };
    });
    $("thresholdInput").onchange = (e) => {
      state.thresholdPct = Math.max(1, Math.min(30, Number(e.target.value) || 5));
      runAndRenderResults();
    };
    $("feeSelect").onchange = (e) => {
      state.feeBps = Number(e.target.value) || 0;
      runAndRenderResults();
    };

    $("benchModeSelect").onchange = (e) => {
      state.benchMode = e.target.value;
      renderControlsAndRun();
    };
    $("benchAssetSelect").onchange = (e) => {
      state.benchAsset = e.target.value;
      runAndRenderResults();
    };

    $("heroNameInput").onchange = (e) => {
      state.heroLabel = e.target.value.trim() || "我的组合";
      runAndRenderResults();
    };

    $("normalizeWeightsBtn").onclick = () => {
      const keys = Object.keys(state.weights);
      const sum = keys.reduce((s, k) => s + Number(state.weights[k] || 0), 0);
      if (sum <= 0) return;
      let acc = 0;
      keys.forEach((k, idx) => {
        if (idx === keys.length - 1) {
          state.weights[k] = Math.max(0, Math.round((100 - acc) * 10) / 10);
        } else {
          const nw = Math.round((state.weights[k] / sum) * 1000) / 10;
          state.weights[k] = nw;
          acc += nw;
        }
      });
      renderControlsAndRun();
      showToast("已归一化至 100%");
    };

    $("equalWeightsBtn").onclick = () => {
      const keys = Object.keys(state.weights);
      if (!keys.length) return;
      const base = Math.floor(1000 / keys.length) / 10;
      let acc = 0;
      keys.forEach((k, idx) => {
        if (idx === keys.length - 1) state.weights[k] = Math.round((100 - acc) * 10) / 10;
        else {
          state.weights[k] = base;
          acc += base;
        }
      });
      state.presetId = "";
      renderControlsAndRun();
      showToast("已设为等权配比");
    };

    document.querySelectorAll("#chartViewSwitch button").forEach((b) => {
      b.onclick = () => {
        state.viewMode = b.dataset.view;
        syncInputsFromState();
        if (LAST_RESULT) renderChartAndLegend(LAST_RESULT);
      };
    });

    $("hideCodesToggle").onchange = (e) => {
      state.hideCodes = e.target.checked;
      renderControlsAndRun();
      showToast(state.hideCodes ? "已开启小红书合规隐藏代码" : "已显示底层标的代码与来源");
    };

    $("shareLinkBtn").onclick = () => {
      const hash = encodeShareHash();
      try {
        history.replaceState(null, "", hash);
      } catch (_e) {
        window.location.hash = hash;
      }
      copyText(window.location.href, "已复制分享链接 ✓");
    };

    $("exportPngBtn").onclick = () => {
      if (!LAST_RESULT) return;
      const dataUrl = Charts.exportStyleCCardPng(LAST_RESULT, state.hideCodes);
      const a = document.createElement("a");
      a.href = dataUrl;
      a.download = `80bus-backtest-${LAST_RESULT.market}-${LAST_RESULT.end_date}.png`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      showToast("已导出 Style C 手账图 PNG ✓");
    };

    $("exportJsonBtn").onclick = () => {
      if (!LAST_RESULT) return;
      const txt = Engine.exportCliConfigJson(LAST_RESULT, state.hideCodes);
      downloadBlob(txt, `backtest-config-${LAST_RESULT.market}-${LAST_RESULT.end_date}.json`, "application/json");
      showToast("已导出 CLI 配置 JSON ✓");
    };

    $("copyMdBtn").onclick = () => {
      if (!LAST_RESULT) return;
      copyText(Engine.exportMarkdownReport(LAST_RESULT, state.hideCodes), "已复制 Markdown 核验表 ✓");
    };

    $("exportCsvBtn").onclick = () => {
      if (!LAST_RESULT) return;
      downloadBlob(Engine.exportCsv(LAST_RESULT), `backtest-daily-${LAST_RESULT.market}-${LAST_RESULT.end_date}.csv`, "text/csv;charset=utf-8");
      showToast("已下载对齐日线 CSV ✓");
    };

    const copyModal = $("copyFallbackModal");
    const copyTa = $("copyFallbackText");
    if (copyModal && copyTa) {
      const closeBtn = $("copyModalCloseBtn");
      const doneBtn = $("copyModalDoneBtn");
      const selectBtn = $("copyModalSelectBtn");
      const retryBtn = $("copyModalRetryBtn");
      if (closeBtn) closeBtn.onclick = closeCopyFallbackModal;
      if (doneBtn) doneBtn.onclick = closeCopyFallbackModal;
      copyModal.addEventListener("click", (e) => {
        if (e.target === copyModal) closeCopyFallbackModal();
      });
      if (selectBtn) {
        selectBtn.onclick = () => {
          selectTextareaContents(copyTa);
          showToast("已全选，请长按或按 Ctrl+C / ⌘+C 复制");
        };
      }
      if (retryBtn) {
        retryBtn.onclick = () => {
          const ok = execCopyFallback(copyTa.value);
          if (ok) {
            closeCopyFallbackModal();
            showToast("已复制到剪贴板 ✓");
          } else {
            selectTextareaContents(copyTa);
            showToast("仍受浏览器限制，请手动长按或按 Ctrl+C / ⌘+C 复制", true);
          }
        };
      }
      window.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && !copyModal.hidden) {
          closeCopyFallbackModal();
        }
      });
    }

    window.addEventListener("resize", () => {
      if (LAST_RESULT) Charts.renderMainChart($("mainChartCanvas"), $("chartTooltip"), LAST_RESULT, state.viewMode, state.visibleSeries);
    });
  }

  async function init() {
    if (!BUNDLE) {
      try {
        const resp = await fetch("tools/backtest/data/market_bundle.json");
        BUNDLE = await resp.json();
      } catch (_err) {
        $("heroTitle").textContent = "未能加载历史数据包";
        $("heroMeta").textContent = "请先运行 python3 scripts/backtest_tool.py sync-data 生成 tools/backtest/data/market_bundle.js。";
        return;
      }
    }
    if (!tryLoadFromHash()) {
      loadPreset(marketCfg().default_preset, false);
    }
    bindEvents();
    renderControlsAndRun();
  }

  // Expose minimal read hook for tests
  window.BacktestApp = {
    getState: () => ({ ...state, weights: { ...state.weights } }),
    getLastResult: () => LAST_RESULT,
  };

  init();
})();
