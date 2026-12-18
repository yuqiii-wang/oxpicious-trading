/**
 * Market Crowdedness small-cap mode — getMarketCrowdednessSmallCap, the
 * full rotation study series from analysis.smallcap_rotation (built by
 * analysis.smallcap_rotation): the 中小盘 strategy theme's equal-weight
 * composite (the theme's active index members, resolved at run time)
 * against BOTH its comparators (2026-12-17, user-directed "should study
 * small cap vs large cap, and small cap vs broadmarket index") — the
 * large-cap index 沪深300 (large_ret / rel_ret_large / large_z ... also
 * the crowd gauge pool) and the broad-market index 上证指数 (market_ret
 * / rel_ret_market / market_z ...) — daily returns, 20-row realized
 * vols, the large-cap crowd gauge with its trailing-1260-row percentile
 * rank, the >= 0.80 crowd-event flag, the per-comparator forward
 * cumulative excess over the next 5/10/20/60 rows (NULL until
 * realized), the ROLLING two-curve spreads (spread_large /
 * spread_market — the trailing 120-row rebase gaps), the rot20 rolls
 * and the shock z-scores. One row per trading date. The panel rebases
 * the performance curves and aggregates the event-study chips
 * client-side from these rows.
 *
 * The BROADMARKET leg is parameterized (2026-12-17 pair selection + L3
 * index pick): `industry` names a picked 宽基/BROAD family — its
 * equal-weight member-return composite rides back as leg_ret
 * (read-time; the UI falls back to the stored market_ret). The SEED
 * family (BROAD_SSE 上证) sends NO industry — its flagship 000001 上证
 * 指数 IS the stored comparator. `subject_code` / `benchmark_code`
 * (optional, digit index codes) override the SUBJECT / broadmarket leg
 * with ONE index's own daily returns — the L3 index pick in the nav
 * renders the corresponding index. The same request returns the CROWD x
 * SHOCK study (`shock` — the composite's forward performance per
 * (significant LARGE-CAP rise/fall x crowd ON/OFF) cell, view
 * shock_crowd.sql over the stored forward columns, excess vs BOTH
 * comparators per cell).
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import type {
  SmallCapRotationResponse,
  SmallCapRotationRow,
  SmallCapShockCell,
} from "@shared/types";

// The same constants the producing pipeline pins (config.py) — the
// response labels them so the UI renders names, not magic codes.
const THEME_LABEL = "中小盘";
const LARGE_CAP_CODE = "000300"; // 沪深300 — comparator #1 AND the gauge pool
const LARGE_CAP_LABEL = "沪深300";
const BROADMARKET_CODE = "000001"; // 上证指数 — comparator #2 (the whole market)
const BROADMARKET_LABEL = "上证指数";

interface DbSmallCapRow extends QueryResultRow {
  date: Date | string;
  theme_ret: number | string | null;
  theme_vol_20: number | string | null;
  theme_n: number | string | null;
  theme_members: string | null;
  large_ret: number | string | null;
  rel_ret_large: number | string | null;
  large_vol_20: number | string | null;
  large_z: number | string | null;
  market_ret: number | string | null;
  rel_ret_market: number | string | null;
  market_vol_20: number | string | null;
  market_z: number | string | null;
  leg_ret: number | string | null;
  leg_n: number | string | null;
  crowd_large: number | string | null;
  crowd_large_pct: number | string | null;
  is_crowd_event: boolean | null;
  fwd_excess_large_5: number | string | null;
  fwd_excess_large_10: number | string | null;
  fwd_excess_large_20: number | string | null;
  fwd_excess_large_60: number | string | null;
  fwd_excess_market_5: number | string | null;
  fwd_excess_market_10: number | string | null;
  fwd_excess_market_20: number | string | null;
  fwd_excess_market_60: number | string | null;
  spread_large: number | string | null;
  spread_market: number | string | null;
  rot20_large: number | string | null;
  rot20_market: number | string | null;
  fwd_large_5: number | string | null;
  fwd_large_20: number | string | null;
  fwd_market_5: number | string | null;
  fwd_market_20: number | string | null;
}

interface DbShockRow extends QueryResultRow {
  sig_rise: boolean;
  sig_fall: boolean;
  crowd: boolean;
  n: string | number;
  fwd_excess_large_5_mean: number | string | null;
  fwd_excess_large_20_mean: number | string | null;
  fwd_excess_market_5_mean: number | string | null;
  fwd_excess_market_20_mean: number | string | null;
  fwd_large_20_mean: number | string | null;
  fwd_market_20_mean: number | string | null;
}

/** Index codes are plain digit strings — the hard gate before a code
 *  inlines into a fragment arg (the overrides are client-supplied). */
const INDEX_CODE_RE = /^\d{4,6}$/;

