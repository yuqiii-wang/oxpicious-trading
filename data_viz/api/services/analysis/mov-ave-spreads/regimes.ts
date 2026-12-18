/**
 * MA-Spread market-regime spans — getMarketRegimeSpans, one (sec_type,
 * code)'s contiguous same-regime runs from stats.market_regime_spans,
 * plus getMarketRegimeWaitAudit — the spans' 100% / 80%-train /
 * 20%-test WAIT AUDIT (2026-12-16, user-directed "implement Market
 * Regimes in ma-spread 100%/20%/80%": the trend wait-for-reversal
 * study's protocol, regime edition — how long until the current
 * regime changes). Split out of the former monolithic mov-ave-spreads.ts.
 */
import { formatDate } from "@api/lib/db";
import { MAX_LOOKBACK_DAYS } from "@api/lib/lookback";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { codeVariants } from "@api/lib/classify-etf";
import { stripped } from "@api/services/analysis/_shared";
import { LABEL_CODE, labelDecodeSql } from "@api/services/infra/label-codes";
import type {
  MarketRegime,
  MarketRegimeSpan,
  MarketRegimeSpansResponse,
  MarketRegimeTargetWait,
  MarketRegimeTransitionRow,
  MarketRegimeWaitAudit,
  MarketRegimeWaitCell,
} from "@shared/types";
import { normalizeSecType, secTypeParam } from "./sec-sources.js";

/** The market-regime SPANS of one (sec_type, code): one row per
 *  CONTIGUOUS same-regime run, straight from the stats.market_regime_spans
 *  TABLE (the contiguous runs builds.market_regimes materializes over the
 *  daily stats.market_regimes registry — formerly a per-query
 *  gaps-and-islands VIEW). Replaces the retired mov_ave_market_hypes
 *  episode query; the UI shades the spans per regime (hot keeps the
 *  retired purple). The SELECT lives in the sql view
 *  data_viz/api/services/analysis/mov-ave-spreads/regimes/market_regime_spans. */

/** One span row from stats.market_regime_spans (see the
 *  regimes/market_regime_spans sql view). */
interface DbMarketRegimeSpanRow {
  regime: string;
  start_date: Date | string;
  end_date: Date | string;
  span_days: number;
}

interface NormSpan {
  regime: string;
  startDate: string;
  endDate: string;
  spanDays: number;
}

/** The spans of one (sec_type, code), oldest first — the shared read of
 *  the spans endpoint and the wait audit. */
async function readRegimeSpans(
  secType: ReturnType<typeof normalizeSecType>,
  variants: string[],
): Promise<NormSpan[]> {
  // stats.market_regime_spans.sec_type stores its static.label_dim
  // SMALLINT code (the label-code contract) — bind the code.
  const rows = await querySqlView<DbMarketRegimeSpanRow>(
    "data_viz/api/services/analysis/mov-ave-spreads/regimes/market_regime_spans",
    {
      sec_type: secTypeParam(secType),
      codes: variants,
      regime_decode: sqlFrag(labelDecodeSql("regime", "s.regime")),
    },
  );
  return rows
    .map((r) => ({
      regime: r.regime,
      startDate: formatDate(r.start_date),
      endDate: formatDate(r.end_date),
      spanDays: Number(r.span_days),
    }))
    .sort((a, b) => (a.startDate < b.startDate ? -1 : 1));
}

// ----------------------------------------------------------------------------
//  getMarketRegimeSpans — the market-regime SPANS of one (sec_type,
//  code) from the stats.market_regime_spans table (contiguous same-regime
//  runs materialized by builds.market_regimes over the daily
//  stats.market_regimes registry). Replaces the retired
//  getMarketHypeEpisodes (mov_ave_market_hypes episodes): the
//  shared CodeTrendChart's Regimes toggle and the MA-Spread panel's
//  regime shading fetch spans on demand via GET
//  /api/analysis/market-regimes.
// ----------------------------------------------------------------------------
export async function getMarketRegimeSpans(
  rawCode: string,
  rawSecType: string | undefined | null,
): Promise<MarketRegimeSpansResponse> {
  const secType = normalizeSecType(rawSecType);
  const target = stripped(rawCode);
  const variants = codeVariants(target);
  const spans = await readRegimeSpans(secType, variants);
  const grouped: Record<string, MarketRegimeSpan[]> = {};
  for (const s of spans) {
    (grouped[s.regime] ??= []).push({
      regime: s.regime as MarketRegimeSpan["regime"],
      startDate: s.startDate,
      endDate: s.endDate,
      spanDays: s.spanDays,
    });
  }
  return { secType, code: target, spans: grouped };
}

