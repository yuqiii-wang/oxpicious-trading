/**
 * Margin Trends analysis service — INDUSTRY-LEVEL.
 *
 * Two endpoints feed the single-industry margin trends page:
 *   • themes / strategy-themes — L1 sector → L2 industry tree from
 *     analysis.margin_industry_stats (industries WITH margin data only)
 *   • underlyings — ALL broad-market index codes
 *     (stats.sec_index_tags.is_broad_market) for the exchange
 *     attribution's mapped-underlying dropdown.
 *   • industry-series — per-(security, date) margin series for ONE
 *     industry + attribution. 'index' reads the margin_index_series
 *     TABLE (weighted-avg constituent-stock margin, built by Python
 *     vectorization); 'etf' reads stats.etf_liquidity_margin for the
 *     industry's ETFs; 'industry' reads analysis.margin_industry_stats —
 *     the industry's OWN margin curve as ONE series (code = industry_id;
 *     the static.label_dim sec_type=3 contract): raw (default) =
 *     SUM(stock+etf), ?normalize=true = SUM of the per-side member
 *     AVERAGES (*_norm cols, non-null non-zero members) — with the
 *     composite close from stats.industry_basic_stats
 *     (mean_close, pool_size='all') for the amplification view;
 *     'exchange' reads analysis.exchange_margin_summary with the close /
 *     turnover / regime of the ?underlying= broad-market index
 *     (default 沪深300 000300).
 *   • trends — sustained UP/DOWN trend episodes from
 *     analysis.margin_changes (shade overlay on the series plot).
 *     SECTIONED detection: episodes never span a null-balance gap
 *     (line break) or a contributing-membership change on aggregate
 *     curves (the member-change dots) — a population jump is never
 *     attributed as a margin rise/drop.
 *
 * Sources:
 *   analysis.margin_industry_stats        — industry tree + 'industry' series
 *   analysis.margin_index_series (TABLE)  — 'index' series
 *   stats.etf_liquidity_margin            — 'etf' series
 *   stats.industry_basic_stats            — 'industry' composite close/turnover
 *   analysis.margin_changes               — trend episodes
 *
 * RONGZI (融资 / cash-borrow) only — RONQIN (融券 / sec borrow) EXCLUDED.
 */
import { formatDate, toNum } from "../../lib/db.js";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import { LABEL_CODE, labelDecodeSql } from "../infra/label-codes.js";
import type {
  MarginCategory,
  MarginIndustrySeriesResponse,
  MarginTrendsShadeResponse,
  MarginSeriesRow,
  MarginSecurity,
  MarginUnderlyingEntry,
  MarginAttributionType,
  MarginGapCurves,
  MarketRegime,
  SectorNode,
  IndustryNode,
  StrategyNode,
} from "../../../shared/types.js";

// ----------------------------------------------------------------------------
//  DB row types
// ----------------------------------------------------------------------------
interface DbMetaRow extends QueryResultRow {
  industry_id: string;
  industry_label: string;
  sector_id: string;
  sector_label: string;
  industry_slug: string;
  is_industry_not_strategy: boolean;
}

interface DbIndexSeriesRow extends QueryResultRow {
  index_code: string;
  date: Date | string;
  index_margin_balance: string | number | null;
  index_margin_buy: string | number | null;
  close: string | number | null;
  trading_amount: string | number | null;
  regime: string | null;
}

interface DbEtfSeriesRow extends QueryResultRow {
  code: string;
  date: Date | string;
  rz_balance: string | number | null;
  rz_buy: string | number | null;
  close: string | number | null;
  trading_amount: string | number | null;
  regime: string | null;
}

interface DbSecurityRow extends QueryResultRow {
  industry_id: string;
  code: string;
  name: string;
}

/** Narrow a decoded regime label to the closed MarketRegime vocabulary
 *  (labelDecodeSql returns TEXT; anything else becomes null). */
const REGIME_LABEL_SET = new Set(["calm", "hot", "panic", "quiet"]);
function toRegime(v: string | null): MarketRegime | null {
  return v != null && REGIME_LABEL_SET.has(v) ? (v as MarketRegime) : null;
}

/** Narrow a raw ?attribution= query value to the closed vocabulary —
 *  anything unrecognized falls back to 'index' (the page default). */
function narrowAttribution(raw: string | undefined): MarginAttributionType {
  if (raw === "etf") return "etf";
  if (raw === "industry") return "industry";
  if (raw === "exchange") return "exchange";
  return "index";
}

/** Narrow a raw ?category= query value (the 'industry' attribution's
 *  margin category, 2026-12-12) — anything unrecognized falls back to
 *  'all' (the combined SUM(stock+etf) curve). */
function narrowCategory(raw: string | undefined): MarginCategory {
  if (raw === "etf") return "etf";
  if (raw === "stock") return "stock";
  return "all";
}

