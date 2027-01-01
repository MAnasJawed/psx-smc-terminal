"""
PSX Smart Money Concepts (SMC), Confirmed Breakout/Breakdown,
Technical Indicators, and PSX-Specific Edge-Case Detection Engine.
"""

from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone, timedelta
import math
from typing import Any


PKT_OFFSET = timedelta(hours=5)

TIMEFRAMES = ("15m", "1h", "4h", "1d", "1w", "1M")


@dataclass
class Candle:
    time: int  # Unix timestamp (seconds)
    open: float
    high: float
    low: float
    close: float
    volume: float


def _ema(values: list[float], period: int) -> list[float | None]:
    """Compute Exponential Moving Average."""
    n = len(values)
    out: list[float | None] = [None] * n
    if n < period or period <= 0:
        return out
    k = 2.0 / (period + 1)
    sma = sum(values[:period]) / period
    out[period - 1] = sma
    prev = sma
    for i in range(period, n):
        prev = values[i] * k + prev * (1.0 - k)
        out[i] = prev
    return out


def _sma(values: list[float], period: int) -> list[float | None]:
    """Compute Simple Moving Average."""
    n = len(values)
    out: list[float | None] = [None] * n
    if n < period or period <= 0:
        return out
    window_sum = sum(values[:period])
    out[period - 1] = window_sum / period
    for i in range(period, n):
        window_sum += values[i] - values[i - period]
        out[i] = window_sum / period
    return out


def _rsi(closes: list[float], period: int = 14) -> list[float | None]:
    """Compute Wilder's RSI."""
    n = len(closes)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        diff = closes[i] - closes[i - 1]
        if diff > 0:
            gains[i] = diff
        else:
            losses[i] = -diff
    avg_gain = sum(gains[1 : period + 1]) / period
    avg_loss = sum(losses[1 : period + 1]) / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, n):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        out[i] = 100.0 if avg_loss == 0 else 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    return out


def _atr(candles: list[Candle], period: int = 14) -> list[float | None]:
    """Compute Wilder's Average True Range."""
    n = len(candles)
    out: list[float | None] = [None] * n
    if n <= period:
        return out
    trs = [0.0] * n
    trs[0] = candles[0].high - candles[0].low
    for i in range(1, n):
        c = candles[i]
        prev_c = candles[i - 1].close
        trs[i] = max(c.high - c.low, abs(c.high - prev_c), abs(c.low - prev_c))
    first_atr = sum(trs[1 : period + 1]) / period
    out[period] = first_atr
    prev = first_atr
    for i in range(period + 1, n):
        prev = (prev * (period - 1) + trs[i]) / period
        out[i] = prev
    return out


def _macd(closes: list[float]) -> dict[str, list[float | None]]:
    """Compute MACD (12, 26, 9)."""
    ema12 = _ema(closes, 12)
    ema26 = _ema(closes, 26)
    n = len(closes)
    macd_line: list[float | None] = [None] * n
    valid_macd: list[float] = []
    valid_indices: list[int] = []
    for i in range(n):
        if ema12[i] is not None and ema26[i] is not None:
            val = ema12[i] - ema26[i]
            macd_line[i] = val
            valid_macd.append(val)
            valid_indices.append(i)
    signal_line: list[float | None] = [None] * n
    histogram: list[float | None] = [None] * n
    sig_vals = _ema(valid_macd, 9)
    for idx_in_valid, orig_idx in enumerate(valid_indices):
        if sig_vals[idx_in_valid] is not None:
            signal_line[orig_idx] = sig_vals[idx_in_valid]
            histogram[orig_idx] = macd_line[orig_idx] - sig_vals[idx_in_valid]
    return {"macd": macd_line, "signal": signal_line, "hist": histogram}


