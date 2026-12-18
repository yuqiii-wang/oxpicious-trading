/**
 * Trends & Regimes DURATION AUDIT — the run-length statistics of a rule's
 * day states, folded at READ TIME off the same imported day rows
 * days.ts reads (nothing stored, nothing recomputed in a pipeline; the
 * trend-regimes tier stays import-only — the folds are pure row mapping
 * like stateRuns / stateShares).
 *
 * THE QUESTION it answers (2026-12-16, user-directed "do stats audit ...
 * study mean and std and 2 std how long a rise or fall trend would end"):
 * for every day state — trend rise / fall in particular — how long does
 * the state typically hold before it ends, and has the CURRENT run
 * already run longer than usual?
 *
 * The reference population is the COMPLETED same-state runs inside the
 * trailing five years of the series' own newest row (the 5y lookback
 * cap, MAX_LOOKBACK_DAYS — read-time pooling bounds its pooled rows to
 * the trailing 5y). The LIVE run (the one holding the newest row) is
 * never in the reference population; the window's FIRST run is truncated
 * by the floor (it started before it) and stays out too; a NULL state is
 * no state and stays out of everything. Stats are sample statistics
 * (std ddof 1); the top-20% cutoff is the empirical q80 of the completed
 * runs' lengths, and the flag needs at least TOP20_MIN_RUNS reference
 * runs to mean anything.
 */
import { MAX_LOOKBACK_DAYS } from "@api/lib/lookback";
import type {
  TrendRegimesDurationStat,
  TrendRegimesStateRun,
} from "@shared/types";
import type { TrendRegimesDay } from "./days.js";
import { stateRuns } from "./days.js";

/** The top-20% flag's sample floor — below this many reference runs the
 *  "longest fifth" claim is noise. */
const TOP20_MIN_RUNS = 5;

/** The calendar-day floor of the audit window: the trailing five years
 *  of the series' own newest row (a "YYYY-MM-DD" string parses as UTC —
 *  no timezone shift). */
function windowFloor(lastDate: string): string {
  const end = new Date(`${lastDate}T00:00:00Z`);
  end.setUTCDate(end.getUTCDate() - MAX_LOOKBACK_DAYS);
  return end.toISOString().slice(0, 10);
}