// ----------------------------------------------------------------------------
//  META — one row per industry that has rows in
//  analysis.margin_industry_stats, JOINed with stats.sec_classification
//  (type='index') to recover sector_id / sector_label / industry_slug /
//  is_industry_not_strategy. The SELECT lives in the sql view
//  data_viz/api/services/analysis/margin-trends/meta.
// ----------------------------------------------------------------------------

// ----------------------------------------------------------------------------
//  ITEMS — securities per industry, parametrized by attribution.
//    attribution='index' → distinct index_code from margin_index_series
//      TABLE (sql view margin-trends/index_items)
//    attribution='etf'   → ETF codes from sec_classification (sql view
//      margin-trends/etf_items)
//  Returns (industry_id, code, name) for populating the L3 items[] in each
//  IndustryNode, so SecClassificationNav shows non-zero counts + clickable
//  security chips when an industry is selected.
//
//  In the index variant the DISTINCT runs BEFORE the sec_classification
//  LATERAL name lookup: deduping first gives ~200 lateral probes instead
//  of one per raw series row (~325k), which made the themes endpoint take
//  370-670ms (2026-09-29).
// ----------------------------------------------------------------------------

/** Build an L1 → L2 → L3 tree for one side (industry sectors or strategy
 *  themes) of the margin universe, attaching real index/ETF items (or the
 *  industry entity itself for attribution='industry' so code search resolves
 *  industry ids/labels). */
async function buildMarginClassificationTree(
  rawAttribution: string | undefined,
  isIndustryColumn: boolean,
): Promise<SectorNode[]> {
  const attribution = narrowAttribution(rawAttribution);

  const [rows, itemRows] = await Promise.all([
    querySqlView<DbMetaRow>(
      "data_viz/api/services/analysis/margin-trends/meta",
    ),
    attribution === "industry" || attribution === "exchange"
      ? Promise.resolve<DbSecurityRow[]>([])
      : querySqlView<DbSecurityRow>(
          attribution === "etf"
            ? "data_viz/api/services/analysis/margin-trends/etf_items"
            : "data_viz/api/services/analysis/margin-trends/index_items",
        ),
  ]);

  const itemsByIndustry = new Map<string, Array<{ code: string; name: string }>>();
  for (const r of itemRows) {
    if (!itemsByIndustry.has(r.industry_id)) {
      itemsByIndustry.set(r.industry_id, []);
    }
    itemsByIndustry.get(r.industry_id)!.push({ code: r.code, name: r.name });
  }

  const sectorMap = new Map<string, {
    sector_label: string;
    industries: Map<string, IndustryNode>;
  }>();

  for (const r of rows) {
    if (r.is_industry_not_strategy !== isIndustryColumn) continue;
    if (!sectorMap.has(r.sector_id)) {
      sectorMap.set(r.sector_id, {
        sector_label: r.sector_label,
        industries: new Map(),
      });
    }
    const sector = sectorMap.get(r.sector_id)!;
    if (!sector.industries.has(r.industry_id)) {
      const items = attribution === "industry"
        ? [{ code: r.industry_id, name: r.industry_label }]
        : (itemsByIndustry.get(r.industry_id) ?? []);
      sector.industries.set(r.industry_id, {
        industry_id: r.industry_id,
        industry_label: r.industry_label,
        industry_slug: r.industry_slug,
        count: items.length,
        items,
      });
    }
  }

  const sectors: SectorNode[] = [];
  for (const [sector_id, sector] of sectorMap) {
    const industries = Array.from(sector.industries.values()).sort((a, b) => {
      if (a.industry_id === "OTHER") return 1;
      if (b.industry_id === "OTHER") return -1;
      return a.industry_label.localeCompare(b.industry_label);
    });
    sectors.push({
      sector_id,
      sector_label: sector.sector_label,
      count: industries.length,
      industries,
    });
  }
  sectors.sort((a, b) => {
    if (a.sector_id === "OTHER") return 1;
    if (b.sector_id === "OTHER") return -1;
    return a.sector_label.localeCompare(b.sector_label);
  });
  return sectors;
}

// ----------------------------------------------------------------------------
//  listMarginTrendThemes — LEFT column: L1 sector → L2 industry tree
//  (is_industry_not_strategy=TRUE), restricted to industries in
//  analysis.margin_industry_stats, with attribution-specific L3 items.
// ----------------------------------------------------------------------------
export async function listMarginTrendThemes(
  rawAttribution?: string,
): Promise<SectorNode[]> {
  return buildMarginClassificationTree(rawAttribution, true);
}

// ----------------------------------------------------------------------------
//  listMarginTrendStrategyThemes — RIGHT column: parallel L1 strategy → L2
//  theme tree (is_industry_not_strategy=FALSE) with real attribution items.
// ----------------------------------------------------------------------------
export async function listMarginTrendStrategyThemes(
  rawAttribution?: string,
): Promise<StrategyNode[]> {
  return buildMarginClassificationTree(rawAttribution, false);
}

