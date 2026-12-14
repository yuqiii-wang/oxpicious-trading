-- Holder rows for ONE security (and optionally one report date):
-- the top-N holder lists with every decoded column the page renders
-- (list_type / holder_type / sub_type via the label_dim index — never
-- CASE). Serves GET /api/sec-holders?code=…&date=…
-- args:
--   code_pred: fragment — "code = ANY($1::text[])"
--   date_pred: fragment — "report_date = $2::date" or latest-date subquery
--   list_type_decode: sqlFrag — labelDecodeSql('holder_list_type', …)
--   holder_type_decode: sqlFrag — labelDecodeSql('sec_owner_type', …)
--   holder_sub_type_decode: sqlFrag — labelDecodeSql('sec_owner_sub_type', …)
SELECT code,
       report_date::text AS report_date,
       list_type         AS list_type,
       {{list_type_decode}} AS list_type_label,
       rank,
       holder_id,
       holder_name,
       holder_nature,
       holder_type       AS holder_type,
       {{holder_type_decode}} AS holder_type_label,
       sub_type          AS sub_type,
       {{holder_sub_type_decode}} AS holder_sub_type_label,
       is_self,
       hold_shares,
       hold_ratio_pct,
       source
  FROM stats.sec_holder_positions
 WHERE {{code_pred}}
   AND {{date_pred}}
 ORDER BY report_date DESC, list_type, rank
