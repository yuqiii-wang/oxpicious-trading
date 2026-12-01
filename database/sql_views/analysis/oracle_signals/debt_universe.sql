-- Oracle pipeline (analysis.oracle_signals) — the DEBT run universe
-- (sec_type 4): every ChinaBond curve x standard-tenor series code with
-- published data, as its 'cgb_10y'-shape key (curve =
-- static.debt_classification.code, tenor = its bond_tenor label). The
-- treasury branch reads the wide stats.debt_treasury through its own
-- published-column test (the debt API's tenors.sql convention); the
-- credit branch reads the long stats.debt_credit_curve rows. The tenor
-- VOCABULARY arrives as args from the pipeline config (DEBT_TREASURY_*
-- / DEBT_CREDIT_* — never a code list in this view); a (curve, tenor)
-- with no published rows produces no code.
-- args:
--   treasury_curve: value text — the treasury classification code ('cgb')
--   tenor_tokens: value text[] — the treasury tenor tokens ('1y','5y',…)
--   tenor_codes: value smallint[] — the credit bond_tenor label codes
    SELECT k.code || '_' || tl.label AS code
    FROM static.debt_classification k
    CROSS JOIN static.label_dim tl
    WHERE k.code = {{treasury_curve}}::text
      AND k.credit_curve IS NULL
      AND tl.domain = 'bond_tenor'
      AND tl.label = ANY({{tenor_tokens}}::text[])
      AND EXISTS (
          SELECT 1
          FROM information_schema.columns col
          WHERE col.table_schema = 'stats'
            AND col.table_name = 'debt_treasury'
            AND col.column_name = 'cb_' || tl.label)
    UNION
    SELECT DISTINCT k.code || '_' || tl.label AS code
    FROM stats.debt_credit_curve c
    JOIN static.debt_classification k
      ON k.credit_curve = c.credit_curve
    JOIN static.label_dim tl
      ON tl.domain = 'bond_tenor' AND tl.code = c.tenor
    WHERE c.tenor = ANY({{tenor_codes}}::smallint[])
      AND c.yield_pct IS NOT NULL
    ORDER BY code ASC
