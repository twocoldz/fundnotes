#!/usr/bin/env python3
"""
Unified pure-stdlib backtest engine & market data fetcher for「80号慢巴士」(fundnotes).

Zero external dependencies (Python 3.12 stdlib only).
Exact mathematical parity with `tools/backtest/engine.js`.
"""

from __future__ import annotations

import csv
import datetime
import io
import json
import math
import statistics
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CATALOG_PATH = REPO_ROOT / "tools" / "backtest" / "catalog.json"
DEFAULT_DATA_DIR = REPO_ROOT / "tools" / "backtest" / "data"
DEFAULT_BUNDLE_JSON = DEFAULT_DATA_DIR / "market_bundle.json"
DEFAULT_BUNDLE_JS = DEFAULT_DATA_DIR / "market_bundle.js"

USER_AGENT = "Mozilla/5.0"


def load_catalog(catalog_path: Path = DEFAULT_CATALOG_PATH) -> dict[str, Any]:
    return json.loads(catalog_path.read_text(encoding="utf-8"))


def load_bundle(bundle_path: Path = DEFAULT_BUNDLE_JSON) -> dict[str, Any]:
    return json.loads(bundle_path.read_text(encoding="utf-8"))


def _date_chunks_2y(start_date: str, today_year: int | None = None) -> list[tuple[str, str]]:
    """Build <=2-year chunks ending with empty end_date so Tencent returns latest bar."""
    if today_year is None:
        today_year = datetime.datetime.now(datetime.timezone.utc).year
    start_year = int(start_date[:4])
    chunks: list[tuple[str, str]] = []
    cur_start = start_date
    cur_y = start_year
    while cur_y <= today_year:
        chunk_end_y = cur_y + 2 if cur_y == start_year and start_date[5:] >= "10-01" else cur_y + 1
        if chunk_end_y >= today_year:
            chunks.append((cur_start, ""))
            break
        chunks.append((cur_start, f"{chunk_end_y}-12-31"))
        cur_y = chunk_end_y + 1
        cur_start = f"{cur_y}-01-01"
    if not chunks:
        chunks.append((start_date, ""))
    return chunks


def fetch_gtimg_stitched(code: str, start_date: str = "2021-12-20", min_rows: int = 200) -> dict[str, float]:
    """Fetch full multi-year daily qfq close series from Tencent Finance without hitting the 640-bar cap."""
    chunks = _date_chunks_2y(start_date)
    merged: dict[str, float] = {}
    for s_dt, e_dt in chunks:
        url = f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,{s_dt},{e_dt},640,qfq"
        last_err: Exception | None = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                node = payload.get("data", {}).get(code, {})
                klines = node.get("qfqday") or node.get("day") or []
                for row in klines:
                    if len(row) >= 3:
                        val = float(row[2])
                        if math.isfinite(val) and val > 0:
                            merged[str(row[0])] = val
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                time.sleep(0.8 * (attempt + 1))
        if last_err is not None:
            raise RuntimeError(f"Failed to fetch Tencent {code} [{s_dt}..{e_dt}]: {last_err}")
        time.sleep(0.08)

    if len(merged) < min_rows:
        raise ValueError(f"Tencent {code}: insufficient rows ({len(merged)} < {min_rows})")
    return merged


