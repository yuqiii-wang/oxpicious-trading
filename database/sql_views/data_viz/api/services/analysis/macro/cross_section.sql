-- Macro analytics — the CN market's EXPOSURE to the US night (外盘暴露面):
-- the latest row of EVERY index in the overnight pass-through table — its
-- expanding corr of the overnight S&P 500 move with the open gap and with
-- the close-to-close return, the gap slope — with the index's name, its
-- sector and its broad-market tag. No scope argument: the table's whole
-- universe (the pipeline's default) is served and the UI marks the
-- picked index; an index whose expanding corr is not defined yet (a
-- history shorter than the expanding window) is left out. The latest row
-- is read code by code off the primary key (a loose index scan — the
-- whole table is never sorted). The 2026-12-05 impact study's reading:
-- the open is exposed almost everywhere, the close far less; bonds sit at
-- zero and the inverse indices mirror the move.
-- Serves GET /api/analysis/macro/cross-section
-- args: none
    WITH codes AS (
        SELECT DISTINCT p.code
        FROM analysis.macro_overnight_passthrough p
    ), latest AS (
        SELECT p.code, p.date, p.corr_gap_1260, p.beta_gap_1260, p.corr_close_1260, p.corr_intraday_1260
        FROM codes c
        CROSS JOIN LATERAL (
            SELECT q.code, q.date, q.corr_gap_1260, q.beta_gap_1260, q.corr_close_1260, q.corr_intraday_1260
            FROM analysis.macro_overnight_passthrough q
            WHERE q.code = c.code AND q.corr_gap_1260 IS NOT NULL
            ORDER BY q.date DESC
            LIMIT 1
        ) p
    )
    SELECT l.code,
           l.date,
           l.corr_gap_1260,
           l.beta_gap_1260,
           l.corr_close_1260,
           l.corr_intraday_1260,
           c.name,
           c.sector_label,
           EXISTS (SELECT 1 FROM stats.sec_index_tags t
                    WHERE t.code = l.code AND t.is_broad_market) AS is_broad_market
    FROM latest l
    LEFT JOIN LATERAL (
        SELECT s.name, s.sector_label
        FROM stats.sec_classification s
        WHERE s.type = 'index' AND s.code = l.code
        ORDER BY s.is_dummy, s.is_active DESC
        LIMIT 1
    ) c ON TRUE
    ORDER BY l.code
