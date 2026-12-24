#!/usr/bin/env python3
"""
Fetch real 2025-2026 daily US market data from Yahoo Finance public chart API
(dividend-adjusted close = USD total-return basis), align on common US trading
dates, simulate portfolios (equal-weight vs balanced quarterly-rebalanced vs
buy-and-hold), and save structured artifacts.

Outputs under videos/v02-us-asset-allocation-2026/data/:
  - market_data_2025_2026.json  (full aligned dates, normalized NAVs, raw closes, rebalance events)
  - summary_metrics.json        (exact metrics for script, audio, charts, zero hand-typed errors)
  - daily_aligned.csv           (audit-friendly flat CSV)
"""

from __future__ import annotations

import csv
import datetime
import json
import math
import statistics
import time
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Keep ETF ticker codes strictly internal (never display on video frames or XHS copy)
ASSET_SPECS = [
    ("sp500", "SPY", "标普500"),
    ("nasdaq100", "QQQ", "纳指100"),
    ("us_div", "SCHD", "美股红利"),
    ("us_short_bond", "SHY", "短期美债"),
    ("us_long_bond", "TLT", "超长美债"),
    ("gold", "GLD", "国际黄金"),
]

EQUAL_WEIGHTS = {
    "sp500": 0.25,
    "nasdaq100": 0.25,
    "gold": 0.25,
    "us_long_bond": 0.25,
}

BALANCED_WEIGHTS = {
    "us_short_bond": 0.50,
    "sp500": 0.15,
    "us_div": 0.15,
    "nasdaq100": 0.10,
    "gold": 0.10,
}

TRADING_DAYS_PER_YEAR = 252.0


