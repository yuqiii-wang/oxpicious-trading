-- Source-data audit — the audit's own rows for the given text datasets:
-- the (src_type, code) keys already stored, so the refresh can drop the
-- members that left the registry (the text rows are a full snapshot per
-- build — no purge window, the page reads the table live).
-- Executed by builds/text/src_data_audit.py (TextSourceDataAudit).
-- args:
--   src_types: value smallint[] — the text datasets' src_type codes
SELECT src_type, code
  FROM monitor.src_data_audit
 WHERE src_type = ANY({{src_types}}::smallint[])
