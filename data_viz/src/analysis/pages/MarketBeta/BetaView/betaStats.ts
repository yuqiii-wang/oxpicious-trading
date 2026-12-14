/**
 * Full-window market-model statistics derived client-side from one
 * (industry, benchmark) aligned close series — the Beta & Excess view's
 * stat cards. The rolling beta/corr come from the server (windowed OLS in
 * SQL); THIS module derives the full-window companions the regression
 * convention pairs with beta:
 *
 *   r_i = α + β·r_m + ε      (OLS over every aligned daily-return pair)
 *   β  = Σ(x−x̄)(y−ȳ) / Σ(x−x̄)²
 *   α  = ȳ − β·x̄            (daily; annualized by compounding ×252)
 *   R² = corr²               (the market-driven share of variance)
 *   up/down capture = mean(r_i | r_m≷0) / mean(r_m | r_m≷0)
 *   tracking error  = annualized std of the daily excess return
 *   annualized excess = mean daily excess × 252 (arithmetic)
 */
import type { MarketBetaBetaRow } from "@shared/types";

/** One industry's full-window beta stats (all values in percent where a
 *  rate; count = aligned return pairs used). */
export interface BetaFullStats {
  count: number;
  /** Full-window OLS market beta. */
  beta: number | null;
  /** OLS alpha in DAILY return terms (ȳ − β·x̄) — drives the scatter's fit
   *  line. */
  alpha_daily: number | null;
  /** OLS alpha, annualized (daily alpha compounded over 252 trading days). */
  alpha_annualized: number | null;
  /** Full-window Pearson correlation. */
  corr: number | null;
  /** R² — the market-driven share of the industry's return variance. */
  r_squared: number | null;
  /** Up capture — mean industry return on benchmark-up days over the
   *  benchmark's mean up-move (1.0 = moves 1:1). */
  up_capture: number | null;
  /** Down capture — same on benchmark-down days (<1 = falls less = defensive). */
  down_capture: number | null;
  /** Annualized tracking error (std of daily excess × √252, in %). */
  tracking_error_annualized: number | null;
  /** Annualized arithmetic excess return (mean daily excess × 252, in %). */
  excess_annualized: number | null;
}

/** Derive the full-window stats from one series' aligned rows. */
export function computeBetaFullStats(rows: MarketBetaBetaRow[]): BetaFullStats {
  const x: number[] = [];
  const y: number[] = [];
  for (let i = 1; i < rows.length; i++) {
    const prevI = rows[i - 1].industry_close;
    const prevB = rows[i - 1].benchmark_close;
    const curI = rows[i].industry_close;
    const curB = rows[i].benchmark_close;
    if (prevI == null || prevB == null || curI == null || curB == null) continue;
    if (prevI === 0 || prevB === 0) continue;
    x.push((curB - prevB) / prevB);
    y.push((curI - prevI) / prevI);
  }
  const n = x.length;
  const empty: BetaFullStats = {
    count: n, beta: null, alpha_daily: null, alpha_annualized: null, corr: null,
    r_squared: null, up_capture: null, down_capture: null,
    tracking_error_annualized: null, excess_annualized: null,
  };
  if (n < 2) return empty;

  let sx = 0, sy = 0;
  for (let i = 0; i < n; i++) { sx += x[i]; sy += y[i]; }
  const mx = sx / n, my = sy / n;
  let sxx = 0, syy = 0, sxy = 0, sExcess = 0, sExcess2 = 0;
  for (let i = 0; i < n; i++) {
    const dx = x[i] - mx, dy = y[i] - my;
    sxx += dx * dx;
    syy += dy * dy;
    sxy += dx * dy;
    const excess = y[i] - x[i];
    sExcess += excess;
    sExcess2 += excess * excess;
  }
  const beta = sxx > 0 ? sxy / sxx : null;
  const corr = sxx > 0 && syy > 0 ? sxy / Math.sqrt(sxx * syy) : null;
  const alphaDaily = beta != null ? my - beta * mx : null;
  const upMeanB = meanOf(x, (v) => v > 0);
  const downMeanB = meanOf(x, (v) => v < 0);
  const upMeanI = meanOf(y, (v, i) => x[i] > 0);
  const downMeanI = meanOf(y, (v, i) => x[i] < 0);
  const meanExcess = sExcess / n;
  const teDaily = Math.max(sExcess2 / (n - 1) - meanExcess * meanExcess, 0);

  return {
    count: n,
    beta,
    alpha_daily: alphaDaily,
    alpha_annualized:
      alphaDaily != null ? (Math.pow(1 + alphaDaily, 252) - 1) * 100 : null,
    corr,
    r_squared: corr != null ? corr * corr : null,
    up_capture:
      upMeanB != null && upMeanB !== 0 && upMeanI != null ? upMeanI / upMeanB : null,
    down_capture:
      downMeanB != null && downMeanB !== 0 && downMeanI != null
        ? downMeanI / downMeanB
        : null,
    tracking_error_annualized: Math.sqrt(teDaily) * Math.sqrt(252) * 100,
    excess_annualized: meanExcess * 252 * 100,
  };
}

function meanOf(
  vals: number[],
  pred: (v: number, i: number) => boolean,
): number | null {
  let s = 0, c = 0;
  for (let i = 0; i < vals.length; i++) {
    if (pred(vals[i], i)) { s += vals[i]; c++; }
  }
  return c > 0 ? s / c : null;
}