def _detect_psx_edge_cases(candles: list[Candle], atr_vals: list[float | None], vol_sma: list[float | None], timeframe: str) -> dict[str, Any]:
    """
    Detect PSX-specific edge cases on recent and active candles:
    1. Upper / Lower Circuit Breaker Locks (flat candle or >= ~7.4% cap move with frozen range)
    2. Abnormal Overnight / Ex-Dividend (XD) Gaps (> 2.5 * ATR or > 4% unexplained gap)
    3. Low-Liquidity / Wick-Trap Candles (small body vs large wicks or very low relative volume)
    4. Friday Split Session Awareness (PKT 12:00-14:30 gap on intraday charts)
    """
    n = len(candles)
    if n < 5:
        return {"flags": [], "lock_indices": [], "gap_indices": [], "wick_trap_indices": [], "is_locked_now": False, "risk_level": "HIGH"}

    lock_indices: list[int] = []
    gap_indices: list[int] = []
    wick_trap_indices: list[int] = []
    flags: list[dict[str, str]] = []

    for i in range(1, n):
        c = candles[i]
        prev = candles[i - 1]
        full_range = c.high - c.low
        body = abs(c.close - c.open)
        pct_change = ((c.close - prev.close) / prev.close * 100.0) if prev.close > 0 else 0.0
        atr_prev = atr_vals[i - 1] or atr_vals[i] or (full_range if full_range > 0 else prev.close * 0.02)

        # 1. Circuit Lock / Price Cap detection (PSX circuit breaker typically ~7.5% or Rs 1 on penny stocks)
        is_flat_lock = full_range <= max(prev.close * 0.0008, 1e-6) and abs(pct_change) >= 4.5
        is_cap_hit = abs(pct_change) >= 7.2 and (c.close == c.high or c.close == c.low)
        if is_flat_lock or is_cap_hit:
            lock_indices.append(i)

        # 2. Abnormal Gap / Potential XD (Ex-Dividend) or Halt Gap (measured against prior ATR)
        gap = abs(c.open - prev.close)
        if gap > max(2.5 * atr_prev, prev.close * 0.035):
            gap_indices.append(i)

        # 3. Low-liquidity wick trap (tiny body, huge wicks, weak volume)
        v_avg = vol_sma[i]
        rvol = (c.volume / v_avg) if (v_avg and v_avg > 0) else 1.0
        if full_range > 0 and (body / full_range) < 0.22 and full_range > 1.4 * atr_prev and rvol < 0.9:
            wick_trap_indices.append(i)

    recent_cutoff = max(1, n - 5)
    is_locked_now = (n - 1) in lock_indices
    recent_locks = [idx for idx in lock_indices if idx >= recent_cutoff]
    recent_gaps = [idx for idx in gap_indices if idx >= recent_cutoff]
    recent_traps = [idx for idx in wick_trap_indices if idx >= recent_cutoff]

    if is_locked_now:
        flags.append({
            "type": "CIRCUIT_LOCK",
            "severity": "HIGH",
            "message": "Latest candle shows PSX Circuit Lock (Upper/Lower Cap). Liquidity is frozen; avoid market orders or trusting raw FVGs on this bar."
        })
    elif recent_locks:
        flags.append({
            "type": "RECENT_LOCK",
            "severity": "MEDIUM",
            "message": f"Circuit lock detected in last 5 bars ({len(recent_locks)}x). Gap/FVG zones around lock bars are filtered."
        })

    if recent_gaps:
        last_gap_candle = candles[recent_gaps[-1]]
        prev_gap_candle = candles[recent_gaps[-1] - 1]
        direction = "Gap Down (Check XD / Ex-Dividend)" if last_gap_candle.open < prev_gap_candle.close else "Gap Up (News / Opening Auction)"
        flags.append({
            "type": "ABNORMAL_GAP",
            "severity": "MEDIUM",
            "message": f"{direction} detected (>2.5x ATR). Wait for follow-through close before confirming breakout/breakdown."
        })

    if recent_traps:
        flags.append({
            "type": "WICK_TRAP",
            "severity": "MEDIUM",
            "message": "Low-volume wick rejection / manipulation spike detected recently. Only enter on full candle body close with volume."
        })

    # Friday session check for intraday
    if timeframe in ("15m", "1h", "4h"):
        last_dt_pkt = datetime.fromtimestamp(candles[-1].time, tz=timezone.utc) + PKT_OFFSET
        if last_dt_pkt.weekday() == 4:
            flags.append({
                "type": "FRIDAY_SESSION",
                "severity": "INFO",
                "message": "Friday PSX split-session active (12:00-14:30 PKT break). Midday gap bars do not count as true liquidity sweeps."
            })

    # Average volume liquidity check
    recent_vols = [c.volume for c in candles[-20:]]
    avg_vol = sum(recent_vols) / len(recent_vols) if recent_vols else 0.0
    if avg_vol < 25000:
        flags.append({
            "type": "LOW_LIQUIDITY",
            "severity": "HIGH",
            "message": f"Low average volume ({int(avg_vol):,}). Higher slippage risk; use limit orders inside Order Blocks only."
        })

    risk_level = "HIGH" if any(f["severity"] == "HIGH" for f in flags) else ("MEDIUM" if flags else "LOW")
    return {
        "flags": flags,
        "lock_indices": lock_indices,
        "gap_indices": gap_indices,
        "wick_trap_indices": wick_trap_indices,
        "is_locked_now": is_locked_now,
        "risk_level": risk_level,
    }


def _find_pivots(candles: list[Candle], left: int = 3, right: int = 3) -> tuple[list[dict], list[dict]]:
    """Find confirmed Pivot Highs and Pivot Lows without lookahead leaks beyond `right`."""
    n = len(candles)
    highs: list[dict] = []
    lows: list[dict] = []
    if n < left + right + 1:
        return highs, lows

    for i in range(left, n - right):
        c_high = candles[i].high
        c_low = candles[i].low
        is_ph = all(candles[j].high <= c_high for j in range(i - left, i + right + 1) if j != i)
        is_pl = all(candles[j].low >= c_low for j in range(i - left, i + right + 1) if j != i)
        # Strict inequality on at least one neighbor to avoid flat-top plateau spam
        if is_ph and any(candles[j].high < c_high for j in range(i - left, i + right + 1) if j != i):
            highs.append({"index": i, "time": candles[i].time, "price": c_high})
        if is_pl and any(candles[j].low > c_low for j in range(i - left, i + right + 1) if j != i):
            lows.append({"index": i, "time": candles[i].time, "price": c_low})
    return highs, lows


def _detect_liquidity_and_sweeps(
    candles: list[Candle],
    pivot_highs: list[dict],
    pivot_lows: list[dict],
    atr_vals: list[float | None],
) -> dict[str, Any]:
    """Detect Buy-Side Liquidity (EQH), Sell-Side Liquidity (EQL), and active Liquidity Sweeps."""
    n = len(candles)
    last_atr = next((a for a in reversed(atr_vals) if a is not None), candles[-1].close * 0.02)
    eq_tol = max(last_atr * 0.35, candles[-1].close * 0.004)

    bsl_levels: list[dict] = []
    ssl_levels: list[dict] = []

    # Cluster nearby pivot highs into Equal Highs (BSL)
    for idx in range(max(0, len(pivot_highs) - 10), len(pivot_highs)):
        p1 = pivot_highs[idx]
        matches = [p2 for p2 in pivot_highs[idx + 1 :] if abs(p1["price"] - p2["price"]) <= eq_tol]
        if matches:
            level_price = max([p1["price"]] + [m["price"] for m in matches])
            bsl_levels.append({
                "type": "BSL",
                "price": round(level_price, 2),
                "time": p1["time"],
                "touches": 1 + len(matches),
                "swept": any(candles[k].high > level_price and candles[k].close < level_price for k in range(matches[-1]["index"] + 1, n)),
            })

    # Cluster nearby pivot lows into Equal Lows (SSL)
    for idx in range(max(0, len(pivot_lows) - 10), len(pivot_lows)):
        p1 = pivot_lows[idx]
        matches = [p2 for p2 in pivot_lows[idx + 1 :] if abs(p1["price"] - p2["price"]) <= eq_tol]
        if matches:
            level_price = min([p1["price"]] + [m["price"] for m in matches])
            ssl_levels.append({
                "type": "SSL",
                "price": round(level_price, 2),
                "time": p1["time"],
                "touches": 1 + len(matches),
                "swept": any(candles[k].low < level_price and candles[k].close > level_price for k in range(matches[-1]["index"] + 1, n)),
            })

    # Add recent major swing high / low if no equal clusters formed
    if not bsl_levels and pivot_highs:
        top = max(pivot_highs[-5:], key=lambda x: x["price"])
        bsl_levels.append({"type": "BSL", "price": round(top["price"], 2), "time": top["time"], "touches": 1, "swept": False})
    if not ssl_levels and pivot_lows:
        bot = min(pivot_lows[-5:], key=lambda x: x["price"])
        ssl_levels.append({"type": "SSL", "price": round(bot["price"], 2), "time": bot["time"], "touches": 1, "swept": False})

    # Check recent 5 candles for active Liquidity Sweep (wick grab + close back inside)
    recent_sweeps: list[dict] = []
    lookback_start = max(1, n - 5)
    for k in range(lookback_start, n):
        c = candles[k]
        for lvl in bsl_levels[-4:]:
            if c.high > lvl["price"] and c.close < lvl["price"]:
                recent_sweeps.append({
                    "kind": "BEARISH_BSL_SWEEP",
                    "level": lvl["price"],
                    "time": c.time,
                    "index": k,
                    "description": f"Buy-side liquidity swept above {lvl['price']} & closed back below (Bearish trap)."
                })
        for lvl in ssl_levels[-4:]:
            if c.low < lvl["price"] and c.close > lvl["price"]:
                recent_sweeps.append({
                    "kind": "BULLISH_SSL_SWEEP",
                    "level": lvl["price"],
                    "time": c.time,
                    "index": k,
                    "description": f"Sell-side liquidity swept below {lvl['price']} & closed back above (Bullish institutional grab)."
                })

    return {
        "bsl": bsl_levels[-4:],
        "ssl": ssl_levels[-4:],
        "recent_sweeps": recent_sweeps[-3:],
    }


