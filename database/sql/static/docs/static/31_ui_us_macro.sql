-- ============================================================================
--  static.docs seed — the Macro page's US-region panels: US Treasury
--  yield curve,
--  term spreads, US equity indices, US Dollar Index, US overnight rates.
-- ============================================================================

DELETE FROM static.docs WHERE doc_id LIKE 'ui.usmacro.%';

INSERT INTO static.docs (doc_id, title, intro, series, notes, ordinal) VALUES
(
  'ui.usmacro.ust',
  NULL,
  'US Treasury daily par yield curve — the US risk-free curve, one line per key tenor (2Y / 5Y / 10Y / 30Y). The 10Y is the global risk-free benchmark; the 2Y is the front end most levered to the Fed policy path. A steepening curve prices reflation/early-cycle expectations; a flattening or inverted curve prices a slowing economy or a hawkish Fed. All values are par yields in %, US banking-day calendar (bond-only days like Columbus Day carry yields with no equity session).',
  '[
    {"key": "us_2y", "name": "2Y", "unit": "%", "description": "2Y UST par yield — the Fed-path front end"},
    {"key": "us_5y", "name": "5Y", "unit": "%", "description": "5Y UST par yield — the belly of the curve"},
    {"key": "us_10y", "name": "10Y", "unit": "%", "description": "10Y UST par yield — the global risk-free benchmark"},
    {"key": "us_30y", "name": "30Y", "unit": "%", "description": "30Y UST par yield — long-duration end"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.usmacro.spread',
  NULL,
  'The US term spreads, long − short: 10Y−2Y and 10Y−3M, in percentage points (x100 = bp) — the two legs named by maturity, quoted in the market by the trader shorthand 2s10s / 3m10s. These are THE recession-watch readings — negative = inversion, when the market prices rate cuts ahead. The 2022–2023 cycle posted the deepest 10Y−2Y inversion since the early 1980s; reinversion (re-steepening) out of a trough has historically marked the cycle turn — the front end falling faster than the long end as cuts get priced.',
  '[
    {"key": "term_spread_2s10s", "name": "10Y−2Y", "unit": "% pts", "description": "10Y − 2Y term spread (market shorthand 2s10s) — the classic recession watch; negative = inversion"},
    {"key": "term_spread_3m10s", "name": "10Y−3M", "unit": "% pts", "description": "10Y − 3M term spread (market shorthand 3m10s) — the Fed-watch curve-slope variant"}
  ]'::jsonb,
  '[
    {"key": "zeroLine", "text": "The zero line is the inversion threshold: below it the curve is inverted."}
  ]'::jsonb,
  0
),
(
  'ui.usmacro.indices',
  NULL,
  'The headline US equity indices, indexed to 100 at the window start so they share one axis: SPX (S&P 500 — large-cap benchmark), IXIC (NASDAQ Composite — tech/growth heavy, NOT the NDX 100), DJI (Dow Jones Industrial Average — 30 large-cap industrials/consumer names). IXIC leading while DJI lags = growth/tech leadership; the reverse = value rotation. Session calendar is US trading days; the series bridge non-simultaneous sessions with connected nulls.',
  '[
    {"key": "SPX", "name": "S&P 500", "unit": "indexed", "description": "S&P 500 close, re-based to 100 at the window start"},
    {"key": "IXIC", "name": "NASDAQ Comp", "unit": "indexed", "description": "NASDAQ Composite close, re-based to 100 at the window start"},
    {"key": "DJI", "name": "Dow Jones", "unit": "indexed", "description": "Dow Jones Industrial Average close, re-based to 100 at the window start"}
  ]'::jsonb,
  NULL, 0
),
(
  'ui.usmacro.usd',
  NULL,
  'The US Dollar Index (DXY / USDX) — the dollar''s value against a fixed basket of six major currencies (EUR 57.6%, JPY 13.6%, GBP 11.9%, CAD 9.1%, SEK 4.2%, CHF 3.6%), THE read on global dollar strength. A rising dollar tightens global financial conditions: it caps USD-priced commodities (gold, oil), strains emerging-market dollar debts, and typically rides a hawkish-Fed-vs-the-world or risk-off flight-to-safety stretch; a falling dollar is the reflation/liquidity tailwind. The daily level is the index itself, reconstructed with ICE''s own formula (50.14348112 × EURUSD^−0.576 × USDJPY^0.136 × GBPUSD^−0.119 × USDCAD^0.091 × USDSEK^0.042 × USDCHF^0.036) applied to the basket pairs'' daily closes from sina forex — computed closes validated against the ICE quote to ±0.02 (the direct quote board became unreachable 2026-12-02). Shown as the raw level (a reconstruction carries no volume).',
  '[
    {"key": "DXY", "name": "USD Index (DXY)", "unit": "level", "description": "US Dollar Index close level — USD vs the 6-currency major basket (ICE-formula reconstruction from the pairs'' closes)"}
  ]'::jsonb,
  '[
    {"key": "fxCalendar", "text": "The dollar trades nearly every US business day, so the DXY line carries bars on bond/equity holidays (Thanksgiving, Good Friday) where the other panels are blank — the identity date axis is the union of the calendars."}
  ]'::jsonb,
  0
),
(
  'ui.usmacro.rates',
  NULL,
  'The US overnight rates — the corridor''s two ends on one % axis: SOFR, the Secured Overnight Financing Rate the NY Fed publishes each business day at ~08:00 ET from the day''s tri-party + DVP repo transactions (the market overnight benchmark — where the money market ACTUALLY cleared), and IORB, the Interest Rate on Reserve Balances the Fed administers (the corridor floor — where the Fed WANTS overnight funding to clear). IORB is a policy STEP, constant between FOMC moves (rendered as a step line; history from 2021-07-29 when IOER/IOERR consolidated into one rate). SOFR carries its published percentiles (p1/p25/p75/p99) and transaction volume (USD billions) in the payload — a widening p1–p99 band on thin volume is the funding-fragility tell. The stress read is the SOFR−IORB gap: persistently ABOVE the administered rate = reserve scarcity / corridor pressure (the 2019 repo-squeeze shape); glued to it = an ample-reserves regime. SOFR history from 2018-04-03; SOFR lands T+1 (the day''s rate publishes the next US morning), so the newest session trails the other panels by a day.',
  '[
    {"key": "sofr", "name": "SOFR", "unit": "%", "description": "Secured Overnight Financing Rate (NY Fed) — the volume-weighted market overnight repo rate"},
    {"key": "iorb", "name": "IORB", "unit": "%", "description": "Interest Rate on Reserve Balances (Fed administered) — the corridor floor, a policy step constant between FOMC moves"}
  ]'::jsonb,
  '[
    {"key": "stepLine", "text": "IORB renders as a step line because it is a policy decision, not a market fixing — it changes only when the FOMC moves it, effective ON the recorded date."},
    {"key": "tPlusOne", "text": "SOFR publishes ~08:00 ET the next business day, so its newest point trails the equity/dollar panels by one session."},
    {"key": "spread", "text": "The SOFR−IORB spread rides the payload (sofr_iorb_spread, computed in builds.us_macro): positive = the market rate sitting at/above the administered floor — the reserve-scarcity read."}
  ]'::jsonb,
  0
),
(
  'ui.usmacro.rates-spread',
  NULL,
  'The SOFR−IORB spread — the overnight corridor''s stress gauge, in percentage points (x100 = bp). SOFR is where the money market ACTUALLY cleared; IORB is where the Fed''s administered floor sits. The spread''s LEVEL prices the corridor regime: glued to zero (or negative) = an ample-reserves world where repo trades through at/below the floor; persistently POSITIVE = reserve scarcity — funding bid over the administered rate, the shape of the September-2019 repo squeeze when SOFR spiked ~5% over IORB in a day (the panel''s 2018-2019 left edge). The dashed zero line IS the floor. The spread is NULL before 2021-07-29 (IORB''s inception — the IOER/IOERR consolidation), so the footer line starts in 2021 while the rate plot above reaches back to SOFR''s 2018-04 start. Frontier days where SOFR has not published yet (T+1) read NULL and bridge with connected nulls.',
  '[
    {"key": "sofr_iorb_spread", "name": "SOFR − IORB", "unit": "% pts", "description": "SOFR minus IORB — positive = the market overnight rate over the Fed''s administered floor (reserve scarcity); negative = repo trading through the floor (ample reserves)"}
  ]'::jsonb,
  '[
    {"key": "zeroLine", "text": "The dashed zero line is the administered floor: above it funding is bid over IORB (corridor pressure), below it repo trades through the floor."},
    {"key": "historyStart", "text": "The spread only exists from 2021-07-29 (IORB''s inception); the rate plot above carries SOFR back to 2018-04."}
  ]'::jsonb,
  0
);
