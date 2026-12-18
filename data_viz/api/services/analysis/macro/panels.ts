/**
 * Macro analytics service — the readers behind the Analysis app's Composites
 * "Macro" card (/analysis/composites/macro): the US / global → CN macro
 * transmission analytics of the 2026-12-05 macro regions study. Every
 * endpoint serves the WHOLE history (the UI slices via dataZoom); NUMERIC
 * columns arrive as strings and are converted here (toNum), NULL-gated
 * columns stay null.
 *
 *   getMacroOvernightPassthrough  one index's overnight pass-through
 *                                 series + its two frontiers (the series'
 *                                 last row and the latest date its bars
 *                                 could build — the page's not-built /
 *                                 not-up-to-date test)
 *   getMacroOvernightBuckets      one index's response per size band of
 *                                 the overnight S&P 500 move (aggregated
 *                                 off the pass-through table)
 *   getMacroMarketRegime          the half-year transmission regime
 *                                 (cross-index medians)
 *   getMacroMarketDaily           the daily overnight moves into each CN
 *                                 curve date + the rates / gold /
 *                                 silver pass-through
 *   getMacroPolicyEvents          the 7D OMO rate steps with the CGB /
 *                                 equity answers
 *
 * The 2026-12-05 impact study's chain (guide section 8) — the per-index
 * logic, aggregated off the pass-through table by SQL views:
 *   getMacroTransmissionChain     one index link by link: US night → open
 *                                 gap → session → close → next day
 *   getMacroChannelExposure       each overnight driver's corr with the
 *                                 open / the close, its own link beyond
 *                                 the S&P 500, and that link's significant
 *                                 half-years (a channel vs an episode)
 *   getMacroStateDependence       the pass-through per CN-side state known
 *                                 at the open (trend, 20-session run,
 *                                 turnover, volatility)
 *   getMacroCrossSection          every index's latest 5y-window
 *                                 pass-through (who carries the US night)
 *   getMacroMarketBreadth         per size band, the share of the index
 *                                 universe opening / closing with the night
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import { stripped } from "@api/services/analysis/_shared";
import type {
  MacroChannelExposure,
  MacroChannelExposureResponse,
  MacroCrossSectionResponse,
  MacroCrossSectionRow,
  MacroMarketBreadthResponse,
  MacroMarketBreadthRow,
  MacroMarketDailyResponse,
  MacroMarketDailyRow,
  MacroMarketRegimeResponse,
  MacroMarketRegimeRow,
  MacroOvernightBucket,
  MacroOvernightBucketsResponse,
  MacroOvernightPassthroughResponse,
  MacroOvernightPassthroughRow,
  MacroPolicyEventRow,
  MacroPolicyEventsResponse,
  MacroStateDependenceResponse,
  MacroStateRow,
  MacroTransmissionChain,
  MacroTransmissionChainResponse,
} from "@shared/types";

type DbRow = QueryResultRow & Record<string, unknown>;

const VIEW_ROOT = "data_viz/api/services/analysis/macro/";

/** A bucket's stats read only once it holds this many sessions (fewer =
 *  too few nights; the row keeps its count). */
const BUCKET_MIN_SESSIONS = 10;

/** The numeric payload of each series, in the UI's reading order — the
 *  row mappers walk these so the DB column list and the TS type stay
 *  paired. */
const PASSTHROUGH_COLUMNS = [
  "close",
  "spx_overnight_pct", "ixic_overnight_pct", "dxy_overnight_pct",
  "us10_overnight_bp", "gc_overnight_pct", "btc_overnight_pct",
  "open_gap_pct", "ret_pct", "intraday_pct",
  "corr_gap_60", "corr_gap_120", "corr_gap_250",
  "beta_gap_60", "beta_gap_120", "beta_gap_250",
  "corr_close_60", "corr_close_120", "corr_close_250",
  "corr_intraday_60", "corr_intraday_120", "corr_intraday_250",
  "corr_gap_1260", "beta_gap_1260", "corr_close_1260", "corr_intraday_1260",
  "corr_close_ixic_1260", "corr_close_dxy_1260", "corr_close_us10_1260",
  "corr_close_gc_1260", "corr_close_btc_1260",
  "ytd_corr_gap", "ytd_corr_close",
  "d2s10s_20d_bp", "lead_corr_250", "lead_corr_1260",
] as const;
const BUCKET_COLUMNS = [
  "lower_pct", "upper_pct", "n_sessions",
  "mean_open_gap_pct", "mean_ret_pct", "mean_intraday_pct", "up_rate",
  "mean_next_ret_pct", "next_up_rate",
] as const;
/** The transmission chain's count columns (PostgreSQL bigint → number);
 *  every other chain column is numeric. */
