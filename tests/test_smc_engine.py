"""Unit and integration tests for PSX SMC engine, edge cases, CSV parser, and HTTP API."""

from __future__ import annotations
import json
from pathlib import Path
import sys
import threading
import unittest
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from http.server import ThreadingHTTPServer
from psx_data import _generate_demo_candles, parse_csv_candles, search_psx_symbols
from server import PSXRequestHandler, build_full_analysis
from smc_engine import Candle, TIMEFRAMES, analyze_timeframe, compute_mtf_confluence


def _make_trend_candles() -> list[Candle]:
    """Create synthetic candles with a swing high, breakout with high volume, and bullish OB."""
    candles: list[Candle] = []
    base_ts = 1_750_000_000
    prices = [
        (100, 102, 99, 101, 50000),
        (101, 104, 100, 103, 52000),
        (103, 106, 102, 105, 55000),
        (105, 110, 104, 109, 60000),  # Swing high ~110 at idx 3
        (109, 109.5, 105, 106, 48000),
        (106, 107, 103, 104, 45000),
        (104, 105, 101, 102, 46000),
        (102, 103, 100, 101, 47000),  # Swing low ~100 at idx 7
        (101, 105, 100.5, 104, 52000),
        (104, 107, 103, 106, 54000),
        (106, 108, 104, 105, 50000),
        (105, 109, 104.5, 108, 53000),
        (108, 108.5, 106, 106.5, 49000),  # Bearish OB candle at idx 12
    ]
    # Pad earlier baseline so SMA20/ATR14/EMA20 work cleanly
    for p_idx in range(20):
        candles.append(Candle(time=base_ts + p_idx * 86400, open=98 + (p_idx % 3), high=100 + (p_idx % 3), low=97 + (p_idx % 3), close=99 + (p_idx % 3), volume=50000))
    offset = len(candles)
    for k, (o, h, l, c, v) in enumerate(prices):
        candles.append(Candle(time=base_ts + (offset + k) * 86400, open=o, high=h, low=l, close=c, volume=v))
    # Confirmed breakout bar: strong body close above 110 with 2.2x volume
    candles.append(Candle(time=base_ts + (offset + len(prices)) * 86400, open=106.8, high=114.0, low=106.5, close=113.5, volume=140000))
    return candles


