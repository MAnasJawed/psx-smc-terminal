"""
PSX Fundamentals, Corporate Announcements Parser, and Sentiment Scorer.
Fetches company profile/ratios/announcements from dps.psx.com.pk/company/{SYMBOL}
with clean offline reference fallback when network is unavailable.
"""

from __future__ import annotations
from html.parser import HTMLParser
import re
import time
from typing import Any

from psx_data import _http_get_text


_BULLISH_KEYWORDS = {
    "cash dividend": 18, "dividend": 14, "bonus": 15, "profit": 12,
    "earnings growth": 14, "record revenue": 15, "buyback": 18,
    "expansion": 10, "commission": 10, "discovery": 16, "contract": 12,
    "approval": 8, "surplus": 10, "export": 8, "higher": 7,
}

_BEARISH_KEYWORDS = {
    "loss": -16, "suspension": -20, "shutdown": -18, "default": -25,
    "delisting": -25, "penalty": -14, "winding up": -25, "decline": -10,
    "curtailment": -12, "plant closure": -16, "right issue": -8, "rights issue": -8,
    "litigation": -10, "delay": -7, "deficit": -10,
}

_DEMO_FUNDAMENTALS: dict[str, dict[str, Any]] = {
    "OGDC": {"sector": "Oil & Gas Exploration", "pe": 4.2, "eps": 51.4, "div_yield": 6.8, "mkt_cap": "924B PKR", "free_float": "15%", "note": "Circular debt reforms & tight gas pricing tailwinds"},
    "PPL": {"sector": "Oil & Gas Exploration", "pe": 4.6, "eps": 39.2, "div_yield": 4.5, "mkt_cap": "495B PKR", "free_float": "25%", "note": "Strong E&P cash collections"},
    "LUCK": {"sector": "Cement", "pe": 9.1, "eps": 125.0, "div_yield": 1.8, "mkt_cap": "334B PKR", "free_float": "35%", "note": "Diversified cement, autos & power holdings"},
    "ENGRO": {"sector": "Fertilizer / Conglomerate", "pe": 7.8, "eps": 55.6, "div_yield": 8.4, "mkt_cap": "233B PKR", "free_float": "45%", "note": "High payout conglomerate with stable cashflows"},
    "FFC": {"sector": "Fertilizer", "pe": 7.4, "eps": 48.0, "div_yield": 9.2, "mkt_cap": "451B PKR", "free_float": "55%", "note": "Consistent quarterly dividend payer"},
    "MEBL": {"sector": "Islamic Commercial Bank", "pe": 5.2, "eps": 47.6, "div_yield": 10.5, "mkt_cap": "444B PKR", "free_float": "25%", "note": "Industry-leading ROE & CASA deposit base"},
    "HBL": {"sector": "Commercial Bank", "pe": 4.3, "eps": 39.0, "div_yield": 9.5, "mkt_cap": "246B PKR", "free_float": "40%", "note": "Deep value P/B discount with strong dividend"},
    "SYS": {"sector": "Technology & IT Exports", "pe": 18.5, "eps": 31.8, "div_yield": 1.3, "mkt_cap": "172B PKR", "free_float": "55%", "note": "USD export revenue hedge against PKR depreciation"},
    "HUBC": {"sector": "Power Generation", "pe": 3.9, "eps": 34.2, "div_yield": 11.0, "mkt_cap": "174B PKR", "free_float": "75%", "note": "High dividend yield; watch IPP tariff renegotiations"},
    "PSO": {"sector": "Oil & Gas Marketing", "pe": 6.5, "eps": 55.8, "div_yield": 3.1, "mkt_cap": "170B PKR", "free_float": "45%", "note": "Inventory gains & receivable recovery sensitive"},
}

_FUND_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


