const state = {
  symbol: "OGDC",
  tf: "1d",
  data: null,
  hoverIdx: null,
  allSymbols: [],
  sectors: [],
  searchMatches: [],
  searchActiveIdx: -1,
  signalsPayload: null,
  signalFilter: "ALL",
};

const els = {
  symbolInput: document.getElementById("symbolInput"),
  searchDropdown: document.getElementById("searchDropdown"),
  stockCountBadge: document.getElementById("stockCountBadge"),
  analyzeBtn: document.getElementById("analyzeBtn"),
  tfGroup: document.getElementById("tfGroup"),
  dataModeBadge: document.getElementById("dataModeBadge"),
  dataSourceText: document.getElementById("dataSourceText"),
  compositeScore: document.getElementById("compositeScore"),
  verdictBadge: document.getElementById("verdictBadge"),
  mtfScoreVal: document.getElementById("mtfScoreVal"),
  fundScoreVal: document.getElementById("fundScoreVal"),
  sentScoreVal: document.getElementById("sentScoreVal"),
  breakoutBadge: document.getElementById("breakoutBadge"),
  breakoutNote: document.getElementById("breakoutNote"),
  signalTierBadge: document.getElementById("signalTierBadge"),
  earlyChecksBox: document.getElementById("earlyChecksBox"),
  tradeSideBadge: document.getElementById("tradeSideBadge"),
  tradeAction: document.getElementById("tradeAction"),
  buySignalsGrid: document.getElementById("buySignalsGrid"),
  sellSignalsGrid: document.getElementById("sellSignalsGrid"),
  signalsTfLabel: document.getElementById("signalsTfLabel"),
  buyCountBadge: document.getElementById("buyCountBadge"),
  sellCountBadge: document.getElementById("sellCountBadge"),
  signalsSummaryText: document.getElementById("signalsSummaryText"),
  planEntry: document.getElementById("planEntry"),
  planSL: document.getElementById("planSL"),
  planTP1: document.getElementById("planTP1"),
  planTP2: document.getElementById("planTP2"),
  planReason: document.getElementById("planReason"),
  chartTitle: document.getElementById("chartTitle"),
  chartOhlc: document.getElementById("chartOhlc"),
  canvas: document.getElementById("smcChart"),
  noChartOverlay: document.getElementById("noChartOverlay"),
  snapshotFooter: document.getElementById("snapshotFooter"),
  smcToggles: document.getElementById("smcToggles"),
  edgeRiskBadge: document.getElementById("edgeRiskBadge"),
  edgeCaseList: document.getElementById("edgeCaseList"),
  mtfTableBody: document.getElementById("mtfTableBody"),
  smcZonesBox: document.getElementById("smcZonesBox"),
  technicalsGrid: document.getElementById("technicalsGrid"),
  fundamentalsGrid: document.getElementById("fundamentalsGrid"),
  sentimentBadge: document.getElementById("sentimentBadge"),
  announcementsList: document.getElementById("announcementsList"),
  analyzerView: document.getElementById("analyzerView"),
  scannerView: document.getElementById("scannerView"),
  scannerTableBody: document.getElementById("scannerTableBody"),
  scannerTfSelect: document.getElementById("scannerTfSelect"),
  scannerSectorSelect: document.getElementById("scannerSectorSelect"),
  scannerSearchInput: document.getElementById("scannerSearchInput"),
  dirTotalCount: document.getElementById("dirTotalCount"),
  dirSearchInput: document.getElementById("dirSearchInput"),
  dirSectorSelect: document.getElementById("dirSectorSelect"),
  dirSortSelect: document.getElementById("dirSortSelect"),
  dirTableBody: document.getElementById("dirTableBody"),
};

function fmtTime(ts, tf) {
  const d = new Date((ts + 5 * 3600) * 1000); // PKT UTC+5
  const yyyy = d.getUTCFullYear();
  const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
  const dd = String(d.getUTCDate()).padStart(2, "0");
  if (tf === "1d" || tf === "1w" || tf === "1M") return `${yyyy}-${mm}-${dd}`;
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mi = String(d.getUTCMinutes()).padStart(2, "0");
  return `${mm}-${dd} ${hh}:${mi}`;
}

async function loadSymbols(forceRefresh = false) {
  try {
    const res = await fetch(`/api/symbols${forceRefresh ? "?refresh=1" : ""}`);
    const json = await res.json();
    state.allSymbols = (json.symbols || json.watchlist || []).filter((s) => s.type !== "DEBT");
    state.sectors = json.sectors || [];
    els.stockCountBadge.textContent = state.allSymbols.length;
    els.dirTotalCount.textContent = `${state.allSymbols.length} (${json.source || "PSX"})`;

    const sectorOpts = `<option value="">All Sectors</option>` + state.sectors.map((sec) => `<option value="${sec}">${sec}</option>`).join("");
    els.dirSectorSelect.innerHTML = sectorOpts;
    els.scannerSectorSelect.innerHTML = `<option value="">All Sectors (Top Liquid)</option>` + state.sectors.map((sec) => `<option value="${sec}">${sec}</option>`).join("");
    renderDirectoryTable();
  } catch (e) {
    console.warn("Could not load symbols:", e);
  }
}

function filterSymbols(query, sector = "", limit = 40) {
  const q = String(query || "").trim().toLowerCase();
  const tokens = q.split(/\s+/).filter(Boolean);
  const secLow = String(sector || "").trim().toLowerCase();
  const scored = [];

  for (const item of state.allSymbols) {
    if (secLow && !item.sector.toLowerCase().includes(secLow)) continue;
    const symLow = item.symbol.toLowerCase();
    const nameLow = (item.name || "").toLowerCase();
    const itemSecLow = (item.sector || "").toLowerCase();

    if (tokens.length === 0) {
      scored.push({ score: 10, item });
      continue;
    }
    const combined = `${symLow} ${nameLow} ${itemSecLow}`;
    if (!tokens.every((t) => combined.includes(t))) continue;

    let score = 25;
    if (symLow === q) score = 100;
    else if (symLow.startsWith(q)) score = 85;
    else if (symLow.includes(q)) score = 70;
    else if (nameLow.split(/\s+/).some((w) => w.startsWith(tokens[0]))) score = 60;
    else if (tokens.every((t) => nameLow.includes(t))) score = 45;
    scored.push({ score, item });
  }

  scored.sort((a, b) => b.score - a.score || a.item.symbol.localeCompare(b.item.symbol));
  return scored.slice(0, limit).map((s) => s.item);
}

