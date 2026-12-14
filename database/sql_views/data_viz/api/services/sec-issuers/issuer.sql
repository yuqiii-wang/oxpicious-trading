-- One security's ISSUER (stats.sec_issuers joined via
-- sec_classification.issuer_id — the who-ISSUES side: ETF fund manager /
-- stock listed company; indices carry none). DISTINCT: a stock carries one
-- classification row per qualifying index, all sharing the same issuer.
-- Serves GET /api/sec-issuers (the stock/ETF panels' Issuer expansion).
-- args:
--   code_pred: fragment — "sc.code = ANY($1::text[])"
--   type_decode: fragment — labelDecodeSql("sec_owner_type", "i.type")
SELECT DISTINCT i.issuer_id,
       i.name,
       i.type,
       {{type_decode}} AS type_label,
       i.aliases,
       i.full_names
  FROM stats.sec_classification sc
  JOIN stats.sec_issuers i ON i.issuer_id = sc.issuer_id
 WHERE {{code_pred}}
