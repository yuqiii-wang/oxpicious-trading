-- ============================================================================
--  Macro Daily - Split Tables
--  Sources: SGE 上海黄金交易所 daily spot bars (downloads/macro/gold_silver,
--           POST www.sge.com.cn/graph/Dailyhq);
--           外盘 main-continuous daily klines (same downloader, sina
--           GlobalFuturesService.getGlobalFuturesDailyKLine);
--           crypto daily klines (same downloader, Binance public market
--           data mirror data-api.binance.vision /api/v3/klines, the
--           BTCUSDT/ETHUSDT daily bars — USDT as the USD proxy).
--  Split into: macro_identity, macro_basic_stats
--  Reconstruct via: v_macro_daily view (see 99_reconstruct_views.sql)
--
--  Schema mirrors the futures family for symmetry:
--    macro_identity       ~  futures_identity
--    macro_basic_stats    ~  futures_basic_stats
--
--  Instruments (macro_type = the static.label_dim 'macro_type' code;
--  asset_class = the 'asset_class' code):
--    Au99.99 — SGE gold 99.99 spot (人民币金价, CNY/克)      type gold       class precious_metal
--    Ag99.99 — SGE silver 99.99 spot (人民币银价, CNY/kg)    type silver     class precious_metal
--    GC      — COMEX gold main continuous (美元金价, USD/ozt)  type gold       class precious_metal
--    SI      — COMEX silver main continuous (美元银价, USD/ozt) type silver    class precious_metal
--    NG      — NYMEX natural gas (Henry Hub) main continuous (USD/MMBtu) type nat_gas    class energy
--    CL      — NYMEX WTI crude oil main continuous (USD/bbl)   type crude_oil  class energy
--    BTC     — Bitcoin (Binance BTCUSDT daily, USD)            type btc        class crypto
--    ETH     — Ethereum (Binance ETHUSDT daily, USD)           type eth        class crypto
--
--  Code formats:
--    SGE:  <SPECIE><purity> e.g. "Au99.99", "Ag99.99" (dot codes, enumerated
--          in the CHECK first alternation — extend it for new SGE species)
--    International: <UPPERCASE SYMBOL> e.g. "GC", "SI", "NG", "CL", "BTC",
--          generic ^[A-Z][A-Z0-9]{1,11}$ so future macro series (DXY, ...)
--          need no ALTER.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Table: macro_identity
--   Identity core (PK) for all macro sub-tables
--   Mirrors futures_identity (code, date) with the macro instrument
--   classification (macro_type instrument type + asset_class group)
--   + quote unit / source bookkeeping
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Which macro instrument (precious metal, energy or crypto series) quoted on which day, with its instrument type, asset class and quote unit — the shared identity for all macro daily tables.
-- tags: macro, 宏观, gold, 黄金, silver, 白银, precious metal, 贵金属, natural gas, 天然气, crude oil, 原油, wti, energy, 能源, bitcoin, 比特币, ethereum, 以太坊, crypto, 加密货币, identity, 标识, reference, 参考

CREATE TABLE IF NOT EXISTS stats.macro_identity (
    date                      DATE          NOT NULL,
    code                      TEXT          NOT NULL,
    name                      TEXT          NOT NULL,
    macro_type                SMALLINT      NOT NULL,  -- label code (static.label_dim 'macro_type'): 0=gold 1=silver 2=nat_gas 3=crude_oil 4=btc 5=eth
    asset_class               SMALLINT      NOT NULL,  -- label code (static.label_dim 'asset_class'): 0=precious_metal 1=energy 2=crypto
    unit                      TEXT          NOT NULL,
    source                    TEXT          NOT NULL,

    CONSTRAINT pk_macro_identity PRIMARY KEY (code, date),
    CONSTRAINT chk_macro_identity_code_format
        CHECK (code ~ '^(Au99\.99|Ag99\.99)$'
               OR code ~ '^[A-Z][A-Z0-9]{1,11}$')
) PARTITION BY HASH (code);

-- Native hash partitions (8) keyed by code — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p07
SELECT public.create_hash_partitions('stats', 'macro_identity', 8);

COMMENT ON TABLE  stats.macro_identity          IS 'Macro instrument identity: one row per (date, instrument_code) for the macro daily family (precious metals, energy, crypto). Sources: SGE daily spot bars (downloads/macro/gold_silver → www.sge.com.cn/graph/Dailyhq), 外盘 main-continuous daily klines (sina GlobalFuturesService), crypto daily klines (Binance public mirror data-api.binance.vision).';
COMMENT ON COLUMN stats.macro_identity.code         IS 'Macro instrument code: SGE spot species "Au99.99" (gold 99.99), "Ag99.99" (silver 99.99); international uppercase symbols "GC" (COMEX gold main continuous), "SI" (COMEX silver main continuous), "NG" (NYMEX natural gas main continuous), "CL" (NYMEX WTI crude oil main continuous), "BTC" (Bitcoin), "ETH" (Ethereum).';
COMMENT ON COLUMN stats.macro_identity.name         IS 'Instrument display name, e.g. "上海金99.99", "上海银99.99", "COMEX黄金主力连续", "COMEX白银主力连续", "NYMEX天然气主力连续", "NYMEX原油WTI主力连续", "比特币", "以太坊".';
COMMENT ON COLUMN stats.macro_identity.macro_type   IS 'Instrument type as its static.label_dim (''macro_type'' domain) SMALLINT code: 0 = gold (黄金), 1 = silver (白银), 2 = nat_gas (天然气), 3 = crude_oil (原油), 4 = btc (比特币), 5 = eth (以太坊).';
COMMENT ON COLUMN stats.macro_identity.asset_class  IS 'Asset class group as its static.label_dim (''asset_class'' domain) SMALLINT code: 0 = precious_metal (贵金属), 1 = energy (能源), 2 = crypto (加密货币). Parent of macro_type: precious_metal covers gold+silver, energy covers nat_gas+crude_oil, crypto covers btc+eth.';
COMMENT ON COLUMN stats.macro_identity.unit         IS 'Quote unit as published by the source, no conversion: "CNY/克" (SGE gold), "CNY/kg" (SGE silver), "USD/ozt" (COMEX gold/silver), "USD/MMBtu" (NYMEX nat gas), "USD/bbl" (NYMEX WTI), "USD" (Binance BTC/ETH).';
COMMENT ON COLUMN stats.macro_identity.source      IS 'Data source slug: "sge" (www.sge.com.cn), "sina" (stock2.finance.sina.com.cn 外盘期货 klines) or "binance" (data-api.binance.vision public market-data mirror, USDT pair as the USD proxy).';


-- ----------------------------------------------------------------------------
-- Indexes for macro_identity
--   (code, date) PK covers code-first lookups — keep a date-first index.
-- ----------------------------------------------------------------------------

CREATE INDEX IF NOT EXISTS idx_macro_identity_date
    ON stats.macro_identity (date);

CREATE INDEX IF NOT EXISTS idx_macro_identity_macro_type_date
    ON stats.macro_identity (macro_type, date);