function renderSearchDropdown(query) {
  const matches = filterSymbols(query, "", 30);
  state.searchMatches = matches;
  state.searchActiveIdx = matches.length ? 0 : -1;
  if (!matches.length) {
    els.searchDropdown.innerHTML = `<div class="search-item"><span class="muted-note">No exact match — press Analyze to try "${query.toUpperCase()}" directly</span></div>`;
    els.searchDropdown.classList.remove("hidden");
    return;
  }
  els.searchDropdown.innerHTML = matches
    .map((m, idx) => `
      <div class="search-item ${idx === 0 ? "active" : ""}" data-sym="${m.symbol}">
        <div class="search-item-main">
          <span class="search-item-sym">${m.symbol} ${m.price ? `<small class="muted-note">• PKR ${m.price}</small>` : ""}</span>
          <span class="search-item-name">${m.name}</span>
        </div>
        <span class="search-item-sec">${m.sector}<br/>${m.market_cap && m.market_cap !== "-" ? `MCap ${m.market_cap}` : (m.type || "EQUITY")}</span>
      </div>`)
    .join("");
  els.searchDropdown.classList.remove("hidden");

  els.searchDropdown.querySelectorAll(".search-item[data-sym]").forEach((row) => {
    row.addEventListener("mousedown", (e) => {
      e.preventDefault();
      selectSymbolFromSearch(row.dataset.sym);
    });
  });
}

function selectSymbolFromSearch(sym) {
  els.searchDropdown.classList.add("hidden");
  loadAnalysis(sym, state.tf);
}

function renderDirectoryTable() {
  const q = els.dirSearchInput.value;
  const sec = els.dirSectorSelect.value;
  const sortMode = els.dirSortSelect.value;
  const rows = filterSymbols(q, sec, 900);
  if (sortMode === "cap_asc") {
    rows.sort((a, b) => (a.market_cap_num || 0) - (b.market_cap_num || 0));
  } else if (sortMode === "cap_desc") {
    rows.sort((a, b) => (b.market_cap_num || 0) - (a.market_cap_num || 0));
  }
  els.dirTableBody.innerHTML = rows.length
    ? rows
        .map((r) => `
        <tr>
          <td><strong>${r.symbol}</strong></td>
          <td>${r.name}</td>
          <td>${r.sector}</td>
          <td>${r.market_cap || "-"}</td>
          <td>${r.price ? r.price.toFixed(2) : "-"}</td>
          <td><span class="badge badge-neutral">${r.type || "EQUITY"}</span></td>
          <td><button class="btn btn-primary dir-pick-btn" data-sym="${r.symbol}">Analyze</button></td>
        </tr>`)
        .join("")
    : `<tr><td colspan="7" class="muted-note">No matching PSX stocks found.</td></tr>`;

  els.dirTableBody.querySelectorAll(".dir-pick-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById("allStocksModal").classList.add("hidden");
      loadAnalysis(btn.dataset.sym, state.tf);
    });
  });
}

async function loadAutoSignals(tf, forceRefresh = false) {
  els.signalsTfLabel.textContent = `TF: ${tf.toUpperCase()}`;
  try {
    const res = await fetch(`/api/signals?tf=${encodeURIComponent(tf)}&limit=18${forceRefresh ? "&refresh=1" : ""}`);
    const json = await res.json();
    state.signalsPayload = json;
    renderSignalsBoard(json);
  } catch (e) {
    els.buySignalsGrid.innerHTML = `<div class="muted-note">Could not load auto BUY signals.</div>`;
    els.sellSignalsGrid.innerHTML = `<div class="muted-note">Could not load auto SELL signals.</div>`;
  }
}

function matchesSignalFilter(item, filterMode) {
  if (filterMode === "ALL") return true;
  if (filterMode === "EARLY") return item.signal_tier === "SOLID_EARLY" || String(item.breakout_status || "").includes("SOLID_EARLY");
  if (filterMode === "BREAKOUT") return String(item.breakout_status || "").includes("CONFIRMED");
  if (filterMode === "OB") return String(item.signal_tag || "").includes("OB");
  if (filterMode === "SWEEP") return Boolean(item.has_sweep) || String(item.signal_tag || "").includes("SWEEP");
  return true;
}

function renderSignalsBoard(payload) {
  if (!payload) return;
  const filterMode = state.signalFilter;
  const buysFiltered = (payload.buy_signals || []).filter((x) => matchesSignalFilter(x, filterMode));
  const sellsFiltered = (payload.sell_signals || []).filter((x) => matchesSignalFilter(x, filterMode));

  els.buyCountBadge.textContent = `BUY (${buysFiltered.length}${payload.total_buy_found > buysFiltered.length && filterMode === "ALL" ? "/" + payload.total_buy_found : ""})`;
  els.sellCountBadge.textContent = `SELL (${sellsFiltered.length}${payload.total_sell_found > sellsFiltered.length && filterMode === "ALL" ? "/" + payload.total_sell_found : ""})`;
  els.signalsSummaryText.textContent = `Scanned ${payload.scanned_count} active PSX stocks • Total BUY: ${payload.total_buy_found ?? buysFiltered.length} • Total SELL: ${payload.total_sell_found ?? sellsFiltered.length} • Click any card to view full chart`;

  const renderList = (items, side) => {
    if (!items || !items.length) {
      return `<div class="muted-note">No ${side} setups matching "${filterMode}" on ${payload.timeframe.toUpperCase()}. Try "All Setups" or switch timeframe.</div>`;
    }
    const isBuy = side === "BUY";
    return items
      .map((item) => {
        const chgSign = item.change_pct >= 0 ? "+" : "";
        return `
          <div class="signal-card ${isBuy ? "signal-card-buy" : "signal-card-sell"}" data-sym="${item.symbol}" data-tf="${item.timeframe}">
            <div class="signal-card-top">
              <span class="signal-sym">${item.symbol} <small class="muted-note">PKR ${item.price}</small></span>
              <span style="display:flex;gap:4px;align-items:center;">
                ${item.signal_tier === "SOLID_EARLY" ? `<span class="badge badge-early">EARLY</span>` : ""}
                <span class="badge ${isBuy ? "badge-green" : "badge-red"}">${side} ${item.signal_strength}%</span>
              </span>
            </div>
            <div class="signal-tag ${isBuy ? "text-green" : "text-red"}">${item.signal_tag}${item.trigger_price ? ` • Trig ${item.trigger_price}` : ""}</div>
            <div class="muted-note">${item.name} • <span class="${item.change_pct >= 0 ? "text-green" : "text-red"}">${chgSign}${item.change_pct}%</span></div>
            <div class="signal-meta-row">
              <span>OB: ${item.ob_zone || "-"}</span>
              <span>Liq: ${item.liq_level || "-"}</span>
              <span>RSI: ${item.rsi14 ?? "-"} | ${item.rvol}x | ${item.data_mode === "OFFLINE_DEMO" ? "DEMO" : "LIVE"}</span>
            </div>
            <div class="signal-levels">
              <span>Entry: <strong>${item.entry ?? "-"}</strong></span>
              <span>SL: <strong class="text-red">${item.stop_loss ?? "-"}</strong></span>
              <span>TP1: <strong class="text-green">${item.tp1 ?? "-"}</strong></span>
            </div>
          </div>`;
      })
      .join("");
  };

  els.buySignalsGrid.innerHTML = renderList(buysFiltered, "BUY");
  els.sellSignalsGrid.innerHTML = renderList(sellsFiltered, "SELL");

  document.querySelectorAll(".signal-card").forEach((card) => {
    card.addEventListener("click", () => {
      loadAnalysis(card.dataset.sym, card.dataset.tf || state.tf);
    });
  });
}

