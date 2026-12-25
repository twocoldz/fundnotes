#!/usr/bin/env python3
"""
CLI entrypoint for「80号慢巴士」(fundnotes) asset-allocation backtest tool.

Subcommands:
    python3 scripts/backtest_tool.py sync-data
    python3 scripts/backtest_tool.py list-assets
    python3 scripts/backtest_tool.py run tools/backtest/configs/v01-cn-2026.json --out /path/to/out --platform both
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from backtest_engine import (
    DEFAULT_BUNDLE_JS,
    DEFAULT_BUNDLE_JSON,
    DEFAULT_CATALOG_PATH,
    build_aligned_csv,
    build_markdown_report,
    load_bundle,
    load_catalog,
    run_backtest_config,
    sync_market_bundle,
)


def cmd_sync_data(args: argparse.Namespace) -> int:
    catalog_path = Path(args.catalog) if args.catalog else DEFAULT_CATALOG_PATH
    json_out = Path(args.json_out) if args.json_out else DEFAULT_BUNDLE_JSON
    js_out = Path(args.js_out) if args.js_out else DEFAULT_BUNDLE_JS
    bundle = sync_market_bundle(catalog_path, json_out, js_out, verbose=True, force=bool(args.force))

    print("\n=== Sync Summary (Inception / 2026 Return Check) ===")
    for market_id, mdata in bundle["markets"].items():
        dts = mdata["dates"]
        inc_map = mdata.get("inception_dates", {})
        d25_candidates = [i for i, d in enumerate(dts) if d <= "2025-12-31"]
        i25 = d25_candidates[-1] if d25_candidates else 0
        print(f"\n[{market_id.upper()}] {dts[0]} -> {dts[-1]} ({mdata['n_days']} trading days)")
        for key, vals in mdata["series"].items():
            first_i = next((i for i, v in enumerate(vals) if v is not None), None)
            if first_i is None:
                print(f"  {key:14s}: NO DATA")
                continue
            start_v = float(vals[first_i])
            end_v = float(vals[-1])
            ret_all = (end_v / start_v - 1.0) * 100.0
            v25 = vals[i25]
            ret_26_str = f"{(end_v / float(v25) - 1.0) * 100.0:+7.2f}%" if v25 is not None else "    N/A "
            inc_dt = inc_map.get(key, dts[first_i])
            tag = f" [起:{inc_dt}]" if first_i > 0 else ""
            print(f"  {key:14s}: start={start_v:9.4f}  end={end_v:9.4f}  All={ret_all:+7.2f}%  2026={ret_26_str}{tag}")
    return 0


def cmd_list_assets(args: argparse.Namespace) -> int:
    catalog = load_catalog(Path(args.catalog) if args.catalog else DEFAULT_CATALOG_PATH)
    bundle = load_bundle(DEFAULT_BUNDLE_JSON) if DEFAULT_BUNDLE_JSON.exists() else None
    for market_id, mkt in catalog["markets"].items():
        span = ""
        inc_map = {}
        mkt_start = ""
        if bundle and market_id in bundle.get("markets", {}):
            mb = bundle["markets"][market_id]
            mkt_start = mb["start_date"]
            inc_map = mb.get("inception_dates", {})
            span = f" [{mb['start_date']} -> {mb['end_date']}, {mb['n_days']}d]"
        print(f"\n=== {mkt['label']} ({mkt['currency']}){span} ===")
        print(f"  {'Key':14s} {'Code':10s} {'Group':10s} {'Inception':12s} Label")
        for a in mkt["assets"]:
            inc = inc_map.get(a["key"], mkt_start or "-")
            print(f"  {a['key']:14s} {a['code']:10s} {a['group']:10s} {inc:12s} {a['label']}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    cfg_path = Path(args.config)
    if not cfg_path.exists():
        print(f"Error: config file not found: {cfg_path}", file=sys.stderr)
        return 1
    config = json.loads(cfg_path.read_text(encoding="utf-8"))
    out_dir = Path(args.out) if args.out else Path("output") / str(config.get("id") or cfg_path.stem)
    out_dir.mkdir(parents=True, exist_ok=True)

    bundle = load_bundle(DEFAULT_BUNDLE_JSON) if DEFAULT_BUNDLE_JSON.exists() else None
    result = run_backtest_config(config, bundle=bundle, live=bool(args.live))

    # Write structured data artifacts (strip redundant markdown_report copy from summary JSON)
    market_payload = {
        "generated_at": result["generated_at"],
        "market": result["market"],
        "currency": result["currency"],
        "source": result["source"],
        "asset_labels": result["asset_labels"],
        "asset_codes_internal": result["asset_codes_internal"],
        "primary": result["primary_series"],
        "extra_series": result["extra_series"],
    }
    summary_payload = {
        "generated_at": result["generated_at"],
        "config": result["config"],
        "market": result["market"],
        "currency": result["currency"],
        "disclaimer": result["disclaimer"],
        "hero_label": result["hero_label"],
        "benchmark_label": result["benchmark_label"],
        "asset_labels": result["asset_labels"],
        "primary": result["primary"],
        "extra_summaries": result["extra_summaries"],
    }
    (out_dir / "market_data.json").write_text(json.dumps(market_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "summary_metrics.json").write_text(json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "daily_aligned.csv").write_text(build_aligned_csv(result), encoding="utf-8")
    (out_dir / "report.md").write_text(result["markdown_report"], encoding="utf-8")
    # Also write an XHS-safe code-free report for easy copy/check
    (out_dir / "report-xhs.md").write_text(build_markdown_report(result, show_codes=False), encoding="utf-8")

    # Terminal summary table
    prim = result["primary"]
    labels = result["asset_labels"]
    print(f"\n=== {config.get('title', config.get('id', 'backtest'))} ===")
    print(f"Window: {prim['start_date']} -> {prim['end_date']} ({prim['n_days']} days) | Currency: {result['currency']}")
    for k in ["hero", "hero_bh"] + (["benchmark"] if "benchmark" in prim["metrics"] else []):
        m = prim["metrics"][k]
        print(
            f"  {labels.get(k, k):18s}: Ret={m['return_pct']:+7.2f}% | CAGR={m['cagr_pct']:+7.2f}% | "
            f"MDD={m['max_drawdown_pct']:+7.2f}% | Vol={m['annual_vol_pct']:5.2f}% | Sharpe={m['sharpe']:5.2f}"
        )
    print(
        f"  Rebalance delta   : Ret={prim['rebalance_bonus_pct']:+.2f}% | "
        f"MDD saved={prim['rebalance_mdd_saved_pct']:+.2f} pct | Events={len(prim['rebalance_events'])}"
    )

    if not args.no_cards:
        from backtest_cards import render_backtest_cards
        platforms = ["xhs", "wechat"] if args.platform == "both" else [args.platform]
        for plat in platforms:
            card_dir = out_dir / "cards" / plat
            paths = render_backtest_cards(result, card_dir, platform=plat, with_qr=bool(args.with_qr))
            print(f"  Rendered [{plat}] cards ({len(paths)} PNGs) -> {card_dir}")

    print(f"\nSaved artifacts -> {out_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="80号慢巴士 · 资产配置回测 CLI 工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sync = sub.add_parser("sync-data", help="拉取并生成 5 年日线共享数据包（market_bundle.json / .js）")
    p_sync.add_argument("--catalog", default="", help="自定义 catalog.json 路径")
    p_sync.add_argument("--json-out", default="", help="输出 JSON 路径")
    p_sync.add_argument("--js-out", default="", help="输出 JS 路径")
    p_sync.add_argument("--force", action="store_true", help="即使行情无变化也强制重写数据包")
    p_sync.set_defaults(func=cmd_sync_data)

    p_list = sub.add_parser("list-assets", help="查看当前内置资产池")
    p_list.add_argument("--catalog", default="", help="自定义 catalog.json 路径")
    p_list.set_defaults(func=cmd_list_assets)

    p_run = sub.add_parser("run", help="按 JSON 配置运行回测并生成核验报告与 Style C 卡片")
    p_run.add_argument("config", help="回测配置 JSON 路径")
    p_run.add_argument("--out", default="", help="输出目录路径")
    p_run.add_argument("--platform", choices=["both", "xhs", "wechat"], default="both", help="卡片导出平台")
    p_run.add_argument("--live", action="store_true", help="强制实时重新拉取行情（默认读本地数据包）")
    p_run.add_argument("--no-cards", action="store_true", help="仅导出数据与报告，跳过卡片渲染")
    p_run.add_argument("--with-qr", action="store_true", help="在微信版 P4 卡片右侧附带网页版二维码")
    p_run.set_defaults(func=cmd_run)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