def analyze_timeframe(candles: list[Candle], timeframe: str) -> dict[str, Any]:
    """
    Run full Market Structure (BOS/CHoCH), Confirmed Breakout/Breakdown,
    Order Blocks, FVGs, Liquidity, Technicals, and Edge-Case checks on a single timeframe.
    """
    n = len(candles)
    if n < 20:
        return {
            "timeframe": timeframe,
            "insufficient_data": True,
            "candle_count": n,
            "trend": "NEUTRAL",
            "signal": "WAIT",
            "confidence": 0,
        }

    closes = [c.close for c in candles]
    volumes = [c.volume for c in candles]
    ema20 = _ema(closes, 20)
    ema50 = _ema(closes, 50)
    ema200 = _ema(closes, 200)
    rsi14 = _rsi(closes, 14)
    atr14 = _atr(candles, 14)
    vol_sma20 = _sma(volumes, 20)
    macd_data = _macd(closes)

    edge_cases = _detect_psx_edge_cases(candles, atr14, vol_sma20, timeframe)
    lock_set = set(edge_cases["lock_indices"])
    gap_set = set(edge_cases["gap_indices"])

    pivot_left = 3 if timeframe in ("15m", "1h", "4h") else 2
    pivot_right = 3 if timeframe in ("15m", "1h", "4h") else 2
    pivot_highs, pivot_lows = _find_pivots(candles, left=pivot_left, right=pivot_right)

    # Market structure & Order Blocks tracking
    trend = 0  # 1 = bullish, -1 = bearish
    structure_events: list[dict] = []
    order_blocks: list[dict] = []
    fvgs: list[dict] = []

    last_swing_high = pivot_highs[0] if pivot_highs else None
    last_swing_low = pivot_lows[0] if pivot_lows else None
    broken_highs: set[int] = set()
    broken_lows: set[int] = set()

    ph_by_confirm = {p["index"] + pivot_right: p for p in pivot_highs}
    pl_by_confirm = {p["index"] + pivot_right: p for p in pivot_lows}

    for i in range(1, n):
        if i in ph_by_confirm:
            last_swing_high = ph_by_confirm[i]
        if i in pl_by_confirm:
            last_swing_low = pl_by_confirm[i]

        c = candles[i]
        v_avg = vol_sma20[i] or (sum(volumes[max(0, i - 10) : i]) / max(1, min(10, i)))
        rvol = (c.volume / v_avg) if v_avg > 0 else 1.0
        full_range = c.high - c.low
        body_ratio = (abs(c.close - c.open) / full_range) if full_range > 0 else 0.0

        # Fair Value Gaps (skip locked/abnormal gap bars to avoid PSX circuit distortions)
        if i >= 2 and i not in lock_set and (i - 1) not in lock_set and i not in gap_set:
            c2 = candles[i - 2]
            if c.low > c2.high and (c.low - c2.high) > (atr14[i] or 0) * 0.2:
                fvgs.append({
                    "type": "BULLISH_FVG",
                    "top": round(c.low, 2),
                    "bottom": round(c2.high, 2),
                    "index": i,
                    "time": c.time,
                    "mitigated": False,
                })
            elif c.high < c2.low and (c2.low - c.high) > (atr14[i] or 0) * 0.2:
                fvgs.append({
                    "type": "BEARISH_FVG",
                    "top": round(c2.low, 2),
                    "bottom": round(c.high, 2),
                    "index": i,
                    "time": c.time,
                    "mitigated": False,
                })

        # Update FVG mitigation
        for fvg in fvgs:
            if not fvg["mitigated"] and i > fvg["index"]:
                if fvg["type"] == "BULLISH_FVG" and c.low <= fvg["bottom"]:
                    fvg["mitigated"] = True
                elif fvg["type"] == "BEARISH_FVG" and c.high >= fvg["top"]:
                    fvg["mitigated"] = True

        # Check confirmed Bullish Breakout (Body Close above swing high, not a locked bar)
        if last_swing_high and last_swing_high["index"] not in broken_highs and i > last_swing_high["index"]:
            if c.close > last_swing_high["price"] and i not in lock_set:
                broken_highs.add(last_swing_high["index"])
                ev_type = "CHoCH" if trend == -1 else "BOS"
                trend = 1
                is_vol_confirmed = rvol >= 1.25 and body_ratio >= 0.35
                structure_events.append({
                    "type": ev_type,
                    "direction": "BULLISH",
                    "price": round(last_swing_high["price"], 2),
                    "close": round(c.close, 2),
                    "index": i,
                    "time": c.time,
                    "rvol": round(rvol, 2),
                    "confirmed": is_vol_confirmed,
                })
                # Locate Bullish Order Block (last bearish candle between swing low/prior move and breakout)
                search_start = max(0, last_swing_high["index"] - 8)
                ob_idx = None
                for j in range(i - 1, search_start - 1, -1):
                    if candles[j].close < candles[j].open and j not in lock_set:
                        ob_idx = j
                        break
                if ob_idx is not None:
                    ob_c = candles[ob_idx]
                    order_blocks.append({
                        "type": "BULLISH_OB",
                        "top": round(max(ob_c.open, ob_c.high), 2),
                        "bottom": round(ob_c.low, 2),
                        "entry": round((max(ob_c.open, ob_c.high) + ob_c.low) / 2.0, 2),
                        "index": ob_idx,
                        "time": ob_c.time,
                        "confirmed_by": ev_type,
                        "rvol": round(rvol, 2),
                        "status": "UNMITIGATED",
                    })

        # Check confirmed Bearish Breakdown (Body Close below swing low)
        if last_swing_low and last_swing_low["index"] not in broken_lows and i > last_swing_low["index"]:
            if c.close < last_swing_low["price"] and i not in lock_set:
                broken_lows.add(last_swing_low["index"])
                ev_type = "CHoCH" if trend == 1 else "BOS"
                trend = -1
                is_vol_confirmed = rvol >= 1.25 and body_ratio >= 0.35
                structure_events.append({
                    "type": ev_type,
                    "direction": "BEARISH",
                    "price": round(last_swing_low["price"], 2),
                    "close": round(c.close, 2),
                    "index": i,
                    "time": c.time,
                    "rvol": round(rvol, 2),
                    "confirmed": is_vol_confirmed,
                })
                search_start = max(0, last_swing_low["index"] - 8)
                ob_idx = None
                for j in range(i - 1, search_start - 1, -1):
                    if candles[j].close > candles[j].open and j not in lock_set:
                        ob_idx = j
                        break
                if ob_idx is not None:
                    ob_c = candles[ob_idx]
                    order_blocks.append({
                        "type": "BEARISH_OB",
                        "top": round(ob_c.high, 2),
                        "bottom": round(min(ob_c.open, ob_c.low), 2),
                        "entry": round((ob_c.high + min(ob_c.open, ob_c.low)) / 2.0, 2),
                        "index": ob_idx,
                        "time": ob_c.time,
                        "confirmed_by": ev_type,
                        "rvol": round(rvol, 2),
                        "status": "UNMITIGATED",
                    })

        # Update Order Block mitigation status on subsequent price action
        for ob in order_blocks:
            if ob["status"] == "MITIGATED" or i <= ob["index"] + 1:
                continue
            if ob["type"] == "BULLISH_OB":
                if c.close < ob["bottom"]:
                    ob["status"] = "MITIGATED"
                elif c.low <= ob["top"]:
                    ob["status"] = "TOUCHED"
            else:
                if c.close > ob["top"]:
                    ob["status"] = "MITIGATED"
                elif c.high >= ob["bottom"]:
                    ob["status"] = "TOUCHED"

    liquidity = _detect_liquidity_and_sweeps(candles, pivot_highs, pivot_lows, atr14)

    # Latest metrics & technical summary
    last_c = candles[-1]
    prev_c = candles[-2]
    last_rsi = rsi14[-1]
    last_atr = atr14[-1] or (last_c.close * 0.02)
    last_vol_sma = vol_sma20[-1] or last_c.volume
    last_rvol = (last_c.volume / last_vol_sma) if last_vol_sma > 0 else 1.0
    last_ema20 = ema20[-1]
    last_ema50 = ema50[-1]
    last_ema200 = ema200[-1]
    last_macd_hist = macd_data["hist"][-1]

    # Technical score (0-100)
    tech_score = 50
    if trend == 1:
        tech_score += 15
    elif trend == -1:
        tech_score -= 15
    if last_ema20 and last_c.close > last_ema20:
        tech_score += 8
    elif last_ema20:
        tech_score -= 8
    if last_ema50 and last_c.close > last_ema50:
        tech_score += 8
    elif last_ema50:
        tech_score -= 8
    if last_ema200 and last_c.close > last_ema200:
        tech_score += 7
    elif last_ema200:
        tech_score -= 7
    if last_rsi is not None:
        if 52 <= last_rsi <= 72:
            tech_score += 7
        elif last_rsi > 78:
            tech_score -= 5  # overbought caution
        elif last_rsi < 30:
            tech_score += 4  # oversold bounce zone
        elif last_rsi < 45:
            tech_score -= 6
    if last_macd_hist is not None:
        tech_score += 5 if last_macd_hist > 0 else -5
    tech_score = max(0, min(100, tech_score))

    # Active unmitigated/touched OBs
    active_bull_obs = [ob for ob in order_blocks if ob["type"] == "BULLISH_OB" and ob["status"] != "MITIGATED"][-3:]
    active_bear_obs = [ob for ob in order_blocks if ob["type"] == "BEARISH_OB" and ob["status"] != "MITIGATED"][-3:]
    active_fvgs = [f for f in fvgs if not f["mitigated"]][-4:]

    # Breakout / Breakdown Confirmation Check on recent 3 bars
    recent_events = [e for e in structure_events if e["index"] >= n - 4]
    breakout_status = "CONSOLIDATION"
    breakout_confirmed = False
    breakout_note = "Price is ranging between key liquidity pools. Wait for a confirmed candle-body close."

    if recent_events:
        latest_ev = recent_events[-1]
        if latest_ev["direction"] == "BULLISH":
            breakout_confirmed = latest_ev["confirmed"] and not edge_cases["is_locked_now"]
            breakout_status = "CONFIRMED_BREAKOUT" if breakout_confirmed else "UNCONFIRMED_BREAKOUT"
            breakout_note = (
                f"Confirmed Bullish {latest_ev['type']} above {latest_ev['price']} (RVOL {latest_ev['rvol']}x, Body Close)."
                if breakout_confirmed
                else f"Bullish {latest_ev['type']} above {latest_ev['price']} lacks strong volume (RVOL {latest_ev['rvol']}x); wait for retest."
            )
        else:
            breakout_confirmed = latest_ev["confirmed"] and not edge_cases["is_locked_now"]
            breakout_status = "CONFIRMED_BREAKDOWN" if breakout_confirmed else "UNCONFIRMED_BREAKDOWN"
            breakout_note = (
                f"Confirmed Bearish {latest_ev['type']} below {latest_ev['price']} (RVOL {latest_ev['rvol']}x, Body Close)."
                if breakout_confirmed
                else f"Bearish {latest_ev['type']} below {latest_ev['price']} has weak volume (RVOL {latest_ev['rvol']}x); watch for liquidity sweep trap."
            )

    early_signal = _detect_early_signals(
        candles=candles,
        pivot_highs=pivot_highs,
        pivot_lows=pivot_lows,
        active_bull_obs=active_bull_obs,
        active_bear_obs=active_bear_obs,
        liquidity=liquidity,
        edge_cases=edge_cases,
        ema20=last_ema20,
        rsi=last_rsi,
        rvol=last_rvol,
        macd_hist=last_macd_hist,
    )

    if not breakout_confirmed and early_signal["active"]:
        if early_signal["side"] == "BUY" and breakout_status in ("CONSOLIDATION", "UNCONFIRMED_BREAKOUT"):
            breakout_status = "SOLID_EARLY_BREAKOUT"
            breakout_note = early_signal["note"]
        elif early_signal["side"] == "SELL" and breakout_status in ("CONSOLIDATION", "UNCONFIRMED_BREAKDOWN"):
            breakout_status = "SOLID_EARLY_BREAKDOWN"
            breakout_note = early_signal["note"]

    # Generate actionable Entry / Stop-Loss / Target trade plan
    trade_plan = _build_trade_plan(
        last_close=last_c.close,
        atr=last_atr,
        trend=trend,
        breakout_status=breakout_status,
        active_bull_obs=active_bull_obs,
        active_bear_obs=active_bear_obs,
        liquidity=liquidity,
        edge_cases=edge_cases,
        tech_score=tech_score,
        early_signal=early_signal,
    )

    trend_label = "BULLISH" if trend == 1 else ("BEARISH" if trend == -1 else "NEUTRAL")
    return {
        "timeframe": timeframe,
        "insufficient_data": False,
        "candle_count": n,
        "last_price": round(last_c.close, 2),
        "change_pct": round(((last_c.close - prev_c.close) / prev_c.close * 100.0) if prev_c.close > 0 else 0.0, 2),
        "trend": trend_label,
        "tech_score": tech_score,
        "breakout_status": breakout_status,
        "breakout_confirmed": breakout_confirmed,
        "breakout_note": breakout_note,
        "early_signal": early_signal,
        "indicators": {
            "rsi14": round(last_rsi, 2) if last_rsi is not None else None,
            "atr14": round(last_atr, 2),
            "rvol": round(last_rvol, 2),
            "ema20": round(last_ema20, 2) if last_ema20 is not None else None,
            "ema50": round(last_ema50, 2) if last_ema50 is not None else None,
            "ema200": round(last_ema200, 2) if last_ema200 is not None else None,
            "macd_hist": round(last_macd_hist, 3) if last_macd_hist is not None else None,
        },
        "series": {
            "candles": [asdict(c) for c in candles[-180:]],
            "ema20": [round(x, 2) if x is not None else None for x in ema20[-180:]],
            "ema50": [round(x, 2) if x is not None else None for x in ema50[-180:]],
            "ema200": [round(x, 2) if x is not None else None for x in ema200[-180:]],
        },
        "smc": {
            "structure_events": structure_events[-12:],
            "bullish_obs": active_bull_obs,
            "bearish_obs": active_bear_obs,
            "fvgs": active_fvgs,
            "bsl": liquidity["bsl"],
            "ssl": liquidity["ssl"],
            "recent_sweeps": liquidity["recent_sweeps"],
        },
        "edge_cases": edge_cases,
        "trade_plan": trade_plan,
    }