async function loadAnalysis(symbol, tf) {
  state.symbol = symbol.trim().toUpperCase().replace("PSX:", "") || "OGDC";
  state.tf = tf;
  els.symbolInput.value = state.symbol;
  setActiveTfButton(tf);

  els.dataModeBadge.textContent = "ANALYZING...";
  els.dataModeBadge.className = "badge badge-neutral";

  try {
    const res = await fetch(`/api/analyze?symbol=${encodeURIComponent(state.symbol)}&tf=${encodeURIComponent(tf)}`);
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "API error");
    renderAnalysis(data);
  } catch (err) {
    els.dataModeBadge.textContent = "ERROR";
    els.dataModeBadge.className = "badge badge-red";
    els.dataSourceText.textContent = err.message;
  }
}

function setActiveTfButton(tf) {
  document.querySelectorAll(".tf-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tf === tf);
  });
}

function badgeClassForBias(text) {
  const t = String(text || "").toUpperCase();
  if (t.includes("BULL") || t.includes("BUY") || t.includes("CONFIRMED_BREAKOUT") || t.includes("GREED") || t.includes("LOW")) {
    return "badge-green";
  }
  if (t.includes("BEAR") || t.includes("SELL") || t.includes("BREAKDOWN") || t.includes("FEAR") || t.includes("HIGH") || t.includes("EXIT")) {
    return "badge-red";
  }
  if (t.includes("UNCONFIRMED") || t.includes("MEDIUM") || t.includes("CAUTIOUS")) {
    return "badge-amber";
  }
  return "badge-neutral";
}