export async function getMarketCrowdednessSmallCap(
  industry?: string,
  subjectCode?: string,
  benchmarkCode?: string,
): Promise<SmallCapRotationResponse> {
  // The broadmarket family override ('' = none — the stored 上证指数
  // series renders; the SEED family BROAD_SSE sends no override).
  const industryId = industry?.trim() || "";
  // The leg overrides (an L3 index pick — 2026-12-17): sanitized, then
  // composed into the view's fragment slots. An invalid/empty code keeps
  // the family-composite default.
  const themeCode = subjectCode != null && INDEX_CODE_RE.test(subjectCode.trim())
    ? subjectCode.trim()
    : "";
  const benchCode = benchmarkCode != null && INDEX_CODE_RE.test(benchmarkCode.trim())
    ? benchmarkCode.trim()
    : "";
  const themeOverride = themeCode !== "";
  const benchOverride = benchCode !== "";
  const [rows, shockRows] = await Promise.all([
    querySqlView<DbSmallCapRow>(
      "data_viz/api/services/analysis/market-crowdedness/small-cap/smallcap_series",
      {
        industry_id: industryId,
        benchmark_code: benchCode,
        theme_code: themeCode,
        theme_ret: sqlFrag(themeOverride ? "tcr.ret" : "d.theme_ret"),
        leg_ret_expr: sqlFrag(
          benchOverride ? "COALESCE(bmr.ret, leg.leg_ret)" : "leg.leg_ret",
        ),
        extra_joins: sqlFrag(
          [
            benchOverride ? "LEFT JOIN benchmark_code_rets bmr ON bmr.date = d.date" : null,
            themeOverride ? "LEFT JOIN theme_code_rets tcr ON tcr.date = d.date" : null,
          ]
            .filter(Boolean)
            .join("\n"),
        ),
      },
    ),
    querySqlView<DbShockRow>(
      "data_viz/api/services/analysis/market-crowdedness/small-cap/shock_crowd",
    ),
  ]);

  const series: SmallCapRotationRow[] = rows.map((r) => ({
    date: formatDate(r.date),
    theme_ret: toNum(r.theme_ret),
    theme_vol_20: toNum(r.theme_vol_20),
    theme_n: r.theme_n != null ? Number(r.theme_n) : null,
    theme_members: r.theme_members ?? null,
    large_ret: toNum(r.large_ret),
    rel_ret_large: toNum(r.rel_ret_large),
    large_vol_20: toNum(r.large_vol_20),
    large_z: toNum(r.large_z),
    market_ret: toNum(r.market_ret),
    rel_ret_market: toNum(r.rel_ret_market),
    market_vol_20: toNum(r.market_vol_20),
    market_z: toNum(r.market_z),
    leg_ret: toNum(r.leg_ret),
    leg_n: r.leg_n != null ? Number(r.leg_n) : null,
    crowd_large: toNum(r.crowd_large),
    crowd_large_pct: toNum(r.crowd_large_pct),
    is_crowd_event: r.is_crowd_event ?? null,
    fwd_excess_large_5: toNum(r.fwd_excess_large_5),
    fwd_excess_large_10: toNum(r.fwd_excess_large_10),
    fwd_excess_large_20: toNum(r.fwd_excess_large_20),
    fwd_excess_large_60: toNum(r.fwd_excess_large_60),
    fwd_excess_market_5: toNum(r.fwd_excess_market_5),
    fwd_excess_market_10: toNum(r.fwd_excess_market_10),
    fwd_excess_market_20: toNum(r.fwd_excess_market_20),
    fwd_excess_market_60: toNum(r.fwd_excess_market_60),
    spread_large: toNum(r.spread_large),
    spread_market: toNum(r.spread_market),
    rot20_large: toNum(r.rot20_large),
    rot20_market: toNum(r.rot20_market),
    fwd_large_5: toNum(r.fwd_large_5),
    fwd_large_20: toNum(r.fwd_large_20),
    fwd_market_5: toNum(r.fwd_market_5),
    fwd_market_20: toNum(r.fwd_market_20),
  }));

  const shock: SmallCapShockCell[] = shockRows.map((r) => ({
    sig_rise: r.sig_rise ?? false,
    sig_fall: r.sig_fall ?? false,
    crowd: r.crowd ?? false,
    n: Number(r.n),
    fwd_excess_large_5_mean: toNum(r.fwd_excess_large_5_mean),
    fwd_excess_large_20_mean: toNum(r.fwd_excess_large_20_mean),
    fwd_excess_market_5_mean: toNum(r.fwd_excess_market_5_mean),
    fwd_excess_market_20_mean: toNum(r.fwd_excess_market_20_mean),
    fwd_large_20_mean: toNum(r.fwd_large_20_mean),
    fwd_market_20_mean: toNum(r.fwd_market_20_mean),
  }));

  return {
    theme: THEME_LABEL,
    large: LARGE_CAP_CODE,
    largeLabel: LARGE_CAP_LABEL,
    market: BROADMARKET_CODE,
    marketLabel: BROADMARKET_LABEL,
    rows: series,
    shock,
  };
}
