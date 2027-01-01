"""
PSX SMC & Multi-Timeframe Trading Terminal HTTP Server (Pure Python Stdlib).
Serves the frontend UI and JSON endpoints for MTF analysis, Market Scanner, and CSV uploads.
"""

from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import sys
import time
from typing import Any
from urllib.parse import parse_qs, urlparse
import webbrowser

# Ensure backend directory is importable regardless of cwd
BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fundamentals_sentiment import get_fundamentals_and_sentiment
from psx_data import (
    BUILTIN_PSX_SYMBOLS,
    DEFAULT_PSX_WATCHLIST,
    get_mtf_candles,
    get_psx_symbols_directory,
    parse_csv_candles,
    search_psx_symbols,
)
from smc_engine import TIMEFRAMES, analyze_timeframe, compute_mtf_confluence

_SIGNALS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
SIGNALS_UNIVERSE_SYMBOLS = [
    # Exploration, Marketing & Refineries
    "OGDC", "PPL", "MARI", "POL", "PSO", "SNGP", "SSGC", "APL", "HASCOL", "ATRL", "PRL", "NRL", "CNERGY",
    # Cement & Steel / Engineering
    "LUCK", "DGKC", "MLCF", "FCCL", "CHCC", "PIOC", "KOHC", "FLYNG", "POWER", "DCL", "ISL", "MUGHAL", "ASTL", "ASL",
    # Fertilizer & Chemicals
    "ENGROH", "FFC", "EFERT", "FATIMA", "LCI", "EPCL", "LOTCHEM",
    # Commercial Banks
    "MEBL", "HBL", "MCB", "UBL", "BAFL", "BAHL", "ABL", "NBP", "FABL", "AKBL", "BOP", "BIPL",
    # Technology, Power, Auto, Pharma, Food, Textile & Misc
    "SYS", "TRG", "AIRLINK", "NETSOL", "AVN", "PTC", "WTL", "TELE", "HUMNL",
    "HUBC", "KEL", "KAPCO", "SAZEW", "GAL", "GHNI", "DFML", "INDU", "HCAR", "PAEL",
    "SEPL", "AGP", "CPHL", "UNITY", "FFL", "TREET", "TOMCL", "ILP", "NML", "GATM", "TGL", "TPLP", "PSX",
]