def fetch_yahoo_adjclose(symbol: str, start_year: int = 2024, end_year: int = 2026) -> dict[str, float]:
    period1 = int(datetime.datetime(start_year, 12, 20, tzinfo=datetime.timezone.utc).timestamp())
    period2 = int(datetime.datetime(end_year, 12, 26, tzinfo=datetime.timezone.utc).timestamp())
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
        f"?period1={period1}&period2={period2}&interval=1d&events=div%2Csplits"
    )
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"},
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            res = payload["chart"]["result"][0]
            ts = res["timestamp"]
            adj = res["indicators"]["adjclose"][0]["adjclose"]
            series: dict[str, float] = {}
            for t, a in zip(ts, adj):
                if a is None:
                    continue
                d = datetime.datetime.fromtimestamp(t, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
                series[d] = float(a)
            if len(series) < 400:
                raise ValueError(f"{symbol}: insufficient rows ({len(series)})")
            return series
        except Exception as exc:
            last_err = exc
            time.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {symbol}: {last_err}")


def align_window(
    raw: dict[str, dict[str, float]],
    anchor_dates: list[str],
    start_date: str,
    end_date: str,
) -> tuple[list[str], dict[str, list[float]]]:
    dts = [d for d in anchor_dates if start_date <= d <= end_date]
    if not dts:
        raise ValueError(f"No trading dates in [{start_date}, {end_date}]")
    aligned: dict[str, list[float]] = {k: [] for k in raw}
    for d in dts:
        for k, mp in raw.items():
            aligned[k].append(mp[d])
    return dts, aligned


def normalize_100(values: list[float]) -> list[float]:
    base = values[0]
    return [round(v / base * 100.0, 4) for v in values]


def calc_metrics(dates: list[str], values: list[float]) -> dict:
    base, end = values[0], values[-1]
    total_ret = (end / base - 1.0) * 100.0

    peak_val = values[0]
    peak_date = dates[0]
    max_dd = 0.0
    mdd_peak_date = dates[0]
    mdd_peak_val = values[0]
    mdd_trough_date = dates[0]
    mdd_trough_val = values[0]

    hi_val, hi_date = values[0], dates[0]
    lo_val, lo_date = values[0], dates[0]
    rets: list[float] = []

    for i, (dt, val) in enumerate(zip(dates, values)):
        if val > peak_val:
            peak_val = val
            peak_date = dt
        dd = (val / peak_val - 1.0) * 100.0
        if dd < max_dd:
            max_dd = dd
            mdd_peak_date = peak_date
            mdd_peak_val = peak_val
            mdd_trough_date = dt
            mdd_trough_val = val
        if val > hi_val:
            hi_val, hi_date = val, dt
        if val < lo_val:
            lo_val, lo_date = val, dt
        if i > 0:
            rets.append(val / values[i - 1] - 1.0)

    ann_vol = statistics.stdev(rets) * math.sqrt(TRADING_DAYS_PER_YEAR) * 100.0 if len(rets) > 2 else 0.0
    years = max((len(dates) - 1) / TRADING_DAYS_PER_YEAR, 1e-6)
    cagr = ((end / base) ** (1.0 / years) - 1.0) * 100.0

    return {
        "start_date": dates[0],
        "end_date": dates[-1],
        "n_days": len(dates),
        "return_pct": round(total_ret, 2),
        "cagr_pct": round(cagr, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "mdd_peak_date": mdd_peak_date,
        "mdd_peak_nav100": round(mdd_peak_val / base * 100.0, 2),
        "mdd_trough_date": mdd_trough_date,
        "mdd_trough_nav100": round(mdd_trough_val / base * 100.0, 2),
        "annual_vol_pct": round(ann_vol, 2),
        "high_date": hi_date,
        "high_ret_pct": round((hi_val / base - 1.0) * 100.0, 2),
        "low_date": lo_date,
        "low_ret_pct": round((lo_val / base - 1.0) * 100.0, 2),
        "end_nav100": round(end / base * 100.0, 2),
    }


def simulate_portfolio(
    dates: list[str],
    aligned: dict[str, list[float]],
    weights: dict[str, float],
    rebalance_quarterly: bool,
) -> tuple[list[float], list[dict]]:
    if not rebalance_quarterly:
        navs: list[float] = []
        for i in range(len(dates)):
            v = sum(w * (aligned[k][i] / aligned[k][0]) for k, w in weights.items())
            navs.append(round(v * 100.0, 4))
        return navs, []

    holdings = {k: (100.0 * w) / aligned[k][0] for k, w in weights.items()}
    navs = []
    events: list[dict] = []
    prev_q = None
    for i, d in enumerate(dates):
        val = sum(holdings[k] * aligned[k][i] for k in weights)
        navs.append(round(val, 4))
        cur_q = f"{d[:4]}Q{(int(d[5:7]) - 1) // 3 + 1}"
        if prev_q is not None and cur_q != prev_q:
            pre_weights = {k: round((holdings[k] * aligned[k][i]) / val * 100.0, 2) for k in weights}
            events.append({
                "index": i,
                "date": d,
                "quarter": cur_q,
                "nav100": round(val, 2),
                "pre_weights_pct": pre_weights,
            })
            holdings = {k: (val * w) / aligned[k][i] for k, w in weights.items()}
        prev_q = cur_q
    return navs, events


def calc_corr_matrix(aligned: dict[str, list[float]], keys: list[str]) -> dict[str, dict[str, float]]:
    rets = {k: [aligned[k][i] / aligned[k][i - 1] - 1.0 for i in range(1, len(aligned[k]))] for k in keys}
    means = {k: statistics.mean(rets[k]) for k in keys}
    stds = {k: math.sqrt(sum((x - means[k]) ** 2 for x in rets[k])) for k in keys}
    out: dict[str, dict[str, float]] = {}
    for k1 in keys:
        out[k1] = {}
        for k2 in keys:
            cov = sum((x - means[k1]) * (y - means[k2]) for x, y in zip(rets[k1], rets[k2]))
            denom = stds[k1] * stds[k2]
            out[k1][k2] = round(cov / denom, 3) if denom > 0 else 0.0
    return out


def calc_risk_contribution(aligned: dict[str, list[float]], weights: dict[str, float]) -> dict[str, float]:
    """Euler variance risk contribution (%) for initial portfolio weights."""
    keys = list(weights.keys())
    rets = {k: [aligned[k][i] / aligned[k][i - 1] - 1.0 for i in range(1, len(aligned[k]))] for k in keys}
    n = len(rets[keys[0]])
    means = {k: statistics.mean(rets[k]) for k in keys}
    cov: dict[tuple[str, str], float] = {}
    for k1 in keys:
        for k2 in keys:
            cov[(k1, k2)] = sum((x - means[k1]) * (y - means[k2]) for x, y in zip(rets[k1], rets[k2])) / (n - 1)
    marg = {k1: sum(cov[(k1, k2)] * weights[k2] for k2 in keys) for k1 in keys}
    total_var = sum(weights[k] * marg[k] for k in keys)
    return {k: round((weights[k] * marg[k] / total_var) * 100.0, 1) for k in keys}


def build_window(
    raw: dict[str, dict[str, float]],
    anchor_dates: list[str],
    start_date: str,
    end_date: str,
) -> tuple[dict, dict]:
    dts, aligned = align_window(raw, anchor_dates, start_date, end_date)
    navs = {k: normalize_100(aligned[k]) for k in aligned}
    eq_nav, _ = simulate_portfolio(dts, aligned, EQUAL_WEIGHTS, rebalance_quarterly=False)
    bal_q_nav, rebal_events = simulate_portfolio(dts, aligned, BALANCED_WEIGHTS, rebalance_quarterly=True)
    bal_bh_nav, _ = simulate_portfolio(dts, aligned, BALANCED_WEIGHTS, rebalance_quarterly=False)

    navs["equal_25"] = eq_nav
    navs["balanced_q"] = bal_q_nav
    navs["balanced_bh"] = bal_bh_nav

    metrics = {k: calc_metrics(dts, navs[k]) for k in navs}
    corr_keys = [spec[0] for spec in ASSET_SPECS]
    corr = calc_corr_matrix(aligned, corr_keys)
    rc_equal = calc_risk_contribution(aligned, EQUAL_WEIGHTS)
    rc_bal = calc_risk_contribution(aligned, BALANCED_WEIGHTS)

    series_payload = {
        "dates": dts,
        "raw_closes": {k: [round(v, 4) for v in aligned[k]] for k in aligned},
        "nav100": navs,
        "rebalance_events": rebal_events,
    }
    summary_payload = {
        "start_date": dts[0],
        "end_date": dts[-1],
        "n_days": len(dts),
        "metrics": metrics,
        "correlations": corr,
        "risk_contribution_pct": {
            "equal_25": rc_equal,
            "balanced_q": rc_bal,
        },
        "rebalance_events": rebal_events,
    }
    return series_payload, summary_payload


def main() -> None:
    print("Fetching daily dividend-adjusted closes from Yahoo Finance...")
    raw: dict[str, dict[str, float]] = {}
    for key, sym, label in ASSET_SPECS:
        s = fetch_yahoo_adjclose(sym)
        raw[key] = s
        print(f"  OK {label} ({sym}): {len(s)} days [{min(s)} -> {max(s)}]")
        time.sleep(0.15)

    anchor_dates = sorted(set.intersection(*(set(v.keys()) for v in raw.values())))
    d24_end = [d for d in anchor_dates if d <= "2024-12-31"][-1]
    d25_end = [d for d in anchor_dates if d <= "2025-12-31"][-1]
    end_date = anchor_dates[-1]

    y2025_series, y2025_summary = build_window(raw, anchor_dates, d24_end, d25_end)
    y2026_series, y2026_summary = build_window(raw, anchor_dates, d25_end, end_date)
    y2_series, y2_summary = build_window(raw, anchor_dates, d24_end, end_date)

    market_out = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "Yahoo Finance public daily chart API (dividend-adjusted close, USD total return)",
        "asset_labels": {k: label for k, _, label in ASSET_SPECS},
        "asset_codes_internal": {k: sym for k, sym, _ in ASSET_SPECS},
        "portfolios": {
            "equal_25": {"label": "等权伪分散(25%×4)", "weights": EQUAL_WEIGHTS, "rebalance": "none"},
            "balanced_q": {"label": "均衡组合(季调)", "weights": BALANCED_WEIGHTS, "rebalance": "quarterly"},
            "balanced_bh": {"label": "均衡组合(不调)", "weights": BALANCED_WEIGHTS, "rebalance": "none"},
        },
        "y2026": y2026_series,
        "y2025_2026": y2_series,
    }
    summary_out = {
        "generated_at": market_out["generated_at"],
        "end_date": end_date,
        "asset_labels": market_out["asset_labels"],
        "portfolios": market_out["portfolios"],
        "y2025": y2025_summary["metrics"],
        "y2026": y2026_summary,
        "y2025_2026": y2_summary,
    }

    (DATA_DIR / "market_data_2025_2026.json").write_text(
        json.dumps(market_out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (DATA_DIR / "summary_metrics.json").write_text(
        json.dumps(summary_out, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    csv_path = DATA_DIR / "daily_aligned.csv"
    cols = [spec[0] for spec in ASSET_SPECS] + ["equal_25", "balanced_q", "balanced_bh"]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date"] + [f"{c}_nav100" for c in cols])
        for i, d in enumerate(y2_series["dates"]):
            w.writerow([d] + [y2_series["nav100"][c][i] for c in cols])

    print(f"\nSaved data to {DATA_DIR} (anchors: {d24_end}, {d25_end}, {end_date})")
    print(f"\n=== 2025 FULL YEAR ({d24_end} -> {d25_end}) ===")
    for k in cols:
        m = y2025_summary["metrics"][k]
        print(f"  {k:14s}: Ret={m['return_pct']:+6.2f}% | MDD={m['max_drawdown_pct']:+6.2f}% | Vol={m['annual_vol_pct']:5.2f}%")

    print(f"\n=== 2026 YTD ({d25_end} -> {end_date}) ===")
    for k in cols:
        m = y2026_summary["metrics"][k]
        print(
            f"  {k:14s}: Ret={m['return_pct']:+6.2f}% | MDD={m['max_drawdown_pct']:+6.2f}% | "
            f"Vol={m['annual_vol_pct']:5.2f}% | Hi={m['high_ret_pct']:+6.2f}%({m['high_date']}) | "
            f"Lo={m['low_ret_pct']:+6.2f}%({m['low_date']})"
        )
    print("  Risk contrib equal_25 (%):", y2026_summary["risk_contribution_pct"]["equal_25"])
    print("  Risk contrib balanced_q (%):", y2026_summary["risk_contribution_pct"]["balanced_q"])

    print(f"\n=== 2025-2026 TWO-YEAR CYCLE ({d24_end} -> {end_date}) ===")
    for k in cols:
        m = y2_summary["metrics"][k]
        print(f"  {k:14s}: Ret={m['return_pct']:+6.2f}% | MDD={m['max_drawdown_pct']:+6.2f}% | Vol={m['annual_vol_pct']:5.2f}%")
    print("  Quarterly rebalance dates (2Y):", [e["date"] for e in y2_summary["rebalance_events"]])
    print("  Correlations (2026, sp500 vs):", y2026_summary["correlations"]["sp500"])
    print("  Correlations (2Y, sp500 vs):", y2_summary["correlations"]["sp500"])


if __name__ == "__main__":
    main()
