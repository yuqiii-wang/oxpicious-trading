-- ============================================================================
--  static.docs seed — derivatives & market pages: futures, options
--  panels, ETF margin, margin trends, debt.
-- ============================================================================

DELETE FROM static.docs WHERE doc_id LIKE 'ui.futures.%';
DELETE FROM static.docs WHERE doc_id LIKE 'ui.options.%';
DELETE FROM static.docs WHERE doc_id LIKE 'ui.etf-margin.%';
DELETE FROM static.docs WHERE doc_id LIKE 'ui.margin.%';
DELETE FROM static.docs WHERE doc_id LIKE 'ui.debt.%';

INSERT INTO static.docs (doc_id, title, intro, series, notes, ordinal) VALUES
(
  'ui.futures.price-curves',
  NULL,
  'Futures price curves for {{product}} ({{name}}): one settlement-price line per contract plus the underlying spot line for index futures. The contract fan at any date is the TERM STRUCTURE — ascending with maturity = contango (the carry cost of longs), inverted = backwardation (near tension, hedging pressure); the fan compressing into the spot line is convergence at work.',
  '[
    {"key": "spot", "name": "{{name}}", "unit": "index pts", "description": "underlying (spot) daily close — the convergence anchor every contract ages toward"},
    {"key": "expiryDots", "name": "__expiry_dots__", "description": "each live contract''s expiry date — the convergence endpoint"}
  ]'::jsonb,
  '[
    {"key": "contracts", "text": "Contracts are distinguished by maturity; matured contracts stop at their expiry."}
  ]'::jsonb,
  0
),
(
  'ui.futures.corr',
  NULL,
  '20-day rolling correlation vs the underlying (corr_price_vs_underlying), one line per contract — {{nActive}} active · {{nMatured}} matured, y ∈ [−1, 1]. ρ pinned near 1 = the contract is pure beta on the underlying (basis/hedge trades viable); ρ ebbing toward 0 = decoupling from spot — rare, and it voids basis-convergence premises while it lasts.',
  NULL,
  '[
    {"key": "lockstep", "text": "+1 = the contract moves in lockstep with the underlying; 0 = no linear relation."}
  ]'::jsonb,
  0
),
(
  'ui.futures.basis',
  NULL,
  'Basis convergence (contrarian): per-contract signed gap (futures − spot) in bps, collapsing to 0 as each contract ages toward expiry. A fat positive basis = carry-rich longs (leveraged demand); a negative basis = hedging pressure / pessimism. The decay into expiry is the tradable convergence — a rapid premium decay before expiry signals leveraged-long liquidation.',
  '[
    {"key": "zeroLine", "name": "__zero_line__", "unit": "bps", "description": "the convergence target — futures meets spot (gap = 0)"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.options.greeks',
  NULL,
  'Per-expiry Greek profile vs moneyness m = K/S (calls solid, puts dashed, one group per expiry month). Units: {{units}}.{{#positioning}} The vertical line is the OI-weighted mean moneyness of the combined CALL+PUT book, labeled with the chain positioning metric {{tag}} ({{formula}}). The tilt flags the crowded side of the chain — the side dealer hedging amplifies and that unwinds fastest.{{/positioning}}{{^positioning}} Theta/rho have no positioning metric — no metric line.{{/positioning}}',
  NULL, NULL, 0
),
(
  'ui.options.options-trend',
  NULL,
  'Three synchronized option-flow charts for {{underlying}}: (1) Expiry OI Bands — per-expiry OI by strike vs the spot line (where exposure concentrates: the band walls are the strike zones spot grinds against — dealer hedging makes heavy OI magnet-like); (2) P/C OI ratio = put OI / call OI of the selected cohorts with MA5/MA20 — ratio >1 = hedging tilt (defensive lean), <1 = upside chase, 1 = neutral; (3) call vs put total OI (mil contracts) — the market''s engaged derivatives exposure.',
  '[
    {"key": "spot", "name": "Spot", "unit": "元", "description": "underlying daily closing price"},
    {"key": "oiBands", "name": "OI Bands", "description": "per-expiry open-interest bands by strike over time — the OI walls spot trades against"},
    {"key": "pcRatio", "name": "P/C OI Ratio", "unit": "ratio", "description": "put OI / call OI of the selected cohorts; >1 defensive, <1 chasing"},
    {"key": "pcMa5", "name": "MA5", "unit": "ratio", "description": "5-day mean of the P/C ratio"},
    {"key": "pcMa20", "name": "MA20", "unit": "ratio", "description": "20-day mean of the P/C ratio — the positioning trend"},
    {"key": "callOi", "name": "Call OI", "unit": "mil contracts", "description": "daily total call open interest"},
    {"key": "putOi", "name": "Put OI", "unit": "mil contracts", "description": "daily total put open interest"}
  ]'::jsonb,
  '[
    {"key": "cohortAgg", "text": "Charts 2 and 3 aggregate ONLY the selected expiry cohorts; lines break on dates where the selection has no data."},
    {"key": "latestDate", "text": "Latest data date: {{lastDate}}."}
  ]'::jsonb,
  0
),
(
  'ui.options.vol-index',
  NULL,
  'CBOE-VIX analog for the selected underlying: 100·√(30d constant-maturity model-free variance) from the OTM-strip replication on settlement prices (CBOE method, r = 2%) — the smile LEVEL. A swell = fear bid (hedges chased, they are rich here); a trough = complacency (hedges cheap — the VRP window opens); both extremes revert. The chart below correlates it with spot: rolling Pearson ρ of the daily spot log-return vs the daily vol-index log-change over 20/60/252 sessions (the CBOE VIX-vs-spot ''fear gauge'' convention — returns vs changes, never the trending levels; the 5-session stride samples are linearly interpolated to daily for display reads). ρ toward -1 = spot down days bid vol (classic leverage effect); ρ rising toward 0 = vol decoupling from direction.',
  '[
    {"key": "vix", "name": "{{label}} VIX", "unit": "vol pts", "description": "daily 30-day model-free implied-volatility index (the smile LEVEL)"},
    {"key": "spot", "name": "{{spotName}}", "unit": "price", "description": "underlying close on the right-hand axis (context overlay, v_etf_margin / v_index_daily)"},
    {"key": "corr", "name": "Corr 20d/60d/252d", "unit": "ρ", "description": "rolling Pearson corr of daily spot log-return vs vol-index log-change (options_vol_index_vs_spot_price_corr)"}
  ]'::jsonb,
  '[
    {"key": "settle", "text": "SZSE ETF legs inherit the known ETF settle-data condition; CFFEX index legs carry the deep history."}
  ]'::jsonb,
  0
),
(
  'ui.options.vol-smile',
  NULL,
  'IV (%) vs moneyness m = K/S per expiry month — the smile snapshot. Per-expiry OI-weighted smile skewness γ₁ = μ₃/σ³ (IV weighted by raw OI count floored at 1 — premium never weights). A fat negative γ₁ = the put wing is bid (crash-hedge demand — fear priced in the wings); a stretched positive = call chase (upside speculation); crowded wings on either side snap back as the hedging flow mean-reverts.',
  NULL,
  '[
    {"key": "skewReadout", "text": "Per-expiry OI-wtd skewness (3rd moment): {{skewTags}}"}
  ]'::jsonb,
  0
),
(
  'ui.options.skew',
  NULL,
  'Spot vs Skew Price = S × (1 + (metric − neutral) × 10%). Metric: {{metric}}. Contracts vote with raw OI (zero OI = no vote); greeks from Black-76 IV off settlements — premium is the value, never the vote (skew_type={{mode}}, neutral on the spot curve). Skew price riding above spot = positioning tailwind; the bottom panel''s per-expiry convergence (skew − spot collapsing to 0 at expiry) is the contrarian companion — converging gaps into expiry mean the positioning is spent.',
  '[
    {"key": "spot", "name": "Underlying Spot", "unit": "{{unit}}", "description": "underlying daily closing price (the neutral anchor)"},
    {"key": "meanSkew", "name": "{{meanSeriesName}}", "unit": "{{unit}}", "description": "mean skew-adjusted price — spot rebased by the positioning metric"},
    {"key": "gap", "name": "Skew price vs spot gap (%)", "unit": "%", "description": "per-expiry convergence chart: skew price minus spot, collapsing to 0 at expiry"}
  ]'::jsonb,
  '[
    {"key": "shadeBands", "text": "Shade bands: the spot↔skew gap per active expiry set."},
    {"key": "bandsLayer", "text": "Bands layer (analysis.options_bands v2 — OI-mass corridor): the gray shade = strikes enclosing the central 80% of pooled chain OI (P10..P90) — the options-bounded region; markers = fresh corridor crosses vs the prior session (EXIT_LOW below the line — validated snap-back-up: close <= P10 = 90% up over the next 5 sessions, mean +4.5%; EXIT_HIGH above — 89% down; REENTER = a fresh re-cross back inside). AMPLIFIED exits (edge_sig) fire when the exchange had just extended the strike grid the same way (>= 2 new strikes listed in the trailing 40 sessions; e.g. 000300 2025-08-28 EXIT_HIGH with 6 fresh higher strikes) — the breach is into freshly-listed price territory, not routine corridor noise. The WALL SHADES mark each side''s chain-dominant OI wall zone (analysis.options_walls, wall_type=''zone''): band = the zone''s strike range, center line = its OI-weighted strike; CALL walls act as resistance/cap, PUT walls as support/floor; lifecycle (ACTIVE > ERODED > BREACHED). Spot''s OI-mass position (<=25% of OI below spot) is the UP lean zone, strongest when every expiry''s moneyness skew sits above spot (mean 10-session +1.57%)."},
    {"key": "lineWidth", "text": "Per-expiry line WIDTH encodes the expiry''s absolute open interest (peak daily calls+puts contracts, sqrt-scaled); the plotted values remain ratio-based. The pipeline OI stats per group (analysis.options_oi_stats): OI change vs 5/20 sessions (Δ5d/Δ20d, + = positions added / − = closed or rolled) and the trailing-20-session max (current OI at that max = a 20-session OI high)."}
  ]'::jsonb,
  0
),
(
  'ui.options.skew.intro.oi-moneyness',
  NULL,
  'Spot vs Skew-Adjusted Price = S × E[M], E[M] = Σ(OI·K/S) / Σ(OI) per expiry — where open interest sits vs spot. Contracts vote with raw OI lots (floored at 1) — never premium/notional, no IV: a 500-lot deep-OTM strike outvotes a 100-lot ATM one (skew_type=oi_moneyness). E[M] > 1 = OI parked overhead (the supply zone spot must chew through), < 1 = support beneath; the bottom panel''s OI convergence (skew price − spot, collapsing to 0 at expiry) is the contrarian companion — gaps converging into expiry mean the positioning is spent.',
  NULL, NULL, 0
),
(
  'ui.options.skew.metric.greek-delta',
  NULL,
  'Delta-wtd Put/Call Ratio dpcr = Σ OI·|Δ| (puts) / Σ OI·|Δ| (all) per expiry — where DIRECTIONAL exposure sits (delta-weighted refinement of the put/call ratio; 0.5 = balanced book, >0.5 put-tilted/bearish, <0.5 call-tilted/bullish; OI is two-sided — exposure concentration, not signed bets)',
  NULL, NULL, 0
),
(
  'ui.options.skew.metric.greek-gamma',
  NULL,
  'Gamma Balance = (Σ OI·Γ calls − Σ OI·Γ puts)/(Σ OI·Γ all) per expiry — GEX-style dealer-sign convention: >0 call OI dominates where gamma lives (long-gamma regime, vol suppression/pin), <0 put OI dominates (short-gamma regime, moves amplify)',
  NULL, NULL, 0
),
(
  'ui.options.skew.metric.greek-vega',
  NULL,
  'Vega Wing Balance = (Σ OI·ν calls − Σ OI·ν puts)/(Σ OI·ν wings) on the 0<|Δ|<0.5 OTM wings per expiry — the open-interest mirror of the 25Δ risk reversal: >0 upside vol demand, <0 downside (crash-hedge) vol demand',
  NULL, NULL, 0
),
(
  'ui.options.spot-skew',
  NULL,
  'Smile skew vs time in delta space — strikes drift with spot, so full smiles overplot; the tracked scalar is spot-centered. Today: RR{{delta}} = IV({{delta}}Δ call) − IV({{delta}}Δ put) per real expiry, vol pts — positive = call wing rich, negative = put wing rich; the line is ATM IV. Nearest-|δ| contract per expiry, no OI weighting; IVs Black-76 off settlements (OI-weighted positioning skews live in the shared skew panel). History: three grids on a shared time axis — spot / ATM IV (the LEVEL, VIX analog) / RR (the TILT, SKEW analog), with the ±2σ(20d) extreme band. The trade read: fade ±2σ skew extremes — they historically mean-revert; RR rising on a falling level = fear premium, quick to bleed.',
  '[
    {"key": "rrToday", "name": "RR{{delta}} (C−P)", "unit": "vol pts", "description": "risk reversal per real expiry: IV({{delta}}Δ OTM call) − IV({{delta}}Δ OTM put)"},
    {"key": "atmToday", "name": "ATM IV", "unit": "%", "description": "at-the-money IV per expiry (line)"},
    {"key": "spot", "name": "Spot", "description": "underlying price (top grid)"},
    {"key": "atmHist", "name": "ATM IV", "unit": "%", "description": "smile LEVEL per date (middle grid — the VIX analog)"},
    {"key": "rrFront", "name": "RR{{delta}} front", "unit": "vol pts", "description": "front-expiry risk reversal — the smile TILT, SKEW analog (solid)"},
    {"key": "rrMean", "name": "RR{{delta}} mean", "unit": "vol pts", "description": "all-expiry mean risk reversal (dashed)"},
    {"key": "mfVol", "name": "MF Vol 30d", "unit": "vol pts", "description": "30-day model-free VIX-style index on the LEVEL grid (analysis.options_vol_index)"}
  ]'::jsonb,
  '[
    {"key": "gaps", "text": "Gaps in the RR series = no contract with |δ| near {{deltaRatio}} that day{{#deepWing}} (the deep wing is sparse){{/deepWing}}."}
  ]'::jsonb,
  0
),
(
  'ui.options.interest-wall',
  NULL,
  'Per-strike OI stacked by expiry month — calls right (+), puts left (−). Bar height = raw OI contracts per strike (not premium- or notional-weighted): walls locate where contracts sit, not dollar exposure. Reference marks: spot, the call/put wall zones, MaxPain and the OI-weighted strike. The read: spot gravitates toward MaxPain into expiry (dealer-hedging pin); a wall''s surrender (a close meaningfully past the zone — breaches hold on only ~1% of days, rare and high-attention) fuels the move beyond it, while walls repel approach.',
  NULL,
  '[
    {"key": "dominance", "text": "Wall dominance: only the dominant wall is drawn when one side''s wall OI is >33% larger; comparable walls (within 33%) draw both — a balanced market."}
  ]'::jsonb,
  0
),
(
  'ui.etf-margin.panel',
  NULL,
  'Single-ETF daily chart of {{code}} {{name}} ({{#isBond}}bond ETF — rebased close line{{/isBond}}{{^isBond}}equity ETF — adjusted OHLC, so dividends/splits draw no fake gaps{{/isBond}}): MA20/60/120 anchors (the monthly→half-year MA ladder){{#divEst}}; the Div Est line is the cum-dividend fair-value curve anchored on each ex-date''s post-drop close, regrowing exponentially to the next cum level by the next ex-date{{/divEst}}; RZ (融资) margin balance = the stock of leveraged longs and RQ (融券) = short interest, both as scaled scores; turnover bars (亿元). RZ swelling into rising price = leveraged longs crowding (the fuel that unwinds hardest); RQ swelling = shorts building (squeeze risk the other way) — the balance inflections against price are the read. Div Est hugging the candles = dividend-accrual-like drift; a widening gap = pure market move.',
  '[
    {"key": "bondClose", "name": "{{priceName}}", "unit": "{{unit}}", "description": "adjusted close rebased to % change from the first valid close"},
    {"key": "ohlc", "name": "{{priceName}}", "unit": "{{unit}}", "description": "adjusted OHLC candles, uniformly rebased in percentage mode"},
    {"key": "ma20", "name": "MA20", "unit": "{{unit}}", "description": "20-day mean of the rebased close — the monthly anchor"},
    {"key": "ma60", "name": "MA60", "unit": "{{unit}}", "description": "60-day mean of the rebased close — the quarterly swing anchor"},
    {"key": "ma120", "name": "MA120", "unit": "{{unit}}", "description": "120-day mean of the rebased close — the half-year regime line"},
    {"key": "divEst", "name": "Div Est", "unit": "{{unit}}", "description": "dividend price estimation curve (analysis.dividend_est): cum-dividend fair-value line anchored on each ex-date''s post-drop close, growing exponentially to the next cum-dividend level (close(next ex) + next D) on the record date; open tail accrues at the last dividend yield / frequency"},
    {"key": "rz", "name": "cash borrow balance", "description": "RZ 融资 balance — the stock of leveraged longs (the plotted value is a scaled score; quote balances in raw yuan)"},
    {"key": "rq", "name": "sec borrow balance", "description": "RQ 融券 balance — short interest (the plotted value is a scaled score; quote balances in raw yuan)"},
    {"key": "amount", "name": "Amount", "unit": "亿元", "description": "daily trading turnover (成交金额) — the participation behind the move"}
  ]'::jsonb,
  '[
    {"key": "rebase", "text": "Percentage mode rebases price series to % change from the first valid close; Amount and margin scores are not rebased."},
    {"key": "scores", "text": "Margin series are plotted as shifted/clipped scores, not raw yuan — quote balances from their raw values."},
    {"key": "divEstAdjusted", "text": "Div Est is drawn in adjusted price space (raw curve × adj factor) so it overlays the adjusted candles; its RAW CNY value and the segment''s next ex-date / next dividend ride alongside."}
  ]'::jsonb,
  0
),
(
  'ui.margin.trends',
  NULL,
  'Margin trend composite: the industry''s aggregate RONGZI margin line (RZ balance outstanding = the stock of leveraged longs, or RZ daily buy = the flow of fresh leveraged demand), over daily return bars intensity-coded by margin share (RZ-buy / turnover tercile) with a trailing-20d return-vol line. Leverage chasing into rising returns = a crowded trend (fragile under forced unwinds); balance falling while returns rise = a deleveraging rally (weaker foundation); balance rising into flat/falling prices = pent-up leverage.',
  NULL,
  '[
    {"key": "attribution", "text": "Industry attribution aggregates member stock+ETF margin; exchange attribution is the official market-wide total."},
    {"key": "category", "text": "Industry Category toggle picks the member side: All = combined SUM(stock+etf) (analysis.margin_industry_stats), ETF = the ETF-member side alone, Stock = the composition-union stock side (analysis.margin_industry_stock_composition — member indices'' stock compositions). The Roof/Floor + EMA6 overlays are computed on the combined All curve only."}
  ]'::jsonb,
  0
),
(
  'ui.margin.hyped-drained',
  NULL,
  'Hyped vs Drained by market regime: mean |daily return| % on Drained (bottom RZ-buy-share-of-turnover tercile — no margin chase) vs Hyped (top tercile — margin chase) days within each market regime (calm ~71% of days / hot / panic / quiet from the code''s own EWMA vol & amount z-scores), each labeled with its amplification ×ratio. Hyped > Drained means leveraged money amplifies moves in that regime — the crowd that unwinds into the next swing.',
  NULL,
  '[
    {"key": "regimeRows", "text": "Regime split needs stats.market_regimes rows for the code; codes without them degrade to the empty state."}
  ]'::jsonb,
  0
),
(
  'ui.margin.trends.group.roofFloorTrend',
  'Roof/Floor Trendlines',
  'The displayed curve''s trailing-window Roof/Floor LINES: per date the window''s rolling MAX (the roof, above the curve) and MIN (the floor, below) of the curve itself, drawn on the curve''s own axis (same 100M-yuan scale). On industry the member-delta change dates are excluded — the population jump behind the averages is not margin behavior — so both lines break at the member-change dots; the exchange totals carry no membership, so only null-curve days break there. The windows are the ma-spread Gaps row''s six lookbacks (60/120/252/504/756/1260 trading rows); picking a window here owns the shared Roof/Floor slot (exclusive with the Gaps row and the EMA6 button), re-picking the active window turns the overlay off.',
  NULL, NULL, 0
),
(
  'ui.margin.trends.group.roofFloorGaps',
  'Roof/Floor Gaps',
  'The displayed curve''s signed distance from its trailing-window rolling extremes — Gap Low(Wd) = curve − rolling MIN (≥ 0, distance off the floor), Gap High(Wd) = curve − rolling MAX (≤ 0, distance off the roof) — drawn as two band-offset lines on the fixed right axis (zero pinned mid-band). On industry the member-delta change dates are excluded BOTH from every window (a structural jump can never become the range extreme) and on the day itself (the gap values are NULL — the lines break at the member-change dots); the exchange totals carry no membership, so only null-curve days break. Same six windows and the same shared slot as the Trendlines row: picking a window here switches the overlay to the gaps plot.',
  NULL, NULL, 0
),
(
  'ui.margin.trends.group.ema6',
  'EMA6',
  'The BALANCE curve''s 6-day exponential moving average (span 6, alpha = 2/7, the adjust=False recursion y_t = a·x_t + (1−a)·y_{t-1} seeded with the first value) — a smooth trend read drawn TOGETHER WITH the main curve on the main curve''s own y-axis (user-directed 2026-12-12 ''same y-axis as the main curve''; balance only — the Buy flow''s EMA is noise, so the button disables on the Buy view). On industry the member-delta change dates are SKIPPED: they contribute no input to the recursion and carry no EMA value (the line breaks at the member-change dots — the population jump never blends into the average); the exchange totals carry no membership, so only null-curve days break. The overlay group rides Normalized industry mode AND the Exchange scope directly (no normalized mode there); the button toggles the overlay and owns the shared Roof/Floor slot exclusively (turning it on clears a picked Roof/Floor window).',
  NULL, NULL, 0
),
(
  'ui.debt.oml',
  NULL,
  'PBoC medium-term liquidity ops: the cumulative net balance (outright repo + MLF) against daily injections/withdrawals. A steepening balance = a liquidity tailwind for risk assets (the funding tide rising); an ebbing one = the tide receding; injection bursts clustered around quarter ends/holidays are seasonal smoothing, not a stance change.',
  '[
    {"key": "cum", "name": "Cumulative balance", "unit": "亿元", "description": "cumulative net outright repo + MLF balance — the medium-term liquidity tide"},
    {"key": "outrightIn", "name": "Outright injection", "unit": "亿元", "description": "daily outright repo auction buys (start quantity)"},
    {"key": "mlfIn", "name": "MLF injection", "unit": "亿元", "description": "daily MLF lending (start quantity) — the medium-term policy facility"},
    {"key": "outrightOut", "name": "Outright withdrawal", "unit": "亿元", "description": "daily outright repo maturities/settlements (end quantity)"},
    {"key": "mlfOut", "name": "MLF withdrawal", "unit": "亿元", "description": "daily MLF maturities (end quantity)"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.omo-7d',
  NULL,
  'PBoC daily OMO: the 7-day reverse-repo policy rate against the repo lifecycle (injections, withdrawals, cumulative net balance). The 7d rate is THE policy anchor — a cut lowers the whole funding curve and ordinarily cheers risk assets; net injection streaks show the PBoC smoothing intraweek liquidity, and a balance ebbing while the rate holds = neutral-to-draining.',
  '[
    {"key": "rate", "name": "OMO 7D rev-repo rate (%)", "unit": "%", "description": "the 7-day reverse-repo auction rate — the policy rate anchor"},
    {"key": "repoIn", "name": "Repo start (injection)", "unit": "亿元", "description": "daily 7-day reverse-repo lending volume"},
    {"key": "repoOut", "name": "Repo end (withdrawal)", "unit": "亿元", "description": "daily reverse-repo maturities (absolute value)"},
    {"key": "cum", "name": "Cumulative balance", "unit": "亿元", "description": "cumulative net reverse-repo balance — the short-term liquidity tide"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.omo-1d',
  NULL,
  'The Macro page''s CN-region OMO panel in OVERNIGHT mode: the overnight reverse-repo policy rate (隔夜逆回购) against the 7-day reverse-repo lifecycle — injections, withdrawals, cumulative net balance. The overnight variety (tool since 2026-06-29) is a fixed-rate, quantity-tender operation priced 25bp above the 7-day OMO rate — a ceiling-style corridor tool deployed around funding pinch points (quarter ends, holidays); its use alone signals the funding floor is being defended.',
  '[
    {"key": "rate", "name": "Overnight OMO rev-repo rate (%)", "unit": "%", "description": "overnight reverse-repo fixed rate = 7d OMO rate + 25bp (holds flat between operations)"},
    {"key": "repoIn", "name": "Repo start (injection)", "unit": "亿元", "description": "daily 7-day reverse-repo lending volume"},
    {"key": "repoOut", "name": "Repo end (withdrawal)", "unit": "亿元", "description": "daily reverse-repo maturities (absolute value)"},
    {"key": "cum", "name": "Cumulative balance", "unit": "亿元", "description": "cumulative net reverse-repo balance — the short-term liquidity tide"}
  ]'::jsonb,
  '[
    {"key": "publishSince", "text": "Overnight ops publish since 2026-06-29 — earlier dates are blank."}
  ]'::jsonb,
  0
),
(
  'ui.debt.shibor',
  NULL,
  'SHIBOR (Shanghai Interbank Offered Rate) fixings across tenors: overnight, 1-week, 1-month, 3-month, 6-month and 1-year. Short tenors (O/N, 1W) spike when interbank funding tightens; the 3M–1Y curve reflects the market''s expected path of policy rates. Compare with the OMO rate (the OMO panel on the Macro page''s CN region, the PBoC policy side) — persistent O/N spikes above the OMO rate signal liquidity stress.',
  '[
    {"key": "on", "name": "O/N", "unit": "%", "description": "overnight SHIBOR fixing"},
    {"key": "w1", "name": "1W", "unit": "%", "description": "1-week SHIBOR fixing"},
    {"key": "m1", "name": "1M", "unit": "%", "description": "1-month SHIBOR fixing"},
    {"key": "m3", "name": "3M", "unit": "%", "description": "3-month SHIBOR fixing"},
    {"key": "m6", "name": "6M", "unit": "%", "description": "6-month SHIBOR fixing"},
    {"key": "y1", "name": "1Y", "unit": "%", "description": "1-year SHIBOR fixing"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.frr',
  NULL,
  'ChinaMoney repo fixing rates (回购定盘利率) — the CFETS 11:30 fixings each trading day. FR = 银行间回购定盘利率 (whole interbank market incl. non-bank institutions; FR007 is the IRS floating-leg benchmark); FDR = 银银间回购定盘利率 (depositary institutions only — the DR-side fixing). FDR007 is THE PBoC operational-target gauge: since the 2024-07 framework reform it should hover around the 7-day OMO policy rate (the OMO rate line on the Macro page''s CN region, the PBoC policy side), so read FDR007−OMO as the funding-loose/tight dial; the FR007−FDR007 gap prices non-bank funding friction and widens in stress.',
  '[
    {"key": "fr001", "name": "FR001", "unit": "%", "description": "overnight repo fixing, whole interbank market (R-side)"},
    {"key": "fr007", "name": "FR007", "unit": "%", "description": "7-day repo fixing, whole interbank market — the IRS floating-leg benchmark"},
    {"key": "fr014", "name": "FR014", "unit": "%", "description": "14-day repo fixing, whole interbank market (cross-quarter window)"},
    {"key": "fdr001", "name": "FDR001", "unit": "%", "description": "overnight repo fixing, depositary institutions only (DR001)"},
    {"key": "fdr007", "name": "FDR007", "unit": "%", "description": "7-day repo fixing, depositary institutions only (DR007) — the PBoC operational-target gauge, anchored on the 7d OMO rate"},
    {"key": "fdr014", "name": "FDR014", "unit": "%", "description": "14-day repo fixing, depositary institutions only (DR014)"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.cgb',
  NULL,
  'China Treasury (ChinaBond) government bond yields for the 1Y, 5Y, 10Y and 30Y tenors (top plot). The 1Y end follows funding/policy expectations (moves with OMO/SHIBOR); the 10Y is the benchmark long rate priced off growth and inflation expectations; 30Y duration sentiment. The secondary plot is the TERM spread (期限利差): each tenor yield minus the 1Y yield, in bp — the curve slope / term premium, the treasury counterpart of the credit families'' credit spread over CGB. A flattening 10Y−1Y spread anticipates easing; steepening anticipates tightening or reflation; a negative (inverted) spread is the growth-scare reading.',
  '[
    {"key": "y1", "name": "1Y", "unit": "%", "description": "1-year CGB yield"},
    {"key": "y5", "name": "5Y", "unit": "%", "description": "5-year CGB yield"},
    {"key": "y10", "name": "10Y", "unit": "%", "description": "10-year CGB yield (the benchmark long rate)"},
    {"key": "y30", "name": "30Y", "unit": "%", "description": "30-year CGB yield (duration sentiment)"},
    {"key": "ts5", "name": "5Y−1Y", "unit": "bp", "description": "secondary plot: 5-year minus 1-year CGB yield (term spread 期限利差)"},
    {"key": "ts10", "name": "10Y−1Y", "unit": "bp", "description": "secondary plot: 10-year minus 1-year CGB yield — the benchmark curve-slope reading"},
    {"key": "ts30", "name": "30Y−1Y", "unit": "bp", "description": "secondary plot: 30-year minus 1-year CGB yield (long-end term premium)"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.lpr',
  NULL,
  'PBoC Loan Prime Rate (LPR) — the monthly lending benchmark announced on the 20th of each month (next business day if a holiday), flat between announcements. The 1Y LPR anchors corporate short-term lending costs; the 5Y+ LPR anchors mortgages — its cuts are the property-sector lever. An LPR cut with the OMO rate unchanged = targeted easing to credit, not the funding curve.',
  '[
    {"key": "y1", "name": "1Y LPR", "unit": "%", "description": "1-year LPR — the corporate short-term lending benchmark (monthly step)"},
    {"key": "y5", "name": "5Y+ LPR", "unit": "%", "description": "5-year-plus LPR — the mortgage benchmark"}
  ]'::jsonb,
  '[
    {"key": "step", "text": "Step lines: the rate holds flat between monthly announcements."}
  ]'::jsonb,
  0
),
(
  'ui.debt.credit-mtn',
  NULL,
  'ChinaBond medium-term note (中短期票据, MTN) yield curves — the generic CREDIT benchmark: three iconic grades (AAA / AA+ / AA) at one standard tenor (top plot). AAA prices the strongest quasi-sovereign and SOE issuers; AA+ and AA price progressively weaker industrial and local issuers. The secondary plot is each grade''s CREDIT spread — the curve yield minus the SAME-TENOR CGB yield, in bp: the 信用利差 the 理财 complex earns for bearing credit risk. Spread compression = the reach-for-yield phase; abrupt widening = a 2022-Q4-style 理财 redemption 负反馈. Curves are 到期 (yield-to-maturity) type from the public ChinaBond yield page.',
  '[
    {"key": "mtn_aaa", "name": "AAA", "unit": "%", "description": "top plot: 中债中短期票据收益率曲线(AAA) — the top-grade credit benchmark"},
    {"key": "mtn_aa_plus", "name": "AA+", "unit": "%", "description": "top plot: 中债中短期票据收益率曲线(AA+)"},
    {"key": "mtn_aa", "name": "AA", "unit": "%", "description": "top plot: 中债中短期票据收益率曲线(AA)"},
    {"key": "mtn_aaa_spread", "name": "AAA", "unit": "bp", "description": "secondary plot: AAA curve yield − same-tenor CGB yield (credit spread 信用利差)"},
    {"key": "mtn_aa_plus_spread", "name": "AA+", "unit": "bp", "description": "secondary plot: AA+ curve yield − same-tenor CGB yield (credit spread 信用利差)"},
    {"key": "mtn_aa_spread", "name": "AA", "unit": "bp", "description": "secondary plot: AA curve yield − same-tenor CGB yield (credit spread 信用利差)"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.credit-lgbv',
  NULL,
  'ChinaBond 城投债 (local-government financing vehicle, LGFV) yield curves — AAA / AA+ / AA(2). AA(2) is ChinaBond''s SECOND LAYER INSIDE THE AA GRADE, not a separate rating step: the AA 城投 bucket is large and internally dispersed, so it is split — AA(1) = the stronger half, AA(2) = the weaker half (lower market recognition, higher yield and spread). 城投 spreads are the POLICY-sensitive credit sector: 隐性债务 resolution, 特殊再融资 bonds and 化债 headlines compress or blow out the whole ladder; the AAA→AA(2) fan widening = internal 城投 stratification (weak-province issuers repricing). The secondary plot is each grade''s credit spread vs the same-tenor CGB, in bp.',
  '[
    {"key": "lgbv_aaa", "name": "AAA", "unit": "%", "description": "top plot: 中债城投债收益率曲线(AAA)"},
    {"key": "lgbv_aa_plus", "name": "AA+", "unit": "%", "description": "top plot: 中债城投债收益率曲线(AA+)"},
    {"key": "lgbv_aa_2", "name": "AA(2)", "unit": "%", "description": "top plot: 中债城投债收益率曲线(AA(2)) — the weaker half of the AA grade"},
    {"key": "lgbv_aaa_spread", "name": "AAA", "unit": "bp", "description": "secondary plot: AAA curve yield − same-tenor CGB yield (credit spread 信用利差)"},
    {"key": "lgbv_aa_plus_spread", "name": "AA+", "unit": "bp", "description": "secondary plot: AA+ curve yield − same-tenor CGB yield (credit spread 信用利差)"},
    {"key": "lgbv_aa_2_spread", "name": "AA(2)", "unit": "bp", "description": "secondary plot: AA(2) curve yield − same-tenor CGB yield (credit spread 信用利差)"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.credit-t2',
  NULL,
  'ChinaBond bank tier-2 capital bond (二级资本债) yield curves — the tier-2 leg of the 二永债 complex: AAA- / AA+ / AA. AAA- prices the big banks, AA+ the joint-stock and stronger city/rural commercial banks, AA the small banks where 不赎回 (skipping the 5+5 call) and the 包商银行 write-off precedent live. These are 到期 (yield-to-maturity) type yields off the public curve page — no 行权 (to-call) variant is published there, so the long end reads longer than the traded-to-call convention. The secondary plot is each grade''s credit spread vs the same-tenor CGB in bp; a tier-2 spread blowout is the classic stress early-warning (the 2022-Q4 redemption loop).',
  '[
    {"key": "t2_aaa_minus", "name": "AAA-", "unit": "%", "description": "top plot: 中债商业银行二级资本债收益率曲线(AAA-) — the big banks"},
    {"key": "t2_aa_plus", "name": "AA+", "unit": "%", "description": "top plot: 中债商业银行二级资本债收益率曲线(AA+)"},
    {"key": "t2_aa", "name": "AA", "unit": "%", "description": "top plot: 中债商业银行二级资本债收益率曲线(AA) — the 不赎回 risk zone"},
    {"key": "t2_aaa_minus_spread", "name": "AAA-", "unit": "bp", "description": "secondary plot: AAA- curve yield − same-tenor CGB yield (credit spread 信用利差)"},
    {"key": "t2_aa_plus_spread", "name": "AA+", "unit": "bp", "description": "secondary plot: AA+ curve yield − same-tenor CGB yield (credit spread 信用利差)"},
    {"key": "t2_aa_spread", "name": "AA", "unit": "bp", "description": "secondary plot: AA curve yield − same-tenor CGB yield (credit spread 信用利差)"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.credit-ncd',
  NULL,
  'ChinaBond negotiable certificate of deposit (同业存单, NCD) yield curves — AAA / AA+ / AA out to 1Y, the interbank CD pricing ladder. AAA NCDs are the cash-management 理财 complex''s core holding and the funding-side twin of SHIBOR: an AAA 1Y NCD yield above the MLF rate signals bank funding pressure; the AA+/AA spread over AAA is small-bank funding stress (it showed there first in the 2022-11 and 2024 squeezes). The secondary plot is each grade''s credit spread vs the same-tenor CGB, in bp.',
  '[
    {"key": "ncd_aaa", "name": "AAA", "unit": "%", "description": "top plot: 中债商业银行同业存单收益率曲线(AAA) — the cash-management benchmark"},
    {"key": "ncd_aa_plus", "name": "AA+", "unit": "%", "description": "top plot: 中债商业银行同业存单收益率曲线(AA+)"},
    {"key": "ncd_aa", "name": "AA", "unit": "%", "description": "top plot: 中债商业银行同业存单收益率曲线(AA)"},
    {"key": "ncd_aaa_spread", "name": "AAA", "unit": "bp", "description": "secondary plot: AAA curve yield − same-tenor CGB yield (credit spread 信用利差)"},
    {"key": "ncd_aa_plus_spread", "name": "AA+", "unit": "bp", "description": "secondary plot: AA+ curve yield − same-tenor CGB yield (credit spread 信用利差)"},
    {"key": "ncd_aa_spread", "name": "AA", "unit": "bp", "description": "secondary plot: AA curve yield − same-tenor CGB yield (credit spread 信用利差)"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.equity-premium',
  NULL,
  'Equity-bond risk premium (股债性价比 / 股债收益差) for one index — built nightly for the 10 study indices, any other index (e.g. the sell-side textbook''s 沪深300) on demand from the page''s build button; default 上证指数: the index earnings yield (100 / PE) minus the 10Y ChinaBond treasury yield, in percentage points. HIGH = equities cheap relative to bonds; LOW or negative = bonds favored. The channel is the premium''s own rolling 3-year (756-trading-day) mean ± 1σ / 2σ: above +1σ equities are cheap against bonds by the index''s own three-year history (the favor-equities reading), below −1σ bonds are favored; the channel and the percentile need 250 observations. The two legs ride the right axis so a move reads as equity-driven (earnings yield) or rates-driven (the 10Y yield — a falling 10Y lifts the premium with equities standing still, the 股债跷跷板). The percentile in the table (not plotted) is the premium''s rank over the index''s whole history since 2020.',
  '[
    {"key": "erp", "name": "ERP (E/P − 10Y)", "unit": "pp", "description": "earnings yield (100/PE) − 10Y CGB yield — the premium; high = equities cheap vs bonds"},
    {"key": "mean", "name": "3Y mean", "unit": "pp", "description": "rolling 3-year (756-row) mean of the premium — the channel center"},
    {"key": "p1", "name": "+1σ", "unit": "pp", "description": "channel: 3Y mean + 1 std"},
    {"key": "m1", "name": "−1σ", "unit": "pp", "description": "channel: 3Y mean − 1 std"},
    {"key": "p2", "name": "+2σ", "unit": "pp", "description": "channel: 3Y mean + 2 std"},
    {"key": "m2", "name": "−2σ", "unit": "pp", "description": "channel: 3Y mean − 2 std"},
    {"key": "ey", "name": "Earnings yield", "unit": "%", "description": "right axis: 100 / PE — the equity leg"},
    {"key": "cb10", "name": "10Y CGB yield", "unit": "%", "description": "right axis: ChinaBond 10Y treasury yield — the bond leg"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.stock-bond-seesaw',
  NULL,
  'The stock-bond see-saw (股债跷跷板) for {{index}} — built nightly for the 10 study indices, any other index on demand from the page''s build button: the same-day relation between the index''s daily return and the ChinaBond treasury yield''s change, per CGB tenor. POSITIVE correlation = the classic see-saw — stocks up, yields up, bond prices down, the two assets competing for the same money; NEGATIVE = stocks and bonds rallying together (a liquidity-driven dual rally, 股债双牛). The top plot shows the index close against the picked tenor''s yield ({{tenor}} on the right axis). The middle plot is the rolling {{metric}} over the trailing {{window}} for 1Y / 5Y / 10Y / 30Y: correlation reads direction and strength, beta the sensitivity in bp of yield change per 1% of index return. The bottom plot is each calendar year''s correlation (the last year to date) with the expanding correlation since the index''s first row. On the 10 study indices over 2020-2026 the relation is positive but regime-shifting: the full-sample 10Y correlation is roughly +0.10 to +0.21, the 1Y end sits near zero (policy-anchored) and the long end is the strongest (30Y roughly +0.13 to +0.23); it was strong in 2020 and 2023-2025 and near zero in 2021-22 and 2026 to date. The same-day pair is the correlation peak — no ±5-session lead/lag edge — so this is a same-day risk-regime gauge, not a timing signal.',
  '[
    {"key": "close", "name": "Index close", "unit": "pts", "description": "top plot, left axis: the index daily close"},
    {"key": "yield", "name": "CGB yield", "unit": "%", "description": "top plot, right axis: the picked tenor''s ChinaBond treasury yield"},
    {"key": "t1y", "name": "1Y", "unit": "corr / bp per 1%", "description": "middle plot: the rolling correlation (or beta) of the index return vs the 1Y CGB yield change — the policy-anchored end, near zero"},
    {"key": "t5y", "name": "5Y", "unit": "corr / bp per 1%", "description": "middle plot: the same rolling reading vs the 5Y CGB yield change"},
    {"key": "t10y", "name": "10Y", "unit": "corr / bp per 1%", "description": "middle plot: the rolling reading vs the 10Y CGB yield change — the headline tenor (drawn thicker)"},
    {"key": "t30y", "name": "30Y", "unit": "corr / bp per 1%", "description": "middle plot: the rolling reading vs the 30Y CGB yield change — the long end, where the relation is strongest"},
    {"key": "year", "name": "Calendar-year corr", "unit": "corr", "description": "bottom plot, bars: each calendar year''s correlation (the last year to date) at the picked tenor"},
    {"key": "expanding", "name": "Expanding corr", "unit": "corr", "description": "bottom plot, dashed line: the correlation since the index''s first row, read at each year''s end"}
  ]'::jsonb,
  '[
    {"key": "nulls", "text": "The return and the yield change are null on an index''s first row; a rolling reading appears once half its window has pairs (10 / 30 / 60), the expanding correlation after 120 pairs and a year''s correlation after 20."},
    {"key": "inputs", "text": "Returns are derived from the index close; the yield change is the ChinaBond yield''s move over the previous session in bp — both over consecutive sessions on which the 10Y yield is published."},
    {"key": "leadlag", "text": "Lead/lag is deliberately not plotted: in the 2026-11-29 study the same-day pair was the correlation peak, with no edge at ±5 sessions."}
  ]'::jsonb,
  0
),
(
  'ui.debt.curve-pca',
  NULL,
  'Principal-component (PCA) factorization of the China treasury (CGB) yield curve — the nine tenors 1Y to 30Y, on DAILY yield changes (the Litterman-Scheinkman level / slope / curvature decomposition). Point-in-time: each day''s fit uses only the changes up to that day (an expanding window), so the history is free of look-ahead. Two views share the factor colors: (1) the cumulative factor SCORES in bp since 2020-01-02, each restated on a named market metric — Level = the average yield''s change (a parallel shift), Slope = the 30Y−1Y spread''s change (steepening positive), Curvature = the 2Y−½(1Y+30Y) butterfly''s change (belly up positive; on this curve the factor is a short-end butterfly, not a mid-curve hump); (2) the SLOPE factor''s share of the daily yield-change variance — the one per-factor share kept (its beyond-calm regime ordering is the measured lead; the near-constant level ~75-77% and curvature ~4-5% shares and the loadings panel were removed 2026-12-06) — and the TOP-3 share, the part of a day''s move the three factors rebuild (~93%). Read level down + slope up as bull steepening (牛陡), level up + slope down as bear flattening (熊平); a rising slope share marks a long-short divergence regime.',
  '[
    {"key": "level", "name": "Level", "unit": "bp", "description": "cumulative level-factor score since 2020-01-02: the parallel-shift component, restated as the change in the average 1Y-30Y yield"},
    {"key": "slope", "name": "Slope", "unit": "bp", "description": "cumulative slope-factor score: the twist component, restated as the change in the 30Y−1Y spread (positive = steepening)"},
    {"key": "curvature", "name": "Curvature", "unit": "bp", "description": "cumulative curvature-factor score: the butterfly component, restated as the change in the 2Y−½(1Y+30Y) butterfly (positive = belly up)"},
    {"key": "share_slope", "name": "Slope share", "unit": "%", "description": "slope factor''s share of the daily yield-change variance (expanding window) — the one per-factor share kept"},
    {"key": "share_top3", "name": "Top-3 share", "unit": "%", "description": "the three factors'' combined share of the daily yield-change variance — the decomposition-quality metric (~93%)"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.carry',
  NULL,
  'Carry & roll-down per China treasury (CGB) tenor — the expected annual return of holding the tenor over the money-market funding cost under an UNCHANGED curve, in bp per year. Carry = the tenor yield minus FDR007 (the 11:30 fixing of the 7-day depositary-institution repo rate, the repo''s DR007 series — the all-day DR007 weighted average is not sourced): the return of funding the bond in 7-day repo before any curve move; negative = the bond yields less than the money costs (an inverted front end, typical when the market prices policy cuts). Roll-down = the price gain from the bond ageing one year down TODAY''S curve — (y_T − y_{T−1Y}) × the par bond''s modified duration, the one-year-shorter yield read linearly between the neighbouring published tenors; it is largest where the curve is steepest (the 7Y-10Y segment on 2020-2026 data) and is not defined for 1Y. Carry + roll = the 骑乘 (ride-the-curve) payoff. NOT a forecast: a parallel ~1bp up-move costs the tenor''s duration in bp of it. The funding rate itself rides the right axis — a funding squeeze (FDR007 jumping toward the short tenors'' yields) shows first as collapsing short-end carry.',
  '[
    {"key": "t1y", "name": "1Y", "unit": "bp/yr", "description": "the 1Y tenor''s selected metric (carry / roll-down / carry + roll)"},
    {"key": "t2y", "name": "2Y", "unit": "bp/yr", "description": "the 2Y tenor''s selected metric"},
    {"key": "t3y", "name": "3Y", "unit": "bp/yr", "description": "the 3Y tenor''s selected metric"},
    {"key": "t5y", "name": "5Y", "unit": "bp/yr", "description": "the 5Y tenor''s selected metric"},
    {"key": "t7y", "name": "7Y", "unit": "bp/yr", "description": "the 7Y tenor''s selected metric"},
    {"key": "t10y", "name": "10Y", "unit": "bp/yr", "description": "the 10Y tenor''s selected metric (the benchmark tenor, drawn thicker)"},
    {"key": "t15y", "name": "15Y", "unit": "bp/yr", "description": "the 15Y tenor''s selected metric"},
    {"key": "t20y", "name": "20Y", "unit": "bp/yr", "description": "the 20Y tenor''s selected metric"},
    {"key": "t30y", "name": "30Y", "unit": "bp/yr", "description": "the 30Y tenor''s selected metric"},
    {"key": "funding", "name": "FDR007 (funding)", "unit": "%", "description": "right axis: the DR007 fixing — the funding cost every carry is measured over"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.ncd-policy-spread',
  NULL,
  'The bank term-funding liquidity gauge: the 1Y ChinaBond NCD (同业存单) yield curves — AAA / AA+ / AA — against the two PBoC policy rates they are read against. Top plot: the yields and the policy-rate STEPS in % (a rate holds until the next operation). Bottom plot: each curve''s spread over each policy rate in bp. NCD − MLF is the classic gauge — BELOW ZERO the 1Y AAA NCD is funded inside the central bank''s 1Y window, i.e. ample long money (宽流动性 / 资产荒, the 2024 inversion reached −40 to −56bp); ABOVE ZERO banks are paying up for year money (the 2020-09 and 2023-Q4 signature). The MLF leg ENDS 2025-04-28 BY DESIGN: 2025-02-25 was the last single-rate MLF operation and MLF became a fixed-quantity multiple-price (美式) tender from 2025-03, so no single MLF rate exists after. NCD − OMO 7D is the same reading off the 7-day reverse-repo rate — the main policy rate since the 2024-07 reform and the gauge''s continuing leg (a ~70-80bp premium in the 2020 / 2023 stresses, single digits to ~20bp since 2024-09). The AA and AA+ spreads over AAA widen with small-bank funding stress.',
  '[
    {"key": "ncd_aaa", "name": "NCD AAA 1Y", "unit": "%", "description": "top plot: 中债商业银行同业存单收益率曲线(AAA) at 1Y"},
    {"key": "ncd_aa_plus", "name": "NCD AA+ 1Y", "unit": "%", "description": "top plot: 中债商业银行同业存单收益率曲线(AA＋) at 1Y"},
    {"key": "ncd_aa", "name": "NCD AA 1Y", "unit": "%", "description": "top plot: 中债商业银行同业存单收益率曲线(AA) at 1Y"},
    {"key": "mlf", "name": "MLF rate", "unit": "%", "description": "top plot: the MLF operation rate, a step — ends 2025-04-28 (no single MLF rate after)"},
    {"key": "omo", "name": "OMO 7D rate", "unit": "%", "description": "top plot: the 7-day OMO reverse-repo policy rate, a step"},
    {"key": "sp_aaa_mlf", "name": "AAA − MLF", "unit": "bp", "description": "bottom plot: NCD AAA 1Y − MLF rate — the classic funding gauge (below 0 = ample long money)"},
    {"key": "sp_aa_plus_mlf", "name": "AA+ − MLF", "unit": "bp", "description": "bottom plot: NCD AA+ 1Y − MLF rate"},
    {"key": "sp_aa_mlf", "name": "AA − MLF", "unit": "bp", "description": "bottom plot: NCD AA 1Y − MLF rate"},
    {"key": "sp_aaa_omo", "name": "AAA − OMO 7D", "unit": "bp", "description": "bottom plot: NCD AAA 1Y − OMO 7D rate — the continuing leg off the main policy rate"},
    {"key": "sp_aa_plus_omo", "name": "AA+ − OMO 7D", "unit": "bp", "description": "bottom plot: NCD AA+ 1Y − OMO 7D rate"},
    {"key": "sp_aa_omo", "name": "AA − OMO 7D", "unit": "bp", "description": "bottom plot: NCD AA 1Y − OMO 7D rate"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.cn-us-spread',
  NULL,
  'The China-US treasury yield spread (中美利差): the matched CGB (中债国债) and US Treasury par yields at 2Y / 5Y / 10Y / 30Y — stats.debt_treasury x stats.us_treasury, rows only on days BOTH curves are published (the US side rides the US banking-day calendar; US holidays drop out). The four spread lines are CGB − UST in bp (10Y = the headline): NEGATIVE means the CGB yields less than the UST, the standing state since 2022 — Chinese rates decoupled downward while the Fed fought inflation (the 10Y gap reached roughly −330bp in late 2026 vs roughly +150bp in 2020-2021). The spread is the foreign-flow and CNY-pressure gauge: a widening (more negative) gap pressures the currency and capital outflows, a narrowing swing is the foreign-inflow relief reading — foreign CGB holdings correlate with it. The two dashed legs on the right axis show WHICH side drove a move: a Fed cutting cycle drops the UST leg and narrows the gap with the CGB standing still.',
  '[
    {"key": "sp2", "name": "2Y", "unit": "bp", "description": "CGB 2Y − UST 2Y — the policy-differential proxy tenor"},
    {"key": "sp5", "name": "5Y", "unit": "bp", "description": "CGB 5Y − UST 5Y"},
    {"key": "sp10", "name": "10Y", "unit": "bp", "description": "CGB 10Y − UST 10Y — THE 中美利差 headline tenor (drawn thicker)"},
    {"key": "sp30", "name": "30Y", "unit": "bp", "description": "CGB 30Y − UST 30Y — the long-end duration-premium gap"},
    {"key": "cgb10", "name": "CGB 10Y", "unit": "%", "description": "right axis: the CGB 10Y yield — the domestic leg"},
    {"key": "ust10", "name": "UST 10Y", "unit": "%", "description": "right axis: the US Treasury 10Y par yield — the Fed leg"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.debt.yield-curves',
  NULL,
  'One ChinaBond yield curve — {{curve}} — at the {{tenor}} standard tenor (main plot: its yield to maturity, %; footer plot: {{spread}}, bp). The curve is read through its debt-type classification: 利率债 (rates) = the treasury CGB curve, the risk-free base every credit spread is measured against; 信用债 (credit) = 中短期票据 (MTN — the generic credit benchmark), 城投债 (LGFV — local-government financing vehicles), 二级资本债 (bank tier-2 capital bonds) and 同业存单 (NCD — bank term funding), each by rating (AAA the strongest issuers down to AA; AA(2) is ChinaBond''s weaker half of the AA grade). A credit curve''s spread is its CREDIT spread (信用利差) over the same-tenor CGB — the pay-off the 理财 complex earns for bearing credit risk: compression = the reach-for-yield phase, abrupt widening = a 2022-Q4-style redemption 负反馈. The treasury curve''s spread is its TERM spread (期限利差) over the 1Y — the curve''s slope / term premium: a flattening 10Y−1Y anticipates easing, steepening anticipates tightening or reflation, a negative spread is the inversion reading. Curves are 到期 (yield-to-maturity) type from the public ChinaBond yield page.',
  '[
    {"key": "yield", "name": "Yield", "unit": "%", "description": "main plot: the curve''s yield to maturity at the picked tenor"},
    {"key": "spread", "name": "Spread", "unit": "bp", "description": "footer plot: credit spread vs the same-tenor CGB (a credit curve) or term spread vs the 1Y CGB (the treasury curve)"}
  ]'::jsonb,
  '[
    {"key": "nulls", "text": "The spread is null where none is published — the treasury curve at or below 1Y has no term spread."},
    {"key": "sessions", "text": "One point per published interbank session; the tenor toggle lists only the standard tenors the curve publishes."}
  ]'::jsonb,
  0
),
(
  'ui.debt.yield-streaks',
  NULL,
  'Yield band-break streaks: the picked ChinaBond series'' {{series}} daily yield against the trailing {{window}} window''s static {{tightness}} zones. A streak is the maximal run of published observations above (high) / below (low) the window''s static band edge, bridging in-band gaps of ≤5 observations. A HIGH streak = the yield stretched vs its own trailing history (rates historically HIGH — the bond-market selloff side); a LOW streak = the yield compressed (yields historically LOW — the rally side, where most of the 2024-2026 history sits). The series universe is the treasury CGB curve (1Y / 5Y / 10Y / 30Y) plus the 12 ChinaBond credit curves at the standard tenors they publish (NCD 1Y only). The streak''s age and the yield''s distance from the band edge gauge how stretched the read is; the archive table''s per-streak start/end/max/min and day count are the DB registry (tested against each month''s own moving band), so an episode''s stored span can differ slightly from the static-edge shading.',
  '[
    {"key": "yield", "name": "Yield", "unit": "%", "description": "the picked series'' daily yield to maturity — the level the streaks shade against"},
    {"key": "highStreaks", "name": "High streaks", "description": "runs of observations above the window''s static top band edge — the yields-HIGH regime"},
    {"key": "lowStreaks", "name": "Low streaks", "description": "runs of observations below the window''s static bottom band edge — the yields-LOW regime"},
    {"key": "selected", "name": "Selected streak", "description": "the highlighted streak — the span the question should focus on"}
  ]'::jsonb,
  '[
    {"key": "staticEdge", "text": "Break bands are detected against the anchor window''s STATIC edge; the DB archive streaks (tested against each month''s own moving band) are the registry counterpart."},
    {"key": "sessions", "text": "Observations are published interbank sessions (the curves publish per session, including make-up weekend sessions) — the streak day counts are real-session counts, not trading-day counts."}
  ]'::jsonb,
  0
),
(
  'ui.debt.group.rsi',
  'RSI',
  'The SHORT-TERM SIGNAL RULE''s recent-high gauge — Wilder RSI of the YIELD LEVEL at the picked window, ranked against its own shifted trailing-row top-2% bar ({{rsw}} = the window; 30 primary / 25 secondary / 6 fastest — the debt-specific grid, not the equity 10/14; 60 + 90 the LONG windows of the 2026-12-16 debt-window study, where the recent-high entries at 60/90 carry the debt edge and the equity windows measure weakest on credit >=1Y; the pct row auto-arms 5%, the study''s debt-optimal tail). The chart shades the sessions where the RSI reads its bar (recent_high: the yield stretched HIGH = the bond at its year-LOW price = BUY the bond) and draws the RSI line + its bar on the right axis; the tooltip reads RSI vs bar. The rule columns ride analysis.debt_roof_floor_lines.',
  '[
    {"key": "rsi", "name": "RSI({{rsw}})", "unit": "", "description": "Wilder RSI({{rsw}}) of the yield level (right axis 0-100)"},
    {"key": "rsiBar", "name": "RSI({{rsw}}) bar", "unit": "", "description": "the RSI''s shifted trailing-252-row 98th-percentile bar — the state''s threshold"},
    {"key": "recentHigh", "name": "Recent-high state", "description": "shaded sessions where the RSI reads its bar — the yield recently high (BUY the bond)"}
  ]'::jsonb,
  '[
    {"key": "polarity", "text": "High yield-RSI = the yield stretched high = the bond CHEAP (its year-low price) — the BUY polarity, mirrored from a price chart."},
    {"key": "bar", "text": "The bar is the RSI''s own top-2% history rank SHIFTED one session (min 120 ranked days) — point-in-time, no look-ahead; the state reads 0 while the bar warms up."}
  ]'::jsonb,
  2
),
(
  'ui.debt.group.maTrend',
  'MA Trend',
  'The MA TREND overlay (2026-12-16, the debt-window study — user-directed "for debt ma20 can be more useful than ma5 for debt is less volatile"): the yield''s SMA at the DEBT-SIZED windows 20/60/120 (the equity ma5 crosses ~6.3x per series-year on CGB — whipsaw; the debt chain y>ma20>ma60>ma120 outreads the equity chain y>ma5>ma20>ma60 on every stat of the study). The picked chip draws that SMA line on the yield axis and shades the above-MA runs (the rising-yield arrangement — the bond-unfriendly side). No event markers on the plot (user-directed 2026-12-17) — the alignment chain''s full-stack edges stay data columns (analysis.debt_roof_floor_lines'' MA block; the stack BREAK measured credit >=1Y +24.1bp forward, hit 86%, 7/7 positive years — the studied bond-buy timing stat), and the caption readout carries the chain score at the anchor date. The plain trend STATE never beat buy&hold on the CGB legs — the state shading is context.',
  '[
    {"key": "maLine", "name": "MA({{maw}})", "unit": "%", "description": "the yield''s SMA({{maw}}) — a yield level on the left axis"},
    {"key": "maAbove", "name": "Above-MA state", "description": "shaded runs where the yield sits at/above its SMA — the rising-yield arrangement"}
  ]'::jsonb,
  '[
    {"key": "polarity", "text": "The yield BELOW its falling SMA = the yield downtrend the bond rides (context); the tradeable read (the full-stack BREAK) stays in the data columns ma_stack_ent/exit, not on the plot."},
    {"key": "score", "text": "The chain score 0..3 counts the positive legs (y>ma20, ma20>ma60, ma60>ma120); the caption readout shows it at the anchor date — 3 = the full bull-yield stack, 0 = the full bear-yield arrangement."}
  ]'::jsonb,
  3
),
(
  'ui.debt.group.roofFloor',
  'Roof/Floor Trendlines',
  'The MA-Spread roof/floor stack''s button rows: the WINDOW pick (published sessions, 60…1260; the 20d is not a roof/floor window — its top + 2nd anchors nearly coincide, degenerating the lines) enables that window''s High/Low envelope on the chart and arms the click-to-anchor interaction, and the EST-LEVELS toggle + method picker (median = the five methods'' consensus and the default — on trending yields the two-point trendline extrapolates far past its anchors, while the median consensus brackets the yield on ~95% of sessions) draw the quantitative roof/floor levels at the anchor date (analysis.debt_roof_floor_estimates).',
  NULL, NULL, 3
),
(
  'ui.debt.group.yieldStreaks',
  'Yield Streaks',
  'The PE card''s Valuation Streaks pattern on the YIELD LEVEL as button rows (mutually exclusive with RSI and Roof/Floor Trendlines): the WINDOW pick (published observations, 252/504/756/1260) sets the trailing band''s lookback and the TIGHTNESS pick (1/5/10%) its percentile edge — the band anchors at the picked date''s own month and trails back over the window. A HIGH streak = the yield closed above the band edge on consecutive published sessions (rates historically stretched — the bond selloff side); a LOW streak = below (compressed — the rally side); in-band gaps of up to 5 observations bridge inside one streak. The chart shades the anchor window''s static zones (light) plus the break streaks detected client-side against that same edge (darker) — click a chart date or an archive row to re-anchor the window; the archive table lists the DB registry''s episodes for the combo, tested against each month''s OWN moving band (analysis.debt_yield_streaks), so a stored span can differ slightly from the static-edge shading.',
  NULL, NULL, 4
),
(
  'ui.debt.roof-floor',
  NULL,
  'Roof/Floor Trendlines: the structural support/resistance LINES of the picked {{series}}''s YIELD per window ({{w}} published sessions) plus the quantitative est levels at the anchor date. The High/Low lines bound each session (the rolling max/min yield within the window); the Roof line runs through the window''s top + 2nd yield highs and the Floor line through its top + 2nd yield lows, extrapolated to the anchor date — click a date on the chart to move it (latest by default). Every level is a YIELD level (%): a yield pressing its roof = rates stretched HIGH = the bond at its year-LOW price (the debt BUY polarity), a yield at its floor the mirror. The Δ right-axis lines read the yield''s distance from each side''s LAST anchor (bp; crossing zero = past the anchor). The RSI State row adds the SHORT-TERM SIGNAL RULE''s recent-high gauge (the {{rsw}} window: shaded sessions where the Wilder RSI of the yield reads its shifted top-2% bar, the RSI line + bar on the right axis). The Est-levels view draws the picked {{method}}''s two horizontal dashed lines at the anchor date (analysis.debt_roof_floor_estimates — trendline = the drawn anchor line extrapolated, donchian = the window''s max/min yield, quantile = the rolling 90th/10th percentile, channel = OLS fit ± 2σ, boll = SMA ± 2σ, median = the consensus of the five; a level overrun on every one of the last 5 sessions draws faded). On a trending yield the two-point trendline extrapolates far past its anchors and can cross its own floor — the median consensus is the robust read (analysis.debt_roof_floor_lines / _estimates — since 2026-12-01 also the short-term signal rule''s table).',
  '[
    {"key": "yield", "name": "Yield", "unit": "%", "description": "the picked series'' daily yield — the level every roof/floor line reads against"},
    {"key": "highW", "name": "High({{w}}d)", "unit": "%", "description": "the rolling {{w}}-session max yield — the window''s upper bound (the Donchian roof extreme)"},
    {"key": "lowW", "name": "Low({{w}}d)", "unit": "%", "description": "the rolling {{w}}-session min yield — the window''s lower bound"},
    {"key": "roof", "name": "Roof({{w}}d)", "unit": "%", "description": "the structural resistance trendline through the window''s top + 2nd yield highs, extrapolated to the anchor date"},
    {"key": "floor", "name": "Floor({{w}}d)", "unit": "%", "description": "the mirror support trendline through the window''s top + 2nd yield lows"},
    {"key": "deltaLow", "name": "Δ Low({{w}}d)", "unit": "bp", "description": "yield − the LAST floor anchor''s value (right axis, bp): positive = the yield above the floor anchor; crossing below = floor break"},
    {"key": "deltaHigh", "name": "Δ High({{w}}d)", "unit": "bp", "description": "yield − the LAST roof anchor''s value (right axis, bp): negative = the yield below the roof anchor; crossing above = roof break"},
    {"key": "rsi", "name": "RSI({{rsw}})", "unit": "", "description": "Wilder RSI({{rsw}}) of the yield level (right axis 0-100) — the recent-high gauge"},
    {"key": "rsiBar", "name": "RSI({{rsw}}) bar", "unit": "", "description": "the RSI''s shifted trailing-252-row 98th-percentile bar"}
  ]'::jsonb,
  '[
    {"key": "polarity", "text": "Every level is a YIELD level — the mirror image of a price chart: the yield''s roof is the bond price''s floor. High yield = the bond at its year-LOW price = the BUY side (the debt axiom)."},
    {"key": "extrapolation", "text": "The roof/floor lines are two-point swing lines extrapolated to the anchor date — on a trending yield they run far past their anchors and can cross (the trendline roof below its own floor); the median est consensus brackets the yield on ~95% of sessions where a single method may not."},
    {"key": "sessions", "text": "Windows count published interbank sessions; a window shorter than its label at the anchor date is a partial window (the series'' history start) — the caption states its true length."}
  ]'::jsonb,
  0
),
(
  'ui.debt.cds',
  NULL,
  'ChinaMoney CDS indexes (CFETS-SHCH CDS指数) — the interbank credit default swap index family chinamoney.com.cn publishes: one line per standard tenor (3M..5Y) of the picked index, quoted in basis points (价格(BP)). A CDS index tracks the up-front cost of insuring its issuer basket against default, so a RISING quote = the market pricing MORE credit risk in that basket (spread widening), a falling quote = perceived risk compressing. high_grade (CFETS-SHCH-GTHT高等级) prices the strongest issuers and moves with the funding/rates complex; 民企 (private enterprise) is the weakest basket and the stress gauge — its gap vs high_grade is the internal credit stratification; the three CBR thematic indexes (长三角区域 Yangtze River Delta / 科创 sci-tech / 碳中和 carbon-neutral) price policy-themed baskets. The family launched 2025-12-03 — the chart''s history is the index family''s own.',
  '[
    {"key": "3m", "name": "3M", "unit": "bp", "description": "3-month tenor quote (bp) — the funding-horizon credit perception"},
    {"key": "6m", "name": "6M", "unit": "bp", "description": "6-month tenor quote (bp)"},
    {"key": "9m", "name": "9M", "unit": "bp", "description": "9-month tenor quote (bp)"},
    {"key": "1y", "name": "1Y", "unit": "bp", "description": "1-year tenor quote (bp) — the CDS market''s liquid benchmark tenor"},
    {"key": "2y", "name": "2Y", "unit": "bp", "description": "2-year tenor quote (bp)"},
    {"key": "3y", "name": "3Y", "unit": "bp", "description": "3-year tenor quote (bp)"},
    {"key": "4y", "name": "4Y", "unit": "bp", "description": "4-year tenor quote (bp)"},
    {"key": "5y", "name": "5Y", "unit": "bp", "description": "5-year tenor quote (bp) — the long-horizon credit perception"}
  ]'::jsonb,
  '[
    {"key": "subset", "text": "Each index publishes a subset of the tenors (高等级 has no 9M; 民企/长三角 have no 4Y) — only the published tenors render; a missing (index, tenor) is not published, never a gap."},
    {"key": "risk", "text": "Read the lines as a credit-risk thermometer: rising = widening perceived default risk in the basket; the 民企−高等级 gap = the market''s charge for private-enterprise credit vs the strongest issuers."}
  ]'::jsonb,
  0
);