def build_full_analysis(symbol: str, active_tf: str = "1d", custom_mtf: dict | None = None, custom_meta: dict | None = None) -> dict[str, Any]:
    """Run all 6 timeframes + MTF Confluence + Fundamentals + Sentiment + Composite Conviction."""
    if active_tf not in TIMEFRAMES:
        active_tf = "1d"

    screener_quote = None
    live_snapshot = None
    if custom_mtf is not None:
        raw_mtf = custom_mtf
        meta = custom_meta or {"symbol": symbol, "data_mode": "CSV_UPLOAD", "source": "User CSV", "fetched_at": "Uploaded"}
    else:
        fetched = get_mtf_candles(symbol)
        raw_mtf = fetched["timeframes"]
        screener_quote = fetched.get("screener_quote")
        live_snapshot = fetched.get("live_snapshot")
        meta = {
            "symbol": fetched["symbol"],
            "data_mode": fetched["data_mode"],
            "source": fetched["source"],
            "fetched_at": fetched["fetched_at"],
            "screener_quote": screener_quote,
            "live_snapshot": live_snapshot,
        }

    mtf_analyses: dict[str, dict[str, Any]] = {}
    for tf in TIMEFRAMES:
        candles = raw_mtf.get(tf) or []
        mtf_analyses[tf] = analyze_timeframe(candles, tf)

    # Pick requested timeframe or fallback to 1d if intraday wasn't available
    selected_tf = active_tf
    if mtf_analyses[selected_tf].get("insufficient_data") and not mtf_analyses["1d"].get("insufficient_data"):
        selected_tf = "1d"

    active_analysis = mtf_analyses[selected_tf]
    mtf_summary = compute_mtf_confluence(mtf_analyses)

    # If historical OHLCV candles are unavailable (e.g., SPSL/TISL on Yahoo .KA), attach real PSX Screener/Session quote
    if active_analysis.get("insufficient_data") and (live_snapshot or screener_quote):
        snap_price = (live_snapshot or {}).get("close") or (screener_quote or {}).get("price")
        snap_chg = (live_snapshot or {}).get("change_pct") if live_snapshot else (screener_quote or {}).get("change_pct", 0.0)
        h52 = (live_snapshot or {}).get("high52")
        l52 = (live_snapshot or {}).get("low52")
        range_note = f" | 52W Range: {l52} – {h52}" if (h52 and l52) else ""
        active_analysis = {
            **active_analysis,
            "last_price": snap_price,
            "change_pct": snap_chg,
            "breakout_status": "LIVE_SESSION_ONLY",
            "breakout_note": f"Real PSX price PKR {snap_price} ({snap_chg}%){range_note}. Yahoo (.KA) lacks multi-day history for {meta['symbol']}; see 52W & Day Range chart below or Upload CSV.",
            "trade_plan": {
                "signal_side": "WAIT",
                "signal_tag": "52W RANGE + SESSION VIEW",
                "action": "CHECK 52W LEVELS / UPLOAD CSV",
                "bias": "NEUTRAL",
                "entry_zone": f"52W Support: {l52}" if l52 else "Requires OHLCV CSV",
                "stop_loss": round(l52 * 0.96, 2) if l52 else None,
                "tp1": h52 if h52 else None,
                "tp2": None,
                "reason": f"Live PSX session quote verified (PKR {snap_price}{range_note}). Export PSX:{meta['symbol']} CSV from TradingView for Order Blocks.",
            },
        }

    fund_sent = get_fundamentals_and_sentiment(meta["symbol"], active_analysis)

    # Composite Conviction Score (50% MTF Technicals/SMC + 25% Fundamentals + 25% Sentiment)
    composite = round(
        mtf_summary["mtf_score"] * 0.50
        + fund_sent["fundamental_score"] * 0.25
        + fund_sent["sentiment"]["score"] * 0.25,
        1,
    )
    if meta["data_mode"] == "NO_OHLCV_HISTORY":
        verdict = "LIVE QUOTE LOADED — UPLOAD CSV FOR CHART"
    elif composite >= 68 and active_analysis.get("trade_plan", {}).get("bias") == "BULLISH":
        verdict = "HIGH-CONVICTION BUY / OB ENTRY"
    elif composite >= 58:
        verdict = "BULLISH BIAS — WAIT FOR OB RETEST"
    elif composite <= 35:
        verdict = "BEARISH / EXIT / AVOID LONGS"
    elif composite <= 45:
        verdict = "WEAK / CAUTIOUS"
    else:
        verdict = "NEUTRAL — CONSOLIDATION"

    # Strip heavy candle series from inactive timeframes to keep API payload snappy
    compact_mtf = {}
    for tf, res in mtf_analyses.items():
        if tf == selected_tf:
            compact_mtf[tf] = res
        else:
            copy_res = {k: v for k, v in res.items() if k != "series"}
            compact_mtf[tf] = copy_res

    return {
        "meta": meta,
        "selected_tf": selected_tf,
        "requested_tf": active_tf,
        "composite_score": composite,
        "verdict": verdict,
        "mtf_summary": mtf_summary,
        "active": active_analysis,
        "timeframes": compact_mtf,
        "fundamentals": fund_sent["fundamentals"],
        "fundamental_score": fund_sent["fundamental_score"],
        "fundamental_rating": fund_sent["fundamental_rating"],
        "sentiment": fund_sent["sentiment"],
    }