// ----------------------------------------------------------------------------
//  getMarginIndustrySeries — per-(security, date) margin series for ONE
//  industry + ONE attribution. Returns the securities list (codes + labels)
//  and the full daily series, so the series plot can render one line per
//  security.
//
//  attribution='index' → analysis.margin_index_series TABLE (weighted-avg
//    constituent-stock margin per index_code). Securities = distinct
//    index_code values with their sec_classification.name label.
//  attribution='etf'   → stats.etf_liquidity_margin for the industry's
//    ETFs (via sec_classification parent_index_is_primary). Securities =
//    the industry's ETF codes with their name labels.
// ----------------------------------------------------------------------------
//  The close join is a LEFT JOIN LATERAL per-row PK probe on
//  index_basic_stats/etf_basic_stats: a plain JOIN made the planner
//  hash-join and seq-scan the whole basic-stats table (~830k index /
//  all etf rows) per request — the ETF branch took 2.6-3.1s (2026-09-29).
//
//  The SELECTs live in sql views:
//    index → data_viz/api/services/analysis/margin-trends/index_series
//    etf   → data_viz/api/services/analysis/margin-trends/etf_series
// ----------------------------------------------------------------------------

// ----------------------------------------------------------------------------
//  'index' securities — the industry's member index codes (sql view
//  margin-trends/index_securities); 'etf' securities — the industry's ETF
//  codes (sql view margin-trends/etf_securities).
// ----------------------------------------------------------------------------

// ----------------------------------------------------------------------------
//  'industry' attribution — the industry's OWN margin curve. ONE series
//  per industry (code = industry_id, the sec_type=3 label contract).
//  Two flavors via the ?normalize= param:
//    raw (default)  — balance/buy are the SUM(stock+etf) aggregates
//      already materialized in margin_industry_stats (0/NULL per side =
//      no contribution on that date — COALESCE-sums to the contributing
//      side; an all-NULL day NULLIFs to NULL so the line BREAKS instead
//      of dipping to 0);
//    normalized — the SUM of the per-side member AVERAGES
//      (stock_margin_*_norm + etf_margin_*_norm; each AVG runs over that
//      side's members with a NON-NULL NON-ZERO rz_* on the date). The
//      per-member-normalized curve — comparable across industries with
//      different member counts. Note the two sides' averages are summed
//      (stock side + ETF side), NOT averaged together. n_members rides
//      along (members behind the average; computed in the mapping below)
//      — the tooltip shows it in normalized mode.
//  close/trading_amount always come from the industry composite in
//  stats.industry_basic_stats (pool_size = 3 'all' slice); the
//  amplification analytics (daily returns, buy-share terciles) always
//  derive client-side from the RAW response — the Raw | Normalized toggle
//  switches the margin LINES only.
//  regime joins stats.market_regimes sec_type=3 (the industry composite's
//  own regime labels, built by builds.market_regimes --sec-type industry)
//  so the companion chart's regime×tercile split renders here too.
//
//  ONE sql view serves BOTH variants —
//    data_viz/api/services/analysis/margin-trends/industry_series
//  is DIRECT RETRIEVAL ONLY (the stored margin_industry_stats columns);
//  the derived values (margin_balance / margin_buy side-sums with the
//  line-break NULLIF, the member-count n_members) are computed here in
//  the row mapping below, from the raw pair the view returns.
// ----------------------------------------------------------------------------
interface DbIndustrySeriesRow extends QueryResultRow {
  industry_id: string;
  date: Date | string;
  /** Raw SUM(stock+etf) per-side aggregates + the *_norm member-AVERAGE
   *  aggregates (yuan / yuan per member) — the combined view
   *  (industry_series) returns ALL of them; the STOCK category's view
   *  (industry_stock_series) only the stock-side pair, so the etf_*
   *  fields are optional (undefined there — the per-category mapping
   *  never reads them). The ?normalize= flag picks which pair the curve
   *  plots (sumSides for 'all', the single side for 'etf' / 'stock'). */
  stock_margin_balance: string | number | null;
  etf_margin_balance?: string | number | null;
  stock_margin_buy: string | number | null;
  etf_margin_buy?: string | number | null;
  stock_margin_balance_norm: string | number | null;
  etf_margin_balance_norm?: string | number | null;
  stock_margin_buy_norm: string | number | null;
  etf_margin_buy_norm?: string | number | null;
  close: string | number | null;
  trading_amount: string | number | null;
  /** builds.market_regimes sec_type=3 label (decoded) — the industry
   *  composite's own regime; feeds the hyped-vs-drained regime split. */
  regime: string | null;
}

/** One side's contribution to margin_balance / margin_buy — the stored
 *  aggregates COALESCE-summed (0/NULL per side = no contribution on that
 *  date, so it sums to the contributing side); an all-null/zero day
 *  NULLIFs to null (the line BREAKS instead of dipping to 0). */
function sumSides(
  a: string | number | null,
  b: string | number | null,
): number | null {
  const sum = (toNum(a) ?? 0) + (toNum(b) ?? 0);
  return sum === 0 ? null : sum;
}

