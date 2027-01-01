"""
PSX Data Loader:
1. Complete PSX Symbol Directory (all 550+ PSX equities, ETFs, Modarabas, REITs, Indices)
   fetched live from dps.psx.com.pk/symbols + cached locally + broad built-in fallback.
2. Live OHLCV fetch from PSX Data Portal (dps.psx.com.pk) + Yahoo Finance (.KA) fallback.
3. Resampling engine for 15m, 1h, 4h, 1d, 1w, 1M timeframes.
4. TradingView / PSX CSV parser & deterministic offline fallback (tagged OFFLINE_DEMO).
"""

from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone, timedelta
import html as html_lib
import io
import json
import math
from pathlib import Path
import random
import re
import ssl
import time
from typing import Any
import urllib.request

from smc_engine import Candle, TIMEFRAMES


PKT_OFFSET = timedelta(hours=5)
SYMBOLS_CACHE_FILE = Path(__file__).resolve().parent / "psx_symbols_cache.json"

# Broad built-in directory covering Large-Cap, Mid-Cap, Small-Cap, Penny & ETFs across all PSX sectors
BUILTIN_PSX_SYMBOLS: list[dict[str, Any]] = [
    # Indices
    {"symbol": "KSE100", "name": "KSE-100 Benchmark Index", "sector": "Index", "type": "INDEX"},
    {"symbol": "KSE30", "name": "KSE-30 Index", "sector": "Index", "type": "INDEX"},
    {"symbol": "KMI30", "name": "KMI-30 Islamic Index", "sector": "Index", "type": "INDEX"},
    # Oil & Gas Exploration
    {"symbol": "OGDC", "name": "Oil & Gas Development Company Limited", "sector": "Oil & Gas Exploration Companies", "type": "EQUITY"},
    {"symbol": "PPL", "name": "Pakistan Petroleum Limited", "sector": "Oil & Gas Exploration Companies", "type": "EQUITY"},
    {"symbol": "MARI", "name": "Mari Energies Limited (Mari Petroleum)", "sector": "Oil & Gas Exploration Companies", "type": "EQUITY"},
    {"symbol": "POL", "name": "Pakistan Oilfields Limited", "sector": "Oil & Gas Exploration Companies", "type": "EQUITY"},
    # Oil & Gas Marketing & Refineries
    {"symbol": "PSO", "name": "Pakistan State Oil Company Limited", "sector": "Oil & Gas Marketing Companies", "type": "EQUITY"},
    {"symbol": "SNGP", "name": "Sui Northern Gas Pipelines Limited", "sector": "Oil & Gas Marketing Companies", "type": "EQUITY"},
    {"symbol": "SSGC", "name": "Sui Southern Gas Company Limited", "sector": "Oil & Gas Marketing Companies", "type": "EQUITY"},
    {"symbol": "APL", "name": "Attock Petroleum Limited", "sector": "Oil & Gas Marketing Companies", "type": "EQUITY"},
    {"symbol": "HASCOL", "name": "Hascol Petroleum Limited", "sector": "Oil & Gas Marketing Companies", "type": "EQUITY"},
    {"symbol": "HTL", "name": "Hi-Tech Lubricants Limited", "sector": "Oil & Gas Marketing Companies", "type": "EQUITY"},
    {"symbol": "BPL", "name": "Burshane LPG (Pakistan) Limited", "sector": "Oil & Gas Marketing Companies", "type": "EQUITY"},
    {"symbol": "ATRL", "name": "Attock Refinery Limited", "sector": "Refinery", "type": "EQUITY"},
    {"symbol": "PRL", "name": "Pakistan Refinery Limited", "sector": "Refinery", "type": "EQUITY"},
    {"symbol": "NRL", "name": "National Refinery Limited", "sector": "Refinery", "type": "EQUITY"},
    {"symbol": "CNERGY", "name": "Cnergyico PK Limited (Byco Petroleum)", "sector": "Refinery", "type": "EQUITY"},
    # Commercial Banks
    {"symbol": "MEBL", "name": "Meezan Bank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "HBL", "name": "Habib Bank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "UBL", "name": "United Bank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "MCB", "name": "MCB Bank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "BAFL", "name": "Bank Alfalah Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "BAHL", "name": "Bank AL Habib Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "ABL", "name": "Allied Bank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "NBP", "name": "National Bank of Pakistan", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "AKBL", "name": "Askari Bank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "FABL", "name": "Faysal Bank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "BOP", "name": "The Bank of Punjab", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "BIPL", "name": "BankIslami Pakistan Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "JSBL", "name": "JS Bank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "SNBL", "name": "Soneri Bank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "BOK", "name": "The Bank of Khyber", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "HMB", "name": "Habib Metropolitan Bank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "SCBPL", "name": "Standard Chartered Bank (Pakistan) Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    {"symbol": "SILK", "name": "Silkbank Limited", "sector": "Commercial Banks", "type": "EQUITY"},
    # Cement
    {"symbol": "LUCK", "name": "Lucky Cement Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "DGKC", "name": "D. G. Khan Cement Company Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "MLCF", "name": "Maple Leaf Cement Factory Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "FCCL", "name": "Fauji Cement Company Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "CHCC", "name": "Cherat Cement Company Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "PIOC", "name": "Pioneer Cement Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "KOHC", "name": "Kohat Cement Company Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "BWCL", "name": "Bestway Cement Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "ACPL", "name": "Attock Cement Pakistan Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "FLYNG", "name": "Flying Cement Company Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "POWER", "name": "Power Cement Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "THCCL", "name": "Thatta Cement Company Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "GWLC", "name": "Gharibwal Cement Limited", "sector": "Cement", "type": "EQUITY"},
    {"symbol": "DCL", "name": "Dewan Cement Limited", "sector": "Cement", "type": "EQUITY"},
    # Fertilizer & Chemical
    {"symbol": "ENGRO", "name": "Engro Corporation Limited", "sector": "Fertilizer", "type": "EQUITY"},
    {"symbol": "FFC", "name": "Fauji Fertilizer Company Limited", "sector": "Fertilizer", "type": "EQUITY"},
    {"symbol": "EFERT", "name": "Engro Fertilizers Limited", "sector": "Fertilizer", "type": "EQUITY"},
    {"symbol": "FATIMA", "name": "Fatima Fertilizer Company Limited", "sector": "Fertilizer", "type": "EQUITY"},
    {"symbol": "FFBL", "name": "Fauji Fertilizer Bin Qasim Limited", "sector": "Fertilizer", "type": "EQUITY"},
    {"symbol": "AGL", "name": "Agritech Limited", "sector": "Fertilizer", "type": "EQUITY"},
    {"symbol": "LCI", "name": "Lucky Core Industries Limited (ICI Pakistan)", "sector": "Chemical", "type": "EQUITY"},
    {"symbol": "EPCL", "name": "Engro Polymer & Chemicals Limited", "sector": "Chemical", "type": "EQUITY"},
    {"symbol": "LOTCHEM", "name": "Lotte Chemical Pakistan Limited", "sector": "Chemical", "type": "EQUITY"},
    {"symbol": "DOL", "name": "Descon Oxychem Limited", "sector": "Chemical", "type": "EQUITY"},
    {"symbol": "SPL", "name": "Sitara Peroxide Limited", "sector": "Chemical", "type": "EQUITY"},
    {"symbol": "NICL", "name": "Nimir Industrial Chemicals Limited", "sector": "Chemical", "type": "EQUITY"},
    {"symbol": "GCIL", "name": "Ghani Chemical Industries Limited", "sector": "Chemical", "type": "EQUITY"},
    # Technology & Communication
    {"symbol": "SYS", "name": "Systems Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "TRG", "name": "TRG Pakistan Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "AIRLINK", "name": "Air Link Communication Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "AVN", "name": "Avanceon Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "NETSOL", "name": "NETSOL Technologies Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "OCTOPUS", "name": "Octopus Digital Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "PTC", "name": "Pakistan Telecommunication Company Limited (PTCL)", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "WTL", "name": "WorldCall Telecom Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "TELE", "name": "Telecard Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "HUMNL", "name": "Hum Network Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "MDTL", "name": "Media Times Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    {"symbol": "SYM", "name": "Symmetry Group Limited", "sector": "Technology & Communication", "type": "EQUITY"},
    # Power Generation & Distribution
    {"symbol": "HUBC", "name": "The Hub Power Company Limited", "sector": "Power Generation & Distribution", "type": "EQUITY"},
    {"symbol": "KEL", "name": "K-Electric Limited", "sector": "Power Generation & Distribution", "type": "EQUITY"},
    {"symbol": "KAPCO", "name": "Kot Addu Power Company Limited", "sector": "Power Generation & Distribution", "type": "EQUITY"},
    {"symbol": "LPL", "name": "Lalpir Power Limited", "sector": "Power Generation & Distribution", "type": "EQUITY"},
    {"symbol": "PKGP", "name": "Pakgen Power Limited", "sector": "Power Generation & Distribution", "type": "EQUITY"},
    {"symbol": "NCPL", "name": "Nishat Chunian Power Limited", "sector": "Power Generation & Distribution", "type": "EQUITY"},
    {"symbol": "NPL", "name": "Nishat Power Limited", "sector": "Power Generation & Distribution", "type": "EQUITY"},
    {"symbol": "SPWL", "name": "Saif Power Limited", "sector": "Power Generation & Distribution", "type": "EQUITY"},
    {"symbol": "KOHE", "name": "Kohinoor Energy Limited", "sector": "Power Generation & Distribution", "type": "EQUITY"},
    # Automobile & Parts
    {"symbol": "INDU", "name": "Indus Motor Company Limited (Toyota)", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "HCAR", "name": "Honda Atlas Cars (Pakistan) Limited", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "PSMC", "name": "Pak Suzuki Motor Company Limited", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "SAZEW", "name": "Sazgar Engineering Works Limited", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "MTL", "name": "Millat Tractors Limited", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "AGTL", "name": "Al-Ghazi Tractors Limited", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "GAL", "name": "Ghandhara Automobiles Limited", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "GHNI", "name": "Ghandhara Industries Limited", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "DFML", "name": "Dewan Farooque Motors Limited", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "ATLH", "name": "Atlas Honda Limited", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "HINO", "name": "Hinopak Motors Limited", "sector": "Automobile Assembler", "type": "EQUITY"},
    {"symbol": "PTL", "name": "Panther Tyres Limited", "sector": "Automobile Parts & Accessories", "type": "EQUITY"},
    {"symbol": "GTYR", "name": "Ghandhara Tyre and Rubber Company Limited", "sector": "Automobile Parts & Accessories", "type": "EQUITY"},
    {"symbol": "THALL", "name": "Thal Limited", "sector": "Automobile Parts & Accessories", "type": "EQUITY"},
    {"symbol": "EXIDE", "name": "Exide Pakistan Limited", "sector": "Automobile Parts & Accessories", "type": "EQUITY"},
    {"symbol": "ATBA", "name": "Atlas Battery Limited", "sector": "Automobile Parts & Accessories", "type": "EQUITY"},
    # Engineering & Steel
    {"symbol": "ISL", "name": "International Steels Limited", "sector": "Engineering", "type": "EQUITY"},
    {"symbol": "INIL", "name": "International Industries Limited", "sector": "Engineering", "type": "EQUITY"},
    {"symbol": "MUGHAL", "name": "Mughal Iron & Steel Industries Limited", "sector": "Engineering", "type": "EQUITY"},
    {"symbol": "ASTL", "name": "Amreli Steels Limited", "sector": "Engineering", "type": "EQUITY"},
    {"symbol": "ASL", "name": "Aisha Steel Mills Limited", "sector": "Engineering", "type": "EQUITY"},
    {"symbol": "ITTEFAQ", "name": "Ittefaq Iron Industries Limited", "sector": "Engineering", "type": "EQUITY"},
    {"symbol": "CSAP", "name": "Crescent Steel & Allied Products Limited", "sector": "Engineering", "type": "EQUITY"},
    {"symbol": "PAEL", "name": "Pak Elektron Limited (PEL)", "sector": "Cable & Electrical Goods", "type": "EQUITY"},
    {"symbol": "WAVES", "name": "Waves Corporation Limited", "sector": "Cable & Electrical Goods", "type": "EQUITY"},
    {"symbol": "PCAL", "name": "Pakistan Cables Limited", "sector": "Cable & Electrical Goods", "type": "EQUITY"},
    # Food, Pharma, Textile, Glass, Paper, Misc, REITs & ETFs
    {"symbol": "NESTLE", "name": "Nestlé Pakistan Limited", "sector": "Food & Personal Care Products", "type": "EQUITY"},
    {"symbol": "UPFL", "name": "Unilever Pakistan Foods Limited", "sector": "Food & Personal Care Products", "type": "EQUITY"},
    {"symbol": "COLG", "name": "Colgate-Palmolive (Pakistan) Limited", "sector": "Food & Personal Care Products", "type": "EQUITY"},
    {"symbol": "NATF", "name": "National Foods Limited", "sector": "Food & Personal Care Products", "type": "EQUITY"},
    {"symbol": "FCEPL", "name": "FrieslandCampina Engro Pakistan Limited", "sector": "Food & Personal Care Products", "type": "EQUITY"},
    {"symbol": "FFL", "name": "Fauji Foods Limited", "sector": "Food & Personal Care Products", "type": "EQUITY"},
    {"symbol": "UNITY", "name": "Unity Foods Limited", "sector": "Food & Personal Care Products", "type": "EQUITY"},
    {"symbol": "TREET", "name": "Treet Corporation Limited", "sector": "Food & Personal Care Products", "type": "EQUITY"},
    {"symbol": "TOMCL", "name": "The Organic Meat Company Limited", "sector": "Food & Personal Care Products", "type": "EQUITY"},
    {"symbol": "PREMA", "name": "At-Tahur Limited (Prema)", "sector": "Food & Personal Care Products", "type": "EQUITY"},
    {"symbol": "SEPL", "name": "The Searle Company Limited", "sector": "Pharmaceuticals", "type": "EQUITY"},
    {"symbol": "ABOT", "name": "Abbott Laboratories (Pakistan) Limited", "sector": "Pharmaceuticals", "type": "EQUITY"},
    {"symbol": "GLAXO", "name": "GlaxoSmithKline Pakistan Limited", "sector": "Pharmaceuticals", "type": "EQUITY"},
    {"symbol": "HINOON", "name": "Highnoon Laboratories Limited", "sector": "Pharmaceuticals", "type": "EQUITY"},
    {"symbol": "FEROZS", "name": "Ferozsons Laboratories Limited", "sector": "Pharmaceuticals", "type": "EQUITY"},
    {"symbol": "AGP", "name": "AGP Limited", "sector": "Pharmaceuticals", "type": "EQUITY"},
    {"symbol": "CPHL", "name": "Citi Pharma Limited", "sector": "Pharmaceuticals", "type": "EQUITY"},
    {"symbol": "IBLHL", "name": "IBL HealthCare Limited", "sector": "Pharmaceuticals", "type": "EQUITY"},
    {"symbol": "ILP", "name": "Interloop Limited", "sector": "Textile Composite", "type": "EQUITY"},
    {"symbol": "NML", "name": "Nishat Mills Limited", "sector": "Textile Composite", "type": "EQUITY"},
    {"symbol": "NCL", "name": "Nishat (Chunian) Limited", "sector": "Textile Composite", "type": "EQUITY"},
    {"symbol": "GATM", "name": "Gul Ahmed Textile Mills Limited", "sector": "Textile Composite", "type": "EQUITY"},
    {"symbol": "KTML", "name": "Kohinoor Textile Mills Limited", "sector": "Textile Composite", "type": "EQUITY"},
    {"symbol": "ANL", "name": "Azgard Nine Limited", "sector": "Textile Composite", "type": "EQUITY"},
    {"symbol": "TGL", "name": "Tariq Glass Industries Limited", "sector": "Glass & Ceramics", "type": "EQUITY"},
    {"symbol": "GHGL", "name": "Ghani Glass Limited", "sector": "Glass & Ceramics", "type": "EQUITY"},
    {"symbol": "STCL", "name": "Shabbir Tiles & Ceramics Limited", "sector": "Glass & Ceramics", "type": "EQUITY"},
    {"symbol": "PKGS", "name": "Packages Limited", "sector": "Paper, Board & Packaging", "type": "EQUITY"},
    {"symbol": "CEPB", "name": "Century Paper & Board Mills Limited", "sector": "Paper, Board & Packaging", "type": "EQUITY"},
    {"symbol": "PAKT", "name": "Pakistan Tobacco Company Limited", "sector": "Tobacco", "type": "EQUITY"},
    {"symbol": "SHFA", "name": "Shifa International Hospitals Limited", "sector": "Miscellaneous", "type": "EQUITY"},
    {"symbol": "PSX", "name": "Pakistan Stock Exchange Limited", "sector": "Investment Banks / Companies", "type": "EQUITY"},
    {"symbol": "JSCL", "name": "Jahangir Siddiqui & Co. Limited", "sector": "Investment Banks / Companies", "type": "EQUITY"},
    {"symbol": "TPLP", "name": "TPL Properties Limited", "sector": "Property", "type": "EQUITY"},
    {"symbol": "PACE", "name": "Pace (Pakistan) Limited", "sector": "Property", "type": "EQUITY"},
    {"symbol": "DCR", "name": "Dolmen City REIT", "sector": "Real Estate Investment Trust", "type": "EQUITY"},
    {"symbol": "PIAA", "name": "Pakistan International Airlines Corp. (A)", "sector": "Transport", "type": "EQUITY"},
    {"symbol": "PIBTL", "name": "Pakistan International Bulk Terminal Limited", "sector": "Transport", "type": "EQUITY"},
    {"symbol": "PICT", "name": "Pakistan International Container Terminal", "sector": "Transport", "type": "EQUITY"},
    {"symbol": "MZNPETF", "name": "Meezan Pakistan ETF", "sector": "Exchange Traded Funds", "type": "ETF"},
    {"symbol": "MIIETF", "name": "Mahaana Islamic Index ETF", "sector": "Exchange Traded Funds", "type": "ETF"},
    {"symbol": "NBPGETF", "name": "NBP Pakistan Growth ETF", "sector": "Exchange Traded Funds", "type": "ETF"},
    {"symbol": "UBLPETF", "name": "UBL Pakistan Enterprise ETF", "sector": "Exchange Traded Funds", "type": "ETF"},
]

DEFAULT_PSX_WATCHLIST = [
    item for item in BUILTIN_PSX_SYMBOLS[:25] if item["symbol"] not in ("KSE30", "KMI30")
]

_BASE_DEMO_PRICES = {
    "OGDC": 215.0, "PPL": 182.0, "MARI": 695.0, "POL": 610.0,
    "LUCK": 1140.0, "DGKC": 98.5, "MLCF": 47.0, "FCCL": 38.2,
    "ENGRO": 435.0, "FFC": 355.0, "EFERT": 212.0, "FATIMA": 74.0,
    "MEBL": 248.0, "HBL": 168.0, "MCB": 272.0, "UBL": 378.0, "BOP": 9.8,
    "SYS": 590.0, "TRG": 64.5, "WTL": 1.65, "AIRLINK": 195.0,
    "HUBC": 134.0, "PSO": 362.0, "KEL": 5.4, "SAZEW": 1120.0,
    "PAEL": 41.5, "PRL": 34.0, "CNERGY": 6.8, "KSE100": 114500.0,
}

_CACHE: dict[str, tuple[float, Any]] = {}
CACHE_TTL_SECONDS = 120


def _http_get_text(url: str, timeout: int = 8) -> str | None:
    """Perform HTTP GET with browser headers."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept": "application/json,text/html,application/xhtml+xml,*/*",
        },
    )
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except Exception:
        return None


def _http_get_json(url: str, timeout: int = 8) -> Any | None:
    text = _http_get_text(url, timeout=timeout)
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


def _resample_candles(candles: list[Candle], target_tf: str) -> list[Candle]:
    """Resample chronological OHLCV candles into 15m, 1h, 4h, 1d, 1w, or 1M."""
    if not candles:
        return []
    candles = sorted(candles, key=lambda c: c.time)

    if target_tf in ("15m", "1h", "4h"):
        sec_map = {"15m": 900, "1h": 3600, "4h": 14400}
        step = sec_map[target_tf]
        buckets: dict[int, list[Candle]] = {}
        for c in candles:
            bucket_ts = (c.time // step) * step
            buckets.setdefault(bucket_ts, []).append(c)
        return _merge_buckets(buckets)

    if target_tf == "1d":
        buckets_d: dict[int, list[Candle]] = {}
        for c in candles:
            dt = datetime.fromtimestamp(c.time, tz=timezone.utc) + PKT_OFFSET
            day_start = datetime(dt.year, dt.month, dt.day, tzinfo=timezone.utc) - PKT_OFFSET
            buckets_d.setdefault(int(day_start.timestamp()), []).append(c)
        return _merge_buckets(buckets_d)

    if target_tf == "1w":
        buckets_w: dict[int, list[Candle]] = {}
        for c in candles:
            dt = datetime.fromtimestamp(c.time, tz=timezone.utc) + PKT_OFFSET
            monday = dt - timedelta(days=dt.weekday())
            wk_start = datetime(monday.year, monday.month, monday.day, tzinfo=timezone.utc) - PKT_OFFSET
            buckets_w.setdefault(int(wk_start.timestamp()), []).append(c)
        return _merge_buckets(buckets_w)

    if target_tf == "1M":
        buckets_m: dict[int, list[Candle]] = {}
        for c in candles:
            dt = datetime.fromtimestamp(c.time, tz=timezone.utc) + PKT_OFFSET
            m_start = datetime(dt.year, dt.month, 1, tzinfo=timezone.utc) - PKT_OFFSET
            buckets_m.setdefault(int(m_start.timestamp()), []).append(c)
        return _merge_buckets(buckets_m)

    return candles


def _merge_buckets(buckets: dict[int, list[Candle]]) -> list[Candle]:
    out: list[Candle] = []
    for ts in sorted(buckets.keys()):
        grp = buckets[ts]
        out.append(
            Candle(
                time=ts,
                open=grp[0].open,
                high=max(g.high for g in grp),
                low=min(g.low for g in grp),
                close=grp[-1].close,
                volume=sum(g.volume for g in grp),
            )
        )
    return out


def _fetch_psx_dps_eod(symbol: str) -> list[Candle]:
    """Fetch EOD OHLCV history from dps.psx.com.pk/timeseries/eod/{SYMBOL}."""
    url = f"https://dps.psx.com.pk/timeseries/eod/{symbol}"
    payload = _http_get_json(url)
    if not payload or payload.get("status") != 1 or not isinstance(payload.get("data"), list):
        return []
    candles: list[Candle] = []
    for row in payload["data"]:
        try:
            if len(row) >= 6:
                ts, o, h, l, c, v = int(row[0]), float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
            elif len(row) >= 4:
                ts = int(row[0])
                c = float(row[1])
                v = float(row[2])
                o = float(row[3])
                h = max(o, c)
                l = min(o, c)
            elif len(row) >= 2:
                ts = int(row[0])
                c = float(row[1])
                v = float(row[2]) if len(row) > 2 else 0.0
                o = h = l = c
            else:
                continue
            if ts > 10_000_000_000:
                ts //= 1000
            candles.append(Candle(time=ts, open=o, high=h, low=l, close=c, volume=v))
        except (ValueError, TypeError):
            continue
    candles.sort(key=lambda x: x.time)
    return candles


def _fetch_psx_dps_intraday(symbol: str) -> list[Candle]:
    """Fetch intraday ticks from dps.psx.com.pk/timeseries/int/{SYMBOL} and build 15m bars."""
    url = f"https://dps.psx.com.pk/timeseries/int/{symbol}"
    payload = _http_get_json(url)
    if not payload or payload.get("status") != 1 or not isinstance(payload.get("data"), list):
        return []
    ticks: list[Candle] = []
    for row in payload["data"]:
        try:
            ts = int(row[0])
            if ts > 10_000_000_000:
                ts //= 1000
            price = float(row[1])
            vol = float(row[2]) if len(row) > 2 else 0.0
            ticks.append(Candle(time=ts, open=price, high=price, low=price, close=price, volume=vol))
        except (ValueError, TypeError, IndexError):
            continue
    return _resample_candles(ticks, "15m")


def _fetch_yahoo_psx(symbol: str, interval: str, range_str: str) -> list[Candle]:
    """Fetch PSX stock data via Yahoo Finance (.KA suffix) or index (^KSE100)."""
    y_sym = "^KSE100" if symbol.upper() in ("KSE100", "KSE-100") else f"{symbol.upper()}.KA"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{y_sym}?interval={interval}&range={range_str}"
    payload = _http_get_json(url)
    if not payload:
        return []
    try:
        res = payload["chart"]["result"][0]
        timestamps = res.get("timestamp") or []
        quote = res["indicators"]["quote"][0]
        opens = quote.get("open") or []
        highs = quote.get("high") or []
        lows = quote.get("low") or []
        closes = quote.get("close") or []
        vols = quote.get("volume") or []
        out: list[Candle] = []
        for i, ts in enumerate(timestamps):
            o, h, l, c = opens[i], highs[i], lows[i], closes[i]
            v = vols[i] if i < len(vols) and vols[i] is not None else 0.0
            if None in (o, h, l, c):
                continue
            out.append(Candle(time=int(ts), open=float(o), high=float(h), low=float(l), close=float(c), volume=float(v)))
        return out
    except Exception:
        return []


def _generate_demo_candles(symbol: str) -> dict[str, list[Candle]]:
    """Generate realistic deterministic PSX multi-timeframe candles for offline/testing mode."""
    seed = sum(ord(ch) for ch in symbol.upper()) * 131
    rng = random.Random(seed)
    base_price = _BASE_DEMO_PRICES.get(symbol.upper(), 15.0 + (seed % 220))
    now = int(time.time())
    end_ts = (now // 900) * 900

    def build_series(count: int, step_sec: int, vol_base: float, drift: float, volatility: float) -> list[Candle]:
        arr: list[Candle] = []
        price = base_price * (0.68 if step_sec >= 86400 else 0.91)
        start = end_ts - count * step_sec
        for i in range(count):
            ts = start + i * step_sec
            wave = math.sin(i / 18.0) * volatility * 0.45 + math.sin(i / 53.0) * volatility * 0.35
            shock = rng.gauss(drift, volatility)
            is_impulse = (i % 47 == 0)
            if is_impulse:
                shock *= 2.4
            o = price
            c = max(0.5, o * (1.0 + wave + shock))
            wick_up = abs(rng.gauss(0, volatility * 0.55)) * o
            wick_dn = abs(rng.gauss(0, volatility * 0.55)) * o
            h = max(o, c) + wick_up
            l = max(0.4, min(o, c) - wick_dn)
            v = max(1000.0, vol_base * rng.uniform(0.55, 1.45) * (2.6 if is_impulse else 1.0))
            arr.append(Candle(time=ts, open=round(o, 2), high=round(h, 2), low=round(l, 2), close=round(c, 2), volume=round(v, 0)))
            price = c
        return arr

    c15m = build_series(720, 900, 85_000, 0.0002, 0.0065)
    c1d = build_series(1100, 86400, 2_400_000, 0.0005, 0.017)

    if c15m and c1d:
        scale = c1d[-1].close / c15m[-1].close
        c15m = [
            Candle(
                time=c.time,
                open=round(c.open * scale, 2),
                high=round(c.high * scale, 2),
                low=round(c.low * scale, 2),
                close=round(c.close * scale, 2),
                volume=c.volume,
            )
            for c in c15m
        ]

    return {
        "15m": c15m,
        "1h": _resample_candles(c15m, "1h"),
        "4h": _resample_candles(c15m, "4h"),
        "1d": c1d,
        "1w": _resample_candles(c1d, "1w"),
        "1M": _resample_candles(c1d, "1M"),
    }


def _fetch_sarmaaya_snapshot(symbol: str) -> dict[str, Any] | None:
    """Fetch live session OHLC, volume, and 52-week range from sarmaaya.pk for stocks lacking Yahoo .KA."""
    sym = symbol.strip().upper()
    html_text = _http_get_text(f"https://sarmaaya.pk/psx/company/{sym}", timeout=6)
    if not html_text:
        return None
    m = re.search(
        r'\\"close\\":([\d.]+),\\"low\\":([\d.]+),\\"high\\":([\d.]+),\\"volume\\":(\d+),\\"change\\":(-?[\d.]+),\\"change_percentage\\":(-?[\d.]+).*?\\"high52\\":([\d.]+),\\"low52\\":([\d.]+)',
        html_text,
    )
    if not m:
        return None
    try:
        close_p, low_p, high_p, vol, chg, chg_pct, h52, l52 = (
            float(m.group(1)), float(m.group(2)), float(m.group(3)), int(m.group(4)),
            float(m.group(5)), float(m.group(6)), float(m.group(7)), float(m.group(8)),
        )
        return {
            "close": close_p,
            "low": low_p if low_p > 0 else close_p,
            "high": high_p if high_p > 0 else close_p,
            "open": round(close_p - chg, 2) if close_p - chg > 0 else close_p,
            "volume": vol,
            "change": chg,
            "change_pct": chg_pct,
            "high52": h52,
            "low52": l52,
        }
    except (ValueError, TypeError):
        return None


def _get_screener_quote(symbol: str) -> dict[str, Any] | None:
    """Look up real PSX screener quote metadata (price, change%, market cap, P/E) for a symbol."""
    sym = symbol.strip().upper()
    for item in get_psx_symbols_directory()["symbols"]:
        if item["symbol"] == sym:
            return item
    return None


def get_mtf_candles(
    symbol: str,
    force_refresh: bool = False,
    include_intraday: bool = True,
    allow_demo: bool = False,
) -> dict[str, Any]:
    """Fetch multi-timeframe OHLCV data for a PSX symbol across 15m, 1h, 4h, 1d, 1w, 1M."""
    sym = symbol.strip().upper().replace("PSX:", "")
    cache_key = f"mtf:{sym}:{'full' if include_intraday else 'eod'}:{'demo' if allow_demo else 'live'}"
    now = time.time()
    if not force_refresh and cache_key in _CACHE:
        cached_at, cached_val = _CACHE[cache_key]
        if now - cached_at < CACHE_TTL_SECONDS:
            return cached_val

    source_notes: list[str] = []
    data_mode = "LIVE"
    screener_quote = _get_screener_quote(sym)

    if include_intraday:
        with ThreadPoolExecutor(max_workers=3) as pool:
            f_d = pool.submit(_fetch_yahoo_psx, sym, "1d", "5y")
            f_15 = pool.submit(_fetch_yahoo_psx, sym, "15m", "60d")
            f_60 = pool.submit(_fetch_yahoo_psx, sym, "60m", "365d")
            daily_candles = f_d.result()
            c15m = f_15.result()
            c1h = f_60.result()
    else:
        daily_candles = _fetch_yahoo_psx(sym, "1d", "2y")
        c15m, c1h = [], []

    if len(daily_candles) >= 40:
        source_notes.append("Yahoo Finance (.KA) Daily")
    else:
        dps_eod = _fetch_psx_dps_eod(sym)
        if len(dps_eod) >= 40:
            daily_candles = dps_eod
            source_notes.append("PSX DPS EOD")

    if c15m and not c1h:
        c1h = _resample_candles(c15m, "1h")
    if c15m or c1h:
        source_notes.append("Intraday 15m/1h/4h Live")

    if len(daily_candles) >= 40:
        mtf: dict[str, list[Candle]] = {
            "15m": c15m if len(c15m) >= 30 else [],
            "1h": c1h if len(c1h) >= 30 else [],
            "4h": _resample_candles(c1h or c15m, "4h") if (c1h or c15m) else [],
            "1d": daily_candles,
            "1w": _resample_candles(daily_candles, "1w"),
            "1M": _resample_candles(daily_candles, "1M"),
        }
        if not mtf["15m"] and not mtf["1h"]:
            data_mode = "LIVE_EOD_ONLY"
    elif allow_demo:
        data_mode = "OFFLINE_DEMO"
        source_notes = ["Offline Demo Simulation"]
        mtf = _generate_demo_candles(sym)
    else:
        data_mode = "NO_OHLCV_HISTORY"
        live_snap = _fetch_sarmaaya_snapshot(sym)
        if live_snap:
            source_notes = [
                f"Live PSX Session (PKR {live_snap['close']}, 52W: {live_snap['low52']}–{live_snap['high52']}) via Sarmaaya/PSX — Upload CSV for multi-day SMC"
            ]
        elif screener_quote and screener_quote.get("price"):
            source_notes = [
                f"Real PSX Screener Price (PKR {screener_quote['price']}) loaded; Yahoo (.KA) lacks historical candles for {sym} — upload TradingView CSV"
            ]
        else:
            source_notes = [f"No live OHLCV chart feed found on Yahoo (.KA) for {sym} — upload TradingView CSV"]
        mtf = {tf: [] for tf in TIMEFRAMES}

    result = {
        "symbol": sym,
        "data_mode": data_mode,
        "source": " + ".join(source_notes),
        "fetched_at": datetime.now(timezone.utc).astimezone(timezone(PKT_OFFSET)).strftime("%Y-%m-%d %H:%M PKT"),
        "screener_quote": screener_quote,
        "live_snapshot": live_snap if data_mode == "NO_OHLCV_HISTORY" else None,
        "timeframes": mtf,
    }
    _CACHE[cache_key] = (now, result)
    return result


def parse_csv_candles(csv_text: str, base_tf: str = "1d") -> dict[str, list[Candle]]:
    """Parse TradingView or generic OHLCV CSV text and build available resampled timeframes."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        raise ValueError("CSV file has no header row.")

    norm_map = {name.strip().lower(): name for name in reader.fieldnames}
    time_col = norm_map.get("time") or norm_map.get("date") or norm_map.get("datetime") or norm_map.get("timestamp")
    open_col = norm_map.get("open")
    high_col = norm_map.get("high")
    low_col = norm_map.get("low")
    close_col = norm_map.get("close")
    vol_col = norm_map.get("volume") or norm_map.get("vol")

    if not all([time_col, open_col, high_col, low_col, close_col]):
        raise ValueError("CSV must contain columns: time/date, open, high, low, close.")

    candles: list[Candle] = []
    for row in reader:
        try:
            raw_t = str(row[time_col]).strip()
            if raw_t.isdigit():
                ts = int(raw_t)
                if ts > 10_000_000_000:
                    ts //= 1000
            else:
                raw_t_clean = raw_t.replace("Z", "+00:00")
                ts = int(datetime.fromisoformat(raw_t_clean).timestamp()) if ("T" in raw_t_clean or " " in raw_t_clean) else int(datetime.strptime(raw_t[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp())
            o = float(row[open_col])
            h = float(row[high_col])
            l = float(row[low_col])
            c = float(row[close_col])
            v = float(row[vol_col]) if (vol_col and row.get(vol_col)) else 0.0
            candles.append(Candle(time=ts, open=o, high=h, low=l, close=c, volume=v))
        except Exception:
            continue

    if len(candles) < 20:
        raise ValueError(f"Only parsed {len(candles)} valid candles; need at least 20.")

    candles.sort(key=lambda x: x.time)
    tf_order = list(TIMEFRAMES)
    start_idx = tf_order.index(base_tf) if base_tf in tf_order else 3
    mtf: dict[str, list[Candle]] = {tf: [] for tf in TIMEFRAMES}
    mtf[tf_order[start_idx]] = candles
    for idx in range(start_idx + 1, len(tf_order)):
        mtf[tf_order[idx]] = _resample_candles(candles, tf_order[idx])
    return mtf


def _fetch_psx_screener_directory() -> list[dict[str, Any]]:
    """
    Parse ALL 760+ PSX listed symbols (smallest to largest cap) from https://dps.psx.com.pk/screener
    including short symbol, full company name (data-title), sector name, market cap, price, and P/E.
    """
    html_text = _http_get_text("https://dps.psx.com.pk/screener", timeout=12)
    if not html_text or len(html_text) < 10_000:
        return []

    # Extract sector code -> sector name mapping from <select> options
    sector_map: dict[str, str] = {}
    for code, label in re.findall(r'<option[^>]*value=["\'](\d{4})["\'][^>]*>([^<]+)</option>', html_text):
        clean_label = html_lib.unescape(label).strip().title()
        sector_map[code] = clean_label

    records: list[dict[str, Any]] = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html_text, re.S):
        sym_m = re.search(r'href="/company/([^"]+)"[^>]*data-title="([^"]*)"', tr)
        if not sym_m:
            continue
        sym = html_lib.unescape(sym_m.group(1)).strip().upper()
        name = html_lib.unescape(sym_m.group(2)).strip() or sym

        tds = re.findall(r"<td([^>]*)>(.*?)</td>", tr, re.S)
        if len(tds) < 8:
            continue

        sec_code = re.sub(r"<[^>]+>", "", tds[1][1]).strip()
        sector_name = sector_map.get(sec_code, sec_code or "PSX Listed")
        if sec_code == "0837" or "ETF" in sym:
            sec_type = "ETF"
        elif sym.endswith("R") and "RIGHT" in name.upper():
            sec_type = "RIGHTS"
        else:
            sec_type = "EQUITY"

        def _data_order(td_attrs: str) -> float:
            m = re.search(r'data-order="([^"]+)"', td_attrs)
            if not m:
                return 0.0
            try:
                return float(m.group(1))
            except ValueError:
                return 0.0

        mkt_cap_num = _data_order(tds[3][0])
        mkt_cap_str = re.sub(r"<[^>]+>", "", tds[3][1]).strip()
        price_num = _data_order(tds[4][0])
        chg_num = round(_data_order(tds[5][0]), 2)
        pe_num = round(_data_order(tds[7][0]), 2)

        records.append({
            "symbol": sym,
            "name": name,
            "sector": sector_name,
            "type": sec_type,
            "market_cap": mkt_cap_str,
            "market_cap_num": mkt_cap_num,
            "price": price_num,
            "change_pct": chg_num,
            "pe": pe_num,
        })
    return records


def _normalize_psx_symbol_records(raw_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize and deduplicate PSX symbol metadata items (keeping equities, ETFs, and indices)."""
    merged: dict[str, dict[str, Any]] = {}
    for base in BUILTIN_PSX_SYMBOLS:
        merged[base["symbol"]] = {
            **base,
            "market_cap": base.get("market_cap", "-"),
            "market_cap_num": base.get("market_cap_num", 0.0),
            "price": base.get("price", 0.0),
        }

    for item in raw_items:
        sym = str(item.get("symbol") or "").strip().upper()
        if not sym:
            continue
        is_debt = bool(item.get("isDebt"))
        is_etf = bool(item.get("isETF")) or item.get("type") == "ETF"
        sec_type = item.get("type") or ("DEBT" if is_debt else ("ETF" if is_etf else ("INDEX" if sym in ("KSE100", "KSE30", "KMI30", "ALLSHR") else "EQUITY")))
        name = str(item.get("name") or sym).strip()
        sector = str(item.get("sectorName") or item.get("sector") or "PSX Listed").strip()
        merged[sym] = {
            "symbol": sym,
            "name": name,
            "sector": sector,
            "type": sec_type,
            "market_cap": item.get("market_cap", "-"),
            "market_cap_num": float(item.get("market_cap_num", 0.0) or 0.0),
            "price": float(item.get("price", 0.0) or 0.0),
            "change_pct": float(item.get("change_pct", 0.0) or 0.0),
            "pe": float(item.get("pe", 0.0) or 0.0),
        }

    return sorted(merged.values(), key=lambda x: x["symbol"])


def get_psx_symbols_directory(force_refresh: bool = False) -> dict[str, Any]:
    """
    Fetch ALL PSX symbols (760+ small, mid, large caps) from dps.psx.com.pk/screener,
    persist to backend/psx_symbols_cache.json, and fall back to disk cache or built-in list.
    """
    cache_key = "psx_symbols_dir"
    now = time.time()
    if not force_refresh and cache_key in _CACHE:
        cached_at, val = _CACHE[cache_key]
        if now - cached_at < 3600:
            return val

    screener_items = _fetch_psx_screener_directory()
    if len(screener_items) > 100:
        records = _normalize_psx_symbol_records(screener_items)
        result = {"source": "LIVE_PSX_SCREENER", "total": len(records), "symbols": records}
        try:
            SYMBOLS_CACHE_FILE.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        _CACHE[cache_key] = (now, result)
        return result

    if SYMBOLS_CACHE_FILE.exists():
        try:
            disk_items = json.loads(SYMBOLS_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(disk_items, list) and len(disk_items) > len(BUILTIN_PSX_SYMBOLS):
                records = _normalize_psx_symbol_records(disk_items)
                result = {"source": "CACHED_PSX_SCREENER", "total": len(records), "symbols": records}
                _CACHE[cache_key] = (now, result)
                return result
        except Exception:
            pass

    records = _normalize_psx_symbol_records([])
    result = {"source": "BUILTIN_DIRECTORY", "total": len(records), "symbols": records}
    _CACHE[cache_key] = (now, result)
    return result


def get_psx_symbols() -> list[dict[str, Any]]:
    """Return full PSX symbol records list."""
    return get_psx_symbols_directory()["symbols"]


def search_psx_symbols(query: str, sector: str = "", include_debt: bool = False, limit: int = 50) -> list[dict[str, Any]]:
    """
    Search PSX stocks by short form (symbol), full company name (multi-word), or sector.
    Ranks exact symbol matches first, then symbol prefix, then full name word/substring matches.
    """
    q = query.strip().lower()
    sec_filter = sector.strip().lower()
    directory = get_psx_symbols_directory()["symbols"]
    q_tokens = [t for t in q.split() if t]

    scored: list[tuple[int, str, dict[str, Any]]] = []
    for item in directory:
        if not include_debt and item.get("type") == "DEBT":
            continue
        if sec_filter and sec_filter != "all" and sec_filter not in item["sector"].lower():
            continue

        sym_low = item["symbol"].lower()
        name_low = item["name"].lower()
        sec_low = item["sector"].lower()

        if not q_tokens:
            scored.append((10, sym_low, item))
            continue

        # Multi-token match: every word in query must appear in symbol, name, or sector
        combined = f"{sym_low} {name_low} {sec_low}"
        if not all(tok in combined for tok in q_tokens):
            continue

        score = 0
        if sym_low == q:
            score = 100
        elif sym_low.startswith(q):
            score = 85
        elif q in sym_low:
            score = 70
        elif any(word.startswith(q_tokens[0]) for word in name_low.split()):
            score = 60
        elif all(tok in name_low for tok in q_tokens):
            score = 45
        else:
            score = 25

        scored.append((score, sym_low, item))

    scored.sort(key=lambda tup: (-tup[0], tup[1]))
    return [tup[2] for tup in scored[:limit]]