def _detect_early_signals(
    candles: list[Candle],
    pivot_highs: list[dict],
    pivot_lows: list[dict],
    active_bull_obs: list[dict],
    active_bear_obs: list[dict],
    liquidity: dict[str, Any],
    edge_cases: dict[str, Any],
    ema20: float | None,
    rsi: float | None,
    rvol: float,
    macd_hist: float | None,
) -> dict[str, Any]:
    """
    Detect SOLID EARLY (anti-fake) Breakout and Breakdown setups before full BOS/CHoCH closes:
    1. Pre-Breakout Coil (price coiling <= 2.6% below resistance/BSL with Higher Lows + RVOL + strong close)
    2. SSL Liquidity Sweep / Bullish OB Reclaim (bottom reversal with strong body & volume)
    3. Pre-Breakdown Squeeze (price <= 2.6% above support/SSL with Lower Highs + heavy sell close)
    4. BSL Trap / Bearish OB Rejection (top trap reversal with bearish close & volume)
    """
    n = len(candles)
    c = candles[-1]
    if edge_cases["is_locked_now"] or (n - 1) in edge_cases["gap_indices"] or (n - 1) in edge_cases["wick_trap_indices"]:
        return {"active": False, "side": "NONE", "kind": "NONE", "quality": 0, "trigger_price": None, "checks": [], "note": ""}

    rng = c.high - c.low
    if rng <= 0:
        return {"active": False, "side": "NONE", "kind": "NONE", "quality": 0, "trigger_price": None, "checks": [], "note": ""}

    body_ratio = abs(c.close - c.open) / rng
    close_pos = (c.close - c.low) / rng  # 1.0 = closed at top, 0.0 = closed at bottom
    sweeps = liquidity.get("recent_sweeps") or []
    has_bull_sweep = any(s["kind"] == "BULLISH_SSL_SWEEP" for s in sweeps)
    has_bear_sweep = any(s["kind"] == "BEARISH_BSL_SWEEP" for s in sweeps)

    higher_lows = len(pivot_lows) >= 2 and pivot_lows[-1]["price"] > pivot_lows[-2]["price"]
    lower_highs = len(pivot_highs) >= 2 and pivot_highs[-1]["price"] < pivot_highs[-2]["price"]

    # Nearest BSL / Swing High above current close
    res_candidates = [l["price"] for l in (liquidity.get("bsl") or []) if l["price"] > c.close]
    if pivot_highs:
        res_candidates.extend([p["price"] for p in pivot_highs[-3:] if p["price"] > c.close])
    nearest_res = min(res_candidates) if res_candidates else None

    # Nearest SSL / Swing Low below current close
    sup_candidates = [l["price"] for l in (liquidity.get("ssl") or []) if l["price"] < c.close]
    if pivot_lows:
        sup_candidates.extend([p["price"] for p in pivot_lows[-3:] if p["price"] < c.close])
    nearest_sup = max(sup_candidates) if sup_candidates else None

    # --- CHECK 1: SOLID EARLY BULLISH ---
    is_strong_bull_candle = c.close > c.open and body_ratio >= 0.42 and close_pos >= 0.62
    in_bull_ob = any(ob["bottom"] * 0.995 <= c.low <= ob["top"] * 1.01 for ob in active_bull_obs)
    dist_to_res = ((nearest_res - c.close) / c.close) if nearest_res else 999.0

    # A) Pre-breakout coil right under resistance
    is_bull_coil = (
        is_strong_bull_candle
        and 0.001 <= dist_to_res <= 0.028
        and rvol >= 1.15
        and (higher_lows or (ema20 is not None and c.close > ema20))
        and (rsi is None or rsi < 74)
    )
    # B) SSL sweep or Bullish OB reclaim
    is_bull_reclaim = (
        is_strong_bull_candle
        and (has_bull_sweep or (in_bull_ob and higher_lows))
        and rvol >= 1.05
    )

    if is_bull_coil or is_bull_reclaim:
        checks = [
            f"Strong Bull Close ({int(close_pos * 100)}% of range)",
            f"Body {int(body_ratio * 100)}% (No Wick Fake)",
            f"Volume {rvol}x SMA",
        ]
        if higher_lows:
            checks.append("Higher Lows Structure")
        if has_bull_sweep:
            checks.append("SSL Liquidity Swept")
        if in_bull_ob:
            checks.append("Bullish OB Support")
        if macd_hist is not None and macd_hist > 0:
            checks.append("MACD Bullish")

        kind = "EARLY_PRE_BREAKOUT_COIL" if is_bull_coil else "EARLY_SSL_OB_RECLAIM"
        trig = round(nearest_res, 2) if nearest_res else round(c.high, 2)
        quality = min(96, 66 + len(checks) * 5 + (6 if rvol >= 1.4 else 0))
        note = (
            f"SOLID EARLY BUY: Coiling {round(dist_to_res * 100, 1)}% below breakout trigger {trig} (RVOL {rvol}x, Strong Close)."
            if is_bull_coil
            else f"SOLID EARLY BUY: {'SSL Sweep + ' if has_bull_sweep else ''}Bullish OB Reclaim before BOS at {trig} (RVOL {rvol}x)."
        )
        return {
            "active": True,
            "side": "BUY",
            "kind": kind,
            "quality": quality,
            "trigger_price": trig,
            "checks": checks,
            "note": note,
        }

    # --- CHECK 2: SOLID EARLY BEARISH ---
    is_strong_bear_candle = c.close < c.open and body_ratio >= 0.42 and close_pos <= 0.38
    in_bear_ob = any(ob["bottom"] * 0.99 <= c.high <= ob["top"] * 1.005 for ob in active_bear_obs)
    dist_to_sup = ((c.close - nearest_sup) / c.close) if nearest_sup else 999.0

    is_bear_squeeze = (
        is_strong_bear_candle
        and 0.001 <= dist_to_sup <= 0.028
        and rvol >= 1.15
        and (lower_highs or (ema20 is not None and c.close < ema20))
        and (rsi is None or rsi > 26)
    )
    is_bear_reject = (
        is_strong_bear_candle
        and (has_bear_sweep or (in_bear_ob and lower_highs))
        and rvol >= 1.05
    )

    if is_bear_squeeze or is_bear_reject:
        checks = [
            f"Heavy Bear Close ({int((1 - close_pos) * 100)}% bottom)",
            f"Body {int(body_ratio * 100)}% (Real Supply)",
            f"Volume {rvol}x SMA",
        ]
        if lower_highs:
            checks.append("Lower Highs Structure")
        if has_bear_sweep:
            checks.append("BSL Trap Swept")
        if in_bear_ob:
            checks.append("Bearish OB Rejection")
        if macd_hist is not None and macd_hist < 0:
            checks.append("MACD Bearish")

        kind = "EARLY_PRE_BREAKDOWN_SQUEEZE" if is_bear_squeeze else "EARLY_BSL_OB_REJECT"
        trig = round(nearest_sup, 2) if nearest_sup else round(c.low, 2)
        quality = min(96, 66 + len(checks) * 5 + (6 if rvol >= 1.4 else 0))
        note = (
            f"SOLID EARLY SELL: Pressing {round(dist_to_sup * 100, 1)}% above breakdown trigger {trig} (RVOL {rvol}x, Heavy Close)."
            if is_bear_squeeze
            else f"SOLID EARLY SELL: {'BSL Trap + ' if has_bear_sweep else ''}Supply OB Rejection before breakdown at {trig} (RVOL {rvol}x)."
        )
        return {
            "active": True,
            "side": "SELL",
            "kind": kind,
            "quality": quality,
            "trigger_price": trig,
            "checks": checks,
            "note": note,
        }

    return {"active": False, "side": "NONE", "kind": "NONE", "quality": 0, "trigger_price": None, "checks": [], "note": ""}