class _PSXCompanyHTMLParser(HTMLParser):
    """Lightweight stdlib HTML text extractor for dps.psx.com.pk/company/{SYMBOL}."""

    def __init__(self) -> None:
        super().__init__()
        self.in_script_or_style = False
        self.texts: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._cur_href: str | None = None
        self._cur_link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("script", "style", "noscript"):
            self.in_script_or_style = True
        if tag == "a":
            attr_dict = dict(attrs)
            self._cur_href = attr_dict.get("href")
            self._cur_link_text = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "noscript"):
            self.in_script_or_style = False
        if tag == "a" and self._cur_href:
            label = " ".join(self._cur_link_text).strip()
            if label:
                self.links.append((label, self._cur_href))
            self._cur_href = None
            self._cur_link_text = []

    def handle_data(self, data: str) -> None:
        if self.in_script_or_style:
            return
        cleaned = " ".join(data.split())
        if cleaned:
            self.texts.append(cleaned)
            if self._cur_href is not None:
                self._cur_link_text.append(cleaned)


def score_announcement_sentiment(title: str) -> tuple[str, int]:
    """Classify a PSX corporate announcement headline into BULLISH / NEUTRAL / BEARISH."""
    low = title.lower()
    score = 0
    for kw, weight in _BULLISH_KEYWORDS.items():
        if kw in low:
            score += weight
    for kw, weight in _BEARISH_KEYWORDS.items():
        if kw in low:
            score += weight
    if score >= 8:
        return "BULLISH", score
    if score <= -8:
        return "BEARISH", score
    return "NEUTRAL", score


def _extract_metric_from_tokens(tokens: list[str], label_patterns: list[str], skip_years: bool = False) -> str | None:
    """Find label in flat HTML text tokens and return the adjacent numeric/value token."""
    for i, tok in enumerate(tokens):
        low = tok.lower()
        if any(pat in low for pat in label_patterns):
            for j in range(i + 1, min(len(tokens), i + 4)):
                cand = tokens[j].strip()
                if not cand or not any(ch.isdigit() for ch in cand) or len(cand) > 28:
                    continue
                if skip_years and re.fullmatch(r"20\d{2}", cand):
                    continue
                return cand
    return None


def _parse_float(val: str | None) -> float | None:
    if not val:
        return None
    m = re.search(r"-?\d[\d,]*\.?\d*", val)
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", ""))
    except ValueError:
        return None


