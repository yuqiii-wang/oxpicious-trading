-- SQL write action — static.secret_config DEFAULT demotion (UI: Config →
-- Secrets tab, a save with is_default = true). Executed by
-- data_viz/api/services/secret-config.service.ts through the pg primary
-- pool BEFORE the insert/update that promotes the new default — ONE
-- default per secret_type is enforced by the partial unique index
-- uq_secret_config_default, so the previous holder must step aside
-- first (is_default only ever names THE credential of a family).
--
-- Params (node-postgres $n, in order):
--   $1 secret_type     SMALLINT label code — the family whose default is
--                      being replaced
--   $2 exclude_id      INTEGER | NULL — the row being promoted (the
--                      UPDATE that follows re-sets its flag; excluding it
--                      here keeps the flag on the promoted row through
--                      the demote-then-promote pair)
--
-- Returns nothing — the caller proceeds to the promote write regardless
-- (zero rows demoted = this row is already the only default).
UPDATE static.secret_config
   SET is_default = FALSE,
       updated_at = now()
 WHERE is_default
   AND secret_type = $1::smallint
   AND secret_id <> COALESCE($2::int, -1);