function renderAnalysis(data) {
  state.data = data;
  state.tf = data.selected_tf;
  setActiveTfButton(data.selected_tf);

  // Banner
  const mode = data.meta.data_mode;
  els.dataModeBadge.textContent = mode;
  els.dataModeBadge.className = `badge ${mode.startsWith("LIVE") ? "badge-green" : mode === "CSV_UPLOAD" ? "badge-neutral" : "badge-amber"}`;
  els.dataSourceText.textContent = `${data.meta.symbol} • Source: ${data.meta.source} • Updated: ${data.meta.fetched_at}`;

  // Decision strip
  els.compositeScore.textContent = `${data.composite_score}/100`;
  els.verdictBadge.textContent = data.verdict;
  els.verdictBadge.className = `verdict-pill ${badgeClassForBias(data.verdict)}`;
  els.mtfScoreVal.textContent = `${data.mtf_summary.mtf_score}`;
  els.fundScoreVal.textContent = `${data.fundamental_score}`;
  els.sentScoreVal.textContent = `${data.sentiment.score}`;

  const act = data.active || {};
  const bStatus = act.breakout_status || "NO_OHLCV_DATA";
  const tp = act.trade_plan || {};
  const early = act.early_signal || {};
  const tier = tp.signal_tier || "WAIT";
  els.signalTierBadge.textContent = tier === "SOLID_EARLY" ? "SOLID EARLY" : tier;
  els.signalTierBadge.className = `badge ${tier === "SOLID_EARLY" ? "badge-early" : tier === "CONFIRMED" ? badgeClassForBias(tp.signal_side) : "badge-neutral"}`;

  els.breakoutBadge.textContent = bStatus.replaceAll("_", " ");
  els.breakoutBadge.className = `status-title ${bStatus.includes("BREAKOUT") ? "text-green" : bStatus.includes("BREAKDOWN") ? "text-red" : "text-amber"}`;
  els.breakoutNote.textContent = act.breakout_note || "Historical OHLCV feed unavailable; upload CSV for breakout analysis.";
  els.earlyChecksBox.innerHTML = (early.active && early.checks?.length)
    ? early.checks.map((ck) => `<span class="early-chip">✓ ${ck}</span>`).join("")
    : "";

  const side = tp.signal_side || "WAIT";
  els.tradeSideBadge.textContent = side;
  els.tradeSideBadge.className = `badge ${side === "BUY" ? "badge-green" : side === "SELL" ? "badge-red" : "badge-neutral"}`;
  els.tradeAction.textContent = tp.action || "--";
  els.tradeAction.className = `status-title ${tp.bias === "BULLISH" ? "text-green" : tp.bias === "BEARISH" ? "text-red" : "text-amber"}`;
  els.planEntry.textContent = tp.entry_zone || "--";
  els.planSL.textContent = tp.stop_loss ?? "--";
  els.planTP1.textContent = tp.tp1 ?? "--";
  els.planTP2.textContent = tp.tp2 ?? "--";
  els.planReason.textContent = tp.reason || "";

  // Chart header
  const chgVal = act.change_pct ?? 0;
  const chgSign = chgVal >= 0 ? "+" : "";
  const priceLabel = act.last_price != null ? `PKR ${act.last_price} (${chgSign}${chgVal}%)` : "No OHLCV Feed";
  els.chartTitle.textContent = `${data.meta.symbol} (${data.selected_tf.toUpperCase()}) — ${priceLabel}`;

  // Edge Cases
  const edge = act.edge_cases || { flags: [], risk_level: "LOW" };
  els.edgeRiskBadge.textContent = `RISK: ${edge.risk_level}`;
  els.edgeRiskBadge.className = `badge ${badgeClassForBias(edge.risk_level)}`;
  if (!edge.flags || edge.flags.length === 0) {
    els.edgeCaseList.innerHTML = `<li class="edge-item edge-CLEAN">Clean PSX price action — No Circuit Locks, XD Gaps, or Wick Traps active.</li>`;
  } else {
    els.edgeCaseList.innerHTML = edge.flags
      .map((f) => `<li class="edge-item edge-${f.severity}"><strong>${f.type}:</strong> ${f.message}</li>`)
      .join("");
  }

  // MTF Table
  els.mtfTableBody.innerHTML = (data.mtf_summary.matrix || [])
    .map((row) => {
      const activeCls = row.timeframe === data.selected_tf ? "mtf-row-active" : "";
      const trendCls = row.trend === "BULLISH" ? "text-green" : row.trend === "BEARISH" ? "text-red" : "";
      const stShort = row.breakout_status.replace("CONFIRMED_", "CONF ").replace("UNCONFIRMED_", "WEAK ").replace("INSUFFICIENT_DATA", "N/A");
      return `
        <tr class="${activeCls}" data-tf="${row.timeframe}">
          <td><strong>${row.timeframe}</strong></td>
          <td class="${trendCls}">${row.trend}</td>
          <td>${stShort}</td>
          <td>${row.rsi14 ?? "-"}</td>
          <td>${row.rvol ? row.rvol + "x" : "-"}</td>
        </tr>`;
    })
    .join("");

  document.querySelectorAll("#mtfTableBody tr").forEach((tr) => {
    tr.addEventListener("click", () => loadAnalysis(state.symbol, tr.dataset.tf));
  });

  // SMC Zones
  const smc = act.smc || {};
  const zoneHtml = [];
  (smc.bullish_obs || []).forEach((ob) => {
    zoneHtml.push(`<div class="zone-pill"><span class="text-green"><strong>Bullish OB (${ob.status})</strong></span><span>${ob.bottom} – ${ob.top} (RVOL ${ob.rvol}x)</span></div>`);
  });
  (smc.bearish_obs || []).forEach((ob) => {
    zoneHtml.push(`<div class="zone-pill"><span class="text-red"><strong>Bearish OB (${ob.status})</strong></span><span>${ob.bottom} – ${ob.top} (RVOL ${ob.rvol}x)</span></div>`);
  });
  (smc.bsl || []).forEach((l) => {
    zoneHtml.push(`<div class="zone-pill"><span>BSL Liquidity (${l.touches}x)</span><span>${l.price} ${l.swept ? "(SWEPT)" : ""}</span></div>`);
  });
  (smc.ssl || []).forEach((l) => {
    zoneHtml.push(`<div class="zone-pill"><span>SSL Liquidity (${l.touches}x)</span><span>${l.price} ${l.swept ? "(SWEPT)" : ""}</span></div>`);
  });
  (smc.recent_sweeps || []).forEach((sw) => {
    zoneHtml.push(`<div class="zone-pill"><span class="text-amber"><strong>${sw.kind}</strong></span><span>${sw.level}</span></div>`);
  });
  els.smcZonesBox.innerHTML = zoneHtml.length ? zoneHtml.join("") : `<div class="muted-note">No active unmitigated OBs detected in recent bars.</div>`;

  // Technicals Grid
  const ind = act.indicators || {};
  els.technicalsGrid.innerHTML = [
    ["RSI (14)", ind.rsi14 ?? "-"],
    ["Relative Vol (RVOL)", ind.rvol ? `${ind.rvol}x` : "-"],
    ["ATR (14)", ind.atr14 ?? "-"],
    ["MACD Hist", ind.macd_hist ?? "-"],
    ["EMA 20", ind.ema20 ?? "-"],
    ["EMA 50", ind.ema50 ?? "-"],
    ["EMA 200", ind.ema200 ?? "-"],
    ["Tech Score", act.tech_score != null ? `${act.tech_score}/100` : "N/A"],
  ]
    .map(([k, v]) => `<div class="kv-box"><span>${k}</span><strong>${v}</strong></div>`)
    .join("");

  // Fundamentals & Sentiment
  const fund = data.fundamentals || {};
  const sent = data.sentiment || {};
  els.sentimentBadge.textContent = `${sent.label} (${sent.score})`;
  els.sentimentBadge.className = `badge ${badgeClassForBias(sent.label)}`;

  els.fundamentalsGrid.innerHTML = [
    ["P/E Ratio", fund.pe ?? "N/A"],
    ["EPS (PKR)", fund.eps ?? "N/A"],
    ["Dividend Yield", fund.div_yield != null ? `${fund.div_yield}%` : "N/A"],
    ["Market Cap", fund.market_cap || "N/A"],
    ["Free Float", fund.free_float || "N/A"],
    ["Rating", `${data.fundamental_rating} (${data.fundamental_score})`],
  ]
    .map(([k, v]) => `<div class="kv-box"><span>${k}</span><strong>${v}</strong></div>`)
    .join("");

  const anns = sent.announcements || [];
  els.announcementsList.innerHTML = anns.length
    ? anns
        .map(
          (a) => `
          <li>
            <a href="${a.url}" target="_blank" rel="noopener">${a.title}</a>
            <span class="badge ${badgeClassForBias(a.sentiment)}">${a.sentiment}</span>
          </li>`
        )
        .join("")
    : `<li class="muted-note">No recent announcements parsed.</li>`;

  const hasCandles = Boolean(act.series?.candles?.length);
  const snap = data.meta?.live_snapshot;
  const sym = data.meta.symbol;

  if (hasCandles) {
    els.noChartOverlay.classList.add("hidden");
    els.snapshotFooter.classList.add("hidden");
    els.canvas.classList.remove("hidden");
    els.smcToggles.classList.remove("hidden");
    els.chartOhlc.textContent = "Hover chart to inspect candles, Order Blocks & Liquidity";
    drawChart();
  } else if (snap && snap.close > 0) {
    els.noChartOverlay.classList.add("hidden");
    els.canvas.classList.remove("hidden");
    els.smcToggles.classList.add("hidden");
    els.snapshotFooter.classList.remove("hidden");
    els.chartOhlc.textContent = `Live Session: O ${snap.open} | H ${snap.high} | L ${snap.low} | C ${snap.close} | Vol ${Number(snap.volume).toLocaleString()} | 52W: ${snap.low52}–${snap.high52}`;
    els.snapshotFooter.innerHTML = `
      <span class="muted-note">Live Session Candle & 52-Week Structure Zones (Multi-day history unavailable on Yahoo .KA for ${sym})</span>
      <div class="no-chart-actions" style="margin-top:0;">
        <a class="btn btn-primary" href="https://www.tradingview.com/chart/?symbol=${encodeURIComponent("PSX:" + sym)}" target="_blank" rel="noopener">TradingView PSX:${sym} ↗</a>
        <a class="btn btn-ghost" href="https://dps.psx.com.pk/company/${encodeURIComponent(sym)}" target="_blank" rel="noopener">PSX Official ↗</a>
        <button class="btn btn-accent" id="snapUploadCsvBtn">Upload CSV for SMC</button>
      </div>`;
    document.getElementById("snapUploadCsvBtn").addEventListener("click", () => {
      document.getElementById("csvSymbol").value = sym;
      document.getElementById("csvModal").classList.remove("hidden");
    });
    drawLiveSnapshotChart(sym, snap);
  } else {
    els.canvas.classList.add("hidden");
    els.smcToggles.classList.add("hidden");
    els.snapshotFooter.classList.add("hidden");
    els.noChartOverlay.classList.remove("hidden");
    const sq = data.meta?.screener_quote;
    const priceStr = sq?.price ? `PKR ${sq.price} (${sq.change_pct >= 0 ? "+" : ""}${sq.change_pct ?? 0}%)` : "Live PSX Quote";
    els.chartOhlc.textContent = `Real PSX Price (${priceStr}) & Live Fundamentals loaded — OHLCV CSV needed for SMC chart`;
    els.noChartOverlay.innerHTML = `
      <h3>${sym} — ${priceStr}</h3>
      <p class="muted-note">
        Yahoo Finance (<code>.KA</code>) par <strong>${sym}</strong> ki historical OHLCV candles available nahi hain.
        Direct official links ya CSV upload use karein:
      </p>
      <div class="no-chart-actions">
        <a class="btn btn-primary" href="https://www.tradingview.com/chart/?symbol=${encodeURIComponent("PSX:" + sym)}" target="_blank" rel="noopener">Open Live PSX:${sym} Chart on TradingView ↗</a>
        <a class="btn btn-ghost" href="https://dps.psx.com.pk/company/${encodeURIComponent(sym)}" target="_blank" rel="noopener">Open Official PSX ${sym} Page ↗</a>
        <button class="btn btn-accent" id="overlayUploadCsvBtn">Upload TradingView CSV for SMC Chart</button>
      </div>`;
    document.getElementById("overlayUploadCsvBtn").addEventListener("click", () => {
      document.getElementById("csvSymbol").value = sym;
      document.getElementById("csvModal").classList.remove("hidden");
    });
  }
}