// n_members — the number of member securities behind that date's averages.
// Not stored; derived EXACTLY from the stored pair as sum / avg per side
// (both cover the same non-null non-zero members): per side
// COALESCE(ROUND(balance / NULLIF(norm,0))::int, 0) — a NULL/0 norm or
// NULL balance contributes 0 (norms are averages of non-negative
// balances, so Math.round matches PG's half-away-from-zero ROUND), and
// rounding can never flip the integer (norm keeps 4 decimals on ~1e8+
// yuan magnitudes). Carried by BOTH variants — the member-count change
// dots render in raw mode too (a membership change shifts the SUM curve
// as well). Computed here from the raw pair the sql view returns.
function sideMembers(
  balance: string | number | null,
  norm: string | number | null,
): number {
  const bal = toNum(balance);
  const avg = toNum(norm);
  if (bal == null || avg == null || avg === 0) return 0;
  return Math.round(bal / avg);
}

// 'industry' securities — the industry's own (code, label) row (sql view
// margin-trends/industry_securities).
const INDUSTRY_SECURITIES_VIEW =
  "data_viz/api/services/analysis/margin-trends/industry_securities";

// ----------------------------------------------------------------------------
//  'industry' + NORMALIZED — the Roof/Floor-Gaps overlay of the displayed
//  member-average curve (the ma-spread Roof/Floor Gaps row's read-time gap
//  logic: curve − the trailing-window rolling MIN/MAX of the curve, per gap
//  window 60/120/252/504/756/1260 trading rows). MEMBER-DELTA CHANGE DATES
//  ARE EXCLUDED server-side (the view both drops them from every window's
//  MIN/MAX and NULLs their own gap values — the population jump is never
//  read as margin behavior), so the service merges them as-is. Fetched ONLY
//  when ?normalize=true ("only apply on normalized mode") — the sql view
//  margin-trends/industry_series_gaps returns the per-(date, window, leg)
//  gap columns for BOTH curves (balance + buy); the mapping keys them by
//  window below.
// ----------------------------------------------------------------------------
interface DbGapRow extends QueryResultRow {
  date: Date | string;
  gap_bal_low_60d: string | number | null;
  gap_bal_high_60d: string | number | null;
  gap_buy_low_60d: string | number | null;
  gap_buy_high_60d: string | number | null;
  gap_bal_low_120d: string | number | null;
  gap_bal_high_120d: string | number | null;
  gap_buy_low_120d: string | number | null;
  gap_buy_high_120d: string | number | null;
  gap_bal_low_252d: string | number | null;
  gap_bal_high_252d: string | number | null;
  gap_buy_low_252d: string | number | null;
  gap_buy_high_252d: string | number | null;
  gap_bal_low_504d: string | number | null;
  gap_bal_high_504d: string | number | null;
  gap_buy_low_504d: string | number | null;
  gap_buy_high_504d: string | number | null;
  gap_bal_low_756d: string | number | null;
  gap_bal_high_756d: string | number | null;
  gap_buy_low_756d: string | number | null;
  gap_buy_high_756d: string | number | null;
  gap_bal_low_1260d: string | number | null;
  gap_bal_high_1260d: string | number | null;
  gap_buy_low_1260d: string | number | null;
  gap_buy_high_1260d: string | number | null;
}

/** The gap windows the view serves — the ma-spread Gaps row's six
 *  lookbacks (trading rows); mirrors the view's column stems. */
const GAP_WINDOWS = [60, 120, 252, 504, 756, 1260] as const;

/** Map one gaps-view row to the per-curve pairs keyed by window. */
function mapGapRow(r: DbGapRow): MarginGapCurves {
  const curves: MarginGapCurves = { balance: {}, buy: {} };
  for (const w of GAP_WINDOWS) {
    curves.balance[w] = {
      low: toNum(r[`gap_bal_low_${w}d`]),
      high: toNum(r[`gap_bal_high_${w}d`]),
    };
    curves.buy[w] = {
      low: toNum(r[`gap_buy_low_${w}d`]),
      high: toNum(r[`gap_buy_high_${w}d`]),
    };
  }
  return curves;
}

// ----------------------------------------------------------------------------
//  'industry' + NORMALIZED — the EMA6 overlay of the displayed member-average
//  curve (span 6, the adjust=False recursion, alpha = 2/7 — the
//  stats.*_tech_stats.ema6 construction applied to the margin curve). The
//  sql view margin-trends/industry_series_ema EXCLUDES member-delta change
//  dates from the walk (no input, NULL value on the day — the line breaks
//  where the member-change dots mark the jump) and NULL-curve days likewise,
//  so the service merges the rows as-is. Fetched ONLY when ?normalize=true
//  ("only calculate normalized", user-directed 2026-12-12 — the recursion
//  runs on the member-average curve). One value per date per curve
//  (balance + buy); the chart draws the ACTIVE series'.
// ----------------------------------------------------------------------------
interface DbEmaRow extends QueryResultRow {
  date: Date | string;
  ema6_bal: string | number | null;
  ema6_buy: string | number | null;
}

