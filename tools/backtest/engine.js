/* Exact JS port of scripts/backtest_engine.py for browser & Node parity tests. */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  root.BacktestEngine = api;
})(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  function roundTo(val, digits) {
    const p = Math.pow(10, digits);
    return Math.round((Number(val) + Number.EPSILON) * p) / p;
  }

  function quarterKey(dateStr) {
    const y = dateStr.slice(0, 4);
    const m = parseInt(dateStr.slice(5, 7), 10);
    return `${y}Q${Math.floor((m - 1) / 3) + 1}`;
  }

  function parseDateUtcMs(dateStr) {
    const parts = dateStr.split("-").map(Number);
    return Date.UTC(parts[0], parts[1] - 1, parts[2]);
  }

  function sliceWindow(dates, seriesMap, startDate, endDate, requiredKeys) {
    if (!dates || !dates.length) throw new Error("Empty dates array");
    let i0 = 0;
    if (startDate && startDate !== "earliest") {
      let prior = -1;
      let after = -1;
      for (let i = 0; i < dates.length; i++) {
        if (dates[i] <= startDate) prior = i;
        if (after === -1 && dates[i] >= startDate) after = i;
      }
      if (prior >= 0) i0 = prior;
      else if (after >= 0) i0 = after;
    }

    let i1 = dates.length - 1;
    if (endDate && endDate !== "latest") {
      let priorEnd = -1;
      for (let i = 0; i < dates.length; i++) {
        if (dates[i] <= endDate) priorEnd = i;
      }
      if (priorEnd < 0) throw new Error(`No trading date on/before end_date=${endDate}`);
      i1 = priorEnd;
    }

    const req = requiredKeys && requiredKeys.length ? requiredKeys : Object.keys(seriesMap);
    const firstIdx = {};
    let effI0 = i0;
    for (const k of req) {
      if (!seriesMap[k]) throw new Error(`Required asset '${k}' missing from seriesMap`);
      const idx = seriesMap[k].findIndex((v) => v !== null && v !== undefined);
      if (idx < 0) throw new Error(`Required asset '${k}' has no valid price data`);
      firstIdx[k] = idx;
      if (idx > effI0) effI0 = idx;
    }

    if (effI0 > i1 || i1 - effI0 + 1 < 10) {
      const effDt = dates[Math.min(effI0, dates.length - 1)];
      throw new Error(`Window [${effDt} -> ${dates[i1]}] has fewer than 10 trading days`);
    }

    const startClamped = effI0 > i0;
    const clampedBy = startClamped ? req.filter((k) => firstIdx[k] === effI0) : [];
    const clampInfo = {
      start_clamped: startClamped,
      requested_start_date: dates[i0],
      effective_start_date: dates[effI0],
      clamped_by: clampedBy,
    };

    const dts = dates.slice(effI0, i1 + 1);
    const sliced = {};
    for (const k of Object.keys(seriesMap)) {
      const seg = seriesMap[k].slice(effI0, i1 + 1);
      if (seg.every((v) => v !== null && v !== undefined)) {
        sliced[k] = seg;
      }
    }
    return { dates: dts, aligned: sliced, clampInfo };
  }

  function normalizeWeights(weights) {
    const clean = {};
    let total = 0;
    for (const [k, raw] of Object.entries(weights || {})) {
      const v = Number(raw);
      if (Number.isFinite(v) && v > 0) {
        clean[k] = v;
        total += v;
      }
    }
    if (total <= 0) throw new Error("Portfolio weights must sum to a positive number");
    const norm = {};
    for (const [k, v] of Object.entries(clean)) {
      norm[k] = v / total;
    }
    return norm;
  }

  function normalize100(values) {
    const base = values[0];
    return values.map((v) => roundTo((v / base) * 100.0, 4));
  }

  function simulatePortfolio(dates, aligned, weights, opts) {
    const cfg = opts || {};
    const rebalance = cfg.rebalance || "quarterly";
    const thresholdPct = cfg.thresholdPct !== undefined ? Number(cfg.thresholdPct) : 5.0;
    const feeBps = cfg.feeBps !== undefined ? Number(cfg.feeBps) : 0.0;
    let initCap = Math.max(0, Number(cfg.initialCapital !== undefined ? cfg.initialCapital : 100000));
    const dcaAmt = Math.max(0, Number(cfg.dcaMonthly !== undefined ? cfg.dcaMonthly : 0));
    if (initCap === 0 && dcaAmt === 0) initCap = 100000;

    const w = normalizeWeights(weights);
    const keys = Object.keys(w);
    const n = dates.length;
    const feeRate = Math.max(0, feeBps) / 10000.0;
    const day0Cap = initCap > 0 ? initCap : dcaAmt;

    const twrUnits = {};
    const units = {};
    for (const k of keys) {
      if (!aligned[k]) throw new Error(`Missing series for asset '${k}'`);
      twrUnits[k] = (100.0 * w[k]) / aligned[k][0];
      units[k] = (day0Cap * w[k]) / aligned[k][0];
    }

    let invested = day0Cap;
    const cashflows = [[dates[0], -day0Cap]];
    const nav100 = [100.0];
    const wealth = [roundTo(day0Cap, 2)];
    const investedSeries = [roundTo(invested, 2)];
    const events = [];

    let prevYm = dates[0].slice(0, 7);
    let prevQ = quarterKey(dates[0]);
    let prevY = dates[0].slice(0, 4);

    for (let i = 1; i < n; i++) {
      const d = dates[i];
      const curYm = d.slice(0, 7);
      const curQ = quarterKey(d);
      const curY = d.slice(0, 4);

      let twrVal = 0;
      let wealthVal = 0;
      for (const k of keys) {
        twrVal += twrUnits[k] * aligned[k][i];
        wealthVal += units[k] * aligned[k][i];
      }

      if (dcaAmt > 0 && curYm !== prevYm) {
        for (const k of keys) {
          units[k] += (dcaAmt * w[k]) / aligned[k][i];
        }
        invested += dcaAmt;
        wealthVal += dcaAmt;
        cashflows.push([d, -dcaAmt]);
      }

      let triggered = false;
      let evLabel = "";
      if (rebalance === "monthly" && curYm !== prevYm) {
        triggered = true;
        evLabel = curYm;
      } else if (rebalance === "quarterly" && curQ !== prevQ) {
        triggered = true;
        evLabel = curQ;
      } else if (rebalance === "yearly" && curY !== prevY) {
        triggered = true;
        evLabel = curY;
      } else if (rebalance === "threshold") {
        let maxDrift = 0;
        for (const k of keys) {
          const drift = Math.abs((twrUnits[k] * aligned[k][i]) / twrVal - w[k]) * 100.0;
          if (drift > maxDrift) maxDrift = drift;
        }
        if (maxDrift >= thresholdPct) {
          triggered = true;
          evLabel = `偏离${maxDrift.toFixed(1)}%`;
        }
      }

      if (triggered) {
        const preWeightsPct = {};
        let oneWayTurnover = 0;
        for (const k of keys) {
          const pw = (twrUnits[k] * aligned[k][i]) / twrVal;
          preWeightsPct[k] = roundTo(pw * 100.0, 2);
          oneWayTurnover += Math.abs(pw - w[k]);
        }
        oneWayTurnover *= 0.5;
        const twrAfter = twrVal * (1.0 - oneWayTurnover * feeRate);
        for (const k of keys) {
          twrUnits[k] = (twrAfter * w[k]) / aligned[k][i];
        }
        twrVal = twrAfter;

        let wTurnover = 0;
        for (const k of keys) {
          const wp = (units[k] * aligned[k][i]) / wealthVal;
          wTurnover += Math.abs(wp - w[k]);
        }
        wTurnover *= 0.5;
        const wealthAfter = wealthVal * (1.0 - wTurnover * feeRate);
        for (const k of keys) {
          units[k] = (wealthAfter * w[k]) / aligned[k][i];
        }
        wealthVal = wealthAfter;

        events.push({
          index: i,
          date: d,
          label: evLabel,
          quarter: curQ,
          nav100: roundTo(twrVal, 2),
          pre_weights_pct: preWeightsPct,
          turnover_pct: roundTo(oneWayTurnover * 100.0, 2),
        });
      }

      nav100.push(roundTo(twrVal, 4));
      wealth.push(roundTo(wealthVal, 2));
      investedSeries.push(roundTo(invested, 2));
      prevYm = curYm;
      prevQ = curQ;
      prevY = curY;
    }

    const cashflowsEnd = cashflows.concat([[dates[n - 1], wealth[n - 1]]]);
    return { nav100, wealth, invested: investedSeries, cashflows: cashflowsEnd, rebalance_events: events };
  }

  function calcXirr(cashflows) {
    if (!cashflows || cashflows.length < 2) return null;
    const hasPos = cashflows.some((c) => c[1] > 0);
    const hasNeg = cashflows.some((c) => c[1] < 0);
    if (!hasPos || !hasNeg) return null;

    const d0 = parseDateUtcMs(cashflows[0][0]);
    const pts = cashflows.map((c) => [(parseDateUtcMs(c[0]) - d0) / (86400000 * 365.0), Number(c[1])]);
    if (pts[pts.length - 1][0] <= 0) return null;

    function npv(r) {
      const base = 1.0 + r;
      if (base <= 0) return Infinity;
      let sum = 0;
      for (const [t, a] of pts) sum += a / Math.pow(base, t);
      return sum;
    }
    function dnpv(r) {
      const base = 1.0 + r;
      if (base <= 0) return Infinity;
      let sum = 0;
      for (const [t, a] of pts) sum += (-t * a) / Math.pow(base, t + 1.0);
      return sum;
    }

    let rate = 0.08;
    for (let it = 0; it < 60; it++) {
      const f = npv(rate);
      const df = dnpv(rate);
      if (!Number.isFinite(f) || !Number.isFinite(df) || Math.abs(df) < 1e-12) break;
      const nxt = rate - f / df;
      if (nxt <= -0.999 || nxt > 50.0) break;
      if (Math.abs(nxt - rate) < 1e-9) return roundTo(nxt * 100.0, 2);
      rate = nxt;
    }

    let lo = -0.99;
    let hi = 10.0;
    let fLo = npv(lo);
    let fHi = npv(hi);
    if (!Number.isFinite(fLo) || !Number.isFinite(fHi) || fLo * fHi > 0) return null;
    for (let it = 0; it < 100; it++) {
      const mid = 0.5 * (lo + hi);
      const fMid = npv(mid);
      if (Math.abs(fMid) < 1e-8 || Math.abs(hi - lo) < 1e-9) return roundTo(mid * 100.0, 2);
      if (fLo * fMid <= 0) {
        hi = mid;
        fHi = fMid;
      } else {
        lo = mid;
        fLo = fMid;
      }
    }
    return roundTo(0.5 * (lo + hi) * 100.0, 2);
  }

  function calcDrawdownSeries(values) {
    let peak = values[0];
    return values.map((v) => {
      if (v > peak) peak = v;
      return roundTo(((v / peak) - 1.0) * 100.0, 2);
    });
  }

  function calcCalendarYears(dates, values) {
    const byYear = {};
    for (let i = 0; i < dates.length; i++) {
      const y = dates[i].slice(0, 4);
      if (!byYear[y]) byYear[y] = [];
      byYear[y].push(i);
    }
    const years = Object.keys(byYear).sort();
    const out = [];
    let prevEndIdx = null;
    for (const y of years) {
      const idxs = byYear[y];
      const startIdx = prevEndIdx !== null ? prevEndIdx : idxs[0];
      const endIdx = idxs[idxs.length - 1];
      if (endIdx > startIdx) {
        const sliceVals = values.slice(startIdx, endIdx + 1);
        const retPct = (sliceVals[sliceVals.length - 1] / sliceVals[0] - 1.0) * 100.0;
        const dds = calcDrawdownSeries(sliceVals);
        const ddMin = Math.min(...dds);
        out.push({
          year: y,
          return_pct: roundTo(retPct, 2),
          max_drawdown_pct: roundTo(ddMin, 2),
          n_days: idxs.length,
        });
      }
      prevEndIdx = endIdx;
    }
    return out;
  }

  function calcMetrics(dates, values, opts) {
    const cfg = opts || {};
    const cagrDays = cfg.cagrDays || 242;
    const volDays = cfg.volDays || 252;
    const riskFreePct = cfg.riskFreePct !== undefined ? Number(cfg.riskFreePct) : 1.5;

    const base = values[0];
    const end = values[values.length - 1];
    const totalRet = (end / base - 1.0) * 100.0;

    let peakVal = values[0];
    let peakDate = dates[0];
    let maxDd = 0.0;
    let mddPeakDate = dates[0];
    let mddPeakVal = values[0];
    let mddTroughDate = dates[0];
    let mddTroughVal = values[0];
    let mddTroughIdx = 0;

    let hiVal = values[0];
    let hiDate = dates[0];
    let loVal = values[0];
    let loDate = dates[0];
    const rets = [];

    for (let i = 0; i < dates.length; i++) {
      const dt = dates[i];
      const val = values[i];
      if (val > peakVal) {
        peakVal = val;
        peakDate = dt;
      }
      const dd = (val / peakVal - 1.0) * 100.0;
      if (dd < maxDd) {
        maxDd = dd;
        mddPeakDate = peakDate;
        mddPeakVal = peakVal;
        mddTroughDate = dt;
        mddTroughVal = val;
        mddTroughIdx = i;
      }
      if (val > hiVal) {
        hiVal = val;
        hiDate = dt;
      }
      if (val < loVal) {
        loVal = val;
        loDate = dt;
      }
      if (i > 0) rets.push(val / values[i - 1] - 1.0);
    }

    let recoveryDays = null;
    if (maxDd < 0.0) {
      for (let j = mddTroughIdx + 1; j < values.length; j++) {
        if (values[j] >= mddPeakVal - 1e-12) {
          recoveryDays = j - mddTroughIdx;
          break;
        }
      }
    } else {
      recoveryDays = 0;
    }

    let annVol = 0.0;
    if (rets.length > 2) {
      const mean = rets.reduce((a, b) => a + b, 0) / rets.length;
      const varSum = rets.reduce((a, b) => a + (b - mean) * (b - mean), 0) / (rets.length - 1);
      annVol = Math.sqrt(varSum) * Math.sqrt(volDays) * 100.0;
    }
    const years = Math.max((dates.length - 1) / cagrDays, 1e-6);
    const cagr = (Math.pow(end / base, 1.0 / years) - 1.0) * 100.0;
    const sharpe = annVol > 1e-6 ? (cagr - riskFreePct) / annVol : 0.0;
    const calmar = Math.abs(maxDd) > 1e-6 ? cagr / Math.abs(maxDd) : 0.0;

    // Monthly win rate
    const monthEnds = [];
    for (let i = 0; i < dates.length; i++) {
      if (i === dates.length - 1 || dates[i].slice(0, 7) !== dates[i + 1].slice(0, 7)) {
        monthEnds.push(i);
      }
    }
    const monthlyRets = [];
    let prevV = values[0];
    for (const idx of monthEnds) {
      if (idx === 0) {
        prevV = values[0];
        continue;
      }
      monthlyRets.push(values[idx] / prevV - 1.0);
      prevV = values[idx];
    }
    const winMonthPct = monthlyRets.length
      ? roundTo((monthlyRets.filter((r) => r > 0).length / monthlyRets.length) * 100.0, 1)
      : 0.0;

    const out = {
      start_date: dates[0],
      end_date: dates[dates.length - 1],
      n_days: dates.length,
      return_pct: roundTo(totalRet, 2),
      cagr_pct: roundTo(cagr, 2),
      max_drawdown_pct: roundTo(maxDd, 2),
      mdd_peak_date: mddPeakDate,
      mdd_peak_nav100: roundTo((mddPeakVal / base) * 100.0, 2),
      mdd_trough_date: mddTroughDate,
      mdd_trough_nav100: roundTo((mddTroughVal / base) * 100.0, 2),
      mdd_recovery_days: recoveryDays,
      annual_vol_pct: roundTo(annVol, 2),
      sharpe: roundTo(sharpe, 2),
      calmar: roundTo(calmar, 2),
      win_month_pct: winMonthPct,
      high_date: hiDate,
      high_ret_pct: roundTo((hiVal / base - 1.0) * 100.0, 2),
      low_date: loDate,
      low_ret_pct: roundTo((loVal / base - 1.0) * 100.0, 2),
      end_nav100: roundTo((end / base) * 100.0, 2),
      calendar_years: calcCalendarYears(dates, values),
    };

    if (cfg.wealth && cfg.invested && cfg.wealth.length && cfg.invested.length) {
      const totalInv = cfg.invested[cfg.invested.length - 1];
      const endW = cfg.wealth[cfg.wealth.length - 1];
      const profit = endW - totalInv;
      out.total_invested = roundTo(totalInv, 2);
      out.end_wealth = roundTo(endW, 2);
      out.total_profit = roundTo(profit, 2);
      out.profit_pct = totalInv > 0 ? roundTo((profit / totalInv) * 100.0, 2) : 0.0;
      out.xirr_pct = cfg.cashflows ? calcXirr(cfg.cashflows) : roundTo(cagr, 2);
    }
    return out;
  }

  function calcCorrMatrix(aligned, keys) {
    const rets = {};
    const means = {};
    const stds = {};
    for (const k of keys) {
      const arr = [];
      for (let i = 1; i < aligned[k].length; i++) {
        arr.push(aligned[k][i] / aligned[k][i - 1] - 1.0);
      }
      rets[k] = arr;
      const m = arr.reduce((a, b) => a + b, 0) / arr.length;
      means[k] = m;
      stds[k] = Math.sqrt(arr.reduce((a, b) => a + (b - m) * (b - m), 0));
    }
    const out = {};
    for (const k1 of keys) {
      out[k1] = {};
      for (const k2 of keys) {
        let cov = 0;
        for (let i = 0; i < rets[k1].length; i++) {
          cov += (rets[k1][i] - means[k1]) * (rets[k2][i] - means[k2]);
        }
        const denom = stds[k1] * stds[k2];
        out[k1][k2] = denom > 0 ? roundTo(cov / denom, 3) : 0.0;
      }
    }
    return out;
  }

  function calcRiskContribution(aligned, weights) {
    const w = normalizeWeights(weights);
    const keys = Object.keys(w);
    const rets = {};
    for (const k of keys) {
      const arr = [];
      for (let i = 1; i < aligned[k].length; i++) {
        arr.push(aligned[k][i] / aligned[k][i - 1] - 1.0);
      }
      rets[k] = arr;
    }
    const n = rets[keys[0]].length;
    if (n < 3) {
      const res = {};
      for (const k of keys) res[k] = roundTo(w[k] * 100.0, 1);
      return res;
    }
    const means = {};
    for (const k of keys) means[k] = rets[k].reduce((a, b) => a + b, 0) / n;
    const cov = {};
    for (const k1 of keys) {
      for (const k2 of keys) {
        let s = 0;
        for (let i = 0; i < n; i++) s += (rets[k1][i] - means[k1]) * (rets[k2][i] - means[k2]);
        cov[`${k1}|${k2}`] = s / (n - 1);
      }
    }
    const marg = {};
    let totalVar = 0;
    for (const k1 of keys) {
      let s = 0;
      for (const k2 of keys) s += cov[`${k1}|${k2}`] * w[k2];
      marg[k1] = s;
      totalVar += w[k1] * s;
    }
    const out = {};
    for (const k of keys) {
      out[k] = totalVar > 0 ? roundTo(((w[k] * marg[k]) / totalVar) * 100.0, 1) : 0.0;
    }
    return out;
  }

  function buildCoachInsights(result, assetMetaByKey) {
    const insights = [];
    const rc = result.risk_contribution_pct.hero || {};
    const heroW = result.hero_weights_pct || {};
    const corr = result.correlations || {};
    const ckeys = result.corr_keys || [];
    const hm = result.metrics.hero;

    // 1. Dominant risk contributor check
    let topK = null;
    let topRc = -1;
    for (const [k, v] of Object.entries(rc)) {
      if (v > topRc) {
        topRc = v;
        topK = k;
      }
    }
    if (topK && topRc >= 45) {
      const lbl = (assetMetaByKey[topK] && assetMetaByKey[topK].short_label) || topK;
      const wt = heroW[topK] || 0;
      insights.push({
        tone: "warn",
        title: `风险集中提示：「${lbl}」扛下 ${topRc.toFixed(1)}% 波动`,
        detail: `资金占比仅 ${wt.toFixed(1)}%，但实际贡献了近半甚至更高的组合波动，属于典型的「高波资产主导」。`,
      });
    } else if (topK) {
      const lbl = (assetMetaByKey[topK] && assetMetaByKey[topK].short_label) || topK;
      insights.push({
        tone: "good",
        title: `风险分布较均衡：最大风险源为「${lbl}」（${topRc.toFixed(1)}%）`,
        detail: `单一资产未过度垄断组合波动，有助于在单边下跌中保持情绪稳定。`,
      });
    }

    // 2. High correlation overlap inside portfolio holdings
    const hKeys = Object.keys(heroW);
    let maxPair = null;
    for (let i = 0; i < hKeys.length; i++) {
      for (let j = i + 1; j < hKeys.length; j++) {
        const a = hKeys[i];
        const b = hKeys[j];
        if (!corr[a] || corr[a][b] === undefined) continue;
        const v = corr[a][b];
        if (!maxPair || v > maxPair.v) maxPair = { a, b, v };
      }
    }
    if (maxPair && maxPair.v >= 0.6) {
      const la = (assetMetaByKey[maxPair.a] && assetMetaByKey[maxPair.a].short_label) || maxPair.a;
      const lb = (assetMetaByKey[maxPair.b] && assetMetaByKey[maxPair.b].short_label) || maxPair.b;
      insights.push({
        tone: "warn",
        title: `重叠提醒：「${la}」与「${lb}」相关性 ${maxPair.v >= 0 ? "+" : ""}${maxPair.v.toFixed(2)}`,
        detail: `两者在回测期容易同涨同跌，叠加持有对分散波动的帮助相对有限。`,
      });
    } else if (ckeys.length >= 2) {
      let minPair = null;
      for (let i = 0; i < hKeys.length; i++) {
        for (let j = i + 1; j < hKeys.length; j++) {
          const a = hKeys[i];
          const b = hKeys[j];
          if (!corr[a] || corr[a][b] === undefined) continue;
          const v = corr[a][b];
          if (!minPair || v < minPair.v) minPair = { a, b, v };
        }
      }
      if (minPair && minPair.v <= 0.15) {
        const la = (assetMetaByKey[minPair.a] && assetMetaByKey[minPair.a].short_label) || minPair.a;
        const lb = (assetMetaByKey[minPair.b] && assetMetaByKey[minPair.b].short_label) || minPair.b;
        insights.push({
          tone: "good",
          title: `有效对冲：「${la}」与「${lb}」相关性 ${minPair.v >= 0 ? "+" : ""}${minPair.v.toFixed(2)}`,
          detail: `低相关甚至负相关组合能在权益承压时提供缓冲垫，平滑净值曲线。`,
        });
      }
    }

    // 3. Rebalance & drawdown verdict
    const rBonus = result.rebalance_bonus_pct;
    const rMdd = result.rebalance_mdd_saved_pct;
    if (result.rebalance_events.length > 0) {
      const signB = rBonus >= 0 ? "+" : "";
      const signM = rMdd >= 0 ? "少撤 " : "多撤 ";
      insights.push({
        tone: rBonus >= 0 || rMdd >= 0 ? "good" : "neutral",
        title: `再平衡纪律（触发 ${result.rebalance_events.length} 次）：收益 ${signB}${rBonus.toFixed(2)}%，${signM}${Math.abs(rMdd).toFixed(2)} 个点`,
        detail: `对比同配比不调仓曲线，定期再平衡可自动在高位减持涨多资产、补回低估部分。`,
      });
    } else {
      insights.push({
        tone: "neutral",
        title: `当前为「不调仓」模式：波动率 ${hm.annual_vol_pct.toFixed(1)}%，最大回撤 ${hm.max_drawdown_pct.toFixed(1)}%`,
        detail: `试试切换「按季再平衡」或「偏离 5% 阈值」，对比不同纪律对回撤和收益的影响。`,
      });
    }
    return insights;
  }

  function runBacktest(bundle, params) {
    const marketId = params.market || "cn";
    const mktCfg = bundle.catalog.markets[marketId];
    const mktData = bundle.markets[marketId];
    const assetMetaByKey = {};
    for (const a of mktCfg.assets) assetMetaByKey[a.key] = a;

    const normHeroW = normalizeWeights(params.weights);
    const benchWeightKeys =
      params.benchmark && params.benchmark.weights ? Object.keys(params.benchmark.weights) : [];
    const requiredKeys = Array.from(new Set(Object.keys(normHeroW).concat(benchWeightKeys)));
    const { dates, aligned, clampInfo } = sliceWindow(
      mktData.dates,
      mktData.series,
      params.startDate,
      params.endDate,
      requiredKeys
    );

    const simOpts = {
      rebalance: params.rebalance || "quarterly",
      thresholdPct: params.thresholdPct !== undefined ? Number(params.thresholdPct) : 5.0,
      feeBps: params.feeBps !== undefined ? Number(params.feeBps) : 0.0,
      initialCapital: params.initialCapital !== undefined ? Number(params.initialCapital) : 100000,
      dcaMonthly: params.dcaMonthly !== undefined ? Number(params.dcaMonthly) : 0,
    };

    const heroSim = simulatePortfolio(dates, aligned, normHeroW, simOpts);
    const bhSim = simulatePortfolio(dates, aligned, normHeroW, { ...simOpts, rebalance: "none" });

    const nav100 = {};
    const drawdown = {};
    const wealth = { hero: heroSim.wealth, hero_bh: bhSim.wealth };
    const metrics = {};

    const mOpts = {
      cagrDays: mktCfg.cagr_days,
      volDays: mktCfg.vol_days,
      riskFreePct: mktCfg.risk_free_pct,
    };

    for (const k of Object.keys(aligned)) {
      nav100[k] = normalize100(aligned[k]);
      drawdown[k] = calcDrawdownSeries(nav100[k]);
      metrics[k] = calcMetrics(dates, nav100[k], mOpts);
    }

    nav100.hero = heroSim.nav100;
    drawdown.hero = calcDrawdownSeries(heroSim.nav100);
    metrics.hero = calcMetrics(dates, heroSim.nav100, {
      ...mOpts,
      wealth: heroSim.wealth,
      invested: heroSim.invested,
      cashflows: heroSim.cashflows,
    });

    nav100.hero_bh = bhSim.nav100;
    drawdown.hero_bh = calcDrawdownSeries(bhSim.nav100);
    metrics.hero_bh = calcMetrics(dates, bhSim.nav100, {
      ...mOpts,
      wealth: bhSim.wealth,
      invested: bhSim.invested,
      cashflows: bhSim.cashflows,
    });

    let benchRc = null;
    let benchWeightsPct = null;
    let benchLabel = "";
    if (params.benchmark && params.benchmark.weights && Object.keys(params.benchmark.weights).length) {
      const benchW = normalizeWeights(params.benchmark.weights);
      benchLabel = params.benchmark.label || "基准对照";
      const benchSim = simulatePortfolio(dates, aligned, benchW, {
        ...simOpts,
        rebalance: params.benchmark.rebalance || "none",
      });
      nav100.benchmark = benchSim.nav100;
      drawdown.benchmark = calcDrawdownSeries(benchSim.nav100);
      wealth.benchmark = benchSim.wealth;
      metrics.benchmark = calcMetrics(dates, benchSim.nav100, {
        ...mOpts,
        wealth: benchSim.wealth,
        invested: benchSim.invested,
        cashflows: benchSim.cashflows,
      });
      benchRc = calcRiskContribution(aligned, benchW);
      benchWeightsPct = {};
      for (const [k, v] of Object.entries(benchW)) benchWeightsPct[k] = roundTo(v * 100.0, 1);
    }

    const corrKeys = [];
    const pushUnique = (k) => {
      if (aligned[k] && !corrKeys.includes(k)) corrKeys.push(k);
    };
    Object.keys(normHeroW).forEach(pushUnique);
    if (params.benchmark && params.benchmark.weights) Object.keys(params.benchmark.weights).forEach(pushUnique);
    const trimmedCorrKeys = corrKeys.slice(0, 7);

    const correlations = calcCorrMatrix(aligned, trimmedCorrKeys);
    const heroRc = calcRiskContribution(aligned, normHeroW);
    const heroWeightsPct = {};
    for (const [k, v] of Object.entries(normHeroW)) heroWeightsPct[k] = roundTo(v * 100.0, 1);

    const rebalBonusPct = roundTo(metrics.hero.return_pct - metrics.hero_bh.return_pct, 2);
    const rebalMddSavedPct = roundTo(Math.abs(metrics.hero_bh.max_drawdown_pct) - Math.abs(metrics.hero.max_drawdown_pct), 2);

    const out = {
      market: marketId,
      currency: mktCfg.currency,
      currency_symbol: mktCfg.currency_symbol,
      source: bundle.sources[marketId],
      disclaimer: bundle.catalog.disclaimer,
      start_date: dates[0],
      end_date: dates[dates.length - 1],
      n_days: dates.length,
      start_clamped: clampInfo.start_clamped,
      requested_start_date: clampInfo.requested_start_date,
      clamped_by: clampInfo.clamped_by,
      dates,
      nav100,
      drawdown,
      wealth,
      invested: heroSim.invested,
      metrics,
      correlations,
      corr_keys: trimmedCorrKeys,
      hero_label: params.heroLabel || "我的组合",
      hero_weights_pct: heroWeightsPct,
      benchmark_label: benchLabel,
      benchmark_weights_pct: benchWeightsPct,
      risk_contribution_pct: { hero: heroRc, benchmark: benchRc },
      rebalance_events: heroSim.rebalance_events,
      rebalance_bonus_pct: rebalBonusPct,
      rebalance_mdd_saved_pct: rebalMddSavedPct,
      params: simOpts,
      assetMetaByKey,
    };
    out.insights = buildCoachInsights(out, assetMetaByKey);
    return out;
  }

  function exportCliConfigJson(result, hideCodes) {
    const compareAssets = Object.keys(result.hero_weights_pct).slice(0, 6);
    const bench = result.benchmark_weights_pct
      ? { label: result.benchmark_label || "基准对照", weights: result.benchmark_weights_pct, rebalance: "none" }
      : undefined;
    const cfg = {
      id: `custom-${result.market}-${result.end_date.replace(/-/g, "")}`,
      title: `${result.hero_label} 回测核验（${result.start_date.slice(0, 4)}–${result.end_date.slice(0, 4)}）`,
      subtitle: `${result.currency} 日线实测 · 起点统一设为 100`,
      market: result.market,
      start_date: result.start_date,
      end_date: result.end_date,
      initial_capital: result.params.initialCapital,
      dca_monthly: result.params.dcaMonthly,
      fee_bps: result.params.feeBps,
      rebalance: result.params.rebalance,
      threshold_pct: result.params.thresholdPct,
      hero_label: result.hero_label,
      weights: result.hero_weights_pct,
      compare_assets: compareAssets,
      show_codes_in_wechat: !hideCodes,
    };
    if (bench) cfg.benchmark = bench;
    return JSON.stringify(cfg, null, 2);
  }

  function exportMarkdownReport(result, hideCodes) {
    const meta = result.assetMetaByKey;
    const rebalMap = {
      none: "不调仓",
      monthly: "按月再平衡",
      quarterly: "按季再平衡",
      yearly: "按年再平衡",
      threshold: `偏离${result.params.thresholdPct}%阈值再平衡`,
    };
    const wText = Object.entries(result.hero_weights_pct)
      .map(([k, p]) => `${meta[k].label}${hideCodes ? "" : `(${meta[k].code})`} ${p.toFixed(1)}%`)
      .join(" / ");
    const lines = [
      `# ${result.hero_label} · 资产配置回测核验表`,
      "",
      `- **回测区间**：\`${result.start_date}\` → \`${result.end_date}\`（${result.n_days} 个交易日）`,
      `- **计价货币**：\`${result.currency}\`｜**再平衡**：${rebalMap[result.params.rebalance] || result.params.rebalance}｜**调仓摩擦**：\`${result.params.feeBps}\` bps`,
      `- **组合配比**：${wText}`,
    ];
    if (result.start_clamped) {
      const names = (result.clamped_by || []).map((k) => (meta[k] ? meta[k].label : k)).join("、");
      lines.push(`- **起点自动对齐**：所选标的「${names}」上市较晚，起点已从 \`${result.requested_start_date}\` 自动调整为 \`${result.start_date}\`。`);
    }
    if (result.params.dcaMonthly > 0) {
      lines.push(`- **定投设置**：初始 \`${result.currency_symbol}${result.params.initialCapital.toLocaleString()}\` + 每月 \`${result.currency_symbol}${result.params.dcaMonthly.toLocaleString()}\``);
    }
    if (!hideCodes) lines.push(`- **数据源**：${result.source}`);
    lines.push("", "| 标的 / 组合 | 累计收益 | 年化 CAGR | 最大回撤 | 年化波动 | 夏普 | 月胜率 |", "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |");

    const order = ["hero", "hero_bh"];
    if (result.metrics.benchmark) order.push("benchmark");
    for (const k of Object.keys(result.hero_weights_pct)) {
      if (!order.includes(k)) order.push(k);
    }
    for (const k of order) {
      const m = result.metrics[k];
      let name = k === "hero" ? `**${result.hero_label}**` : k === "hero_bh" ? `${result.hero_label}(不调仓)` : k === "benchmark" ? result.benchmark_label : meta[k].label;
      if (!hideCodes && meta[k]) name += ` (\`${meta[k].code}\`)`;
      lines.push(`| ${name} | \`${m.return_pct >= 0 ? "+" : ""}${m.return_pct.toFixed(2)}%\` | \`${m.cagr_pct >= 0 ? "+" : ""}${m.cagr_pct.toFixed(2)}%\` | \`${m.max_drawdown_pct.toFixed(2)}%\` | \`${m.annual_vol_pct.toFixed(2)}%\` | \`${m.sharpe.toFixed(2)}\` | \`${m.win_month_pct.toFixed(1)}%\` |`);
    }
    lines.push(
      "",
      `> ${result.disclaimer}`,
      "> 出处：80号慢巴士（未经授权禁止商用，非商用引用请注明出处；数据与工具可能存在误差，风险自担）",
      ""
    );
    return lines.join("\n");
  }

  function exportCsv(result) {
    const cols = ["hero", "hero_bh"];
    if (result.nav100.benchmark) cols.push("benchmark");
    for (const k of Object.keys(result.hero_weights_pct)) {
      if (!cols.includes(k)) cols.push(k);
    }
    const header = ["date"].concat(cols.map((c) => `${c}_nav100`));
    const rows = [header.join(",")];
    for (let i = 0; i < result.dates.length; i++) {
      rows.push([result.dates[i]].concat(cols.map((c) => result.nav100[c][i])).join(","));
    }
    return rows.join("\n") + "\n";
  }

  return {
    sliceWindow,
    normalizeWeights,
    normalize100,
    simulatePortfolio,
    calcXirr,
    calcDrawdownSeries,
    calcCalendarYears,
    calcMetrics,
    calcCorrMatrix,
    calcRiskContribution,
    buildCoachInsights,
    runBacktest,
    exportCliConfigJson,
    exportMarkdownReport,
    exportCsv,
  };
});
