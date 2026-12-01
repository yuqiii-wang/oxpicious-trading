-- Oracle — the DEBT sec_type's codes list for the Signals Oracle page
-- (sec_type 4), CURVE-level (the nav's debt pick is the curve; the
-- tenor is the panel's chip row): the ChinaBond curves that HAVE
-- decisions in analysis.oracle_signals, each with its
-- static.debt_classification name and the tenor tokens its
-- decision codes carry, in TERM-STRUCTURE order (the bond_tenor label
-- code order IS ascending maturity — the agg sorts by the code, not
-- the token text). The 'cgb_10y'-shape series keys split on the LAST
-- underscore (curve keys carry underscores themselves:
-- 'mtn_aa_plus_5y'); the tenor tokens decode through the label index —
-- no CASE.
-- Serves GET /api/analysis/oracle/codes
-- args:
--   sec_type: value smallint — LABEL_CODE.sec_type["debt"]
    SELECT k.code AS code,
           k.name AS name,
           array_agg(t.label ORDER BY t.code) AS tenors
    FROM (
        SELECT DISTINCT regexp_replace(v.code, '_[^_]*$', '') AS curve,
               regexp_replace(v.code, '^.*_', '')       AS token
        FROM analysis.oracle_signals v
        WHERE v.sec_type = {{sec_type}}
    ) d
    JOIN static.debt_classification k ON k.code = d.curve
    JOIN static.label_dim t
      ON t.domain = 'bond_tenor' AND t.label = d.token
    GROUP BY k.code, k.name
    ORDER BY k.code ASC
