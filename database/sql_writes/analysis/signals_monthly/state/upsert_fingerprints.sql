-- SQL write action — analysis.signal_rule_state upsert (the monthly
-- gate's post-run capture). After a SUCCESSFUL child run the gate
-- stores each tracked family's current rules fingerprint — the "as of
-- the last monthly pass" image the next pass diffs the current
-- definition against. A failed child leaves the previous fingerprint
-- standing (the gate writes nothing; the next pass re-decides).
-- Executed by analysis/signals_monthly/state.py
-- (RuleStateStore.save, executemany over the tracked families).
--
-- Params (asyncpg $n, in order):
--   $1 signal_type        SMALLINT — static.label_dim 'signal_type' code
--   $2 rules_fingerprint  TEXT     — sha256 hex of the family's canonical
--                                    rule definition JSON
INSERT INTO analysis.signal_rule_state
    (signal_type, rules_fingerprint, updated_at)
VALUES ($1, $2, now())
ON CONFLICT (signal_type) DO UPDATE
   SET rules_fingerprint = EXCLUDED.rules_fingerprint,
       updated_at = now()
