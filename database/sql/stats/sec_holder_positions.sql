-- ============================================================================
--  Sec Holder Positions — the top-N holder list rows per security per
--  periodic report.
--
--  One row per (code, report_date, list_type, rank): a stock's 前十名股东
--  (shareholder_full) and 前十名无限售条件股东 (shareholder_float) lists,
--  an ETF's 前十名基金份额持有人 (fund_holder) list — parsed by
--  builds.financial_report from the downloaded SZSE/SSE periodic-report
--  PDFs (PDF → Markdown → table-first holder-table extraction by
--  builds/financial_report/extractors.py; the LLM rescue pass covers a
--  report only when the table pass found no holder list in it).
--
--  source tags the owning download service: szse_stock_reports /
--  sse_stock_reports / szse_etf_reports (downloads.etf.szse.archive
--  reports mode) / sse_etf_reports.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Table: sec_holder_positions
--   code format follows sec_classification / sec_importance_ranks: ETF
--   bare 6-digit (510300), stock WITH exchange suffix (000001.SZ).
--   hold_shares unit follows sec_type: 股 (shares) for stocks, 份 (fund
--   units) for ETFs.
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each security's top-N holders per periodic report — shareholder and fund-holder positions with holding sizes and ratios.
-- tags: top10, 前十大股东, holders, 股东, 持有人, position, 持仓, 中央汇金, shareholding, 持股比例, state-owned, 国资, 国有保险

CREATE TABLE IF NOT EXISTS stats.sec_holder_positions (
    code                      TEXT          NOT NULL,
    sec_type                  SMALLINT      NOT NULL,
    report_date               DATE          NOT NULL,
    list_type                 SMALLINT      NOT NULL,
    rank                      SMALLINT      NOT NULL,
    holder_id                 TEXT,
    holder_name               TEXT          NOT NULL,
    holder_nature             TEXT,
    holder_type               SMALLINT,
    sub_type                  SMALLINT,
    is_self                   BOOLEAN       NOT NULL DEFAULT FALSE,
    hold_shares               NUMERIC(24,4),
    hold_ratio_pct            NUMERIC(12,6),
    source                    TEXT          NOT NULL,

    CONSTRAINT pk_sec_holder_positions
        PRIMARY KEY (code, report_date, list_type, rank)
) PARTITION BY HASH (code);

-- Native hash partitions (8) keyed by code — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p07
SELECT public.create_hash_partitions('stats', 'sec_holder_positions', 8);