/** The empirical quantile (linear interpolation) of a duration list. */
function quantile(values: readonly number[], q: number): number | null {
  if (values.length === 0) return null;
  const s = [...values].sort((a, b) => a - b);
  const pos = (s.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.min(lo + 1, s.length - 1);
  const frac = pos - lo;
  return s[lo] * (1 - frac) + s[hi] * frac;
}

/** A run's length percentile vs a reference list: the share of the
 *  reference strictly shorter, 0..1. */
function lengthPct(days: number, ref: readonly number[]): number | null {
  if (ref.length === 0) return null;
  let shorter = 0;
  for (const d of ref) if (d < days) shorter += 1;
  return shorter / ref.length;
}

/** One run's reading off its state's stats + reference durations. */
interface RunReading {
  pct: number | null;
  z: number | null;
  top20: boolean;
}

const NO_READING: RunReading = { pct: null, z: null, top20: false };

export interface DurationAudit {
  /** Per-state audit blocks, in the document's state order. */
  stats: TrendRegimesDurationStat[];
  /** Per-run readings aligned to stateRuns(days) — NEWEST first, the
   *  full-history runs list the series payload carries. A run outside
   *  the audit window (and the window's truncated first run) reads
   *  nulls. */
  runReadings: RunReading[];
  /** The window's calendar length (the 5y cap). */
  window_days: number;
}

/** The run-duration audit of one rule's day series — per state the
 *  completed-run mean / std / median / top-20% cutoff + the live run's
 *  reading, and every run (newest-first order, the payload's runs) its
 *  own percentile / z / flag. */
export function durationAudit(
  days: readonly TrendRegimesDay[],
  stateOrder: readonly string[],
): DurationAudit {
  const fullRuns: TrendRegimesStateRun[] = stateRuns(days);
  const noReadings: RunReading[] = fullRuns.map(() => NO_READING);
  if (days.length === 0) {
    return { stats: [], runReadings: noReadings, window_days: MAX_LOOKBACK_DAYS };
  }
  const floor = windowFloor(days[days.length - 1].date);
  const inWindow = days.filter((d) => d.date >= floor);
  if (inWindow.length === 0) {
    return { stats: [], runReadings: noReadings, window_days: MAX_LOOKBACK_DAYS };
  }
  // The window's runs, oldest first. The first one started before the
  // floor whenever the series reaches further back than the window — it
  // is truncated and stays out of the reference population (its reading
  // is null too). The newest run (index 0 of stateRuns) is the LIVE run.
  const truncatedFirst = days[0].date < inWindow[0].date;
  let windowRuns: TrendRegimesStateRun[] = stateRuns(inWindow).reverse();
  if (truncatedFirst && windowRuns.length > 0) windowRuns = windowRuns.slice(1);
  // newest-first, aligned to fullRuns[0 .. windowRuns.length - 1]; the
  // truncated head run (and everything older) falls past the head and
  // reads null through the aligned nulls
  const aligned: Array<TrendRegimesStateRun | null> = [...windowRuns]
    .reverse()
    .concat(fullRuns.slice(windowRuns.length).map(() => null as never));

  // the LIVE run is the newest of the window's runs — the LAST index in
  // this oldest-first ordering (-1 when the window holds only the
  // truncated head run)
  const liveIndex = windowRuns.length > 0 ? windowRuns.length - 1 : -1;
  const durationsExcluding = (state: string, ...skip: number[]): number[] =>
    windowRuns.flatMap((r, i) =>
      r.state === state && !skip.includes(i) ? [r.days] : [],
    );

  const stats: TrendRegimesDurationStat[] = stateOrder.map((state) => {
    const durations = durationsExcluding(state, liveIndex);
    const n = durations.length;
    const mean = n > 0 ? durations.reduce((a, b) => a + b, 0) / n : null;
    const std =
      n >= 2 && mean !== null
        ? Math.sqrt(
          durations.reduce((acc, d) => acc + (d - mean) ** 2, 0) / (n - 1),
        )
        : null;
    const live =
      liveIndex >= 0 && windowRuns[liveIndex].state === state
        ? windowRuns[liveIndex].days
        : null;
    const pct = live != null && n > 0 ? lengthPct(live, durations) : null;
    return {
      state,
      n_runs: n,
      mean_days: mean,
      std_days: std,
      median_days: quantile(durations, 0.5),
      top20_min_days: quantile(durations, 0.8),
      max_days: n > 0 ? Math.max(...durations) : null,
      live_days: live,
      live_pct: pct,
      live_top20:
        live != null && n >= TOP20_MIN_RUNS && pct != null && pct >= 0.8,
    };
  });
  const byState = new Map(stats.map((s) => [s.state, s]));

  // per-run readings, newest-first full-runs order: the windowed runs
  // occupy the list's head (their order matches — only the truncated
  // head run can differ, and it reads null), the rest stay null
  const runReadings: RunReading[] = fullRuns.map((_run, i) => {
    const wr = i < aligned.length ? aligned[i] : null;
    if (wr == null || wr.state == null) return NO_READING;
    const stat = byState.get(wr.state);
    if (stat == null) return NO_READING;
    // the run's own reference: its state's completed runs minus itself
    // (the live run is already out of every reference)
    const ref = durationsExcluding(wr.state, liveIndex, windowRuns.length - 1 - i);
    const pct = lengthPct(wr.days, ref);
    const z =
      stat.std_days != null && stat.mean_days != null
        ? (wr.days - stat.mean_days) / stat.std_days
        : null;
    return {
      pct,
      z,
      top20: ref.length >= TOP20_MIN_RUNS && pct != null && pct >= 0.8,
    };
  });
  return { stats, runReadings, window_days: MAX_LOOKBACK_DAYS };
}