def fetch_yahoo_adjclose(symbol: str, start_date: str = "2021-12-20", min_rows: int = 30) -> dict[str, float]:
    """Fetch dividend/split-adjusted daily close series from Yahoo Finance public chart API."""
    y, m, d = (int(x) for x in start_date.split("-"))
    period1 = int(datetime.datetime(y, m, d, tzinfo=datetime.timezone.utc).timestamp())
    period2 = int((datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=2)).timestamp())
    encoded = urllib.parse.quote(symbol, safe="")
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}"
        f"?period1={period1}&period2={period2}&interval=1d&events=div%2Csplits"
    )
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            res = payload["chart"]["result"][0]
            ts = res["timestamp"]
            adj_nodes = res["indicators"].get("adjclose") or []
            adj = adj_nodes[0].get("adjclose") if adj_nodes else [None] * len(ts)
            quote_nodes = res["indicators"].get("quote") or []
            cls = quote_nodes[0].get("close") if quote_nodes else [None] * len(ts)
            series: dict[str, float] = {}
            for t, a, c in zip(ts, adj, cls):
                raw_v = a if a is not None else c
                if raw_v is None:
                    continue
                val = float(raw_v)
                if math.isfinite(val) and val > 0:
                    dt_str = datetime.datetime.fromtimestamp(t, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
                    series[dt_str] = val
            if len(series) < min_rows:
                raise ValueError(f"Yahoo {symbol}: insufficient rows ({len(series)} < {min_rows})")
            return series
        except Exception as exc:
            last_err = exc
            time.sleep(0.8 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch Yahoo {symbol}: {last_err}")


def fetch_asset_series(source: str, code: str, start_date: str = "2021-12-20", min_rows: int = 30) -> dict[str, float]:
    if source == "gtimg":
        return fetch_gtimg_stitched(code, start_date=start_date, min_rows=min_rows)
    if source == "yahoo":
        return fetch_yahoo_adjclose(code, start_date=start_date, min_rows=min_rows)
    raise ValueError(f"Unsupported data source: {source}")


def _align_forward_fill(
    raw: dict[str, dict[str, float]],
    anchor_dates: list[str],
    trim_anchor: str,
) -> tuple[list[str], dict[str, list[float | None]], dict[str, str]]:
    """Align series onto anchor_dates, emitting None before a late-listed asset's inception."""
    prior_anchors = [d for d in anchor_dates if d <= trim_anchor]
    start_dt = prior_anchors[-1] if prior_anchors else anchor_dates[0]
    dts = [d for d in anchor_dates if d >= start_dt]
    aligned: dict[str, list[float | None]] = {k: [] for k in raw}
    inception_dates: dict[str, str] = {}
    sorted_maps = {k: sorted(mp.items()) for k, mp in raw.items()}
    ptrs = {k: 0 for k in raw}
    last_val: dict[str, float | None] = {k: None for k in raw}

    for d in dts:
        for k, pairs in sorted_maps.items():
            pi = ptrs[k]
            while pi < len(pairs) and pairs[pi][0] <= d:
                last_val[k] = pairs[pi][1]
                pi += 1
            ptrs[k] = pi
            v = last_val[k]
            if v is not None:
                if k not in inception_dates:
                    inception_dates[k] = d
                aligned[k].append(round(v, 4))
            else:
                aligned[k].append(None)

    return dts, aligned, inception_dates


def _align_intersection(
    raw: dict[str, dict[str, float]],
    trim_anchor: str,
) -> tuple[list[str], dict[str, list[float]]]:
    common = sorted(set.intersection(*(set(v.keys()) for v in raw.values())))
    if not common:
        raise ValueError("No common trading dates across assets")
    prior_anchors = [d for d in common if d <= trim_anchor]
    start_dt = prior_anchors[-1] if prior_anchors else common[0]
    dts = [d for d in common if d >= start_dt]
    aligned = {k: [round(mp[d], 4) for d in dts] for k, mp in raw.items()}
    return dts, aligned


def sync_market_bundle(
    catalog_path: Path = DEFAULT_CATALOG_PATH,
    json_out: Path = DEFAULT_BUNDLE_JSON,
    js_out: Path = DEFAULT_BUNDLE_JS,
    verbose: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Fetch all catalog assets and save compact JSON + file://-compatible JS bundle (skips rewrite if unchanged)."""
    catalog = load_catalog(catalog_path)
    start_fetch = catalog.get("default_start_fetch", "2021-12-20")
    trim_anchor = catalog.get("default_trim_anchor", "2021-12-31")

    bundle: dict[str, Any] = {
        "version": 1,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sources": {
            "cn": "Yahoo Finance public daily chart API (dividend-adjusted ETFs/indices, CNY/HKD)",
            "us": "Yahoo Finance public daily chart API (dividend-adjusted close, USD)",
        },
        "catalog": catalog,
        "markets": {},
    }

    for market_id, mkt in catalog["markets"].items():
        if verbose:
            print(f"\n[sync] Market={market_id} ({len(mkt['assets'])} assets)")
        raw: dict[str, dict[str, float]] = {}
        for asset in mkt["assets"]:
            key = asset["key"]
            code = asset["code"]
            source = asset["source"]
            series = fetch_asset_series(source, code, start_date=start_fetch)
            min_dt = asset.get("min_date")
            if min_dt:
                series = {d: v for d, v in series.items() if d >= min_dt}
            raw[key] = series
            if verbose:
                print(
                    f"  OK {key:14s} {code:10s} rows={len(series):4d} [{min(series)} -> {max(series)}] {asset['label']}"
                )
            time.sleep(0.15)

        if mkt.get("anchor") == "intersection":
            dts, aligned = _align_intersection(raw, trim_anchor)
            inception_dates = {k: dts[0] for k in aligned}
        else:
            anchor_key = mkt["anchor"]
            anchor_dates = sorted(raw[anchor_key].keys())
            dts, aligned, inception_dates = _align_forward_fill(raw, anchor_dates, trim_anchor)

        bundle["markets"][market_id] = {
            "start_date": dts[0],
            "end_date": dts[-1],
            "n_days": len(dts),
            "dates": dts,
            "inception_dates": inception_dates,
            "series": aligned,
        }

    def _markets_equal_tol(old_m: dict[str, Any], new_m: dict[str, Any], rel_tol: float = 1e-4) -> bool:
        if set(old_m.keys()) != set(new_m.keys()):
            return False
        for mid, nm in new_m.items():
            om = old_m[mid]
            if (
                om.get("start_date") != nm.get("start_date")
                or om.get("end_date") != nm.get("end_date")
                or om.get("dates") != nm.get("dates")
                or om.get("inception_dates") != nm.get("inception_dates")
            ):
                return False
            os_map, ns_map = om.get("series", {}), nm.get("series", {})
            if set(os_map.keys()) != set(ns_map.keys()):
                return False
            for k, nvals in ns_map.items():
                ovals = os_map[k]
                if len(ovals) != len(nvals):
                    return False
                for a, b in zip(ovals, nvals):
                    if (a is None) != (b is None):
                        return False
                    if a is not None and b is not None:
                        if abs(a - b) / max(abs(b), 1e-9) > rel_tol:
                            return False
        return True

    if not force and json_out.exists() and js_out.exists():
        try:
            existing = json.loads(json_out.read_text(encoding="utf-8"))
            if (
                existing.get("catalog") == bundle["catalog"]
                and existing.get("sources") == bundle["sources"]
                and _markets_equal_tol(existing.get("markets", {}), bundle["markets"])
            ):
                if verbose:
                    print("\n[sync] No market data or catalog changes detected; skipped rewrite.")
                return existing
        except Exception:
            pass

    json_out.parent.mkdir(parents=True, exist_ok=True)
    compact_json = json.dumps(bundle, ensure_ascii=False, separators=(",", ":"))
    json_out.write_text(compact_json, encoding="utf-8")

    js_payload = (
        "/* Auto-generated by scripts/backtest_tool.py sync-data; do not edit manually. */\n"
        f"(function(g){{var d={compact_json};g.FUNDNOTES_MARKET_BUNDLE=d;"
        "if(typeof module!=='undefined'&&module.exports){module.exports=d;}})"
        "(typeof window!=='undefined'?window:globalThis);\n"
    )
    js_out.write_text(js_payload, encoding="utf-8")
    if verbose:
        kb = len(compact_json.encode("utf-8")) / 1024.0
        print(f"\n[sync] Wrote {json_out} ({kb:.1f} KB) and {js_out}")
    return bundle


def slice_window(
    dates: list[str],
    series_map: dict[str, list[float | None]],
    start_date: str | None,
    end_date: str | None,
    required_keys: list[str] | None = None,
) -> tuple[list[str], dict[str, list[float]], dict[str, Any]]:
    """Slice dates/series to [effective_start, end_anchor], clamping only on required_keys."""
    if not dates:
        raise ValueError("Empty dates array")
    if not start_date or start_date == "earliest":
        i0 = 0
    else:
        prior = [i for i, d in enumerate(dates) if d <= start_date]
        if prior:
            i0 = prior[-1]
        else:
            after = [i for i, d in enumerate(dates) if d >= start_date]
            i0 = after[0] if after else 0

    if not end_date or end_date == "latest":
        i1 = len(dates) - 1
    else:
        prior_end = [i for i, d in enumerate(dates) if d <= end_date]
        if not prior_end:
            raise ValueError(f"No trading date on/before end_date={end_date}")
        i1 = prior_end[-1]

    req = list(required_keys) if required_keys else list(series_map.keys())
    first_idx: dict[str, int] = {}
    for k in req:
        if k not in series_map:
            raise KeyError(f"Required asset '{k}' missing from series_map")
        vals = series_map[k]
        idx = next((i for i, v in enumerate(vals) if v is not None), None)
        if idx is None:
            raise ValueError(f"Required asset '{k}' has no valid price data")
        first_idx[k] = idx

    eff_i0 = max([i0] + [first_idx[k] for k in req])
    if eff_i0 > i1 or i1 - eff_i0 + 1 < 10:
        eff_dt = dates[min(eff_i0, len(dates) - 1)]
        raise ValueError(f"Window [{eff_dt} -> {dates[i1]}] has fewer than 10 trading days")

    start_clamped = eff_i0 > i0
    clamped_by = [k for k in req if first_idx[k] == eff_i0] if start_clamped else []
    clamp_info: dict[str, Any] = {
        "start_clamped": start_clamped,
        "requested_start_date": dates[i0],
        "effective_start_date": dates[eff_i0],
        "clamped_by": clamped_by,
    }

    dts = dates[eff_i0 : i1 + 1]
    sliced: dict[str, list[float]] = {}
    for k, vals in series_map.items():
        seg = vals[eff_i0 : i1 + 1]
        if all(v is not None for v in seg):
            sliced[k] = [float(v) for v in seg if v is not None]
    return dts, sliced, clamp_info


def normalize_weights(weights: dict[str, float]) -> dict[str, float]:
    clean = {k: float(v) for k, v in weights.items() if float(v) > 0}
    total = sum(clean.values())
    if total <= 0:
        raise ValueError("Portfolio weights must sum to a positive number")
    return {k: v / total for k, v in clean.items()}


def normalize_100(values: list[float]) -> list[float]:
    base = values[0]
    return [round(v / base * 100.0, 4) for v in values]


def _quarter_key(date_str: str) -> str:
    return f"{date_str[:4]}Q{(int(date_str[5:7]) - 1) // 3 + 1}"


def simulate_portfolio(
    dates: list[str],
    aligned: dict[str, list[float]],
    weights: dict[str, float],
    rebalance: str = "quarterly",
    threshold_pct: float = 5.0,
    fee_bps: float = 0.0,
    initial_capital: float = 100000.0,
    dca_monthly: float = 0.0,
) -> dict[str, Any]:
    """Simulate unit TWR NAV (base 100) and actual wealth (supporting Lump Sum and Monthly DCA)."""
    w = normalize_weights(weights)
    keys = list(w.keys())
    for k in keys:
        if k not in aligned:
            raise KeyError(f"Asset '{k}' missing from aligned series")

    if rebalance not in {"none", "monthly", "quarterly", "yearly", "threshold"}:
        raise ValueError(f"Unsupported rebalance mode: {rebalance}")

    n = len(dates)
    init_cap = max(0.0, float(initial_capital))
    dca_amt = max(0.0, float(dca_monthly))
    fee_rate = max(0.0, float(fee_bps)) / 10000.0
    if init_cap == 0.0 and dca_amt == 0.0:
        init_cap = 100000.0

    day0_cap = init_cap if init_cap > 0.0 else dca_amt
    twr_units = {k: (100.0 * w[k]) / aligned[k][0] for k in keys}
    units = {k: (day0_cap * w[k]) / aligned[k][0] for k in keys}
    invested = day0_cap
    cashflows: list[tuple[str, float]] = [(dates[0], -day0_cap)]

    nav100: list[float] = [100.0]
    wealth: list[float] = [round(day0_cap, 2)]
    invested_series: list[float] = [round(invested, 2)]
    events: list[dict[str, Any]] = []

    prev_ym = dates[0][:7]
    prev_q = _quarter_key(dates[0])
    prev_y = dates[0][:4]

    for i in range(1, n):
        d = dates[i]
        cur_ym = d[:7]
        cur_q = _quarter_key(d)
        cur_y = d[:4]

        twr_val = sum(twr_units[k] * aligned[k][i] for k in keys)
        wealth_val = sum(units[k] * aligned[k][i] for k in keys)

        # Monthly DCA on first trading day of each new calendar month
        if dca_amt > 0.0 and cur_ym != prev_ym:
            for k in keys:
                units[k] += (dca_amt * w[k]) / aligned[k][i]
            invested += dca_amt
            wealth_val += dca_amt
            cashflows.append((d, -dca_amt))

        triggered = False
        ev_label = ""
        if rebalance == "monthly" and cur_ym != prev_ym:
            triggered = True
            ev_label = cur_ym
        elif rebalance == "quarterly" and cur_q != prev_q:
            triggered = True
            ev_label = cur_q
        elif rebalance == "yearly" and cur_y != prev_y:
            triggered = True
            ev_label = cur_y
        elif rebalance == "threshold":
            max_drift_pct = max(
                abs((twr_units[k] * aligned[k][i]) / twr_val - w[k]) * 100.0 for k in keys
            )
            if max_drift_pct >= float(threshold_pct):
                triggered = True
                ev_label = f"偏离{max_drift_pct:.1f}%"

        if triggered:
            pre_w = {k: (twr_units[k] * aligned[k][i]) / twr_val for k in keys}
            pre_weights_pct = {k: round(pre_w[k] * 100.0, 2) for k in keys}
            one_way_turnover = 0.5 * sum(abs(pre_w[k] - w[k]) for k in keys)
            twr_after = twr_val * (1.0 - one_way_turnover * fee_rate)
            twr_units = {k: (twr_after * w[k]) / aligned[k][i] for k in keys}
            twr_val = twr_after

            w_pre = {k: (units[k] * aligned[k][i]) / wealth_val for k in keys}
            w_turnover = 0.5 * sum(abs(w_pre[k] - w[k]) for k in keys)
            wealth_after = wealth_val * (1.0 - w_turnover * fee_rate)
            units = {k: (wealth_after * w[k]) / aligned[k][i] for k in keys}
            wealth_val = wealth_after

            events.append({
                "index": i,
                "date": d,
                "label": ev_label,
                "quarter": cur_q,
                "nav100": round(twr_val, 2),
                "pre_weights_pct": pre_weights_pct,
                "turnover_pct": round(one_way_turnover * 100.0, 2),
            })

        nav100.append(round(twr_val, 4))
        wealth.append(round(wealth_val, 2))
        invested_series.append(round(invested, 2))
        prev_ym = cur_ym
        prev_q = cur_q
        prev_y = cur_y

    cashflows_end = cashflows + [(dates[-1], wealth[-1])]
    return {
        "nav100": nav100,
        "wealth": wealth,
        "invested": invested_series,
        "cashflows": cashflows_end,
        "rebalance_events": events,
    }


def _parse_date(date_str: str) -> datetime.date:
    y, m, d = (int(x) for x in date_str.split("-"))
    return datetime.date(y, m, d)


def calc_xirr(cashflows: list[tuple[str, float]]) -> float | None:
    """Annualized money-weighted return (%) using real calendar days / 365.0."""
    if len(cashflows) < 2:
        return None
    has_pos = any(a > 0 for _, a in cashflows)
    has_neg = any(a < 0 for _, a in cashflows)
    if not (has_pos and has_neg):
        return None

    d0 = _parse_date(cashflows[0][0])
    pts = [((_parse_date(d) - d0).days / 365.0, float(amt)) for d, amt in cashflows]
    if pts[-1][0] <= 0:
        return None

    def npv(r: float) -> float:
        base = 1.0 + r
        if base <= 0:
            return float("inf")
        return sum(a / (base ** t) for t, a in pts)

    def dnpv(r: float) -> float:
        base = 1.0 + r
        if base <= 0:
            return float("inf")
        return sum(-t * a / (base ** (t + 1.0)) for t, a in pts)

    # Newton-Raphson first
    rate = 0.08
    for _ in range(60):
        f = npv(rate)
        df = dnpv(rate)
        if not math.isfinite(f) or not math.isfinite(df) or abs(df) < 1e-12:
            break
        nxt = rate - f / df
        if nxt <= -0.999 or nxt > 50.0:
            break
        if abs(nxt - rate) < 1e-9:
            return round(nxt * 100.0, 2)
        rate = nxt

    # Bisection fallback
    lo, hi = -0.99, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    if not (math.isfinite(f_lo) and math.isfinite(f_hi)) or f_lo * f_hi > 0:
        return None
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        f_mid = npv(mid)
        if abs(f_mid) < 1e-8 or abs(hi - lo) < 1e-9:
            return round(mid * 100.0, 2)
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return round(0.5 * (lo + hi) * 100.0, 2)


def calc_drawdown_series(values: list[float]) -> list[float]:
    peak = values[0]
    dds: list[float] = []
    for v in values:
        if v > peak:
            peak = v
        dds.append(round((v / peak - 1.0) * 100.0, 2))
    return dds


def calc_calendar_years(dates: list[str], values: list[float]) -> list[dict[str, Any]]:
    by_year: dict[str, list[int]] = {}
    for i, d in enumerate(dates):
        by_year.setdefault(d[:4], []).append(i)
    years = sorted(by_year.keys())
    out: list[dict[str, Any]] = []
    prev_end_idx: int | None = None
    for y in years:
        idxs = by_year[y]
        start_idx = prev_end_idx if prev_end_idx is not None else idxs[0]
        end_idx = idxs[-1]
        if end_idx > start_idx:
            slice_vals = values[start_idx : end_idx + 1]
            ret_pct = (slice_vals[-1] / slice_vals[0] - 1.0) * 100.0
            dd_min = min(calc_drawdown_series(slice_vals))
            out.append({
                "year": y,
                "return_pct": round(ret_pct, 2),
                "max_drawdown_pct": round(dd_min, 2),
                "n_days": len(idxs),
            })
        prev_end_idx = end_idx
    return out


def calc_metrics(
    dates: list[str],
    values: list[float],
    cagr_days: int = 242,
    vol_days: int = 252,
    risk_free_pct: float = 1.5,
    wealth: list[float] | None = None,
    invested: list[float] | None = None,
    cashflows: list[tuple[str, float]] | None = None,
) -> dict[str, Any]:
    base, end = values[0], values[-1]
    total_ret = (end / base - 1.0) * 100.0

    peak_val = values[0]
    peak_date = dates[0]
    max_dd = 0.0
    mdd_peak_date = dates[0]
    mdd_peak_val = values[0]
    mdd_trough_date = dates[0]
    mdd_trough_val = values[0]
    mdd_trough_idx = 0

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
            mdd_trough_idx = i
        if val > hi_val:
            hi_val, hi_date = val, dt
        if val < lo_val:
            lo_val, lo_date = val, dt
        if i > 0:
            rets.append(val / values[i - 1] - 1.0)

    recovery_days: int | None = None
    if max_dd < 0.0:
        for j in range(mdd_trough_idx + 1, len(values)):
            if values[j] >= mdd_peak_val - 1e-12:
                recovery_days = j - mdd_trough_idx
                break
    else:
        recovery_days = 0

    ann_vol = statistics.stdev(rets) * math.sqrt(vol_days) * 100.0 if len(rets) > 2 else 0.0
    years = max((len(dates) - 1) / float(cagr_days), 1e-6)
    cagr = ((end / base) ** (1.0 / years) - 1.0) * 100.0
    sharpe = (cagr - risk_free_pct) / ann_vol if ann_vol > 1e-6 else 0.0
    calmar = cagr / abs(max_dd) if abs(max_dd) > 1e-6 else 0.0

    # Monthly win rate
    month_end_indices: list[int] = []
    for i in range(len(dates)):
        if i == len(dates) - 1 or dates[i][:7] != dates[i + 1][:7]:
            month_end_indices.append(i)
    monthly_rets: list[float] = []
    prev_val = values[0]
    for idx in month_end_indices:
        if idx == 0:
            prev_val = values[0]
            continue
        monthly_rets.append(values[idx] / prev_val - 1.0)
        prev_val = values[idx]
    win_month_pct = (
        round(sum(1 for r in monthly_rets if r > 0.0) / len(monthly_rets) * 100.0, 1)
        if monthly_rets
        else 0.0
    )

    out: dict[str, Any] = {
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
        "mdd_recovery_days": recovery_days,
        "annual_vol_pct": round(ann_vol, 2),
        "sharpe": round(sharpe, 2),
        "calmar": round(calmar, 2),
        "win_month_pct": win_month_pct,
        "high_date": hi_date,
        "high_ret_pct": round((hi_val / base - 1.0) * 100.0, 2),
        "low_date": lo_date,
        "low_ret_pct": round((lo_val / base - 1.0) * 100.0, 2),
        "end_nav100": round(end / base * 100.0, 2),
        "calendar_years": calc_calendar_years(dates, values),
    }

    if wealth is not None and invested is not None and wealth and invested:
        total_inv = invested[-1]
        end_w = wealth[-1]
        profit = end_w - total_inv
        out["total_invested"] = round(total_inv, 2)
        out["end_wealth"] = round(end_w, 2)
        out["total_profit"] = round(profit, 2)
        out["profit_pct"] = round((profit / total_inv) * 100.0, 2) if total_inv > 0 else 0.0
        out["xirr_pct"] = calc_xirr(cashflows) if cashflows else round(cagr, 2)

    return out


def calc_corr_matrix(aligned: dict[str, list[float]], keys: list[str]) -> dict[str, dict[str, float]]:
    rets = {
        k: [aligned[k][i] / aligned[k][i - 1] - 1.0 for i in range(1, len(aligned[k]))]
        for k in keys
    }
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
    w = normalize_weights(weights)
    keys = list(w.keys())
    rets = {
        k: [aligned[k][i] / aligned[k][i - 1] - 1.0 for i in range(1, len(aligned[k]))]
        for k in keys
    }
    n = len(rets[keys[0]])
    if n < 3:
        return {k: round(w[k] * 100.0, 1) for k in keys}
    means = {k: statistics.mean(rets[k]) for k in keys}
    cov: dict[tuple[str, str], float] = {}
    for k1 in keys:
        for k2 in keys:
            cov[(k1, k2)] = sum((x - means[k1]) * (y - means[k2]) for x, y in zip(rets[k1], rets[k2])) / (n - 1)
    marg = {k1: sum(cov[(k1, k2)] * w[k2] for k2 in keys) for k1 in keys}
    total_var = sum(w[k] * marg[k] for k in keys)
    if total_var <= 0:
        return {k: 0.0 for k in keys}
    return {k: round((w[k] * marg[k] / total_var) * 100.0, 1) for k in keys}


def _evaluate_window(
    dates: list[str],
    series_map: dict[str, list[float]],
    asset_meta: dict[str, dict[str, Any]],
    hero_weights: dict[str, float],
    rebalance: str,
    threshold_pct: float,
    fee_bps: float,
    initial_capital: float,
    dca_monthly: float,
    bench_cfg: dict[str, Any] | None,
    compare_keys: list[str],
    cagr_days: int,
    vol_days: int,
    risk_free_pct: float,
    start_date: str | None,
    end_date: str | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    required_keys = list(hero_weights.keys()) + (list(bench_cfg["weights"].keys()) if bench_cfg and bench_cfg.get("weights") else [])
    dts, aligned, clamp_info = slice_window(dates, series_map, start_date, end_date, required_keys=required_keys)
    norm_hero_w = normalize_weights(hero_weights)

    hero_sim = simulate_portfolio(
        dts, aligned, norm_hero_w,
        rebalance=rebalance, threshold_pct=threshold_pct,
        fee_bps=fee_bps, initial_capital=initial_capital, dca_monthly=dca_monthly,
    )
    bh_sim = simulate_portfolio(
        dts, aligned, norm_hero_w,
        rebalance="none", threshold_pct=threshold_pct,
        fee_bps=fee_bps, initial_capital=initial_capital, dca_monthly=dca_monthly,
    )

    navs: dict[str, list[float]] = {}
    metrics: dict[str, dict[str, Any]] = {}
    for k in aligned:
        navs[k] = normalize_100(aligned[k])
        metrics[k] = calc_metrics(dts, navs[k], cagr_days=cagr_days, vol_days=vol_days, risk_free_pct=risk_free_pct)

    navs["hero"] = hero_sim["nav100"]
    metrics["hero"] = calc_metrics(
        dts, hero_sim["nav100"],
        cagr_days=cagr_days, vol_days=vol_days, risk_free_pct=risk_free_pct,
        wealth=hero_sim["wealth"], invested=hero_sim["invested"], cashflows=hero_sim["cashflows"],
    )

    navs["hero_bh"] = bh_sim["nav100"]
    metrics["hero_bh"] = calc_metrics(
        dts, bh_sim["nav100"],
        cagr_days=cagr_days, vol_days=vol_days, risk_free_pct=risk_free_pct,
        wealth=bh_sim["wealth"], invested=bh_sim["invested"], cashflows=bh_sim["cashflows"],
    )

    bench_rc: dict[str, float] | None = None
    bench_weights_pct: dict[str, float] | None = None
    bench_label = ""
    if bench_cfg and bench_cfg.get("weights"):
        bench_w = normalize_weights(bench_cfg["weights"])
        bench_label = str(bench_cfg.get("label") or "基准对照")
        bench_sim = simulate_portfolio(
            dts, aligned, bench_w,
            rebalance=str(bench_cfg.get("rebalance") or "none"),
            threshold_pct=threshold_pct, fee_bps=fee_bps,
            initial_capital=initial_capital, dca_monthly=dca_monthly,
        )
        navs["benchmark"] = bench_sim["nav100"]
        metrics["benchmark"] = calc_metrics(
            dts, bench_sim["nav100"],
            cagr_days=cagr_days, vol_days=vol_days, risk_free_pct=risk_free_pct,
            wealth=bench_sim["wealth"], invested=bench_sim["invested"], cashflows=bench_sim["cashflows"],
        )
        bench_rc = calc_risk_contribution(aligned, bench_w)
        bench_weights_pct = {k: round(v * 100.0, 1) for k, v in bench_w.items()}

    corr_keys: list[str] = []
    for k in list(norm_hero_w.keys()) + compare_keys + (list(bench_cfg["weights"].keys()) if bench_cfg and bench_cfg.get("weights") else []):
        if k in aligned and k not in corr_keys:
            corr_keys.append(k)
    corr_keys = corr_keys[:8]

    corr = calc_corr_matrix(aligned, corr_keys)
    hero_rc = calc_risk_contribution(aligned, norm_hero_w)

    series_payload = {
        "dates": dts,
        "raw_closes": aligned,
        "nav100": navs,
        "wealth": {"hero": hero_sim["wealth"], "hero_bh": bh_sim["wealth"]},
        "invested": hero_sim["invested"],
        "rebalance_events": hero_sim["rebalance_events"],
    }
    if bench_cfg and bench_cfg.get("weights"):
        series_payload["wealth"]["benchmark"] = bench_sim["wealth"]

    rebal_bonus_pct = round(metrics["hero"]["return_pct"] - metrics["hero_bh"]["return_pct"], 2)
    rebal_mdd_saved_pct = round(abs(metrics["hero_bh"]["max_drawdown_pct"]) - abs(metrics["hero"]["max_drawdown_pct"]), 2)

    summary_payload = {
        "start_date": dts[0],
        "end_date": dts[-1],
        "n_days": len(dts),
        "start_clamped": clamp_info["start_clamped"],
        "requested_start_date": clamp_info["requested_start_date"],
        "clamped_by": clamp_info["clamped_by"],
        "metrics": metrics,
        "correlations": corr,
        "corr_keys": corr_keys,
        "hero_weights_pct": {k: round(v * 100.0, 1) for k, v in norm_hero_w.items()},
        "benchmark_label": bench_label,
        "benchmark_weights_pct": bench_weights_pct,
        "risk_contribution_pct": {
            "hero": hero_rc,
            "benchmark": bench_rc,
        },
        "rebalance_events": hero_sim["rebalance_events"],
        "rebalance_bonus_pct": rebal_bonus_pct,
        "rebalance_mdd_saved_pct": rebal_mdd_saved_pct,
    }
    return series_payload, summary_payload


def run_backtest_config(
    config: dict[str, Any],
    bundle: dict[str, Any] | None = None,
    live: bool = False,
) -> dict[str, Any]:
    """Run primary and optional extra windows from a CLI config dictionary."""
    if bundle is None:
        bundle = load_bundle()
    catalog = bundle.get("catalog") or load_catalog()
    market_id = config.get("market", "cn")
    if market_id not in catalog["markets"]:
        raise ValueError(f"Unknown market '{market_id}' (expected one of {list(catalog['markets'])})")

    mkt_cfg = catalog["markets"][market_id]
    asset_meta: dict[str, dict[str, Any]] = {a["key"]: dict(a) for a in mkt_cfg["assets"]}

    # Support optional ad-hoc custom_assets in config
    for ca in config.get("custom_assets", []):
        asset_meta[ca["key"]] = dict(ca)

    hero_weights = {k: float(v) for k, v in config["weights"].items() if float(v) > 0}
    bench_cfg = config.get("benchmark")
    compare_assets = list(config.get("compare_assets") or [])

    needed_keys: list[str] = []
    for k in list(hero_weights.keys()) + compare_assets + (list(bench_cfg["weights"].keys()) if bench_cfg and bench_cfg.get("weights") else []):
        if k not in needed_keys:
            needed_keys.append(k)

    # Check if we need live fetch (explicit --live or custom asset not in bundle)
    mkt_bundle = bundle["markets"].get(market_id, {})
    bundle_series = mkt_bundle.get("series", {})
    missing_from_bundle = [k for k in needed_keys if k not in bundle_series]

    if live or missing_from_bundle:
        start_fetch = catalog.get("default_start_fetch", "2021-12-20")
        raw: dict[str, dict[str, float]] = {}
        fetch_keys = list(needed_keys)
        if mkt_cfg.get("anchor") != "intersection" and mkt_cfg["anchor"] not in fetch_keys:
            fetch_keys.append(mkt_cfg["anchor"])
        for k in fetch_keys:
            meta = asset_meta[k]
            raw[k] = fetch_asset_series(meta["source"], meta["code"], start_date=start_fetch)
        if mkt_cfg.get("anchor") == "intersection":
            all_dates, series_map = _align_intersection(raw, catalog.get("default_trim_anchor", "2021-12-31"))
        else:
            anchor_dates = sorted(raw[mkt_cfg["anchor"]].keys())
            all_dates, series_map, _inc = _align_forward_fill(raw, anchor_dates, catalog.get("default_trim_anchor", "2021-12-31"))
        data_source_note = bundle["sources"].get(market_id, "live fetch") + " (live)"
    else:
        all_dates = mkt_bundle["dates"]
        series_map = {k: bundle_series[k] for k in needed_keys}
        data_source_note = bundle["sources"].get(market_id, "")

    common_kwargs = dict(
        asset_meta=asset_meta,
        hero_weights=hero_weights,
        rebalance=str(config.get("rebalance", "quarterly")),
        threshold_pct=float(config.get("threshold_pct", 5.0)),
        fee_bps=float(config.get("fee_bps", 0.0)),
        initial_capital=float(config.get("initial_capital", 100000.0)),
        dca_monthly=float(config.get("dca_monthly", 0.0)),
        bench_cfg=bench_cfg,
        compare_keys=compare_assets,
        cagr_days=int(mkt_cfg["cagr_days"]),
        vol_days=int(mkt_cfg["vol_days"]),
        risk_free_pct=float(mkt_cfg["risk_free_pct"]),
    )

    primary_series, primary_summary = _evaluate_window(
        all_dates, series_map,
        start_date=config.get("start_date"),
        end_date=config.get("end_date"),
        **common_kwargs,
    )

    extra_series: dict[str, dict[str, Any]] = {}
    extra_summaries: dict[str, dict[str, Any]] = {}
    for win in config.get("extra_windows", []):
        wkey = win["key"]
        ws, wm = _evaluate_window(
            all_dates, series_map,
            start_date=win.get("start_date"),
            end_date=win.get("end_date"),
            **common_kwargs,
        )
        wm["label"] = win.get("label", wkey)
        extra_series[wkey] = ws
        extra_summaries[wkey] = wm

    hero_label = str(config.get("hero_label") or "均衡组合")
    bench_label = str((bench_cfg or {}).get("label") or "基准对照")
    labels_map = {k: asset_meta[k]["label"] for k in needed_keys}
    labels_map["hero"] = hero_label
    labels_map["hero_bh"] = f"{hero_label}(不调仓)"
    if bench_cfg and bench_cfg.get("weights"):
        labels_map["benchmark"] = bench_label

    colors_map = {k: asset_meta[k]["color"] for k in needed_keys}
    colors_map["hero"] = "#2C5545"
    colors_map["hero_bh"] = "#88948E"
    colors_map["benchmark"] = "#B04E3E"

    codes_map = {k: asset_meta[k]["code"] for k in needed_keys}

    result = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "config": config,
        "market": market_id,
        "currency": mkt_cfg["currency"],
        "currency_symbol": mkt_cfg["currency_symbol"],
        "source": data_source_note,
        "disclaimer": catalog["disclaimer"],
        "hero_label": hero_label,
        "benchmark_label": bench_label,
        "asset_labels": labels_map,
        "asset_short_labels": {
            **{k: asset_meta[k].get("short_label", asset_meta[k]["label"]) for k in needed_keys},
            "hero": hero_label,
            "hero_bh": "不调仓",
            "benchmark": bench_label,
        },
        "asset_colors": colors_map,
        "asset_codes_internal": codes_map,
        "primary_key": "primary",
        "primary": primary_summary,
        "primary_series": primary_series,
        "extra_summaries": extra_summaries,
        "extra_series": extra_series,
    }
    result["markdown_report"] = build_markdown_report(result, show_codes=bool(config.get("show_codes_in_wechat", True)))
    return result


def build_markdown_report(result: dict[str, Any], show_codes: bool = False) -> str:
    cfg = result["config"]
    prim = result["primary"]
    labels = result["asset_labels"]
    codes = result["asset_codes_internal"]
    rebal_map = {
        "none": "不调仓",
        "monthly": "按月再平衡",
        "quarterly": "按季再平衡",
        "yearly": "按年再平衡",
        "threshold": f"偏离{cfg.get('threshold_pct', 5)}%阈值再平衡",
    }
    lines: list[str] = [
        f"# {cfg.get('title', '资产配置回测核验报告')}",
        "",
        f"- **主回测窗口**：`{prim['start_date']}` → `{prim['end_date']}`（{prim['n_days']} 个交易日）",
        f"- **计价货币**：`{result['currency']}`｜**再平衡策略**：{rebal_map.get(cfg.get('rebalance', 'quarterly'), cfg.get('rebalance'))}｜**调仓摩擦**：`{cfg.get('fee_bps', 0)}` bps",
        f"- **主力配比（{result['hero_label']}）**：" + " / ".join(
            f"{labels[k]} {pct:.1f}%" for k, pct in prim["hero_weights_pct"].items()
        ),
    ]
    if prim.get("start_clamped"):
        clamp_names = "、".join(labels.get(k, k) for k in prim.get("clamped_by", []))
        lines.append(
            f"- **起点自动对齐**：所选标的「{clamp_names}」上市较晚，起点已从 `{prim['requested_start_date']}` 自动调整为 `{prim['start_date']}`。"
        )
    if cfg.get("dca_monthly", 0) > 0:
        lines.append(
            f"- **定投参数**：初始 `{result['currency_symbol']}{cfg.get('initial_capital', 0):,.0f}` + 每月定投 `{result['currency_symbol']}{cfg['dca_monthly']:,.0f}`"
        )
    if show_codes:
        lines.append(f"- **数据源**：{result['source']}")

    def _table_for(title: str, sm: dict[str, Any]) -> None:
        lines.extend(["", f"## {title}（`{sm['start_date']}` → `{sm['end_date']}`）", ""])
        lines.append("| 资产 / 组合 | 累计收益 | 年化 CAGR | 最大回撤 | 年化波动 | 夏普 | 月胜率 |")
        lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
        order = ["hero", "hero_bh"] + (["benchmark"] if "benchmark" in sm["metrics"] else [])
        for k in sm["metrics"]:
            if k not in order:
                order.append(k)
        for k in order:
            m = sm["metrics"][k]
            name = f"**{labels.get(k, k)}**" if k == "hero" else labels.get(k, k)
            if show_codes and k in codes:
                name += f" (`{codes[k]}`)"
            lines.append(
                f"| {name} | `{m['return_pct']:+.2f}%` | `{m['cagr_pct']:+.2f}%` | "
                f"`{m['max_drawdown_pct']:.2f}%` | `{m['annual_vol_pct']:.2f}%` | "
                f"`{m['sharpe']:.2f}` | `{m['win_month_pct']:.1f}%` |"
            )
        hm = sm["metrics"]["hero"]
        if cfg.get("dca_monthly", 0) > 0 and "xirr_pct" in hm:
            sym = result["currency_symbol"]
            lines.extend([
                "",
                f"> 定投实测：累计投入 `{sym}{hm['total_invested']:,.0f}` → 期末资产 `{sym}{hm['end_wealth']:,.0f}`（盈亏 `{sym}{hm['total_profit']:+,.0f}` / `{hm['profit_pct']:+.2f}%`，XIRR **`{hm['xirr_pct']:+.2f}%`**）",
            ])
        lines.extend([
            "",
            f"- **再平衡效果**：比同配比不调仓收益 `{sm['rebalance_bonus_pct']:+.2f}%`，回撤减少 `{sm['rebalance_mdd_saved_pct']:+.2f}` 个百分点（共触发 {len(sm['rebalance_events'])} 次）。",
        ])
        rc_hero = sm["risk_contribution_pct"]["hero"]
        lines.append(
            "- **主力组合波动风险占比**："
            + " | ".join(f"{labels[k]} `{v:.1f}%`" for k, v in rc_hero.items())
        )
        if sm["risk_contribution_pct"].get("benchmark"):
            rc_b = sm["risk_contribution_pct"]["benchmark"]
            lines.append(
                f"- **基准（{sm['benchmark_label']}）风险占比**："
                + " | ".join(f"{labels[k]} `{v:.1f}%`" for k, v in rc_b.items())
            )

    _table_for("主窗口回测结果", prim)
    for wkey, sm in result["extra_summaries"].items():
        _table_for(sm.get("label", wkey), sm)

    lines.extend([
        "",
        "## 日收益相关性矩阵（主窗口）",
        "",
    ])
    ckeys = prim["corr_keys"]
    lines.append("| 资产 | " + " | ".join(result["asset_short_labels"].get(k, k) for k in ckeys) + " |")
    lines.append("| :--- | " + " | ".join(":---:" for _ in ckeys) + " |")
    for r in ckeys:
        row_cells = [f"`{prim['correlations'][r][c]:+.2f}`" for c in ckeys]
        lines.append(f"| {result['asset_short_labels'].get(r, r)} | " + " | ".join(row_cells) + " |")

    lines.extend([
        "",
        "---",
        "",
        f"> {result['disclaimer']}",
        "> 出处：80号慢巴士（未经授权禁止商用，非商用引用请注明出处；数据与工具可能存在误差，风险自担）",
        "",
    ])
    return "\n".join(lines)


def build_aligned_csv(result: dict[str, Any]) -> str:
    ps = result["primary_series"]
    dates = ps["dates"]
    navs = ps["nav100"]
    cols = ["hero", "hero_bh"] + (["benchmark"] if "benchmark" in navs else [])
    for k in navs:
        if k not in cols:
            cols.append(k)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["date"] + [f"{c}_nav100" for c in cols])
    for i, d in enumerate(dates):
        writer.writerow([d] + [navs[c][i] for c in cols])
    return buf.getvalue()