// ----------------------------------------------------------------------------
//  getMarketRegimeWaitAudit — the 100% / 80%-train / 20%-test WAIT AUDIT
//  of one (sec_type, code)'s regime spans (GET
//  /api/analysis/market-regimes/wait-audit). THE PROTOCOL (mirrors the
//  trend wait-for-reversal study,
//  temp_scripts/regime_change_wait_train_test_study_2026-12-16.py — its
//  universe-level numbers: calm young 10 / mature 21, hot 1/7, panic
//  2/5, quiet 1/5; MAE 9.0 on the test split):
//    window   the trailing five years of the code's own newest span
//             (the 5y lookback cap) — 100%;
//    split    the first 80% of the window is TRAIN, the last 20% TEST —
//             a span follows its START date; the LIVE span (holding the
//             newest date) sits out of every fit and is the reading;
//    label    standing on day g of a span, wait_change = rows until the
//             span ends (the regime flips); the target waits scan past
//             intervening spans to the next {hot, panic} (alarm, from
//             calm/quiet) or calm (de-escalation, from hot/panic);
//    model    non-parametric cell medians over (regime x maturity),
//             maturity = elapsed rows below/at-above the regime's TRAIN
//             mean span length; everything is fitted on TRAIN and
//             realized on TEST (the payload carries both).
//  Waits are in the code's own traded rows. Read-time fold off the
//  spans — no storage (the duration audit's import-only discipline).
// ----------------------------------------------------------------------------

const REGIME_ORDER = Object.entries(LABEL_CODE.regime)
  .filter(([label]) => label !== "all")
  .sort((a, b) => a[1] - b[1])
  .map(([label]) => label);

const TRAIN_FRAC = 0.8;
const QUIET = new Set(["calm", "quiet"]);
const DAY_MS = 86400000;

const dayMs = (d: string): number =>
  new Date(`${d}T00:00:00Z`).getTime();

