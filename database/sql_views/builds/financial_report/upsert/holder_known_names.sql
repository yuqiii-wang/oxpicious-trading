-- The holder names a report's wrapped name lines are matched against
-- while it is extracted (HolderExtractor's known-name evidence,
-- builds/financial_report/extractors.py): every holder that at least
-- min_reports distinct reports print — a later report's line-per-row
-- shareholder table wraps exactly these names (``中国建设银行`` opening
-- ``中国建设银行股份有限公司``). A holder seen in ONE report is not
-- vouched for: a garbled parse (a cut or fused wrapped name) lives in one
-- report until the next build replaces it. Used by builds.financial_report
-- (HolderUpsert.load_known_names) before the --force purge and the parse
-- step, so the state the previous build left is what vouches.
-- args:
--   min_reports: value int — the distinct (code, report_date) reports a
--                holder must appear in to vouch
SELECT h.holder_id
  FROM stats.sec_holders h
  JOIN (
    SELECT p.holder_id
      FROM stats.sec_holder_positions p
     GROUP BY p.holder_id
    HAVING count(DISTINCT (p.code, p.report_date)) >= {{min_reports}}::int
  ) t
    ON t.holder_id = h.holder_id
