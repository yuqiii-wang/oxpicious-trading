-- Source-data audit — the AI daily Q&A store: coverage of llm.llm_qa for
-- the AI daily flow's category, by Shanghai qa day (qa_date is the ask's
-- data date at Asia/Shanghai midnight — a plain UTC date read would shift
-- it to the prior day). One row.
-- Executed by builds/text/src_data_audit.py (TextSourceDataAudit).
-- args:
--   category: value text — the AI daily flow's llm_qa category (market_daily)
SELECT COUNT(*)                                                   AS n_rows,
       COUNT(DISTINCT (qa_date AT TIME ZONE 'Asia/Shanghai')::date) AS n_days,
       MIN((qa_date AT TIME ZONE 'Asia/Shanghai')::date)           AS first_date,
       MAX((qa_date AT TIME ZONE 'Asia/Shanghai')::date)           AS last_date
  FROM llm.llm_qa
 WHERE category = {{category}}::text