COMMENT ON TABLE  stats.sec_holder_positions                IS 'Top-N holder list rows per security per periodic report — a stock''s 前十名股东 / 前十名无限售条件股东, an ETF''s 前十名基金份额持有人. Parsed by builds.financial_report from the downloaded SZSE/SSE report PDFs. Native HASH partitioned by code.';
COMMENT ON COLUMN stats.sec_holder_positions.code           IS 'Security code, same format as sec_classification.code (ETF bare 6-digit e.g. 510300; stock WITH exchange suffix e.g. 000001.SZ).';
COMMENT ON COLUMN stats.sec_holder_positions.sec_type       IS 'Security type code, label_dim domain ''sec_type'': 0 = etf, 2 = stock (indices are not holder-reported). Decoded via static.label_dim.';
COMMENT ON COLUMN stats.sec_holder_positions.report_date    IS 'Period end the report covers (e.g. 2026-09-30 for a 2026Q3 report). The SSE structured payloads name their XBRL REPORT_DATE = the ANNOUNCEMENT date of the stock''s latest report; parse_sse_payload maps it to the period end the report covers (the nearest Q1/H1/Q3/FY end at or before the announcement) before writing.';
COMMENT ON COLUMN stats.sec_holder_positions.list_type      IS 'Which top-N holder list the row comes from, label_dim domain ''holder_list_type'': 0 = shareholder_full (前十名股东), 1 = shareholder_float (前十名无限售条件股东), 2 = fund_holder (前十名基金份额持有人). Decoded via static.label_dim.';
COMMENT ON COLUMN stats.sec_holder_positions.rank           IS 'Holder rank within the list (1 = largest holding; the position the holder is printed at). The report lists are top-ten lists, and a list may hold more: an ETF fund_holder list (list_type = 2) may carry ranks past 10 for the rows the report prints after the ten (rank 11 is usually the feeder-fund row, 序号 printed as a dash: the ETF''s own 联接基金, a holder of its own; further ranks are a tie group of equal holdings); a stock list may carry ranks 11-12 = the holders an issuer prints past the ten (a tie group at the tenth place), kept only while each reads as the list''s next line (a holding no larger than the row before it, a holder''s name — never a note row).';
COMMENT ON COLUMN stats.sec_holder_positions.holder_id      IS 'Matched holder entity in stats.sec_holders (logical non-FK ref, name-as-id); NULL until the parser resolved the printed name.';
COMMENT ON COLUMN stats.sec_holder_positions.holder_name    IS 'Holder name from the report table after the id normalization (builds/financial_report/holder_registry.normalize_holder_name: bracket / percent / dash folds, printed table debris — rank prefix, footnote marker, trailing scrap — stripped). holder_id is this name matched against the registry.';
COMMENT ON COLUMN stats.sec_holder_positions.holder_nature  IS 'The report''s own 股东性质 verbatim where printed (e.g. 国有法人 / 境内自然人 / 基金、理财产品等 / 境外法人) — an INPUT of the holder-type rule (database/sec_statics/holder_type_rules.json: the person natures are decisive, 国有法人 is the state-owned flag feeding sub_type). NULL for sources without the column (fund holder lists, the SSE structured API).';
COMMENT ON COLUMN stats.sec_holder_positions.holder_type    IS 'Holder entity type, label_dim domain ''sec_owner_type'' (7 = fund, 8 = state, 9 = individual cover the holder-domain classes; see stats.sec_holders.type). Mirror of stats.sec_holders.type — the verdict of database/sec_statics/holder_type_rules.json over the holder name + its observed natures (builds.financial_report; --reclassify re-derives and mirrors); NULL unknown.';
COMMENT ON COLUMN stats.sec_holder_positions.sub_type       IS 'Holder sub type mirrored from the registry (stats.sec_holders.sub_type), label_dim domain ''sec_owner_sub_type'' — the STATE-OWNED refinement selected by holder_type: state_fund=0, state_insurance=1, state_bank=2, state_broker=3, state_fund_manager=4, state_asset_manager=5, state_company=6. state_<business> = a state-owned entity at that business class (国有法人 nature or a central-state institution name); NULL = not state-owned / unclassified. Set by the same rule as holder_type; NULL unknown.';
COMMENT ON COLUMN stats.sec_holder_positions.is_self        IS 'TRUE when the holder is the security itself or its buyback account (公司本身 / 回购专用证券账户).';
COMMENT ON COLUMN stats.sec_holder_positions.hold_shares    IS 'Holding size: 股 (shares) for stocks (持股数量), 份 (fund units) for ETFs (持有份额). NULL when the report omits it.';
COMMENT ON COLUMN stats.sec_holder_positions.hold_ratio_pct IS 'Holding ratio percent (持股比例 / 占总份额比例). NULL when the report omits it.';
COMMENT ON COLUMN stats.sec_holder_positions.source         IS 'Owning download service: szse_stock_reports | sse_stock_reports | szse_etf_reports | sse_etf_reports.';

CREATE INDEX IF NOT EXISTS idx_sec_holder_positions_code_date
    ON stats.sec_holder_positions (sec_type, code, report_date);

CREATE INDEX IF NOT EXISTS idx_sec_holder_positions_holder
    ON stats.sec_holder_positions (holder_id)
    WHERE holder_id IS NOT NULL;
