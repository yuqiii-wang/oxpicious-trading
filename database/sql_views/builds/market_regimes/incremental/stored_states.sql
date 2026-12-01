-- Market regimes — the STORED registry rows of the audit region, per code:
-- the incremental build's drift audit reads the rows it is about to stand
-- behind (every stored row from the code's anchor date on — the anchor is
-- the first row a windowed recompute reproduces bit-exactly, 0001-01-01
-- for codes recomputed from their full history) and compares them with the
-- fresh recompute. A mismatch means the code's SOURCE history was rewritten
-- (ETF adj_close back-adjustments, source corrections, a calibration
-- change recorded in the parameter columns) and the code is rebuilt whole.
-- The parallel arrays walk the (code, sec_type, date) primary key once per
-- code. NUMERIC bars cast to float8 (asyncpg Decimals poison frames).
-- args:
--   sec_type: value smallint — the scoped static.label_dim sec_type code
--   codes: value text[] — the codes to read (sorted)
--   anchors: value date[] — per-code earliest date to read, parallel to codes
    SELECT r.code,
           extract(epoch from r.date)::float8 AS date,
           r.regime,
           r.vol::float8 AS vol,
           r.vol_z::float8 AS vol_z,
           r.amt_z::float8 AS amt_z,
           r.vol_span, r.vol_min_periods,
           r.vol_z_window, r.vol_z_min_periods,
           r.amt_z_window, r.amt_z_min_periods,
           r.vol_bar::float8 AS vol_bar,
           r.amt_bar::float8 AS amt_bar
    FROM unnest({{codes}}::text[], {{anchors}}::date[]) AS a(code, anchor)
    JOIN stats.market_regimes r
      ON r.code = a.code
     AND r.sec_type = {{sec_type}}::smallint
     AND r.date >= a.anchor
    ORDER BY r.code, r.date ASC