def build_scanner_summary(tf: str = "1d", sector: str = "", query: str = "", limit: int = 20) -> list[dict[str, Any]]:
    """Scan PSX stocks in parallel and rank active Breakouts / Breakdowns / OB Setups."""
    if tf not in TIMEFRAMES:
        tf = "1d"
    need_intraday = tf in ("15m", "1h", "4h")
    if sector or query:
        targets = search_psx_symbols(query=query, sector=sector, include_debt=False, limit=max(1, min(30, limit)))
    else:
        targets = DEFAULT_PSX_WATCHLIST[:16]

    targets = [t for t in targets if t["symbol"] not in ("KSE100", "KSE30", "KMI30", "ALLSHR")]

    def _scan_one(item: dict[str, Any]) -> dict[str, Any] | None:
        sym = item["symbol"]
        try:
            fetched = get_mtf_candles(sym, include_intraday=need_intraday)
            candles = fetched["timeframes"].get(tf) or fetched["timeframes"].get("1d") or []
            res = analyze_timeframe(candles, tf if fetched["timeframes"].get(tf) else "1d")
            if res.get("insufficient_data"):
                return None
            return {
                "symbol": sym,
                "name": item["name"],
                "sector": item["sector"],
                "data_mode": fetched["data_mode"],
                "price": res["last_price"],
                "change_pct": res["change_pct"],
                "trend": res["trend"],
                "tech_score": res["tech_score"],
                "breakout_status": res["breakout_status"],
                "rvol": res["indicators"]["rvol"],
                "rsi14": res["indicators"]["rsi14"],
                "signal_side": res["trade_plan"].get("signal_side", "WAIT"),
                "signal_tier": res["trade_plan"].get("signal_tier", "WAIT"),
                "signal_tag": res["trade_plan"].get("signal_tag", ""),
                "signal_strength": res["trade_plan"].get("signal_strength", 50),
                "trigger_price": res["trade_plan"].get("trigger_price"),
                "entry": res["trade_plan"].get("entry"),
                "stop_loss": res["trade_plan"].get("stop_loss"),
                "tp1": res["trade_plan"].get("tp1"),
                "action": res["trade_plan"]["action"],
                "reason": res["trade_plan"].get("reason", ""),
                "edge_risk": res["edge_cases"]["risk_level"],
            }
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = [r for r in pool.map(_scan_one, targets) if r is not None]

    rows.sort(key=lambda r: (1 if "CONFIRMED" in r["breakout_status"] else 0, r["tech_score"]), reverse=True)
    return rows


