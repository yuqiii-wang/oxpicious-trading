-- The DEBT standard universe (_common.code_scope.CodeScope.resolve when
-- sec_type='debt' and kind='all'): ChinaBond curve x standard-tenor series
-- with published data, keyed as '<curve>_<tenor>' (matching
-- analysis.oracle_signals' debt universe so signals and oracle align 1:1).
-- args:
--   treasury_curve: value text — 'cgb'
--   tenor_tokens: value text[] — standard treasury tenor tokens ('1y','5y',...)
--   tenor_codes: value smallint[] — standard credit bond_tenor label codes
    SELECT DISTINCT l.curve || '_' || tl.label AS code
    FROM analysis.debt_roof_floor_lines l
    JOIN static.label_dim tl
      ON tl.domain = 'bond_tenor' AND tl.code = l.tenor
    WHERE l.period = 60
      AND (
          (l.curve = {{treasury_curve}}::text AND tl.label = ANY({{tenor_tokens}}::text[]))
          OR (l.curve <> {{treasury_curve}}::text AND l.tenor = ANY({{tenor_codes}}::smallint[]))
      )
    ORDER BY code ASC