function drawLiveSnapshotChart(sym, snap) {
  const canvas = els.canvas;
  const rect = canvas.parentElement.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.max(300, Math.floor(rect.width * dpr));
  canvas.height = Math.max(320, Math.floor(rect.height * dpr));
  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);

  const W = rect.width;
  const H = rect.height;
  const padL = 24;
  const padR = 76;
  const padT = 30;
  const padB = 34;
  const chartW = W - padL - padR;
  const chartH = H - padT - padB;

  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#090c11";
  ctx.fillRect(0, 0, W, H);

  const h52 = snap.high52 > 0 ? snap.high52 : snap.high;
  const l52 = snap.low52 > 0 ? snap.low52 : snap.low;
  const minP = Math.min(l52, snap.low) * 0.94;
  const maxP = Math.max(h52, snap.high) * 1.06;
  const yOf = (p) => padT + ((maxP - p) / Math.max(0.01, maxP - minP)) * chartH;

  // Grid + right price axis
  ctx.strokeStyle = "#172030";
  ctx.lineWidth = 1;
  ctx.font = "11px ui-monospace, Consolas, monospace";
  ctx.fillStyle = "#7d8da6";
  for (let i = 0; i <= 5; i++) {
    const p = minP + ((maxP - minP) * i) / 5;
    const y = yOf(p);
    ctx.beginPath();
    ctx.moveTo(padL, y);
    ctx.lineTo(W - padR, y);
    ctx.stroke();
    ctx.fillText(p.toFixed(2), W - padR + 6, y + 4);
  }

  // 52W Resistance & Support Zones
  if (h52 > l52) {
    const yH = yOf(h52);
    const yL = yOf(l52);
    const yMid = yOf((h52 + l52) / 2);

    ctx.fillStyle = "rgba(239, 68, 68, 0.11)";
    ctx.fillRect(padL, yH, chartW, Math.max(14, chartH * 0.05));
    ctx.fillStyle = "rgba(16, 185, 129, 0.11)";
    ctx.fillRect(padL, yL - Math.max(14, chartH * 0.05), chartW, Math.max(14, chartH * 0.05));

    ctx.setLineDash([5, 4]);
    ctx.strokeStyle = "rgba(239, 68, 68, 0.7)";
    ctx.beginPath(); ctx.moveTo(padL, yH); ctx.lineTo(W - padR, yH); ctx.stroke();
    ctx.fillStyle = "#fca5a5";
    ctx.fillText(`52W HIGH (BSL Resistance): ${h52.toFixed(2)}`, padL + 8, yH - 6);

    ctx.strokeStyle = "rgba(148, 163, 184, 0.5)";
    ctx.beginPath(); ctx.moveTo(padL, yMid); ctx.lineTo(W - padR, yMid); ctx.stroke();
    ctx.fillStyle = "#94a3b8";
    ctx.fillText(`52W Midpoint (50% Eq): ${((h52 + l52) / 2).toFixed(2)}`, padL + 8, yMid - 5);

    ctx.strokeStyle = "rgba(16, 185, 129, 0.7)";
    ctx.beginPath(); ctx.moveTo(padL, yL); ctx.lineTo(W - padR, yL); ctx.stroke();
    ctx.fillStyle = "#6ee7b7";
    ctx.fillText(`52W LOW (SSL Support): ${l52.toFixed(2)}`, padL + 8, yL + 14);
    ctx.setLineDash([]);
  }

  // Today's Live Session Candlestick (Large clear focal candle on right-center)
  const cx = padL + chartW * 0.72;
  const cw = 36;
  const isUp = snap.close >= snap.open;
  const col = isUp ? "#10b981" : "#ef4444";

  ctx.strokeStyle = col;
  ctx.lineWidth = 2.5;
  ctx.beginPath();
  ctx.moveTo(cx, yOf(snap.high));
  ctx.lineTo(cx, yOf(snap.low));
  ctx.stroke();

  const yOpen = yOf(snap.open);
  const yClose = yOf(snap.close);
  const bTop = Math.min(yOpen, yClose);
  const bH = Math.max(6, Math.abs(yClose - yOpen));
  ctx.fillStyle = col;
  ctx.fillRect(cx - cw / 2, bTop, cw, bH);

  // Price tag line for Current Close
  ctx.setLineDash([2, 3]);
  ctx.strokeStyle = "#38bdf8";
  ctx.beginPath(); ctx.moveTo(padL, yClose); ctx.lineTo(W - padR, yClose); ctx.stroke();
  ctx.setLineDash([]);

  ctx.fillStyle = "#38bdf8";
  ctx.font = "bold 12px ui-monospace, Consolas, monospace";
  ctx.fillText(`LIVE: ${snap.close.toFixed(2)}`, cx + 28, yClose - 6);
  ctx.fillStyle = "#cbd5e1";
  ctx.font = "11px sans-serif";
  ctx.fillText(`Today's Candle (H: ${snap.high} | L: ${snap.low} | Vol: ${Number(snap.volume).toLocaleString()})`, cx - 120, yOf(snap.low) + 18);

  // 52W Position Gauge Bar on left
  if (h52 > l52) {
    const posPct = Math.max(0, Math.min(100, ((snap.close - l52) / (h52 - l52)) * 100));
    ctx.fillStyle = "#94a3b8";
    ctx.font = "bold 11px sans-serif";
    ctx.fillText(`${sym} 52W Position: ${posPct.toFixed(1)}% (${posPct < 35 ? "Discount Zone" : posPct > 65 ? "Premium Zone" : "Equilibrium"})`, padL + 8, H - 10);
  }
}