def build_auto_signals(tf: str = "1d", force_refresh: bool = False, limit: int = 16) -> dict[str, Any]:
    """
    Auto-scan PSX universe across Breakouts, Breakdowns, Order Blocks & Liquidity Sweeps
    and split top active setups into clear BUY and SELL boards for the dashboard.
    """
    if tf not in TIMEFRAMES:
        tf = "1d"
    limit = max(6, min(30, limit))
    now = time.time()
    cache_key = f"{tf}:{limit}"
    if not force_refresh and cache_key in _SIGNALS_CACHE:
        cached_at, cached_val = _SIGNALS_CACHE[cache_key]
        if now - cached_at < 120:
            return cached_val

    sym_meta = {s["symbol"]: s for s in BUILTIN_PSX_SYMBOLS}
    need_intraday = tf in ("15m", "1h", "4h")

    def _eval_symbol(sym: str) -> dict[str, Any] | None:
        try:
            fetched = get_mtf_candles(sym, include_intraday=need_intraday)
            candles = fetched["timeframes"].get(tf) or fetched["timeframes"].get("1d") or []
            eff_tf = tf if fetched["timeframes"].get(tf) else "1d"
            res = analyze_timeframe(candles, eff_tf)
            if res.get("insufficient_data"):
                return None
            tp = res["trade_plan"]
            side = tp.get("signal_side", "WAIT")
            if side not in ("BUY", "SELL"):
                return None
            if res["edge_cases"]["is_locked_now"]:
                return None

            priority_bonus = 0
            if "CONFIRMED_BREAK" in res["breakout_status"]:
                priority_bonus += 28
            elif "SOLID_EARLY" in res["breakout_status"] or tp.get("signal_tier") == "SOLID_EARLY":
                priority_bonus += 24
            if res["smc"]["recent_sweeps"]:
                priority_bonus += 15
            if "OB" in tp.get("signal_tag", ""):
                priority_bonus += 10

            smc = res["smc"]
            early = res.get("early_signal") or {}
            obs = smc["bullish_obs"] if side == "BUY" else smc["bearish_obs"]
            ob_str = f"{obs[-1]['bottom']}–{obs[-1]['top']}" if obs else "Structure Support"
            liq_list = smc["ssl"] if side == "BUY" else smc["bsl"]
            liq_str = f"{liq_list[-1]['price']}" if liq_list else "-"

            meta = sym_meta.get(sym, {"name": sym, "sector": "PSX"})
            return {
                "symbol": sym,
                "name": meta["name"],
                "sector": meta["sector"],
                "timeframe": eff_tf,
                "data_mode": fetched["data_mode"],
                "price": res["last_price"],
                "change_pct": res["change_pct"],
                "signal_side": side,
                "signal_tier": tp.get("signal_tier", "CONFIRMED"),
                "signal_tag": tp.get("signal_tag", side),
                "signal_strength": tp.get("signal_strength", 50),
                "trigger_price": tp.get("trigger_price"),
                "early_checks": early.get("checks", []),
                "rank_score": tp.get("signal_strength", 50) + priority_bonus,
                "breakout_status": res["breakout_status"],
                "ob_zone": ob_str,
                "liq_level": liq_str,
                "has_sweep": bool(smc["recent_sweeps"]),
                "rvol": res["indicators"]["rvol"],
                "rsi14": res["indicators"]["rsi14"],
                "entry": tp.get("entry"),
                "stop_loss": tp.get("stop_loss"),
                "tp1": tp.get("tp1"),
                "tp2": tp.get("tp2"),
                "rr": tp.get("rr"),
                "reason": tp.get("reason", ""),
                "edge_risk": res["edge_cases"]["risk_level"],
            }
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=14) as pool:
        evaluated = [r for r in pool.map(_eval_symbol, SIGNALS_UNIVERSE_SYMBOLS) if r is not None]

    # Never mix OFFLINE_DEMO rows with real LIVE PSX signals when online data is available
    live_only = [r for r in evaluated if r["data_mode"] != "OFFLINE_DEMO"]
    if live_only:
        evaluated = live_only

    all_buys = sorted([r for r in evaluated if r["signal_side"] == "BUY"], key=lambda x: x["rank_score"], reverse=True)
    all_sells = sorted([r for r in evaluated if r["signal_side"] == "SELL"], key=lambda x: x["rank_score"], reverse=True)

    payload = {
        "timeframe": tf,
        "scanned_count": len(SIGNALS_UNIVERSE_SYMBOLS),
        "total_buy_found": len(all_buys),
        "total_sell_found": len(all_sells),
        "buy_signals": all_buys[:limit],
        "sell_signals": all_sells[:limit],
    }
    _SIGNALS_CACHE[cache_key] = (now, payload)
    return payload