const CHAIN_COUNT_COLUMNS = [
  "n", "n_le_m2", "n_gt_p2",
  "gap_n", "close_n", "close_up_n", "close_down_n", "fade_up_n", "fade_down_n",
] as const;
const CHAIN_NUMERIC_COLUMNS = [
  "mean_gap_pct", "mean_intraday_pct",
  "up_rate_le_m2", "gap_up_rate_le_m2", "up_rate_gt_p2", "gap_up_rate_gt_p2",
  "gap_corr", "gap_beta", "gap_r2",
  "close_corr", "close_beta", "close_r2",
  "close_beta_up_nights", "close_beta_down_nights",
  "fade_slope_up_gap", "fade_slope_down_gap",
  "next_close_corr", "next_open_corr", "night_next_close_corr", "cn_to_us_corr",
] as const;
const CHANNEL_NUMERIC_COLUMNS = [
  "gap_corr", "gap_beta", "close_corr", "gap_corr_own", "close_corr_own",
  "halves", "halves_same_sign", "halves_sig",
] as const;
const STATE_NUMERIC_COLUMNS = [
  "gap_corr", "gap_beta", "close_corr", "close_beta",
] as const;
const CROSS_SECTION_NUMERIC_COLUMNS = [
  "corr_gap_1260", "beta_gap_1260", "corr_close_1260", "corr_intraday_1260",
] as const;
const BREADTH_NUMERIC_COLUMNS = [
  "lower_pct", "upper_pct", "mean_indices",
  "open_follow_rate", "close_follow_rate", "intraday_follow_rate",
] as const;
const REGIME_COLUMNS = [
  "n_codes", "n_sessions",
  "spx_corr_gap_median", "spx_corr_close_median", "spx_corr_intraday_median",
  "spx_corr_close_share_pos", "spx_beta_gap_median",
  "ixic_corr_close_median", "dxy_corr_close_median",
  "us10_corr_close_median", "btc_corr_close_median",
  "us10_to_cn10_corr", "us10_to_cn10_beta",
  "cn_seesaw_corr_median", "cn_vol_median_pct",
  "us_spx_us10y_corr", "gc_us10y_corr", "gc_dxy_corr", "btc_ixic_corr",
  "term_spread_2s10s_mean_bp", "cn_us_spread_10y_mean_pp",
  "curve20_lead_corr_median", "curve20_lead_share_pos",
] as const;
const DAILY_COLUMNS = [
  "spx_overnight_pct", "ixic_overnight_pct", "dxy_overnight_pct",
  "btc_overnight_pct", "gc_overnight_pct", "si_overnight_pct",
  "cl_overnight_pct", "us10_overnight_bp", "us2_overnight_bp",
  "cn10_day_bp", "cn30_day_bp",
  "pt_corr_120", "pt_corr_250", "pt_beta_250", "cn_us_spread_10y",
  "sge_ret_pct", "sge_ret_ag_pct",
  "au_corr_120", "au_beta_120", "ag_corr_120", "ag_beta_120",
  "d2s10s_20d_bp", "fdr007_omo7d_gap_bp", "repo_outstanding",
] as const;
const EVENTS_COLUMNS = [
  "prev_rate", "new_rate", "change_bp",
  "cn10_day_bp", "cn10_fwd20_bp", "cn10_fwd60_bp",
  "eq_day0_pct", "eq_fwd20_pct", "eq_fwd60_pct", "n_codes",
] as const;

export async function getMacroOvernightPassthrough(
  rawCode: string,
): Promise<MacroOvernightPassthroughResponse> {
  const code = stripped(rawCode);
  const [seriesRows, frontierRows] = await Promise.all([
    querySqlView<DbRow>(`${VIEW_ROOT}overnight_passthrough`, { code }),
    querySqlView<DbRow>(`${VIEW_ROOT}overnight_passthrough_frontier`, { code }),
  ]);
  const rows: MacroOvernightPassthroughRow[] = seriesRows.map((r) => {
    const row = {
      date: formatDate(r.date),
      code: String(r.code),
    } as MacroOvernightPassthroughRow;
    for (const col of PASSTHROUGH_COLUMNS) {
      row[col] = toNum(r[col]);
    }
    return row;
  });
  // The freshness contract of the debt see-saw: the frontier view carries
  // the index's latest buildable date AND its display name.
  const lastRow = seriesRows[seriesRows.length - 1];
  const frontier = frontierRows[0];
  const name = frontier?.name;
  const sourceLastDate = frontier?.source_last_date;
  return {
    code,
    name: name == null ? "" : String(name),
    rows,
    last_date: lastRow ? formatDate(lastRow.date) : null,
    source_last_date: sourceLastDate == null ? null : formatDate(sourceLastDate),
  };
}