def get_fundamentals_and_sentiment(symbol: str, technical_snapshot: dict[str, Any]) -> dict[str, Any]:
    """
    Retrieve PSX fundamentals + announcements from dps.psx.com.pk/company/{SYMBOL},
    score Fundamental Health + Market/News Sentiment, and combine with Technicals.
    """
    sym = symbol.strip().upper().replace("PSX:", "")
    now = time.time()
    cached_raw = _FUND_CACHE.get(sym)
    parsed_live: dict[str, Any] | None = None

    if cached_raw and (now - cached_raw[0] < 300):
        parsed_live = cached_raw[1]
    else:
        html = _http_get_text(f"https://dps.psx.com.pk/company/{sym}", timeout=7)
        if html and len(html) > 500:
            parser = _PSXCompanyHTMLParser()
            parser.feed(html)
            tokens = parser.texts
            pe_str = _extract_metric_from_tokens(tokens, ["p/e ratio", "pe ratio", "p/e (ttm)"])
            mkt_cap_str = _extract_metric_from_tokens(tokens, ["market cap"])
            free_float_str = _extract_metric_from_tokens(tokens, ["free float"])
            high_52w = _extract_metric_from_tokens(tokens, ["52-week", "52 week"])
            eps_str = _extract_metric_from_tokens(tokens, ["earnings per share", "eps"], skip_years=True)
            div_str = _extract_metric_from_tokens(tokens, ["dividend yield", "payout"])

            announcements = []
            for label, href in parser.links:
                if any(k in label.lower() for k in ("dividend", "board", "financial", "result", "material", "meeting", "book closure", "notice", "bonus", "acquisition")):
                    s_label, s_pts = score_announcement_sentiment(label)
                    full_url = href if href.startswith("http") else f"https://dps.psx.com.pk{href}"
                    announcements.append({"title": label[:120], "sentiment": s_label, "score": s_pts, "url": full_url})
                if len(announcements) >= 6:
                    break

            if any([pe_str, mkt_cap_str, free_float_str, announcements]):
                parsed_live = {
                    "source": "LIVE_PSX_DPS",
                    "pe": _parse_float(pe_str),
                    "eps": _parse_float(eps_str),
                    "div_yield": _parse_float(div_str),
                    "market_cap": mkt_cap_str or "N/A",
                    "free_float": free_float_str or "N/A",
                    "range_52w": high_52w or "N/A",
                    "announcements": announcements,
                }
                _FUND_CACHE[sym] = (now, parsed_live)

    if parsed_live:
        fundamentals = parsed_live
    else:
        demo = _DEMO_FUNDAMENTALS.get(sym, {
            "sector": "PSX Listed Equity",
            "pe": 7.5,
            "eps": 18.4,
            "div_yield": 5.0,
            "mkt_cap": "N/A (Offline)",
            "free_float": "35%",
            "note": "Offline reference profile — connect internet for live dps.psx.com.pk ratios & announcements.",
        })
        fundamentals = {
            "source": "OFFLINE_REFERENCE",
            "sector": demo["sector"],
            "pe": demo["pe"],
            "eps": demo["eps"],
            "div_yield": demo["div_yield"],
            "market_cap": demo["mkt_cap"],
            "free_float": demo["free_float"],
            "range_52w": "N/A (Offline)",
            "note": demo.get("note", ""),
            "announcements": [
                {"title": f"{sym}: Quarterly Financial Results & Cash Payout Review (Sample Offline Notice)", "sentiment": "BULLISH", "score": 14, "url": f"https://dps.psx.com.pk/company/{sym}"},
                {"title": f"{sym}: Notice of Board of Directors Meeting (Sample Offline Notice)", "sentiment": "NEUTRAL", "score": 0, "url": f"https://dps.psx.com.pk/company/{sym}"},
            ],
        }

    # Fundamental Health Score (0-100)
    fund_score = 55
    pe = fundamentals.get("pe")
    eps = fundamentals.get("eps")
    div_y = fundamentals.get("div_yield")

    if pe is not None:
        if 0 < pe <= 7.0:
            fund_score += 18
        elif 7.0 < pe <= 12.0:
            fund_score += 10
        elif pe > 22.0 or pe < 0:
            fund_score -= 12
    if eps is not None:
        fund_score += 10 if eps > 0 else -18
    if div_y is not None:
        if div_y >= 8.0:
            fund_score += 12
        elif div_y >= 4.0:
            fund_score += 6
    fund_score = max(0, min(100, fund_score))

    # Sentiment Score (0-100) combining Announcement NLP + Price/Volume Flow + RSI momentum
    sent_score = 50
    ann_sum = sum(a.get("score", 0) for a in fundamentals.get("announcements", []))
    sent_score += max(-20, min(20, ann_sum))

    rvol = technical_snapshot.get("indicators", {}).get("rvol") or 1.0
    chg = technical_snapshot.get("change_pct") or 0.0
    rsi = technical_snapshot.get("indicators", {}).get("rsi14") or 50.0

    # Volume-weighted price flow sentiment
    if chg > 1.0 and rvol >= 1.2:
        sent_score += 15
    elif chg > 0:
        sent_score += 6
    elif chg < -1.0 and rvol >= 1.2:
        sent_score -= 15
    elif chg < 0:
        sent_score -= 6

    if rsi >= 65:
        sent_score += 8
    elif rsi <= 35:
        sent_score -= 8

    sent_score = max(0, min(100, sent_score))
    sent_label = "GREED / BULLISH" if sent_score >= 65 else ("OPTIMISTIC" if sent_score >= 55 else ("FEAR / BEARISH" if sent_score <= 35 else ("CAUTIOUS" if sent_score <= 45 else "NEUTRAL")))

    fund_label = "STRONG VALUE" if fund_score >= 75 else ("HEALTHY" if fund_score >= 58 else ("WEAK / OVERVALUED" if fund_score <= 40 else "FAIR"))

    return {
        "fundamentals": fundamentals,
        "fundamental_score": fund_score,
        "fundamental_rating": fund_label,
        "sentiment": {
            "score": sent_score,
            "label": sent_label,
            "rvol": rvol,
            "price_change_pct": chg,
            "announcements": fundamentals.get("announcements", []),
        },
    }