// ----------------------------------------------------------------------------
//  'exchange' attribution — the exchange's OWN market-wide margin totals
//  from analysis.exchange_margin_summary (ONE series, code = the exchange
//  code 'SS'/'SZ'; the industry_id param carries the exchange code).
//  These are the OFFICIAL exchange summary totals — NOT derivable from the
//  per-security detail exports (systematic ~0.5-0.75% gap).
//
//  MAPPED UNDERLYING (user-selectable broad-market index): exchange rows
//  carry no composite price/turnover of their own, so the daily-return +
//  hyped-vs-drained views read close/trading_amount from
//  stats.index_basic_stats and the regime label from stats.market_regimes
//  of the underlying (sec_type=1), the same underlying-join pattern as the
//  'index'/'etf' attributions. The underlying is ANY broad-market index
//  (stats.sec_index_tags.is_broad_market = TRUE) passed as the ?underlying=
//  param; a missing / non-broad code falls back to 沪深300 (000300) —
//  validated inside the SQL so one round-trip both resolves and guards the
//  code. The buyShare (exchange total rz_buy / underlying whole-index
//  turnover) is scale-offset — fine for RANK-based tercile bucketing (same
//  caveat as the index attribution, see MarginSeriesRow.trading_amount).
//  The SELECT lives in the sql view
//  data_viz/api/services/analysis/margin-trends/exchange_series.
// ----------------------------------------------------------------------------
interface DbExchangeSeriesRow extends QueryResultRow {
  exchange: string;
  date: Date | string;
  rz_balance: string | number | null;
  rz_buy: string | number | null;
  close: string | number | null;
  trading_amount: string | number | null;
  regime: string | null;
  underlying_code: string;
  underlying_name: string | null;
}

/** 沪深300 — the default market-wide composite proxy underlying for BOTH
 *  exchanges' daily-return / hyped-vs-drained views (spans SSE + SZSE),
 *  used when the request omits ?underlying= or passes a non-broad code. */
const DEFAULT_EXCHANGE_UNDERLYING = "000300";

/** Chart-title / legend label for the exchange attribution: the exchange
 *  names the series (its official margin totals are the plotted curve);
 *  the mapped underlying (user-selected broad-market index) rides the
 *  separate `underlying_label` response field so the chart title shows
 *  BOTH. */
const EXCHANGE_LABELS: Record<string, string> = {
  SS: "上交所 (SSE)",
  SZ: "深交所 (SZSE)",
};

// ----------------------------------------------------------------------------
//  listMarginTrendUnderlyings — ALL broad-market index codes
//  (stats.sec_index_tags, BOOL_OR(is_broad_market) = TRUE) with display
//  names from stats.sec_classification. Restricted to codes that HAVE
//  index_basic_stats rows — the DUMMY_* synthetic orphan-ETF parents are
//  tagged broad-market too but carry no OHLC, so they would render an
//  empty daily-return view. Drives the exchange attribution's underlying
//  dropdown (which index's close/turnover/regime the daily-return +
//  hyped-vs-drained views map onto). Membership in this list is exactly
//  what the series endpoint's SQL accepts as ?underlying=. The SELECT
//  lives in the sql view
//  data_viz/api/services/analysis/margin-trends/underlyings.
// ----------------------------------------------------------------------------
interface DbUnderlyingRow extends QueryResultRow {
  code: string;
  name: string;
}

export async function listMarginTrendUnderlyings(): Promise<MarginUnderlyingEntry[]> {
  const rows = await querySqlView<DbUnderlyingRow>(
    "data_viz/api/services/analysis/margin-trends/underlyings",
  );
  return rows.map((r) => ({ code: r.code, name: r.name }));
}

/** Narrow the raw ?normalize= query value — only "1"/"true" enable the
 *  normalized curve (anything else falls back to raw). */
function isNormalizeParam(raw: string | undefined): boolean {
  return raw === "1" || raw === "true";
}

