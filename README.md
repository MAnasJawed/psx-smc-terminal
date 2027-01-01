# PSX SMC Pro Terminal

A zero-dependency **Pakistan Stock Exchange (PSX)** technical, Smart Money Concepts (SMC), fundamental, and sentiment analysis terminal covering **`15m`, `1h`, `4h`, `1D`, `1W`, and `1M`** timeframes — ready to run on any Windows, macOS, or Linux laptop.

## Quick Start on Your Home Laptop

1. **Copy & Extract:** Copy `psx-smc-terminal-portable.zip` (or the `psx-smc-terminal` folder) to your laptop and extract it anywhere (e.g., `Documents\psx-smc-terminal`).
2. **Requirement:** Python 3.10+ (zero `pip install` needed — uses built-in Python libraries only!).
   - If Python is not installed on Windows, download from [python.org](https://www.python.org/downloads/) and check **"Add Python to PATH"**.
3. **Launch:**
   - **Windows:** Double-click **`start.bat`** (automatically starts the server and opens your browser at `http://127.0.0.1:8765`).
   - **Mac / Linux:** Run `./start.sh` (or `python3 backend/server.py --open`).
4. **Keep the black terminal window open** while trading/analyzing. Close it when done.

## Features Included

1. **Auto BUY & SELL Signals Board:** Automatically scans ~78 active PSX stocks on load and splits setups into **BUY** (Confirmed Breakouts, Bullish OB Retests, SSL Sweeps) and **SELL** (Confirmed Breakdowns, Bearish OB Rejections, BSL Traps).
2. **All 771 PSX Stocks Search:** Search by short ticker (`OGDC`, `WTL`, `786`, `SPSL`, `TISL`) or full company name (`Worldcall`, `Lucky Cement`, `Meezan Bank`), plus browse & sort by Market Cap (`Smallest → Largest` / `Largest → Smallest`).
3. **Multi-Timeframe (`15m`, `1h`, `4h`, `1D`, `1W`, `1M`) & PSX Edge-Case Guards:**
   - Filters **Circuit Breaker Locks**, **Abnormal / XD Gaps**, **Wick Traps**, and **Friday Split Sessions**.
   - Shows **Live Session Candle + 52-Week Structure Zones** for small-cap stocks lacking Yahoo `.KA` history, plus **Upload CSV** support.
4. **Fundamentals & Sentiment:** Extracts P/E, EPS, Dividend Yield, Market Cap, Free Float, and scores corporate announcements from `dps.psx.com.pk`.
5. **TradingView Pine Script (`psx_smc_pro.pine`):** Copy-paste directly into TradingView Pine Editor on any `PSX:` ticker.
