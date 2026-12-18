-- Small-cap rotation — the large-cap crowd gauge: the benchmark pool's
-- online crowdedness curve (the ma5 smoothing layer) from the rolling
-- crowdedness table. Dates as epoch seconds.
-- args:
--   code: value text — config.BENCHMARK_CODE
    SELECT EXTRACT(EPOCH FROM m.date)::float8 AS date_epoch,
           m.crowdedness_score_ma5::float8 AS score_ma5
    FROM analysis.market_crowdedness m
    WHERE m.sec_type = 1
      AND m.code = {{code}}
      AND m.crowdedness_score_ma5 IS NOT NULL
    ORDER BY m.date
