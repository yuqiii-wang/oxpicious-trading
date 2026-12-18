-- ============================================================================
--  Risk CURVES substrate — per-(sec_type, code, date, risk_type,
--  risk_sub_type) a security's risk level + its own-history trailing
--  percentile rank.
--  Table: analysis_signals.risk
--    PK: (code, sec_type, date, risk_type, risk_sub_type)
--
--  The Analysis Signals "Risks" page's substrate (2026-12-08), the
--  Signals Valuation page's structural twin: every risk RULE reads its
--  RISK CURVE off this table — a rule is a (risk_type, risk_sub_type)
--  pair in analysis_signals.risk_rules and its document names the column
--  its curve reads (curve.source: value | pct_rank). ONE RULE = ONE
--  CURVE — a type with several rules draws several curves — and since
--  2026-12-12 (user-directed "under the Roof/Floor Gaps implement
--  another sub type for slope, keep the current range position") the
--  CURVE GRAIN IS THE RULE GRAIN: risk_sub_type is a PK member, each
--  sub type its own curve + own-history rank under its risk type.
--
--  sec_type ∈ the label_dim 'sec_type' domain, and per scope its risk
--  TYPES (the rules registry's _TYPES_BY_SEC_TYPE — the page's
--  surfaced scope IS the computed scope):
--    0 etf / 1 index / 2 stock — the EQUITY scopes, risk_type
--    1 roof_floor_gap (2026-12-12) and — since 2026-12-16 — risk_type
--    2 trend (the scopes analysis.trend_days classifies);
--    3 industry — BOTH types (2026-12-12, user-directed "update for
--    industry as well"): risk_type 0 margin riding its
--    per-member-NORMALIZED STOCK balance curve (2026-12-12,
--    user-directed "in analysis signals Margin risk curves, only show
--    industry normalized", then "for industry, let use stock margin,
--    not etf" — the stock *_norm side alone, the ETF side out) AND
--    risk_type 1 roof_floor_gap (the industry
--    composites the ma-spread roof/floor lines cover);
--    6 exchange — risk_type 0 margin ONLY, the two venues' OFFICIAL
--    market-wide totals off analysis.exchange_margin_summary (codes
--    'SS' / 'SZ') — 2026-12-12, user-directed "for analysis signals
--    risk margin, only industry and exchange are included, remove
--    other scopes" (the scope shared the margin type 2026-12-09,
--    narrowed away the same day, and is back the same day as the
--    margin type's second scope) — plus, since 2026-12-17
--    (user-directed "add mean value of two exchanges' margin curve in
--    every industry 2nd plot"), the MARKET-WIDE MEAN curve
--    (sub_type 1 exchange_mean) at the market-wide code 'MEAN': the
--    arithmetic mean of the two venues' rz_balance totals on the
--    dates BOTH publish, through the same EMA6 walk — a substrate
--    curve, no rule row, never plotted (the industry margin view's
--    SECOND CHART reads the two venues' own curves instead; the
--    mean's consumer is the continuous kernel's market-wide risk
--    dim risk.margin.exchange_mean). No debt scope yet.
--
--  RISK TYPES (static.label_dim domain 'risk_type'):
--    0 margin — the MARGIN (融资) LEVERAGE RISK: the security's margin
--               financing BALANCE (融资余额) — the stock of leveraged
--               longs riding the security (the house reading of
--               ui.margin.trends / the margin-trends-guide prompt:
--               balance = the market's leveraged risk appetite in the
--               cash market). EMA6 of the imported curve per scope
--               (2026-12-12, user-directed "use ema6 margin rather
--               than pure margin, do replacement"):
--                 industry — analysis.margin_industry_stats'
--                         per-member-NORMALIZED STOCK balance (the
--                         stock *_norm side alone — 2026-12-12,
--                         user-directed "for industry, let use stock
--                         margin, not etf": the industry's stock
--                         margin members only, the ETF side out;
--                         member series interpolated upstream by
--                         analysis.margins before the aggregation)
--                         folded through ITS EMA6 OVERLAY (the page's
--                         industry_series_ema.sql construction: span
--                         6, alpha = 2/(6+1), adjust=False recursion
--                         y_t = a*x_t + (1-a)*y_{t-1}, y_0 = x_0, over
--                         the STABLE rows only — stock member-change
--                         and null-curve dates excluded, no row for
--                         them);
--                 exchange — analysis.exchange_margin_summary's
--                         OFFICIAL market-wide rz_balance total (the
--                         venue-published 汇总 that covers securities
--                         absent from the public detail export)
--                         through the same EMA6 OVERLAY walk over its
--                         non-null curve dates only (no
--                         contributing-membership — no member-change
--                         arm); PLUS the market-wide MEAN of the two
--                         venues (sub_type 1 exchange_mean, code
--                         'MEAN' — 2026-12-17, user-directed "add
--                         mean value of two exchanges' margin curve in
--                         every industry 2nd plot"): the arithmetic
--                         mean of the two venues' rz_balance totals on
--                         the dates BOTH publish, through the same
--                         EMA6 walk — a substrate curve, no rule row,
--                         never plotted (the industry margin view's
--                         SECOND CHART reads the two venues' own
--                         curves instead; the mean's consumer is the
--                         continuous kernel's market-wide risk dim).
--               The 融券 (securities lending) side is out — the margins
--               analytics are rongzi-only by spec. Units: YUAN (the
--               chart reads it in 亿).
--    1 roof_floor_gap — the ROOF/FLOOR GAPS FAMILY (2026-12-12,
--               imported from the MA-Spread page's Roof/Floor Gaps
--               read; the etf / index / stock scopes and —
--               user-directed "update for industry as well" — the
--               industry composite scope), EIGHT sub types — ONE RULE
--               PER DAY RANGE in BOTH families, the windows mapping
--               1:1 — off the ONE ma-spread source
--               (analysis.mov_ave_spreads_roof_and_floor_lines, the
--               pipeline computes the rolling window min/max off its
--               closes at each rule's own day range exactly like
--               the Gaps read's SQL):
--                 sub_types 6..9 range_position_60d / 120d / 252d /
--                       504d (2026-12-13, user-directed "for
--                       Roof/Floor Gaps · range position, also split
--                       to 60d, 120d, 252d and 504d to map Roof/Floor
--                       Gaps · slope" — the single-window
--                       range_position = code 1 retired with the
--                       split) — where the close sits inside its
--                       trailing roof/floor CLOSE range of THAT
--                       window, in PERCENT 0..100 — the two gap
--                       lines (close − the window's rolling min/max
--                       valid close, off the floor / off the roof)
--                       folded into one bounded gauge: (close −
--                       window_min) / (window_max − window_min) × 100.
--                       0 = the close sits on the window floor, 100 =
--                       it presses the roof. A flat window (max = min)
--                       has NO row.
--                 sub_types 2..5 slope_60d / 120d / 252d / 504d
--                       (2026-12-12, user-directed "under the
--                       Roof/Floor Gaps implement another sub type
--                       for slope" then "the since extreme should
--                       have multiple days ... diff sub type rules
--                       per day range") — the SIGNED SLOPE
--                       GAUGE, the pace off the ACTIVE extreme in
--                       percent per session: in the UPPER half of the
--                       range (position >= 50) the reading is the
--                       climb off the floor — +(close − window_min) /
--                       window_min × 100 / the sessions since the
--                       window min last held; in the LOWER half it is
--                       the fall off the roof, negated — −(window_max
--                       − close) / window_max × 100 / the sessions
--                       since the window max last held. Positive =
--                       climbing, negative = falling, magnitude =
--                       steepness; 0 = sitting at the extreme. The
--                       own-history rank splits the sides: HIGH decile
--                       = the steepest climbs (the stretched,
--                       reversal-prone extension), LOW decile the
--                       steepest falls (the broken, continuation-prone
--                       one).
--               Sides: a HIGH own-history rank = the roof-pressed
--               (stretched, reversal-prone) reading, a LOW rank the
--               floor-tested (washed-out, breakdown-zone) one for the
--               position; for the slope the rank ends carry the
--               steepest climb / steepest fall populations.
--    2 trend — the TREND-STRUCTURE type (2026-12-16, user-directed
--               "study and implement the trending in continuous kernel
--               for the top 20% percentile, that getting strong
--               monotone as approaching to max"; the equity scopes —
--               the scopes analysis.trend_days classifies), ONE sub
--               type: sub_type 10 leg_monotone — the CURRENT rise/fall
--               leg's Kaufman-efficiency monotonicity so far
--               (analysis.trend_days' run of consecutive same-state
--               directional days): |move from the leg's open| /
--               sum|day moves| in (0, 1], carried from the leg's 3rd
--               day on (a 1-2-day leg is trivially perfect and would
--               flood the top zone). Rows only on leg days. It is the
--               continuous kernel's trending dim's curve
--               (strategy.factors_and_algos._kernel.sources
--               risk.trend.leg_monotone, registered at weight 0 — the
--               measured record, temp_scripts/
--               trend_monotone_dim_study_2026-12-16.py: the curve's
--               top-20% zone marks an era-stable underlying trend
--               continuation, but the fired-event scaler direction
--               flips between eras — the Part 34 noise signature — so
--               the weight is a trainer coordinate, never a default).
--
--  ROW EXISTENCE — a row exists wherever the LEVEL is defined: a STABLE
--  date for the margin type (the curve > 0 — matching analysis.margins'
--  own valid-balance admission where 0 and NULL mark non-margin gaps —
--  AND, on the industry scope, no stock member change behind the
--  average, the Margin Trends ema6 exclusion; member-change and
--  null-curve dates break the curve instead of blending a population
--  jump into the EMA6 and stay row-less so percent changes of the level
--  stay well-defined; the exchange scope's totals carry no membership,
--  so its stable dates are the non-null curve days); the
--  level DEFINED for every roof_floor_gap sub type (a non-flat window
--  — every sub type drops it, per sub type one row).
--  pct_rank is
--  NULL inside the trailing window's warm-up head — the first min_obs
--  observations of a series, where no rank exists yet: a young
--  security's level curve is complete from its first published level.
--  pct_rank is the level's percentile rank INSIDE ITS OWN TRAILING
--  WINDOW, inclusive (pandas rolling-rank semantics), 0..1: trailing
--  756 rows, min 252 observed — the equity PE windows of
--  analysis.analysis_signals.valuation, IMPORTED (the pages'
--  percentile reads stay comparable; the windows are immutable for
--  past rows, so incremental runs only append). EACH SUB TYPE RANKS
--  ITS OWN LEVEL.
--  READERS of pct_rank: the Signals Risks page's % read (the chart's
--  default — where the risk gauge sits against its own history) and the
--  evaluation's two SIDES (analysis_signals.risk_performance: the
--  outer zone_frac of the rank at each side's own end = high / low —
--  the generic positional pair; each rule's reading anchors its own
--  end: the margin balance the leveraged end, the roof/floor gap the
--  roof-pressed end, the slope the steepest-climb end).
--
--  POPULATION: analysis.analysis_signals.risks (Python module; all
--  INSERTs in Python per project rule). Built AFTER analysis.margins
--  and the ma-spread OHLC step in the analysis_daily chain (its margin
--  and roof/floor sources) — nightly over the IMPORTANT codes
--  (user-directed 2026-12-06 scope rule, the Valuation precedent); a
--  code outside the scope is computed ON DEMAND by the page's ad-hoc
--  run button.
--
--  Register in analysis.analysis_identity (name='risks').
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis_signals.risk
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each security's daily risk level — for the margin risk type the industry's or exchange's margin-financing balance (融资余额, the stock of leveraged longs: the per-member-normalized rongzi STOCK balance over the industry's stock margin members — the ETF side out — or the venue's official market-wide rz_balance total, plus the market-wide MEAN of the two venues' totals at the MEAN code, a substrate curve with no rule row that nothing plots — its consumer is the strategy's continuous kernels' market-wide risk dim (the industry margin view's second chart reads the two venues' own curves); both folded through the page's EMA6 overlay, span 6 adjust=False over the stable rows only, member-change and null-curve dates excluded on industry, null-curve only on exchange); for the roof-floor-gap risk type the close's position inside its trailing 252-session roof/floor close range in percent (the MA-Spread Roof/Floor Gaps read's two gap lines folded; 0 = on the floor, 100 = pressing the roof); for the trend risk type the current rise/fall trend leg's monotonicity (Kaufman efficiency 0..1 of the consecutive same-state directional run in analysis.trend_days, from the leg's 3rd day) — with its own-history trailing percentile rank: the risk curves the risk rules and the strategy's continuous kernels read.
-- tags: risk, 风险, margin, 融资, margin balance, 融资余额, stock margin, 股票融资, ema6, 指数移动平均, leverage, 杠杆, leveraged, 杠杆化, deleveraged, 去杠杆, risk appetite, 风险偏好, margin financing, 融资余额, rongzi, 融资余额, industry margin, 行业融资, exchange margin, 交易所融资, market-wide totals, 市场总量, market mean, 市场均值, exchange mean, 两所均值, per-member normalized, 成员归一, roof floor gap, 顶底缺口, range position, 区间位置, roof, 顶, floor, 底, roof-pressed, 顶位, floor-tested, 底位, support resistance, 支撑压力, percentile, 百分位, own-history rank, 历史分位, risk curve, 风险曲线, trend, 趋势, monotone, 单调, kaufman efficiency, 卡夫曼效率, trend leg, 趋势段, trend strength, 趋势强度

CREATE TABLE IF NOT EXISTS analysis_signals.risk (
    sec_type   SMALLINT         NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry 6=exchange
    code       TEXT             NOT NULL,  -- sec code as its margin source carries it (bare index/ETF code, suffixed stock ticker, industry_id, venue 'SS'/'SZ')
    date       DATE             NOT NULL,
    risk_type  SMALLINT         NOT NULL,  -- label code (static.label_dim 'risk_type'): 0=margin
    risk_sub_type SMALLINT      NOT NULL,  -- label code (static.label_dim 'risk_sub_type'): WHICH RULE the curve carries — 0=balance 6..9=range_position_60d..504d 2..5=slope_60d..504d

    -- The rule's risk CURVE reads one of the two levels below.
    -- Raw level: the margin financing balance's EMA6 in YUAN for type
    -- 0 (margin — the Margin Trends ema6 construction); the range
    -- position in PERCENT (0..100) for type 1 sub_type 1; the signed
    -- slope in PERCENT PER SESSION for type 1 sub_type 2.
    -- NOT NULL — a row exists wherever the level is defined.
    value      DOUBLE PRECISION NOT NULL,
    pct_rank   DOUBLE PRECISION,           -- 0..1, own-history trailing window (see banner); NULL inside the warm-up head

    CONSTRAINT pk_risk PRIMARY KEY (code, sec_type, date, risk_type, risk_sub_type),
    CONSTRAINT chk_risk_sec_type
        CHECK (sec_type IN (0, 1, 2, 3, 6))
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis_signals', 'risk', 16);

CREATE INDEX IF NOT EXISTS idx_risk_sec_type_date
    ON analysis_signals.risk (sec_type, date);
CREATE INDEX IF NOT EXISTS idx_risk_date
    ON analysis_signals.risk (date);

COMMENT ON TABLE  analysis_signals.risk      IS 'Per-(sec_type, code, date, risk_type, risk_sub_type) security risk level + own-history trailing percentile rank (0..1; NULL in the warm-up head) — the Analysis Signals Risks page''s curve substrate (2026-12-08), the Valuation page''s structural twin: every risk rule (analysis_signals.risk_rules, key risk_type + risk_sub_type) reads its risk curve off this table, and since 2026-12-12 (user-directed "under the Roof/Floor Gaps implement another sub type for slope, keep the current range position") the CURVE GRAIN IS THE RULE GRAIN — risk_sub_type is a PK member, each sub type its own curve + own rank. Risk type 0 margin = the margin financing balance 融资余额 (the stock of leveraged longs) as its EMA6 (2026-12-12, user-directed "use ema6 margin rather than pure margin, do replacement") — analysis.margin_industry_stats'' per-member-NORMALIZED STOCK balance for industries (the stock *_norm side alone, user-directed "for industry, let use stock margin, not etf") and analysis.exchange_margin_summary''s official market-wide rz_balance total for the two venues (codes SS/SZ; no contributing-membership), each folded through the page''s ema6 overlay construction (span 6, alpha 2/7, adjust=False, stable rows only — stock member-change and null-curve dates excluded and row-less on industry, null-curve only on exchange), in yuan (the industry + exchange scopes; 2026-12-12, user-directed "for analysis signals risk margin, only industry and exchange are included, remove other scopes"). Risk type 1 roof_floor_gap = the Roof/Floor Gaps family (2026-12-12, imported from the MA-Spread page''s Roof/Floor Gaps read; etf / index / stock / industry scopes — industry added 2026-12-12, user-directed "update for industry as well" — its margin curves stay), EIGHT sub types off the ONE ma-spread source analysis.mov_ave_spreads_roof_and_floor_lines, ONE RULE PER DAY RANGE in both families (the windows mapping 1:1, 60d / 120d / 252d / 504d): sub_types 6..9 range_position_60d..range_position_504d (2026-12-13, user-directed "for Roof/Floor Gaps · range position, also split to 60d, 120d, 252d and 504d to map Roof/Floor Gaps · slope" — the single-window range_position = code 1 retired with the split) = the close''s position inside its trailing roof/floor close range of THAT window in percent 0..100 (the two gap lines folded; a flat window has no row); sub_types 2..5 slope_60d..slope_504d (2026-12-12, user-directed "under the Roof/Floor Gaps implement another sub type for slope, keep the current range position" then "the since extreme should have multiple days, e.g., 60d, 120d, 252d, 2y, etc, should build as in diff sub type rules per day range") = the SIGNED SLOPE gauge, the pace off the ACTIVE extreme in percent per session (climbing off the floor in the upper half of the range, falling off the roof in the lower half). A row exists wherever the level is defined. pct_rank: trailing 756 rows, min 252 observed (the valuation equity windows, imported). Built by analysis.analysis_signals.risks; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis_signals.risk.sec_type  IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf, 1 = index, 2 = stock (the equity scopes — risk type 1 roof_floor_gap), 3 = industry (BOTH types — margin on its per-member-NORMALIZED STOCK balance curve + roof_floor_gap), 6 = exchange (risk type 0 margin only — the venue''s official market-wide total).';
COMMENT ON COLUMN analysis_signals.risk.code      IS 'Security code exactly as its source carries it (bare index/ETF code, suffixed stock ticker, industry_id, venue code SS/SZ, and the margin type''s market-wide mean curve code MEAN).';
COMMENT ON COLUMN analysis_signals.risk.date      IS 'Trading date.';
COMMENT ON COLUMN analysis_signals.risk.risk_type IS 'The RISK TYPE as its static.label_dim (''risk_type'' domain) SMALLINT code — WHICH risk measure the curve reads: 0 = margin (the margin financing balance 融资余额, yuan — the industry scope''s per-member-normalized STOCK balance curve and the exchange scope''s official market-wide total), 1 = roof_floor_gap (the Roof/Floor Gaps family — the range-position day ranges 6..9 and the slope day ranges 2..5 — from the ma-spread roof/floor lines; etf / index / stock / industry scopes), 2 = trend (the trend-structure type — the current rise/fall leg''s monotonicity; etf / index / stock scopes). The Signals Risks page''s type pick.';
COMMENT ON COLUMN analysis_signals.risk.risk_sub_type IS 'The RISK SUB TYPE as its static.label_dim (''risk_sub_type'' domain) SMALLINT code — WHICH RULE the curve carries (the curve grain IS the rule grain; 2026-12-12): 0 = balance (the margin type''s EMA6 balance level), 1 = exchange_mean (the margin type''s MARKET-WIDE MEAN curve — the mean of the two venues'' rz_balance totals on the dates both publish, EMA6 + rank, stored at the exchange scope''s MEAN code; a substrate curve, no rule row, never plotted — its consumer is the continuous kernel''s market-wide risk dim (the industry margin view''s SECOND CHART reads the two venues'' own curves); 2026-12-17), 6..9 = range_position_60d / range_position_120d / range_position_252d / range_position_504d (the roof_floor_gap type''s close-in-range position of THAT window, percent 0..100; 2026-12-13 split — the single-window range_position = code 1 retired), 2..5 = slope_60d / slope_120d / slope_252d / slope_504d (the roof_floor_gap type''s signed slope gauge of THAT window, percent per session — the pace off the active extreme: climbing off the floor in the upper half of the range, falling off the roof in the lower half), 10 = leg_monotone (the trend type''s current rise/fall leg Kaufman-efficiency monotonicity, 0..1, from the leg''s 3rd day; 2026-12-16). Both roof/floor day-range families'' codes ascend by window and map 1:1.';
COMMENT ON COLUMN analysis_signals.risk.value     IS 'The raw risk level — the level the rule''s risk curve reads: the margin financing balance in YUAN for type 0; the range position in PERCENT (0 = the 252-session window floor, 100 = the window roof) for type 1 sub_type 1; the signed slope in PERCENT PER SESSION for type 1 sub_type 2. NOT NULL — a row exists wherever the level is defined (a flat roof/floor window has no row).';
COMMENT ON COLUMN analysis_signals.risk.pct_rank  IS 'The LEVEL''s percentile rank inside its own trailing window, inclusive rolling-rank semantics, 0..1; NULL inside the warm-up head (fewer than min_obs observations). Trailing 756 rows, min 252 observed (the valuation equity windows, imported — the pages'' percentile reads stay comparable). EACH sub type ranks its own level (the position''s rank on position rows, the slope''s on slope rows). Read by the page''s % chart read (its default) and by the evaluation''s two sides (analysis_signals.risk_performance: the outer zone_frac of the rank at each side''s own end = high / low (the generic positional pair; each rule''s reading anchors its own end)); a rule whose own curve reads the rank names pct_rank as its curve.source. Trailing windows are immutable for past rows — incremental runs append only.';