export async function getMarginIndustrySeries(
  rawIndustryId: string,
  rawAttribution: string,
  rawUnderlying?: string,
  rawNormalize?: string,
  rawCategory?: string,
): Promise<MarginIndustrySeriesResponse> {
  const industryId = (rawIndustryId ?? "").trim();
  if (!industryId) {
    throw new Error("industry_id is required.");
  }
  const attribution = narrowAttribution(rawAttribution);
  // 'exchange' underlying — resolved + broad-market-validated inside the
  // series SQL (falls back to 沪深300 when absent / not broad-market).
  const underlyingCode = (rawUnderlying ?? "").trim() || DEFAULT_EXCHANGE_UNDERLYING;
  // Normalized curve — consumed by the 'industry' attribution only (the
  // *_norm member-average columns live in margin_industry_stats); the
  // other attributions ignore the flag (index is already a weighted
  // average; etf/exchange have no per-member norm).
  const normalize = isNormalizeParam(rawNormalize);
  // The 'industry' attribution's margin category (2026-12-12): 'all'
  // (combined SUM(stock+etf), default) | 'etf' (the ETF side) | 'stock'
  // (the composition-union stock side, its own table). The other
  // attributions ignore it.
  const category = narrowCategory(rawCategory);

  let securities: MarginSecurity[] = [];
  let seriesRows: MarginSeriesRow[] = [];
  let industryLabel = industryId;
  let underlyingLabel: string | undefined;
  let underlyingCodeOut: string | undefined;

  if (attribution === "index") {
    // Securities + series in parallel (the label probe needs securities).
    const [secRows, rows] = await Promise.all([
      querySqlView<DbSecurityRow>(
        "data_viz/api/services/analysis/margin-trends/index_securities",
        { industry_id: industryId },
      ),
      querySqlView<DbIndexSeriesRow>(
        "data_viz/api/services/analysis/margin-trends/index_series",
        {
          industry_id: industryId,
          regime_decode: sqlFrag(labelDecodeSql("regime", "r.regime")),
        },
      ),
    ]);
    securities = secRows.map((r) => ({ code: r.code, label: r.name }));

    seriesRows = rows.map((r) => ({
      code: r.index_code,
      date: formatDate(r.date),
      balance: toNum(r.index_margin_balance),
      buy: toNum(r.index_margin_buy),
      close: toNum(r.close),
      trading_amount: toNum(r.trading_amount),
      regime: toRegime(r.regime),
    }));

    // Recover industry_label from the first index's sec_classification row.
    if (securities.length > 0) {
      const labelRow = await querySqlView<{ industry_label: string }>(
        "data_viz/api/services/analysis/margin-trends/industry_label_index",
        { code: securities[0].code },
      );
      if (labelRow.length > 0 && labelRow[0].industry_label) {
        industryLabel = labelRow[0].industry_label;
      }
    }
  } else if (attribution === "etf") {
    const [secRows, rows] = await Promise.all([
      querySqlView<DbSecurityRow>(
        "data_viz/api/services/analysis/margin-trends/etf_securities",
        { industry_id: industryId },
      ),
      querySqlView<DbEtfSeriesRow>(
        "data_viz/api/services/analysis/margin-trends/etf_series",
        {
          industry_id: industryId,
          regime_decode: sqlFrag(labelDecodeSql("regime", "r.regime")),
        },
      ),
    ]);
    securities = secRows.map((r) => ({ code: r.code, label: r.name }));

    seriesRows = rows.map((r) => ({
      code: r.code,
      date: formatDate(r.date),
      balance: toNum(r.rz_balance),
      buy: toNum(r.rz_buy),
      close: toNum(r.close),
      trading_amount: toNum(r.trading_amount),
      regime: toRegime(r.regime),
    }));

    if (securities.length > 0) {
      const labelRow = await querySqlView<{ industry_label: string }>(
        "data_viz/api/services/analysis/margin-trends/industry_label_etf",
        { code: securities[0].code },
      );
      if (labelRow.length > 0 && labelRow[0].industry_label) {
        industryLabel = labelRow[0].industry_label;
      }
    }
  } else if (attribution === "exchange") {
    // 'exchange' — ONE series: the exchange's official market-wide totals
    // (code = 'SS'/'SZ'; the industry_id param IS the exchange code). The
    // mapped broad-market underlying (?underlying=) feeds the close /
    // turnover / regime joins and the response's underlying fields.
    // The Roof/Floor + EMA6 overlay group rides the exchange scope
    // DIRECTLY (no normalized mode — the exchange totals have no
    // member-average flavor): the exchange_ series_gaps / _ema sql views
    // compute on the official totals curve with no member-change
    // exclusion (the totals carry no contributing membership; only
    // null-curve days break).
    const exchangeCode = industryId.toUpperCase();
    const [rows, gapRows, emaRows] = await Promise.all([
      querySqlView<DbExchangeSeriesRow>(
        "data_viz/api/services/analysis/margin-trends/exchange_series",
        {
          exchange: exchangeCode,
          underlying: underlyingCode,
          default_underlying: sqlFrag(DEFAULT_EXCHANGE_UNDERLYING),
          regime_decode: sqlFrag(labelDecodeSql("regime", "r.regime")),
        },
      ),
      querySqlView<DbGapRow>(
        "data_viz/api/services/analysis/margin-trends/exchange_series_gaps",
        { exchange: exchangeCode },
      ),
      querySqlView<DbEmaRow>(
        "data_viz/api/services/analysis/margin-trends/exchange_series_ema",
        { exchange: exchangeCode },
      ),
    ]);
    industryLabel = EXCHANGE_LABELS[exchangeCode] ?? industryId;
    securities = [{ code: exchangeCode, label: industryLabel }];
    if (rows.length > 0) {
      // The SQL echoes the RESOLVED underlying (post broad-market fallback).
      underlyingCodeOut = rows[0].underlying_code;
      underlyingLabel = rows[0].underlying_name ?? rows[0].underlying_code;
    } else {
      underlyingCodeOut = underlyingCode;
      underlyingLabel = underlyingCode;
    }

    const gapByDate = new Map(
      gapRows.map((r) => [formatDate(r.date), mapGapRow(r)] as const),
    );
    const emaByDate = new Map(
      emaRows.map(
        (r) =>
          [
            formatDate(r.date),
            { balance: toNum(r.ema6_bal), buy: toNum(r.ema6_buy) },
          ] as const,
      ),
    );
    seriesRows = rows.map((r) => {
      const date = formatDate(r.date);
      const row: MarginSeriesRow = {
        code: r.exchange,
        date,
        balance: toNum(r.rz_balance),
        buy: toNum(r.rz_buy),
        close: toNum(r.close),
        trading_amount: toNum(r.trading_amount),
        regime: toRegime(r.regime),
      };
      const gaps = gapByDate.get(date);
      if (gaps) row.gaps = gaps;
      const ema6 = emaByDate.get(date);
      if (ema6) row.ema6 = ema6;
      return row;
    });
  } else {
    // 'industry' — ONE series: the industry's own curve (code =
    // industry_id). The CATEGORY picks the substrate (2026-12-12):
    //   all (default) — the combined SUM(stock+etf) curve from
    //     analysis.margin_industry_stats;
    //   etf — the ETF side alone (margin_industry_stats' etf_* columns;
    //     ETFs mapped via their tracked index's industry);
    //   stock — the COMPOSITION-UNION stock side from its own table
    //     analysis.margin_industry_stock_composition (the
    //     stats.industry_basic_stats member-index composition pattern).
    // ?normalize=true switches the curve to the per-side member averages
    // (*_norm columns) the same way in every category. The industry
    // label rides the series query, so no extra classification probe is
    // needed. The Roof/Floor-Gaps + EMA6 overlays ride ONLY the
    // normalized combined fetch (they are computed on the member-average
    // curve — "only apply on normalized mode", user-directed
    // 2026-12-12; the side views do not carry them).
    const gapFetch: Promise<DbGapRow[]> =
      normalize && category === "all"
        ? querySqlView<DbGapRow>(
            "data_viz/api/services/analysis/margin-trends/industry_series_gaps",
            { industry_id: industryId },
          )
        : Promise.resolve([]);
    const emaFetch: Promise<DbEmaRow[]> =
      normalize && category === "all"
        ? querySqlView<DbEmaRow>(
            "data_viz/api/services/analysis/margin-trends/industry_series_ema",
            { industry_id: industryId },
          )
        : Promise.resolve([]);
    const [secRows, rows, gapRows, emaRows] = await Promise.all([
      querySqlView<DbSecurityRow>(INDUSTRY_SECURITIES_VIEW, {
        industry_id: industryId,
      }),
      querySqlView<DbIndustrySeriesRow>(
        category === "stock"
          ? "data_viz/api/services/analysis/margin-trends/industry_stock_series"
          : "data_viz/api/services/analysis/margin-trends/industry_series",
        {
          industry_id: industryId,
          // the category's 'aggregation_src' code pins WHICH
          // stats.industry_basic_stats row the turnover context reads
          // (2026-12-18: one row per source — all→3 the combined
          // stock+ETF row, etf→1 the member-ETF row; the stock category
          // renders industry_stock_series, whose lateral pins src 2)
          agg_src: LABEL_CODE.aggregation_src[
            category === "etf" ? "etf" : "all"
          ],
          regime_decode: sqlFrag(labelDecodeSql("regime", "r.regime")),
        },
      ),
      gapFetch,
      emaFetch,
    ]);
    securities = secRows.map((r) => ({ code: r.code, label: r.name }));
    if (securities.length > 0 && securities[0].label) {
      industryLabel = securities[0].label;
    }

    seriesRows = rows.map((r) => {
      // Which stored pair the curve plots — 'all' COALESCE-sums BOTH
      // sides (the raw SUM(stock+etf) aggregates, or the summed *_norm
      // member averages); 'etf' / 'stock' plot that side's stored
      // aggregate alone (already NULL on a no-contribution day — no
      // NULLIF needed) or its member average.
      let balance: number | null;
      let buy: number | null;
      let nMembers: number;
      if (category === "all") {
        const [balA, balB] = normalize
          ? [r.stock_margin_balance_norm, r.etf_margin_balance_norm]
          : [r.stock_margin_balance, r.etf_margin_balance];
        const [buyA, buyB] = normalize
          ? [r.stock_margin_buy_norm, r.etf_margin_buy_norm]
          : [r.stock_margin_buy, r.etf_margin_buy];
        balance = sumSides(balA, balB);
        buy = sumSides(buyA, buyB);
        nMembers =
          sideMembers(r.stock_margin_balance, r.stock_margin_balance_norm)
          + sideMembers(r.etf_margin_balance, r.etf_margin_balance_norm);
      } else if (category === "etf") {
        balance = toNum(
          normalize ? r.etf_margin_balance_norm : r.etf_margin_balance,
        );
        buy = toNum(normalize ? r.etf_margin_buy_norm : r.etf_margin_buy);
        nMembers = sideMembers(
          r.etf_margin_balance, r.etf_margin_balance_norm,
        );
      } else {
        balance = toNum(
          normalize
            ? r.stock_margin_balance_norm
            : r.stock_margin_balance,
        );
        buy = toNum(
          normalize ? r.stock_margin_buy_norm : r.stock_margin_buy,
        );
        nMembers = sideMembers(
          r.stock_margin_balance, r.stock_margin_balance_norm,
        );
      }
      return {
        code: r.industry_id,
        date: formatDate(r.date),
        balance,
        buy,
        close: toNum(r.close),
        trading_amount: toNum(r.trading_amount),
        // Members behind that date's averages (sum/avg per side) — both
        // variants carry it; drives the member-count change dots.
        n_members: nMembers,
        // The industry composite's own regime (builds.market_regimes
        // sec_type=3) — feeds the hyped-vs-drained regime split.
        regime: toRegime(r.regime),
      };
    });

    // Merge the Roof/Floor-Gaps pairs onto the normalized rows (keyed by
    // the formatted date; rows without a gap row just carry none).
    if (normalize && gapRows.length > 0) {
      const gapByDate = new Map(
        gapRows.map((r) => [formatDate(r.date), mapGapRow(r)] as const),
      );
      for (const row of seriesRows) {
        const gaps = gapByDate.get(row.date);
        if (gaps) row.gaps = gaps;
      }
    }

    // Merge the EMA6 values onto the normalized rows the same way — NULL
    // on member-change dates / null-curve days (excluded from the walk),
    // the chart breaks the line there.
    if (normalize && emaRows.length > 0) {
      const emaByDate = new Map(
        emaRows.map(
          (r) =>
            [
              formatDate(r.date),
              { balance: toNum(r.ema6_bal), buy: toNum(r.ema6_buy) },
            ] as const,
        ),
      );
      for (const row of seriesRows) {
        const ema6 = emaByDate.get(row.date);
        if (ema6) row.ema6 = ema6;
      }
    }
  }

  return {
    industry_id: industryId,
    industry_label: industryLabel,
    underlying_label: underlyingLabel,
    underlying_code: underlyingCodeOut,
    attribution,
    normalized: normalize && attribution === "industry",
    // The category echo rides the 'industry' attribution only ('all' =
    // combined; 'etf' / 'stock' name the plotted side's substrate).
    ...(attribution === "industry" ? { category } : {}),
    securities,
    rows: seriesRows,
  };
}