export async function getMacroOvernightBuckets(
  rawCode: string,
): Promise<MacroOvernightBucketsResponse> {
  const code = stripped(rawCode);
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}overnight_buckets`, { code });
  const buckets: MacroOvernightBucket[] = rows.map((r) => {
    const bucket = {
      bucket_no: Number(r.bucket_no),
    } as MacroOvernightBucket;
    for (const col of BUCKET_COLUMNS) {
      bucket[col] = toNum(r[col]);
    }
    // too few nights in the band: the count reads, the stats do not
    if ((bucket.n_sessions ?? 0) < BUCKET_MIN_SESSIONS) {
      bucket.mean_open_gap_pct = null;
      bucket.mean_ret_pct = null;
      bucket.mean_intraday_pct = null;
      bucket.up_rate = null;
      bucket.mean_next_ret_pct = null;
      bucket.next_up_rate = null;
    }
    return bucket;
  });
  return { code, buckets };
}

export async function getMacroMarketRegime(): Promise<MacroMarketRegimeResponse> {
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}market_regime`);
  return {
    rows: rows.map((r) => {
      const row = {
        date: formatDate(r.date),
        end_date: formatDate(r.end_date),
      } as MacroMarketRegimeRow;
      for (const col of REGIME_COLUMNS) {
        row[col] = toNum(r[col]);
      }
      return row;
    }),
  };
}

export async function getMacroMarketDaily(): Promise<MacroMarketDailyResponse> {
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}market_daily`);
  return {
    rows: rows.map((r) => {
      const row = { date: formatDate(r.date) } as MacroMarketDailyRow;
      for (const col of DAILY_COLUMNS) {
        row[col] = toNum(r[col]);
      }
      return row;
    }),
  };
}

export async function getMacroPolicyEvents(): Promise<MacroPolicyEventsResponse> {
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}policy_events`);
  return {
    rows: rows.map((r) => {
      const row = { date: formatDate(r.date) } as MacroPolicyEventRow;
      for (const col of EVENTS_COLUMNS) {
        row[col] = toNum(r[col]);
      }
      return row;
    }),
  };
}

export async function getMacroTransmissionChain(
  rawCode: string,
): Promise<MacroTransmissionChainResponse> {
  const code = stripped(rawCode);
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}transmission_chain`, { code });
  const first = rows[0];
  if (!first) return { code, chain: null };
  const chain = {} as MacroTransmissionChain;
  for (const col of CHAIN_COUNT_COLUMNS) {
    chain[col] = Number(first[col]);
  }
  for (const col of CHAIN_NUMERIC_COLUMNS) {
    chain[col] = toNum(first[col]);
  }
  return { code, chain };
}

export async function getMacroChannelExposure(
  rawCode: string,
): Promise<MacroChannelExposureResponse> {
  const code = stripped(rawCode);
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}channel_exposure`, { code });
  const channels: MacroChannelExposure[] = rows.map((r) => {
    const channel = {
      driver: String(r.driver) as MacroChannelExposure["driver"],
      n: Number(r.n),
    } as MacroChannelExposure;
    for (const col of CHANNEL_NUMERIC_COLUMNS) {
      channel[col] = toNum(r[col]);
    }
    return channel;
  });
  return { code, channels };
}

export async function getMacroStateDependence(
  rawCode: string,
): Promise<MacroStateDependenceResponse> {
  const code = stripped(rawCode);
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}state_dependence`, { code });
  return {
    code,
    rows: rows.map((r) => {
      const row = {
        dimension: String(r.dimension) as MacroStateRow["dimension"],
        dim_no: Number(r.dim_no),
        state_no: Number(r.state_no),
        state: String(r.state),
        n: Number(r.n),
      } as MacroStateRow;
      for (const col of STATE_NUMERIC_COLUMNS) {
        row[col] = toNum(r[col]);
      }
      return row;
    }),
  };
}

export async function getMacroCrossSection(): Promise<MacroCrossSectionResponse> {
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}cross_section`);
  return {
    rows: rows.map((r) => {
      const row = {
        code: String(r.code),
        date: formatDate(r.date),
        name: r.name == null ? null : String(r.name),
        sector_label: r.sector_label == null ? null : String(r.sector_label),
        is_broad_market: Boolean(r.is_broad_market),
      } as MacroCrossSectionRow;
      for (const col of CROSS_SECTION_NUMERIC_COLUMNS) {
        row[col] = toNum(r[col]);
      }
      return row;
    }),
  };
}

export async function getMacroMarketBreadth(): Promise<MacroMarketBreadthResponse> {
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}market_breadth`);
  return {
    rows: rows.map((r) => {
      const row = {
        bucket_no: Number(r.bucket_no),
        n_days: Number(r.n_days),
      } as MacroMarketBreadthRow;
      for (const col of BREADTH_NUMERIC_COLUMNS) {
        row[col] = toNum(r[col]);
      }
      return row;
    }),
  };
}