function drawChart() {
  const data = state.data;
  if (!data || !data.active) return;
  const candles = data.active.series?.candles || [];

  const canvas = els.canvas;
  const rect = canvas.parentElement.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.max(300, Math.floor(rect.width * dpr));
  canvas.height = Math.max(320, Math.floor(rect.height * dpr));

  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);

  const W = rect.width;
  const H = rect.height;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = "#090c11";
  ctx.fillRect(0, 0, W, H);

  if (!candles.length) {
    ctx.fillStyle = "#f59e0b";
    ctx.font = "bold 15px sans-serif";
    const sq = data.meta?.screener_quote;
    const realPriceTxt = sq?.price ? `Real PSX Price: PKR ${sq.price} (${sq.change_pct ?? 0}%)` : "No Fake Chart Generated";
    ctx.fillText(`${data.meta.symbol} — ${realPriceTxt}`, 28, H / 2 - 22);
    ctx.fillStyle = "#94a3b8";
    ctx.font = "13px sans-serif";
    ctx.fillText("Yahoo Finance (.KA) par is stock ki historical candles available nahi hain.", 28, H / 2 + 6);
    ctx.fillText(`TradingView (PSX:${data.meta.symbol}) se CSV export kar ke upar 'Upload CSV' par click karein, ya Pine Script lagayein.`, 28, H / 2 + 28);
    return;
  }

  const series = data.active.series;
  const padL = 12;
  const padR = 68;
  const padT = 18;
  const padB = 26;
  const volH = 58;
  const chartW = W - padL - padR;
  const chartH = H - padT - padB - volH;

  const visibleCount = Math.min(candles.length, 130);
  const startIdx = candles.length - visibleCount;
  const viewCandles = candles.slice(startIdx);

  let minP = Infinity;
  let maxP = -Infinity;
  let maxV = 1;
  viewCandles.forEach((c) => {
    if (c.low < minP) minP = c.low;
    if (c.high > maxP) maxP = c.high;
    if (c.volume > maxV) maxV = c.volume;
  });

  const tp = data.active.trade_plan || {};
  if (document.getElementById("togglePlan").checked && tp.stop_loss && tp.tp1) {
    minP = Math.min(minP, tp.stop_loss);
    maxP = Math.max(maxP, tp.tp1);
  }
  const padRange = (maxP - minP) * 0.08 || maxP * 0.02;
  minP -= padRange;
  maxP += padRange;

  const yOf = (price) => padT + ((maxP - price) / (maxP - minP)) * chartH;
  const stepX = chartW / visibleCount;
  const candleW = Math.max(2, Math.min(10, stepX * 0.65));
  const xOf = (localIdx) => padL + localIdx * stepX + stepX / 2;

  // Grid lines & right price axis
  ctx.strokeStyle = "#172030";
  ctx.lineWidth = 1;
  ctx.font = "11px ui-monospace, Consolas, monospace";
  ctx.fillStyle = "#7d8da6";
  for (let i = 0; i <= 5; i++) {
    const p = minP + ((maxP - minP) * i) / 5;
    const y = yOf(p);
    ctx.beginPath();
    ctx.moveTo(padL, y);
    ctx.lineTo(W - padR, y);
    ctx.stroke();
    ctx.fillText(p.toFixed(2), W - padR + 6, y + 4);
  }

  // Order Blocks
  const smc = data.active.smc || {};
  if (document.getElementById("toggleOB").checked) {
    (smc.bullish_obs || []).forEach((ob) => {
      const y1 = yOf(ob.top);
      const y2 = yOf(ob.bottom);
      ctx.fillStyle = "rgba(16, 185, 129, 0.14)";
      ctx.strokeStyle = "rgba(16, 185, 129, 0.55)";
      ctx.fillRect(padL, y1, chartW, Math.max(3, y2 - y1));
      ctx.strokeRect(padL, y1, chartW, Math.max(3, y2 - y1));
      ctx.fillStyle = "#34d399";
      ctx.fillText(`Bull OB ${ob.bottom}-${ob.top}`, padL + 6, y1 + 12);
    });
    (smc.bearish_obs || []).forEach((ob) => {
      const y1 = yOf(ob.top);
      const y2 = yOf(ob.bottom);
      ctx.fillStyle = "rgba(239, 68, 68, 0.14)";
      ctx.strokeStyle = "rgba(239, 68, 68, 0.55)";
      ctx.fillRect(padL, y1, chartW, Math.max(3, y2 - y1));
      ctx.strokeRect(padL, y1, chartW, Math.max(3, y2 - y1));
      ctx.fillStyle = "#f87171";
      ctx.fillText(`Bear OB ${ob.bottom}-${ob.top}`, padL + 6, y1 + 12);
    });
  }

  // Liquidity BSL / SSL Lines
  if (document.getElementById("toggleLiq").checked) {
    ctx.setLineDash([4, 4]);
    (smc.bsl || []).forEach((l) => {
      const y = yOf(l.price);
      ctx.strokeStyle = "rgba(239, 68, 68, 0.6)";
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(W - padR, y);
      ctx.stroke();
      ctx.fillStyle = "#fca5a5";
      ctx.fillText(`BSL ${l.price}`, W - padR - 86, y - 4);
    });
    (smc.ssl || []).forEach((l) => {
      const y = yOf(l.price);
      ctx.strokeStyle = "rgba(16, 185, 129, 0.6)";
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(W - padR, y);
      ctx.stroke();
      ctx.fillStyle = "#6ee7b7";
      ctx.fillText(`SSL ${l.price}`, W - padR - 86, y + 12);
    });
    ctx.setLineDash([]);
  }

  // Trade Plan Entry / SL / TP Lines
  if (document.getElementById("togglePlan").checked && tp.entry) {
    const drawPlanLine = (price, color, label) => {
      if (!price) return;
      const y = yOf(price);
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(W - padR, y);
      ctx.stroke();
      ctx.fillStyle = color;
      ctx.fillText(`${label} ${price}`, padL + 8, y - 4);
    };
    drawPlanLine(tp.entry, "#38bdf8", tp.signal_tier === "SOLID_EARLY" ? "EARLY ENTRY" : "ENTRY");
    drawPlanLine(tp.stop_loss, "#ef4444", "SL");
    drawPlanLine(tp.tp1, "#10b981", "TP1");
    if (tp.trigger_price) {
      drawPlanLine(tp.trigger_price, "#f59e0b", "BREAKOUT TRIG");
    }
  }

  // Candlesticks & Volume
  viewCandles.forEach((c, idx) => {
    const x = xOf(idx);
    const isUp = c.close >= c.open;
    const col = isUp ? "#10b981" : "#ef4444";

    // Volume bar
    const vh = (c.volume / maxV) * (volH - 10);
    ctx.fillStyle = isUp ? "rgba(16,185,129,0.28)" : "rgba(239,68,68,0.28)";
    ctx.fillRect(x - candleW / 2, H - padB - vh, candleW, vh);

    // Wick
    ctx.strokeStyle = col;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, yOf(c.high));
    ctx.lineTo(x, yOf(c.low));
    ctx.stroke();

    // Body
    const yOpen = yOf(c.open);
    const yClose = yOf(c.close);
    const bodyTop = Math.min(yOpen, yClose);
    const bodyHeight = Math.max(1.5, Math.abs(yClose - yOpen));
    ctx.fillStyle = col;
    ctx.fillRect(x - candleW / 2, bodyTop, candleW, bodyHeight);
  });

  // EMAs
  if (document.getElementById("toggleEMA").checked) {
    const drawLine = (arr, color) => {
      if (!arr) return;
      const sub = arr.slice(startIdx);
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.3;
      ctx.beginPath();
      let started = false;
      sub.forEach((v, idx) => {
        if (v == null) return;
        const x = xOf(idx);
        const y = yOf(v);
        if (!started) { ctx.moveTo(x, y); started = true; }
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
    };
    drawLine(series.ema20, "#38bdf8");
    drawLine(series.ema50, "#f59e0b");
    drawLine(series.ema200, "#a855f7");
  }

  // BOS / CHoCH Breakout Markers
  const timeToLocal = new Map();
  viewCandles.forEach((c, idx) => timeToLocal.set(c.time, idx));
  (smc.structure_events || []).forEach((ev) => {
    const lIdx = timeToLocal.get(ev.time);
    if (lIdx === undefined) return;
    const x = xOf(lIdx);
    const c = viewCandles[lIdx];
    const isBull = ev.direction === "BULLISH";
    const y = isBull ? yOf(c.high) - 10 : yOf(c.low) + 14;
    ctx.fillStyle = ev.confirmed ? (isBull ? "#10b981" : "#ef4444") : "#f59e0b";
    ctx.font = "bold 10px sans-serif";
    ctx.fillText(`${ev.type}${ev.confirmed ? "✓" : "?"}`, x - 14, y);
  });

  // Hover crosshair
  if (state.hoverIdx !== null && state.hoverIdx >= 0 && state.hoverIdx < viewCandles.length) {
    const x = xOf(state.hoverIdx);
    const c = viewCandles[state.hoverIdx];
    ctx.strokeStyle = "rgba(148, 163, 184, 0.35)";
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(x, padT);
    ctx.lineTo(x, H - padB);
    ctx.stroke();
    ctx.setLineDash([]);
    els.chartOhlc.textContent = `${fmtTime(c.time, state.tf)} | O: ${c.open}  H: ${c.high}  L: ${c.low}  C: ${c.close}  Vol: ${Math.round(c.volume).toLocaleString()}`;
  }
}

els.canvas.addEventListener("mousemove", (e) => {
  if (!state.data?.active?.series?.candles?.length) return;
  const rect = els.canvas.getBoundingClientRect();
  const candles = state.data.active.series.candles;
  const visibleCount = Math.min(candles.length, 130);
  const padL = 12;
  const padR = 68;
  const chartW = rect.width - padL - padR;
  const relX = e.clientX - rect.left - padL;
  const idx = Math.floor((relX / chartW) * visibleCount);
  state.hoverIdx = Math.max(0, Math.min(visibleCount - 1, idx));
  drawChart();
});

els.canvas.addEventListener("mouseleave", () => {
  state.hoverIdx = null;
  drawChart();
});

async function runScanner() {
  const tf = els.scannerTfSelect.value;
  const sector = els.scannerSectorSelect.value;
  const q = els.scannerSearchInput.value.trim();
  els.scannerTableBody.innerHTML = `<tr><td colspan="12" class="muted-note">Scanning PSX stocks on ${tf.toUpperCase()}...</td></tr>`;
  try {
    const params = new URLSearchParams({ tf, sector, q, limit: "25" });
    const res = await fetch(`/api/scanner?${params.toString()}`);
    const json = await res.json();
    els.scannerTableBody.innerHTML = (json.rows || [])
      .map((r) => `
        <tr data-sym="${r.symbol}">
          <td><strong>${r.symbol}</strong></td>
          <td><span class="badge ${r.signal_side === "BUY" ? "badge-green" : r.signal_side === "SELL" ? "badge-red" : "badge-neutral"}">${r.signal_side || "WAIT"}</span></td>
          <td>${r.sector}</td>
          <td>${r.price}</td>
          <td class="${r.change_pct >= 0 ? "text-green" : "text-red"}">${r.change_pct >= 0 ? "+" : ""}${r.change_pct}%</td>
          <td class="${r.trend === "BULLISH" ? "text-green" : r.trend === "BEARISH" ? "text-red" : ""}">${r.trend}</td>
          <td><span class="badge ${badgeClassForBias(r.breakout_status)}">${r.breakout_status.replaceAll("_", " ")}</span></td>
          <td><strong>${r.tech_score}</strong>/100</td>
          <td>${r.rsi14 ?? "-"}</td>
          <td>${r.rvol}x</td>
          <td><span class="badge ${badgeClassForBias(r.edge_risk)}">${r.edge_risk}</span></td>
          <td>${r.action}</td>
        </tr>`)
      .join("");
    document.querySelectorAll("#scannerTableBody tr").forEach((tr) => {
      tr.addEventListener("click", () => {
        els.scannerView.classList.add("hidden");
        els.analyzerView.classList.remove("hidden");
        loadAnalysis(tr.dataset.sym, tf);
      });
    });
  } catch (err) {
    els.scannerTableBody.innerHTML = `<tr><td colspan="11" class="text-red">${err.message}</td></tr>`;
  }
}

// Event Listeners
els.analyzeBtn.addEventListener("click", () => {
  els.searchDropdown.classList.add("hidden");
  const val = els.symbolInput.value.trim();
  const exact = state.allSymbols.find((s) => s.symbol.toLowerCase() === val.toLowerCase());
  if (exact) {
    loadAnalysis(exact.symbol, state.tf);
  } else if (state.searchMatches.length > 0 && state.searchActiveIdx >= 0) {
    loadAnalysis(state.searchMatches[state.searchActiveIdx].symbol, state.tf);
  } else {
    loadAnalysis(val, state.tf);
  }
});

els.symbolInput.addEventListener("focus", () => renderSearchDropdown(els.symbolInput.value));
els.symbolInput.addEventListener("input", () => renderSearchDropdown(els.symbolInput.value));
els.symbolInput.addEventListener("blur", () => setTimeout(() => els.searchDropdown.classList.add("hidden"), 180));
els.symbolInput.addEventListener("keydown", (e) => {
  const items = els.searchDropdown.querySelectorAll(".search-item[data-sym]");
  if (e.key === "ArrowDown" && items.length) {
    e.preventDefault();
    state.searchActiveIdx = (state.searchActiveIdx + 1) % items.length;
    items.forEach((el, idx) => el.classList.toggle("active", idx === state.searchActiveIdx));
    items[state.searchActiveIdx]?.scrollIntoView({ block: "nearest" });
  } else if (e.key === "ArrowUp" && items.length) {
    e.preventDefault();
    state.searchActiveIdx = (state.searchActiveIdx - 1 + items.length) % items.length;
    items.forEach((el, idx) => el.classList.toggle("active", idx === state.searchActiveIdx));
    items[state.searchActiveIdx]?.scrollIntoView({ block: "nearest" });
  } else if (e.key === "Escape") {
    els.searchDropdown.classList.add("hidden");
  } else if (e.key === "Enter") {
    e.preventDefault();
    els.analyzeBtn.click();
  }
});

document.getElementById("allStocksBtn").addEventListener("click", () => {
  document.getElementById("allStocksModal").classList.remove("hidden");
  renderDirectoryTable();
  els.dirSearchInput.focus();
});
els.dirSearchInput.addEventListener("input", renderDirectoryTable);
els.dirSectorSelect.addEventListener("change", renderDirectoryTable);
els.dirSortSelect.addEventListener("change", renderDirectoryTable);
document.getElementById("refreshDirectoryBtn").addEventListener("click", () => loadSymbols(true));

document.querySelectorAll(".tf-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    loadAnalysis(state.symbol, btn.dataset.tf);
    loadAutoSignals(btn.dataset.tf);
  });
});