def _build_trade_plan(
    last_close: float,
    atr: float,
    trend: int,
    breakout_status: str,
    active_bull_obs: list[dict],
    active_bear_obs: list[dict],
    liquidity: dict[str, Any],
    edge_cases: dict[str, Any],
    tech_score: int = 50,
    early_signal: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build concrete BUY/SELL signal, Tier (CONFIRMED vs SOLID_EARLY), Entry, Stop-Loss, TP1, TP2."""
    if edge_cases["is_locked_now"]:
        return {
            "signal_side": "WAIT",
            "signal_tier": "WAIT",
            "signal_tag": "LOCKED — DO NOT TRADE",
            "signal_strength": 0,
            "trigger_price": None,
            "action": "HOLD / NO ENTRY (CIRCUIT LOCK)",
            "bias": "CAUTION",
            "entry_zone": "Locked",
            "stop_loss": None,
            "tp1": None,
            "tp2": None,
            "rr": None,
            "reason": "Stock is at PSX upper/lower lock. Wait for normal liquidity & spread to resume.",
        }

    early = early_signal or {"active": False, "side": "NONE"}
    sweeps = liquidity.get("recent_sweeps") or []
    has_bull_sweep = any(s["kind"] == "BULLISH_SSL_SWEEP" for s in sweeps)
    has_bear_sweep = any(s["kind"] == "BEARISH_BSL_SWEEP" for s in sweeps)

    near_bull_ob = next((ob for ob in reversed(active_bull_obs) if ob["bottom"] <= last_close <= ob["top"] + atr * 1.2), None)
    near_bear_ob = next((ob for ob in reversed(active_bear_obs) if ob["bottom"] - atr * 1.2 <= last_close <= ob["top"]), None)

    is_early_buy = early.get("active") and early.get("side") == "BUY"
    is_early_sell = early.get("active") and early.get("side") == "SELL"

    # Bullish setup (Confirmed Breakout, Solid Early Buy, SSL Sweep reversal, or Bullish Trend + Bullish OB)
    if breakout_status == "CONFIRMED_BREAKOUT" or is_early_buy or has_bull_sweep or (trend == 1 and (near_bull_ob or active_bull_obs or tech_score >= 60)):
        ob = near_bull_ob or (active_bull_obs[-1] if active_bull_obs else None)
        if ob:
            entry = last_close if is_early_buy else (ob["top"] if last_close > ob["top"] else last_close)
            stop_loss = round(ob["bottom"] - atr * 0.4, 2)
            risk = max(entry - stop_loss, atr * 0.8)
            entry = round(entry, 2)
            stop_loss = round(entry - risk, 2)
            tp1 = round(entry + risk * 2.0, 2)
            tp2 = round(entry + risk * 3.0, 2)
            if liquidity["bsl"]:
                nearest_bsl = max(liquidity["bsl"], key=lambda x: x["price"])["price"]
                if nearest_bsl > entry * 1.03:
                    tp1 = round(nearest_bsl, 2)

            if breakout_status == "CONFIRMED_BREAKOUT":
                tier = "CONFIRMED"
                tag = "BUY • CONFIRMED BREAKOUT"
                action = "STRONG BUY (CONFIRMED BREAKOUT)"
                strength = min(100, tech_score + 20)
            elif is_early_buy:
                tier = "SOLID_EARLY"
                tag = "EARLY BUY • PRE-BREAKOUT" if early["kind"] == "EARLY_PRE_BREAKOUT_COIL" else "EARLY BUY • OB/SWEEP RECLAIM"
                action = f"SOLID EARLY BUY (Trigger: {early.get('trigger_price')})"
                strength = max(tech_score, early.get("quality", 72))
            elif has_bull_sweep:
                tier = "CONFIRMED"
                tag = "BUY • SSL LIQUIDITY SWEEP"
                action = "BUY (LIQUIDITY SWEEP + OB)"
                strength = min(100, tech_score + 16)
            elif near_bull_ob:
                tier = "CONFIRMED"
                tag = "BUY • BULLISH OB RETEST"
                action = "BUY ON OB SUPPORT"
                strength = min(100, tech_score + 14)
            else:
                tier = "CONFIRMED"
                tag = "BUY • BULLISH TREND + OB"
                action = "BUY ON OB PULLBACK"
                strength = tech_score

            return {
                "signal_side": "BUY",
                "signal_tier": tier,
                "signal_tag": tag,
                "signal_strength": strength,
                "trigger_price": early.get("trigger_price") if is_early_buy else None,
                "action": action,
                "bias": "BULLISH",
                "entry_zone": f"{entry} (Early) | OB: {ob['bottom']}–{ob['top']}" if is_early_buy else f"{ob['bottom']} – {ob['top']} (Optimal: {entry})",
                "entry": entry,
                "stop_loss": stop_loss,
                "tp1": tp1,
                "tp2": tp2,
                "rr": f"1:{round((tp1 - entry) / risk, 1)} / 1:3.0",
                "reason": early["note"] if is_early_buy else (f"{tag}: Bullish OB ({ob['bottom']}-{ob['top']})" + (" + SSL Sweep" if has_bull_sweep else "") + "."),
            }

        entry = round(last_close, 2)
        stop_loss = round(entry - atr * 1.4, 2)
        risk = max(entry - stop_loss, 0.01)
        if is_early_buy:
            tier = "SOLID_EARLY"
            tag = "EARLY BUY • PRE-BREAKOUT"
            action = f"SOLID EARLY BUY (Trigger: {early.get('trigger_price')})"
            strength = max(tech_score, early.get("quality", 72))
            reason = early["note"]
        else:
            tier = "CONFIRMED"
            tag = "BUY • CONFIRMED BREAKOUT" if breakout_status == "CONFIRMED_BREAKOUT" else ("BUY • SSL SWEEP" if has_bull_sweep else "BUY • MOMENTUM")
            action = "CONFIRMED BREAKOUT BUY" if breakout_status == "CONFIRMED_BREAKOUT" else "BUY / WATCH PULLBACK"
            strength = min(100, tech_score + (15 if breakout_status == "CONFIRMED_BREAKOUT" else 5))
            reason = "Bullish momentum & structure aligned; use ATR-based stop below support."
        return {
            "signal_side": "BUY",
            "signal_tier": tier,
            "signal_tag": tag,
            "signal_strength": strength,
            "trigger_price": early.get("trigger_price") if is_early_buy else None,
            "action": action,
            "bias": "BULLISH",
            "entry_zone": f"{round(entry - atr * 0.4, 2)} – {entry}",
            "entry": entry,
            "stop_loss": stop_loss,
            "tp1": round(entry + risk * 2.0, 2),
            "tp2": round(entry + risk * 3.0, 2),
            "rr": "1:2.0 / 1:3.0",
            "reason": reason,
        }

    # Bearish setup (Confirmed Breakdown, Solid Early Sell, BSL Trap Sweep, or Bearish Trend + Bearish OB)
    if breakout_status == "CONFIRMED_BREAKDOWN" or is_early_sell or has_bear_sweep or (trend == -1 and (near_bear_ob or active_bear_obs or tech_score <= 42)):
        ob = near_bear_ob or (active_bear_obs[-1] if active_bear_obs else None)
        if ob:
            entry = last_close if is_early_sell else (ob["bottom"] if last_close < ob["bottom"] else last_close)
            stop_loss = round(ob["top"] + atr * 0.4, 2)
            risk = max(stop_loss - entry, atr * 0.8)
            entry = round(entry, 2)
            stop_loss = round(entry + risk, 2)
            tp1 = round(max(0.01, entry - risk * 2.0), 2)
            tp2 = round(max(0.01, entry - risk * 3.0), 2)

            if breakout_status == "CONFIRMED_BREAKDOWN":
                tier = "CONFIRMED"
                tag = "SELL • CONFIRMED BREAKDOWN"
                action = "STRONG SELL / EXIT (BREAKDOWN)"
                strength = min(100, (100 - tech_score) + 20)
            elif is_early_sell:
                tier = "SOLID_EARLY"
                tag = "EARLY SELL • PRE-BREAKDOWN" if early["kind"] == "EARLY_PRE_BREAKDOWN_SQUEEZE" else "EARLY SELL • BSL/OB REJECT"
                action = f"SOLID EARLY SELL / EXIT (Trigger: {early.get('trigger_price')})"
                strength = max(100 - tech_score, early.get("quality", 72))
            elif has_bear_sweep:
                tier = "CONFIRMED"
                tag = "SELL • BSL LIQUIDITY TRAP"
                action = "SELL / EXIT (BSL SWEEP)"
                strength = min(100, (100 - tech_score) + 16)
            elif near_bear_ob:
                tier = "CONFIRMED"
                tag = "SELL • BEARISH OB REJECT"
                action = "SELL AT SUPPLY OB"
                strength = min(100, (100 - tech_score) + 14)
            else:
                tier = "CONFIRMED"
                tag = "SELL • BEARISH TREND + OB"
                action = "SELL / AVOID LONGS"
                strength = 100 - tech_score

            return {
                "signal_side": "SELL",
                "signal_tier": tier,
                "signal_tag": tag,
                "signal_strength": strength,
                "trigger_price": early.get("trigger_price") if is_early_sell else None,
                "action": action,
                "bias": "BEARISH",
                "entry_zone": f"{entry} (Early Exit) | OB: {ob['bottom']}–{ob['top']}" if is_early_sell else f"{ob['bottom']} – {ob['top']} (Resistance: {entry})",
                "entry": entry,
                "stop_loss": stop_loss,
                "tp1": tp1,
                "tp2": tp2,
                "rr": "1:2.0 / 1:3.0",
                "reason": early["note"] if is_early_sell else (f"{tag}: Bearish OB ({ob['bottom']}-{ob['top']})" + (" + BSL Sweep" if has_bear_sweep else "") + "."),
            }

        entry = round(last_close, 2)
        stop_loss = round(entry + atr * 1.4, 2)
        risk = max(stop_loss - entry, 0.01)
        if is_early_sell:
            tier = "SOLID_EARLY"
            tag = "EARLY SELL • PRE-BREAKDOWN"
            action = f"SOLID EARLY SELL / EXIT (Trigger: {early.get('trigger_price')})"
            strength = max(100 - tech_score, early.get("quality", 72))
            reason = early["note"]
        else:
            tier = "CONFIRMED"
            tag = "SELL • CONFIRMED BREAKDOWN" if breakout_status == "CONFIRMED_BREAKDOWN" else "SELL • BEARISH STRUCTURE"
            action = "CONFIRMED BREAKDOWN — SELL / EXIT"
            strength = min(100, (100 - tech_score) + 10)
            reason = "Bearish market structure; exit longs & wait for SSL sweep + Bullish CHoCH."
        return {
            "signal_side": "SELL",
            "signal_tier": tier,
            "signal_tag": tag,
            "signal_strength": strength,
            "trigger_price": early.get("trigger_price") if is_early_sell else None,
            "action": action,
            "bias": "BEARISH",
            "entry_zone": f"{entry} – {round(entry + atr * 0.4, 2)}",
            "entry": entry,
            "stop_loss": stop_loss,
            "tp1": round(max(0.01, entry - risk * 2.0), 2),
            "tp2": round(max(0.01, entry - risk * 3.0), 2),
            "rr": "1:2.0 / 1:3.0",
            "reason": reason,
        }

    return {
        "signal_side": "WAIT",
        "signal_tier": "WAIT",
        "signal_tag": "WAIT • CONSOLIDATION",
        "signal_strength": 50,
        "trigger_price": None,
        "action": "WAIT — NO CLEAR EDGE",
        "bias": "NEUTRAL",
        "entry_zone": "Wait for BOS / Sweep",
        "entry": None,
        "stop_loss": None,
        "tp1": None,
        "tp2": None,
        "rr": None,
        "reason": "Neutral structure across key levels. Wait for confirmed candle close above BSL or below SSL.",
    }


def compute_mtf_confluence(mtf_results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Combine 15m, 1h, 4h, 1d, 1w, 1M analyses into an overall MTF Confluence matrix & score."""
    weights = {"15m": 1, "1h": 1.5, "4h": 2, "1d": 2.5, "1w": 2, "1M": 1.5}
    weighted_score = 0.0
    total_weight = 0.0
    matrix = []

    for tf in TIMEFRAMES:
        res = mtf_results.get(tf)
        if not res or res.get("insufficient_data"):
            matrix.append({
                "timeframe": tf,
                "trend": "N/A",
                "breakout_status": "INSUFFICIENT_DATA",
                "tech_score": None,
                "rsi14": None,
                "rvol": None,
                "active_obs": 0,
                "edge_risk": "N/A",
            })
            continue
        w = weights[tf]
        weighted_score += res["tech_score"] * w
        total_weight += w
        matrix.append({
            "timeframe": tf,
            "trend": res["trend"],
            "breakout_status": res["breakout_status"],
            "tech_score": res["tech_score"],
            "rsi14": res["indicators"]["rsi14"],
            "rvol": res["indicators"]["rvol"],
            "active_obs": len(res["smc"]["bullish_obs"]) + len(res["smc"]["bearish_obs"]),
            "edge_risk": res["edge_cases"]["risk_level"],
        })

    avg_score = round(weighted_score / total_weight, 1) if total_weight > 0 else 50.0
    bull_tfs = sum(1 for row in matrix if row["trend"] == "BULLISH")
    bear_tfs = sum(1 for row in matrix if row["trend"] == "BEARISH")
    bias = "STRONG BULLISH" if avg_score >= 68 else ("BULLISH" if avg_score >= 56 else ("STRONG BEARISH" if avg_score <= 32 else ("BEARISH" if avg_score <= 44 else "NEUTRAL")))

    return {
        "mtf_score": avg_score,
        "mtf_bias": bias,
        "bullish_tf_count": bull_tfs,
        "bearish_tf_count": bear_tfs,
        "matrix": matrix,
    }
