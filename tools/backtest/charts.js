/* Interactive HiDPI Canvas charts + Style C 1080x1440 PNG card exporter. */
(function (root) {
  "use strict";

  const PALETTE = {
    paper: "#F4EFE4",
    grid: "#E3DBCA",
    card: "#FCF9F2",
    cardAlt: "#F5F0E4",
    border: "#CEC4B2",
    ink: "#262B28",
    muted: "#59554C",
    faint: "#8C8578",
    pine: "#2C5545",
    pineSoft: "#E7F0EB",
    amber: "#A97A32",
    amberSoft: "#FBF1D8",
    red: "#B04E3E",
    redSoft: "#F9E9E5",
    bh: "#88948E",
  };

  function hexToRgb(hex) {
    const s = String(hex || "#4A657A").replace("#", "");
    return [parseInt(s.slice(0, 2), 16) || 74, parseInt(s.slice(2, 4), 16) || 101, parseInt(s.slice(4, 6), 16) || 122];
  }

  function blendColor(hex, bgHex, alpha) {
    const a = hexToRgb(hex);
    const b = hexToRgb(bgHex);
    const r = Math.round(a[0] * alpha + b[0] * (1 - alpha));
    const g = Math.round(a[1] * alpha + b[1] * (1 - alpha));
    const bl = Math.round(a[2] * alpha + b[2] * (1 - alpha));
    return `rgb(${r}, ${g}, ${bl})`;
  }

  function fmtSignedPct(v, d = 1) {
    const n = Number(v || 0);
    const p = Math.pow(10, d);
    const r = Math.sign(n) * (Math.floor(Math.abs(n) * p + 0.5 + 1e-9) / p);
    return `${r >= 0 ? "+" : ""}${r.toFixed(d)}%`;
  }

  function niceTicks(ymin, ymax, count = 5, anchorVal = null) {
    const span = Math.max(ymax - ymin, 1);
    const rawStep = span / Math.max(count - 1, 1);
    const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
    const norm = rawStep / mag;
    let step = 10 * mag;
    if (norm <= 1.2) step = 1 * mag;
    else if (norm <= 2.4) step = 2 * mag;
    else if (norm <= 3.6) step = 2.5 * mag;
    else if (norm <= 7) step = 5 * mag;
    const start = Math.ceil(ymin / step) * step;
    const ticks = [];
    for (let t = start; t <= ymax + 1e-9; t += step) {
      ticks.push(Math.round(t * 100) / 100);
    }
    if (anchorVal !== null && ymin <= anchorVal && ymax >= anchorVal) {
      if (!ticks.some((x) => Math.abs(x - anchorVal) < step * 0.25)) {
        ticks.push(anchorVal);
        ticks.sort((a, b) => a - b);
      }
    }
    return ticks;
  }

  function escapeHtml(s) {
    return String(s || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function roundRectPath(ctx, x, y, w, h, r) {
    const rr = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.arcTo(x + w, y, x + w, y + h, rr);
    ctx.arcTo(x + w, y + h, x, y + h, rr);
    ctx.arcTo(x, y + h, x, y, rr);
    ctx.arcTo(x, y, x + w, y, rr);
    ctx.closePath();
  }

  let _hoverState = { idx: null };

  function renderMainChart(canvas, tooltipEl, result, viewMode, visibleSeriesSet) {
    if (!canvas || !result) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 20 || rect.height < 20) return;

    const dpr = Math.max(window.devicePixelRatio || 1, 2);
    canvas.width = Math.round(rect.width * dpr);
    canvas.height = Math.round(rect.height * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const W = rect.width;
    const H = rect.height;
    const padL = viewMode === "wealth" ? 72 : 54;
    const padR = 20;
    const padT = 18;
    const padB = 34;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const dates = result.dates;
    const n = dates.length;
    const sym = result.currency_symbol;

    const seriesList = [];
    const pushIf = (key, label, vals, color, width, dashed, alpha, isHero) => {
      if (!vals || !visibleSeriesSet.has(key)) return;
      seriesList.push({ key, label, vals, color, width, dashed, alpha, isHero });
    };

    if (viewMode === "wealth") {
      pushIf("invested", "累计投入本金", result.invested, PALETTE.amber, 2, true, 0.85, false);
      pushIf("hero_bh", `${result.hero_label}(不调)`, result.wealth.hero_bh, PALETTE.bh, 2.2, true, 0.9, false);
      if (result.wealth.benchmark) pushIf("benchmark", result.benchmark_label, result.wealth.benchmark, PALETTE.red, 2.4, true, 0.9, false);
      pushIf("hero", result.hero_label, result.wealth.hero, PALETTE.pine, 3.2, false, 1, true);
    } else if (viewMode === "drawdown") {
      Object.keys(result.hero_weights_pct).forEach((k) => {
        const meta = result.assetMetaByKey[k];
        pushIf(k, meta.short_label, result.drawdown[k], meta.color, 1.5, false, 0.45, false);
      });
      pushIf("hero_bh", `${result.hero_label}(不调)`, result.drawdown.hero_bh, PALETTE.bh, 2.0, true, 0.85, false);
      if (result.drawdown.benchmark) pushIf("benchmark", result.benchmark_label, result.drawdown.benchmark, PALETTE.red, 2.4, true, 0.9, false);
      pushIf("hero", result.hero_label, result.drawdown.hero, PALETTE.pine, 3.2, false, 1, true);
    } else {
      Object.keys(result.hero_weights_pct).forEach((k) => {
        const meta = result.assetMetaByKey[k];
        pushIf(k, meta.short_label, result.nav100[k], meta.color, 1.6, false, 0.45, false);
      });
      pushIf("hero_bh", `${result.hero_label}(不调)`, result.nav100.hero_bh, PALETTE.bh, 2.2, true, 0.9, false);
      if (result.nav100.benchmark) pushIf("benchmark", result.benchmark_label, result.nav100.benchmark, PALETTE.red, 2.5, true, 0.9, false);
      pushIf("hero", result.hero_label, result.nav100.hero, PALETTE.pine, 3.4, false, 1, true);
    }

    if (!seriesList.length) {
      seriesList.push({
        key: "hero",
        label: result.hero_label,
        vals: viewMode === "wealth" ? result.wealth.hero : viewMode === "drawdown" ? result.drawdown.hero : result.nav100.hero,
        color: PALETTE.pine,
        width: 3.2,
        dashed: false,
        alpha: 1,
        isHero: true,
      });
    }

    let ymin = Infinity;
    let ymax = -Infinity;
    for (const s of seriesList) {
      for (const v of s.vals) {
        if (v < ymin) ymin = v;
        if (v > ymax) ymax = v;
      }
    }
    if (viewMode === "drawdown") {
      ymax = 0.5;
      ymin = Math.min(ymin * 1.12, -5);
    } else {
      const pad = Math.max((ymax - ymin) * 0.1, viewMode === "wealth" ? 2000 : 2.5);
      ymin -= pad;
      ymax += pad;
    }

    const tx = (i) => padL + (plotW * i) / Math.max(n - 1, 1);
    const ty = (v) => padT + plotH - ((v - ymin) / (ymax - ymin)) * plotH;

    // Background & grid
    ctx.clearRect(0, 0, W, H);
    ctx.font = '12px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.textBaseline = "middle";

    const anchorVal = viewMode === "nav" ? 100 : viewMode === "drawdown" ? 0 : null;
    const ticks = niceTicks(ymin, ymax, 5, anchorVal);
    for (const tk of ticks) {
      const yy = ty(tk);
      const isAnchor = anchorVal !== null && Math.abs(tk - anchorVal) < 0.01;
      ctx.save();
      ctx.beginPath();
      if (isAnchor) {
        ctx.setLineDash([6, 5]);
        ctx.strokeStyle = "rgba(89, 85, 76, 0.55)";
        ctx.lineWidth = 1.4;
      } else {
        ctx.strokeStyle = "rgba(213, 203, 183, 0.65)";
        ctx.lineWidth = 1;
      }
      ctx.moveTo(padL, yy);
      ctx.lineTo(W - padR, yy);
      ctx.stroke();
      ctx.restore();

      ctx.fillStyle = isAnchor ? PALETTE.ink : PALETTE.faint;
      ctx.textAlign = "right";
      let lbl = "";
      if (viewMode === "wealth") {
        lbl = tk >= 10000 ? `${sym}${(tk / 10000).toFixed(tk % 10000 === 0 ? 0 : 1)}万` : `${sym}${Math.round(tk)}`;
      } else if (viewMode === "drawdown") {
        lbl = `${tk.toFixed(0)}%`;
      } else {
        lbl = `${tk.toFixed(0)}`;
      }
      ctx.fillText(lbl, padL - 8, yy);
    }

    // X ticks
    const multiYear = dates[0].slice(0, 4) !== dates[n - 1].slice(0, 4);
    const xTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(f * (n - 1)));
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillStyle = PALETTE.muted;
    for (const xi of xTicks) {
      const xx = tx(xi);
      ctx.fillText(multiYear ? dates[xi].slice(2, 7).replace("-", ".") : dates[xi].slice(5), xx, padT + plotH + 10);
    }

    // Shaded Hero MDD zone in nav mode
    const heroSeries = seriesList.find((s) => s.key === "hero");
    if (viewMode === "nav" && heroSeries && result.metrics.hero.max_drawdown_pct < -1) {
      const hm = result.metrics.hero;
      const pIdx = Math.max(0, dates.findIndex((d) => d >= hm.mdd_peak_date));
      const tIdx = Math.max(pIdx, dates.findIndex((d) => d >= hm.mdd_trough_date));
      if (tIdx > pIdx) {
        const py = ty(heroSeries.vals[pIdx]);
        ctx.save();
        ctx.beginPath();
        ctx.moveTo(tx(pIdx), py);
        for (let i = pIdx; i <= tIdx; i++) ctx.lineTo(tx(i), ty(heroSeries.vals[i]));
        ctx.lineTo(tx(tIdx), py);
        ctx.closePath();
        ctx.fillStyle = "rgba(44, 85, 69, 0.09)";
        ctx.fill();
        ctx.restore();
      }
    }

    // Draw curves
    for (const s of seriesList) {
      ctx.save();
      ctx.globalAlpha = s.alpha;
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.width;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      if (s.dashed) ctx.setLineDash([7, 5]);
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        const x = tx(i);
        const y = ty(s.vals[i]);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.stroke();
      ctx.restore();
    }

    // Golden rebalance dots on hero line
    const evByIdx = new Map();
    for (const ev of result.rebalance_events || []) evByIdx.set(ev.index, ev);
    if (heroSeries && viewMode !== "drawdown") {
      for (const ev of result.rebalance_events || []) {
        const x = tx(ev.index);
        const y = ty(heroSeries.vals[ev.index]);
        ctx.beginPath();
        ctx.arc(x, y, 4.5, 0, Math.PI * 2);
        ctx.fillStyle = PALETTE.amberSoft;
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = PALETTE.amber;
        ctx.stroke();
      }
    }

    // Axes
    ctx.strokeStyle = "rgba(140, 133, 120, 0.7)";
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(padL, padT);
    ctx.lineTo(padL, padT + plotH);
    ctx.lineTo(W - padR, padT + plotH);
    ctx.stroke();

    // Hover crosshair + tooltip
    const renderHover = (idx) => {
      if (idx === null || idx < 0 || idx >= n) {
        if (tooltipEl) tooltipEl.hidden = true;
        return;
      }
      const hx = tx(idx);
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = "rgba(38, 43, 40, 0.35)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(hx, padT);
      ctx.lineTo(hx, padT + plotH);
      ctx.stroke();
      ctx.restore();

      for (const s of seriesList) {
        const hy = ty(s.vals[idx]);
        ctx.beginPath();
        ctx.arc(hx, hy, s.isHero ? 5.2 : 3.4, 0, Math.PI * 2);
        ctx.fillStyle = s.color;
        ctx.fill();
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = PALETTE.card;
        ctx.stroke();
      }

      if (tooltipEl) {
        const ev = evByIdx.get(idx);
        const badge = ev ? `<span class="tt-badge">再平衡 · ${escapeHtml(ev.label)}</span>` : "";
        const rows = seriesList
          .slice()
          .reverse()
          .map((s) => {
            const v = s.vals[idx];
            let fmt = "";
            if (viewMode === "wealth") fmt = `${sym}${Math.round(v).toLocaleString()}`;
            else if (viewMode === "drawdown") fmt = `${v.toFixed(2)}%`;
            else fmt = `${v.toFixed(1)} (${fmtSignedPct(v - 100, 1)})`;
            return `<div class="tt-row"><span class="tt-name"><i class="swatch" style="background:${s.color}"></i>${escapeHtml(s.label)}</span><span class="tt-val num">${fmt}</span></div>`;
          })
          .join("");
        tooltipEl.innerHTML = `<div class="tt-date"><span class="num">${dates[idx]}</span>${badge}</div>${rows}`;
        tooltipEl.hidden = false;
        const leftPos = hx + 16 + 190 > W ? Math.max(8, hx - 204) : hx + 16;
        tooltipEl.style.left = `${leftPos}px`;
        tooltipEl.style.top = `14px`;
      }
    };

    if (_hoverState.idx !== null && _hoverState.idx < n) renderHover(_hoverState.idx);

    const pickIdx = (clientX) => {
      const r = canvas.getBoundingClientRect();
      const relX = clientX - r.left - padL;
      const frac = Math.max(0, Math.min(1, relX / plotW));
      return Math.round(frac * (n - 1));
    };

    canvas.onmousemove = (e) => {
      const idx = pickIdx(e.clientX);
      if (idx === _hoverState.idx) return;
      _hoverState.idx = idx;
      renderMainChart(canvas, tooltipEl, result, viewMode, visibleSeriesSet);
    };
    canvas.onmouseleave = () => {
      _hoverState.idx = null;
      if (tooltipEl) tooltipEl.hidden = true;
      renderMainChart(canvas, tooltipEl, result, viewMode, visibleSeriesSet);
    };
    canvas.ontouchmove = (e) => {
      if (!e.touches.length) return;
      const idx = pickIdx(e.touches[0].clientX);
      _hoverState.idx = idx;
      renderMainChart(canvas, tooltipEl, result, viewMode, visibleSeriesSet);
    };
    canvas.ontouchend = () => {
      _hoverState.idx = null;
      if (tooltipEl) tooltipEl.hidden = true;
      renderMainChart(canvas, tooltipEl, result, viewMode, visibleSeriesSet);
    };
  }

  function renderRiskContribution(container, result) {
    if (!container) return;
    const meta = result.assetMetaByKey;
    const buildBlock = (title, weightsPct, rcPct) => {
      const keys = Object.keys(weightsPct).sort((a, b) => (rcPct[b] || 0) - (rcPct[a] || 0));
      const wSum = keys.reduce((s, k) => s + Math.max(0, weightsPct[k]), 0) || 1;
      const rSum = keys.reduce((s, k) => s + Math.max(0, rcPct[k] || 0), 0) || 1;
      const wSegs = keys
        .map((k) => {
          const pct = weightsPct[k];
          const w = (Math.max(0, pct) / wSum) * 100;
          return `<div class="rc-seg" style="width:${w}%;background:${meta[k].color}" title="${escapeHtml(meta[k].short_label)} 资金 ${pct.toFixed(1)}%">${w >= 13 ? `${Math.round(pct)}%` : ""}</div>`;
        })
        .join("");
      const rSegs = keys
        .map((k) => {
          const pct = Math.max(0, rcPct[k] || 0);
          const w = (pct / rSum) * 100;
          return `<div class="rc-seg" style="width:${w}%;background:${meta[k].color}" title="${escapeHtml(meta[k].short_label)} 波动贡献 ${(rcPct[k] || 0).toFixed(1)}%">${w >= 13 ? `${Math.round(rcPct[k] || 0)}%` : ""}</div>`;
        })
        .join("");
      const legend = keys
        .map((k) => `<span><i class="swatch" style="background:${meta[k].color}"></i>${escapeHtml(meta[k].short_label)} ${Math.round(weightsPct[k])}% → <strong class="num">${(rcPct[k] || 0).toFixed(1)}%</strong></span>`)
        .join("");
      return `
        <div class="rc-block">
          <div class="rc-label-row"><span>${escapeHtml(title)} · 资金占比</span><span class="num">100%</span></div>
          <div class="rc-track">${wSegs}</div>
          <div class="rc-label-row" style="margin-top:8px;"><span>${escapeHtml(title)} · 实际波动风险占比</span><span class="num">欧拉方差分解</span></div>
          <div class="rc-track">${rSegs}</div>
          <div class="rc-legend">${legend}</div>
        </div>
      `;
    };

    let html = buildBlock(result.hero_label, result.hero_weights_pct, result.risk_contribution_pct.hero);
    if (result.benchmark_weights_pct && result.risk_contribution_pct.benchmark) {
      html += `<div style="border-top:1px dashed var(--border);margin:14px 0;"></div>`;
      html += buildBlock(`对照：${result.benchmark_label}`, result.benchmark_weights_pct, result.risk_contribution_pct.benchmark);
    }
    container.innerHTML = html;
  }

  function renderCorrelationMatrix(container, result) {
    if (!container) return;
    const keys = result.corr_keys || [];
    const corr = result.correlations || {};
    const meta = result.assetMetaByKey;
    if (keys.length < 2) {
      container.innerHTML = `<p class="section-note">至少添加 2 类资产以查看相关性矩阵。</p>`;
      return;
    }
    const head = `<tr><th></th>${keys.map((k) => `<th>${escapeHtml(meta[k].short_label)}</th>`).join("")}</tr>`;
    const body = keys
      .map((rk, ri) => {
        const cells = keys
          .map((ck, ci) => {
            const val = corr[rk][ck];
            let bg = "#EAE4D6";
            let fg = PALETTE.faint;
            if (ri !== ci) {
              if (val >= 0) {
                const t = Math.min(1, val);
                bg = blendColor(PALETTE.red, PALETTE.card, 0.08 + 0.56 * t);
                fg = t >= 0.62 ? "#FFFFFF" : PALETTE.ink;
              } else {
                const t = Math.min(1, Math.abs(val));
                bg = blendColor(PALETTE.pine, PALETTE.card, 0.12 + 0.54 * t);
                fg = t >= 0.55 ? "#FFFFFF" : PALETTE.ink;
              }
            }
            const txt = ri === ci ? "1.00" : `${val >= 0 ? "+" : ""}${val.toFixed(2)}`;
            return `<td class="num" style="background:${bg};color:${fg}" title="${escapeHtml(meta[rk].label)} vs ${escapeHtml(meta[ck].label)}: ${txt}">${txt}</td>`;
          })
          .join("");
        return `<tr><th>${escapeHtml(meta[rk].short_label)}</th>${cells}</tr>`;
      })
      .join("");
    container.innerHTML = `<table class="corr-table"><thead>${head}</thead><tbody>${body}</tbody></table>
      <p class="section-note" style="margin-top:8px;">越红 ≥ +0.60（高度同涨同跌） · 浅米 ≈ 0（低相关） · 越绿 ≤ 0（负相关缓冲）</p>`;
  }

  function renderVolMddBars(volContainer, mddContainer, result) {
    const meta = result.assetMetaByKey;
    const keys = [];
    Object.keys(result.hero_weights_pct).slice(0, 4).forEach((k) => keys.push(k));
    if (result.metrics.benchmark) keys.push("benchmark");
    keys.push("hero");

    const labelOf = (k) => (k === "hero" ? result.hero_label : k === "benchmark" ? result.benchmark_label : meta[k].short_label);
    const colorOf = (k) => (k === "hero" ? PALETTE.pine : k === "benchmark" ? PALETTE.red : meta[k].color);

    if (volContainer) {
      const items = keys
        .map((k) => ({ k, label: labelOf(k), val: result.metrics[k].annual_vol_pct, color: colorOf(k), hero: k === "hero" }))
        .sort((a, b) => b.val - a.val);
      const maxV = Math.max(...items.map((x) => x.val), 5) * 1.1;
      volContainer.innerHTML = items
        .map((it) => {
          const w = Math.max(3, (it.val / maxV) * 100);
          return `<div class="hbar-row">
            <span class="hbar-name ${it.hero ? "hero" : ""}">${escapeHtml(it.label)}</span>
            <div class="hbar-track"><div class="hbar-fill ${it.hero ? "hero" : ""}" style="width:${w}%;background:${it.color}"></div></div>
            <span class="hbar-val num" style="color:${it.color}">${it.val.toFixed(1)}%</span>
          </div>`;
        })
        .join("");
    }

    if (mddContainer) {
      const items = keys
        .map((k) => ({ k, label: labelOf(k), val: Math.abs(result.metrics[k].max_drawdown_pct), color: colorOf(k), hero: k === "hero" }))
        .sort((a, b) => b.val - a.val);
      const maxM = Math.max(...items.map((x) => x.val), 5) * 1.1;
      mddContainer.innerHTML = items
        .map((it) => {
          const w = Math.max(3, (it.val / maxM) * 100);
          return `<div class="hbar-row">
            <span class="hbar-name ${it.hero ? "hero" : ""}">${escapeHtml(it.label)}</span>
            <div class="hbar-track"><div class="hbar-fill ${it.hero ? "hero" : ""}" style="width:${w}%;background:${it.color}"></div></div>
            <span class="hbar-val num" style="color:${it.color}">-${it.val.toFixed(1)}%</span>
          </div>`;
        })
        .join("");
    }
  }

  function solveLabelPos(targets, yMin, yMax, minGap) {
    const items = targets.slice().sort((a, b) => a.targetY - b.targetY);
    items.forEach((it) => {
      it.labelY = Math.max(yMin, Math.min(yMax, it.targetY));
    });
    for (let iter = 0; iter < 28; iter++) {
      for (let i = 1; i < items.length; i++) {
        const ov = items[i - 1].labelY + minGap - items[i].labelY;
        if (ov > 0) {
          items[i - 1].labelY -= ov * 0.5;
          items[i].labelY += ov * 0.5;
        }
      }
      if (items.length && items[0].labelY < yMin) {
        const sh = yMin - items[0].labelY;
        items.forEach((it) => (it.labelY += sh));
      }
      if (items.length && items[items.length - 1].labelY > yMax) {
        const sh = items[items.length - 1].labelY - yMax;
        items.forEach((it) => (it.labelY -= sh));
      }
    }
    return items;
  }

  function exportStyleCCardPng(result, hideCodes) {
    const W = 1080;
    const H = 1440;
    const canvas = document.createElement("canvas");
    canvas.width = W;
    canvas.height = H;
    const ctx = canvas.getContext("2d");

    // Hobonichi warm graph paper
    ctx.fillStyle = PALETTE.paper;
    ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = "rgba(220, 211, 192, 0.72)";
    ctx.lineWidth = 1;
    for (let x = 18; x < W; x += 30) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, H);
      ctx.stroke();
    }
    for (let y = 18; y < H; y += 30) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(W, y);
      ctx.stroke();
    }

    // Header
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";
    ctx.fillStyle = PALETTE.pine;
    ctx.font = '700 25px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText("80号慢巴士", 54, 58);
    ctx.fillStyle = PALETTE.muted;
    ctx.font = '400 21px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText("/  资产配置实测手账", 198, 58);
    ctx.textAlign = "right";
    ctx.fillText(`${result.start_date} → ${result.end_date}`, W - 54, 58);
    ctx.strokeStyle = PALETTE.pine;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(54, 86);
    ctx.lineTo(W - 54, 86);
    ctx.stroke();

    // Title & marker highlight
    const title = `${result.hero_label} · 真实日线回测`;
    ctx.textAlign = "left";
    ctx.font = '700 40px "LXGW WenKai", "PingFang SC", sans-serif';
    const tw = ctx.measureText(title).width;
    ctx.fillStyle = "rgba(222, 181, 98, 0.36)";
    roundRectPath(ctx, 50, 148, Math.min(tw + 14, W - 104), 18, 7);
    ctx.fill();
    ctx.fillStyle = PALETTE.ink;
    ctx.fillText(title, 54, 138);

    const hm = result.metrics.hero;
    const sub = hideCodes
      ? `${result.currency} 口径 · 起点统一设为 100 · ${result.rebalance_events.length} 次再平衡`
      : `${result.currency} 口径 · 数据源: Yahoo Finance 含息复权 · ${result.rebalance_events.length} 次再平衡`;
    ctx.fillStyle = PALETTE.muted;
    ctx.font = '400 21px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText(sub, 54, 198);

    // Weight pills
    const meta = result.assetMetaByKey;
    let px = 54;
    let py = 236;
    ctx.font = '700 18px "LXGW WenKai", "PingFang SC", sans-serif';
    for (const [k, pct] of Object.entries(result.hero_weights_pct)) {
      const lbl = `${meta[k].short_label}${hideCodes ? "" : `(${meta[k].code})`} ${pct.toFixed(0)}%`;
      const pw = ctx.measureText(lbl).width + 24;
      if (px + pw > W - 54) {
        px = 54;
        py += 40;
      }
      ctx.fillStyle = blendColor(meta[k].color, PALETTE.card, 0.14);
      ctx.strokeStyle = meta[k].color;
      ctx.lineWidth = 2;
      roundRectPath(ctx, px, py, pw, 32, 16);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = meta[k].color;
      ctx.textAlign = "center";
      ctx.fillText(lbl, px + pw / 2, py + 16);
      px += pw + 10;
    }

    // Main chart card
    const cX = 52;
    const cY = py + 50;
    const cW = W - 104;
    const cH = 980 - cY;
    ctx.save();
    ctx.shadowColor = "rgba(82, 70, 52, 0.16)";
    ctx.shadowBlur = 18;
    ctx.shadowOffsetY = 6;
    ctx.fillStyle = PALETTE.card;
    roundRectPath(ctx, cX, cY, cW, cH, 20);
    ctx.fill();
    ctx.restore();
    ctx.strokeStyle = PALETTE.border;
    ctx.lineWidth = 2;
    roundRectPath(ctx, cX, cY, cW, cH, 20);
    ctx.stroke();

    const pX0 = cX + 74;
    const pX1 = cX + cW - 236;
    const pY0 = cY + 78;
    const pY1 = cY + cH - 58;

    const plotSeries = [];
    Object.keys(result.hero_weights_pct)
      .slice(0, 4)
      .forEach((k) => {
        plotSeries.push({ label: meta[k].short_label, vals: result.nav100[k], color: meta[k].color, w: 2.3, alpha: 0.48, dashed: false, hero: false });
      });
    if (result.nav100.benchmark) {
      plotSeries.push({ label: result.benchmark_label, vals: result.nav100.benchmark, color: PALETTE.red, w: 3.4, alpha: 0.88, dashed: true, hero: false });
    }
    plotSeries.push({ label: result.hero_label, vals: result.nav100.hero, color: PALETTE.pine, w: 5.5, alpha: 1, dashed: false, hero: true });

    const allVals = plotSeries.flatMap((s) => s.vals);
    const lo = Math.min(...allVals);
    const hi = Math.max(...allVals);
    const pad = Math.max((hi - lo) * 0.11, 2.5);
    const ymin = lo - pad;
    const ymax = hi + pad;
    const dates = result.dates;
    const tx = (i) => pX0 + ((pX1 - pX0) * i) / Math.max(dates.length - 1, 1);
    const ty = (v) => pY1 - ((pY1 - pY0) * (v - ymin)) / (ymax - ymin);

    ctx.textAlign = "left";
    ctx.fillStyle = PALETTE.ink;
    ctx.font = '700 22px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText("归一化净值走势（起点 = 100 · 金点为再平衡日）", cX + 28, cY + 38);

    const ticks = niceTicks(ymin, ymax, 5, 100);
    ctx.font = '400 18px "LXGW WenKai", "PingFang SC", sans-serif';
    for (const tk of ticks) {
      const yy = ty(tk);
      ctx.save();
      ctx.beginPath();
      if (Math.abs(tk - 100) < 0.01) {
        ctx.setLineDash([10, 8]);
        ctx.strokeStyle = "rgba(120,126,120,0.65)";
        ctx.lineWidth = 2;
      } else {
        ctx.strokeStyle = "rgba(224,218,206,0.9)";
        ctx.lineWidth = 1.5;
      }
      ctx.moveTo(pX0, yy);
      ctx.lineTo(pX1, yy);
      ctx.stroke();
      ctx.restore();
      ctx.fillStyle = Math.abs(tk - 100) < 0.01 ? PALETTE.ink : PALETTE.faint;
      ctx.textAlign = "right";
      ctx.fillText(`${Math.round(tk)}`, pX0 - 10, yy);
    }

    const multiY = dates[0].slice(0, 4) !== dates[dates.length - 1].slice(0, 4);
    ctx.textAlign = "center";
    ctx.fillStyle = PALETTE.muted;
    [0, 0.25, 0.5, 0.75, 1].forEach((f) => {
      const idx = Math.round(f * (dates.length - 1));
      ctx.fillText(multiY ? dates[idx].slice(2, 7).replace("-", ".") : dates[idx].slice(5), tx(idx), pY1 + 26);
    });

    const lblTargets = [];
    for (const s of plotSeries) {
      ctx.save();
      ctx.globalAlpha = s.alpha;
      ctx.strokeStyle = s.color;
      ctx.lineWidth = s.w;
      ctx.lineJoin = "round";
      if (s.dashed) ctx.setLineDash([12, 8]);
      ctx.beginPath();
      for (let i = 0; i < dates.length; i++) {
        if (i === 0) ctx.moveTo(tx(i), ty(s.vals[i]));
        else ctx.lineTo(tx(i), ty(s.vals[i]));
      }
      ctx.stroke();
      ctx.restore();
      const ex = tx(dates.length - 1);
      const ey = ty(s.vals[dates.length - 1]);
      ctx.beginPath();
      ctx.arc(ex, ey, s.hero ? 7 : 5, 0, Math.PI * 2);
      ctx.fillStyle = s.color;
      ctx.fill();
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = PALETTE.card;
      ctx.stroke();
      lblTargets.push({ label: s.label, pct: fmtSignedPct(s.vals[dates.length - 1] - 100, 1), color: s.color, targetY: ey, ex, hero: s.hero });
    }

    for (const ev of result.rebalance_events || []) {
      const ex = tx(ev.index);
      const ey = ty(result.nav100.hero[ev.index]);
      ctx.beginPath();
      ctx.arc(ex, ey, 7, 0, Math.PI * 2);
      ctx.fillStyle = PALETTE.amberSoft;
      ctx.fill();
      ctx.lineWidth = 3;
      ctx.strokeStyle = PALETTE.amber;
      ctx.stroke();
    }

    const resolved = solveLabelPos(lblTargets, pY0 + 18, pY1 - 14, 38);
    const lx0 = pX1 + 14;
    const lpW = 204;
    resolved.forEach((it) => {
      ctx.strokeStyle = blendColor(it.color, PALETTE.card, 0.5);
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.moveTo(it.ex + 5, it.targetY);
      ctx.lineTo(pX1 + 8, it.labelY);
      ctx.lineTo(lx0, it.labelY);
      ctx.stroke();
      const ph = it.hero ? 34 : 30;
      ctx.fillStyle = it.hero ? it.color : blendColor(it.color, PALETTE.card, 0.14);
      ctx.strokeStyle = it.color;
      ctx.lineWidth = it.hero ? 2 : 1;
      roundRectPath(ctx, lx0, it.labelY - ph / 2, lpW, ph, 9);
      ctx.fill();
      ctx.stroke();
      const pctW = 66;
      const maxLblW = lpW - pctW - 18;
      let lblText = String(it.label || "");
      let fSize = 16;
      ctx.font = `700 ${fSize}px "LXGW WenKai", "PingFang SC", sans-serif`;
      if (ctx.measureText(lblText).width > maxLblW) {
        const stripped = lblText.replace(/\([^)]*\)/g, "").trim();
        if (stripped.length >= 2) lblText = stripped;
      }
      while (fSize > 12 && ctx.measureText(lblText).width > maxLblW) {
        fSize -= 1;
        ctx.font = `700 ${fSize}px "LXGW WenKai", "PingFang SC", sans-serif`;
      }
      ctx.fillStyle = it.hero ? "#FFFFFF" : PALETTE.ink;
      ctx.textAlign = "left";
      ctx.fillText(lblText, lx0 + 9, it.labelY);
      ctx.font = '700 16px "LXGW WenKai", "PingFang SC", sans-serif';
      ctx.fillStyle = it.hero ? "#FFF4D6" : it.color;
      ctx.textAlign = "right";
      ctx.fillText(it.pct, lx0 + lpW - 9, it.labelY);
    });

    // Axis border
    ctx.strokeStyle = "rgba(135, 140, 134, 0.85)";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(pX0, pY0);
    ctx.lineTo(pX0, pY1);
    ctx.lineTo(pX1, pY1);
    ctx.stroke();

    // Twin KPI cards
    const ky0 = 1004;
    const kh = 186;
    ctx.fillStyle = PALETTE.pineSoft;
    ctx.strokeStyle = PALETTE.pine;
    ctx.lineWidth = 3;
    roundRectPath(ctx, 52, ky0, 474, kh, 18);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = PALETTE.card;
    roundRectPath(ctx, 554, ky0, 474, kh, 18);
    ctx.fill();
    ctx.stroke();

    ctx.textAlign = "center";
    const isDca = result.params.dcaMonthly > 0 && hm.xirr_pct !== null;
    ctx.fillStyle = PALETTE.pine;
    ctx.font = '700 22px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText(isDca ? `${result.hero_label} · 定投 XIRR` : `${result.hero_label} · 累计收益`, 289, ky0 + 38);
    ctx.font = '700 54px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText(isDca ? fmtSignedPct(hm.xirr_pct, 1) : fmtSignedPct(hm.return_pct, 1), 289, ky0 + 102);
    ctx.fillStyle = PALETTE.muted;
    ctx.font = '400 18px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText(
      isDca ? `总盈亏 ${fmtSignedPct(hm.profit_pct, 1)} ｜ 净值收益 ${fmtSignedPct(hm.return_pct, 1)}` : `年化 CAGR ${fmtSignedPct(hm.cagr_pct, 1)} ｜ 月胜率 ${hm.win_month_pct.toFixed(1)}%`,
      289,
      ky0 + 154
    );

    ctx.fillStyle = PALETTE.ink;
    ctx.font = '700 22px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText(`${result.hero_label} · 最大回撤`, 791, ky0 + 38);
    ctx.fillStyle = PALETTE.pine;
    ctx.font = '700 54px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText(`${hm.max_drawdown_pct.toFixed(1)}%`, 791, ky0 + 102);
    ctx.fillStyle = PALETTE.muted;
    ctx.font = '400 18px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText(`年化波动 ${hm.annual_vol_pct.toFixed(1)}% ｜ 夏普 ${hm.sharpe.toFixed(2)} ｜ 比不调仓 ${fmtSignedPct(result.rebalance_bonus_pct, 2)}`, 791, ky0 + 154);

    // Risk contribution bar strip
    ctx.fillStyle = PALETTE.card;
    ctx.strokeStyle = PALETTE.border;
    ctx.lineWidth = 2;
    roundRectPath(ctx, 52, 1212, W - 104, 134, 18);
    ctx.fill();
    ctx.stroke();

    ctx.textAlign = "left";
    ctx.fillStyle = PALETTE.ink;
    ctx.font = '700 20px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText("实际波动风险占比（欧拉方差分解）", 80, 1244);

    const rc = result.risk_contribution_pct.hero;
    const rKeys = Object.keys(result.hero_weights_pct).sort((a, b) => (rc[b] || 0) - (rc[a] || 0));
    const rSum = rKeys.reduce((s, k) => s + Math.max(0, rc[k] || 0), 0) || 1;
    let bx = 80;
    const bW = W - 160;
    rKeys.forEach((k, idx) => {
      const pct = Math.max(0, rc[k] || 0);
      const sw = idx === rKeys.length - 1 ? 80 + bW - bx : Math.round((pct / rSum) * bW);
      if (sw > 1) {
        ctx.fillStyle = meta[k].color;
        ctx.fillRect(bx, 1266, sw, 36);
        if (sw >= 96) {
          ctx.fillStyle = "#FFFFFF";
          ctx.textAlign = "center";
          ctx.font = '700 16px "LXGW WenKai", "PingFang SC", sans-serif';
          ctx.fillText(`${meta[k].short_label} ${Math.round(rc[k] || 0)}%`, bx + sw / 2, 1284);
        }
        bx += sw;
      }
    });
    ctx.strokeStyle = PALETTE.ink;
    ctx.lineWidth = 2;
    ctx.strokeRect(80, 1266, bW, 36);

    ctx.textAlign = "left";
    ctx.fillStyle = PALETTE.muted;
    ctx.font = '400 16px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText(
      rKeys.map((k) => `${meta[k].short_label}: ${(rc[k] || 0).toFixed(1)}%`).join("  ｜  "),
      80,
      1324
    );

    // Footer disclaimer
    ctx.strokeStyle = PALETTE.border;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(54, 1372);
    ctx.lineTo(W - 54, 1372);
    ctx.stroke();
    ctx.textAlign = "center";
    ctx.fillStyle = PALETTE.faint;
    ctx.font = '400 17px "LXGW WenKai", "PingFang SC", sans-serif';
    ctx.fillText(result.disclaimer, W / 2, 1402, W - 108);

    return canvas.toDataURL("image/png");
  }

  root.BacktestCharts = {
    renderMainChart,
    renderRiskContribution,
    renderCorrelationMatrix,
    renderVolMddBars,
    exportStyleCCardPng,
  };
})(typeof window !== "undefined" ? window : globalThis);