// ----------------------------------------------------------------------------
//  getMarginTrends — sustained UP/DOWN TREND EPISODES for the securities in
//  ONE industry + ONE attribution, from analysis.margin_changes. Returns
//  (code, start_date, end_date, is_trend_up_not_down) per episode so the
//  1st plot can render a light shade (markArea) over each trend window.
//
//  attribution='index'    → sec_type='index', codes from margin_index_series
//  attribution='etf'      → sec_type='etf', codes from sec_classification
//  attribution='industry' → sec_type='industry', code = industry_id
//
//  The SELECTs live in sql views:
//    index    → data_viz/api/services/analysis/margin-trends/index_trends
//    etf      → data_viz/api/services/analysis/margin-trends/etf_trends
//    industry → data_viz/api/services/analysis/margin-trends/industry_trends
// ----------------------------------------------------------------------------
interface DbTrendRow extends QueryResultRow {
  code: string;
  start_date: Date | string;
  end_date: Date | string;
  is_trend_up_not_down: boolean;
  rz_buy_vs_trading_amt_ratio: string | number | null;
}

export async function getMarginTrends(
  rawIndustryId: string,
  rawAttribution: string,
): Promise<MarginTrendsShadeResponse> {
  const industryId = (rawIndustryId ?? "").trim();
  if (!industryId) {
    throw new Error("industry_id is required.");
  }
  const attribution = narrowAttribution(rawAttribution);

  // 'exchange' — analysis.margin_changes has no exchange rows (the trend
  // build covers etf/stock/index/industry only) → no shade episodes.
  if (attribution === "exchange") {
    return { industry_id: industryId, attribution, episodes: [] };
  }

  const view =
    attribution === "etf"
      ? "data_viz/api/services/analysis/margin-trends/etf_trends"
      : attribution === "industry"
        ? "data_viz/api/services/analysis/margin-trends/industry_trends"
        : "data_viz/api/services/analysis/margin-trends/index_trends";
  const rows = await querySqlView<DbTrendRow>(view, {
    industry_id: industryId,
  });

  const episodes = rows.map((r) => ({
    code: r.code,
    start_date: formatDate(r.start_date),
    end_date: formatDate(r.end_date),
    is_trend_up_not_down: r.is_trend_up_not_down,
    rz_buy_vs_trading_amt_ratio: toNum(r.rz_buy_vs_trading_amt_ratio),
  }));

  return {
    industry_id: industryId,
    attribution,
    episodes,
  };
}