document.querySelectorAll(".refresh-signals-btn").forEach((btn) => {
  btn.addEventListener("click", () => loadAutoSignals(state.tf, true));
});

document.querySelectorAll(".sig-filter-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.signalFilter = btn.dataset.filter;
    document.querySelectorAll(".sig-filter-btn").forEach((b) => b.classList.toggle("active", b === btn));
    renderSignalsBoard(state.signalsPayload);
  });
});

["toggleOB", "toggleLiq", "toggleEMA", "togglePlan"].forEach((id) => {
  document.getElementById(id).addEventListener("change", drawChart);
});

document.getElementById("scannerTabBtn").addEventListener("click", () => {
  els.analyzerView.classList.add("hidden");
  els.scannerView.classList.remove("hidden");
  runScanner();
});

document.getElementById("backToChartBtn").addEventListener("click", () => {
  els.scannerView.classList.add("hidden");
  els.analyzerView.classList.remove("hidden");
});

document.getElementById("runScannerBtn").addEventListener("click", runScanner);

document.getElementById("csvModalBtn").addEventListener("click", () => document.getElementById("csvModal").classList.remove("hidden"));
document.getElementById("pineModalBtn").addEventListener("click", async () => {
  document.getElementById("pineModal").classList.remove("hidden");
  const res = await fetch("/api/pinescript");
  const json = await res.json();
  document.getElementById("pineCodeBox").value = json.code || "";
});

