-- Holder ENTITIES that hold positions — the Entity page's classification
-- nav (L1 holder type → L2 holder sub type → the entities as L3 items).
-- One row per registry entity (stats.sec_holders) that at least one
-- position row references; type / sub_type decode through the label_dim
-- index (never CASE). The entity is industry-primary (no strategy column).
--
-- The counts are of the SECURITIES THE SCOPE NAMES: with
-- {{position_sec_type}} set, only the positions of that security type are
-- counted — the page's All | Stock | ETF filter, so an entity's "N held"
-- and its admission by `min_securities` both speak for the chosen type.
-- Serves GET /api/sec-holders/entity-tree?min_securities=…[&sec_type=etf|stock]
-- args:
--   min_securities: value int — an entity must hold positions in at least
--                   this many securities
--   position_sec_type: value int | null — label_dim 'sec_type' code; null = stocks + ETFs
--   holder_type_decode: sqlFrag — labelDecodeSql('sec_owner_type', …)
--   holder_sub_type_decode: sqlFrag — labelDecodeSql('sec_owner_sub_type', …)
SELECT h.holder_id,
       h.name                                    AS holder_name,
       h.type                            AS holder_type,
       {{holder_type_decode}}            AS holder_type_label,
       h.sub_type,
       {{holder_sub_type_decode}}        AS holder_sub_type_label,
       count(DISTINCT p.code)            AS n_securities,
       count(*)                          AS n_positions,
       min(p.report_date)::text          AS first_report_date,
       max(p.report_date)::text          AS last_report_date
  FROM stats.sec_holders h
  JOIN stats.sec_holder_positions p
    ON p.holder_id = h.holder_id
   AND ({{position_sec_type}}::smallint IS NULL
        OR p.sec_type = {{position_sec_type}}::smallint)
 GROUP BY h.holder_id, h.name, h.type, h.sub_type
HAVING count(DISTINCT p.code) >= {{min_securities}}::int
 ORDER BY h.type, h.sub_type, n_securities DESC, h.holder_id
