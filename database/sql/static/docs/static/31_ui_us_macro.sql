-- ============================================================================
--  static.docs seed — US Macro page panels: US Treasury yield curve,
--  term spreads, US equity indices.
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
  'The market-standard US term spreads, long − short: 2s10s (10Y − 2Y) and 3m10s (10Y − 3M), in percentage points (x100 = bp). These are THE recession-watch readings — negative = inversion, when the market prices rate cuts ahead. The 2022–2023 cycle posted the deepest 2s10s inversion since the early 1980s; reinversion (re-steepening) out of a trough has historically marked the cycle turn — the front end falling faster than the long end as cuts get priced.',
  '[
    {"key": "term_spread_2s10s", "name": "2s10s", "unit": "% pts", "description": "10Y − 2Y term spread — the classic recession watch; negative = inversion"},
    {"key": "term_spread_3m10s", "name": "3m10s", "unit": "% pts", "description": "10Y − 3M term spread — the Fed-watch curve-slope variant"}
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
);