document.querySelectorAll(".close-modal").forEach((btn) => {
  btn.addEventListener("click", () => document.getElementById(btn.dataset.close).classList.add("hidden"));
});

document.getElementById("copyPineBtn").addEventListener("click", async () => {
  const box = document.getElementById("pineCodeBox");
  await navigator.clipboard.writeText(box.value);
  document.getElementById("copyPineBtn").textContent = "Copied!";
  setTimeout(() => (document.getElementById("copyPineBtn").textContent = "Copy Pine Script"), 1500);
});

document.getElementById("submitCsvBtn").addEventListener("click", async () => {
  const file = document.getElementById("csvFileInput").files[0];
  if (!file) return alert("Please select a CSV file first.");
  const csv = await file.text();
  const symbol = document.getElementById("csvSymbol").value || "CUSTOM";
  const base_tf = document.getElementById("csvBaseTf").value;
  const res = await fetch("/api/upload-csv", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ symbol, base_tf, csv }),
  });
  const json = await res.json();
  if (!res.ok) return alert(json.error || "CSV parse error");
  document.getElementById("csvModal").classList.add("hidden");
  renderAnalysis(json);
});

window.addEventListener("resize", () => {
  if (state.data?.active?.series?.candles?.length) drawChart();
  else if (state.data?.meta?.live_snapshot?.close) drawLiveSnapshotChart(state.data.meta.symbol, state.data.meta.live_snapshot);
});

loadSymbols();
loadAutoSignals("1d");
loadAnalysis("OGDC", "1d");