class TestPSXSMCEngine(unittest.TestCase):
    def test_confirmed_breakout_and_ob_detection(self) -> None:
        candles = _make_trend_candles()
        res = analyze_timeframe(candles, "1d")
        self.assertFalse(res["insufficient_data"])
        self.assertEqual(res["trend"], "BULLISH")
        self.assertEqual(res["breakout_status"], "CONFIRMED_BREAKOUT")
        self.assertTrue(res["breakout_confirmed"])
        self.assertGreaterEqual(len(res["smc"]["bullish_obs"]), 1)
        self.assertEqual(res["trade_plan"]["bias"], "BULLISH")
        self.assertEqual(res["trade_plan"]["signal_side"], "BUY")
        self.assertIn("BUY", res["trade_plan"]["signal_tag"])
        self.assertIsNotNone(res["trade_plan"]["stop_loss"])

    def test_solid_early_breakout_and_anti_fake_guard(self) -> None:
        # Build base candles with swing high at 110 and higher low at 103
        base_ts = 1_750_000_000
        candles = []
        for i in range(25):
            candles.append(Candle(time=base_ts + i * 86400, open=99, high=101, low=98, close=100, volume=50000))
        seq = [
            (100, 105, 99, 104, 52000),
            (104, 110.0, 103, 109, 60000),   # Unbroken swing high 110.0
            (109, 109.2, 104, 105, 48000),
            (105, 106, 101, 102, 46000),     # Low 101
            (102, 107, 101.5, 106, 52000),
            (106, 107.5, 105, 106.5, 50000),
            (106.5, 107.0, 103.5, 104, 47000), # Higher low 103.5
            (104, 107.2, 103.8, 107, 52000),
            (107, 109.2, 106, 108.0, 51000),  # Forms no confirmed pivot high yet (<2 bars right)
        ]
        for k, (o, h, l, c, v) in enumerate(seq):
            candles.append(Candle(time=base_ts + (25 + k) * 86400, open=o, high=h, low=l, close=c, volume=v))

        # 1) Fake wick candle (tiny body, low vol) must NOT trigger SOLID_EARLY_BREAKOUT
        fake_candles = candles + [Candle(time=base_ts + 34 * 86400, open=108.0, high=109.8, low=106.5, close=108.2, volume=30000)]
        res_fake = analyze_timeframe(fake_candles, "1d")
        self.assertFalse(res_fake["early_signal"]["active"])

        # 2) Solid early coil (108.8 = 1.1% below 110, strong body closing near high, 1.5x volume) MUST trigger
        early_candles = candles + [Candle(time=base_ts + 34 * 86400, open=107.4, high=109.1, low=107.3, close=108.9, volume=85000)]
        res_early = analyze_timeframe(early_candles, "1d")
        self.assertTrue(res_early["early_signal"]["active"])
        self.assertEqual(res_early["early_signal"]["side"], "BUY")
        self.assertEqual(res_early["breakout_status"], "SOLID_EARLY_BREAKOUT")
        self.assertEqual(res_early["trade_plan"]["signal_tier"], "SOLID_EARLY")
        self.assertEqual(res_early["trade_plan"]["signal_side"], "BUY")
        self.assertEqual(res_early["trade_plan"]["trigger_price"], 110.0)

    def test_circuit_lock_detection(self) -> None:
        candles = _make_trend_candles()
        prev_c = candles[-1].close
        lock_price = round(prev_c * 1.075, 2)
        candles.append(Candle(
            time=candles[-1].time + 86400,
            open=lock_price,
            high=lock_price,
            low=lock_price,
            close=lock_price,
            volume=15000,
        ))
        res = analyze_timeframe(candles, "1d")
        self.assertTrue(res["edge_cases"]["is_locked_now"])
        self.assertEqual(res["edge_cases"]["risk_level"], "HIGH")
        self.assertIn("CIRCUIT LOCK", res["trade_plan"]["action"])

    def test_abnormal_xd_gap_detection(self) -> None:
        candles = _make_trend_candles()
        prev_c = candles[-1].close
        gap_open = round(prev_c * 0.90, 2)  # -10% XD-style gap down
        candles.append(Candle(
            time=candles[-1].time + 86400,
            open=gap_open,
            high=gap_open + 1.0,
            low=gap_open - 1.5,
            close=gap_open - 0.5,
            volume=80000,
        ))
        res = analyze_timeframe(candles, "1d")
        flag_types = {f["type"] for f in res["edge_cases"]["flags"]}
        self.assertIn("ABNORMAL_GAP", flag_types)

    def test_mtf_all_six_timeframes_and_csv(self) -> None:
        mtf = _generate_demo_candles("OGDC")
        for tf in TIMEFRAMES:
            self.assertIn(tf, mtf)
            self.assertGreaterEqual(len(mtf[tf]), 20)
        full = build_full_analysis("OGDC", "1h")
        self.assertEqual(len(full["mtf_summary"]["matrix"]), 6)

        csv_lines = ["time,open,high,low,close,volume"]
        for c in mtf["1d"][:60]:
            csv_lines.append(f"{c.time},{c.open},{c.high},{c.low},{c.close},{c.volume}")
        parsed = parse_csv_candles("\n".join(csv_lines), base_tf="1d")
        self.assertGreaterEqual(len(parsed["1d"]), 50)
        self.assertGreaterEqual(len(parsed["1w"]), 8)

    def test_http_server_endpoints(self) -> None:
        server = ThreadingHTTPServer(("127.0.0.1", 0), PSXRequestHandler)
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(json.loads(r.read())["status"], "ok")

            with opener.open(f"http://127.0.0.1:{port}/api/analyze?symbol=LUCK&tf=4h", timeout=10) as r:
                self.assertEqual(r.status, 200)
                payload = json.loads(r.read())
                self.assertEqual(payload["meta"]["symbol"], "LUCK")
                self.assertEqual(payload["selected_tf"], "4h")
                self.assertEqual(len(payload["mtf_summary"]["matrix"]), 6)

            with opener.open(f"http://127.0.0.1:{port}/api/analyze?symbol=SPSL&tf=1d", timeout=10) as r:
                self.assertEqual(r.status, 200)
                spsl_payload = json.loads(r.read())
                self.assertEqual(spsl_payload["meta"]["symbol"], "SPSL")
                # Must never invent fake demo price like 357.59 when real screener price is ~11.38
                if spsl_payload["meta"]["data_mode"] == "NO_OHLCV_HISTORY":
                    self.assertLess(spsl_payload["active"]["last_price"], 30.0)

            with opener.open(f"http://127.0.0.1:{port}/api/scanner?tf=1d", timeout=15) as r:
                self.assertEqual(r.status, 200)
                scan_payload = json.loads(r.read())
                self.assertGreaterEqual(len(scan_payload["rows"]), 10)

            with opener.open(f"http://127.0.0.1:{port}/api/signals?tf=1d&limit=18", timeout=25) as r:
                self.assertEqual(r.status, 200)
                sig_payload = json.loads(r.read())
                self.assertIn("buy_signals", sig_payload)
                self.assertIn("sell_signals", sig_payload)
                self.assertGreaterEqual(sig_payload["scanned_count"], 70)
                self.assertGreaterEqual(len(sig_payload["buy_signals"]) + len(sig_payload["sell_signals"]), 6)

            with opener.open(f"http://127.0.0.1:{port}/api/symbols", timeout=5) as r:
                self.assertEqual(r.status, 200)
                sym_payload = json.loads(r.read())
                self.assertGreaterEqual(sym_payload["total"], 100)

            with opener.open(f"http://127.0.0.1:{port}/api/symbols/search?q=lucky%20cement", timeout=5) as r:
                self.assertEqual(r.status, 200)
                sr = json.loads(r.read())["results"]
                self.assertTrue(any(x["symbol"] == "LUCK" for x in sr))

            short_sr = search_psx_symbols("WTL")
            self.assertEqual(short_sr[0]["symbol"], "WTL")

            with opener.open(f"http://127.0.0.1:{port}/api/pinescript", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertIn("PSX SMC Pro", json.loads(r.read())["code"])

            with opener.open(f"http://127.0.0.1:{port}/", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertIn(b"PSX SMC Pro", r.read())
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
