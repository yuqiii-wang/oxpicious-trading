-- The custom rules tier's ADMITTED no-action marks — the singleton
-- strategy's high-confidence negative evidence (the Model Config's
-- `no_action` block; strategy/factors_and_algos/_custom/algo.py
-- suppresses the marked side's own fires that day). THE LONG FORM since
-- 2026-12-17 (user-directed "bring all custom signals to strategy
-- singleton to get optimized"): ONE ROW PER (code, date, rule), the
-- rule's two marked sides as 0/1 flags — the per-rule admission flags
-- the trainer's Stage A sweeps (`params.no_action.rules`). A rule's
-- marks count toward the pooled day-side admission only while its flag
-- is on (absent = on); the suppression itself stays family-local, so an
-- all-on vector pools these rows exactly like the pre-flag (code, date,
-- side) DISTINCT view it replaced.
--
-- THE ADMISSION CONTRACT (the whole gate, one place — a mark ships to
-- the singleton only when its rule row on THAT security carries
-- measured harm, all three legs):
--   1. VALID on the security  — custom_rules.rule_params.gate.passed:
--      the DECLINED action's forward blend < 0 over the security's own
--      marked days (6604 no_jump's reading is its premise instead — the
--      next jump within 5 traded rows >= 2x as often as on its other
--      days; 6605..6611 read the measured harm).
--   2. MEASURED enough        — gate.n >= 10 marked days
--      (config.NO_ACTION_MIN_FIRES).
--   3. MATERIAL               — gate.dir_ave_pct <= -0.25% (the signal
--      tier's buy-side GATE_DIR_AVE_MIN mirrored: the same bar that
--      qualifies a signal qualifies the harm; a hairline loss does not
--      ship).
-- The mark rows themselves are custom_signals' NEGATIVE-confidence rows
-- (confidence < 0, sub types 6605..6611 — the ONE-SIDED rules: the five
-- prior-knowledge rules + the two conflict rules). 6604 no_jump is
-- EXCLUDED BY DESIGN: its gate is the premise reading (near-lift >= 2x)
-- and carries no measured-harm side — its marks block BOTH sides of a
-- neutral jump day, exactly the both-sided block the 2026-12-13
-- prior-knowledge study dismantled (its own cost-of-acting record shows
-- buying the down jumps PAID — the one-sided rules exist because the
-- neutral block loses). A direction-neutral both-sided advice never
-- meets a per-side measured-harm bar, so it never ships here.
-- args:
--   sec_type_code: value int — the scope's static.label_dim 'sec_type' code
--   buy_code: value int — the static.label_dim 'action' code of buy
--   sell_code: value int — the static.label_dim 'action' code of sell
--   codes: value text[] — the run's PASSED scope (_common.code_scope.CodeScope), never a stored list
WITH buy_marks AS (
    SELECT s.code, s.date, s.signal_sub_type
    FROM analysis_signals.custom_signals s
    JOIN analysis_signals.custom_rules r
      ON r.code = s.code AND r.sec_type = s.sec_type
     AND r.signal_sub_type = s.signal_sub_type
     AND r.action = s.action
    WHERE s.sec_type = {{sec_type_code}}::smallint
      AND s.action = {{buy_code}}::smallint
      AND s.confidence < 0
      AND s.signal_sub_type BETWEEN 6605 AND 6611
      AND s.code = ANY({{codes}}::text[])
      AND (r.rule_params->'gate'->>'passed') = 'true'
      AND (r.rule_params->'gate'->>'n')::int >= 10
      AND (r.rule_params->'gate'->>'dir_ave_pct')::float8 <= -0.0025
    GROUP BY s.code, s.date, s.signal_sub_type
), sell_marks AS (
    SELECT s.code, s.date, s.signal_sub_type
    FROM analysis_signals.custom_signals s
    JOIN analysis_signals.custom_rules r
      ON r.code = s.code AND r.sec_type = s.sec_type
     AND r.signal_sub_type = s.signal_sub_type
     AND r.action = s.action
    WHERE s.sec_type = {{sec_type_code}}::smallint
      AND s.action = {{sell_code}}::smallint
      AND s.confidence < 0
      AND s.signal_sub_type BETWEEN 6605 AND 6611
      AND s.code = ANY({{codes}}::text[])
      AND (r.rule_params->'gate'->>'passed') = 'true'
      AND (r.rule_params->'gate'->>'n')::int >= 10
      AND (r.rule_params->'gate'->>'dir_ave_pct')::float8 <= -0.0025
    GROUP BY s.code, s.date, s.signal_sub_type
)
SELECT coalesce(b.code, s.code) AS code,
       coalesce(b.date, s.date) AS date,
       coalesce(b.signal_sub_type, s.signal_sub_type) AS signal_sub_type,
       (b.code IS NOT NULL)::int AS na_buy,
       (s.code IS NOT NULL)::int AS na_sell
FROM buy_marks b
FULL OUTER JOIN sell_marks s
  ON b.code = s.code AND b.date = s.date
 AND b.signal_sub_type = s.signal_sub_type
