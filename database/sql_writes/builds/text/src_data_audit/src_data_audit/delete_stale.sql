-- SQL write action — monitor.src_data_audit DELETE (stale text-source members).
-- Executed by builds/text/src_data_audit.py (TextSourceDataAudit._delete_stale)
-- after the member upsert: drops the stored members of ONE text dataset
-- that the refresh no longer computed (a pipeline source or store member
-- removed from the registry). RETURNING gives asyncpg a row per deleted
-- member (execute would only return a status tag).
--
-- Params (asyncpg $n, in order):
--   $1 src_type  SMALLINT — the text dataset's src_type code (news / ai_daily)
--   $2 codes     TEXT[]   — the member codes to drop
DELETE FROM monitor.src_data_audit
 WHERE src_type = $1::smallint
   AND code = ANY($2::text[])
 RETURNING code