class PSXRequestHandler(BaseHTTPRequestHandler):
    """Serves API endpoints and static frontend assets."""

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, file_path: Path) -> None:
        if not file_path.exists() or not file_path.is_file():
            self._send_json(404, {"error": "Not found"})
            return
        mime, _ = mimetypes.guess_type(str(file_path))
        data = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            self._send_json(200, {"status": "ok", "service": "psx-smc-terminal"})
            return

        if path == "/api/symbols":
            force = qs.get("refresh", ["0"])[0] == "1"
            directory = get_psx_symbols_directory(force_refresh=force)
            sectors = sorted({s["sector"] for s in directory["symbols"] if s.get("sector")})
            self._send_json(200, {
                "source": directory["source"],
                "total": directory["total"],
                "sectors": sectors,
                "symbols": directory["symbols"],
                "watchlist": DEFAULT_PSX_WATCHLIST,
            })
            return

        if path == "/api/symbols/search":
            q = qs.get("q", [""])[0]
            sector = qs.get("sector", [""])[0]
            include_debt = qs.get("debt", ["0"])[0] == "1"
            limit = int(qs.get("limit", ["60"])[0])
            matches = search_psx_symbols(query=q, sector=sector, include_debt=include_debt, limit=limit)
            self._send_json(200, {"query": q, "count": len(matches), "results": matches})
            return

        if path == "/api/analyze":
            symbol = qs.get("symbol", ["OGDC"])[0]
            tf = qs.get("tf", ["1d"])[0]
            try:
                result = build_full_analysis(symbol, tf)
                self._send_json(200, result)
            except Exception as exc:
                self._send_json(500, {"error": str(exc)})
            return

        if path == "/api/signals":
            tf = qs.get("tf", ["1d"])[0]
            force = qs.get("refresh", ["0"])[0] == "1"
            limit = int(qs.get("limit", ["16"])[0])
            self._send_json(200, build_auto_signals(tf=tf, force_refresh=force, limit=limit))
            return

        if path == "/api/scanner":
            tf = qs.get("tf", ["1d"])[0]
            sector = qs.get("sector", [""])[0]
            q = qs.get("q", [""])[0]
            limit = int(qs.get("limit", ["25"])[0])
            self._send_json(200, {"timeframe": tf, "rows": build_scanner_summary(tf, sector=sector, query=q, limit=limit)})
            return

        if path == "/api/pinescript":
            pine_path = PROJECT_ROOT / "psx_smc_pro.pine"
            if pine_path.exists():
                self._send_json(200, {"code": pine_path.read_text(encoding="utf-8")})
            else:
                self._send_json(404, {"error": "Pine script not found"})
            return

        # Serve static frontend files
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        target = (FRONTEND_DIR / rel).resolve()
        if FRONTEND_DIR.resolve() not in target.parents and target != FRONTEND_DIR.resolve():
            self._send_json(403, {"error": "Forbidden"})
            return
        self._send_file(target)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/upload-csv":
            self._send_json(404, {"error": "Unknown POST endpoint"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length).decode("utf-8")
            body = json.loads(raw_body)
            symbol = str(body.get("symbol") or "CUSTOM").upper()
            base_tf = str(body.get("base_tf") or "1d")
            csv_text = str(body.get("csv") or "")
            mtf = parse_csv_candles(csv_text, base_tf=base_tf)
            result = build_full_analysis(
                symbol=symbol,
                active_tf=base_tf,
                custom_mtf=mtf,
                custom_meta={
                    "symbol": symbol,
                    "data_mode": "CSV_UPLOAD",
                    "source": f"Uploaded CSV (base {base_tf})",
                    "fetched_at": "Local CSV",
                },
            )
            self._send_json(200, result)
        except Exception as exc:
            self._send_json(400, {"error": str(exc)})

    def log_message(self, format: str, *args: Any) -> None:
        # Keep console output concise
        return


def run_server(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    server = None
    bound_port = port
    for candidate in range(port, port + 10):
        try:
            server = ThreadingHTTPServer((host, candidate), PSXRequestHandler)
            bound_port = candidate
            break
        except OSError:
            continue
    if server is None:
        raise RuntimeError(f"Could not bind any port in range {port}-{port + 9}")

    url = f"http://{host}:{bound_port}"
    print(f"PSX SMC Pro Terminal running at {url}")
    print("Keep this window open while using the app. Press Ctrl+C to stop.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down PSX SMC Pro Terminal...")
        server.server_close()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    host = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
    open_flag = "--open" in sys.argv
    run_server(host=host, port=port, open_browser=open_flag)