function pctile(values: number[], q: number): number {
  if (values.length === 0) return Number.NaN;
  const s = [...values].sort((a, b) => a - b);
  const pos = (s.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.min(lo + 1, s.length - 1);
  const frac = pos - lo;
  return s[lo] * (1 - frac) + s[hi] * frac;
}

function cellStats(waits: number[]) {
  return {
    n: waits.length,
    median: pctile(waits, 0.5),
    mean: waits.length > 0 ? waits.reduce((a, b) => a + b, 0) / waits.length : 0,
    p25: pctile(waits, 0.25),
    p75: pctile(waits, 0.75),
  };
}

export async function getMarketRegimeWaitAudit(
  rawCode: string,
  rawSecType: string | undefined | null,
): Promise<{
  secType: ReturnType<typeof normalizeSecType>;
  code: string;
  audit: MarketRegimeWaitAudit | null;
}> {
  const secType = normalizeSecType(rawSecType);
  const target = stripped(rawCode);
  const spans = await readRegimeSpans(secType, codeVariants(target));
  if (spans.length === 0) {
    return { secType, code: target, audit: null };
  }
  const last = spans[spans.length - 1].endDate;
  const floorMs = dayMs(last) - MAX_LOOKBACK_DAYS * DAY_MS;
  const inWindow = spans.filter((s) => dayMs(s.endDate) >= floorMs);
  if (inWindow.length === 0) {
    return { secType, code: target, audit: null };
  }
  // the LIVE span holds the newest end date — the last one by
  // construction (spans never overlap); it sits out of every fit
  const live = inWindow[inWindow.length - 1] ?? null;
  const fit = live != null ? inWindow.slice(0, -1) : inWindow;
  // the 100% is the CODE'S OWN in-window span range, split 80/20 within
  // itself — a fixed window floor would put a short-history code's
  // every span into the test split (caught on etf 510050: 0 train
  // spans, all 11 in test)
  const firstMs = dayMs(inWindow[0].startDate);
  const boundaryMs = firstMs + (dayMs(last) - firstMs) * TRAIN_FRAC;
  const train = fit.filter((s) => dayMs(s.startDate) < boundaryMs);
  const test = fit.filter((s) => dayMs(s.startDate) >= boundaryMs);

  // the maturity reference: the train spans' mean length per regime
  const byRegime: Record<string, number[]> = {};
  for (const s of train) (byRegime[s.regime] ??= []).push(s.spanDays);
  const meanSpan: Record<string, number> = {};
  for (const [rg, v] of Object.entries(byRegime)) {
    meanSpan[rg] = v.reduce((a, b) => a + b, 0) / v.length;
  }

  // per-day change waits: day t of a span of length L waits L - t rows
  const cellWaits: Record<string, number[]> = {};
  const testCellWaits: Record<string, number[]> = {};
  const globalWaits: number[] = [];
  const addWait = (
    store: Record<string, number[]>,
    regime: string,
    elapsed: number,
    wait: number,
  ) => {
    const mature = elapsed >= (meanSpan[regime] ?? Number.POSITIVE_INFINITY);
    (store[`${regime}|${mature ? "mature" : "young"}`] ??= []).push(wait);
  };
  for (const s of train) {
    for (let t = 1; t <= s.spanDays; t++) {
      const wait = s.spanDays - t;
      addWait(cellWaits, s.regime, t, wait);
      globalWaits.push(wait);
    }
  }
  for (const s of test) {
    for (let t = 1; t <= s.spanDays; t++) {
      addWait(testCellWaits, s.regime, t, s.spanDays - t);
    }
  }
  const cells: MarketRegimeWaitCell[] = [];
  for (const regime of REGIME_ORDER) {
    for (const maturity of ["young", "mature"] as const) {
      const k = `${regime}|${maturity}`;
      const tr = cellWaits[k];
      if (tr === undefined || tr.length === 0) continue;
      const st = cellStats(tr);
      const te = testCellWaits[k];
      cells.push({
        regime: regime as MarketRegimeWaitCell["regime"],
        maturity,
        n: st.n,
        median_days: st.median,
        mean_days: st.mean,
        p25_days: st.p25,
        p75_days: st.p75,
        test_n: te?.length ?? 0,
        test_median_days: te && te.length > 0 ? pctile(te, 0.5) : null,
      });
    }
  }

  // the transition matrix: per-day flip likelihoods off the train spans
  const trans: Record<string, Record<string, number>> = {};
  const fromDays: Record<string, number> = {};
  for (let i = 0; i < train.length; i++) {
    const s = train[i];
    fromDays[s.regime] = (fromDays[s.regime] ?? 0) + s.spanDays;
    if (i + 1 < train.length) {
      const to = train[i + 1].regime;
      if (to !== s.regime) {
        (trans[s.regime] ??= {})[to] = (trans[s.regime]?.[to] ?? 0) + 1;
      }
    }
  }
  const transitions: MarketRegimeTransitionRow[] = REGIME_ORDER.map(
    (regime) => {
      const days = fromDays[regime] ?? 0;
      const exitsRaw = trans[regime] ?? {};
      const exits: Partial<Record<MarketRegime, number>> = {};
      for (const [to, n] of Object.entries(exitsRaw)) {
        exits[to as MarketRegime] = days > 0 ? (n / days) * 100 : 0;
      }
      return {
        regime: regime as MarketRegimeTransitionRow["regime"],
        n_days: days,
        exits,
      };
    },
  );

  // the target-event waits: scan past intervening spans to the next
  // {hot, panic} (alarm, from calm/quiet) / calm (from hot/panic)
  // positions in fit rows: pos[i] = rows before fit span i
  const pos: number[] = [];
  let acc = 0;
  for (const s of fit) {
    pos.push(acc);
    acc += s.spanDays;
  }
  const targetByRegime: Record<string, number[]> = {};
  for (let i = 0; i < fit.length; i++) {
    const s = fit[i];
    const want = QUIET.has(s.regime) ? new Set(["hot", "panic"]) : new Set(["calm"]);
    let found = -1;
    for (let j = i + 1; j < fit.length; j++) {
      if (want.has(fit[j].regime)) {
        found = j;
        break;
      }
    }
    if (found < 0) continue;
    for (let t = 1; t <= s.spanDays; t++) {
      const wait = pos[found] - (pos[i] + t - 1);
      (targetByRegime[s.regime] ??= []).push(Math.max(wait, 0));
    }
  }
  const targets: MarketRegimeTargetWait[] = [];
  for (const regime of REGIME_ORDER) {
    const v = targetByRegime[regime];
    if (v === undefined || v.length === 0) continue;
    const st = cellStats(v);
    targets.push({
      regime: regime as MarketRegimeTargetWait["regime"],
      kind: QUIET.has(regime) ? "alarm" : "calm",
      n: st.n,
      median_days: st.median,
      p25_days: st.p25,
      p75_days: st.p75,
    });
  }

  // the live span's reading off its own cell
  const liveMature =
    live != null && live.spanDays >= (meanSpan[live.regime] ?? Number.POSITIVE_INFINITY);
  const liveCell =
    live != null ? cellWaits[`${live.regime}|${liveMature ? "mature" : "young"}`] : undefined;
  const liveStats = liveCell !== undefined ? cellStats(liveCell) : null;

  const audit: MarketRegimeWaitAudit = {
    window_days: MAX_LOOKBACK_DAYS,
    train_frac: TRAIN_FRAC,
    train_spans: train.length,
    test_spans: test.length,
    mean_span_days: meanSpan,
    cells,
    global_median_days: pctile(globalWaits, 0.5),
    transitions,
    targets,
    live:
      live == null
        ? null
        : {
          regime: live.regime as MarketRegime,
          start_date: live.startDate,
          days: live.spanDays,
          mature: liveMature,
          median_wait_days: liveStats ? liveStats.median : null,
          p25_days: liveStats ? liveStats.p25 : null,
          p75_days: liveStats ? liveStats.p75 : null,
        },
  };
  return { secType, code: target, audit };
}
