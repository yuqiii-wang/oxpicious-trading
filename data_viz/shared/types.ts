/**
 * Shared TypeScript types mirroring the CSV schemas produced by the project's
 * build_*.py scripts. These types are consumed by both the Express backend
 * (api/services/*) and the React frontend (src/features/*).
 */

// ----------------------------------------------------------------------------
// API envelope contract (data_viz/api/CONTRACTS.md, api/lib/http.ts)
// ----------------------------------------------------------------------------

/** Machine-readable error class carried by every non-2xx API body.
 *  MISSING_PARAM / INVALID_PARAM → 400, NOT_FOUND → 404, CONFLICT → 409,
 *  UPSTREAM_FAILED → failed python runner / LLM / daemon, INTERNAL → 500. */
export type ApiErrorCode =
  | "MISSING_PARAM"
  | "INVALID_PARAM"
  | "NOT_FOUND"
  | "CONFLICT"
  | "UPSTREAM_FAILED"
  | "INTERNAL";

/** Body of EVERY non-2xx API response. HTTP status stays the success
 *  discriminator; `error` is the human-readable message the UI surfaces
 *  (api-client formatFetchError reads exactly this field), `code` the
 *  optional machine-readable class, `details` optional per-field context.
 *  Note: a python-run command may answer 200 with `success: false` — that
 *  outcome is DATA (see the run-response types), never this shape. */
export interface ApiErrorBody {
  success: false;
  error: string;
  code?: ApiErrorCode;
  details?: Record<string, string>;
}

// ----------------------------------------------------------------------------
// Debt (debt_baseline.csv)
// ----------------------------------------------------------------------------
export interface DebtDailyRow {
  date: string;
  omo_rate: number | null;
  omo_quantity: number | null;
  omo_tenor_days: number | null;
  omo_tenor_label: string;
  repo_start_quantity: number;
  repo_end_quantity: number;
  repo_net_injection: number;
  repo_cumulative: number;
  outright_repo_marker: 0 | 1;
  outright_repo_quantity: number | null;
  outright_repo_tenor_days: number | null;
  outright_repo_tenor_label: string;
  outright_repo_serial: string;
  mlf_marker: 0 | 1;
  mlf_quantity: number | null;
  mlf_tenor_days: number | null;
  mlf_tenor_label: string;
  mlf_serial: string;
  shibor_o_n: number | null;
  shibor_1w: number | null;
  shibor_1m: number | null;
  shibor_3m: number | null;
  shibor_6m: number | null;
  shibor_1y: number | null;
  /** ChinaMoney repo fixing rates 回购定盘利率 (%) — the CFETS 11:30 fixings:
   *  FR = 银行间 (whole interbank market), FDR = 银银间 (depositary
   *  institutions only, the DR-side fixing). */
  fr_001: number | null;
  fr_007: number | null;
  fr_014: number | null;
  fdr_001: number | null;
  fdr_007: number | null;
  fdr_014: number | null;
  cb_1y: number | null;
  cb_5y: number | null;
  cb_10y: number | null;
  cb_30y: number | null;
  /** Treasury term spreads (期限利差): cb_<tenor> − cb_1y in % (x100 = bp)
   *  — the treasury counterpart of the credit curves' spread over CGB. */
  term_spread_5y: number | null;
  term_spread_10y: number | null;
  term_spread_30y: number | null;
  lpr_1y: number | null;
  lpr_5y: number | null;
  /** Overnight reverse-repo rate (%) — same PBoC bulletins as omo_rate;
   *  fixed rate = 7d OMO rate + 25bp (tool since 2026-06-29). The 1d side
   *  of the OMO panel's 1d/7d toggle (the Macro page's CN region). */
  omo_rate_1d: number | null;
  /** Overnight reverse-repo operation quantity (亿元) on op days. */
  omo_quantity_1d: number | null;
}

export interface DebtDailyResponse {
  dates: string[];
  rows: DebtDailyRow[];
  minDate: string;
  maxDate: string;
}

// ----------------------------------------------------------------------------
// ChinaBond credit-bond yield curves (stats.debt_credit_curve — LONG grain)
//   One row per (date, curve) for ONE curve family x ONE tenor: the Debt
//   page credit panels' fetch (GET /api/debt/credit). curve is the
//   static.label_dim 'credit_curve' label (e.g. "t2_aa_plus" — the API
//   decodes the SMALLINT code through the label index); yield_pct and
//   spread_pct are % (spread_pct x100 = bp).
// ----------------------------------------------------------------------------
export interface DebtCreditRow {
  date: string;
  curve: string;
  yield_pct: number | null;
  spread_pct: number | null;
}

export interface DebtCreditResponse {
  rows: DebtCreditRow[];
}

// ----------------------------------------------------------------------------
// ChinaMoney CDS indexes (stats.debt_cds — LONG grain)
//   One row per (date, tenor) for ONE cds_index: the Debt page CDS
//   panel's fetch (GET /api/debt/cds). cds_index is the static.label_dim
//   'cds_index' label slug ("high_grade" …), tenor the 'bond_tenor'
//   label ("3m" … — the API decodes the SMALLINT codes through the label
//   index); index_bp is the index quote in basis points (价格(BP)).
// ----------------------------------------------------------------------------
export interface DebtCdsRow {
  date: string;
  cds_index: string;
  tenor: string;
  index_bp: number | null;
}

export interface DebtCdsResponse {
  rows: DebtCdsRow[];
}

// ----------------------------------------------------------------------------
// ChinaBond yield-curve classification + ONE curve's series (the
//   classification statics static.debt_classification linked to the
//   curve tables; GET /api/analysis/debt/yield-curve*). A curve's code
//   is its classification key: 'cgb' (the treasury curve — the wide
//   stats.debt_treasury) or a 'credit_curve' label ('mtn_aaa' … — the
//   long stats.debt_credit_curve). Yields in %, spreads in percentage
//   points (x100 = bp).
// ----------------------------------------------------------------------------
/** What a curve's spread_pct measures: "credit" = curve yield − the
 *  same-tenor CGB yield (a credit curve); "term" = tenor yield − the 1Y
 *  CGB yield (the treasury curve; null at or below 1Y). */
export type DebtCurveSpreadKind = "credit" | "term";

/** One session of a curve's yield series. */
export interface DebtCurveSeriesRow {
  date: string;
  yield_pct: number | null;
  spread_pct: number | null;
}

/** GET /api/analysis/debt/yield-curve/tenors — the standard tenors one
 *  curve publishes (bond_tenor labels, ascending maturity). */
export interface DebtCurveTenorsResponse {
  code: string;
  name: string;
  tenors: string[];
}

/** GET /api/analysis/debt/yield-curve?code=&tenor= — one curve's full
 *  yield + spread series at one tenor (the UI slices via dataZoom). */
export interface DebtCurveSeriesResponse {
  code: string;
  name: string;
  /** Risk class (利率债 / 信用债) and curve family (国债 / 中短期票据 …). */
  sector_label: string;
  industry_label: string;
  /** The bond_tenor label the series is read at. */
  tenor: string;
  spread_kind: DebtCurveSpreadKind;
  rows: DebtCurveSeriesRow[];
}

/** GET /api/analysis/debt/themes/broad-market-flagships — the broad-market
 *  FLAGSHIP indices (the benchmark_broadmarket tag, 宽基基准) with their
 *  display names: the classification-nav scope of the debt-EQUITY pages
 *  (Equity-Bond Premium, Stock-Bond See-Saw) — only these index items are
 *  enabled there, every other index chip renders disabled. */
export interface DebtBroadMarketFlagshipsResponse {
  items: Array<{ code: string; name: string }>;
}

// ----------------------------------------------------------------------------
// Debt analytics (the analysis.debt_* tables behind the Analysis app's
//   "Debt" tab, built by analysis.debt_analytics; GET /api/analysis/debt/*).
//   Yields, rates and spreads in % (percentage points; x100 = bp); the PCA
//   scores are cumulative percentage points since the curve's first date;
//   variance shares in %.
// ----------------------------------------------------------------------------
/** analysis.debt_equity_premium — one index's equity-bond risk premium
 *  (earnings yield 100/PE − 10Y CGB yield) with its rolling 756-row
 *  channel and expanding percentile rank (0..1). The channel / rank are
 *  NULL until 250 observations. */
export interface DebtEquityPremiumRow {
  date: string;
  code: string;
  pe: number | null;
  earnings_yield: number | null;
  cb_10y: number | null;
  erp: number | null;
  erp_mean_756: number | null;
  erp_std_756: number | null;
  erp_z_756: number | null;
  erp_pct_rank: number | null;
}

export interface DebtEquityPremiumResponse {
  code: string;
  name: string;
  rows: DebtEquityPremiumRow[];
  /** The series' last row date (null = no rows for the index). */
  last_date: string | null;
  /** The latest date the index's PE source could build a premium row
   *  (null = no usable index PE on record). No rows, or last_date
   *  earlier than this, = not built / not up to date → the page's
   *  on-demand build button. */
  source_last_date: string | null;
}

export interface DebtEquityPremiumCode {
  code: string;
  name: string;
  first_date: string | null;
  last_date: string | null;
  n_dates: number | null;
}

export interface DebtEquityPremiumCodesResponse {
  codes: DebtEquityPremiumCode[];
}

/** The CGB tenors the stock-bond see-saw correlates the index return
 *  against (1Y the policy-anchored end, 10Y the headline, 30Y the long
 *  end), and its rolling windows in sessions. */
export type DebtSeesawTenor = "1y" | "5y" | "10y" | "30y";
export type DebtSeesawWindow = "20" | "60" | "120";

/** Rolling stats of the trailing window: corr_<tenor>_<window> and
 *  beta_<tenor>_<window> (bp of yield change per 1% of index return). */
type DebtStockBondSeesawRolling = {
  [K in `corr_${DebtSeesawTenor}_${DebtSeesawWindow}`
    | `beta_${DebtSeesawTenor}_${DebtSeesawWindow}`]: number | null;
};

/** The 5y cap window's corr (trailing 1260 rows — the 2026-12-15
 *  lookback cap; was EXPANDING since the index's first row) and the
 *  corr inside the calendar year through the row (>= 20 pairs). */
type DebtStockBondSeesawCumulative = {
  [K in `corr_${DebtSeesawTenor}_1260` | `ytd_corr_${DebtSeesawTenor}`]: number | null;
};

/** analysis.debt_stock_bond_seesaw — one index's stock-bond see-saw
 *  (股债跷跷板): the index close and the 1Y / 5Y / 10Y / 30Y CGB yields,
 *  the index return (%) and each tenor's yield change (bp), the rolling
 *  correlation / beta per tenor per window, the expanding and the
 *  year-to-date correlation. POSITIVE corr = the see-saw (stocks up →
 *  yields up); NEGATIVE = stocks and bonds up together. The first
 *  differences are NULL on an index's first row; a rolling stat until
 *  half its window has pairs. */
export interface DebtStockBondSeesawRow
  extends DebtStockBondSeesawRolling, DebtStockBondSeesawCumulative {
  date: string;
  code: string;
  close: number | null;
  cb_1y: number | null;
  cb_5y: number | null;
  cb_10y: number | null;
  cb_30y: number | null;
  ret_pct: number | null;
  dy_1y_bp: number | null;
  dy_5y_bp: number | null;
  dy_10y_bp: number | null;
  dy_30y_bp: number | null;
}

export interface DebtStockBondSeesawResponse {
  code: string;
  name: string;
  rows: DebtStockBondSeesawRow[];
  /** The series' last row date (null = no rows for the index). */
  last_date: string | null;
  /** The latest date the index's close source could build a see-saw row
   *  (its latest close that also carries a published 10Y CGB yield; null
   *  = no usable index close on record). No rows, or last_date earlier
   *  than this, = not built / not up to date → the page's on-demand
   *  build button. */
  source_last_date: string | null;
}

/* ---- Macro analytics (analysis.macro_analytics — the Commons "Macro"
 *  card; the 2026-12-05 macro regions study) ---------------------------- */

/** analysis.macro_overnight_passthrough — one index's overnight
 *  pass-through (隔夜外盘传导), one row per trading day with a REAL open:
 *  the US / global overnight window (the sessions labelled in
 *  [prev bar date, date) — the information known at the CN open; log %,
 *  the US 10Y change in bp) against the open gap / day / open→close log
 *  return, the rolling corr / beta per window (rows), the expanding and
 *  year-to-date correlations and the 2s10s curve lead record. An
 *  overnight column is NULL when the window holds no session of its
 *  driver; POSITIVE lead_corr = a steepening US curve led the index
 *  higher over the next 20 rows. */
export interface MacroOvernightPassthroughRow {
  date: string;
  code: string;
  close: number | null;
  spx_overnight_pct: number | null;
  ixic_overnight_pct: number | null;
  dxy_overnight_pct: number | null;
  us10_overnight_bp: number | null;
  gc_overnight_pct: number | null;
  btc_overnight_pct: number | null;
  open_gap_pct: number | null;
  ret_pct: number | null;
  intraday_pct: number | null;
  corr_gap_60: number | null;
  corr_gap_120: number | null;
  corr_gap_250: number | null;
  beta_gap_60: number | null;
  beta_gap_120: number | null;
  beta_gap_250: number | null;
  corr_close_60: number | null;
  corr_close_120: number | null;
  corr_close_250: number | null;
  corr_intraday_60: number | null;
  corr_intraday_120: number | null;
  corr_intraday_250: number | null;
  corr_gap_1260: number | null;
  beta_gap_1260: number | null;
  corr_close_1260: number | null;
  corr_intraday_1260: number | null;
  corr_close_ixic_1260: number | null;
  corr_close_dxy_1260: number | null;
  corr_close_us10_1260: number | null;
  corr_close_gc_1260: number | null;
  corr_close_btc_1260: number | null;
  ytd_corr_gap: number | null;
  ytd_corr_close: number | null;
  d2s10s_20d_bp: number | null;
  lead_corr_250: number | null;
  lead_corr_1260: number | null;
}

export interface MacroOvernightPassthroughResponse {
  code: string;
  name: string;
  rows: MacroOvernightPassthroughRow[];
  /** The series' last row date (null = the index has no real-open row). */
  last_date: string | null;
  /** The latest date the index's bars could build a pass-through row (its
   *  latest bar with a real open; null = no usable bar on record). No
   *  rows, or last_date earlier than this, = not built / not up to date →
   *  the page's on-demand build button. */
  source_last_date: string | null;
}

/** One RIGHT-CLOSED band of the overnight S&P 500 move (log %; a NULL
 *  bound is unbounded) with the index's expanding response over its whole
 *  history: the mean open gap, session (open→close) and day log return
 *  (gap + session = day), the up-day share, and the NEXT day's
 *  close-to-close return with its up-day share (the carry-over test).
 *  Stats are NULL below 10 sessions. */
export interface MacroOvernightBucket {
  bucket_no: number;
  lower_pct: number | null;
  upper_pct: number | null;
  n_sessions: number;
  mean_open_gap_pct: number | null;
  mean_ret_pct: number | null;
  mean_intraday_pct: number | null;
  up_rate: number | null;
  mean_next_ret_pct: number | null;
  next_up_rate: number | null;
}

export interface MacroOvernightBucketsResponse {
  code: string;
  buckets: MacroOvernightBucket[];
}

/** analysis.macro_market_regime — the US → CN transmission regime per
 *  calendar half-year (keyed by its first trading day): cross-index
 *  medians of the within-period pass-through correlations, the rates
 *  pass-through, the stock-bond see-saw, the CN vol regime and the US /
 *  global co-movements. */
export interface MacroMarketRegimeRow {
  date: string;
  end_date: string;
  n_codes: number | null;
  n_sessions: number | null;
  spx_corr_gap_median: number | null;
  spx_corr_close_median: number | null;
  spx_corr_intraday_median: number | null;
  spx_corr_close_share_pos: number | null;
  spx_beta_gap_median: number | null;
  ixic_corr_close_median: number | null;
  dxy_corr_close_median: number | null;
  us10_corr_close_median: number | null;
  btc_corr_close_median: number | null;
  us10_to_cn10_corr: number | null;
  us10_to_cn10_beta: number | null;
  cn_seesaw_corr_median: number | null;
  cn_vol_median_pct: number | null;
  us_spx_us10y_corr: number | null;
  gc_us10y_corr: number | null;
  gc_dxy_corr: number | null;
  btc_ixic_corr: number | null;
  term_spread_2s10s_mean_bp: number | null;
  cn_us_spread_10y_mean_pp: number | null;
  curve20_lead_corr_median: number | null;
  curve20_lead_share_pos: number | null;
}

export interface MacroMarketRegimeResponse {
  rows: MacroMarketRegimeRow[];
}

/** analysis.macro_market_daily — per ChinaBond curve date: the US /
 *  global overnight moves into the CN day (log %, the UST changes in bp),
 *  the CGB 10Y / 30Y daily changes (bp), the rolling US → CN 10Y rates
 *  pass-through, the CN-US 10Y spread (pp), the SGE gold / silver day
 *  returns and their rolling COMEX pass-through, the 2s10s 20-row change
 *  and the liquidity gauges. */
export interface MacroMarketDailyRow {
  date: string;
  spx_overnight_pct: number | null;
  ixic_overnight_pct: number | null;
  dxy_overnight_pct: number | null;
  btc_overnight_pct: number | null;
  gc_overnight_pct: number | null;
  si_overnight_pct: number | null;
  cl_overnight_pct: number | null;
  us10_overnight_bp: number | null;
  us2_overnight_bp: number | null;
  cn10_day_bp: number | null;
  cn30_day_bp: number | null;
  pt_corr_120: number | null;
  pt_corr_250: number | null;
  pt_beta_250: number | null;
  cn_us_spread_10y: number | null;
  sge_ret_pct: number | null;
  sge_ret_ag_pct: number | null;
  au_corr_120: number | null;
  au_beta_120: number | null;
  ag_corr_120: number | null;
  ag_beta_120: number | null;
  d2s10s_20d_bp: number | null;
  fdr007_omo7d_gap_bp: number | null;
  /** Reverse-repo outstanding balance, stored in yuan (元) — the UI shows 亿 (÷1e8). */
  repo_outstanding: number | null;
}

export interface MacroMarketDailyResponse {
  rows: MacroMarketDailyRow[];
}

/** analysis.macro_policy_events — each 7D reverse-repo policy-rate step
 *  (through 2026-10-30) with the CGB 10Y and the CN equity-universe
 *  median answers over the event day and the next 20 / 60 sessions from
 *  the pre-event close (bp / log %). */
export interface MacroPolicyEventRow {
  date: string;
  prev_rate: number | null;
  new_rate: number | null;
  change_bp: number | null;
  cn10_day_bp: number | null;
  cn10_fwd20_bp: number | null;
  cn10_fwd60_bp: number | null;
  eq_day0_pct: number | null;
  eq_fwd20_pct: number | null;
  eq_fwd60_pct: number | null;
  n_codes: number | null;
}

export interface MacroPolicyEventsResponse {
  rows: MacroPolicyEventRow[];
}

/** One index's TRANSMISSION CHAIN (外盘传导链) — how the overnight S&P 500
 *  move reaches the index, link by link over its whole history (the
 *  2026-12-05 impact study): each link's Pearson corr and slope (log % per
 *  log %). Aggregated off analysis.macro_overnight_passthrough. */
export interface MacroTransmissionChain {
  /** Sessions with a US session in the overnight window. */
  n: number;
  /** The two legs of the close-to-close return (mean log %): the overnight
   *  leg (previous close → open) and the session leg (open → close). */
  mean_gap_pct: number | null;
  mean_intraday_pct: number | null;
  n_le_m2: number;
  n_gt_p2: number;
  /** Up-day / up-gap rates (0..1) after a ≤ −2% and a > +2% night. */
  up_rate_le_m2: number | null;
  gap_up_rate_le_m2: number | null;
  up_rate_gt_p2: number | null;
  gap_up_rate_gt_p2: number | null;
  /** OPEN — the open gap on the US night: corr, slope (a 1% night opens
   *  the index gap_beta %), corr² = the share of the gap's variance the
   *  night explains. */
  gap_n: number;
  gap_corr: number | null;
  gap_beta: number | null;
  gap_r2: number | null;
  /** CLOSE — the close-to-close return on the US night, and its slope on
   *  up nights (move > 0) against down nights. */
  close_n: number;
  close_corr: number | null;
  close_beta: number | null;
  close_r2: number | null;
  close_up_n: number;
  close_down_n: number;
  close_beta_up_nights: number | null;
  close_beta_down_nights: number | null;
  /** SESSION — the open→close return on the open gap, positive against
   *  non-positive gaps (a negative slope = the gap is given back). */
  fade_up_n: number;
  fade_slope_up_gap: number | null;
  fade_down_n: number;
  fade_slope_down_gap: number | null;
  /** NEXT DAY — today's close against tomorrow's close / tomorrow's open,
   *  and today's US night against tomorrow's close (the carry-over test). */
  next_close_corr: number | null;
  next_open_corr: number | null;
  night_next_close_corr: number | null;
  /** The loop back: today's session against the US night that follows it. */
  cn_to_us_corr: number | null;
}

export interface MacroTransmissionChainResponse {
  code: string;
  /** null = the index has no session with a US night in its window. */
  chain: MacroTransmissionChain | null;
}

/** One overnight driver's channel into an index (外盘传导渠道): the SIMPLE
 *  corr of its overnight move with the open gap and with the close-to-close
 *  return, the gap's slope on it (log % per driver unit — bp for US 10Y);
 *  its OWN link (`gap_corr_own` / `close_corr_own`) — the partial corr
 *  left once the S&P 500 night is partialed out (NULL for the S&P 500
 *  itself, whose own link is its simple corr); and the STABILITY of that
 *  own link over the index's half-years: how many there are, in how many
 *  it keeps its whole-history sign, and in how many it also tests at
 *  |t| >= 2 (a channel keeps a SIGNIFICANT link nearly everywhere, an
 *  episode in a few — the sign alone does not separate them). */
export interface MacroChannelExposure {
  driver: "spx" | "ixic" | "dxy" | "us10" | "gc" | "btc";
  n: number;
  gap_corr: number | null;
  gap_beta: number | null;
  close_corr: number | null;
  gap_corr_own: number | null;
  close_corr_own: number | null;
  halves: number | null;
  halves_same_sign: number | null;
  halves_sig: number | null;
}

export interface MacroChannelExposureResponse {
  code: string;
  channels: MacroChannelExposure[];
}

/** One CN-side state — KNOWN AT THE OPEN — and how the overnight S&P 500
 *  move passes through in it (外盘传导的状态依赖): the corr of the move with
 *  the open gap / the close-to-close return and both slopes. `dimension`:
 *  trend (previous close vs its 20-session mean), run20 (the previous 20
 *  sessions' log return), turnover (the previous session's trading amount
 *  vs its 20-session mean), volatility (tercile of the previous 20
 *  sessions' return stdev); `state` is the dimension's own key, `state_no`
 *  its display order. */
export interface MacroStateRow {
  dimension: "trend" | "run20" | "turnover" | "volatility";
  dim_no: number;
  state_no: number;
  state: string;
  n: number;
  gap_corr: number | null;
  gap_beta: number | null;
  close_corr: number | null;
  close_beta: number | null;
}

export interface MacroStateDependenceResponse {
  code: string;
  rows: MacroStateRow[];
}

/** One index of the CN market's EXPOSURE to the US night (外盘暴露面): the
 *  latest expanding pass-through of every index of the table. */
export interface MacroCrossSectionRow {
  code: string;
  date: string;
  corr_gap_1260: number;
  beta_gap_1260: number | null;
  corr_close_1260: number;
  corr_intraday_1260: number | null;
  name: string | null;
  sector_label: string | null;
  is_broad_market: boolean;
}

export interface MacroCrossSectionResponse {
  rows: MacroCrossSectionRow[];
}

/** One band's market BREADTH behind the US night (外盘传导广度): over the
 *  days of the band, the mean number of indices and the mean share of them
 *  that OPENED in the US night's direction, CLOSED in it, and moved that way
 *  during the session (0..1). */
export interface MacroMarketBreadthRow {
  bucket_no: number;
  lower_pct: number | null;
  upper_pct: number | null;
  n_days: number;
  mean_indices: number | null;
  open_follow_rate: number | null;
  close_follow_rate: number | null;
  intraday_follow_rate: number | null;
}

export interface MacroMarketBreadthResponse {
  rows: MacroMarketBreadthRow[];
}

/** analysis.debt_curve_pca — the treasury curve's level / slope /
 *  curvature PCA factor scores (cumulative pp since 2020-01-02), the
 *  slope factor's share of the daily yield-change variance and the
 *  three factors' combined share (%) — the evidenced slice (the
 *  near-constant level / curvature shares and the loadings table were
 *  removed 2026-12-06). */
export interface DebtCurvePcaRow {
  date: string;
  level: number | null;
  slope: number | null;
  curvature: number | null;
  var_share_slope: number | null;
  var_share_top3: number | null;
}

export interface DebtCurvePcaResponse {
  rows: DebtCurvePcaRow[];
}

/** analysis.debt_carry — each CGB tenor's carry (yield − DR007 fixing),
 *  one-year roll-down and their sum, percentage points per year. No 1Y
 *  roll-down (a one-year bond has no 0Y curve point to roll to). */
export interface DebtCarryRow {
  date: string;
  funding_rate: number | null;
  carry_1y: number | null;
  carry_2y: number | null;
  carry_3y: number | null;
  carry_5y: number | null;
  carry_7y: number | null;
  carry_10y: number | null;
  carry_15y: number | null;
  carry_20y: number | null;
  carry_30y: number | null;
  rolldown_2y: number | null;
  rolldown_3y: number | null;
  rolldown_5y: number | null;
  rolldown_7y: number | null;
  rolldown_10y: number | null;
  rolldown_15y: number | null;
  rolldown_20y: number | null;
  rolldown_30y: number | null;
  excess_return_1y: number | null;
  excess_return_2y: number | null;
  excess_return_3y: number | null;
  excess_return_5y: number | null;
  excess_return_7y: number | null;
  excess_return_10y: number | null;
  excess_return_15y: number | null;
  excess_return_20y: number | null;
  excess_return_30y: number | null;
}

export interface DebtCarryResponse {
  rows: DebtCarryRow[];
}

/** analysis.debt_ncd_policy_spread — the 1Y NCD yields by rating against
 *  the MLF and 7D OMO policy-rate steps. mlf_rate is NULL before the
 *  first single-rate tender and from 2025-04-29 on (MLF is a multiple-
 *  price tender since 2025-03 — no single rate exists). */
export interface DebtNcdPolicySpreadRow {
  date: string;
  ncd_aaa_1y: number | null;
  ncd_aa_plus_1y: number | null;
  ncd_aa_1y: number | null;
  mlf_rate: number | null;
  omo_rate_7d: number | null;
  ncd_spread_mlf_aaa: number | null;
  ncd_spread_mlf_aa_plus: number | null;
  ncd_spread_mlf_aa: number | null;
  ncd_spread_omo_aaa: number | null;
  ncd_spread_omo_aa_plus: number | null;
  ncd_spread_omo_aa: number | null;
}

export interface DebtNcdPolicySpreadResponse {
  rows: DebtNcdPolicySpreadRow[];
}

/** analysis.debt_policy_bound — the policy-bound signal (政策利率边界):
 *  ONE series' served rows. The yield's spread to the policy LABEL rate
 *  (the 7D OMO step through 2026-10-30, then the overnight reverse repo
 *  1.25% from 2026-11-02), its trailing-504-session band bounds (P +
 *  q05/q95 of the PRIOR sessions' spreads) and percentile rank, and the
 *  Touch-type stance machine on the rank (BUY entering the top zone,
 *  SELL entering the floor zone — the debt axiom). Produced by
 *  analysis.debt_analytics; the Short-Term Movs debt panel's Policy
 *  Bound type renders these rows directly (the band/rank/stance
 *  computation lives in the pipeline, not the client). stance /
 *  eventAction decode through the label_dim 'action' index. */
export interface DebtPolicyBoundRow {
  date: string;
  yieldPct: number;
  policyRate: number | null;
  /** yield − P in bp. */
  spreadBp: number | null;
  bandLowerPct: number | null;
  bandUpperPct: number | null;
  /** The spread's percentile rank inside the trailing 504 (inclusive). */
  spreadRank: number | null;
  /** The current/last top-zone run's peak rank (the BUY Extreme). */
  zoneTopPeakRank: number | null;
  /** The current/last floor-zone run's trough rank (the SELL Extreme). */
  zoneFloorTroughRank: number | null;
  stance: "buy" | "sell" | null;
  eventAction: "buy" | "sell" | null;
  /** The fired rule class (label_dim 'debt_pb_rule'): band_entry /
   *  band_entry_deep / hyst_exit / deep_test — null on non-event rows
   *  and on the treasury legs (which fire no machine). */
  eventRule: "band_entry" | "band_entry_deep" | "hyst_exit" | "deep_test" | null;
}

/** One emitted policy-bound event (a row with a non-null eventAction). */
export interface DebtPolicyBoundEvent {
  date: string;
  action: "buy" | "sell";
  /** The fired rule class ('debt_pb_rule' decode). */
  rule: "band_entry" | "band_entry_deep" | "hyst_exit" | "deep_test" | null;
  yieldPct: number;
  rank: number | null;
  /** BUY: the top-zone run's peak rank; SELL: the floor run's trough. */
  extremeRank: number | null;
  spreadBp: number | null;
  policyRate: number | null;
}

export interface DebtPolicyBoundResponse {
  rows: DebtPolicyBoundRow[];
  events: DebtPolicyBoundEvent[];
  latest: DebtPolicyBoundRow | null;
}

/** analysis.debt_seesaw_signal — one row of the Stock-Bond See-Saw
 *  signal (股债跷跷板, 2026-12-07; refactored onto the 2026-12-13
 *  density study): the yield series' own see-saw rules with the equity
 *  driver's state and the corr gauges as context. The BUY rules = the
 *  yield-high turn ladder (back inside its point-in-time trailing-year
 *  band after a high streak — the bond at its all-year low turning up;
 *  the tier rides event_rule); the SELL rules = the driver's blow-off /
 *  surge tiers inside the yield's floor zone (the risk-appetite
 *  rotation). The floor zone + blow-off are the load-bearing conditions
 *  per the study's placebo — the corr gauges ride as CONTEXT. */
export interface DebtSeesawSignalRow {
  date: string;
  yieldPct: number;
  /** The equity driver (config seesaw_signal_driver_code — 000300). */
  driverCode: string;
  driverRsi: number | null;
  driverRsiBar: number | null;
  /** 1 = the driver's RSI past its bar on the date. */
  driverBlowoff: number | null;
  /** corr(driver return, Δyield bp), trailing 60 / 120 pair rows. */
  seesawC60: number | null;
  seesawC120: number | null;
  /** The yield's position in its trailing-252-row range (0 = the low). */
  yieldPos: number | null;
  /** bp above the trailing-252-row low (0 = a new year low). */
  yieldDloBp: number | null;
  /** The point-in-time band high (the prior-252-row 95th pct, shifted). */
  bandHiPct: number | null;
  /** 1 = the yield above the band high on the date. */
  hiStreak: number | null;
  /** The streak's run ending at the PRIOR row. */
  highRun: number | null;
  /** 1 = back inside the band after >= 5 rows above — THE BUY trigger. */
  hiTurn: number | null;
  stance: "buy" | "sell" | null;
  eventAction: "buy" | "sell" | null;
  /** The fired rule class (label_dim 'debt_ss_rule') — null on
   *  non-event rows. */
  eventRule: string | null;
}

/** One emitted see-saw event (a row with a non-null eventAction). */
export interface DebtSeesawSignalEvent {
  date: string;
  action: "buy" | "sell";
  /** The fired rule class ('debt_ss_rule' decode). */
  rule: string | null;
  yieldPct: number;
  /** BUY: the high streak's run that just ended; SELL: the driver's RSI
   *  depth past its bar (in RSI points). */
  evidence: number | null;
  /** The yield's zone position at the event (the SELL's floor context). */
  yieldPos: number | null;
  driverRsi: number | null;
}

export interface DebtSeesawSignalResponse {
  rows: DebtSeesawSignalRow[];
  events: DebtSeesawSignalEvent[];
  latest: DebtSeesawSignalRow | null;
}

/** analysis.debt_cn_us_spread — the matched CGB / US Treasury yields at
 *  2Y / 5Y / 10Y / 30Y and the CGB−UST spreads (中美利差, percentage
 *  points). Rows exist only where BOTH curves are published (the US side
 *  rides the US banking-day calendar). */
export interface DebtCnUsSpreadRow {
  date: string;
  cb_2y: number | null;
  cb_5y: number | null;
  cb_10y: number | null;
  cb_30y: number | null;
  us_2y: number | null;
  us_5y: number | null;
  us_10y: number | null;
  us_30y: number | null;
  spread_2y: number | null;
  spread_5y: number | null;
  spread_10y: number | null;
  spread_30y: number | null;
}

export interface DebtCnUsSpreadResponse {
  rows: DebtCnUsSpreadRow[];
}

/** analysis.debt_yield_streaks — one band-break excursion STREAK of one
 *  ChinaBond yield series (treasury + credit curves): the yield stayed
 *  above (side "high" — yields historically HIGH) or below ("low") its
 *  own month-anchored trailing percentile band for the span, per
 *  (window, tightness) combo. All yields in %; band_high / band_low are
 *  the END month's band legs (the side decider). */
export interface DebtYieldStreaksRow {
  curve: string;
  curve_name: string;
  family: string;
  tenor: string;
  period: number;
  pct_type: number;
  side: "high" | "low";
  start_date: string;
  end_date: string;
  start_value: number;
  end_value: number;
  max_value: number;
  min_value: number;
  band_high: number;
  band_low: number;
  day_count: number;
  std_dev: number;
}

export interface DebtYieldStreaksResponse {
  rows: DebtYieldStreaksRow[];
}

/** One row of the roof/floor REGISTRY (GET /api/analysis/debt/roof-
 *  floor/registry): every (curve, tenor) series the roof/floor stack
 *  builds — the yield-streaks registry — with the curve's display name
 *  + family. The Short-Term Movements page's nav scope + the curve
 *  signal panel's tenor chips read it. */
export interface DebtRoofFloorRegistryRow {
  curve: string;
  curve_name: string;
  family: string;
  tenor: string;
}

export interface DebtRoofFloorRegistryResponse {
  rows: DebtRoofFloorRegistryRow[];
}

// ----------------------------------------------------------------------------
// Debt Roof/Floor Trendlines (analysis.debt_roof_floor_lines + _estimates —
//   the Short-Term Movements page's Roof/Floor card): the MA-Spread
//   roof/floor stack on the ChinaBond yield series. Every level is a YIELD
//   level (%; a yield has no intraday range — the kernel's high = low =
//   price): the roof is resistance on the YIELD (rates stretched high = the
//   bond at its year-LOW price = the debt BUY polarity).
// ----------------------------------------------------------------------------
/** The roof/floor windows in published sessions (the roof/floor set —
 *  no 20d: its top + 2nd anchors nearly coincide, degenerating the
 *  lines). Mirrors ROOF_FLOOR_ESTIMATE_WINDOWS. */
export type DebtRfLineWindow = 60 | 120 | 252 | 504 | 756 | 1260;

/** One row of the roof/floor LINES pivot (metrics=lines): the picked
 *  series' anchor lines per window — the window's top + 2nd yield highs
 *  (the roof trendline's two points, with its per-session slope) and
 *  the mirror lows, plus the move and session distance from each side's
 *  LAST anchor. Field names mirror MovAveSpreadOhlcRow's per-window
 *  suffixes (minus open_*d — a yield has no intraday range). NULL where
 *  a side's anchors do not determine a line. The PERIOD-INVARIANT
 *  SHORT-TERM SIGNAL RULE fields ride every row (one value per date,
 *  the roof/floor lines table's rule columns + the read-time in-high-
 *  streak flag): the trailing-year range position and bp extreme
 *  distances, and per Wilder RSI window (30 primary / 25 secondary /
 *  6 fastest / 60 + 90 the long windows) the yield-RSI, its shifted
 *  top-2% bar and the recent-high
 *  state (1 = the yield recently high = the bond at its year-low price =
 *  BUY the bond), plus the MA trend block — NULL / 0 before their
 *  windows warm up. */
export type DebtRoofFloorLinesRow = {
  date: string;
  yield_pct: number;
  range_pos_252: number | null;
  dist_high_252_bp: number | null;
  dist_low_252_bp: number | null;
  yrsi_30: number | null;
  yrsi_bar_30: number | null;
  recent_high_30: number | null;
  yrsi_25: number | null;
  yrsi_bar_25: number | null;
  recent_high_25: number | null;
  yrsi_6: number | null;
  yrsi_bar_6: number | null;
  recent_high_6: number | null;
  /** The LONG RSI windows (2026-12-16, the debt-window study — the
   *  same triple at 60 / 90). */
  yrsi_60: number | null;
  yrsi_bar_60: number | null;
  recent_high_60: number | null;
  yrsi_90: number | null;
  yrsi_bar_90: number | null;
  recent_high_90: number | null;
  /** The MA TREND block (2026-12-16, the same study): the yield's SMA
   *  at the debt-sized windows 20/60/120, its above/below state and
   *  cross edges, and the debt-sized alignment chain
   *  y>ma20>ma60>ma120's 0..3 leg score (NULL until warm; 0 is a
   *  meaningful score) + the full-stack entry/exit edges. */
  yma_20: number | null;
  yma_state_20: number | null;
  yma_cross_up_20: number | null;
  yma_cross_dn_20: number | null;
  yma_60: number | null;
  yma_state_60: number | null;
  yma_cross_up_60: number | null;
  yma_cross_dn_60: number | null;
  yma_120: number | null;
  yma_state_120: number | null;
  yma_cross_up_120: number | null;
  yma_cross_dn_120: number | null;
  ma_align_score: number | null;
  ma_stack_ent: number | null;
  ma_stack_exit: number | null;
  ma_bear_stack_ent: number | null;
  ma_bear_stack_exit: number | null;
  /** Ordinal history rank of yrsi_30 / yrsi_25 / yrsi_6 / yrsi_60 /
   *  yrsi_90 within the series' own trailing 1260-row window
   *  (analysis.debt_rsi_ranks — 1 = highest, N = lowest, dense 1..N;
   *  NULL where yrsi_<w> is NULL). */
  rank_yrsi_30: number | null;
  rank_yrsi_25: number | null;
  rank_yrsi_6: number | null;
  rank_yrsi_60: number | null;
  rank_yrsi_90: number | null;
  /** 1 when the session sits inside a (252, 1) band-break HIGH streak
   *  episode of the curve's own yield-streaks registry (derived at
   *  read time — the flag always agrees with the episodes). */
  in_high_streak: number | null;
} & Record<
    | `${("high" | "high_2nd" | "low" | "low_2nd")}_${DebtRfLineWindow}d`
    | `high_line_slope_${DebtRfLineWindow}d`
    | `low_line_slope_${DebtRfLineWindow}d`
    | `change_since_last_${"high" | "low"}_${DebtRfLineWindow}d`
    | `days_since_last_${"high" | "low"}_${DebtRfLineWindow}d`,
    number | null
  > &
  Record<
    `high_date_${DebtRfLineWindow}d` | `low_date_${DebtRfLineWindow}d`,
    string | null
  >;

/** The roof/floor card's response (GET /api/analysis/debt/roof-floor):
 *  both panels pivoted per date off the lines table's own dates —
 *  index-aligned with each other (the curve signal panel reads the
 *  SAME fetch: `lines` carries the rule columns its state composes
 *  from). The estimates rows reuse the MA-Spread shape (the same
 *  roof/floor/breached per method × window fields). */
export interface DebtRoofFloorResponse {
  lines: DebtRoofFloorLinesRow[];
  estimates: MovAveSpreadRoofFloorEstimateRow[];
}

/** Response for GET /api/analysis/debt/rsi-periods — the picked
 *  series' (curve × tenor) RSI history-rank periods under the
 *  incremental period counter at the picked pct + fill order. Same
 *  period semantics as the MA-Spread RsiRankPeriod. */
export interface DebtRsiPeriodsResponse {
  periods: RsiRankPeriod[];
  /** null only when the series has no ranks rows at all. */
  meta: RsiRankPeriodsMeta | null;
}

// ----------------------------------------------------------------------------
// US Macro (US Treasury daily par yield curve + US equity index daily bars)
//   stats.us_* family loaded by builds.us_macro from temps/us_treasury +
//   temps/us_index CSVs (downloads.macro.ustreasury / downloads.macro.us_index).
//   The treasury face is date-grain (stats.v_us_treasury_daily — one row per
//   US banking day), the index face is (code, date)-grain (stats.us_index).
//   All yields/spreads in %, spreads long−short (10Y−2Y / 10Y−3M). The index
//   set is the closed four-code set SPX / IXIC / DJI / DXY (RUT deferred — no
//   reachable source).
// ----------------------------------------------------------------------------
export interface UsTreasuryDailyRow {
  date: string;
  /** Published tenors, par yields in % (null = not published that day,
   *  e.g. us_4m only exists from 2022-10). */
  us_1m: number | null;
  us_2m: number | null;
  us_3m: number | null;
  us_4m: number | null;
  us_6m: number | null;
  us_1y: number | null;
  us_2y: number | null;
  us_3y: number | null;
  us_5y: number | null;
  us_7y: number | null;
  us_10y: number | null;
  us_20y: number | null;
  us_30y: number | null;
  /** Market-standard term spreads in % points (x100 = bp), long − short:
   *  2s10s = us_10y − us_2y (the recession watch), 3m10s = us_10y − us_3m. */
  term_spread_2s10s: number | null;
  term_spread_3m10s: number | null;
}

export interface UsTreasuryDailyResponse {
  dates: string[];
  rows: UsTreasuryDailyRow[];
  minDate: string;
  maxDate: string;
}

export interface UsIndexDailyRow {
  date: string;
  /** Closed set: "SPX" (S&P 500), "IXIC" (NASDAQ Composite), "DJI" (Dow), "DXY" (US Dollar Index, ICE-formula reconstruction). */
  code: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  /** Change vs the previous trading-day close — computed in builds.us_macro. */
  change: number | null;
  /** Percentage change vs the previous close, in %. */
  change_pct: number | null;
  /** Composite volume as published by the source (null when absent). */
  volume: number | null;
}

export interface UsIndexDailyResponse {
  rows: UsIndexDailyRow[];
}

// ----------------------------------------------------------------------------
// US overnight rates (stats.v_us_short_rate_daily — the date-grain face of
//   stats.us_short_rate): SOFR (the NY Fed secured overnight financing rate —
//   the market overnight benchmark) + its published percentiles + USD-bn
//   volume, beside IORB (the Fed's administered interest-on-reserve-balances
//   rate, a policy STEP constant between FOMC moves), plus the derived
//   SOFR−IORB spread. All rates in %; SOFR history from 2018-04-03, IORB
//   from 2021-07-29 (null before).
// ----------------------------------------------------------------------------
export interface UsShortRateDailyRow {
  date: string;
  /** SOFR in % (null = not yet published — lands T+1 ~08:00 ET). */
  sofr: number | null;
  /** SOFR volume-weighted price percentiles in % (NY Fed publication). */
  sofr_p1: number | null;
  sofr_p25: number | null;
  sofr_p75: number | null;
  sofr_p99: number | null;
  /** SOFR daily transaction volume, USD billions. */
  sofr_volume_bn: number | null;
  /** IORB in % — the administered policy rate (step line; null before 2021-07-29). */
  iorb: number | null;
  /** SOFR − IORB in % points — computed in builds.us_macro (corridor stress read). */
  sofr_iorb_spread: number | null;
}

export interface UsShortRateDailyResponse {
  dates: string[];
  rows: UsShortRateDailyRow[];
  minDate: string;
  maxDate: string;
}

// ----------------------------------------------------------------------------
// PBoC monthly statistics (stats.v_pboc_monthly — the month-end grain face
//   of stats.pboc_monthly_identity + the five stats.pboc_* satellites), the
//   Macro page CN region's monthly panels' payload: one row per calendar
//   month-end from 2020-01, loaded by builds.pboc_stats from the PBoC
//   调查统计司 tables (downloads.macro.pboc.stats). Units are fixed per
//   column family — never convert client-side:
//   · afre_* flow items: 社会融资规模增量, 亿元
//   · afre_stock + *_stock: 社会融资规模存量, 万亿元; *_growth_pct: %
//   · reserve_*: 官方储备资产 in 亿美元 (the *_sdr twins in 亿SDR;
//     reserve_gold_10k_oz in 万盎司)
//   · the 存款性公司概览 levels (net_foreign_assets … other_items_net):
//     亿元; m0/m1/m2_yoy_pct: % (derived in the build)
//   · overseas_*: 境外机构和个人持有境内人民币金融资产, 亿元
//   A column is null where its table has no value for the month.
// ----------------------------------------------------------------------------
/** The numeric columns of one stats.v_pboc_monthly row, in the view's
 *  order — the API selects, transforms and types them from this one list. */
export const PBOC_MONTHLY_FIELDS = [
  // AFRE flow / increment — stored in yuan (元; the PBoC publishes 亿元)
  "afre_flow",
  "afre_rmb_loans",
  "afre_fx_loans",
  "afre_entrusted_loans",
  "afre_trust_loans",
  "afre_undiscounted_ba",
  "afre_corporate_bonds",
  "afre_government_bonds",
  "afre_equity_financing",
  "afre_abs",
  "afre_loans_written_off",
  // AFRE stock — stored in yuan (元; the PBoC publishes 万亿元) + the published YoY growth (%)
  "afre_stock",
  "afre_stock_growth_pct",
  "afre_rmb_loans_stock",
  "afre_rmb_loans_growth_pct",
  "afre_fx_loans_stock",
  "afre_fx_loans_growth_pct",
  "afre_entrusted_loans_stock",
  "afre_entrusted_loans_growth_pct",
  "afre_trust_loans_stock",
  "afre_trust_loans_growth_pct",
  "afre_undiscounted_ba_stock",
  "afre_undiscounted_ba_growth_pct",
  "afre_corporate_bonds_stock",
  "afre_corporate_bonds_growth_pct",
  "afre_government_bonds_stock",
  "afre_government_bonds_growth_pct",
  "afre_equity_financing_stock",
  "afre_equity_financing_growth_pct",
  "afre_abs_stock",
  "afre_abs_growth_pct",
  "afre_loans_written_off_stock",
  "afre_loans_written_off_growth_pct",
  // official reserve assets (亿美元 / 亿SDR / 万盎司)
  "reserve_fx",
  "reserve_fx_sdr",
  "reserve_imf_position",
  "reserve_imf_position_sdr",
  "reserve_sdr_holdings",
  "reserve_sdr_holdings_sdr",
  "reserve_gold",
  "reserve_gold_sdr",
  "reserve_gold_10k_oz",
  "reserve_other",
  "reserve_other_sdr",
  "reserve_total",
  "reserve_total_sdr",
  // depository corporations survey (stored in yuan; % growth)
  "net_foreign_assets",
  "domestic_credit",
  "claims_on_government",
  "claims_on_nonfin_sectors",
  "claims_on_other_fin_sectors",
  "m2",
  "m1",
  "m0",
  "corporate_demand_deposits",
  "demand_deposits",
  "payment_provisions",
  "quasi_money",
  "corporate_time_deposits",
  "time_deposits",
  "personal_deposits",
  "other_deposits",
  "deposits_excluded_m2",
  "bonds",
  "paid_in_capital",
  "other_items_net",
  "m0_yoy_pct",
  "m1_yoy_pct",
  "m2_yoy_pct",
  // the PBoC's comparable-caliber M1 appendix (2024 only)
  "m1_comparable_balance",
  "m1_comparable_yoy_pct",
  // overseas RMB asset holdings (stored in yuan; the PBoC publishes 亿元)
  "overseas_equities",
  "overseas_bonds",
  "overseas_loans",
  "overseas_deposits",
  "overseas_total",
] as const;

export type PbocMonthlyField = (typeof PBOC_MONTHLY_FIELDS)[number];

export type PbocMonthlyRow = { date: string } & Record<PbocMonthlyField, number | null>;

export interface PbocMonthlyResponse {
  dates: string[];
  rows: PbocMonthlyRow[];
  minDate: string;
  maxDate: string;
}

// ----------------------------------------------------------------------------
// Macro (daily bars by asset class — precious metals: SGE Au99.99/Ag99.99
// spot + COMEX GC/SI main continuous; energy: NYMEX NG/CL main continuous;
// crypto: Binance-mirror BTC/ETH)
//   Daily bars per instrument: one row per (code, date) from
//   stats.v_macro_daily (macro_identity + macro_basic_stats), loaded by
//   builds.macro from temps/gold_silver/*.csv (downloads.macro.gold_silver).
//   Units are per-instrument (macro_identity.unit): Au99.99 CNY/克,
//   Ag99.99 CNY/kg, GC/SI USD/ozt, NG USD/MMBtu, CL USD/bbl, BTC/ETH USD
//   — never convert client-side.
// ----------------------------------------------------------------------------
export interface MacroDailyRow {
  date: string;
  code: string;
  name: string;
  /** static.label_dim 'macro_type' decode of macro_type
   *  (0 gold / 1 silver / 2 nat_gas / 3 crude_oil / 4 btc / 5 eth). */
  type_label: string;
  /** static.label_dim 'asset_class' decode of asset_class
   *  (0 precious_metal / 1 energy / 2 crypto). */
  class_label: string;
  unit: string;
  /** Data source slug ("sge" | "sina" | "binance"). */
  source: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  /** vs the instrument's previous trading-day close (computed in builds.macro). */
  change: number | null;
  change_pct: number | null;
  /** Binance klines carry real volume; sina rows ~0 and SGE spot bars null. */
  volume: number | null;
}

export interface MacroDailyResponse {
  /** Unique sorted trading dates across the returned rows. */
  dates: string[];
  rows: MacroDailyRow[];
  minDate: string;
  maxDate: string;
}

// ----------------------------------------------------------------------------
// PBoC Open Market Announcements (stats.pboc_oma)
//   High-level policy notices (公开市场业务公告) — NOT daily transaction
//   announcements. Loaded from temps/pboc_oma_news/oma_combined.csv by
//   the builds/bond pipeline. Composite PK (date, title); no FK to
//   debt_identity since announcements may occur on non-trading days.
// ----------------------------------------------------------------------------
export type PbocOmaType =
  | "primary_dealer"
  | "central_bank_bill"
  | "overnight_reverse_repo"
  | "outright_repo"
  | "interest_rate"
  | "mlf"
  | "tool_introduction"
  | "other";

export interface PbocOmaRow {
  date: string;
  title: string;
  type: string;
  content: string;
  detail_url: string;
  /** Pipe-separated matched keywords (e.g. "隔夜逆回购|一级交易商"). */
  keywords: string;
  serial_year: string;
  serial_no: string;
  detail_slug: string;
}

export interface PbocOmaResponse {
  rows: PbocOmaRow[];
}

// ----------------------------------------------------------------------------
// SZSE Options (options_combined.csv)
// ----------------------------------------------------------------------------
export type OptionType = "CALL" | "PUT";

export interface OptionsRow {
  date: string;
  contract_code: string;
  contract_name: string;
  underlying_code: string;
  underlying_name: string;
  option_type: OptionType;
  expiry_month: string;
  expiry_date: string;
  days_to_expiry: number;
  strike_price: number; // raw 厘 (ETF venues) / index points (CFFEX)
  /** Yuan per share on the ETF venues, index points on CFFEX — the same
   *  per-unit basis as strike_price / underlying_close after PRICE_SCALE. */
  settle: number;
  underlying_close: number; // 厘
  moneyness_ratio: number;
  open_interest: number;
  volume: number;
  implied_vol: number | null;
  delta: number | null;
  theta: number | null;
  gamma: number | null;
  vega: number | null;
  rho: number | null;
}

export interface OptionsUnderlying {
  code: string;
  name: string;
}

export interface OptionsCombinedResponse {
  dates: string[];
  underlying_code: string;
  rows: OptionsRow[];
}

// ----------------------------------------------------------------------------
//  Per-plot responses — each Options Analysis plot fetches its own SQL
//  aggregate instead of the full-history /combined blob (one plot, one
//  query; CFFEX underlyings ship ~200MB through /combined).
// ----------------------------------------------------------------------------

/** Distinct trading dates + volume counters for one underlying/venue. */
export interface OptionsDatesResponse {
  underlying_code: string;
  dates: string[];
  /** Total quote rows (contract-days) across the whole history. */
  row_count: number;
  /** Distinct contract codes ever quoted. */
  contract_count: number;
}

/** Quote rows for one or more specific trading dates (single small
 *  per-date query — the (underlying_code, date) index drives each date).
 *  Feeds the wall / smile / greeks panels and the StatTable snapshot
 *  columns (batched: one round trip for all 4 derived dates). */
export interface OptionsSnapshotRowsResponse {
  underlying_code: string;
  rows: OptionsRow[];
}

/** History-wide display meta for the wall panel (unified strike /
 *  expiry-month axes) — fetched once per underlying/venue, not per date. */
export interface OptionsSnapshotAxesResponse {
  underlying_code: string;
  /** Distinct strike_price values across the underlying's full history. */
  strikes: number[];
  /** Distinct expiry_month labels across the full history (e.g. "10月"). */
  expiry_months: string[];
  /** Latest trading date in the scope (client cache version anchor). */
  latest_date: string;
}

/** Per (date × real expiry) smile-anchor aggregate for the skew chronology
 *  panel — the nearest-|x| anchors the panel used to recompute in-browser
 *  from the full-history /combined blob (~200MB JSON on the biggest CFFEX
 *  underlying; ~10k rows here instead). Row validity mirrors the panel's
 *  old filter (0 < IV < 5, delta present, strike > 0, close > 0). IVs are
 *  in vol points (fraction × 100); spot is the RAW underlying close (ETF
 *  venues store 厘 — the panel applies PRICE_SCALE; CFFEX is native). */
export interface SkewDailyRow {
  date: string;
  expiry_date: string;
  /** MIN(days_to_expiry) over the group's valid rows. */
  dte: number;
  /** Underlying close on the date (raw venue scale, null when absent). */
  spot: number | null;
  /** IV of the row nearest |moneyness_ratio − 1| (null → last resort). */
  atm_iv: number | null;
  /** IV of the CALL row nearest |delta − 0.25| within (0, 0.5). */
  call25_iv: number | null;
  /** IV of the PUT row nearest |delta + 0.25| within (−0.5, 0). */
  put25_iv: number | null;
  call10_iv: number | null;
  put10_iv: number | null;
}

export interface OptionsSkewDailyResponse {
  underlying_code: string;
  rows: SkewDailyRow[];
}

/** Per (date × expiry) call/put open interest + per-date spot close. */
export interface OptionsOiDailyResponse {
  underlying_code: string;
  daily: Array<{
    date: string;
    expiry_date: string;
    call_oi: number;
    put_oi: number;
  }>;
  spot: Array<{ date: string; close: number | null }>;
}

/** Per (date × expiry × strike) call/put open interest cells for the OI
 *  bands chart, restricted to the requested expiry dates. */
export interface OptionsOiCellsResponse {
  underlying_code: string;
  cells: Array<{
    date: string;
    expiry_date: string;
    strike_price: number;
    call_oi: number;
    put_oi: number;
  }>;
}

/** Per-contract final open interest (last session ≤ its expiry) — the
 *  expiry markers. Per-expiry lifetime totals (the cohort list) are
 *  derived client-side from /oi-daily's per (date × expiry) rows instead
 *  of a second full-history SQL aggregation. */
export interface OptionsExpiryMetaResponse {
  underlying_code: string;
  markers: Array<{
    contract_code: string;
    contract_name: string;
    option_type: OptionType;
    expiry_date: string;
    last_date: string;
    open_interest: number;
  }>;
}

/**
 * Server-computed oi_moneyness skew series — the exact semantics of the
 * former in-browser computeDailySkewSeries (IV-valid filter 0<IV<5, OI
 * weight floored at 1, real-expiry month groups with MIN(expiry_date)
 * boundary, OTM shares over all active rows), aggregated in SQL.
 * e_m = Σ(OI·K)/Σ(OI)/S (raw units — identical to the browser ratio);
 * null when the date/group has <3 valid rows or no spot. `spot.close`
 * carries the raw underlying close (null when the loader stored 0).
 */
export interface OptionsMoneynessSeriesResponse {
  underlying_code: string;
  spot: Array<{ date: string; close: number | null }>;
  groups: Array<{
    date: string;
    /** Expiry month group (YYYY-MM-01). */
    expiry_month: string;
    /** Real expiry boundary of the group (MIN over its valid rows). */
    expiry_date: string;
    /** Count of IV-valid rows in the group on the date. */
    n_valid: number;
    /** OI-weighted mean moneyness E[M] (null when invalid). */
    e_m: number | null;
    /** Σ(w·K) over the group's valid rows (w = GREATEST(OI, 1), raw units) —
     * with `wsum` reconstructs the date-level aggregate E[M]. */
    wsum_k: number;
    /** Σ(w) over the group's valid rows. */
    wsum: number;
    /** OTM OI shares over the group's ALL active rows (null side = no OI). */
    call_oi: number;
    put_oi: number;
    call_otm_oi: number;
    put_otm_oi: number;
  }>;
}

/** Lifecycle state of a zone wall (analysis.options_walls.state). */
export type OptionsWallState = "ACTIVE" | "ERODED" | "BREACHED";

/** One row of analysis.options_walls — wall_type='zone' only (the legacy
 *  80pct / large_num wall types were removed from the backend). Price
 *  columns wall_low/high/center are in RAW strike units; wall_strike is
 *  the legacy center / 10000. */
export interface OptionsWallRow {
  date: string;
  option_type: OptionType;
  underlying_code: string;
  expiry_date: string;
  wall_type: "zone";
  wall_strike: number | null;
  wall_oi: number | null;
  wall_low: number | null;
  wall_high: number | null;
  wall_center: number | null;
  /** zone OI / total chain OI (call+put), 0..1 */
  mass_share: number | null;
  /** signed away-from-spot distance of the center, % of spot */
  gap_pct: number | null;
  days_persisted: number | null;
  state: OptionsWallState | null;
  strength_score: number | null;
}

export interface OptionsWallsResponse {
  underlying_code: string;
  rows: OptionsWallRow[];
}

/** Data-source selector for analysis.options_skewness_stats rows. */
export type SkewType =
  | "oi_moneyness"
  | "iv_smile"
  | "greek_delta"
  | "greek_gamma"
  | "greek_vega";

export const SKEW_TYPES: SkewType[] = [
  "oi_moneyness",
  "iv_smile",
  "greek_delta",
  "greek_gamma",
  "greek_vega",
];

/** Daily raw skewness series per (date, expiry month) from the DB. */
export interface SkewnessSeriesRow {
  date: string;
  expiry_month: string;
  /** Latest exact expiry date in the month group (shade boundary). */
  expiry_date: string | null;
  /** Daily raw skewness (CALL/PUT averaged). NULL when not stored. */
  skewness: number | null;
}

export interface SkewnessSeriesResponse {
  underlying_code: string;
  rows: SkewnessSeriesRow[];
}

/** Per-expiry OI stats per (date, expiry month) from the dedicated
 *  per-real-expiry table analysis.options_oi_stats (expiry months with
 *  several expiries — CFFEX weeklies — aggregate via SUM / MAX; the
 *  CALL/PUT duplicated rows are deduped server-side). */
export interface OptionsOiStatsRow {
  date: string;
  expiry_month: string;
  /** Latest exact expiry date in the month group (null when absent). */
  expiry_date: string | null;
  /** Calls+puts OI of the expiry group on the date (contracts). */
  oi_total: number | null;
  /** OI change vs 5 / 20 trading sessions earlier (contracts; NULL when
   *  the group had no row at the offset session). */
  oi_delta_5d: number | null;
  oi_delta_20d: number | null;
  /** Max OI over the trailing 20 sessions incl. the date (contracts). */
  oi_max_20d: number | null;
}

export interface OptionsOiStatsResponse {
  underlying_code: string;
  rows: OptionsOiStatsRow[];
}

/** Options-implied OI-MASS CORRIDOR band per (date) from
 *  analysis.options_bands v2: the bounded region = strikes enclosing the
 *  central 80% of pooled chain OI (corridor_low/high = OI-CDF P10/P90),
 *  spot's position in the mass, a validated direction lean, and
 *  prior-session corridor events. Evidence (2020-2026): close <= P10 =
 *  90% up next 5 sessions (mean +4.5%); close >= P90 = 89% down
 *  (-3.3%); skew flags alone carry no edge (context only). */
export interface OptionsBandsRow {
  date: string;
  underlying_close: number | null;
  /** OI-CDF P10 / P90 strikes, raw units (same scale as
   *  underlying_close — SSE/SZSE ETF venues store 厘: divide by 1000
   *  for yuan, like spot). */
  corridor_low: number | null;
  corridor_high: number | null;
  oi_total: number | null;
  /** OI share at strikes <= spot, [0,1]: <=0.25 = snap-back-up zone. */
  spot_pct: number | null;
  gap_low_pct: number | null;
  gap_high_pct: number | null;
  pos_state: "BELOW" | "INSIDE" | "ABOVE" | null;
  lean: "UP" | "DOWN" | "NEUTRAL" | null;
  /** Fresh corridor cross vs the PRIOR session's corridor. */
  event: "NONE" | "EXIT_LOW" | "EXIT_HIGH" | "REENTER" | null;
  /** Distinct strikes present beyond the chain's max/min strike of 40
   *  sessions earlier — fresh exchange listing expansion as the
   *  underlying moves (null when the 40-session window is incomplete). */
  new_hi_40d: number | null;
  new_lo_40d: number | null;
  /** Edge-significance amplifier: a breached/approached corridor edge
   *  (upper: lean DOWN / EXIT_HIGH; lower: lean UP / EXIT_LOW) whose OWN
   *  side just expanded by >= 2 new strikes in the trailing 40 sessions
   *  — a breach into freshly-listed price territory, not routine
   *  corridor noise (null = window incomplete / not computed). */
  edge_sig: "NONE" | "UP" | "DOWN" | "BOTH" | null;
  n_expiries: number | null;
  /** CONTEXT ONLY (no standalone edge): every expiry group's E[M] > 1 /
   *  < 1 — whole OI mass overhead / underfoot. */
  skew_all_above: 0 | 1 | null;
  skew_all_below: 0 | 1 | null;
  min_em: number | null;
  mean_em: number | null;
  /** 5-session IV expected move in % of spot (NULL when the source chain
   *  ATM IV is below the plausibility floor — a chain whose ATM IV cannot
   *  be solved; the ETF greeks premium scale that once put every ETF chain
   *  there was fixed at the source on 2026-12-09). */
  em5_pct: number | null;
  ret5_pct: number | null;
  exhausted_5d: 0 | 1 | null;
}

export interface OptionsBandsResponse {
  underlying_code: string;
  rows: OptionsBandsRow[];
}

export interface IvSkewRow {
  date: string;
  expiry_month: string;
  /** Latest exact expiry date in the month group (null when absent). */
  expiry_date: string | null;
  atm_iv: number | null;
  iv_call25: number | null;
  iv_put25: number | null;
  risk_reversal_25d: number | null;
  put_skew_25d: number | null;
  call_skew_25d: number | null;
  /** Deeper |delta|=0.10 wing (null when the strike grid has no near-target contract). */
  iv_call10: number | null;
  iv_put10: number | null;
  risk_reversal_10d: number | null;
  smile_skewness: number | null;
  rr25_ma5: number | null;
  rr25_ma20: number | null;
  rr25_ma60: number | null;
  /** Whole-period (expanding) correlation of rr25 MA vs spot MA. */
  corr_rr25_ma5_vs_spot_ma5: number | null;
  corr_rr25_ma20_vs_spot_ma20: number | null;
  corr_rr25_ma60_vs_spot_ma60: number | null;
}

export interface IvSkewResponse {
  underlying_code: string;
  rows: IvSkewRow[];
}

export interface VolIndexRow {
  date: string;
  underlying_code: string;
  /** Expiry with T <= 30d used in the constant-maturity bracket (null on fallback). */
  near_expiry_date: string | null;
  /** Expiry with T > 30d used in the bracket (null on single-expiry fallback). */
  far_expiry_date: string | null;
  dte_near: number | null;
  dte_far: number | null;
  var_near: number | null;
  var_far: number | null;
  variance_30d: number | null;
  /** 100 * sqrt(variance_30d) — vol points, comparable to VIX. */
  vol_index_30d: number | null;
}

export interface VolIndexResponse {
  /** null when the request was for ALL underlyings. */
  underlying_code: string | null;
  rows: VolIndexRow[];
}

/** Stride-sampled rolling correlation between the 30d model-free vol
 *  index and the underlying spot close (one row every 20th trading
 *  session; windows count only joint-valid daily log-change pairs). */
export interface VolIndexCorrRow {
  date: string;
  underlying_code: string;
  /** Pearson corr of daily spot log-return vs vol-index log-change over
   *  the trailing 20 sessions (null until 20 joint-valid pairs). */
  corr_20d: number | null;
  /** Same over the trailing 60 sessions. */
  corr_60d: number | null;
  /** Same over the trailing 252 sessions. */
  corr_252d: number | null;
}

export interface VolIndexCorrResponse {
  /** null when the request was for ALL underlyings. */
  underlying_code: string | null;
  rows: VolIndexCorrRow[];
}

/** One row of analysis.options_vol_index_stats — the VIX statistical guide
 *  (2026-12-09): the normalized statistics of the 30d model-free vol index
 *  (the "VIX") of one underlying on one session. Every column at date t
 *  depends on rows <= t only. */
export interface VolIndexStatsRow {
  date: string;
  underlying_code: string;
  /** 100 * sqrt(variance_90d) — the constant-90d "VIX3M" twin, vol points. */
  vol_index_90d: number | null;
  /** Expiry with T <= 90d used in the constant-maturity bracket. */
  dte_near_90d: number | null;
  /** Expiry with T > 90d used in the bracket (equal to dte_near on a
   *  single-expiry fallback). */
  dte_far_90d: number | null;
  /** vol_index_30d / vol_index_90d — the term-structure ratio (< 1
   *  contango, > 1 backwardation). */
  term_ratio_30_90: number | null;
  /** 20-session realized vol of the spot close (std of log returns x
   *  sqrt(252) x 100), vol points. */
  rv_20: number | null;
  /** vol_index_30d - rv_20 — the volatility risk premium, vol points. */
  vrp_20: number | null;
  /** (VIX - rolling 20-session mean) / rolling std, today included. */
  vol_z_20: number | null;
  /** Same over 60 sessions. */
  vol_z_60: number | null;
  /** Share of the PRIOR 252 sessions whose VIX sat below today's (0..1);
   *  null until the window is full (SSE ETFs are younger than a year). */
  vol_pct_rank_252: number | null;
}

export interface VolIndexStatsResponse {
  /** null when the request was for ALL underlyings. */
  underlying_code: string | null;
  rows: VolIndexStatsRow[];
}

/** One row of analysis.options_wall_gex_stats — the options-walls
 *  statistical guide (2026-12-09): the daily call / put open-interest wall
 *  and gamma-exposure reading of one underlying. Prices (spot, strikes) are
 *  in the RAW strike scale — CFFEX index points, ETF venues the x1000 厘
 *  scale (divide by PRICE_SCALE for yuan). */
export interface WallGexStatsRow {
  date: string;
  underlying_code: string;
  spot: number | null;
  /** Near-term (<= 45 DTE) strike holding the largest call OI. */
  call_wall_strike: number | null;
  call_wall_oi: number | null;
  /** Near-term strike holding the largest put OI. */
  put_wall_strike: number | null;
  put_wall_oi: number | null;
  /** (call_wall_strike - spot) / spot x 100 — negative once spot closed
   *  above the wall. */
  call_wall_dist_pct: number | null;
  /** (spot - put_wall_strike) / spot x 100 — negative once breached. */
  put_wall_dist_pct: number | null;
  /** The wall strike's OI minus its value at the SAME strike on the
   *  previous session (null when the strike had no near-term contract then). */
  call_wall_oi_delta_1d: number | null;
  call_wall_oi_chg_pct_1d: number | null;
  put_wall_oi_delta_1d: number | null;
  put_wall_oi_chg_pct_1d: number | null;
  /** Whole chain: Σ open_interest x gamma x contract multiplier x spot
   *  (puts negative). Underlying value of delta change per 1-unit spot
   *  move; per 1% move = net_gex x spot x 0.01. */
  net_gex: number | null;
  call_gex: number | null;
  put_gex: number | null;
  /** Strike with the largest |net GEX| over the whole chain — the gamma pin. */
  gamma_wall_strike: number | null;
  gamma_wall_gex: number | null;
  /** (gamma_wall_strike - spot) / spot x 100 (signed). */
  gamma_wall_dist_pct: number | null;
  n_strikes_45d: number | null;
}

export interface WallGexStatsResponse {
  /** null when the request was for ALL underlyings. */
  underlying_code: string | null;
  rows: WallGexStatsRow[];
}

/** One strike of analysis.options_strike_oi_gex — the per-strike profile of
 *  one underlying on one session (the options-walls guide, 2026-12-09):
 *  near-term (<= 45 DTE) call / put / net open interest with the
 *  same-strike previous-session change, and the whole-chain GEX.
 *  strike_price is in the RAW strike scale. */
export interface StrikeProfileRow {
  date: string;
  underlying_code: string;
  strike_price: number;
  /** NULL when the strike has no near-term contract on the date. */
  call_oi_45d: number | null;
  put_oi_45d: number | null;
  net_oi_45d: number | null;
  call_oi_45d_delta_1d: number | null;
  put_oi_45d_delta_1d: number | null;
  net_oi_45d_delta_1d: number | null;
  /** NULL when no contract of the strike solved an IV. */
  call_gex: number | null;
  put_gex: number | null;
  net_gex: number | null;
}

export interface StrikeProfileResponse {
  underlying_code: string | null;
  /** The session whose rows are served — the requested date when written,
   *  else the newest written session at or before it (the pipeline writes
   *  settled sessions only; SSE's settle publishes with a one-day lag). */
  date: string | null;
  /** The date the request asked for (equal to `date` when not clamped). */
  requested_date: string | null;
  rows: StrikeProfileRow[];
}

export interface EtfOhlcvResponse {
  dates: string[];
  code: string;
  rows: Array<{
    date: string;
    // null on non-trading dates (CN holidays for A-share indices) — the
    // chart renders them as gaps, never as zero-price candles
    open: number | null;
    high: number | null;
    low: number | null;
    close: number | null;
    volume: number | null;
  }>;
}

// ----------------------------------------------------------------------------
// ETF + Margin (etf_margin_combined.csv)
// ----------------------------------------------------------------------------
export interface EtfMarginRow {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  /** Implied earnings per share (yuan) = close / pe (harmonic-weighted
   *  constituent PE). Null when pe is null or close is null. */
  eps: number | null;
  prev_close: number;
  adj_open: number | null;
  adj_high: number | null;
  adj_low: number | null;
  adj_close: number | null;
  adj_prev_close: number | null;
  /** 1 when a corporate action (dividend/split) was detected on this day. */
  is_split_event_day: number;
  /** 'dividend' | 'split_or_conv' | '' | null — type of corp-action event. */
  action_type: string | null;
  /** Per-share dividend amount (negative = price drop). Null when no event. */
  implied_dividend_per_share: number | null;
  /** Cumulative split/adjustment factor (1.0 = no adjustment). */
  cum_split_factor: number | null;
  /** Dividend price estimation curve value in RAW price units (CNY), from
   *  analysis.dividend_est — cum-dividend fair-value line anchored
   *  on each ex-date's post-drop close. Null before the code's first
   *  ex-dividend date (non-payers have no rows). The chart converts it to
   *  adjusted space (× adj_close/close) to overlay the adjusted OHLC. */
  div_est_price: number | null;
  /** Next ex-dividend date bounding the curve's current segment; null on
   *  the open tail (no next ex-date yet). */
  seg_end_date: string | null;
  /** Per-share dividend going ex on seg_end_date; null on the open tail. */
  seg_next_div: number | null;
  trading_shares: number;
  trading_amount: number;
  /** 融资余额 (cash borrow balance, yuan). Null when no margin data. */
  rz_balance: number | null;
  rq_balance_qty: number | null;
  /** 融券余额金额 (sec borrow balance in yuan). Null when no margin data. */
  rq_balance_amt: number | null;
  total_balance: number | null;
}

export interface EtfBundle {
  code: string;
  name: string;
  is_bond: boolean;
  rows: EtfMarginRow[];
  sector_id: string;
  sector_label: string;
  industry_id: string;
  industry_label: string;
  /** Primary tracking index code (e.g. "000300" for 沪深300). Empty when no mapping exists. */
  index_code: string;
  /** Primary tracking index name (Chinese, e.g. "沪深300"). Empty when no mapping exists. */
  index_name: string;
}

/** L2 industry group — a flat list of ETFs sharing the same L2 classification. */
export interface ThemeGroup {
  slug: string;
  label: string;
  sector_id: string;
  sector_label: string;
  etfs: Array<{ code: string; name: string }>;
}

/** L2 industry node within a sector (used by the two-level selector). */
export interface IndustryNode {
  industry_id: string;
  industry_label: string;
  industry_slug: string;
  count: number;
  items: Array<{ code: string; name: string; is_dummy?: boolean }>;
}

/** L1 sector node — top level of the two-level selector. */
export interface SectorNode {
  sector_id: string;
  sector_label: string;
  count: number;
  industries: IndustryNode[];
}

// ----------------------------------------------------------------------------
// Parallel strategy classification (RIGHT column of the two-column selector).
// A security carries BOTH an industry classification (sector → industry, LEFT
// column) AND a strategy classification (sector → industry, RIGHT column) —
// BOTH use the same (sector_id, industry_id) column pair on sec_classification.
// is_industry_not_strategy on sec_classification determines which is PRIMARY:
//   TRUE  → sector_id/industry_id hold the INDUSTRY classification
//           (FIN/BANKS, TECH/SEMI, …). These rows feed the LEFT column tree.
//   FALSE → sector_id/industry_id hold the STRATEGY classification
//           (BROAD/BROAD_CSI, DIV/DIV_SOE, …). These rows feed the RIGHT
//           column tree.
// There is NO separate strategy_id/theme_id column — strategy IS a sector and
// a theme IS an industry in the unified column model. The RIGHT column tree
// therefore has the SAME shape as the LEFT column tree (SectorNode), just
// filtered to is_industry_not_strategy=FALSE rows.
// ----------------------------------------------------------------------------

/** L2 industry node within a strategy (RIGHT column). Same shape as
 *  IndustryNode — strategy rows reuse the (sector_id, industry_id) columns. */
export type ThemeNode = IndustryNode;

/** L1 strategy node — top of the parallel strategy selector (RIGHT column).
 *  Same shape as SectorNode — the only difference is the row filter
 *  (is_industry_not_strategy=FALSE). */
export type StrategyNode = SectorNode;

export interface EtfMarginCombinedResponse {
  theme_slug: string;
  sector_id: string;
  industry_id: string;
  dates: string[];
  etfs: EtfBundle[];
  total_etfs: number;
  total_pages: number;
  page: number;
  page_size: number;
}

// ----------------------------------------------------------------------------
// Index (v_index_daily view)
// ----------------------------------------------------------------------------
export interface IndexDailyRow {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  trading_shares: number | null;
  trading_amount: number | null;
  change_pct: number | null;
  pe: number | null;
  cons_number: number | null;
  ma5: number | null;
  ma20: number | null;
  ma60: number | null;
  ma120: number | null;
  ma252: number | null;
  /** TRUE when 5-minute intraday bars exist for this (date, code). */
  has_intraday_5mins: boolean;
}

export interface IndexInfo {
  code: string;
  name: string;
  n_days: number;
  first_date: string;
  last_date: string;
}

export interface IndexDailyResponse {
  code: string;
  name: string;
  dates: string[];
  rows: IndexDailyRow[];
}

/**
 * One (sector_id, industry_id) classification tag for an index.
 * Mirrors a row in stats.sec_index_tags. An index may carry multiple tags,
 * enabling multi-faceted browsing (e.g. "央企红利" is both DIV/DIV_SOE and
 * BROAD/BROAD_SOE). The PRIMARY tag matches the index's sector_id/industry_id
 * fields on sec_classification and is conventionally the first entry.
 */
export interface IndexTag {
  sector_id: string;
  industry_id: string;
}

/** One index with its daily baseline rows (used in the combined response). */
export interface IndexBundle {
  code: string;
  name: string;
  /** L1 classification id. When is_industry_not_strategy=TRUE: industry
   *  sector (FIN, TECH, …). When FALSE: strategy id (BROAD, DIV, …). */
  sector_id: string;
  sector_label: string;
  /** L2 classification id. When is_industry_not_strategy=TRUE: industry
   *  id (BANKS, SEMI, …). When FALSE: theme id (BROAD_CSI, DIV_SOE, …). */
  industry_id: string;
  industry_label: string;
  /** TRUE → sector_id/industry_id hold INDUSTRY (LEFT column).
   *  FALSE → they hold STRATEGY (RIGHT column). */
  is_industry_not_strategy: boolean;
  /** TRUE for synthetic industry dummy indices (no OHLC data). */
  is_dummy?: boolean;
  /** All classification tags for this index (primary first). Empty/absent
   *  when the index only carries the single (sector_id, industry_id) pair. */
  tags?: IndexTag[];
  rows: IndexDailyRow[];
}

/** Paginated response for the index two-level selector page. */
export interface IndexCombinedResponse {
  sector_id: string;
  industry_id: string;
  dates: string[];
  indices: IndexBundle[];
  total_indices: number;
  total_pages: number;
  page: number;
  page_size: number;
}

/** One 5-minute intraday OHLC bar. */
export interface IndexIntraday5minRow {
  time: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  change: number | null;
  change_pct: number | null;
}

export interface IndexIntraday5minResponse {
  code: string;
  date: string;
  name: string;
  bars: IndexIntraday5minRow[];
}

// ----------------------------------------------------------------------------
// Security Composition (sec_composition + sec_classification)
// ----------------------------------------------------------------------------
export interface SecCompositionHolding {
  stock_code: string;
  stock_name: string;
  weight_pct: number;
  industry: string;
  sector_id: string;
  sector_label: string;
}

export interface SecCompositionResponse {
  code: string;
  snapshot_date: string;
  /** Calendar quarter of the chosen snapshot ("2026Q2"). Populated whenever
   *  holdings exist (also for the no-date latest-snapshot path). */
  quarter?: string;
  /** All holdings (from sec_composition — full composition when available). */
  holdings: SecCompositionHolding[];
  /** Source:
   *   "full"  = all ETF holdings available,
   *   "index" = ETF had no holdings; fell back to the tracking index's
   *             composition (see `index_source`). */
  source: "full" | "index";
  /** Populated only when `source === "index"` — identifies the tracking
   *  index whose composition is being shown as a fallback. */
  index_source?: {
    code: string;
    name: string;
  };
}

// ----------------------------------------------------------------------------
// Quarterly composition (per-season industry aggregation) — used by the ETF
// Holdings analysis page's 100% stacked bar chart. One entry per calendar
// quarter that HAS a snapshot (no carry-forward: quarters without data are
// absent). Weights are aggregated per industry via sec_classification.
// ----------------------------------------------------------------------------
/** One industry's aggregated weight within a quarterly snapshot. */
export interface QuarterlyIndustryWeight {
  industry: string;
  /** Industry id from sec_classification (type='stock') — shared taxonomy
   *  with index classifications; '' when the industry is 未分类/OTHER.
   *  Used to drill into per-industry stats (industry_basic_stats etc.). */
  industry_id: string;
  sector_id: string;
  sector_label: string;
  /** Sum of raw weight_pct across the industry's holdings (≈% of NAV). */
  weight_pct: number;
  /** Number of holding rows in this industry. */
  n_holdings: number;
}

/** One quarter's composition (latest snapshot within the quarter). */
export interface QuarterlyCompositionQuarter {
  /** Quarter label, e.g. "2026Q2". */
  quarter: string;
  /** Snapshot date used for this quarter (latest within the quarter). */
  snapshot_date: string;
  /** Total holding rows in the snapshot. */
  n_holdings: number;
  /** Sum of raw weight_pct (≈100). */
  total_weight_pct: number;
  /** Industry-aggregated weights, sorted by weight desc. */
  industries: QuarterlyIndustryWeight[];
}

export interface QuarterlyCompositionResponse {
  code: string;
  /** Same semantics as SecCompositionResponse.source — "full" = ETF
   *  snapshots, "index" = tracking/raw index snapshots used as fallback. */
  source: "full" | "index";
  /** Populated only when `source === "index"`. */
  index_source?: {
    code: string;
    name: string;
  };
  /** Chronological quarters with data. */
  quarters: QuarterlyCompositionQuarter[];
}

// ----------------------------------------------------------------------------
// Sec holders — who OWNS a security: stocks' 前十大股东 and ETFs' 前十名
// 基金份额持有人, per periodic report (builds.financial_report output in
// stats.sec_holder_positions). Serves GET /api/sec-holders*.
// ----------------------------------------------------------------------------
/** label_dim 'holder_list_type' code. */
export type HolderListType = number;

/** One holder-list row (rank position on the printed list). */
export interface HolderRow {
  /** 1-based rank on the printed list. */
  rank: number;
  /** Holder name verbatim from the report. */
  holder_name: string;
  /** The report's own 股东性质 verbatim (stocks only; null elsewhere). */
  holder_nature: string | null;
  /** label_dim 'sec_owner_type' code (null = unclassified). */
  holder_type: number | null;
  /** Decoded sec_owner_type label (fund/state/individual/company/…). */
  holder_type_label: string | null;
  /** label_dim 'sec_owner_sub_type' code — the STATE-OWNED refinement
   *  selected by holder_type (state_fund/state_insurance/…; null =
   *  not state-owned / unclassified). */
  holder_sub_type: number | null;
  /** Decoded sec_owner_sub_type label (state fund / state insurance / …). */
  holder_sub_type_label: string | null;
  /** Matched registry entity id (stats.sec_holders; null = unmatched). */
  holder_id: string | null;
  /** TRUE = the security itself or its buyback account (公司本身/回购专户). */
  is_self: boolean;
  /** Holding size (股 for stocks, 份 for ETFs); null when the report omits it. */
  hold_shares: number | null;
  /** Holding ratio percent; null when the report omits it. */
  hold_ratio_pct: number | null;
  /** Owning download service (szse_stock_reports | sse_stock_holders | …). */
  source: string;
}

/** One holder list of a report (full shareholders / float / fund holders). */
export interface HolderListGroup {
  /** label_dim 'holder_list_type' code. */
  list_type: HolderListType;
  /** Decoded list label (shareholder_full / shareholder_float / fund_holder). */
  list_type_label: string | null;
  /** The list's rows in printed rank order. */
  rows: HolderRow[];
}

/** GET /api/sec-holders response — one report's holder lists. */
export interface HoldersResponse {
  code: string;
  /** The report date the rows carry (null = no data). */
  report_date: string | null;
  /** One group per holder list present on the report. */
  groups: HolderListGroup[];
}

/** One report date that carries holder rows (the date switcher feed). */
export interface HolderReportEntry {
  report_date: string;
  n_holders: number;
  /** The label_dim 'holder_list_type' codes present on that date. */
  list_types: HolderListType[];
  /** The owning download services. */
  sources: string[];
}

/** GET /api/sec-holders/reports response. */
export interface HolderReportsResponse {
  code: string;
  /** Report dates descending (newest first). */
  reports: HolderReportEntry[];
}

// ----------------------------------------------------------------------------
// Holder ENTITY — the who-HOLDS side seen from the HOLDER: a registry
// entity (stats.sec_holders) and the positions it discloses across
// securities over the report dates (stats.sec_holder_positions). The
// entity tree reuses SectorNode[] (L1 holder type → L2 holder sub type →
// the entities as items: code = holder id, name = "<n> held").
// Serves GET /api/sec-holders/entity-tree and GET /api/sec-holders/entity.
//
// A POSITION is measured by its absolute size — the holding count (股 for a
// stock, 份 for an ETF) and that count times the report-date close — never
// by the holding ratio alone: the ratio is missing wherever the report
// prints none (6,262 of 6,264 float-list rows), is a share of each
// security's OWN capital, and disagrees inside ~5% of report lists. The
// ratio stays on the row as the report's own secondary fact.
// ----------------------------------------------------------------------------
/** One position of a holder entity: a security at one report date — the
 *  holder's rows on its PRIMARY list for that report, summed. */
export interface HolderEntityPosition {
  report_date: string;
  /** Security code as stored (ETF bare, stock with exchange suffix). */
  code: string;
  /** Security short name (null = no classification row). */
  name: string | null;
  /** etf | stock (null = no classification row). */
  sec_type: "etf" | "stock" | null;
  /** label_dim 'holder_list_type' code of the position's primary list
   *  (shareholder_full / fund_holder; shareholder_float only when it is
   *  the holder's only row for that report). */
  list_type: HolderListType;
  /** Whether the report's FULL shareholder list (list_type 0) is stored for
   *  this (security, report date). A float-list position with this false is
   *  a DATA GAP — the report reached the table with its float list only
   *  (no ratio anywhere on it, a fully restricted holder absent); with this
   *  true it is a plain fact — the stored full list simply does not rank
   *  the holder, and the count is its unrestricted shares. */
  full_list_present: boolean;
  /** Printed report rows the position sums — the holder's own rows on the
   *  primary list (1 normally; 2+ when one list prints the holder twice). */
  n_rows: number;
  /** Holding size: 股 (shares) for a stock, 份 (fund units) for an ETF;
   *  null when the report prints no count. */
  hold_shares: number | null;
  /** The report's own holding ratio (% of the security's shares / units);
   *  null when the report prints none. A secondary fact — not the measure. */
  hold_ratio_pct: number | null;
  /** The security's last close on or before the report date (raw, CNY per
   *  share / unit); null = no close in the lookback window. */
  price: number | null;
  /** That close's date (the report date, or the last session before it);
   *  null together with the price. */
  price_date: string | null;
  /** hold_shares × price, in CNY — the position's value at the report
   *  date. null when the count or the price is missing (never a proxy). */
  hold_value_cny: number | null;
}

/** The registry header every holder-entity payload carries. */
export interface HolderEntityHeader {
  /** The entity's name-as-id (stats.sec_holders.holder_id). */
  holder_id: string;
  holder_name: string;
  holder_type: number | null;
  holder_type_label: string | null;
  holder_sub_type: number | null;
  holder_sub_type_label: string | null;
}

/** GET /api/sec-holders/entity response — one entity's positions. */
export interface HolderEntityResponse extends HolderEntityHeader {
  /** Distinct securities the entity holds. */
  n_securities: number;
  /** Report dates carrying a position, ascending. */
  report_dates: string[];
  /** One row per (security, report date), by security then date. */
  positions: HolderEntityPosition[];
}

// ----------------------------------------------------------------------------
// Issuer — the security's ISSUER (stats.sec_issuers joined via
// sec_classification.issuer_id): the ETF's fund manager / the stock's
// listed company. The who-ISSUES side, distinct from the holder side above
// (stats.sec_holders — who HOLDS the security).
// ----------------------------------------------------------------------------
/** GET /api/sec-issuers response — one issuer registry row. */
export interface IssuerInfo {
  issuer_id: string;
  /** Display name (short form), e.g. 南方, 华夏. */
  name: string;
  /** label_dim 'sec_owner_type' code (null = untyped source entry). */
  type: number | null;
  /** Decoded sec_owner_type label (fund_manager/broker/company/…). */
  type_label: string | null;
  /** Short-name prefixes used to match ETF names (longest alias wins). */
  aliases: string[];
  /** Full legal entity names (match the ETF CSV `管理人` column). */
  full_names: string[];
}

/** GET /api/sec-issuers response. */
export interface IssuerResponse {
  code: string;
  /** null = no issuer registered (indices; uncurated stocks). */
  issuer: IssuerInfo | null;
}

// ----------------------------------------------------------------------------
// Industry weight series — ONE industry's weight in a security's composition
// across ALL snapshot dates (roughly monthly; denser than the quarterly view).
// Used by the ETF Holdings page's Industry-changes row drill-down: the right
// y-axis of the dual-axis plot (industry mean_close on the left axis).
// ----------------------------------------------------------------------------
/** One snapshot date's weight for the requested industry. */
export interface IndustryWeightSeriesPoint {
  /** Snapshot date (YYYY-MM-DD). */
  date: string;
  /** Sum of raw weight_pct across the industry's holdings (≈% of NAV). */
  weight_pct: number;
  /** Sum of raw weight_pct across ALL holdings in this snapshot (≈100). */
  total_weight_pct: number;
}

export interface IndustryWeightSeriesResponse {
  /** The requested ETF code (echoed back). */
  code: string;
  /** The requested industry_id (echoed back). */
  industry_id: string;
  /** Display label for the industry (from index classification; may be ''). */
  industry_label: string;
  /** Same fallback semantics as QuarterlyCompositionResponse.source. */
  source: "full" | "index";
  /** Populated only when `source === "index"`. */
  index_source?: {
    code: string;
    name: string;
  };
  /** Chronological snapshot points (snapshots without the industry are
   *  absent — no carry-forward). */
  points: IndustryWeightSeriesPoint[];
}

// ----------------------------------------------------------------------------
// Linked ETFs (sec_classification type='etf', parent_index_code = index code)
// Used by the Index page's "Linked ETFs" expansion beside the
// Composition pie — shows the ETFs tracking the displayed index.
// ----------------------------------------------------------------------------
/** One ETF that tracks the requested index. */
export interface LinkedEtfRow {
  /** ETF code, bare 6-digit (e.g. "510300"). */
  code: string;
  name: string;
  /** Exchange suffix: SS | SZ | BJ | HK ("" when unknown). */
  exchange: string;
  sector_label: string;
  industry_label: string;
  /** Latest trading day with a row in stats.v_etf_margin (YYYY-MM-DD, "" if none). */
  latest_date: string;
  /** Close price on latest_date (NULL when no rows). */
  latest_close: number | null;
  /** Trading amount (成交金额, turnover) in yuan on latest_date — from
   *  v_etf_margin.trading_amount. NULL when no v_etf_margin rows. */
  latest_trading_amount: number | null;
  /** Valuation amount (NAV/AUM) stored in yuan (元) — from
   *  sec_classification.aum, populated from etf_index_map_all_*.csv
   *  (×1e8 of its 亿元). Available for ALL ETFs. The UI shows 亿 (÷1e8). */
  aum: number | null;
  /** Number of trading-day rows in stats.v_etf_margin. */
  n_days: number;
  /** Number of ETF联接基金 feeder funds targeting this ETF — from
   *  stats.sec_etf_links (COUNT by target_etf_code). Drives the unified
   *  table's expandable rows: > 0 rows expand their feeder sub-rows on
   *  click; 0 rows keep the row-click trend-chart behavior. */
  feeder_count: number;
}

export interface LinkedEtfsResponse {
  /** The requested index code (echoed back, suffix-stripped). */
  index_code: string;
  /** Display name of the requested index from stats.sec_classification
   *  (type='index'). "" when unknown — the unified table shows
   *  "index_code index_name" in its Index column. */
  index_name: string;
  etfs: LinkedEtfRow[];
  /** Aggregate ETF trading turnover (yuan) tracking this index on the latest
   *  date with an index_exts row — from stats.index_exts.total_etf_trading_amount.
   *  NULL when the index has no tracking ETF (no index_exts row). */
  total_etf_trading_amount: number | null;
  /** 5-trading-day moving average of total_etf_trading_amount (yuan) on the latest date —
   *  from stats.index_exts.total_etf_trading_amount_ma5. NULL when insufficient history. */
  total_etf_trading_amount_ma5: number | null;
  /** Latest date (YYYY-MM-DD) of the index_exts row used for total_etf_trading_amount.
   *  "" when the index has no index_exts row. */
  total_etf_trading_amount_date: string;
}

// ----------------------------------------------------------------------------
// Linked Feeder Funds — ETF联接基金 (feeder funds) whose target (master) ETF
// is the requested code. Market design: a feeder invests >=90% of NAV in ONE
// listed target ETF (same manager, same tracking index) and bridges OTC
// channels into the exchange product at NAV. Mirror of the index page's
// LinkedEtfsList (retired — now the Feeder Fund group of the unified
// LinkedEtfsFeedersTable), one hierarchy level further from the index:
//   index ← parent_index_code ← ETF ← sec_etf_links.target_etf_code ← feeder.
// Source: stats.sec_etf_links (built by builds.classification from the
// csindex etf_feeder_map_*.csv — one row per feeder family, no A/C split).
// Latest NAV + 日涨跌 come from stats.etf_basic_stats via v_etf_margin
// (builds.etf.feeder_nav — the huatai-pb fund site publishes close-only
// NAV, loaded with is_ohl_estimated=TRUE).
// ----------------------------------------------------------------------------
export interface LinkedFeederRow {
  /** OTC feeder fund code, bare 6-digit (e.g. "012761"). */
  feeder_code: string;
  feeder_name: string;
  /** TRUE when the feeder name carries 发起式 (initiator fund). */
  is_initiator: boolean;
  /** Target ETF Chinese name. */
  target_etf_name: string;
  /** Target ETF CSIndex type: "ETF" or "增强ETF". */
  target_etf_type: string;
  /** Tracked index code, bare (equals the ETF's parent_index_code). */
  index_code: string;
  index_name: string;
  manager: string;
  /** Feeder AUM stored in yuan (元; ×1e8 of the CSV's 亿元 — 0 for young
   *  feeders). The UI shows 亿 (÷1e8). */
  aum: number | null;
  /** Feeder inception date (YYYY-MM-DD, "" when unknown). */
  inception_date: string;
  /** Latest NAV date (YYYY-MM-DD, "" — feeder has no NAV series yet). */
  latest_date: string;
  /** Latest 单位净值 (close-only NAV series). */
  latest_nav: number | null;
  /** 日涨跌 in percent on latest_date. */
  day_pct: number | null;
}

export interface LinkedFeedersResponse {
  /** The requested ETF code, bare 6-digit (e.g. "510880"). */
  etf_code: string;
  feeders: LinkedFeederRow[];
}

// ----------------------------------------------------------------------------
// Similar Indices — top-3 similar codes + top-3 similar/dissimilar
// industry-classified peer codes by mutual shared composition weight.
// Source: stats.sec_similars (built by builds.index._sec_similars).
// `date` is the index COMPOSITION snapshot_date (quarterly), looked up via
// latest-snapshot-<=today. Sharing weight is MUTUAL/symmetric:
//   (SUM(A.weight_pct) + SUM(B.weight_pct)) / 2 over shared constituents.
// All three categories store SEC CODES (index codes), not industry_ids.
// "industry" means the peer pool is filtered to is_industry_not_strategy=true.
// ----------------------------------------------------------------------------
export interface SimilarIndexRow {
  /** Rank 1 (most similar) .. 5. */
  rank: 1 | 2 | 3 | 4 | 5;
  /** Similar index code (e.g. "000906"). */
  code: string;
  /** Index display name from stats.sec_classification (type='index'). */
  name: string;
  /** Mutual sharing weight pct (0..100, may slightly exceed 100 due to
   *  source-data rounding). NULL when not computed. */
  sharing_weight_pct: number | null;
}

export interface SimilarIndicesResponse {
  /** The requested subject index code (echoed back, suffix-stripped). */
  index_code: string;
  /** Composition snapshot_date (YYYY-MM-DD) of the sec_similars row used.
   *  "" when the index has no composition snapshot / no similars. */
  snapshot_date: string;
  /** Up to 5 similar indices from ALL peers, rank 1..5. */
  similars: SimilarIndexRow[];
  /** Up to 5 similar indices from industry-classified peers only, rank 1..5. */
  similar_industries: SimilarIndexRow[];
  /** Up to 5 dissimilar indices from industry-classified peers only, rank 1..5. */
  dissimilar_industries: SimilarIndexRow[];
}

// ----------------------------------------------------------------------------
// Stock (v_stock_daily view — stock_identity + stock_basic_stats)
// Used by the composition pie chart's per-stock OHLC expansion.
// ----------------------------------------------------------------------------
export interface StockDailyRow {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  prev_close: number | null;
  pct_change: number | null;
  pe: number | null;
  /** Earnings per share (yuan) = close / pe. Null when pe is null/<=0 (loss-
   *  making / no PE recorded) or close is null. */
  eps: number | null;
  is_pe_estimated: boolean;
  has_intraday_5mins: boolean;
  /** Trading volume in shares (from stats.stock_liquidity_margin.trading_shares,
   *  converted from 成交量(万股) × 10000 by builds/stock). 0 when source row
   *  was PE-only (NULL OHLC). */
  trading_shares: number;
  /** Trading turnover in yuan (from stats.stock_liquidity_margin.trading_amount,
   *  converted from 成交金额(万元) × 10000 by builds/stock). 0 when source row
   *  was PE-only. */
  trading_amount: number;
  /** 融资余额 (cash borrow balance, yuan) from SZSE + SSE margin detail CSVs.
   *  Null when no margin data (most stocks have no margin activity most days). */
  rz_balance: number | null;
  /** 融资买入额 (cash borrow buy, yuan). Null when no margin data. */
  rz_buy: number | null;
  /** 融券余量 (sec borrow balance quantity, shares). Null when no margin data. */
  rq_balance_qty: number | null;
  /** 融券余额 (sec borrow balance amount, yuan). Null when no margin data. */
  rq_balance_amt: number | null;
  /** rz_balance + rq_balance_amt — total margin outstanding (yuan). */
  total_balance: number | null;
}

/** One dividend event (利润分配/分红) for a stock. Sourced from
 *  stats.stock_dividends (loaded by builds.stock.dividends from SSE
 *  {code}_dividend.csv files). The ex_dividend_date is the date the stock
 *  starts trading without the right to the dividend — it's the natural event
 *  marker date for the OHLC chart (price drops by ~ dividend_per_share_pre_tax
 *  on this day). */
export interface StockDividend {
  /** Ex-dividend date (除息交易日) — YYYY-MM-DD. Used as the event date on the
   *  OHLC chart's x-axis. */
  ex_dividend_date: string;
  /** Share registration date (股权登记日) — YYYY-MM-DD. Last day to buy the
   *  stock and still receive the dividend. NULL when the SSE API omits it. */
  record_date: string | null;
  /** Dividend per share, pre-tax (每股红利含税), in yuan. NULL when missing. */
  dividend_per_share_pre_tax: number | null;
  /** Dividend per share, post-tax (每股红利税后), in yuan. NULL when missing. */
  dividend_per_share_post_tax: number | null;
  /** Total dividend payout (分红总额), stored in yuan (元; ×1e4 of the SSE
   *  CSV's 万元). NULL when missing. The UI shows 万 (÷1e4). */
  total_dividend: number | null;
  /** Closing price on the day BEFORE ex-dividend (除息前日收盘价), in yuan.
   *  NULL when missing. */
  pre_close_price: number | null;
  /** Ex-dividend opening quote (除息报价), in yuan. NULL when missing. */
  open_price: number | null;
}

export interface StockDailyResponse {
  code: string;
  name: string;
  rows: StockDailyRow[];
  /** Dividend events for this stock (all dates — not windowed). Empty when
   *  the stock has no dividend history (e.g. new listings, non-dividend-paying
   *  stocks). Sourced from stats.stock_dividends. */
  dividends: StockDividend[];
}

// ----------------------------------------------------------------------------
// Stock granular blocks — per-table single-code reads backing the trend
// chart's parallel block loads (core OHLC + margin overlays + dividends).
// Each block is one base table with its own code predicate, so the planner
// always has a PK-indexed path (no v_stock_daily LEFT-JOIN plan trap).
// ----------------------------------------------------------------------------

/** Core daily row — stock_identity ⋈ stock_basic_stats (OHLC + valuation).
 *  `has_intraday_5mins` is deliberately absent: only the INDEX panel reads
 *  it; stock-path consumers never do. */
export interface StockCoreRow {
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  prev_close: number | null;
  pct_change: number | null;
  pe: number | null;
  eps: number | null;
  is_pe_estimated: boolean;
}

/** GET /api/stock/core?code= — the required block; its rows define the
 *  chart's x-axis. Margin/dividend blocks are joined onto these dates. */
export interface StockCoreResponse {
  code: string;
  name: string;
  rows: StockCoreRow[];
}

/** Margin + liquidity row — stats.stock_liquidity_margin only. Dates with
 *  no margin activity are simply absent (the chart maps by date and treats
 *  missing as null → line break). */
export interface StockMarginRow {
  date: string;
  trading_shares: number | null;
  trading_amount: number | null;
  rz_balance: number | null;
  rz_buy: number | null;
  rq_balance_qty: number | null;
  rq_balance_amt: number | null;
  total_balance: number | null;
}

/** GET /api/stock/margin?code= — best-effort overlay block. */
export interface StockMarginResponse {
  code: string;
  rows: StockMarginRow[];
}

/** GET /api/stock/dividends?code= — best-effort event-marker block. */
export interface StockDividendsResponse {
  code: string;
  dividends: StockDividend[];
}

// ----------------------------------------------------------------------------
// Stock Combined (v_stock_daily view + sec_classification)
// Used by the Stock page — paginated stock list filtered by sector +
// industry, mirroring IndexCombinedResponse.
// ----------------------------------------------------------------------------
/** One stock with its daily baseline rows (used in the combined response). */
export interface StockBundle {
  code: string;
  name: string;
  sector_id: string;
  sector_label: string;
  industry_id: string;
  industry_label: string;
  rows: StockDailyRow[];
  /** Dividend events for this stock (all dates — not windowed). Empty when
   *  the stock has no dividend history. Sourced from stats.stock_dividends. */
  dividends: StockDividend[];
}

/** Paginated response for the stock two-level selector page. */
export interface StockCombinedResponse {
  sector_id: string;
  industry_id: string;
  dates: string[];
  stocks: StockBundle[];
  total_stocks: number;
  total_pages: number;
  page: number;
  page_size: number;
}

// ----------------------------------------------------------------------------
// Cache versioning — latest (MAX) date per data source, used by the frontend
// to decide whether cached UI data is stale (DB has newer rows).
// ----------------------------------------------------------------------------
export interface LatestDatesResponse {
  /** MAX(date) from stats.v_debt_daily */
  debt: string;
  /** MAX(date) from stats.v_etf_margin */
  etf_margin: string;
  /** MAX(date) from stats.v_index_daily */
  index_daily: string;
  /** MAX(date) from stats.v_options_quote */
  options: string;
  /** MAX(snapshot_date) from stats.sec_composition */
  sec_composition: string;
  /** MAX(date) from stats.v_stock_daily */
  stock_daily: string;
  /** MAX(date) from live.sec_alloc_live_attribution or stats.index_intraday_5min (raw) */
  intraday_movements: string;
}

// ----------------------------------------------------------------------------
// Snapshot dates (used by options dashboard)
// ----------------------------------------------------------------------------
export interface SnapshotDate {
  label: string;
  date: string;
}

// ----------------------------------------------------------------------------
// Analysis Commons — MA-Spread (ETF + Index)
//   Single-table model keyed by sec_type ('etf' | 'index'):
//     analysis.mov_ave_spreads_detail   (per-(sec_type, code, date) WIDE row)
//
//   9 gap pairs per asset:
//     • 5 price-vs-MA pairs:  ma_short = 0 (price sentinel), ma_long ∈ {5,20,60,120,252}
//     • 4 MA-vs-MA pairs:     ma_short = 5, ma_long ∈ {20,60,120,252}
//   gap_value = (short_value - long_value) / long_value
//
//   The sec_type is supplied as a query param on every endpoint; responses
//   are scoped to that sec_type (no sec_type field in the payload).
// ----------------------------------------------------------------------------
/** Security type discriminator for the MA-spread analysis. "industry" =
 *  the composite industry entities (code = stats.sec_classification.industry_id).
 *  "macro" = the US + Global + CN macro series (code = stats.macro_classification
 *  code — ust / SPX / DXY / GC / Au99.99 / omo_rate / lpr_1y …; no exchange row,
 *  no sec_classification meta — the classification lives in
 *  stats.macro_classification). */
export type MaSpreadSecType = "etf" | "index" | "stock" | "industry" | "macro";

/** Scope discriminator for Strategy Singleton & Forecast (index / etf / stock / debt). */
export type StrategySecType = "etf" | "index" | "stock" | "debt";

/**
 * One row in a pair's date-level series — the TRIMMED per-pair columns the
 * Simple-MA / EMA charts draw (values, derivatives, Bollinger σ, OHLC,
 * trading amount). Per-date tooltip metrics that are IDENTICAL across all
 * pairs (RSI, trading-amt MA slopes / market shares, rolling-window OHLC)
 * live ONE copy in MovAveSpreadChartResponse.shared — the former
 * MovAveSpreadDetailRow duplicated them into every pair's rows, which
 * tripled the payload.
 */
export interface MovAveSpreadPairRow {
  date: string;
  /** Value of the short series on this date (adj_close ?? close for price; MA/EMA value for MA pairs; trading_amount for amt pairs). */
  short_value: number | null;
  /** Value of the long MA/EMA on this date. */
  long_value: number | null;
  /** (short_value - long_value) / long_value — signed fractional gap. */
  gap_value: number | null;
  /**
   * 1st derivative of the short series — the DB-stored DIRECT diff
   * value[t] − value[t−1] (price_slope for the price legs; ma5_slope /
   * ema6_slope / ema12_slope for the short MA/EMA legs). Null on amt rows
   * and where the window has no stored derivative.
   */
  short_slope: number | null;
  /** 2nd derivative of the short series — the slope's diff. See short_slope. */
  short_curvature: number | null;
  /**
   * 1st derivative of the long MA/EMA — the DB-stored direct diff
   * (ma{5,20}_slope / ema{6,12}_slope). Null for the windows without a
   * persisted derivative (SMA 60/120/252; the EMA26 leg).
   */
  long_slope: number | null;
  /** 2nd derivative of the long MA/EMA — see long_slope. */
  long_curvature: number | null;
  /**
   * Rolling population σ (ddof=0) of price over the long window's span —
   * the Bollinger envelope (long_value ± k × long_std). For SMA pairs from
   * analysis.mov_ave_spreads_detail.std_*days; for EMA pairs from
   * analysis.mov_ave_spreads_detail_ema.std_*days (same price σ); for amt
   * pairs the σ of trading_amt_maW (the amt Bollinger band).
   */
  long_std: number | null;
  /** Open price on this date (null on amt rows — the amt view uses high/low only). */
  open: number | null;
  /** High price on this date. */
  high: number | null;
  /** Low price on this date. */
  low: number | null;
  /** Trading amount in yuan on this date. */
  trading_amount: number | null;
}

/**
 * Per-date tooltip metrics shared by every pair series — ONE copy in the
 * chart response, index-aligned with each pair's rows (all pairs share one
 * date axis). These are tooltip-only readouts; the drawn curves come from
 * the pair rows themselves.
 */
export interface MovAveSpreadSharedMetricsRow {
  date: string;
  /** Wilder RSI over 3/6/10/14/20/60 trading days (analysis.mov_ave_rsi). */
  rsi_3days: number | null;
  rsi_6days: number | null;
  rsi_10days: number | null;
  rsi_14days: number | null;
  rsi_20days: number | null;
  rsi_60days: number | null;
  /** The MATERIALIZED MACD(12,26,9) block (the per-sec_type
   *  stats.*_tech_stats columns via the reconstructed daily views):
   *  macd_line = ema12 − ema26 (DIF), macd_signal = the 9-span EMA of
   *  the macd_line series (DEA), macd_hist = line − signal. NULL for
   *  industry composites (no tech_stats table) and any not-yet-settled
   *  column. */
  macd_line: number | null;
  macd_signal: number | null;
  macd_hist: number | null;
  /** Tail-episode population flags per window (LEFT JOINed from
   *  analysis.trend_episode_days — the consolidated trends component's
   *  store; a missing row = out-of-band): 1 = typical (the side's
   *  quality pass — bottom: isolated first-touch capitulation / top:
   *  re-test double top), 0 = the noisy population pass, null = the
   *  day's RSI is outside both 25% band tails. */
  is_typical_3days: number | null;
  is_typical_6days: number | null;
  is_typical_10days: number | null;
  is_typical_14days: number | null;
  is_typical_20days: number | null;
  is_typical_60days: number | null;
  /** Fractional daily change of trading_amt_ma{W} — tooltip readout when
   *  the trading-amt display is on (analysis.mov_ave_spreads_detail). */
  trading_amt_ma5_slope: number | null;
  trading_amt_ma20_slope: number | null;
  trading_amt_ma60_slope: number | null;
  trading_amt_ma120_slope: number | null;
  trading_amt_ma252_slope: number | null;
  /** Trading-amount market-share MA (ratio 0..1) — tooltip percentage. */
  trading_amt_market_share_ma5: number | null;
  trading_amt_market_share_ma20: number | null;
  trading_amt_market_share_ma60: number | null;
  trading_amt_market_share_ma120: number | null;
  trading_amt_market_share_ma252: number | null;
  /** Rolling OHLC of the pair-matching windows (analysis.mov_ave_spreads_roof_and_floor_lines):
   *  open W trading days ago + max high / min low over the window. Shown in
   *  the tooltip of SMA pairs whose ma_long matches the window. */
  open_20d: number | null;
  high_20d: number | null;
  low_20d: number | null;
  open_60d: number | null;
  high_60d: number | null;
  low_60d: number | null;
  open_120d: number | null;
  high_120d: number | null;
  low_120d: number | null;
  open_252d: number | null;
  high_252d: number | null;
  low_252d: number | null;
}

/**
 * One row of an Amt/MA pair series (loaded on demand via /extras): the
 * trimmed pair columns plus the 5 trading-amount MA values the envelope
 * draws. long_std holds trading_amt_stdW (amt Bollinger band, from
 * analysis.mov_ave_trading_amt); slopes / market shares come from the chart
 * response's `shared` rows — not duplicated here.
 */
export interface MovAveSpreadAmtRow extends MovAveSpreadPairRow {
  trading_amt_ma5: number | null;
  trading_amt_ma20: number | null;
  trading_amt_ma60: number | null;
  trading_amt_ma120: number | null;
  trading_amt_ma252: number | null;
}

/**
 * Rolling-window OHLC extrema for one date — one row per date, index-aligned
 * with every pair's rows (all pairs share one date axis, so a single copy
 * serves all 23 pair series). Source:
 * analysis.mov_ave_spreads_roof_and_floor_lines (renamed 2026-10 from
 * mov_ave_spreads_detail_ohlc)
 * — the table is LONG format (one row per (code, sec_type, date, period)
 * with generic *_over_period columns); the API joins it once per period and
 * aliases the columns back to the per-window names below, so the response
 * shape is unchanged.
 *
 * For each window W ∈ {20, 60, 120, 252, 504, 756, 1260} (the table's
 * `period`):
 *   open_Wd           — open price on the W-th trading day before `date`
 *   high_Wd           — top-high anchor: highest CLOSE among window dates
 *                       more than 20%·W before `date`
 *   high_date_Wd      — date of the top-high anchor
 *   high_2nd_Wd       — second local-max peak (≥ 20%·W cooldown after the
 *                       top; candidates scored from today backwards with
 *                       exponential recency decay, half-life = the window,
 *                       so the nearer-today peak wins unless the far one is
 *                       proportionally higher; value = INTRADAY high)
 *   high_2nd_date_Wd  — date of the second peak
 *   low_Wd            — lowest-low anchor: lowest CLOSE among window dates
 *                       more than 20%·W before `date`
 *   low_date_Wd       — date of the lowest-low anchor
 *   low_2nd_Wd        — second local-min trough (≥ 20%·W cooldown after the
 *                       bottom; recency-decay scored from today backwards,
 *                       so a far trough must be proportionally lower to beat
 *                       a nearer one; value = INTRADAY low)
 *   low_2nd_date_Wd   — date of the second trough
 *   change_since_last_high_Wd — close MINUS the value of the LAST high
 *                       anchor of the window (the later-dated of the two
 *                       high anchors — the 2nd whenever present, else the
 *                       top; sign encodes direction — negative = below
 *                       the roof anchor, positive = above it)
 *   days_since_last_high_Wd   — trading days between `date` and that
 *                       last high anchor date
 *   change_since_last_low_Wd  — close MINUS the value of the LAST low
 *                       anchor (the mirror rule on the low side;
 *                       positive = above the floor anchor, negative =
 *                       below it)
 *   days_since_last_low_Wd    — trading days between `date` and that
 *                       last low anchor date
 *   gap_low_Wd / gap_high_Wd  — (2026-12, read-time derived in the
 *                       "ohlc" extras view) close MINUS the period
 *                       window's rolling MIN/MAX valid close — the
 *                       distance from the day range's floor (≥ 0) /
 *                       roof (≤ 0); the Roof/Floor Gaps row's bottom
 *                       gap plot
 *
 * The (top, 2nd) high pairs determine the "roof" trendline and the (top,
 * 2nd) low pairs determine the "floor" trendline drawn on the MA-Spread
 * chart (two points determining a line).
 */
export interface MovAveSpreadOhlcRow {
  date: string;

  open_60d: number | null;
  high_60d: number | null;
  high_date_60d: string | null;
  high_2nd_60d: number | null;
  high_2nd_date_60d: string | null;
  high_line_slope_60d: number | null;
  low_60d: number | null;
  low_date_60d: string | null;
  low_2nd_60d: number | null;
  low_2nd_date_60d: string | null;
  low_line_slope_60d: number | null;
  change_since_last_high_60d: number | null;
  days_since_last_high_60d: number | null;
  change_since_last_low_60d: number | null;
  days_since_last_low_60d: number | null;
  rise_60d: number | null;
  rise_slope_60d: number | null;
  fall_60d: number | null;
  fall_slope_60d: number | null;

  open_120d: number | null;
  high_120d: number | null;
  high_date_120d: string | null;
  high_2nd_120d: number | null;
  high_2nd_date_120d: string | null;
  high_line_slope_120d: number | null;
  low_120d: number | null;
  low_date_120d: string | null;
  low_2nd_120d: number | null;
  low_2nd_date_120d: string | null;
  low_line_slope_120d: number | null;
  change_since_last_high_120d: number | null;
  days_since_last_high_120d: number | null;
  change_since_last_low_120d: number | null;
  days_since_last_low_120d: number | null;
  rise_120d: number | null;
  rise_slope_120d: number | null;
  fall_120d: number | null;
  fall_slope_120d: number | null;

  open_252d: number | null;
  high_252d: number | null;
  high_date_252d: string | null;
  high_2nd_252d: number | null;
  high_2nd_date_252d: string | null;
  high_line_slope_252d: number | null;
  low_252d: number | null;
  low_date_252d: string | null;
  low_2nd_252d: number | null;
  low_2nd_date_252d: string | null;
  low_line_slope_252d: number | null;
  change_since_last_high_252d: number | null;
  days_since_last_high_252d: number | null;
  change_since_last_low_252d: number | null;
  days_since_last_low_252d: number | null;
  rise_252d: number | null;
  rise_slope_252d: number | null;
  fall_252d: number | null;
  fall_slope_252d: number | null;

  open_504d: number | null;
  high_504d: number | null;
  high_date_504d: string | null;
  high_2nd_504d: number | null;
  high_2nd_date_504d: string | null;
  high_line_slope_504d: number | null;
  low_504d: number | null;
  low_date_504d: string | null;
  low_2nd_504d: number | null;
  low_2nd_date_504d: string | null;
  low_line_slope_504d: number | null;
  change_since_last_high_504d: number | null;
  days_since_last_high_504d: number | null;
  change_since_last_low_504d: number | null;
  days_since_last_low_504d: number | null;
  rise_504d: number | null;
  rise_slope_504d: number | null;
  fall_504d: number | null;
  fall_slope_504d: number | null;

  open_756d: number | null;
  high_756d: number | null;
  high_date_756d: string | null;
  high_2nd_756d: number | null;
  high_2nd_date_756d: string | null;
  high_line_slope_756d: number | null;
  low_756d: number | null;
  low_date_756d: string | null;
  low_2nd_756d: number | null;
  low_2nd_date_756d: string | null;
  low_line_slope_756d: number | null;
  change_since_last_high_756d: number | null;
  days_since_last_high_756d: number | null;
  change_since_last_low_756d: number | null;
  days_since_last_low_756d: number | null;
  rise_756d: number | null;
  rise_slope_756d: number | null;
  fall_756d: number | null;
  fall_slope_756d: number | null;

  open_1260d: number | null;
  high_1260d: number | null;
  high_date_1260d: string | null;
  high_2nd_1260d: number | null;
  high_2nd_date_1260d: string | null;
  high_line_slope_1260d: number | null;
  low_1260d: number | null;
  low_date_1260d: string | null;
  low_2nd_1260d: number | null;
  low_2nd_date_1260d: string | null;
  low_line_slope_1260d: number | null;
  change_since_last_high_1260d: number | null;
  days_since_last_high_1260d: number | null;
  change_since_last_low_1260d: number | null;
  days_since_last_low_1260d: number | null;
  rise_1260d: number | null;
  rise_slope_1260d: number | null;
  fall_1260d: number | null;
  fall_slope_1260d: number | null;

  /** The GAP columns (2026-12, read-time derived in the "ohlc" extras
   *  view — the table stores no gap columns): today_close MINUS the
   *  period window's rolling MIN valid close (gap_low_Wd, ≥ 0 — the
   *  distance above the range's floor) / MAX valid close (gap_high_Wd,
   *  ≤ 0 — the distance below the range's roof), the same whole-window
   *  close extremes the rise/fall legs measure off. Near the code's
   *  stored-history start the window truncates to the available rows
   *  (the ROWS frame never pads). The Roof/Floor Gaps row's bottom gap
   *  plot draws them for the enabled window. */
  gap_low_60d: number | null;
  gap_high_60d: number | null;
  gap_low_120d: number | null;
  gap_high_120d: number | null;
  gap_low_252d: number | null;
  gap_high_252d: number | null;
  gap_low_504d: number | null;
  gap_high_504d: number | null;
  gap_low_756d: number | null;
  gap_high_756d: number | null;
  gap_low_1260d: number | null;
  gap_high_1260d: number | null;
}

/** Kind of pair: price-based (Simple MA, default, backward-compatible),
 *  amt-based (trading-amount), or ema-based (Exponential MA). */
export type MovAveSpreadPairKind = "price" | "amt" | "ema";

export interface MovAveSpreadPairSeries {
  ma_short: number;
  ma_long: number;
  /** Display label, e.g. "Price/MA5" or "MA5/MA20" or "Amt/MA20". */
  pair_label: string;
  /**
   * "price" = the 9 original Simple MA pairs (short=price or ma5, long=maW).
   * "amt" = the 5 trading-amount pairs (short=trading_amount,
   *        long=trading_amt_maW). When an amt pair is selected, the chart
   *        switches to "amt envelope" mode: OHLC + price MAs are shown
   *        lowkey (dimmed), and the trading amount + all 5 trading_amt_ma
   *        lines form a prominent envelope on the secondary y-axis.
   * "ema" = the 6 TYPICAL Exponential MA pairs (2026-10-26 rebase:
   *        short=price or ema6 or ema12, long over the typical spans
   *        {6,12,26} — the classic 12/26 spread IS the MACD line).
   *        Rendered like price pairs but using EMA values from
   *        analysis.mov_ave_spreads_detail_ema.
   * Defaults to "price" for backward compatibility.
   */
  kind?: MovAveSpreadPairKind;
  rows: MovAveSpreadPairRow[];
}

/** Latest snapshot of one pair's gap_value at the asset's most recent date. */
export interface MovAveSpreadLatestGap {
  ma_short: number;
  ma_long: number;
  gap_value: number | null;
}

/** One asset (ETF or index) in the analysis-commons list (one row per code). */
export interface MovAveSpreadCodeRow {
  code: string;
  name: string;
  /** Earliest date with analysis data for this code. */
  first_date: string;
  /** Latest date with analysis data for this code. */
  last_date: string;
  /** Distinct trading-day count. */
  n_dates: number;
  /** Latest snapshot of all 9 gap values at last_date (for sparkline / sort). */
  latest_gaps: MovAveSpreadLatestGap[];
  /** All-time max gap_value across all 9 pairs (fractional, e.g. 0.05 = +5%). */
  max_gain: number | null;
  /** All-time min gap_value across all 9 pairs (fractional, e.g. -0.03 = -3%). */
  max_loss: number | null;
  /** max_gain - max_loss — the total observed gap range (fractional). */
  max_spread: number | null;
}

export interface MovAveSpreadCodesResponse {
  codes: MovAveSpreadCodeRow[];
}

/** The market-regime taxonomy (stats.market_regimes — the daily
 *  4-state label built by builds.market_regimes with shift-1 trailing
 *  inputs, no look-ahead): hot = elevated volatility WITH volume
 *  expansion (the retired boolean "hyped"), panic = elevated volatility
 *  WITHOUT volume expansion (exhaustion/unwind — invisible to the old
 *  AND-gated hype boolean), quiet = volume expansion without price
 *  movement, calm = everything else. */
export type MarketRegime = "calm" | "hot" | "panic" | "quiet";


/** One CONTIGUOUS same-regime run from the stats.market_regime_spans
 *  table (materialized by builds.market_regimes over the daily
 *  registry): startDate / endDate bracket the span (inclusive),
 *  spanDays is its trading-date count. The UI shading source that
 *  replaces the retired hype episodes. */
export interface MarketRegimeSpan {
  regime: MarketRegime;
  startDate: string;
  endDate: string;
  spanDays: number;
}

/** Regime spans keyed by regime — one span list per regime; regimes
 *  with no spans are absent from the map. Source:
 *  stats.market_regime_spans. */
export type MarketRegimeSpans = Record<MarketRegime, MarketRegimeSpan[]>;

/** Response for GET /api/analysis/market-regimes?sec_type=…&code=… —
 *  one (sec_type, code)'s contiguous regime spans, keyed by regime.
 *  Serves the shared CodeTrendChart's Regimes toggle and the MA-Spread
 *  panel's regime chip shading from the same endpoint, regardless of
 *  which analysis page owns the chart. Replaces the retired
 *  MarketHypeEpisodesResponse. */
export interface MarketRegimeSpansResponse {
  secType: string;
  code: string;
  spans: Partial<MarketRegimeSpans>;
}

// --- Market Regimes WAIT AUDIT (the MA-Spread Market Regimes row's
// --- 100% / 80%-train / 20%-test change-wait tables; 2026-12-16) -------

/** One (regime × maturity) wait-for-change cell: the TRAIN split's
 *  wait distribution (median / mean / quartiles, in the code's traded
 *  rows) and the TEST split's realized median — the 80/20 honesty
 *  read. maturity = the day's elapsed rows within its span below
 *  (young) vs at/above (mature) the regime's train mean span length. */
export interface MarketRegimeWaitCell {
  regime: MarketRegime;
  maturity: "young" | "mature";
  n: number;
  median_days: number;
  mean_days: number;
  p25_days: number;
  p75_days: number;
  test_n: number;
  test_median_days: number | null;
}

/** One regime's per-day exit likelihoods off the train spans:
 *  P(the next span is TO | currently in regime). */
export interface MarketRegimeTransitionRow {
  regime: MarketRegime;
  /** Train days in the regime (the denominators). */
  n_days: number;
  /** to-regime → percent of those days whose next day flipped to it. */
  exits: Partial<Record<MarketRegime, number>>;
}

/** One target-event wait (train medians): from a quiet regime the next
 *  {hot, panic} span (kind "alarm" — the risk event arrives); from an
 *  excited regime the next calm span (kind "calm" — de-escalation). */
export interface MarketRegimeTargetWait {
  regime: MarketRegime;
  kind: "alarm" | "calm";
  n: number;
  median_days: number;
  p25_days: number;
  p75_days: number;
}

/** The 100%/80%/20% WAIT AUDIT of one (sec_type, code)'s regime spans:
 *  the trailing-window (MAX_LOOKBACK_DAYS) spans split temporally —
 *  the first 80% TRAIN, the last 20% TEST (a span follows its start
 *  date; the LIVE span, holding the newest date, sits out of every
 *  fit) — the change-wait cells fitted on train and realized on test,
 *  the train transition matrix, the target-event waits, and the live
 *  span's reading. Computed at read time off the spans table
 *  (regimes.ts; mirrors the metadata duration audit's import-only
 *  discipline). Waits are in the code's own traded rows. */
export interface MarketRegimeWaitAudit {
  window_days: number;
  train_frac: number;
  train_spans: number;
  test_spans: number;
  /** Train mean span days per regime (the maturity reference). */
  mean_span_days: Partial<Record<MarketRegime, number>>;
  cells: MarketRegimeWaitCell[];
  global_median_days: number;
  transitions: MarketRegimeTransitionRow[];
  targets: MarketRegimeTargetWait[];
  /** The span holding the registry's newest date (excluded from every
   *  fit) and its own cell's train reading; null = no spans. */
  live: {
    regime: MarketRegime;
    start_date: string;
    days: number;
    mature: boolean;
    median_wait_days: number | null;
    p25_days: number | null;
    p75_days: number | null;
  } | null;
}

/** Response for GET /api/analysis/market-regimes/wait-audit — the wait
 *  audit of one (sec_type, code); audit null when the store holds no
 *  spans for it. */
export interface MarketRegimeWaitAuditResponse {
  secType: MaSpreadSecType;
  code: string;
  audit: MarketRegimeWaitAudit | null;
}

/** One band-BREAK excursion streak from
 *  analysis.mov_ave_high_low_pct_streaks: a maximal run of trading days
 *  whose adjusted close stayed outside the (period, pctType) high/low
 *  percentile band (close > high_val = high leg, close < low_val = low
 *  leg), with in-band gaps of up to 5 trading days bridged inside one
 *  streak (a 6-day gap ends it). date spans are shipped flat for ALL
 *  (period, pctType) combos — the client filters by its nested
 *  period→pct selection. */
export interface MovAveSpreadHighLowStreak {
  /** Band lookback window in trading rows (252/504/756/1260). */
  period: number;
  /** Band tightness in percent (1/5/10) — the band's pct_type. */
  pctType: number;
  /** First OUT-OF-BAND day of the streak. */
  startDate: string;
  /** Last OUT-OF-BAND day of the streak (bridged in-band days may lie
   *  inside the span). */
  endDate: string;
  /** Which band leg the streak broke, derived at query time by comparing
   *  the streak's end close with its END month's band row — a streak
   *  never switches sides, so the end day's own-month band decides. */
  side: "high" | "low";
  /** Open price on start_date. */
  open: number;
  /** Close price on end_date. */
  close: number;
  /** Max adjusted high over the streak span. */
  high: number;
  /** Min adjusted low over the streak span. */
  low: number;
  /** End-month band's high_val (top edge) — a high streak shades from
   *  here UP to `high`. */
  bandHigh: number;
  /** End-month band's low_val (bottom edge) — a low streak shades from
   *  here DOWN to `low`. */
  bandLow: number;
  /** Trading-row count of the streak span (incl. bridged in-band days). */
  dayCount: number;
  /** Std-dev of daily price changes in the streak (price units). */
  stdDev: number;
  /** Average trading amount over the streak span (0.00 = no amt data). */
  dailyAveTradingAmt: number;
}

/** Price-speed state of one day (the px_vol family's px_speed —
 *  analysis.mov_ave_price_vs_amt). */
export type MovAveSpreadPxVolSpeed =
  | "sharp_up"
  | "slow_up"
  | "flat"
  | "slow_dn"
  | "sharp_dn";

/** Trading-amount state of one day (the px_vol family's vol_state —
 *  heavy = 放量/increasing, normal = flat, shrink = 缩量/decreasing). */
export type MovAveSpreadPxVolVolState = "heavy" | "normal" | "shrink";

/** One per-date Price × Trading-Amount state from
 *  analysis.mov_ave_price_vs_amt (the px_vol family's date-level
 *  source of truth): every state-valid day joins exactly ONE of the 15
 *  speed × vol categories. */
export interface MovAveSpreadPriceVsAmtDay {
  date: string;
  speed: MovAveSpreadPxVolSpeed;
  vol: MovAveSpreadPxVolVolState;
}

/** Which optional metric group the /extras endpoint loads. Each group feeds
 *  one of the MA-Spread panel's on-demand control sections:
 *    amt      — the 5 Trading Amt/MA pair series (Amt/MA chips → envelope view)
 *    ohlc     — rolling-window OHLC extrema (Roof/Floor Trendlines buttons →
 *               high/low envelope + roof/floor trendlines)
 *    rfest    — quantitative roof/floor LEVEL estimates per method (the
 *               Roof/Floor section's Est-levels toggle → the two horizontal
 *               estimated roof/floor lines at the chosen date)
 *    rfaudit  — the roof/floor REBOUND AUDIT events (recorded extremes →
 *               rebound frequency/amplitude + retest hold/break → the
 *               Roof/Floor section's audit captions)
 *    streaks  — band-break streaks (High/Low Streaks buttons' availability)
 *    pxvol    — per-date Price × Trading-Amount states (Px-Vol States shading)
 *    rsiranks — per-date RSI history ranks (RSI Trends' Top-% shades)
 *    momentum — per-date lookback-adaptive momentum (Momentum overlay lines)
 *    alignment — per-date MA-chain alignment (the Alignment section)
 *    money_flow — per-date money-flow indicators VWAP / MFI / CMF / A-D
 *               with the per-family availability verdict (the Short-Term
 *               Tech money-flow signal picks; analysis.mov_ave_money_flow) */
export type MovAveSpreadMetric = "amt" | "ohlc" | "rfest" | "rfaudit" | "streaks" | "pxvol" | "gaps" | "rsiranks" | "momentum" | "alignment" | "money_flow";

/** All metric groups, in canonical order (used to normalize the query param). */
export const MOV_AVE_SPREAD_METRICS = ["amt", "ohlc", "rfest", "rfaudit", "streaks", "pxvol", "gaps", "rsiranks", "momentum", "alignment", "money_flow"] as const;

/** The quantitative roof/floor estimate methods (static.label_dim
 *  'roof_floor_method' codes 0..5; analysis.mov_ave_spreads_roof_floor_
 *  estimates). Registry order; "median" is the cross-method consensus of
 *  the five methods before it. */
export const ROOF_FLOOR_ESTIMATE_METHODS = [
  "trendline", "donchian", "quantile", "channel", "boll", "median",
] as const;
export type RoofFloorEstimateMethod = (typeof ROOF_FLOOR_ESTIMATE_METHODS)[number];

/** The estimate windows (trading days) — the roof/floor windows (the 20d
 *  window is not a roof/floor window). */
export const ROOF_FLOOR_ESTIMATE_WINDOWS = [60, 120, 252, 504, 756, 1260] as const;
export type RoofFloorEstimateWindow = (typeof ROOF_FLOOR_ESTIMATE_WINDOWS)[number];

/** One row of the "rfest" extras group: the estimated roof/floor (resistance/
 *  support) LEVEL AT `date` under every method × window — the table is LONG
 *  (one row per (code, sec_type, date, period, method)); the API pivots it
 *  back to one row per date with `roof_{method}_{W}d` / `floor_{method}_{W}d`
 *  fields, index-aligned with the chart response's pair rows.
 *  Methods: trendline (the anchor-line extrapolation of the roof/floor
 *  lines table), donchian (window max high / min low), quantile (rolling
 *  90th/10th close percentile), channel (OLS fit ± 2σ residual), boll
 *  (SMA ± 2 population σ), median (consensus of the five). NULL where a
 *  method has no level for that (date, window).
 *  `breached_{method}_{W}d` is the table's is_recently_breached flag: TRUE
 *  when ALL of the last 5 trading days closed beyond the fixed d−5 line
 *  (roof side above / floor side below); NULL where no row exists. */
export interface MovAveSpreadRoofFloorEstimateRow
  extends Record<
    | `roof_${RoofFloorEstimateMethod}_${RoofFloorEstimateWindow}d`
    | `floor_${RoofFloorEstimateMethod}_${RoofFloorEstimateWindow}d`,
    number | null
  >,
  Record<
    `breached_${RoofFloorEstimateMethod}_${RoofFloorEstimateWindow}d`,
    boolean | null
  > {
  date: string;
}

/** The side of a roof/floor rebound-audit event. */
export type RoofFloorSide = "floor" | "roof";

/** The rebound-audit funnel outcome of a recorded extreme
 *  (static.label_dim 'rf_rebound_outcome'): no_rebound → never_retested
 *  → held / broken / unresolved. */
export type RfReboundOutcome =
  | "no_rebound"
  | "never_retested"
  | "held"
  | "broken"
  | "unresolved";

/** One recorded-extreme event of the "rfaudit" extras group
 *  (analysis.mov_ave_spreads_roof_floor_rebounds): the episode extreme
 *  of fresh period-day extremes (close[t] is the min/max of
 *  close[t-period+1, t+10]; candidates within 40 trading days cluster
 *  into one episode) with its REBOUND (a close at level*(1±5%) within
 *  60 trading days) and RETEST outcome — held (a close 5% back away
 *  before any close 1% beyond the level) / broken (the reverse) /
 *  unresolved (censored). Amplitudes are fractions: reboundPct signed
 *  (+ floor / − roof), bouncePct / breakDepthPct positive. Durability:
 *  cleanBreak (still beyond the level 20d after the break), laterBreak
 *  (a held level eventually exceeded on a later retest), retestEpisodes
 *  (zone-touch runs separated by ≥10 out-of-zone days). */
export interface MovAveSpreadRoofFloorRebound {
  eventDate: string;
  side: RoofFloorSide;
  /** The event scale (trailing-window W in trading days). */
  period: number;
  /** The recorded extreme CLOSE on eventDate. */
  level: number;
  outcome: RfReboundOutcome;
  reboundDate: string | null;
  retestDate: string | null;
  daysToRetest: number | null;
  reboundPct: number | null;
  bouncePct: number | null;
  breakDepthPct: number | null;
  daysToBreak: number | null;
  cleanBreak: boolean | null;
  laterBreak: boolean | null;
  retestEpisodes: number | null;
}

/** One row of the "momentum" extras group: analysis.mov_ave_momentum, one
 *  row per source-price day. momentum[n] = price[t]/price[t-n] - 1 (signed
 *  fractional). The two fixed anchors (5/20 trading days) plus the three
 *  ADAPTIVE terms whose lookback n is chosen per (code, regime) by
 *  volatility — lb_short/lb_mid/lb_long record the day's effective
 *  lookbacks, so the adaptive values must be read together with them.
 *  regime is the decoded market-regime label; vol_regime the sigma the
 *  lookbacks were derived from. NULL momentum = insufficient history at
 *  that lookback. */
export interface MovAveSpreadMomentumDay {
  date: string;
  regime: MarketRegime;
  vol_regime: number | null;
  lb_short: number;
  lb_mid: number;
  lb_long: number;
  momentum_5days: number | null;
  momentum_20days: number | null;
  momentum_short: number | null;
  momentum_mid: number | null;
  momentum_long: number | null;
}

/** One row of the "rsiranks" extras group: the code's per-date RSI history
 *  ranks (analysis.mov_ave_rsi_ranks, one row per mov_ave_rsi row). Per
 *  window, rank 1 = the code's HIGHEST RSI reading within its own full
 *  history (overbought extreme), N = the lowest; ties break by earlier
 *  date; ranks are dense 1..N so the window's count of ranked days is the
 *  max rank over the rows (the client derives its top-% cutoff from it).
 *  NULL wherever that window's RSI is NULL (before min_periods / flat
 *  windows). */
export interface MovAveSpreadRsiRankDay {
  date: string;
  rank_rsi_3days: number | null;
  rank_rsi_6days: number | null;
  rank_rsi_10days: number | null;
  rank_rsi_14days: number | null;
  rank_rsi_20days: number | null;
  rank_rsi_60days: number | null;
}

/**
 * One RSI history-rank PERIOD (shared by the MA-Spread RSI Trends
 * section's and the Debt Movements RSI overlay's "periods" unit mode).
 * A period is a maximal run of CONSECUTIVE same-side qualifying days
 * on the code's own trading-day axis (calendar gaps are not rows), at
 * most 5 days long — a longer run splits into consecutive 5-day
 * segments; one day is a period too. Qualification is the date mode's
 * own Top-% cutoff on the DAY threshold the ladder stopped at (see
 * RsiRankPeriodsMeta); `rsi_window` is the window whose period took
 * the dates — in the request's fill order the FIRST window under
 * which a date qualifies takes it, later windows fill the other dates
 * only. Grouped read-time in SQL (analysis.trends.periods.RsiRankPeriods
 * is the canonical py mirror).
 */
export interface RsiRankPeriod {
  /** The Wilder RSI window whose period took the dates (e.g. 14). */
  rsi_window: number;
  /** "rise" = the top end of the rank axis (RSI stretched high),
   *  "drop" = the bottom end. */
  side: "rise" | "drop";
  start_date: string;
  end_date: string;
  /** Trading-day count of the period (1..5). */
  days: number;
  /** 1..K within (code, window, side) by earliest start. */
  period_no: number;
}

/**
 * The INCREMENTAL PERIOD COUNTER's verdict (one per request). The
 * picked pct is a target in PERIOD units against the code's
 * business-day count N ("a period counts as one unit"): "10%" asks for
 * ceil(5% × N) rise + ceil(5% × N) drop periods. The ladder starts at
 * the chip's own DAY threshold (the date mode's cutoff); when either
 * side is short it widens the threshold 5% at a time until BOTH sides
 * reach the target — so a trend that pins the RSI in a tail (few
 * periods at the chip's threshold) gets shaded far more widely than in
 * the date mode, which is the point of counting periods.
 */
export interface RsiRankPeriodsMeta {
  /** The picked period pct (the target's fraction of the base). */
  pct: number;
  /** The base — the code's business-day count. */
  biz_days: number;
  /** Periods asked per side: ceil(pct/2 × biz_days). */
  target_periods: number;
  /** The DAY threshold the ladder stopped at (1 = the cap). */
  day_pct: number;
  rise_periods: number;
  drop_periods: number;
  /** Total days the periods cover. */
  days: number;
  /** False = even the 100% day threshold fell short of the target. */
  reached: boolean;
  /** The windows in FILL order the counter ran with. */
  windows: number[];
}

/** Response for GET /mov-ave-spread/rsi-periods — the code's periods
 *  under the incremental counter at the picked pct + fill order. */
export interface MovAveSpreadRsiPeriodsResponse {
  code: string;
  sec_type: MaSpreadSecType;
  periods: RsiRankPeriod[];
  /** null only when the code has no ranks rows at all. */
  meta: RsiRankPeriodsMeta | null;
}

/**
 * Response for GET /chart — the DEFAULT load: the 18 Simple-MA + EMA pair
 * series with trimmed rows, plus the ONE shared per-date tooltip-metrics
 * array. The Amt/MA pairs, OHLC extrema, streaks, and px-vol states are
 * NOT included — they load on demand via /extras so the panel renders as
 * soon as the pair views are ready.
 */
export interface MovAveSpreadChartResponse {
  code: string;
  name: string;
  /** 18 pair time series (9 Simple MA + 9 EMA). */
  pairs: MovAveSpreadPairSeries[];
  /** Per-date tooltip metrics shared by every pair series — index-aligned
   *  with each pair's rows (all pairs share one date axis). ONE copy instead
   *  of duplicated into every pair's rows. */
  shared: MovAveSpreadSharedMetricsRow[];
}

// ----------------------------------------------------------------------------
// MA-Spread chart BLOCKS — per-table async loads. The default monolithic
// /chart response joins ~6 tables into a ~90-column row and fans it out into
// 18 pair series in ONE request; for a full stock history that is an ~8.5MB
// JSON whose Node-side fan-out + serialization dominates the response time
// (DB is <1s of it). The panel therefore fires three table-aligned blocks in
// PARALLEL and renders as soon as the REQUIRED pairs block lands:
//   • /chart/pairs  — stats price/MA tables + detail gaps → default chart +
//     the 9 Simple-MA chips (REQUIRED; drives the date axis)
//   • /chart/ema    — EMA detail table → the 9 EMA chips (best-effort)
//   • /chart/shared — RSI table + OHLC pivot + amt metrics → tooltip
//     metrics (best-effort; the option builder already tolerates null)
// ----------------------------------------------------------------------------

/** GET /chart/pairs — the REQUIRED block. */
export interface MovAveSpreadChartPairsResponse {
  code: string;
  name: string;
  /** 9 Simple-MA pair series (kind "price"). */
  pairs: MovAveSpreadPairSeries[];
}

/** GET /chart/ema — best-effort block: the 9 EMA pair series. */
export interface MovAveSpreadChartEmaResponse {
  code: string;
  pairs: MovAveSpreadPairSeries[];
}

/** GET /chart/shared — best-effort block: the per-date tooltip metrics. */
export interface MovAveSpreadChartSharedResponse {
  code: string;
  shared: MovAveSpreadSharedMetricsRow[];
}

/** The OHLCV input mode a money-flow row's source carried (static.label_dim
 *  'ohlcv_input' codes 0..3, decoded server-side; analysis.mov_ave_money_
 *  flow.input_mode — 2026-12-07). Most complete first: `ohlcv` = the
 *  published high/low + turnover; `close_volume` = close + turnover, no
 *  published range; `ohlc_only` = the published range without turnover;
 *  `close_only` = the close alone (VWAP / MFI need turnover, CMF / A-D
 *  the range as well — the availability verdict reads these counts). */
export type OhlcvInputMode = "ohlcv" | "close_volume" | "ohlc_only" | "close_only";

/** One row of the "money_flow" extras group: analysis.mov_ave_money_flow
 *  (one row per source-price day — the mov_ave_spread pipeline's
 *  money_flow step) with the close joined from the sec_type's bars
 *  source. Every rolling value counts the last N VALID rows (a day
 *  without turnover / a published range is NULL itself and never breaks
 *  the window): vwap_20 / vwap_60 the rolling turnover-weighted price,
 *  vwap_month the same since the calendar month's first row, vwap_20_sd
 *  the volume-weighted σ around vwap_20 and vwap_20_dev the close's
 *  distance from it in those σ; mfi_W the Money Flow Index (0..100,
 *  signed-turnover flow); ad_mfv the day's accumulation/distribution
 *  money-flow volume ((2C−H−L)/(H−L) × turnover); cmf_W the Chaikin
 *  Money Flow (Σ ad_mfv / Σ turnover, −1..1); ad_osc the A/D oscillator
 *  (EMA3 − EMA10 of the A/D line); ad_line the A/D line itself (the
 *  cumulative Σ ad_mfv — a window sum at read time, NULL before the
 *  first row that publishes a range). NULL where the day's source lacks
 *  the indicator's inputs. */
export interface MovAveSpreadMoneyFlowRow {
  date: string;
  close: number | null;
  input_mode: OhlcvInputMode;
  vwap_20: number | null;
  vwap_60: number | null;
  vwap_month: number | null;
  vwap_20_sd: number | null;
  vwap_20_dev: number | null;
  mfi_6: number | null;
  mfi_10: number | null;
  mfi_14: number | null;
  mfi_20: number | null;
  ad_mfv: number | null;
  cmf_10: number | null;
  cmf_20: number | null;
  cmf_50: number | null;
  ad_osc: number | null;
  ad_line: number | null;
  /** The BASE statistics the indicators are computed from (the view
   *  computes them from the joined bars source; the MA-Spread page's
   *  Money-Flow Bases group draws them): tp the typical price
   *  (h+l+c)/3 where the range publishes, else the close (the VWAP /
   *  MFI price basis); turnover the day's trading amount (亿 — the
   *  volume basis every family weights by; NULL on industry / macro);
   *  signed_flow turnover × SIGN(tp − tp_prev) — MFI's raw ±turnover
   *  (0 on a tie, NULL while either TP reading is unknown or there is
   *  no turnover); mfm (2·close − high − low)/(high − low), the close's
   *  position inside the day's range in [−1, +1] (the CMF / A-D
   *  direction; NULL where no range publishes or the bar is
   *  zero-range). */
  tp: number | null;
  turnover: number | null;
  signed_flow: number | null;
  mfm: number | null;
}

/** The four money-flow indicator families — the Short-Term Movs signal
 *  families over analysis.mov_ave_money_flow (signal_type vwap / mfi /
 *  cmf / ad, 2026-12-07), in registry order. */
export const MONEY_FLOW_FAMILIES = ["vwap", "mfi", "cmf", "ad"] as const;
export type MoneyFlowFamily = (typeof MONEY_FLOW_FAMILIES)[number];

/** Why a money-flow family is not computable for a security (the API's
 *  verdict token off the input-mode counts; the UI owns the display
 *  word): no_data = the code has no money-flow rows (the step has not
 *  built it); no_turnover = the source publishes no trading amount
 *  (VWAP / MFI, and CMF / A-D, need turnover); no_range = the source
 *  publishes close + turnover only (CMF / A-D need the high/low);
 *  warmup = the inputs exist on fewer rows than the family's window. */
export type MoneyFlowUnavailableReason =
  | "no_data"
  | "no_turnover"
  | "no_range"
  | "warmup";

/** One family's availability for a security. `ready` mirrors the
 *  analysis_signals universe rule — the family's source column is
 *  defined on at least one row — so a READY family is exactly one the
 *  signals pipeline builds rules for; `reason` is null when ready. */
export interface MovAveSpreadMoneyFlowFamilyAvailability {
  family: MoneyFlowFamily;
  ready: boolean;
  /** Rows carrying the family's source column. */
  rows: number;
  /** The newest date carrying it. */
  latest_date: string | null;
  reason: MoneyFlowUnavailableReason | null;
}

/** The "money_flow" group's availability block: the security's input
 *  facts (rows, the input-mode histograms over all rows and over the
 *  trailing 60 rows) + the per-family verdict. */
export interface MovAveSpreadMoneyFlowAvailability {
  rows_total: number;
  latest_date: string | null;
  modes: Record<OhlcvInputMode, number>;
  recent_modes: Record<OhlcvInputMode, number>;
  families: Record<MoneyFlowFamily, MovAveSpreadMoneyFlowFamilyAvailability>;
}

/** The "money_flow" extras group: the security's full money-flow series
 *  (ascending by date) + the availability verdict. */
export interface MovAveSpreadMoneyFlowGroup {
  rows: MovAveSpreadMoneyFlowRow[];
  availability: MovAveSpreadMoneyFlowAvailability;
}

/** Response for GET /extras?sec_type=…&code=…&metrics=amt,ohlc — only the
 *  requested groups are present (the rest is undefined). */
export interface MovAveSpreadExtrasResponse {
  code: string;
  sec_type: MaSpreadSecType;
  /** The groups served in this response (normalized to canonical order). */
  metrics: MovAveSpreadMetric[];
  /** 5 trading-amount pair series (kind "amt"; rows are MovAveSpreadAmtRow). */
  amtPairs?: MovAveSpreadPairSeries[];
  /** Rolling-window OHLC extrema (all 7 windows), index-aligned with the
   *  chart response's pair rows. */
  ohlc?: MovAveSpreadOhlcRow[];
  /** Quantitative roof/floor level estimates per method × window
   *  (rfest group), index-aligned with the chart response's pair rows. */
  rfEstimates?: MovAveSpreadRoofFloorEstimateRow[];
  /** Roof/floor rebound-audit events (rfaudit group) — the code's
   *  recorded extremes with rebound/retest outcomes, ascending by
   *  eventDate. */
  rfRebounds?: MovAveSpreadRoofFloorRebound[];
  /** High/low band-BREAK excursion streaks, flat across all (period,
   *  pctType) combos — gates the High/Low Streaks buttons. */
  highLowStreaks?: MovAveSpreadHighLowStreak[];
  /** Per-date Price × Trading-Amount state registry rows — drives the
   *  Px-Vol States shading. */
  priceVsAmt?: MovAveSpreadPriceVsAmtDay[];
  /** Per-day OHLC gap anatomy + the top-decile wick flags + the
   *  classified pattern (analysis.mov_ave_spreads_detail_ohlc_gaps) —
   *  drives the Top-10% OHLC Days group. */
  ohlcGaps?: MovAveSpreadOhlcGapDay[];
  /** Per-date RSI history ranks (analysis.mov_ave_rsi_ranks) — drives
   *  the RSI Trends overlay's Top-% vertical shades. */
  rsiRanks?: MovAveSpreadRsiRankDay[];
  /** Per-date lookback-adaptive momentum (analysis.mov_ave_momentum) —
   *  drives the Momentum overlay's fixed + adaptive term lines. */
  momentum?: MovAveSpreadMomentumDay[];
  /** Per-date MA-chain alignment (analysis.mov_ave_spreads_detail's
   *  alignment_score/state) — drives the Alignment section's trajectory
   *  chart + verdict chip. */
  alignment?: MovAveSpreadAlignmentDay[];
  /** Per-date money-flow indicators (VWAP / MFI / CMF / A-D over
   *  analysis.mov_ave_money_flow) + the per-family availability verdict
   *  (money_flow group) — the Short-Term Movs money-flow signal picks'
   *  trigger-source chart and disabled-button reasons. */
  moneyFlow?: MovAveSpreadMoneyFlowGroup;
}

/** The five-leg MA-chain alignment verdict (static.label_dim
 *  'ma_alignment' codes, decoded server-side): all five legs of
 *  close>ma5>ma20>ma60>ma120>ma252 positive = bullish 多头排列, all
 *  negative = bearish 空头排列, otherwise mixed 纠缠. */
export type MaAlignment = "bearish" | "mixed" | "bullish";

/** One row of the "alignment" extras group: the code's per-date
 *  alignment score (count of positive legs, 0..5) and its decoded
 *  verdict. NULL score = insufficient MA history (the ma252 leg not yet
 *  realized) — never a verdict. */
export interface MovAveSpreadAlignmentDay {
  date: string;
  alignment_score: number | null;
  alignment_state: MaAlignment | null;
}

/** One day's OHLC gap anatomy row (the gaps store's wide row, trimmed
 *  to what the chart group reads). Flags are the wick ≥ the code's
 *  trailing-252d 90th percentile verdicts (NULL = window too short);
 *  pattern ∈ gap_up_advance / gap_up_decline / gap_down_advance /
 *  gap_down_decline / spike_fade / flush_recover / neutral (NULL =
 *  unknown anatomy). */
export interface MovAveSpreadOhlcGapDay {
  date: string;
  gap_open: number | null;
  intra: number | null;
  uw: number | null;
  lw: number | null;
  uw_top10: boolean | null;
  lw_top10: boolean | null;
  pattern: string | null;
}

// ----------------------------------------------------------------------------
//  Analysis Commons — Forecast buckets (analysis_forecasts schema)
//
//    REMOVED 2026-10-05 with the forecast layer (tables dropped, package
//    + SQL files deleted): the signals tier's rsi-pct strategies are
//    computed in-engine and surface via the trading-signals endpoints.
//
// ----------------------------------------------------------------------------
//  Analysis Commons — PE (per-(sec_type, code, date) valuation)
//    analysis.pe / analysis.dividends   — daily raw pe / trailing-12m dividend_yield (split 2026-09)
//    PK (detail): (sec_type, code, date)
//
//    (The former annual pe_stats / dividends_stats snapshot tables were
//    removed 2026-09-28 with their only consumer, the Dividend Stats card.)
//
//    Close price is NOT stored in the analysis tables (it lives in
//    stats: index_basic_stats.close, etf_basic_stats.close,
//    stock_basic_stats.close). The chart endpoint JOINs stats live at
//    request time so the UI always shows the freshest close.
// ----------------------------------------------------------------------------
/** "industry" = the composite industry entities (code = industry_id). */
export type PeSecType = "etf" | "index" | "stock" | "industry";

/** One daily row JOINed from analysis.pe / analysis.dividends + stats close. */
export interface PeChartRow {
  /** Trading date (YYYY-MM-DD). */
  date: string;
  /** Close price from stats (index_basic_stats.close / etf adj_close /
   *  stock_basic_stats.close). NULL when the source has no close on this date. */
  close: number | null;
  /** Raw PE ratio (analysis.pe.pe — all sec_types; NULL on
   *  no-earnings / invalid-PE days). */
  pe: number | null;
  /** Trailing-12m dividend yield (D/P) as a fractional ratio (0.035 = 3.5%). */
  dividend_yield: number | null;
}

/** Response for GET /api/analysis/pe/chart. */
export interface PeChartResponse {
  code: string;
  name: string;
  rows: PeChartRow[];
}

// ----------------------------------------------------------------------------
//  PE ratio vs benchmark (analysis.pe_ratio) — per-(sec_type, code, date)
//    ratio of the code's RAW pe to the benchmark's (SSE Composite
//    000001) RAW pe on the same date, computed by
//    analysis.pe_and_dividends' pe stage (pe/ratio.py). > 1 = valued
//    richer than the benchmark; < 1 = cheaper; scale-free.
// ----------------------------------------------------------------------------

/** One daily row: the code's ratio + the benchmark's own PE level,
 *  both on the benchmark's date axis (a ratio row can only exist where
 *  the benchmark has a pe row). NULL pe_ratio = a real gap (the
 *  security has no pe / ratio leg that day). */
export interface PeRatioRow {
  /** Trading date (YYYY-MM-DD). */
  date: string;
  /** pe(code, date) / pe(benchmark, date) from analysis.pe_ratio. */
  peRatio: number | null;
  /** The benchmark's own raw PE (analysis.pe, sec_type index) that day. */
  benchmarkPe: number | null;
}

/** Response for GET /api/analysis/pe/ratio. */
export interface PeRatioResponse {
  code: string;
  secType: PeSecType;
  /** The benchmark the ratio divides by (the table's business
   *  definition — currently the SSE Composite). */
  benchmarkCode: string;
  /** The benchmark's display name from its identity table. */
  benchmarkName: string;
  rows: PeRatioRow[];
}

// ----------------------------------------------------------------------------
//  Analysis Commons — Dividend Deliveries (analysis.dividend_deliveries)
//    Rolling 5-year (1-year stride) dividend delivery audit per
//    (sec_type, code, window_end_date); etf + stock (an index has no
//    per-share deliveries). Built by analysis.pe_and_dividends
//    --metrics deliveries; the Dividends page renders it as the
//    "Dividend Deliveries" table under the baseline code-trend chart
//    (where the renamed analysis.dividend_est estimation curve stays as
//    the dashed "Div Est" overlay).
// ----------------------------------------------------------------------------
/** One rolling-window audit row (newest first). */
export interface DividendDeliveryRow {
  /** Window anchor: the calendar year's last data date (current year =
   *  latest close — the open window). */
  window_end_date: string;
  /** window_end_date - 5 calendar years + 1 day. */
  window_start_date: string;
  /** Delivery events (ex-date with D > 0) inside the window. */
  deliveries: number;
  /** Distinct event calendar years inside the window (0..6). */
  years_with_delivery: number;
  /** Mean of the per-event yields D / close(ex-date) (fractional). */
  avg_yield: number | null;
  /** Σ per-event D/close ÷ window span years (~5) — the window's average
   *  ANNUAL cash yield on per-event prices; NULL when no delivery. */
  annualized_yield: number | null;
  /** Σ per-event D/close over the final 365d of the window — the
   *  trailing-1-year yield as of the anchor (0 when the window has
   *  deliveries but none in the last year; NULL when no delivery). */
  latest_year_yield: number | null;
  /** Mean of the per-event eps (close/pe at the ex-date); NULL when the
   *  window has no delivery or no EPS source. */
  avg_eps: number | null;
  /** Deliveries with a same-code delivery within ±20 days of the same
   *  date one year earlier (last-year ±20d repeat rule). */
  stable_events: number;
  /** stable_events / deliveries; NULL when no delivery. */
  stability: number | null;
}

/** Response for GET /api/analysis/dividends/deliveries. */
export interface DividendDeliveriesResponse {
  code: string;
  secType: PeSecType;
  rows: DividendDeliveryRow[];
}

// ----------------------------------------------------------------------------
//  PE band-BREAK excursion streaks (analysis.pe_pct +
//  analysis.pe_pct_streaks) — the high/low streaks pattern of
//  analysis.mov_ave_high_low_pct[_streaks] applied to the pe series. A day
//  breaks out when its pe value is ABOVE its own month-band high_val
//  (high — PE is stretched vs its own trailing history) or BELOW low_val
//  (low — compressed); a streak is the maximal run of same-side break days
//  with up to 5 consecutive in-band trading days bridged (a 6-day gap or a
//  side switch ends it). (2026-09-28: PE-only — the dividend_yield half,
//  analysis.dividends_pct[_streaks], was dropped with its unused consumer
//  path.)
// ----------------------------------------------------------------------------

/** The audited series — always PE (the dividend_yield streak half was
 *  removed 2026-09-28). */
export type PeStreakMetric = "pe";

/** One band-BREAK excursion streak from analysis.pe_pct_streaks. Shipped
 *  flat for ALL (period, pctType) combos — the client filters by its
 *  nested selection. */
export interface PeStreak {
  /** Which valuation series was audited — always "pe". */
  metric: PeStreakMetric;
  /** Band lookback window in observations (252/504/756/1260). */
  period: number;
  /** Band tightness in percent (1/5/10) — the band's pct_type. */
  pctType: number;
  /** First OUT-OF-BAND day of the streak. */
  startDate: string;
  /** Last OUT-OF-BAND day of the streak (bridged in-band days may lie
   *  inside the span). */
  endDate: string;
  /** Which band leg the streak broke, derived at query time by comparing
   *  the streak's end value with its END month's band row — a streak
   *  never switches sides, so the end day's own-month band decides. */
  side: "high" | "low";
  /** Metric value on start_date. */
  startValue: number;
  /** Metric value on end_date. */
  endValue: number;
  /** Max metric value over the streak span (high streaks: the stretch's
   *  peak). */
  maxValue: number;
  /** Min metric value over the streak span. */
  minValue: number;
  /** End-month band's high_val (top edge). */
  bandHigh: number;
  /** End-month band's low_val (bottom edge). */
  bandLow: number;
  /** Trading-row count of the streak span (incl. bridged in-band days). */
  dayCount: number;
  /** Population std of day-over-day value changes in the span (the
   *  metric's own units). */
  stdDev: number;
}

/** Response for GET /api/analysis/pe/streaks. */
export interface PeStreaksResponse {
  code: string;
  name: string;
  /** Flat per-streak array, ascending by metric, period, pctType,
   *  startDate. */
  streaks: PeStreak[];
}

/** One row in the codes list (UNION of analysis.pe / analysis.dividends, latest snapshot). */
export interface ValuationCodeRow {
  code: string;
  name: string;
  first_date: string;
  last_date: string;
  n_dates: number;
  /** Latest snapshot's raw pe (NULL on no-earnings / invalid-PE days). */
  latest_pe: number | null;
  /** Latest snapshot's dividend_yield (fractional ratio). */
  latest_dividend_yield: number | null;
}

/** Response for GET /api/analysis/valuation/codes — the SHARED PE ∪
 *  Dividends universe (both analysis pages' SecCodesPageShell nav + codes). */
export interface ValuationCodesResponse {
  codes: ValuationCodeRow[];
}

// ----------------------------------------------------------------------------
//  Analysis Signals — Valuation (analysis.valuation, 2026-12-06)
//    The Valuation page is modelled on Short-Term Movs: the valuation
//    TYPE pick → the RULES panel ABOVE the chart → one VALUATION CURVE
//    per rule (a type with several rules draws several curves) → the
//    PERFORMANCE HISTORY BELOW the chart. A rule is a
//    (valuation_type, valuation_sub_type) pair; its params are set by
//    the performance evaluation (never typed from the page) and ship
//    NONE as a start. No gradient, no trigger.
//    Field names are snake_case (data_viz/api/CONTRACTS.md §3).
// ----------------------------------------------------------------------------
/** The sec_types the Valuation page exposes — the equity scopes plus the
 *  debt curve domain. */
export type ValuationSecType = "etf" | "index" | "stock" | "industry" | "debt";

/** The rule's VALUATION CURVE as the pipeline's document declares it:
 *  which analysis.valuation column the curve reads, its unit, its chart
 *  axis and its series label. */
export interface ValuationCurveSpec {
  source: "value" | "pct_rank";
  unit: "ratio" | "bp" | "percentile";
  axis: "left" | "right";
  label: string;
}

/** One rule document (analysis.valuation_rules.rules of the GENERAL row,
 *  written by analysis.valuation): a (valuation_type,
 *  valuation_sub_type) pair with its curve, its reading and how the
 *  reading is tested. */
export interface ValuationRuleDocument {
  valuation_type: string;
  valuation_sub_type: string;
  /** The one-sentence knowledge line (the rules panel's meaning). */
  meaning: string;
  curve: ValuationCurveSpec;
  /** Which end of the curve is cheap — stated, never inverted (PE: the
   *  low end; the debt spreads: the high end — a wide spread is the bond
   *  cheap). A side is a READING, never a trigger. */
  reading: { cheap_end: "low" | "high"; note: string };
  /** How the reading is EVALUATED — the DATED FORECAST RUNS behind
   *  analysis.valuation_performance (user-directed 2026-12-07 "the
   *  history run is for on a history date to do forecast" / "remove
   *  legacy lookback implementation"): a run stands on a history date and
   *  states, per horizon and TARGET, the HIGH and the LOW the target
   *  curve reaches after it (valuation forecasts extremes, never a
   *  direction; nothing looks back — the zone-entry statistics were
   *  removed 2026-12-07). */
  evaluation: {
    kind: string;
    /** The primary measured curve (`curve` — the rule's own valuation
     *  curve). */
    target: "curve";
    /** The curve target's mode: null = a no-benchmark curve (the PE
     *  level); `treasury` / `policy` = a curve that already carries its
     *  benchmark offset (a yield spread); `earnings_yield` = offset
     *  against the SSE Composite's earnings yield (the debt-side reverse
     *  premium). All are measured alike. */
    benchmark: "treasury" | "policy" | "earnings_yield" | null;
    /** How an extreme is stated vs the date: `pct` = a % change of the
     *  level (a ratio curve / a price chain), `bp` = a bp change (a
     *  spread curve / a raw yield). */
    change_unit: "pct" | "bp";
    /** The run cadence: `month_end` — each month's last row of the
     *  curve is one run. */
    stride: "month_end";
    /** The forecast horizons in rows, keyed by their 'valuation_horizon'
     *  label ({1y: 252, 2y: 504, 3y: 756, 5y: 1260}). */
    horizons_rows: Record<string, number>;
    /** Each side is the outer `zone_frac` of the own-history rank
     *  (0.10 = the outer 10%) — the side IN FORCE on a run's date. */
    zone_frac: number;
    /** The rows that must follow a run's date before its forecast is
     *  stated — one month (21 = 252 / 12); below it the run is EMPTY
     *  (user-directed "ok to set empty if less than one month"). */
    min_rows: number;
    /** The SECOND target dim (2026-12-07, user-directed "add another dim
     *  for underlying curve not pe no benchmark the curve 1,2,3,5 year
     *  highs and lows"): the security's UNDERLYING movement curve, NO
     *  benchmark — the raw close / the industry composite, the source
     *  daily-change chain (etf / stock) on equity as a % change; the
     *  series' raw yield in bp on debt. Same horizons and month-end
     *  stride as the curve target. */
    underlying: {
      target: "underlying";
      benchmark: null;
      change_unit: "pct" | "bp";
      note: string;
    } | null;
    expectation: Record<string, string>;
    measures: string[];
    note: string;
  };
  note: string;
}

/** One DATED FORECAST RUN row of a rule at one horizon
 *  (analysis.valuation_performance): the run stands on the month end
 *  `date` and states the forward HIGH / LOW the TARGET curve reaches
 *  over the NEXT horizon rows after it — the history is a forecast made
 *  on a history date (user-directed 2026-12-07 "the history run is for on
 *  a history date to do forecast"). Nothing looks back. */
export interface ValuationPerformanceRow {
  /** The run's date — a MONTH END (the curve's last row of that month);
   *  the forecast goes forward FROM this date. */
  date: string;
  /** The rule the run forecasts for (the valuation sub type). */
  valuation_sub_type: string;
  /** WHICH CURVE the extremes are measured on ('valuation_target'):
   *  `curve` = the rule's own valuation curve (the PE level, a spread);
   *  `underlying` = the security's underlying movement curve, no
   *  benchmark (2026-12-07). The run dates are the curve's either way. */
  target: "curve" | "underlying";
  /** The forecast horizon: its 'valuation_horizon' label (1y / 2y / 3y /
   *  5y) and the horizon in rows. */
  horizon: string;
  horizon_rows: number;
  /** The side IN FORCE on the run's date — its 'valuation_side' label
   *  (cheap / expensive: the date's own trailing rank inside that side's
   *  zone); null = neither side (or the rank still in its warm-up). A
   *  side is a reading recorded with the run, never a trigger. */
  side: "cheap" | "expensive" | null;
  /** The forecast's unit: pct (a % change of the curve's level vs the
   *  date) or bp (a bp change of a spread curve). */
  unit: "pct" | "bp";
  /** THE FORECAST: the high / low the target curve reaches over the NEXT
   *  horizon rows AFTER the date (vs the level at it). Realized once the
   *  horizon has elapsed (fwd_rows = horizon_rows); the extremes SO FAR
   *  while it has not (fwd_rows < horizon_rows — live); null = EMPTY —
   *  fewer than one month of rows (min_rows = 21) follows the date
   *  (user-directed "ok to set empty if less than one month"), or no
   *  usable value follows on the target. */
  fwd_high: number | null;
  fwd_low: number | null;
  /** SINCE THE MONTH END, HOW MANY ROWS it took to reach each extreme
   *  over the window time (2026-12-07, user-directed "split the window
   *  to show since monthly end, how many days to pass to reach max/min
   *  over the window time"): the grid-row offset AFTER the run's date at
   *  which the target curve FIRST reaches fwd_high / fwd_low — the first
   *  occurrence (ties keep the earliest; 1 = the very next row after the
   *  date; the curve's own row grid, 252 rows = 1y). On a live window
   *  the offset is within the rows so far and can still move as rows
   *  arrive. Null wherever the extreme itself is null. */
  fwd_high_rows: number | null;
  fwd_low_rows: number | null;
  /** How many rows of the forward window exist at write time
   *  (horizon_rows = the forecast is complete; less = live or, below
   *  one month, empty). */
  fwd_rows: number;
  /** The forecast definition the run was written under (kind, target,
   *  benchmark, change_unit, stride, horizons_rows, zone_frac, min_rows,
   *  cheap_end). */
  rule_params: Record<string, unknown>;
  /** When the run row was first written ("YYYY-MM-DD HH:mm",
   *  Asia/Shanghai — the DB stores UTC). */
  created_at: string | null;
}

/** One valuation RULE — a (valuation_type, valuation_sub_type) pair of
 *  one security: the general document with the general params overlaid
 *  by the security's own (the performance evaluation's write), plus the
 *  newest measured evidence. */
export interface ValuationRule {
  valuation_type: string;
  valuation_sub_type: string;
  /** The rule's class name (ValuationRule). */
  rule_entry: string;
  /** The GENERAL rule document (JSON); null when the pipeline has not
   *  built the rule yet. */
  document: ValuationRuleDocument | null;
  /** The params in force — the general's overlaid with the security's
   *  own. Never typed from the page; {} = none (the shipped state). */
  params: Record<string, unknown>;
  /** Whether the security carries its own params row. */
  has_code_params: boolean;
  /** The security's newest valuation row date of the rule's type — the
   *  chart's curve of this rule exists through this date; null = the
   *  security carries no curve of the type (not computed, or structurally
   *  undefined — the treasury curve has no spread to itself). The page's
   *  type pick lands on the first type whose curve exists. */
  curve_last_date: string | null;
  /** The latest date's run per (target, horizon) — the curve target
   *  first, then the underlying (horizon order inside a target); empty =
   *  not evaluated yet (no completed month on the curve). The newest
   *  run's forecast can be EMPTY — under one month of rows since it. */
  performance: ValuationPerformanceRow[];
  /** The newest write of either row (ISO). */
  updated_at: string | null;
}

/** Response for GET /api/analysis/valuation/rules — every rule of one
 *  (sec_type, code), all valuation types (server-ordered: valuation
 *  type, sub type). */
export interface ValuationRulesResponse {
  sec_type: ValuationSecType;
  code: string;
  rules: ValuationRule[];
}

/** One point of a valuation curve: the rule's own value (its curve.source
 *  column, in its unit — the chart's ABSOLUTE read) and the substrate's
 *  own-history trailing percentile at that date (0..1 — the chart's %
 *  read; null inside the rank window's warm-up head). */
export interface ValuationCurvePoint {
  date: string;
  /** The curve's level in its unit (PE ratio; a spread in bp). */
  value: number;
  /** The level's own-history trailing percentile, 0..1. */
  pct_rank: number | null;
}

/** ONE RULE's valuation curve — the series the chart draws for the rule
 *  (the rule document's curve spec + its points, oldest first). */
export interface ValuationCurve {
  /** The rule the curve belongs to (the valuation sub type). */
  valuation_sub_type: string;
  /** The chart series name (the legend). */
  label: string;
  source: "value" | "pct_rank";
  unit: "ratio" | "bp" | "percentile";
  axis: "left" | "right";
  points: ValuationCurvePoint[];
}

/** Response for GET /api/analysis/valuation/curves — one curve per rule
 *  of the picked valuation type (several rules under a type = several
 *  curves) — plus the freshness pair the page's ad-hoc run button reads
 *  (the AnalysisRunButton convention: no curve, or a curve ending
 *  before the source, offers the single-security run). */
export interface ValuationCurvesResponse {
  sec_type: ValuationSecType;
  code: string;
  valuation_type: string;
  curves: ValuationCurve[];
  /** The substrate's newest date for this security + type; null = no
   *  valuation row exists. */
  last_date: string | null;
  /** The SOURCE's newest date (analysis.pe / the curve's published
   *  spread): the date the curve must reach to be up to date; null =
   *  the source itself has nothing for this security (no run helps). */
  source_last_date: string | null;
}

/** Response for GET /api/analysis/valuation/performance — the
 *  PERFORMANCE HISTORY of one valuation type's rules, newest first
 *  (empty until the rule has a matured entry on a side). */
export interface ValuationPerformanceResponse {
  sec_type: ValuationSecType;
  code: string;
  valuation_type: string;
  rows: ValuationPerformanceRow[];
}

// ----------------------------------------------------------------------------
//  Analysis Signals — Risks (analysis_signals.risk, 2026-12-08)
//    Structural twin of Analysis Signals — Valuation, modelled on Short-Term
//    Movs: the risk TYPE pick → the RULES panel ABOVE the chart → one RISK
//    CURVE per rule → the PERFORMANCE HISTORY BELOW the chart. v1 sets up
//    risk_type = "margin" (margin financing balance 融资余额 imported
//    verbatim from the margins analytics; sub_type = "balance"; sides =
//    high / low — the generic positional pair, user-directed 2026-12-11
//    "in analysis signals risks, the side is only named high/low") and
//    2026-12-12 risk_type = "roof_floor_gap" (the MA-Spread Roof/Floor
//    Gaps import — the close's range position; sub_types split to ONE
//    RULE PER DAY RANGE in both families 2026-12-13, user-directed
//    "for Roof/Floor Gaps · range position, also split to 60d, 120d,
//    252d and 504d to map Roof/Floor Gaps · slope":
//    range_position_60d..range_position_504d mapping slope_60d..
//    slope_504d; the etf / index / stock scopes).
//    Field names are snake_case (data_viz/api/CONTRACTS.md §3).
// ----------------------------------------------------------------------------
/** The sec_types the Risks page exposes — the three EQUITY scopes
 *  (etf / index / stock, risk type 1 roof_floor_gap), the industry
 *  scope (risk type 0 margin on its per-member-NORMALIZED curve + the
 *  gap family) and the EXCHANGE scope (risk type 0 margin on the two
 *  venues' OFFICIAL market-wide totals, codes 'SS' / 'SZ'; 2026-12-12,
 *  user-directed "for analysis signals risk margin, only industry and
 *  exchange are included, remove other scopes" — the margin type's two
 *  scopes). */
export type RiskSecType = "etf" | "index" | "stock" | "industry" | "exchange";

/** The rule's RISK CURVE as the pipeline's document declares it: which
 *  analysis_signals.risk column the curve reads, its unit, chart axis
 *  and series label. */
export interface RiskCurveSpec {
  source: "value" | "pct_rank";
  unit: "yuan" | "ratio" | "bp" | "percentile" | "percent";
  axis: "left" | "right";
  label: string;
}

/** One rule document (analysis_signals.risk_rules.rules of the GENERAL row,
 *  written by analysis.analysis_signals.risks): a (risk_type,
 *  risk_sub_type) pair with its curve, its high/low reading (the sides are
 *  the generic positional pair; ``leveraged_end`` states which end carries
 *  the rule's risk reading; ``side_words`` the rule's OWN word per end
 *  when the leveraged/deleveraged pair does not apply) and its
 *  forward-extremes evaluation. */
export interface RiskRuleDocument {
  risk_type: string;
  risk_sub_type: string;
  /** The rule's SOURCE window in trading days (the ma-spread roof/floor
   *  period the curve folds — the range position 252, each slope rule
   *  its day range); NULL for rules without a windowed range source
   *  (the margin balance). The curves service passes it as the
   *  source_frontier view's source_window arg. */
  window_days?: number | null;
  /** The one-sentence knowledge line (the rules panel's meaning). */
  meaning: string;
  curve: RiskCurveSpec;
  /** Which end of the curve carries the rule's risk reading — stated,
   *  never inverted (for the margin balance: the HIGH end is the
   *  leveraged side, LOW the deleveraged one; for the roof/floor gap:
   *  HIGH roof-pressed, LOW floor-tested, via side_words). The SIDES
   *  themselves are the generic positional pair high / low; a side is a
   *  READING, never a trigger. */
  reading: {
    leveraged_end: "low" | "high";
    note: string;
    side_words?: Record<string, string> | null;
  };
  /** How the reading is EVALUATED — the DATED FORECAST RUNS behind
   *  analysis_signals.risk_performance: a run stands on each month end
   *  and states, per horizon and TARGET, the forward HIGH and LOW reached
   *  over the next 1y / 2y / 3y / 5y rows. change_unit: pct = a % change
   *  of the level, bp = a basis-point change, pp = a percentage-point
   *  move (the roof/floor gap's range position). */
  evaluation: {
    kind: string;
    target: "curve";
    benchmark: null;
    change_unit: "pct" | "bp" | "pp";
    stride: "month_end";
    horizons_rows: Record<string, number>;
    zone_frac: number;
    min_rows: number;
    underlying: {
      target: "underlying";
      benchmark: null;
      change_unit: "pct" | "bp";
      note: string;
    } | null;
    expectation: Record<string, string>;
    measures: string[];
    note: string;
  };
  note: string;
}

/** One DATED FORECAST RUN row of a risk rule at one horizon
 *  (analysis_signals.risk_performance). */
export interface RiskPerformanceRow {
  date: string;
  risk_sub_type: string;
  target: "curve" | "underlying";
  horizon: string;
  horizon_rows: number;
  side: "high" | "low" | null;
  unit: "pct" | "bp" | "pp";
  fwd_high: number | null;
  fwd_low: number | null;
  fwd_high_rows: number | null;
  fwd_low_rows: number | null;
  fwd_rows: number;
  rule_params: Record<string, unknown>;
  created_at: string | null;
}

/** One risk RULE — a (risk_type, risk_sub_type) pair of one security. */
export interface RiskRule {
  risk_type: string;
  risk_sub_type: string;
  rule_entry: string;
  document: RiskRuleDocument | null;
  params: Record<string, unknown>;
  has_code_params: boolean;
  curve_last_date: string | null;
  performance: RiskPerformanceRow[];
  updated_at: string | null;
}

/** Response for GET /api/analysis/signals/risks/rules. */
export interface RiskRulesResponse {
  sec_type: RiskSecType;
  code: string;
  rules: RiskRule[];
}

/** One point of a risk curve: the level (e.g. margin balance in yuan) and
 *  its own-history trailing percentile (0..1; null inside the warm-up). */
export interface RiskCurvePoint {
  date: string;
  value: number;
  pct_rank: number | null;
}

/** ONE RULE's risk curve (spec + points, oldest first). */
export interface RiskCurve {
  risk_sub_type: string;
  label: string;
  source: "value" | "pct_rank";
  unit: "yuan" | "ratio" | "bp" | "percentile" | "percent";
  axis: "left" | "right";
  points: RiskCurvePoint[];
}

/** Response for GET /api/analysis/signals/risks/curves. */
export interface RiskCurvesResponse {
  sec_type: RiskSecType;
  code: string;
  risk_type: string;
  curves: RiskCurve[];
  /** The SECOND chart's curves — the two exchanges' own margin balance
   *  curves (the exchange scope's balance rule at codes SS / SZ), a
   *  chart of their own below the industry margin plot; null on every
   *  other scope / type (2026-12-17, user-directed "revert to plot as
   *  two exchange curve, no mean curve; then migrate to set up a 2nd
   *  plot chart not in the same plot as the industry margin"). */
  exchange_curves?: RiskCurve[] | null;
  last_date: string | null;
  source_last_date: string | null;
}

/** Response for GET /api/analysis/signals/risks/performance. */
export interface RiskPerformanceResponse {
  sec_type: RiskSecType;
  code: string;
  risk_type: string;
  rows: RiskPerformanceRow[];
}

// ----------------------------------------------------------------------------
//  Analysis Signals — Trends & Regimes
//    (analysis_signals.trend_regimes_rules; 2026-12-14, the tier renamed
//    from "metadata" 2026-12-16)
//    The page DESCRIBES THE DAY SIGNAL META — the per-(security, day)
//    CONTEXT states the signal rules split on: the price trend, the market
//    regime and the MA-chain alignment. Modelled on Valuation: the
//    trend-regime TYPE pick → the RULES panel ABOVE the chart → one
//    day-state SERIES per rule → the STATE-RUN HISTORY BELOW the chart. A
//    rule is a (trend_regime_type, trend_regime_sub_type) pair whose
//    document names its UNDERLYING — an EXISTING store imported as the
//    display's source and never recomputed (no substrate table, no
//    forecast, no trigger: a state is a day context). The rules ship no
//    params.
//    Field names are snake_case (data_viz/api/CONTRACTS.md §3).
// ----------------------------------------------------------------------------
/** The sec_types the Trends & Regimes page exposes — the equity scopes
 *  plus the industry composites (the underlying stores' scopes). */
export type TrendRegimesSecType = "etf" | "index" | "stock" | "industry";

/** One companion column of a rule's underlying shown beside the state —
 *  the evidence the state was classified from (the regime's vol_z / amt_z
 *  z-scores; the alignment's 0..5 score). */
export interface TrendRegimesEvidenceColumn {
  column: string;
  label: string;
  unit: string;
  note: string;
}

/** One day STATE of a rule's underlying column: its static.label_dim code,
 *  its label word and what the state means. */
export interface TrendRegimesStateSpec {
  code: number;
  label: string;
  meaning: string;
}

/** One rule document (analysis_signals.trend_regimes_rules.rules of the GENERAL
 *  row, written by analysis.analysis_signals.trend_regimes): a (trend_regime_type,
 *  trend_regime_sub_type) pair with its underlying, its day states and how the
 *  rule is read. */
export interface TrendRegimesRuleDocument {
  trend_regime_type: string;
  trend_regime_sub_type: string;
  /** The one-sentence knowledge line (the rules panel's meaning). */
  meaning: string;
  /** THE UNDERLYING the rule displays — the EXISTING store, imported
   *  verbatim: the table and state column the API's sql views read, the
   *  static.label_dim domain the state code decodes through, the pipeline
   *  that writes it, and the companion evidence columns. */
  underlying: {
    table: string;
    column: string;
    label_domain: string;
    owner: string;
    /** The chart series name (the lane / legend title). */
    label: string;
    evidence: TrendRegimesEvidenceColumn[];
    note: string;
  };
  /** The day STATES the column takes, each with its meaning; what a
   *  missing / NULL state reads as. A state is a day CONTEXT, never a
   *  trigger — the trend-regime rules fire nothing. */
  reading: {
    states: TrendRegimesStateSpec[];
    null_state: string;
    note: string;
  };
  /** How the rule is READ — the stored states themselves (imported, never
   *  recomputed): the latest day's state, its run, each state's share of
   *  the days, and the history as contiguous same-state runs. No forecast,
   *  no measured performance. */
  evaluation: {
    kind: "imported_states";
    recomputed: false;
    stride: "day";
    measures: string[];
    history: "state_runs";
    expectation: Record<string, string>;
    note: string;
  };
  note: string;
}

/** One state's share of the underlying's days on record. */
export interface TrendRegimesStateShare {
  state: string;
  days: number;
  /** days / the underlying's total days (0..1). */
  share: number;
}

/** The latest day's state and how long it has held. */
export interface TrendRegimesLatest {
  date: string;
  /** The state's label word; null = the underlying's NULL state (the
   *  alignment's insufficient MA history). */
  state: string | null;
  /** The underlying rows the latest state has held — the length of the
   *  current same-state run. */
  run_days: number;
}

/** One trend-regime RULE — a (trend_regime_type, trend_regime_sub_type) pair of one
 *  security: the general document, the general params overlaid by the
 *  security's own, and the evidence read off the underlying's stored day
 *  states (nothing computed). */
export interface TrendRegimesRule {
  trend_regime_type: string;
  trend_regime_sub_type: string;
  /** The rule's class name (TrendRegimeRule). */
  rule_entry: string;
  /** The GENERAL rule document (JSON); null when the pipeline has not
   *  built the rule yet. */
  document: TrendRegimesRuleDocument | null;
  /** The params in force — the general's overlaid with the security's
   *  own. Never typed from the page; {} = none. */
  params: Record<string, unknown>;
  /** Whether the security carries its own params row. */
  has_code_params: boolean;
  /** The underlying's newest date for this security — the rule's series
   *  exists through this date; null = the security carries no rows of the
   *  underlying (outside the owning pipeline's scope). The page's type
   *  pick lands on the first type with a series. */
  series_last_date: string | null;
  /** The latest day's state + its run; null = no underlying rows. */
  latest: TrendRegimesLatest | null;
  /** Each state's days and share of the days on record — the document's
   *  state order (a state with no day reads 0). */
  states: TrendRegimesStateShare[];
  /** Each state's run-duration audit (the trailing-5y completed runs:
   *  mean / std / median / top-20% cutoff + the live run's reading), in
   *  the document's state order. */
  duration_audit: TrendRegimesDurationStat[];
  /** The audit window's calendar length (the 5y lookback cap). */
  audit_window_days: number;
  /** The newest write of either row (ISO). */
  updated_at: string | null;
}

/** Response for GET /api/analysis/signals/trend-regimes/rules — every rule of
 *  one (sec_type, code), all trend-regime types (server-ordered). */
export interface TrendRegimesRulesResponse {
  sec_type: TrendRegimesSecType;
  code: string;
  rules: TrendRegimesRule[];
}

/** One day of a rule's underlying: its state (the decoded label; null =
 *  the underlying's NULL state) and the companion evidence values, in the
 *  document's evidence-column order. */
export interface TrendRegimesSeriesPoint {
  date: string;
  state: string | null;
  evidence: Array<number | null>;
}

/** One contiguous same-state RUN of a rule's series. */
export interface TrendRegimesStateRun {
  state: string | null;
  start_date: string;
  end_date: string;
  /** The underlying rows in the run (traded days). */
  days: number;
  /** The run's length percentile vs its state's other audit-window runs
   *  (share strictly shorter, 0..1, the run itself left out); null = no
   *  reference runs or the NULL state. */
  pct: number | null;
  /** (days - state mean) / state std of the audit window; null when the
   *  state's std is undefined (fewer than two runs). */
  z: number | null;
  /** The run is at least as long as the state's top-20% cutoff (and the
   *  state carries >= TOP20_MIN_RUNS reference runs). */
  top20: boolean;
}

/** ONE STATE's run-duration audit — how long the state typically holds
 *  before it ends, read off the completed same-state runs inside the
 *  audit window (the trailing five years of the series' own rows, the
 *  5y lookback cap; the live run is never in its own reference
 *  population). */
export interface TrendRegimesDurationStat {
  state: string;
  /** Completed (ended) runs of the state in the window. */
  n_runs: number;
  mean_days: number | null;
  /** Sample std over the completed runs (ddof 1); null under two runs. */
  std_days: number | null;
  median_days: number | null;
  /** The top-20% cutoff — the empirical q80 of the completed runs'
   *  lengths; a run at or past it sits in the longest fifth. */
  top20_min_days: number | null;
  max_days: number | null;
  /** The CURRENT (live) run of the state: its length, its percentile vs
   *  the completed runs (share strictly shorter, 0..1; null with no
   *  reference) and the top-20% flag. */
  live_days: number | null;
  live_pct: number | null;
  live_top20: boolean;
}

/** ONE RULE's day-state series — what the chart draws for the rule: its
 *  points oldest first, and its same-state runs NEWEST first (the history
 *  below the chart), each annotated with its duration audit. */
export interface TrendRegimesSeries {
  /** The rule the series belongs to (the trend-regime sub type). */
  trend_regime_sub_type: string;
  /** The lane / legend title (the document's underlying.label). */
  label: string;
  /** The static.label_dim domain the state labels come from. */
  label_domain: string;
  /** The evidence columns' display labels, in point.evidence order. */
  evidence_labels: string[];
  points: TrendRegimesSeriesPoint[];
  runs: TrendRegimesStateRun[];
  /** The run-duration audit per state, in the document's state order. */
  duration_audit: TrendRegimesDurationStat[];
  /** The audit window's length in calendar days (the 5y lookback cap).
   *  The window ends at the series' own newest row. */
  audit_window_days: number;
  /** The underlying's newest date; null = no rows for this security. */
  last_date: string | null;
}

/** One daily close of the security's bars source — the day-states chart's
 *  close lane (dates oldest first; the industry composite carries its
 *  rebased-to-100 mean close). */
export interface TrendRegimesClosePoint {
  date: string;
  close: number;
}

/** Response for GET /api/analysis/signals/trend-regimes/series — one series
 *  per rule of the picked trend-regime type + the security's close series
 *  (the chart's close lane; empty = the bars source holds none). */
export interface TrendRegimesSeriesResponse {
  sec_type: TrendRegimesSecType;
  code: string;
  trend_regime_type: string;
  series: TrendRegimesSeries[];
  closes: TrendRegimesClosePoint[];
}

// ----------------------------------------------------------------------------
//  Analysis Signals — Custom (analysis_signals.{custom_rules,
//  custom_signals}; 2026-12-10; CELL MIGRATION 2026-12-11 — the rules
//  rows carry the Short-Term Movs rules panel's column grammar with
//  BOTH context axes stamped the constant pooled 'all' ("in simple,
//  no trend, just all"), fired as defined (validity is the signal
//  tier's side bar restated informationally, never a gate).
//  Rules: open_close_gap (sub type 6600), ema6_slope_gap (6601) and
//  ema6_slope_deacceleration (6603, 2026-12-12 as the SELL-ONLY
//  ema6_slope_drop; renamed + given the BUY mirror the same day — the
//  turn sub type 6602 ema6_slope_turn REMOVED 2026-12-12) and the
//  NO-ACTION rule no_jump (6604, 2026-12-13): a close-to-close gap
//  beyond 4.5σ of its own trailing 2-year (510-row) std records TWO
//  rows — NO BUY and NO SELL — at a fixed NEGATIVE confidence.
//  THE ONE-SIDED NO-ACTION RULES (6605..6609, 2026-12-13) resolve the
//  jump day by its PRIOR KNOWLEDGE (the prior-5-row EMA6 move, the
//  day's turnover vs its own normal, the ETF universe's jump breadth;
//  no_panic_sell reads a NON-jump day's distance below its EMA6):
//  each records ONE row — the action it advises against — and no_jump
//  keeps only the direction-neutral remainder of the jump days.
// ----------------------------------------------------------------------------

/** The custom tier's equity-only scopes (the rule reads open/close). */
export type CustomSecType = "etf" | "index" | "stock";

/** The rule_params payload of a custom_rules row: the constant rule
 *  definition + the informational measured digest of the CELL + the
 *  informational gate reading. The gap machinery (gap_bar /
 *  gap_std_window / gap_std_min_periods) is shared by every rule —
 *  open_close_gap + ema6_slope_gap read the day's gap UNDER their
 *  bar, ema6_slope_deacceleration reads the same gauge but fires
 *  BEYOND its bar; the stretch constants are the rule's own —
 *  open_close_gap's displacement and stretch fields, the gap rule's
 *  slope_stretch_days, or the deacceleration rule's slope-average
 *  fields (slope_avg_*). */
export interface CustomRuleParams {
  kind: string;
  /** THE trigger bar (σ): the trigger day's gap reading (the larger of
   *  its two gauge readings) sits below it — what the stretch days
   *  carry beyond it is the rule's own reading (a directional-gap day
   *  for open_close_gap). ema6_slope_deacceleration (6603) inverts
   *  the reading: its fires sit BEYOND the bar (excess positive). */
  gap_bar?: number;
  gap_std_window?: number;
  gap_std_min_periods?: number;
  /** open_close_gap (6600) only — the stretch's displacement test. */
  displacement_bar?: number;
  displacement_alt_bar?: number;
  displacement_alt_days?: number;
  stretch_min_days?: number;
  stretch_majority?: number;
  stretch_max_days?: number;
  /** The two gap rules (6600 + 6601) — the TRIGGER-DAY condition of the
   *  2026-12-13 rule study (user-directed "study improvements ... by
   *  adding more conditions ... within 20% signal count changes"): the
   *  episode's FIRST quiet / narrow day decides — the BUY day must not
   *  close in the top (1 − close_pos_max) of its range ((close − low) /
   *  (high − low) < close_pos_max), the SELL day's turnover must stay
   *  under turnover_max × its own trailing turnover_mean_window-row
   *  mean (the day itself included, min turnover_mean_min_periods
   *  readings). A failing first day emits nothing for that episode; a
   *  missing reading never drops. Absent on rows written before the
   *  study. */
  close_pos_max?: number;
  turnover_max?: number;
  turnover_mean_window?: number;
  turnover_mean_min_periods?: number;
  /** the ema6 rules (6601 gap + 6603 deacceleration) — the EMA6-slope
   *  stretch machinery (each rule reads its own stretch fields:
   *  slope_stretch_days for the gap rule, the slope-average fields
   *  below for the deacceleration rule). */
  ema_span?: number;
  /** The EMA6 construction — 'ema'; since 2026-12-12 the EMA6 is
   *  READ from stats.*_tech_stats.ema6 (the builds' precomputed
   *  recursive EMA, recent-weighted; was an SMA5 at the rules' first
   *  build, an in-engine EMA5 for one day). */
  ma_kind?: string;
  /** ema6_slope_gap (6601) — the minimum consistent-EMA6-slope-sign
   *  stretch ending the day BEFORE the trigger. */
  slope_stretch_days?: number;
  /** ema6_slope_deacceleration (6603) — the slope's own
   *  trailing average: the trailing slope_avg_window-row MEAN of the
   *  EMA6 slope (min slope_avg_min_periods, SHIFTED 1 — the day's
   *  own slope never enters its own average). The rule's
   *  precondition is >= slope_avg_stretch_days consecutive days of
   *  slope on ONE side of this average — all ABOVE (an
   *  above-average climb, the sell side) or all BELOW (a
   *  below-average decline, the buy side) — ending the day BEFORE
   *  the trigger (2026-12-12 user-directed "slope at least two days
   *  be higher than average to trigger sells" — replaced the >= 5-day
   *  consistent-rising run; the BUY mirror added the same day). */
  slope_avg_window?: number;
  slope_avg_min_periods?: number;
  slope_avg_stretch_days?: number;
  /** ema6_slope_deacceleration (6603) — the curvature guard's
   *  noise floor: the trigger day's |curvature| (the slope's own
   *  one-row change, % of close) must have turned AGAINST the
   *  stretch by at least this — NEGATIVE on the sell side (an
   *  accelerating (positive-curvature) or almost-unchanged
   *  (below-floor) day never sells, 2026-12-12 user-directed "do not
   *  sell if curve is accelerating, or almost unchange, i.e.,
   *  curvature changes signs"), POSITIVE on the buy side (the
   *  below-average decline's deacceleration — the same-day mirror). */
  min_curv_pct?: number;
  /** ema6_slope_deacceleration (6603) — the 2026-12-12 TRIGGER
   *  ADJUSTMENTS (the study's two definition changes): the BUY fires
   *  only after a real recent decline (the 5-day EMA6 move ≤
   *  −buy_drop_min_pct), the SELL skips the rollover of an extended
   *  rally (the 10-day EMA6 move ≥ sell_ext_bar_pct) unless the climb
   *  is a vertical spike (its stretch's mean slope ≥ spike_slope_z in
   *  the slope's own trailing sigma — slope_sig_window / min
   *  slope_sig_min_periods, shifted 1). The ladder's bands: the BUY
   *  drop bands (buy_drop_bands_pct: mild / deep / crash), the SELL's
   *  young-climb bar (sell_young_bar_pct); the stretch mean slope reads
   *  its last ≤ stretch_slope_max_days days. */
  buy_drop_min_pct?: number;
  buy_drop_bands_pct?: number;
  sell_young_bar_pct?: number;
  sell_ext_bar_pct?: number;
  spike_slope_z?: number;
  slope_sig_window?: number;
  slope_sig_min_periods?: number;
  stretch_slope_max_days?: number;
  /** ema6_slope_deacceleration (6603) — the 2026-12-13 RULE STUDY's
   *  conditions (absent on rows written before it): skip_days = the
   *  prev stretch's tolerance (the ≥2 conforming days may wrap ONE
   *  non-conforming day — a pause in the run; 0 = the strict run);
   *  sell_cc_bar (σ; 0 = none) = the SELL's big day must ALSO move
   *  beyond it close-to-close; buy_turn_lag = the BUY's curvature turn
   *  may sit this many rows before the big day over an UNBROKEN stretch
   *  (0 = on the trigger day only); buy_drop10_min_pct = the BUY's
   *  10-day EMA6 drop floor (the move ≤ −3%); buy_close_pos_max = the
   *  BUY day must not close in the top (1 − 0.85) of its range. The
   *  full-turn / spike strength readings judge the unbroken stretch. */
  skip_days?: number;
  sell_cc_bar?: number;
  buy_turn_lag?: number;
  buy_drop10_min_pct?: number;
  buy_close_pos_max?: number;
  value_unit: string;
  /** The plain-language trigger sentence (engine-written). */
  condition: string;
  /** The side's CONFIDENCE LADDER (MFE20 basis 2026-12-13) — every
   *  fire's confidence is the measured MFE20 of its strength tier;
   *  the signed blend edge rides each tier's edge_bp. */
  confidence?: CustomConfidenceSpec;
  /** The informational validity digest — the signal tier's side bar
   *  (buy ≥ 0.25% / sell ≥ 0%) restated for the gap / EMA6 rules
   *  (`dir_ave_bar`); the no_jump rule's OWN premise instead (`lift` =
   *  the near-extreme rate over `n` jump days vs the ×`lift_min` bar);
   *  a one-sided no-action rule's own measured-harm reading instead
   *  (`declined` = the action advised against; its blend `dir_ave_pct`
   *  over `n` marked days below `bar_pct`, over ≥ `min_fires` days).
   *  Never a suppressor. */
  gate: {
    dir_ave_bar?: number;
    passed: boolean;
    near_days?: number;
    lift_min?: number;
    min_fires?: number;
    n?: number;
    lift?: number | null;
    declined?: string;
    bar_pct?: number;
    dir_ave_pct?: number | null;
    hit_rate?: number | null;
  };
  performance: {
    n: number;
    dir_ave_pct: number | null;
    hit_rate: number | null;
    through: string | null;
    /** no_jump — the cost of acting split by the jump's direction. */
    up?: CustomNoJumpDirection;
    down?: CustomNoJumpDirection;
    /** no_jump — the near-extreme ladder (the rule's premise on this
     *  security). */
    near?: CustomNoJumpNearLeg[];
    /** no_jump — the typical spacing of this security's jump days. */
    median_days_to_next?: number | null;
  };
  /** no_jump (6604, 2026-12-13) — the fixed NEGATIVE confidence (bp)
   *  every fire records: NO BUY / NO SELL, a severity hint, not a
   *  measured edge. */
  confidence_bp?: number;
  /** no_jump — the proof horizon in traded rows ("the next extreme
   *  comes near"). */
  near_days?: number;
  /** no_jump — the 2-year audit that set the bar (the measured
   *  record). */
  audit?: CustomNoJumpAudit;
  /** The ONE-SIDED no-action rules (6605..6609, 2026-12-13) — the ONE
   *  action the rule advises against; the other side of the same day
   *  is free. */
  declined?: "buy" | "sell";
  /** One-sided no-action rules — the line's own bars (the turnover
   *  multiple, the lone / joined breadth shares, the prior-move bars,
   *  the EMA6 distance), keyed by the engine's factor names. */
  factors?: Record<string, number | null>;
  /** One-sided no-action rules — the measured record behind the
   *  no-action table (the study window, the resolution rule, every
   *  shipped line's cells, the negatives). */
  study?: CustomNoActionStudy;
}

/** One horizon of a no_jump rule row's near-extreme ladder: on this
 *  security's jump days whose next `days` rows are realized, how often
 *  the NEXT jump day came within them (`rate`) against the same reading
 *  on its non-jump days (`base`); `lift` = rate / base. */
export interface CustomNoJumpNearLeg {
  days: number;
  n: number;
  rate: number | null;
  base: number | null;
  lift: number | null;
}

/** What acting on ONE direction of a security's jump days measured —
 *  the declined action's sign-aligned forward blend (a BUY's: a sell
 *  row reads the negation). */
export interface CustomNoJumpDirection {
  n: number;
  dir_ave_pct: number | null;
  hit_rate: number | null;
}

/** One nightly scope's reading at the chosen bar (the 2-year audit). */
export interface CustomNoJumpAuditScope {
  sec_type: string;
  jump_days: number;
  share: number;
  near: number;
  base: number;
  lift: number;
}

/** One candidate bar of the audit's sweep (pooled over the scopes). */
export interface CustomNoJumpAuditSweep {
  bar: number;
  share: number;
  near: number;
  base: number;
}

/** One horizon of the audit's pooled near-extreme ladder. */
export interface CustomNoJumpAuditHorizon {
  rows: number;
  near: number;
  base: number;
}

/** The audit's measured cost of acting on a jump day — a BUY's
 *  sign-aligned forward blend over one scope's UP / DOWN jump days. */
export interface CustomNoJumpAuditCost {
  sec_type: string;
  direction: string;
  n: number;
  dir_ave_pct: number;
  hit_rate: number;
}

/** The 2-YEAR AUDIT that set the no_jump bar — the measured record on
 *  every no_jump rule row (2026-12-13): the window, the selection
 *  rule's two legs, the sweep over the candidate bars, the per-scope
 *  reading at the chosen bar, the near-extreme ladder, the lift in
 *  every calendar year 2020..2026 and the measured cost of acting. */
export interface CustomNoJumpAudit {
  window_start: string;
  window_end: string;
  window_years: number;
  rarity_max: number;
  near_days: number;
  lift_min: number;
  sweep: CustomNoJumpAuditSweep[];
  scopes: CustomNoJumpAuditScope[];
  horizons: CustomNoJumpAuditHorizon[];
  per_year_lift: Record<string, number[]>;
  cost_of_acting: CustomNoJumpAuditCost[];
}

/** One shipped line of the no-action table as measured (2026-12-13):
 *  on one scope's `rule` days, the DECLINED action's sign-aligned
 *  forward blend — the row mean and the date-equal mean (each date one
 *  vote) in %, the row hit rate, the window's two halves (≤ 2022 /
 *  ≥ 2023) and how many of the six pre-registered lenses the action
 *  LOST on (a line ships only at 6 of 6, both halves agreeing). The
 *  no_jump rows (the remainder) carry no halves / lens count: no
 *  action is advised against there. */
export interface CustomNoActionStudyCell {
  sec_type: string;
  rule: string;
  n: number;
  dates: number;
  dir_ave_bp: number;
  deq_bp: number;
  hit_rate: number;
  h1_bp?: number | null;
  h2_bp?: number | null;
  legs_lost?: number | null;
}

/** The measured record behind the one-sided no-action rules — on
 *  every one-sided rule row (2026-12-13): the study window, the
 *  pre-registered resolution rule, every shipped line's cells and the
 *  honest negatives (readings that did NOT survive). */
export interface CustomNoActionStudy {
  window_start: string;
  window_end: string;
  resolution_rule: string;
  cells: CustomNoActionStudyCell[];
  negatives: string[];
}

/** One strength TIER of a custom rule side's confidence ladder. */
export interface CustomConfidenceTier {
  /** The ordinal the engine assigns each fire (the ladder's code). */
  code: number;
  name: string;
  /** What places a fire in the tier (engine-written). */
  condition: string;
  /** The tier's MEASURED MFE20 in integer basis points on the rule
   *  row's security type — the mean max favorable excursion within 20
   *  traded rows (the best move in the signal's direction the trade
   *  offered); positive by construction, ≥ 192bp on every tier
   *  (2026-12-13 basis, re-measured the same day on the rule study's
   *  populations: every trigger's confidence > 1.0%). */
  bp: number;
  /** The tier's SIGNED forward-blend edge on the same cells (the
   *  measured record, re-measured 2026-12-13 on the rule study's
   *  populations): a negative figure = the tier measured against the
   *  action. The measured record beside the MFE confidence — never the
   *  recorded confidence. */
  edge_bp: number;
  /** What the tier's fires record as their confidence (= `bp` — an
   *  MFE is positive by construction, so the reject/silent-band
   *  clamps of the 2026-12-12 basis never trip). */
  confidence: number;
}

/** A custom rule side's CONFIDENCE design (the rule_params
 *  `confidence` block; MFE20 basis 2026-12-13, user-directed: a
 *  trigger's confidence should exceed 1.0%): every fire's confidence
 *  is the measured MFE20 (integer bp) of its strength tier — the
 *  tier's mean max favorable excursion within 20 sessions on the rule
 *  row's security type; the signed blend edge rides each tier's
 *  `edge_bp` as the measured record. */
export interface CustomConfidenceSpec {
  kind: string;
  value_unit: string;
  /** The framework clamp's bar in bp (−200 = −2.0%): kept from the
   *  2026-12-12 contract; no MFE tier can sit below it. */
  reject_bar_bp: number;
  /** The positive clamp's cap in bp (10000 = 100%). */
  cap_bp: number;
  /** The ladder's trigger / tier constants. */
  factors: Record<string, number | number[]>;
  /** Ordered by tier code. */
  tiers: CustomConfidenceTier[];
}

/** One custom RULE — a (code, signal_sub_type, action) row of one
 *  security (one sub type carries both sides), with BOTH context axes
 *  stamped the constant pooled 'all' (user-directed "in simple, no
 *  trend, just all" — one population per side; the fires' own trend
 *  rides the events as context). */
export interface CustomRule {
  signal_type: string;
  signal_sub_type: string;
  /** The trend axis — the constant pooled 'all' (no trend split). */
  trend: string;
  /** The regime axis — the constant pooled 'all' (regime-free). */
  regime_state: string;
  action: "buy" | "sell";
  /** The informational side-bar reading (never a gate — the tier
   *  still fires as defined). */
  is_valid: boolean;
  rule_entry: string;
  params: CustomRuleParams;
  updated_at: string | null;
}

/** Response for GET /api/analysis/signals/custom/rules. Carries the
 *  freshness pair for the page's ad-hoc run button: last_date = the
 *  security's newest rules rewrite date, source_last_date = the code's
 *  newest bar date. */
export interface CustomRulesResponse {
  sec_type: CustomSecType;
  code: string;
  rules: CustomRule[];
  last_date: string | null;
  source_last_date: string | null;
}

/** One fired custom-signal event (analysis_signals.custom_signals) —
 *  the trigger day of one custom rule (the quiet day that closed a
 *  qualifying directional-gap stretch for the gap rules; the big-gap
 *  day on a deaccelerating slope run for the deacceleration rule).
 *  The breach-reading fields carry the trading-signals history
 *  contract's names (the Short-Term Movs design): excess = value −
 *  reference is NEGATIVE on the gap rules' fires (both sides fire
 *  UNDER the bar) and POSITIVE on the deacceleration rule's (it fires
 *  BEYOND its bar; the trade's direction is the action, never the
 *  excess sign), and confidence is the fire's strength tier's MEASURED
 *  MFE20 in integer bp (2026-12-13 — the ladder rides the rule row's
 *  params.confidence; the best move in the signal's direction within
 *  20 sessions, always positive ≥ 192bp; the signed blend edge stays
 *  on the rule row's tier table as the measured record). The
 *  NO-ACTION rule no_jump (6604) is the ONE exception: each jump day
 *  is a buy + a sell pair whose action reads as advice AGAINST the
 *  action (NO BUY / NO SELL) and whose confidence is the fixed
 *  NEGATIVE marker −150 (no measured tier). The one-sided no-action
 *  rules (6605..6609) are the other exceptions: ONE NO ACTION row —
 *  the action each advises against — on every day they resolve, at the
 *  same fixed NEGATIVE marker. */
export interface CustomSignal {
  date: string;
  signal_sub_type: string;
  action: "buy" | "sell";
  /** The fire day's trend state (top / bottom / rise / fall /
   *  unknown) — the rule cell's bucket the event measured into. */
  trend: string;
  /** The trigger day's gap in σ units — the LARGER of its two gauge
   *  readings (open-to-close, close-to-close); the gap rules' fires
   *  sit under the bar, the deacceleration rule's beyond it. no_jump
   *  (6604) and the four jump-day no-action rules read the CLOSE gauge
   *  alone (a close-to-close jump); no_panic_sell (6609) records the
   *  close's distance BELOW its EMA6 in %. */
  signal: number;
  /** The bar the trigger read against (0.6 / 0.4 for the gap rules;
   *  1.0 for the deacceleration rule and 4.5 for no_jump and the
   *  jump-day no-action rules — their fires sit BEYOND it; 3 = the %
   *  below the EMA6 for no_panic_sell). */
  signal_reference: number;
  /** value − reference — negative on the gap rules' fires (deeper =
   *  quieter), positive on the deacceleration rule's and every
   *  no-action rule's (the bigger the day / the distance, the higher). */
  signal_excess: number;
  /** The excess as % of the bar (excess / |reference| × 100). */
  signal_excess_pct: number | null;
  /** The fire's confidence in integer basis points — the MEASURED
   *  MFE20 of its strength tier (always positive, ≥ 192bp on every
   *  tier: the best move in the signal's direction within 20
   *  sessions). Every no-action rule's rows carry the fixed NEGATIVE
   *  marker −150 instead: the no-action reading (NO BUY / NO SELL). */
  confidence: number;
  /** The confidence as the display percent (bp / 100 → 0.18%). */
  confidence_pct: number;
  /** The qualifying stretch's first day (the rule's cutoff date);
   *  no_jump's = the code's PREVIOUS jump day (itself at the first) —
   *  so is a jump-day no-action rule's; no_panic_sell's = the code's
   *  previous day in the panic state (itself at the first). */
  cutoff_date: string;
  stretch_days: number;
  /** The stretch's qualifying-day share: open_close_gap — the down
   *  (buy) / up (sell) directional-gap-day share; ema6_slope_gap — 1.0
   *  (consistent by construction); ema6_slope_deacceleration — the
   *  above/below-average-day share of its stretch (1.0 on an unbroken
   *  run; below it when the 2026-12-13 one-skip tolerance wrapped a
   *  paused day); no_jump's = the jump-day density of the spacing from
   *  the previous extreme — the no-action rules' marked-day density of
   *  their own spacing. */
  side_share: number;
}

/** Response for GET /api/analysis/signals/custom/history (newest
 *  first). */
export interface CustomHistoryResponse {
  sec_type: CustomSecType;
  code: string;
  signals: CustomSignal[];
}

// ----------------------------------------------------------------------------
//  Analysis Commons — Market Crowdedness (analysis.market_crowdedness)
//    Per-(code, sec_type, date) crowdedness curve for indices and
//    composite industries, built by analysis.market_crowdedness
//    (database/sql/analysis/29_market_crowdedness.sql). crowdedness_score
//    = 0.5*concentration + 0.5*flow_change computed from the pool's
//    dynamic hot set = top 10% of the day's active pool by trading
//    amount, floored at 5 names. The nav/codes universe is
//    the FULL classification (stats.sec_classification type='index' +
//    stats.industry_identity entities), deliberately NOT restricted to
//    codes with rows; codes outside the pipeline scope (index side =
//    the 10 study indices) plot close + amount only. Chart rows are
//    driven by the stats close source (one row per close day) so the
//    chart always plots the code's close + trading amount; the metric is
//    LEFT JOINed live.
// ----------------------------------------------------------------------------
/** The sec_types the Market Crowdedness page exposes and the pipeline
 *  is scoped to (no etf/stock — the page toggle lists only these two). */
export type MarketCrowdednessSecType = "index" | "industry";

/** One daily chart row: stats close + trading amount with the metric
 *  LEFT JOINed (NULL on dates with no defined crowdedness row). */
export interface MarketCrowdednessChartRow {
  /** Trading date (YYYY-MM-DD). */
  date: string;
  /** Close price read live from stats (index_basic_stats.close /
   *  industry_basic_stats.mean_close, pool-'all' slice). */
  close: number | null;
  /** Trading amount in yuan, read live from stats
   *  (index_basic_stats.trading_amount /
   *  industry_basic_stats.total_trading_amount). NULL when the source
   *  has no amount on the date. */
  trading_amount: number | null;
  /** Market crowdedness (0..1, higher = more crowded) = renormalized
   *  blend 0.30*concentration_pct + 0.30*flow_pct +
   *  0.25*comovement_pct + 0.15*valuation_pct over the pillars defined
   *  on the date; each *_pct reads its pillar against the pool's own
   *  trailing-250-day history (percentile). NULL on dates with no
   *  defined row (percentile warm-up, out-of-scope codes). */
  crowdedness_score: number | null;
  /** RAW level pillar (0..1): the STABLE hot set's (top 10% by
   *  60-active-day MEAN amount, min 5 names) share of the pool's
   *  5-active-day MEAN trading amount. NULL where crowdedness_score is
   *  NULL. */
  concentration: number | null;
  /** RAW flow pillar (0..1): the hot set's share of the pool's gross
   *  increase of the 5-active-day MEAN amount (sustained multi-day
   *  inflow). NULL where crowdedness_score is NULL. */
  flow_change: number | null;
  /** RAW co-movement pillar (−1..1): mean over the hot set of the
   *  trailing-120-active-day correlation between the stock's return
   *  (pct_change, or close/prev_close where unpublished) and the
   *  pool's leave-one-out equal-weight return. NULL when no hot member
   *  has a defined correlation. */
  comovement: number | null;
  /** RAW valuation pillar (0..1, 0.5 = hot names at the pool median):
   *  mean over the hot set of each stock's pe cross-sectional
   *  percentile within the day's active pool. NULL when no hot member
   *  has a valid pe. */
  valuation: number | null;
  /** Turnover-concentration evidence (not a score input): the top 1% of
   *  the active pool by DAY amount (min 1 name) and their share of the
   *  day's pool amount. */
  top1_share: number | null;
  /** Turnover-concentration evidence: top 5% by DAY amount, share of
   *  the day's pool amount. */
  top5_share: number | null;
  /** Turnover-concentration evidence: top 10% by DAY amount, share of
   *  the day's pool amount (the pre-2026-11-01 concentration
   *  definition, kept as evidence). */
  top10_share: number | null;
  /** Turnover-concentration evidence: effective traded-name count
   *  (Σ amt)² / Σ amt² (inverse Herfindahl, 1..active_n) — how many
   *  names the pool's trading is effectively spread over. */
  effective_n: number | null;
  /** concentration vs the pool's own trailing-250-day history
   *  (percentile, 0..1) — a score input. */
  concentration_pct: number | null;
  /** flow_change vs the pool's own trailing-250-day history
   *  (percentile, 0..1) — a score input. */
  flow_pct: number | null;
  /** comovement vs the pool's own trailing-250-day history
   *  (percentile, 0..1) — a score input; NULL where comovement is
   *  NULL (the pillar drops out of the blend with its weight). */
  comovement_pct: number | null;
  /** valuation vs the pool's own trailing-250-day history (percentile,
   *  0..1) — a score input; NULL where valuation is NULL. */
  valuation_pct: number | null;
  /** 5-pool-date-ROW moving average of crowdedness_score — the ONLINE
   *  smoothing layer (raw day-over-day movement is dominated by
   *  single-day pillar noise); on a pinned variant it rolls within the
   *  variant's own series. */
  crowdedness_score_ma5: number | null;
  /** Comma-joined display names of the date's hot set (top 10% of the
   *  active pool by 60-active-day MEAN amount, min 5 names) — tooltip
   *  evidence. */
  top_stocks: string | null;
}

/** Response for GET /api/analysis/market-crowdedness/chart. */
export interface MarketCrowdednessChartResponse {
  code: string;
  name: string;
  rows: MarketCrowdednessChartRow[];
}

/** One row of the small-cap rotation study series
 *  (analysis.smallcap_rotation — built by analysis.smallcap_rotation):
 *  the 中小盘 strategy theme's equal-weight composite against BOTH its
 *  comparators — the large-cap index 沪深300 (also the crowd gauge pool)
 *  and the broad-market index 上证指数 (2026-12-17, user-directed
 *  "should study small cap vs large cap, and small cap vs broadmarket
 *  index") — beside the large-cap crowd gauge. The rotation is a SIZE
 *  rotation: after a crowd event (the gauge at >= the 80th pct of its
 *  own trailing 1260-row history) the theme beats the LARGE-CAP index
 *  over the following weeks (win 65-68%) but NOT the whole market (the
 *  60-row excess inverts, win 23%) — both comparators stored per row.
 *  Serves the Market Crowdedness page's 中小盘 mode. */
export interface SmallCapRotationRow {
  /** Trading date (YYYY-MM-DD). */
  date: string;
  /** 中小盘 composite daily return (equal-weight member mean). */
  theme_ret: number | null;
  /** Composite 20-row realized annualized vol (the fluctuation lens). */
  theme_vol_20: number | null;
  /** How many theme members contributed that day's composite return. */
  theme_n: number | null;
  /** Comma-joined codes of the contributing members (tooltip evidence). */
  theme_members: string | null;
  /** Large-cap comparator (沪深300 — also the crowd gauge pool) daily
   *  close return. */
  large_ret: number | null;
  /** theme_ret - large_ret — the daily excess vs the large-cap index. */
  rel_ret_large: number | null;
  /** 沪深300 20-row realized annualized vol. */
  large_vol_20: number | null;
  /** The 沪深300 day's return z vs its trailing 250-row (1y) sigma —
   *  the shock gauge the crowd x shock matrix conditions on; SIGNIFICANT
   *  at |z| ≥ 2.0. NULL below the 60-obs warm-up. */
  large_z: number | null;
  /** Broad-market comparator (上证指数) daily close return — the
   *  whole-market read the size rotation is distinguished from (the
   *  2026-12-17 study: the crowd-event excess INVERTS vs it at long
   *  horizons). */
  market_ret: number | null;
  /** theme_ret - market_ret — the daily excess vs the broad-market index. */
  rel_ret_market: number | null;
  /** 上证指数 20-row realized annualized vol. */
  market_vol_20: number | null;
  /** The 上证指数 day's return z vs its trailing 250-row sigma. */
  market_z: number | null;
  /** The BROADMARKET leg override (2026-12-17 pair selection): the picked
   *  宽基/BROAD family's equal-weight member-return composite — the same
   *  construction theme_ret uses, computed read-time for the family the
   *  request named (NULL when no family leg exists). The UI falls back to
   *  market_ret (the stored 上证指数 — the seed pick sends no override). */
  leg_ret: number | null;
  /** How many leg members contributed that day's composite (0 family =
   *  NULL — the UI falls back to market_ret). */
  leg_n: number | null;
  /** The large-cap crowd gauge: the 沪深300 pool's crowdedness_score_ma5.
   *  NULL on dates with no defined crowdedness row. */
  crowd_large: number | null;
  /** crowd_large's trailing-1260-row percentile rank (0..1, the house
   *  5y lookback cap). NULL below the 60-obs warm-up. */
  crowd_large_pct: number | null;
  /** crowd_large_pct >= 0.80 — a large-cap crowd event (the rotation
   *  trigger). NULL where crowd_large_pct is NULL. */
  is_crowd_event: boolean | null;
  /** Forward cumulative theme-vs-comparator excess over the next 5 /
   *  10 / 20 / 60 trading rows; NULL until the horizon has realized.
   *  large_* = vs 沪深300 (the rotation study's primary read — holds);
   *  market_* = vs 上证指数 (the size-rotation contrast — inverts at
   *  60 rows). */
  fwd_excess_large_5: number | null;
  fwd_excess_large_10: number | null;
  fwd_excess_large_20: number | null;
  fwd_excess_large_60: number | null;
  fwd_excess_market_5: number | null;
  fwd_excess_market_10: number | null;
  fwd_excess_market_20: number | null;
  fwd_excess_market_60: number | null;
  /** THE TWO CURVES' GAP, ROLLING (2026-12-17, user-directed "the
   *  spread should be rolling days not aggregated"): theme curve −
   *  comparator curve, both rebased to 100 at the start of the trailing
   *  120-row window — exp of the trailing log-return sums, in the same
   *  units the panel chart draws. Two-sided and responsive; NULL for
   *  the first 119 rows. */
  spread_large: number | null;
  spread_market: number | null;
  /** The trailing 20-row cumulated per-comparator excess (the
   *  rotation-strength metric). NULL for the first 19 rows. */
  rot20_large: number | null;
  rot20_market: number | null;
  /** The comparator's own forward cumulative return over the next 5 /
   *  20 rows (the shock table's absolute leg); NULL until realized. */
  fwd_large_5: number | null;
  fwd_large_20: number | null;
  fwd_market_5: number | null;
  fwd_market_20: number | null;
}

/** One cell of the small-cap CROWD x SHOCK study (2026-12-17,
 *  user-directed "study on large cap crowdedness and broadmarket
 *  significant rise or fall how small cap index would perform"): the
 *  中小盘 composite's forward performance conditioned on the LARGE-CAP
 *  day being SIGNIFICANT (|large_z| ≥ 2.0 — the crowd gauge pool's own
 *  index, where the crowd-conditioned story holds) and the crowd state,
 *  read-time pooled over the trailing 1260 rows. Measured 5y: the
 *  crowd-ON sig-fall cell cushions vs large cap (+0.4% fwd20 excess),
 *  the crowd-OFF sig-rise cell runs (+0.8%), and the crowd-ON baseline
 *  doubles the crowd-OFF one vs large cap (+0.5% vs +0.2%) — while vs
 *  the broad market the ON baseline inverts (−0.1% vs −0.1%): the size
 *  rotation read. */
export interface SmallCapShockCell {
  /** The large-cap day was a significant rise (large_z ≥ +2.0). */
  sig_rise: boolean;
  /** The large-cap day was a significant fall (large_z ≤ −2.0). */
  sig_fall: boolean;
  /** The large-cap crowd event was ON (the gauge ≥ its 80th pct). */
  crowd: boolean;
  n: number;
  /** Forward theme-vs-comparator excess (the rotation answer), mean
   *  over the cell's realized rows — per comparator. */
  fwd_excess_large_5_mean: number | null;
  fwd_excess_large_20_mean: number | null;
  fwd_excess_market_5_mean: number | null;
  fwd_excess_market_20_mean: number | null;
  /** The comparator's own forward cumulative return (the absolute
   *  leg; the theme's absolute forward ≈ excess + comparator). */
  fwd_large_20_mean: number | null;
  fwd_market_20_mean: number | null;
}

/** Response for GET /api/analysis/market-crowdedness/small-cap. */
export interface SmallCapRotationResponse {
  /** The composite's theme label (中小盘) — the strategy theme the
   *  composite is built from. */
  theme: string;
  /** The large-cap comparator code + label (沪深300 — also the gauge
   *  pool). */
  large: string;
  largeLabel: string;
  /** The broad-market comparator code + label (上证指数) — the DEFAULT
   *  broadmarket leg; a picked 宽基 family/index overrides it read-time
   *  (the row's leg_ret; the page overrides the display label). */
  market: string;
  marketLabel: string;
  rows: SmallCapRotationRow[];
  /** The crowd x shock study cells (sig-rise / sig-fall / normal x
   *  crowd ON / OFF), excess vs BOTH comparators per cell. */
  shock: SmallCapShockCell[];
}

/** One row of the News Text States chart (text.news_text_daily — built
 *  by text.news_text_daily): one source class's daily news mood about the
 *  market, with the index close read live from stats. A COINCIDENT
 *  reading (2026-12-12 study): the level co-moves with the SAME-DAY
 *  return (r 0.61 over all classes, 0.69 social) and has no relation to
 *  the next day's — state, never a direction call. Panel fields are NULL
 *  on days the class has no reading (n_scored = 0). */
export interface NewsTextStatesChartRow {
  /** Trading date (YYYY-MM-DD) of the close row. */
  date: string;
  /** Index close read live from stats (the SSE Composite). */
  close: number | null;
  /** The index day return, close / previous close − 1 (NULL on the
   *  first row). */
  ret: number | null;
  /** Scored articles the level rests on — THE reliability key: same-day
   *  r is 0.02 on 1-3 scored articles and ~0.45 from 8. */
  n_scored: number | null;
  /** Mean LLM sentiment of the day's articles about the market,
   *  [-5,+5] (the jev digestion; no lexicon blend). */
  sent_level: number | null;
  /** (level − trailing-60d mean)/std, min 10 obs. */
  sent_z: number | null;
  /** ewm(sent_z, halflife 3) — the shock line. */
  sent_ema3: number | null;
  /** ewm(sent_z, halflife 10) — the persistent line (narrow: read it
   *  against its own quantiles, not the ±0.5 / ±1 z cuts). */
  sent_ema10: number | null;
  /** Level day-over-day change. */
  sent_delta: number | null;
  /** Keyword tone z — up-family minus down-family kw_market mentions,
   *  rolled forward to trading days, sign·log1p(|t|), trailing-60d z: the
   *  of-the-words cross-check (same-day r 0.56, no forward relation). A
   *  date-level quantity, identical on every source class. */
  kw_tone_z: number | null;
  /** Paired observations inside roll_corr's trailing 120-row window. */
  roll_n: number | null;
  /** Trailing 120-trading-day Pearson correlation of sent_level with the
   *  SAME-DAY return — how well the mood has been tracking the index. */
  roll_corr: number | null;
}

/** Response for GET /api/text/news-text-states/chart. */
export interface NewsTextStatesChartResponse {
  /** The requested 'news_source_class' code. */
  source_class: number;
  rows: NewsTextStatesChartRow[];
}

/** One basis of the mapping stats: 'all' = every day with a reading,
 *  'reliable' = the days with at least reliable_min scored articles. */
export interface NewsTextMappingStatsRow {
  basis: "all" | "reliable";
  n_days: number;
  /** Pearson correlation of the level with the SAME-DAY index return. */
  same_day_r: number | null;
  /** Pearson correlation of the level with the NEXT day's return. */
  next_day_r: number | null;
}

/** Response for GET /api/text/news-text-states/mapping-stats. */
export interface NewsTextMappingStatsResponse {
  source_class: number;
  reliable_min: number;
  rows: NewsTextMappingStatsRow[];
}

// ---- Trending Topics (text.news_topics — built by text.news_topics) ----

/** What a topic's underlying move is read from: the industry composite
 *  (stats.industry_basic_stats, pool 'all'), the equal-weight mean of the
 *  industry's mapped securities when it has no composite ('mapped_index',
 *  else 'mapped_etf'), the SSE Composite for the market-state / theme
 *  topics ('market'), or nothing (a keyword industry with no priced
 *  security). */
export type NewsTopicBasis =
  | "composite"
  | "mapped_index"
  | "mapped_etf"
  | "market";

/** One topic of the keyword-presence panel: a category of the seeded
 *  keyword vocabulary (static.keyword_maps — the explicit keyword ->
 *  category map). Addressed by topic_kind plus industry_id (kind 0) or
 *  category_code (kinds 1-2); `label` is the industry's display name or
 *  the kw_market / kw_theme label. The link figures are the topic's
 *  measured mapping quality over the trailing year. */
export interface NewsTopic {
  /** 'news_topic_kind' code: 0 industry, 1 market_state, 2 theme. */
  topic_kind: number;
  industry_id: string | null;
  category_code: number | null;
  label: string;
  /** The industry's sector (kind 0; NULL otherwise). */
  sector_label: string | null;
  /** True for a true industry, false for a strategy / broad / region
   *  group of the classification (kind 0 only). */
  is_industry: boolean | null;
  /** Keywords of the vocabulary mapped to the topic. */
  n_keywords: number | null;
  first_date: string | null;
  last_date: string | null;
  articles_total: number | null;
  underlying_basis: NewsTopicBasis | null;
  /** Trailing-year corr(z, |ret|): how tightly the presence increment
   *  tracks the underlying's move SIZE. NULL under 60 paired days. */
  link_corr: number | null;
  link_n: number | null;
  /** Burst days (trend_level >= 2) inside the link window. */
  n_bursts: number | null;
  /** Mean absolute underlying move on those burst days, percent — set
   *  it beside other_abs_move: the size of the link. */
  burst_abs_move: number | null;
  /** Mean absolute move on the window's non-burst days, percent. */
  other_abs_move: number | null;
}

/** Response for GET /api/text/news-topics/topics. */
export interface NewsTopicsResponse {
  topics: NewsTopic[];
  /** The panel's first trading day. */
  first_date: string | null;
  /** The ledger's latest trading day. */
  last_date: string | null;
  n_days: number | null;
  /** The roster of the COVERED trading days, ascending "YYYY-MM-DD" — the
   *  page's latest covered day (an uncovered ledger day carries no reading
   *  and is not offered). */
  days: string[];
}

/** The day ledger of one trading day: the corpus's attention volume
 *  (text.news_topic_days) beside the SSE Composite's return. A day with
 *  n_articles 0 is UNCOVERED (no reading). */
export interface NewsTopicDay {
  date: string;
  n_articles: number;
  n_keywords: number;
  n_topics: number;
  /** Mean article count over the trailing 60 trading days. */
  base_articles: number | null;
  /** The attention increment: the article count's trailing-60d z. */
  day_z: number | null;
  /** SSE Composite same-day / next-day return (a same-day volatility
   *  proxy: r 0.33 with the index's absolute move — no forward one). */
  index_ret: number | null;
  index_ret_next: number | null;
}

/** One trending topic of one trading day: the panel row (how much the
 *  topic was talked about against its own baseline) beside its
 *  underlying's LIVE same-day and next-day return. A SAME-DAY reading —
 *  the increment tracks the move's size, not its sign, and has no
 *  relation to the next day's. */
export interface NewsTrendingRow {
  topic_kind: number;
  industry_id: string | null;
  category_code: number | null;
  label: string;
  sector_label: string | null;
  /** Articles of the day mentioning any of the topic's keywords. */
  n_articles: number;
  n_mentions: number;
  /** Distinct topic keywords that fired. */
  n_keywords: number;
  /** n_articles / the day's articles. */
  share: number | null;
  /** The topic's expected article count (trailing 60 trading days). */
  base_articles: number | null;
  /** THE PRESENCE INCREMENT: the sqrt-count trailing-60d z. */
  z: number | null;
  share_z: number | null;
  /** 'news_trend_level' code: 0 none, 1 elevated, 2 burst, 3 strong. */
  trend_level: number;
  streak_days: number;
  /** Industry topics: the day's articles also carrying a sharp up /
   *  down price word (NULL for market-state / theme topics). */
  n_up_articles: number | null;
  n_dn_articles: number | null;
  /** The underlying's same-day return, and the NEXT day's. */
  ret: number | null;
  ret_next: number | null;
  underlying_basis: NewsTopicBasis | null;
  link_corr: number | null;
  link_n: number | null;
}

/** Response for GET /api/text/news-topics/trending. */
export interface NewsTrendingResponse {
  /** The trading day the rows speak for (the requested or the latest). */
  date: string;
  /** The ledger's latest trading day. */
  latest_date: string | null;
  /** NULL when the ledger holds no row for the requested date. */
  day: NewsTopicDay | null;
  rows: NewsTrendingRow[];
}

/** One trading day of the trending calendar: how many topics of the scope
 *  reached the minimum rung, and the highest rung any of them held. */
export interface NewsTopicCalendarDay {
  date: string;
  n_topics: number;
  /** 'news_trend_level' code: 0 none, 1 elevated, 2 burst, 3 strong. */
  max_level: number;
}

/** Response for GET /api/text/news-topics/calendar — the date strip's dots
 *  (the days that hold trending topics in scope). */
export interface NewsTopicCalendarResponse {
  /** The 'news_topic_kind' codes counted. */
  kinds: number[];
  /** The minimum 'news_trend_level' code counted. */
  min_level: number;
  /** The topics counted — the panel's flattened identity (industry_id for
   *  an industry topic, the category code as text otherwise). NULL = every
   *  topic of the kinds (unscoped). */
  topic_keys: string[] | null;
  /** Ascending "YYYY-MM-DD"; a day without an in-scope topic at or above
   *  the rung has no row. */
  days: NewsTopicCalendarDay[];
}

/** One other topic the same keyword maps to. */
export interface NewsTopicKeywordMapsTo {
  topic_kind: number;
  industry_id: string | null;
  category_code: number | null;
  label: string;
}

/** One keyword of a topic's vocabulary with its day's counts. */
export interface NewsTopicKeywordRow {
  keyword: string;
  /** Articles of the day mentioning the word inside this topic (NULL =
   *  did not fire that day). */
  n_articles: number | null;
  n_mentions: number | null;
  base_articles: number | null;
  z: number | null;
  /** Every category the keyword maps to, this topic included. */
  maps_to: NewsTopicKeywordMapsTo[];
}

/** Response for GET /api/text/news-topics/keywords. */
export interface NewsTopicKeywordsResponse {
  topic_kind: number;
  industry_id: string | null;
  category_code: number | null;
  label: string;
  /** The trading day the counts speak for (NULL = vocabulary only). */
  date: string | null;
  rows: NewsTopicKeywordRow[];
}

/** One trading day of one topic's series (text.news_topic_presence
 *  joined live to the underlying). */
export interface NewsTopicSeriesRow {
  date: string;
  n_articles: number;
  n_mentions: number;
  n_keywords: number;
  share: number | null;
  base_articles: number | null;
  z: number | null;
  share_z: number | null;
  trend_level: number;
  streak_days: number;
  n_up_articles: number | null;
  n_dn_articles: number | null;
  ret: number | null;
  ret_next: number | null;
  underlying_basis: NewsTopicBasis | null;
}

/** Response for GET /api/text/news-topics/series. */
export interface NewsTopicSeriesResponse {
  topic_kind: number;
  industry_id: string | null;
  category_code: number | null;
  label: string;
  underlying_basis: NewsTopicBasis | null;
  rows: NewsTopicSeriesRow[];
}

/** One rung of the evidence ladder: topic-days bucketed by the presence
 *  increment. bin 0 = z < 1, 1 = 1..1.5, 2 = 1.5..2, 3 = 2..3, 4 = z >=
 *  3 (the panel's elevated / burst / strong cuts). */
export interface NewsTopicLadderRow {
  bin: number;
  n: number;
  /** Mean absolute underlying move on the bucket's days, percent. */
  mean_abs_ret: number | null;
  /** Share of the bucket's days whose move reached the big-move size,
   *  percent. */
  p_big: number | null;
  /** Mean signed move, percent. */
  mean_ret: number | null;
}

/** Response for GET /api/text/news-topics/ladder. */
export interface NewsTopicLadderResponse {
  /** NULL topic_kind / topic_key = the industry topics pooled. */
  topic_kind: number | null;
  industry_id: string | null;
  category_code: number | null;
  /** The "significant move" size of p_big (a return). */
  big_move: number;
  rows: NewsTopicLadderRow[];
}

/** One security an industry topic maps to (stats.sec_classification). */
export interface NewsTopicUnderlying {
  code: string;
  name: string;
  type: "index" | "etf";
  aum: number | null;
  close: number | null;
  ret: number | null;
}

/** Response for GET /api/text/news-topics/underlyings. */
export interface NewsTopicUnderlyingsResponse {
  industry_id: string;
  label: string | null;
  sector_label: string | null;
  is_industry: boolean | null;
  n_indices: number | null;
  n_etfs: number | null;
  /** Active stocks mapped to the industry (counted, not listed). */
  n_stocks: number | null;
  date: string | null;
  rows: NewsTopicUnderlying[];
}

/** One horizon of the implications read: the topic's trending days'
 *  forward return beside the same underlying's all-days forward return
 *  (the no-trending reference). Returns are decimals. */
export interface NewsTopicHorizonStat {
  /** Trading days forward (20 / 60 / 120 / 252). */
  horizon: number;
  /** Trending days with a full forward window. */
  n_events: number;
  /** All-days anchors with a full forward window. */
  n_baseline: number;
  mean_event_ret: number | null;
  median_event_ret: number | null;
  /** Share of the horizon's events whose forward return is positive. */
  hit_up_event: number | null;
  mean_baseline_ret: number | null;
  hit_up_baseline: number | null;
  /** mean_event_ret − mean_baseline_ret (the excess). */
  excess: number | null;
}

/** One trending day of the implications read: the panel row beside the
 *  close's position inside its rolling ranges (analysis.mov_ave_high_low
 *  — 0 at the window low, 1 at its high; NULL until the window holds W
 *  valid bars, and for the fallback-basis industries that have no row)
 *  and its forward return to each horizon (NULL when fewer trading days
 *  remain than the horizon). */
export interface NewsTopicImplicationEvent {
  date: string;
  n_articles: number;
  base_articles: number | null;
  z: number | null;
  /** 'news_trend_level' code: 0 none, 1 elevated, 2 burst, 3 strong. */
  trend_level: number;
  streak_days: number;
  n_up_articles: number | null;
  n_dn_articles: number | null;
  range_pos_20d: number | null;
  range_pos_60d: number | null;
  range_pos_120d: number | null;
  range_pos_252d: number | null;
  fwd_20d: number | null;
  fwd_60d: number | null;
  fwd_120d: number | null;
  fwd_252d: number | null;
}

/** The underlying's own close TREND — the code-trend curve of the
 *  implications read (its chart's lower panel under the event-aligned
 *  paths), one point per trading day of the curves' shared axis, from
 *  the topic's first measured day to the underlying's latest close. */
export interface NewsTopicTrend {
  /** Trading days, ascending "YYYY-MM-DD". */
  dates: string[];
  /** The underlying's close per day (NULL where no curve has a bar) —
   *  index-aligned with `dates`. */
  close: Array<number | null>;
  /** How many close curves the underlying reads (1 for a composite or the
   *  market index; the mapped securities' count for a fallback industry). */
  n_curves: number;
  /** FALSE = `close` is a price (one curve, its own close). TRUE = not a
   *  price: several curves averaged as the mean of each curve's close
   *  over its own close on the trend's first day (×100 — the trend opens
   *  at 100) — one level across securities that price on different
   *  scales. */
  rebased: boolean;
}

/** Response for GET /api/text/news-topics/implications — the
 *  event-aligned price paths around one topic's trending days: the
 *  underlying's CLOSE CURVE rebased to 100 at each trending day (a path
 *  value is the curve's close on the offset day over its close on the
 *  trending day — never a chain of daily changes; a mapped-fallback
 *  industry averages its securities' curves, each rebased first),
 *  averaged over the topic's events, beside the same rebasing anchored
 *  at every measured day (the baseline). A path is a READING of what
 *  trending days were followed by, never a forecast — the studies found
 *  no reliable forward drift either way. */
export interface NewsTopicImplicationsResponse {
  topic_kind: number;
  industry_id: string | null;
  category_code: number | null;
  label: string;
  /** NULL = the topic has no priced underlying (no composite, no mapped
   *  security) — the paths stay empty. */
  underlying_basis: NewsTopicBasis | null;
  /** Trading days of run-up shown before each trending day (the read's
   *  fixed lookback, 60). */
  lookback: number;
  /** The forward horizons the read carries (fixed 20/60/120/252). */
  horizons: number[];
  /** The underlying's latest close on the curve (past the panel's last
   *  day when the bars arrived first). */
  last_date: string | null;
  /** The aligned trending days (ascending) — only days the underlying
   *  has a close for. */
  events: NewsTopicImplicationEvent[];
  /** Trading-day offsets, −lookback … 0 … +252. */
  offsets: number[];
  /** Mean event path per offset (100 = the trending day); NULL where
   *  no event reaches. */
  average: Array<number | null>;
  /** The all-days baseline path, the same rebasing anchored at every
   *  measured day (the topic's presence days). */
  baseline: Array<number | null>;
  /** Events contributing per offset. */
  n_at_offset: number[];
  /** The most recent episodes' individual paths (a service-side cap;
   *  the average, baseline and stats span EVERY event). */
  episodes: Array<{ date: string; values: Array<number | null> }>;
  stats: NewsTopicHorizonStat[];
  /** The underlying's own close trend the paths read off — empty when
   *  the topic has no priced underlying. */
  trend: NewsTopicTrend;
}

/** One row of the Market Crowdedness codes list (full universe). */
export interface MarketCrowdednessCodeRow {
  code: string;
  name: string;
}

/** Response for GET /api/analysis/market-crowdedness/codes. */
export interface MarketCrowdednessCodesResponse {
  codes: MarketCrowdednessCodeRow[];
}

/** Response for GET /api/analysis/market-crowdedness/hot-years — the
 *  year-pinned hot-set variants available for one code (calendar
 *  years, newest first). Picking one re-fetches the chart with
 *  hot_year set, swapping the metric to the pinned variant (the hot
 *  basket frozen to that year's roster, applied across the whole
 *  history). */
export interface MarketCrowdednessHotYearsResponse {
  code: string;
  years: number[];
}

// ----------------------------------------------------------------------------
//  Market Crowdedness hot-tech stats — GET /api/analysis/market-
//  crowdedness/hot-tech. The hot stocks' typical technical profile from
//  analysis.market_crowdedness_hot_tech: per (code, sec_type, date) the
//  equal-weight mean + median over the day's ROLLING hot set (top 10%
//  of the active pool by 60-active-day mean amount, min 5) of eight
//  per-stock metrics, each aggregate also read as a percentile vs the
//  pool's own trailing-250-day history (>= 60 obs). Driven by the stats
//  close source (one row per close day) so the chart always plots the
//  close; the stats are LEFT JOINed live.
// ----------------------------------------------------------------------------

/** The eight hot-tech metrics (the stat-switcher button keys). All are
 *  decimal fractions except macd_hist (price units) and rsi14 (0..100). */
export type MarketCrowdednessHotTechMetric =
  | "ma5_ratio"
  | "px_vs_ma20"
  | "px_vs_ma60"
  | "macd_hist"
  | "rsi14"
  | "roc20"
  | "amt_vs_ma20"
  | "ret";

/** One daily hot-tech chart row: stats close with the hot-tech
 *  aggregates LEFT JOINed (NULL on dates with no defined hot-tech row —
 *  pre-gate days, out-of-scope codes; *_pct additionally NULL during
 *  the pool's percentile warm-up). */
export interface MarketCrowdednessHotTechRow {
  /** Trading date (YYYY-MM-DD). */
  date: string;
  /** Close price read live from stats (index_basic_stats.close /
   *  industry_basic_stats.mean_close, pool-'all' slice). */
  close: number | null;
  /** The day's hot-set size = the members the aggregates cover (top
   *  max(ceil(0.1*active_n), 5) of the active pool by 60-active-day
   *  mean amount). NULL on dates with no hot-tech row. */
  hot_n: number | null;
  /** Mean over the hot set of the precomputed ma5_ratio
   *  (stats.stock_tech_stats: close/ma5 - 1; 0 = at MA5). */
  mean_ma5_ratio: number | null;
  /** mean_ma5_ratio vs the pool's own trailing-250-day history
   *  (percentile, 0..1). */
  mean_ma5_ratio_pct: number | null;
  /** Median over the hot set of ma5_ratio. */
  median_ma5_ratio: number | null;
  /** median_ma5_ratio vs the pool's own trailing-250-day history. */
  median_ma5_ratio_pct: number | null;
  /** Mean over the hot set of close/ma20 - 1. */
  mean_px_vs_ma20: number | null;
  /** mean_px_vs_ma20 vs the pool's own trailing-250-day history. */
  mean_px_vs_ma20_pct: number | null;
  /** Median over the hot set of px_vs_ma20. */
  median_px_vs_ma20: number | null;
  /** median_px_vs_ma20 vs the pool's own trailing-250-day history. */
  median_px_vs_ma20_pct: number | null;
  /** Mean over the hot set of close/ma60 - 1. */
  mean_px_vs_ma60: number | null;
  /** mean_px_vs_ma60 vs the pool's own trailing-250-day history. */
  mean_px_vs_ma60_pct: number | null;
  /** Median over the hot set of px_vs_ma60. */
  median_px_vs_ma60: number | null;
  /** median_px_vs_ma60 vs the pool's own trailing-250-day history. */
  median_px_vs_ma60_pct: number | null;
  /** Mean over the hot set of the precomputed MACD histogram (price
   *  units; sign = momentum direction). */
  mean_macd_hist: number | null;
  /** mean_macd_hist vs the pool's own trailing-250-day history. */
  mean_macd_hist_pct: number | null;
  /** Median over the hot set of macd_hist. */
  median_macd_hist: number | null;
  /** median_macd_hist vs the pool's own trailing-250-day history. */
  median_macd_hist_pct: number | null;
  /** Mean over the hot set of RSI(14), SMA-smoothed (Cutler form,
   *  0..100; the GPU-native rolling-mean formulation, not Wilder's). */
  mean_rsi14: number | null;
  /** mean_rsi14 vs the pool's own trailing-250-day history. */
  mean_rsi14_pct: number | null;
  /** Median over the hot set of rsi14. */
  median_rsi14: number | null;
  /** median_rsi14 vs the pool's own trailing-250-day history. */
  median_rsi14_pct: number | null;
  /** Mean over the hot set of the 20-active-row rate of change
   *  (close/close[-20] - 1). */
  mean_roc20: number | null;
  /** mean_roc20 vs the pool's own trailing-250-day history. */
  mean_roc20_pct: number | null;
  /** Median over the hot set of roc20. */
  median_roc20: number | null;
  /** median_roc20 vs the pool's own trailing-250-day history. */
  median_roc20_pct: number | null;
  /** Mean over the hot set of amount/MA20(amount) - 1 — the per-stock
   *  放量/缩量 gauge (positive = participation above its own MA20). */
  mean_amt_vs_ma20: number | null;
  /** mean_amt_vs_ma20 vs the pool's own trailing-250-day history. */
  mean_amt_vs_ma20_pct: number | null;
  /** Median over the hot set of amt_vs_ma20. */
  median_amt_vs_ma20: number | null;
  /** median_amt_vs_ma20 vs the pool's own trailing-250-day history. */
  median_amt_vs_ma20_pct: number | null;
  /** Mean over the hot set of the day's return (decimal). */
  mean_ret: number | null;
  /** mean_ret vs the pool's own trailing-250-day history. */
  mean_ret_pct: number | null;
  /** Median over the hot set of the day's return. */
  median_ret: number | null;
  /** median_ret vs the pool's own trailing-250-day history. */
  median_ret_pct: number | null;
}

/** Response for GET /api/analysis/market-crowdedness/hot-tech. */
export interface MarketCrowdednessHotTechResponse {
  code: string;
  name: string;
  rows: MarketCrowdednessHotTechRow[];
}

// ----------------------------------------------------------------------------
//  Volatility — GET /api/analysis/volatility/*. The per-(sec_type,
//  code, date) realized-volatility panel from analysis.volatility,
//  built by analysis.volatility (structured for all securities; run
//  scope = index only for now — the 10 study indices). All *vol*
//  fields are PERCENT ANNUALIZED (daily vol × √252 × 100 — 23.45 means
//  23.45%/year) except atr_14 (price level, index points) and
//  vol_ratio_20_252 (a ratio). Estimator warm-ups leave early rows NULL
//  (hv_W from row W+1 on; percentiles/z from ~60 obs); the 5-min
//  realized-vol leg is NULL outside the intraday-bar retention window
//  (~90 days).

/** One daily volatility row (analysis.volatility + the joined raw
 *  close from the sec_type's bars source). */
export interface VolatilityRow {
  /** Trading date (YYYY-MM-DD). */
  date: string;
  /** Raw session close (index points / price level — feeds the UI's
   *  price overlay line on every vol chart). */
  close: number | null;
  /** Close-to-close historical vol, std of daily log returns (ddof=1)
   *  over the trailing W rows, % annualized. */
  hv_5: number | null;
  hv_10: number | null;
  hv_20: number | null;
  hv_60: number | null;
  hv_120: number | null;
  hv_252: number | null;
  /** RiskMetrics EWMA vol (λ=0.94, contemporaneous), % annualized. */
  ewma_vol: number | null;
  /** Parkinson estimator (20-row mean of daily ln(H/L)²/(4·ln2)),
   *  % annualized. */
  parkinson_vol_20: number | null;
  /** Garman-Klass estimator (OHLC), % annualized. */
  garman_klass_vol_20: number | null;
  /** Rogers-Satchell estimator (drift-robust), % annualized. */
  rogers_satchell_vol_20: number | null;
  /** Yang-Zhang estimator (gap + drift robust), % annualized. */
  yang_zhang_vol_20: number | null;
  /** Overnight-gap vol (std of ln(O/C_prev), 20 rows), % annualized. */
  overnight_vol_20: number | null;
  /** Open-to-close intraday vol (std of ln(C/O), 20 rows), %
   *  annualized. */
  intraday_vol_20: number | null;
  /** Wilder ATR(14) — price level (index points), NOT annualized. */
  atr_14: number | null;
  /** NATR(14) = ATR/close × 100 (percent of level). */
  natr_14: number | null;
  /** Bollinger band width: 4·σ_price20 / ma20 × 100 (price-level σ). */
  boll_bw_20: number | null;
  /** Vol-of-vol: std of the hv_20 series over 20 rows (vol points). */
  vol_of_vol_20: number | null;
  /** Short/long vol ratio hv_20 / hv_252 (> 1 expanding). */
  vol_ratio_20_252: number | null;
  /** Trailing-252-row percentile of hv_20 (0..1, >= 60 obs). */
  hv_20_pct_rank_252: number | null;
  /** Trailing-252-row percentile of ewma_vol (0..1). */
  ewma_vol_pct_rank_252: number | null;
  /** Trailing-252-row percentile of yang_zhang_vol_20 (0..1). */
  yang_zhang_vol_20_pct_rank_252: number | null;
  /** Trailing-252-row percentile of natr_14 (0..1). */
  natr_14_pct_rank_252: number | null;
  /** z-score of hv_20 vs its trailing-252 moments (shifted 1 row). */
  hv_20_z_252: number | null;
  /** z-score of ewma_vol vs its trailing-252 moments (shifted 1 row). */
  ewma_vol_z_252: number | null;
  /** 5-minute realized vol (Σ intra-session r² × 252, sqrt), %
   *  annualized; NULL where stats.index_intraday_5min has no bars. */
  rv_5min: number | null;
  /** Realized-variance jump gauge max(0, RV/BPV − 1) (bipower
   *  variation); > 0 flags jump-dominated sessions. */
  jump_ratio_5min: number | null;
  /** The day's 5-min bar count (quality gauge, ~48/session). */
  rv_bar_count: number | null;
}

/** Response for GET /api/analysis/volatility/series — one security's
 *  full history (the UI slices via dataZoom). */
export interface VolatilitySeriesResponse {
  code: string;
  name: string;
  rows: VolatilityRow[];
}

/** One row of the Volatility codes list (the codes with vol rows —
 *  the 10 study indices for now). */
export interface VolatilityCodeRow {
  code: string;
  name: string;
}

/** Response for GET /api/analysis/volatility/codes. */
export interface VolatilityCodesResponse {
  codes: VolatilityCodeRow[];
}

// ----------------------------------------------------------------------------
//  Holiday / weekend study — GET /api/analysis/holiday/*. How the market
//  trades around its closures (analysis.holiday_study, weekly): every
//  market closure categorized weekend / short holiday (1..4 closed
//  sessions) / long holiday (5+ closed sessions — the 春节 / 国庆 golden
//  weeks — or two holiday closures bridged by fewer than 5 sessions),
//  each session's position against the next / previous holiday, and per
//  (sec_type, run scope, session) the cross-section's return, breadth
//  and turnover readings. Returns in PERCENT; turnover gaps in signed
//  fraction; shares in 0..1.
// ----------------------------------------------------------------------------

/** The closure class (static.label_dim 'holiday_kind'). */
export type HolidayKind = "weekend" | "short_holiday" | "long_holiday";

/** The festival a public-holiday closure belongs to (static.label_dim
 *  'holiday_name'): 元旦 / 春节 / 清明 / 劳动节 / 端午 / 中秋 / 国庆. */
export type HolidayName =
  | "new_year"
  | "spring_festival"
  | "qingming"
  | "labour_day"
  | "dragon_boat"
  | "mid_autumn"
  | "national_day";

/** WHICH codes of the sec_type a study slice aggregates over (the
 *  pipeline's passed run scope — static.label_dim 'code_scope'). */
export type HolidayScope = "all" | "important" | "test" | "codes";

/** One (sec_type, scope) slice the study table holds. */
export interface HolidayScopeRow {
  sec_type: "etf" | "index" | "stock";
  scope: HolidayScope;
  n_sessions: number;
  first_date: string | null;
  last_date: string | null;
}

/** Response for GET /api/analysis/holiday/scopes. */
export interface HolidayScopesResponse {
  scopes: HolidayScopeRow[];
}

/** One public-holiday event of the calendar. */
export interface HolidayEventBrief {
  start_date: string;
  end_date: string;
  kind: HolidayKind;
  name: HolidayName | null;
  /** A bridged long holiday's LAST block's festival (null for a
   *  single-block event). */
  name_to: HolidayName | null;
  calendar_days: number;
  closed_sessions: number;
  blocks: number;
  span_days: number | null;
  /** The first session after the event. */
  first_session_back: string | null;
}

/** Response for GET /api/analysis/holiday/overview — the latest
 *  studied session's position in the holiday calendar. Weekends are not
 *  closures on this axis: `to_offset` / `from_offset` count sessions
 *  against the next / previous PUBLIC holiday, and `weekday` places the
 *  session in the weekly cycle. */
export interface HolidayOverviewResponse {
  sec_type: "etf" | "index" | "stock";
  scope: HolidayScope;
  coverage_start: string;
  coverage_end: string;
  latest_session: string;
  /** 0 = Mon .. 4 = Fri. */
  weekday: number;
  /** Sessions through the next public-holiday event's eve (1 = the eve). */
  to_offset: number | null;
  /** Sessions since the previous public-holiday event ended (1 = the
   *  first session back). */
  from_offset: number | null;
  next: HolidayEventBrief | null;
  prev: HolidayEventBrief | null;
}

/** One closure-profile cell: a (closure class, side, session offset)
 *  bucket aggregated over its sessions. `ret_*` summarize the
 *  cross-sectional MEDIAN return of each session in the bucket. */
export interface HolidayProfileCell {
  kind: HolidayKind;
  /** pre = the sessions BEFORE the closure (1 = the eve); post = AFTER
   *  (1 = the first session back). */
  side: "pre" | "post";
  offset: number;
  n_sessions: number;
  /** The bucket's cross-section size — the median number of the
   *  scope's codes that carried a return on its sessions (a scope's
   *  coverage grows over time, so the page shows it beside the
   *  figures). */
  codes_median: number | null;
  ret_median: number | null;
  ret_mean: number | null;
  ret_std: number | null;
  /** Share of the bucket's sessions whose cross-sectional median
   *  return was positive. */
  ret_up_rate: number | null;
  trimmed_median: number | null;
  mean_ret_median: number | null;
  up_ratio_median: number | null;
  down_ratio_median: number | null;
  /** Sessions of the bucket carrying a turnover reading. */
  n_amt: number;
  amt_vs_ma20_median: number | null;
  amt_vs_ma20_mean: number | null;
  /** Share of those sessions that traded THINNER than their
   *  prior-20-session mean. */
  amt_thin_rate: number | null;
}

/** Response for GET /api/analysis/holiday/profile. */
export interface HolidayProfileResponse {
  sec_type: "etf" | "index" | "stock";
  scope: HolidayScope;
  window: number;
  cells: HolidayProfileCell[];
}

/** One public-holiday event with the slice's measured five-session
 *  windows on each side (sums of the cross-sectional median return, in
 *  percent; NULL where the data edge or the calendar left the window
 *  unmeasured). */
export interface HolidayEventRow {
  start_date: string;
  end_date: string;
  kind: HolidayKind;
  name: HolidayName | null;
  /** A bridged event's LAST block's festival. */
  name_to: HolidayName | null;
  calendar_days: number;
  closed_sessions: number;
  blocks: number;
  span_days: number;
  /** The last session before the event — its eve. */
  prev_session: string;
  /** The first session after the event. */
  next_session: string;
  n_pre: number | null;
  pre5_ret: number | null;
  pre5_trimmed: number | null;
  /** The eve's own cross-sectional median return. */
  eve_ret: number | null;
  pre_down: number | null;
  pre_amt: number | null;
  n_post: number | null;
  post5_ret: number | null;
  post5_trimmed: number | null;
  /** The first session back's own cross-sectional median return. */
  post1_ret: number | null;
  post_down: number | null;
  post_amt: number | null;
}

/** Response for GET /api/analysis/holiday/events. */
export interface HolidayEventsResponse {
  sec_type: "etf" | "index" | "stock";
  scope: HolidayScope;
  window: number;
  events: HolidayEventRow[];
}

/** One session of the slice's series with its holiday position. */
export interface HolidaySessionRow {
  date: string;
  n_codes: number | null;
  median_ret: number | null;
  mean_ret: number | null;
  trimmed_mean_ret: number | null;
  up_ratio: number | null;
  down_ratio: number | null;
  turnover: number | null;
  amt_vs_ma20: number | null;
  weekday: number;
  to_kind: HolidayKind | null;
  to_name: HolidayName | null;
  to_offset: number | null;
  from_kind: HolidayKind | null;
  from_name: HolidayName | null;
  from_offset: number | null;
  in_long_span: boolean;
}

/** Response for GET /api/analysis/holiday/sessions. */
export interface HolidaySessionsResponse {
  sec_type: "etf" | "index" | "stock";
  scope: HolidayScope;
  rows: HolidaySessionRow[];
}

// ----------------------------------------------------------------------------
//  Oracle — GET /api/analysis/oracle/*. The hindsight ORACLE tier from
//  analysis.oracle_signals (DECOUPLED from the rule tier; run scope =
//  index only for now — the 10 study indices): v2 pivot grammar — one
//  row per ORDER-5 local extreme: buy at every local minimum, sell at
//  every local maximum (close[date] is the min/max of the +-5-row
//  window; definition study 2026-11-19). Each row's ext_* legs carry
//  the next OPPOSITE pivot — the hindsight swing target (NULL at the
//  frontier, where that opposite pivot is not confirmed yet). The
//  trail ends 5 bars before the data frontier.
// ----------------------------------------------------------------------------

/** The oracle action (static.label_dim 'oracle_action'): v2 emits buy
 *  (a local min) / sell (a local max); no_action was the v1 era's
 *  stand-down row, decode-only. */
export type OracleAction = "buy" | "sell" | "no_action";

/** One oracle pivot row (analysis.oracle_signals + the joined raw
 *  close of the pivot date, for the UI's price overlay + marker
 *  placement). */
export interface OracleRow {
  /** The PIVOT date (YYYY-MM-DD) — the local extreme itself; the
   *  action executes AT it. */
  date: string;
  /** The hindsight action (decoded 'oracle_action' label): buy at a
   *  local min, sell at a local max. */
  action: OracleAction;
  /** The pivot's confirmation window (the order K — close[date] is
   *  the extreme of the +-K-row window; 5). */
  window_days: number | null;
  /** The NEXT OPPOSITE pivot — the row's hindsight swing target (a
   *  buy's target = the next local max, where the hindsight holder
   *  sells); NULL at the frontier. */
  ext_date: string | null;
  /** Traded-row distance pivot -> swing target (>= 1); NULL at the
   *  frontier. */
  ext_offset: number | null;
  /** The swing target's close (the hindsight exit / re-entry price);
   *  NULL at the frontier. */
  ext_price: number | null;
  /** The v4 forward-trend grade 0-100: the linear ramp of the
   *  pivot's forward-60d favorable move (buy: biggest rise / sell:
   *  biggest drop; 2% no-action floor / 10% full — below the floor
   *  the pivot is not in the table at all). NULL while the window is
   *  unrealized (frontier pivots). */
  confidence: number | null;
  /** Raw session close of the pivot date (the UI's price overlay +
   *  the marker's y anchor). */
  close: number | null;
}

/** One point of the oracle page's FULL daily close series (every
 *  session of the bars source — the price-overlay line runs on the
 *  whole history; the hindsight markers land on extremum dates between
 *  decision dates). */
export interface OracleCloseRow {
  date: string;
  close: number | null;
}

/** Response for GET /api/analysis/oracle/series — one security's full
 *  decision history (the UI slices via dataZoom) + the full daily
 *  close series. */
export interface OracleSeriesResponse {
  code: string;
  name: string;
  rows: OracleRow[];
  closes: OracleCloseRow[];
}

/** One row of the Oracle codes list (the codes with decisions — the
 *  full index universe + the debt curves). DEBT rows (sec_type 4) carry
 *  `tenors`: the curve's oracle-registered tenor tokens (the panel's
 *  tenor chips — the nav's pick is the curve, the tenor is page-owned). */
export interface OracleCodeRow {
  code: string;
  name: string;
  tenors?: string[];
}

/** Response for GET /api/analysis/oracle/codes. */
export interface OracleCodesResponse {
  codes: OracleCodeRow[];
}

// ----------------------------------------------------------------------------
//  Security baseline bundle — GET /api/sec-baseline?sec_type=&code=
//  The ONE shared endpoint behind the shared baseline-plot component
//  (useSecBaselineBundle → IndexPanel / EtfMarginPanel / StockPanel). The
//  bundle is whichever of the three shapes matches sec_type.
// ----------------------------------------------------------------------------
export interface SecBaselineResponse {
  sec_type: "index" | "etf" | "stock";
  /** Suffix-normalized code as requested. */
  code: string;
  /** The security's bundle — IndexBundle (index) | EtfBundle (etf) |
   *  StockBundle (stock). NULL when the code has no rows. */
  bundle: IndexBundle | EtfBundle | StockBundle | null;
}

// ----------------------------------------------------------------------------
//  Analysis Derivatives — Margin Trends (single-industry RONGZI margin flows)
//    analysis.margin_index_series (TABLE) — weighted-avg constituent-stock
//                                           margin per (index_code, date),
//                                           built by Python vectorization
//    analysis.margin_changes             — trend episodes (shade overlay)
//
//  RONGZI (融资 / cash-borrow) only — RONQIN (融券 / sec borrow) EXCLUDED.
//  Two series: margin_balance (rz_balance, yuan, STOCK) and margin_buy
//  (rz_buy, yuan, FLOW). Attribution: 'index' (weighted-avg stock margin
//  via the TABLE) or 'etf' (the ETF's own margin from etf_liquidity_margin).
//
//  Single-industry page layout (1 plot):
//    1. Margin trends — one line per security (indices or ETFs) in the
//       industry; toggle Balance | Buy. Trend-episode shades + per-episode
//       rz_buy_vs_trading_amt_ratio (on the Buy chart).
// ----------------------------------------------------------------------------
export type MarginAttributionType = "index" | "etf" | "industry" | "exchange";

/** The 'industry' attribution's margin category (Margin Trends page,
 *  2026-12-12): which member side the curve plots. */
export type MarginCategory = "all" | "etf" | "stock";

/** One security (index or ETF code) available in an industry for plotting. */
export interface MarginSecurity {
  /** Bare 6-digit index or ETF code. */
  code: string;
  /** Display name from stats.sec_classification.name. */
  label: string;
}

/** One broad-market index offered as the 'exchange' attribution's mapped
 *  underlying (stats.sec_index_tags.is_broad_market = TRUE). */
export interface MarginUnderlyingEntry {
  /** Bare 6-digit index code. */
  code: string;
  /** Display name (stats.sec_classification.name; falls back to the code). */
  name: string;
}

/** One daily margin data point for one security. */
export interface MarginSeriesRow {
  code: string;
  date: string;
  /** RONGZI outstanding balance (融资余额, yuan). */
  balance: number | null;
  /** RONGZI buy amount (融资买入额, yuan, FLOW). */
  buy: number | null;
  /** Underlying security close price (from index/etf_basic_stats; exchange
   *  rows read the mapped broad-market underlying). */
  close: number | null;
  /** Underlying security turnover (成交金额, yuan). Index rows read
   *  stats.index_basic_stats.trading_amount (whole-index turnover); ETF rows
   *  read stats.etf_liquidity_margin.trading_amount; exchange rows read the
   *  mapped broad-market underlying's turnover (default 沪深300 000300). With
   *  `buy` this yields the margin-buy share of turnover (买入占比) — the
   *  margin-intensity regime variable. NOTE for index/exchange attributions
   *  the share is scale-offset (weighted-AVG constituent rz_buy or
   *  WHOLE-exchange rz_buy vs the underlying index's turnover), which is
   *  fine for RANK-based (tercile) regime bucketing. */
  trading_amount: number | null;
  /** The day's canonical market-regime label (stats.market_regimes:
   *  calm/hot/panic/quiet — the vol_z × amt_z cross, trailing shift-1)
   *  for the security's own sec_type; null when no regime row exists.
   *  Feeds the regime×tercile amplification split of the companion
   *  chart. */
  regime: MarketRegime | null;
  /** 'industry' rows only: the number of member securities (non-null
   *  non-zero rz_* contributors) behind the per-side averages on this
   *  date, derived exactly as SUM/AVG per side. Null on dates where no
   *  member contributed. Drives the member-count change dots + the
   *  tooltip's "N members" note (both modes). */
  n_members?: number | null;
  /** 'industry' (normalized) + 'exchange' rows: the Roof/Floor-Gaps
   *  overlay of the displayed curve — the ma-spread Roof/Floor Gaps
   *  logic (curve − the trailing-window rolling MIN/MAX of the curve;
   *  industry EXCLUDES member-delta change dates from the window and NULLs
   *  them; exchange has no membership, only null-curve days break) read
   *  from database/sql_views/.../margin-trends/industry_series_gaps /
   *  exchange_series_gaps. Keyed by the gap window in trading rows
   *  (60 / 120 / 252 / 504 / 756 / 1260 — the ma-spread Gaps row's six
   *  windows). */
  gaps?: MarginGapCurves;
  /** 'industry' (normalized) + 'exchange' rows: the EMA6 of the DISPLAYED
   *  curve (span 6, the adjust=False recursion; the chart draws the
   *  active series' value on the main curve's own y-axis) — read from
   *  database/sql_views/.../margin-trends/industry_series_ema /
   *  exchange_series_ema. NULL on industry member-delta change dates
   *  (excluded from the walk — the line breaks there, where the
   *  member-change dots mark the jump) and on null-curve days. */
  ema6?: MarginEmaCurves;
}

/** One Roof/Floor-Gaps pair of a date: the curve's signed distance from
 *  the trailing window's rolling MIN (low, ≥ 0 — off the floor) and MAX
 *  (high, ≤ 0 — off the roof). Both legs NULL on member-delta change
 *  dates (excluded) and where the curve itself is NULL. */
export interface MarginGapPair {
  low: number | null;
  high: number | null;
}

/** Per-curve gap pairs keyed by the gap window (trading rows). */
export interface MarginGapCurves {
  balance: Partial<Record<number, MarginGapPair>>;
  buy: Partial<Record<number, MarginGapPair>>;
}

/** One date's EMA6 values for the two normalized curves (yuan; the chart
 *  reads the ACTIVE series'). Null on member-change dates / null-curve
 *  days (excluded from the EMA walk). */
export interface MarginEmaCurves {
  balance: number | null;
  buy: number | null;
}

/** Response for GET /api/analysis/margin-trends/industry-series.
 *  Per-security daily margin series for ONE industry + ONE attribution.
 *  attribution='index' reads analysis.margin_index_series (weighted-avg
 *  constituent-stock margin); attribution='etf' reads
 *  stats.etf_liquidity_margin for the industry's ETFs; attribution=
 *  'industry' reads analysis.margin_industry_stats — the industry's OWN
 *  margin curve as ONE series (code = industry_id): raw (default) is the
 *  SUM(stock+etf) curve, normalized (?normalize=true) is the SUM of the
 *  per-side member AVERAGES over non-null non-zero members (the *_norm
 *  cols) — with close from stats.industry_basic_stats.mean_close and
 *  trading_amount from total_trading_amount (pool_size='all' slice). */
export interface MarginIndustrySeriesResponse {
  industry_id: string;
  industry_label: string;
  /** True when the rows carry the normalized curve (SUM of the per-side
   *  member averages) — only ever true for the 'industry' attribution;
   *  the amplification analytics stay raw-based regardless. */
  normalized: boolean;
  /** Mapped underlying label, when the attribution borrows another
   *  instrument's price/turnover for the daily-return + hyped-vs-drained
   *  views. Set ONLY for the 'exchange' attribution (= the user-selected
   *  broad-market underlying; exchange rows carry no composite of their
   *  own). The chart title shows both:
   *  "<industry_label> · <underlying_label>". */
  underlying_label?: string;
  /** The broad-market index code the 'exchange' attribution mapped as the
   *  underlying (echoes the ?underlying= request param, or the 沪深300
   *  default when the param was absent / not a broad-market code). */
  underlying_code?: string;
  attribution: MarginAttributionType;
  /** The 'industry' attribution's margin category (2026-12-12,
   *  user-directed "on UI on two diff category ETF vs Stock to show
   *  margin"): 'all' = the combined SUM(stock+etf) curve
   *  (analysis.margin_industry_stats, default), 'etf' = the ETF-side
   *  curve (margin_industry_stats' etf_* columns — ETFs mapped via their
   *  tracked index's industry), 'stock' = the composition-union stock
   *  curve (analysis.margin_industry_stock_composition — the
   *  stats.industry_basic_stats member-index composition pattern).
   *  Absent (= 'all') for the other attributions. */
  category?: MarginCategory;
  securities: MarginSecurity[];
  rows: MarginSeriesRow[];
}

/** Margin trend episode for the margin trends shade overlay. */
export interface MarginTrendEpisode {
  code: string;
  start_date: string;
  end_date: string;
  is_trend_up_not_down: boolean;
  /** Σ rz_buy / Σ trading_amount over the episode window (fraction, e.g.
   *  0.12 = 12% of turnover from rongzi buys). Null when trading_amount
   *  is unavailable. Plotted on the Buy (融资买入额) chart. */
  rz_buy_vs_trading_amt_ratio: number | null;
}

/** Response for GET /api/analysis/margin-trends/trends. */
export interface MarginTrendsShadeResponse {
  industry_id: string;
  attribution: MarginAttributionType;
  episodes: MarginTrendEpisode[];
}

// ----------------------------------------------------------------------------
//  Analysis Commons — Perf Attribution (ETF/Index subjects × Index benchmarks)
//    stats.cross_stats (sec_type='index' pair grain; former
//    analysis.sec_alloc_perf_attribution)
//    PK: (code, benchmark_code, date, sec_type)
//
//    Stored per-row: code_sec_shared_weight, benchmark_sec_shared_weight,
//    corr_{20,60,252}d. The ETF-market liquidity fields below (amounts,
//    ratio, MA5) are NOT stored — the API derives them at read time from
//    stats.index_exts.total_etf_trading_amount.
// ----------------------------------------------------------------------------
export type PerfAttrSecType = "etf" | "index";

export interface PerfAttrCodeRow {
  code: string;
  name: string;
  first_date: string;
  last_date: string;
  n_dates: number;
  /** Available benchmark index codes for this subject. */
  benchmarks: string[];
}

export interface PerfAttrCodesResponse {
  sec_type: PerfAttrSecType;
  codes: PerfAttrCodeRow[];
}

/** Per-benchmark breakdown for the latest date. */
export interface PerfAttrBenchmarkRow {
  benchmark_code: string;
  benchmark_name: string;
  date: string;
  code_sec_shared_weight: number | null;
  benchmark_sec_shared_weight: number | null;
  /** benchmark_etf_trading_amount / code_etf_trading_amount (derived at read
   *  time by the API from stats.index_exts). A LIQUIDITY ratio
   *  (≥1 means benchmark ETF-market turnover exceeds subject's). Its inverse
   *  (1/ratio) is the subject's SHARE of the benchmark ETF market. NULL when
   *  either amount is NULL/0 (e.g. benchmark has no tracking ETF). */
  etf_trading_amount_ratio: number | null;
  /** Aggregate ETF turnover (yuan) tracking benchmark_code on this date
   *  (stats.index_exts.total_etf_trading_amount for benchmark_code, joined at
   *  read time). NULL when no ETF tracks the benchmark (e.g. 000001 上证指数). */
  benchmark_etf_trading_amount: number | null;
  /** Subject's ETF turnover (yuan) (stats.index_exts.total_etf_trading_amount
   *  for the subject code, joined at read time; NULL for ETF subjects —
   *  index_exts is keyed on index codes).
   *  NULL for indices with no tracking ETF. */
  code_etf_trading_amount: number | null;
  /** TRUE iff the benchmark index is broad-market (any tag in
   *  stats.sec_index_tags with is_broad_market=TRUE). Sourced from the DB,
   *  replacing the former hardcoded BROAD_MARKET_BENCHMARKS list. NULL when
   *  the benchmark has no classification (e.g. unclassified index). */
  is_broad_market: boolean | null;
  /** Benchmark's FRACTIONAL daily return = (close_t - close_{t-1}) /
   *  close_{t-1} (e.g. 0.0125 = +1.25%). Computed on-the-fly in the
   *  attribution SQL via LATERAL joins to stats.index_basic_stats (NOT stored
   *  as a DB column). NULL when the benchmark has no close for the previous
   *  trading day. Used by the Fluctuation Attribution chart to compute the
   *  shared-weight contribution = benchmark_return × (shared_weight / 100). */
  benchmark_return: number | null;
  /** Subject's FRACTIONAL daily return (same formula as benchmark_return).
   *  Computed on-the-fly; NULL for ETF subjects (not currently populated)
   *  and when no previous-day close exists. */
  subject_return: number | null;
  /** subject_return - benchmark_return (both fractional). NULL when either
   *  is NULL. Shown in the Fluctuation Attribution tooltip. */
  active_return: number | null;
}

export interface PerfAttrAttributionResponse {
  code: string;
  name: string;
  sec_type: PerfAttrSecType;
  latest_date: string;
  benchmarks: PerfAttrBenchmarkRow[];
}

export interface PerfAttrChartRow {
  date: string;
  /** benchmark_etf_trading_amount / code_etf_trading_amount (derived at read
   *  time by the API from stats.index_exts). LIQUIDITY ratio,
   *  NOT a price-attribution proportion. NULL when either amount is NULL/0
   *  or |ratio| >= 1e6 (the former NUMERIC(10,4) build cap). */
  etf_trading_amount_ratio: number | null;
  /** 5-trading-day moving average of etf_trading_amount_ratio (computed at
   *  read time by the API via a 5-row trailing window; NULLs skipped —
   *  parity with the former pandas rolling(5, min_periods=1) build-time
   *  computation). */
  etf_trading_amount_ratio_ma5: number | null;
  /** Aggregate ETF turnover (yuan) tracking benchmark_code on this date
   *  (stats.index_exts, joined at read time). */
  benchmark_etf_trading_amount: number | null;
  /** Subject's ETF turnover (yuan) on this date (stats.index_exts, joined at
   *  read time; NULL for ETF subjects — index_exts is keyed on index codes). */
  code_etf_trading_amount: number | null;
  /** Number of ETFs tracking benchmark_code on this date (from stats.index_exts).
   *  NULL when no ETF tracks the benchmark. */
  benchmark_etf_num: number | null;
  /** Number of ETFs tracking the subject index on this date (from stats.index_exts).
   *  Only meaningful for sec_type='index'; NULL for ETF subjects. */
  code_etf_num: number | null;
  /** Subject close price on this date (COALESCE(adj_close, close) for ETFs;
   *  close for indices). Used for the two-curve close-price comparison chart. */
  subject_close: number | null;
  /** Benchmark index close on this date. */
  benchmark_close: number | null;
  /** Rolling Pearson correlation of subject close vs benchmark close over the
   *  trailing N trading days. NULL when fewer than N non-NaN closes in window.
   *  Materialized only on stride-20 grid dates (every 20 trading days). */
  corr_20d: number | null;
  corr_60d: number | null;
  corr_252d: number | null;
}

export interface PerfAttrChartResponse {
  code: string;
  name: string;
  benchmark_code: string;
  benchmark_name: string;
  rows: PerfAttrChartRow[];
  /** ETFs tracking the benchmark index (from stats.sec_classification where
   *  type='etf' AND parent_index_code = benchmark_code). Empty when no ETF
   *  tracks the benchmark (e.g. 000001 上证指数). */
  benchmark_linked_etfs: LinkedEtfName[];
  /** ETFs tracking the subject index (from stats.sec_classification where
   *  type='etf' AND parent_index_code = code). Empty for ETF subjects and
   *  for indices with no tracking ETF. */
  code_linked_etfs: LinkedEtfName[];
}

/** Lightweight linked-ETF descriptor (code + name only) for the PerfAttr
 *  chart's "linked ETFs" button. */
export interface LinkedEtfName {
  /** ETF code, bare 6-digit (e.g. "510300"). */
  code: string;
  /** ETF display name (e.g. "沪深300ETF"). */
  name: string;
}

// ----------------------------------------------------------------------------
//  Analysis Commons — Market Beta
//  (member index values rebased-to-100 client-side + server-side mean/var
//   per pool_size slice, anchored at history start)
//
//    stats.industry_basic_stats (PK: industry_id, date, pool_size,
//    aggregation_src — since 2026-12-18 one row per source: composite
//    OHLC/PE on aggregation_src=3, per-source margin turnover on 1/2;
//    composite readers pin aggregation_src=3) — renamed
//    from analysis.industry_sentiments (2026-08-24), now built by builds.industry.
//
//    Each industry's plot shows its member INDEX VALUES directly, rebased to
//    100 at the start of the displayed (zoom) window. Rebased-to-100 makes
//    member indices comparable regardless of absolute price level — e.g. CSI
//    500 (~5500pts) and SSE 50 (~2600pts) plot on a common scale, so a +10%
//    move on either looks equally large. The LINE rebasing is computed in
//    the BROWSER (MarketBetaPage.tsx) from raw daily closes.
//
//    ADDITIONALLY, the server precomputes MEAN and VARIANCE of rebased-to-100
//    values across member indices, per (date, industry_id, pool_size) slice.
//    pool_size ∈ ('small' <51 stocks, 'mid' 51-180, 'large' >180, 'all').
//    The MEAN anchor is the START OF ALL HISTORY (per-index first available
//    close) — a fixed server-side point. When the client-side slider narrows,
//    the lines re-rebase to the slider's window-start but the mean/var overlay
//    STAYS anchored at history start (aligned only at full slider range).
//
//    BROAD-MARKET indices (BROAD_CSI, BROAD_SSE, BROAD_SZSE, BROAD_STAR) are
//    classified as industries under the FIN sector in stats.sec_classification
//    and are aggregated IDENTICALLY to industry indices.
//
//    Data source (queried directly by the API):
//      stats.index_basic_stats.close   (raw daily index closes)
//      JOIN stats.sec_classification   (type='index') for industry membership
//      stats.sec_composition           (stock_num → pool_size classification)
// ----------------------------------------------------------------------------
/** One daily close for a member index in an industry. */
export interface MarketBetaIndexRow {
  date: string;
  /** Raw daily close from stats.index_basic_stats.close. NULL when the index
   *  has no row on this date (e.g. not yet listed). The frontend rebases to
   *  100 using the first non-null close in the visible (zoom) window. */
  close: number | null;
  /** Number of constituent stocks from the latest stats.sec_composition
   *  snapshot <= this date. NULL when the index has no composition snapshot
   *  (index contributes only to the 'all' pool_size slice). Drives the
   *  pool_size classification shown in the tooltip. */
  stock_num: number | null;
}

/** One member index's full close time series within an industry. */
export interface MarketBetaIndex {
  code: string;
  name: string;
  /** Exchange code from stats.sec_classification.exchange. 'HK' for Hong
   *  Kong-linked indices, NULL/empty for mainland. Used by the frontend's
   *  show/hide HK toggle. */
  exchange: string | null;
  rows: MarketBetaIndexRow[];
}

/** One per-date aggregation row for a pool_size slice. mean_close and
 *  var_price are computed across rebased-to-100 close values of member
 *  indices in this pool_size slice on this date (anchored at history start).
 *  mean_pe and total_trading_amount are computed on RAW values (no rebasing). */
export interface MarketBetaAggRow {
  date: string;
  pool_size: "small" | "mid" | "large" | "all";
  /** Number of member indices with close data contributing to this slice on
   *  this date. PE/amount means may be computed over fewer indices. */
  index_count: number | null;
  /** AVG(rebased_to_100 close) across member indices in this slice — the
   *  composite index close (former mean_price). 100 = members flat vs
   *  history start. NULL when no members in slice. */
  mean_close: number | null;
  /** VARIANCE(rebased_to_100 close) across member indices in this slice.
   *  NULL when fewer than 2 members (can't compute variance). */
  var_price: number | null;
  /** AVG(raw PE) across member indices in this slice. Source:
   *  stats.index_valuation.pe. NULL PE excluded. NULL when no PE data. */
  mean_pe: number | null;
  /** SUM(stock trading amount in yuan) across the UNION of stocks from all
   *  member indices' active compositions in this slice. Each stock counted
   *  ONCE (union, not sum-per-index). Source: stats.stock_liquidity_margin.trading_amount.
   *  NULL when no stock amount data is available for the union set. */
  total_trading_amount: number | null;
}

/** ONE industry's chart slice (member index close series + pool-slice
 *  aggregation) — the response of GET /api/analysis/market-beta/chart
 *  (one element per requested industry_ids entry) and the whole response of
 *  /chart-by-code. The benchmark overlay series are NOT part of these
 *  payloads: they are fetched once per page via /market-beta/benchmarks
 *  (they were duplicated per industry until the 2026-12-12 consolidation). */
export interface MarketBetaIndustryChart {
  industry_id: string;
  industry_label: string;
  /** All indices classified into this industry (stats.sec_classification
   *  type='index' AND industry_id = $1). Indices with no index_basic_stats
   *  rows are omitted (nothing to plot). */
  indices: MarketBetaIndex[];
  /** Precomputed mean/var aggregation rows for this industry, one per
   *  (date, pool_size) — across all 4 pool_size slices. The frontend filters
   *  to the user-selected pool_size for the overlay. Empty when the analysis
   *  hasn't been run yet. */
  aggregation: MarketBetaAggRow[];
}

/** One trading day's point of an industry's composite curve
 *  (GET /api/analysis/market-beta/industry-curve). */
export interface IndustryCurveRow {
  date: string;
  /** The industry composite level: stats.industry_basic_stats.mean_close of
   *  the 'all' pool slice — the member indices' mean close rebased to 100 at
   *  history start (the series the repo dates industry moves by). */
  mean_close: number | null;
  /** Member indices with close data contributing to the composite on this
   *  date. */
  index_count: number | null;
}

/** One index code's light close + trading_amount daily series
 *  (GET /api/analysis/market-beta/index-series) — the shared light read for
 *  panels that plot only close / turnover (market-trend overview, benchmark
 *  overlays) and must not pull the full OHLC+MA baseline bundles. */
export interface MarketBetaIndexSeriesRow {
  date: string;
  close: number | null;
  /** Trading amount in yuan (stats.index_basic_stats.trading_amount). */
  trading_amount: number | null;
}

/** One index code's series in the index-series response. */
export interface MarketBetaIndexSeries {
  code: string;
  rows: MarketBetaIndexSeriesRow[];
}

/** Response for GET /api/analysis/market-beta/index-series?codes=... */
export interface MarketBetaIndexSeriesResponse {
  series: MarketBetaIndexSeries[];
}

/** Rolling-beta series row for ONE (industry, benchmark) pair
 *  (GET /api/analysis/market-beta/beta). Aligned daily closes + the
 *  windowed OLS market beta per rolling window. */
export interface MarketBetaBetaRow {
  date: string;
  /** Industry composite close (stats.industry_basic_stats mean_close,
   *  'all' pool slice). */
  industry_close: number | null;
  /** Benchmark close (stats.index_basic_stats). */
  benchmark_close: number | null;
  /** Rolling OLS beta over the trailing 60/120/252-trading-day window of
   *  daily returns ending on `date`. NULL until the window has enough
   *  aligned return pairs (or the window variance is 0). */
  beta_60: number | null;
  beta_120: number | null;
  beta_252: number | null;
  /** Rolling Pearson correlation over the same windows (β's companion —
   *  β = corr × σ_i / σ_m). */
  corr_60: number | null;
  corr_120: number | null;
  corr_252: number | null;
}

/** One (industry, benchmark) pair's beta series in the beta response. */
export interface MarketBetaBetaSeries {
  industry_id: string;
  benchmark_code: string;
  rows: MarketBetaBetaRow[];
}

/** Response for GET /api/analysis/market-beta/beta
 *  ?benchmark_code=000300&industry_ids=A,B&pool_size=all */
export interface MarketBetaBetaResponse {
  benchmark_code: string;
  pool_size: string;
  series: MarketBetaBetaSeries[];
}

/** Response for GET /api/analysis/market-beta/industry-curve?industry_id=...
 *  ONE industry's composite curve and nothing else — the light read for a
 *  page that needs only the industry's own curve (the News page's trend
 *  card): no member-index series, no benchmarks, no pool-slice
 *  aggregation, unlike MarketBetaChartResponse. Rows are date-ascending;
 *  empty when the industry has no composite rows. */
export interface IndustryCurveResponse {
  industry_id: string;
  industry_label: string;
  rows: IndustryCurveRow[];
}

// ----------------------------------------------------------------------------
//  Industry Correlations — windowed pairwise Pearson correlation between
//  two industries' MA curves of mean_close (stats.industry_basic_stats.
//  mean_close). Drives the expandable Correlation chart on the
//  MarketBeta page (multi-industry mode only — Correlation button
//  is disabled when fewer than 2 industries are selected).
//
//  Source: analysis.industry_correlations (built by the correlations step
//  of analysis.market_beta). One row per (start_date, pair,
//  pool_size, interval) with corr_ma20_20d / corr_ma60_60d /
//  corr_ma252_252d: corr_ma{W}_{W}d is the Pearson correlation between
//  the two industries' MA-W curves over the W trading days starting on
//  start_date. Window starts sit on the calendar grid every `interval`
//  (default 20) trading days.
//
//  Order convention: rows are stored with industry_id < benchmark_industry_id
//  (lexicographic, COLLATE "C") to deduplicate (A,B) vs (B,A). The API
//  returns rows matching either direction of the user-selected industry_ids
//  set — the frontend renders each pair as a single line.
//
//  Same-pool slices only: a single `pool_size` column captures the slice in
//  which both industries are compared. Cross-pool comparisons are not
//  materialized (see SQL comments for why).
// ----------------------------------------------------------------------------
/** One pairwise correlation row — the Pearson correlation between
 *  industry_id and benchmark_industry_id's MA-W curves over the W trading
 *  days starting on start_date. NULL (corr_ma*) when the window is not
 *  full or either MA curve is undefined on any window date. */
export interface IndustryCorrelationRow {
  /** Subject industry (lexicographically smaller). */
  industry_id: string;
  /** Benchmark industry (lexicographically larger). */
  benchmark_industry_id: string;
  /** Display label for the subject industry (looked up from
   *  stats.sec_classification.industry_label). Falls back to industry_id
   *  when the label is missing or empty. */
  industry_label: string;
  /** Display label for the benchmark industry. */
  benchmark_industry_label: string;
  /** Start date of the compute window on the calendar grid (YYYY-MM-DD).
   *  The window for corr_ma{W}_{W}d spans [start_date, start_date + W). */
  start_date: string;
  /** Stride in trading days between consecutive window starts (default
   *  20). */
  interval: number;
  /** Pool_size slice (same for both industries — cross-pool is not
   *  materialized). small / mid / large / all. */
  pool_size: "small" | "mid" | "large" | "all";
  /** Pearson correlation between the two industries' MA20 curves over the
   *  20 trading days starting on start_date. NULL when the window is not
   *  full. */
  corr_ma20_20d: number | null;
  /** Pearson correlation between the two industries' MA60 curves over the
   *  60 trading days starting on start_date. NULL when the window is not
   *  full. */
  corr_ma60_60d: number | null;
  /** Pearson correlation between the two industries' MA252 curves over
   *  the 252 trading days starting on start_date. NULL when the window is
   *  not full. */
  corr_ma252_252d: number | null;
}

/** Response for GET /api/analysis/industry-correlations?industry_ids=...
 *  &pool_size=all */
export interface IndustryCorrelationsResponse {
  /** Distinct industry_ids requested (deduplicated). */
  industry_ids: string[];
  /** Pool_size slice used. */
  pool_size: "small" | "mid" | "large" | "all";
  /** Pairwise correlation rows — one per (start_date, lexicographic pair)
   *  where both endpoints are in industry_ids. Empty when the analysis
   *  hasn't been run or no pairs have enough overlapping history. */
  correlations: IndustryCorrelationRow[];
}

// ----------------------------------------------------------------------------
//  Industry Correlations by Benchmark Offset (composite analysis) —
//  opposite industry correlations audited in
//  analysis_composites.industry_corr_benchmark_offsets. Each industry's
//  MA-W trend (mean_close) is offset by a broad-market benchmark: the
//  benchmark MA is rebased to the industry's MA level at each window start
//  (k = MA_X[s] / MA_B[s]), then subtracted (common market factor removed)
//  and rebuilt as a recomputed price starting at 100. The row audits, per
//  20/60/252 trading-day window:
//    overall_corr_ma{W}_{W}d    — RAW pairwise correlation of the MA-W
//      curves (same semantics as IndustryCorrelationRow.corr_ma{W}_{W}d).
//    offset_sub_corr_ma{W}_{W}d — correlation of the benchmark-offset
//      SUBTRACTED recomputed prices (common market factor removed).
//      (The table's derived opposite_score_ma{W}_{W}d = (1 − offset)/2 is
//      DB-side audit storage only — not exposed; trivially derivable.)
//
//  Source: analysis_composites.industry_corr_benchmark_offsets (built by
//  python -m analysis.analysis_composites; default benchmark 000300).
//  Drives the Composites → "Opposite Industry Correlations" page.
// ----------------------------------------------------------------------------
/** One benchmark-offset audit row — the pairwise correlation metrics for
 *  industry_id vs benchmark_industry_id over the W-day window starting on
 *  start_date, for one offset benchmark_code. */
export interface IndustryCorrOffsetRow {
  /** Subject industry (lexicographically smaller). */
  industry_id: string;
  /** Benchmark industry (lexicographically larger) — the OTHER industry
   *  of the pair, not the offset benchmark index. */
  benchmark_industry_id: string;
  /** Display label for the subject industry. */
  industry_label: string;
  /** Display label for the benchmark industry. */
  benchmark_industry_label: string;
  /** Offset benchmark index code (e.g. "000300" = CSI300). */
  benchmark_code: string;
  /** Start date of the compute window on the calendar grid (YYYY-MM-DD). */
  start_date: string;
  /** END date of each window on the trading calendar (start + W − 1
   *  trading days; NULL when that window is not full) — the date the
   *  audit value was knowable through, and the chart's x key. */
  end_ma20_20d: string | null;
  end_ma60_60d: string | null;
  end_ma252_252d: string | null;
  /** Stride in trading days between consecutive window starts (default
   *  20). */
  interval: number;
  /** Pool_size slice (same for both industries). */
  pool_size: "small" | "mid" | "large" | "all";
  /** RAW pairwise Pearson correlation of the MA20 curves over the 20d
   *  window. NULL when the window is not full. */
  overall_corr_ma20_20d: number | null;
  overall_corr_ma60_60d: number | null;
  overall_corr_ma252_252d: number | null;
  /** Correlation of the benchmark-offset SUBTRACTED recomputed prices
   *  (industry MA − rebased benchmark MA). NULL when the window is not
   *  full or the benchmark MA is undefined on a window date. */
  offset_sub_corr_ma20_20d: number | null;
  offset_sub_corr_ma60_60d: number | null;
  offset_sub_corr_ma252_252d: number | null;
}

/** Response for GET /api/analysis/industry-corr-offsets?industry_ids=...
 *  &pool_size=all&benchmark=000300 */
export interface IndustryCorrOffsetsResponse {
  /** Distinct industry_ids requested (deduplicated). */
  industry_ids: string[];
  /** Pool_size slice used. */
  pool_size: "small" | "mid" | "large" | "all";
  /** Offset benchmark used. */
  benchmark_code: string;
  /** Backend arg for the shared ExpandedTable: whether the audit table
   *  renders its per-column header filters (explicitly enabled for this
   *  endpoint). */
  enable_filters: boolean;
  /** Audit rows — one per (start_date, lexicographic pair) where both
   *  endpoints are in industry_ids. */
  offsets: IndustryCorrOffsetRow[];
}

/** One offset benchmark available in
 *  analysis_composites.industry_corr_benchmark_offsets. */
export interface IndustryCorrOffsetBenchmark {
  /** Broad-market index code (e.g. "000300"). */
  benchmark_code: string;
  /** Display label (from stats.sec_classification; falls back to the
   *  code). */
  benchmark_label: string;
  /** Distinct industries covered (pairs materialized). */
  n_industries: number;
  /** First / last window start dates materialized. */
  first_start_date: string;
  last_start_date: string;
}

/** Response for GET /api/analysis/industry-corr-offsets/benchmarks */
export interface IndustryCorrOffsetBenchmarksResponse {
  benchmarks: IndustryCorrOffsetBenchmark[];
}

/** One selectable industry for the offset-correlations page. */
export interface IndustryCorrOffsetIndustry {
  industry_id: string;
  /** Display label (from stats.sec_classification; falls back to the
   *  id). */
  industry_label: string;
  /** True when this industry has at least one materialized audit row. */
  has_rows: boolean;
}

/** Response for GET /api/analysis/industry-corr-offsets/industries */
export interface IndustryCorrOffsetIndustriesResponse {
  industries: IndustryCorrOffsetIndustry[];
}

// ----------------------------------------------------------------------------
//  Rise/Fall Asymmetry (composite analysis) — how fast a security RISES
//  vs how fast it FALLS, and how many relief rallies the falls carry.
//  The close path is segmented into alternating zigzag legs (pivot
//  confirmed on a >=5% close reversal); per-day trailing-252-row gauges
//  over the legs confirmed in-window plus the daily-move shape and the
//  gap/jump asymmetry, each with its own trailing-1260-row history
//  percentile and write-time state classifications. The A-share pattern
//  the card surfaces: sharp rises, slow grinding falls with multiple
//  rebound rallies sold into (anti-leverage + retail herding + T+1
//  price limits).
//
//  Sources: analysis_composites.rise_fall_daily / rise_fall_legs /
//  rise_fall_reliefs (built by python -m analysis.analysis_composites
//  --rf-only). Drives the Composites → "Rise/Fall Asymmetry" page.
// ----------------------------------------------------------------------------
/** The composite's sec_type scope (industry/macro composite curves
 *  excluded — no meaningful leg asymmetry on a rebased series). */
export type RiseFallSecType = "etf" | "index" | "stock";

/** One per-day gauge row of analysis_composites.rise_fall_daily. The
 *  gauge columns are NULL under evidence minimums (120 window rows, 2
 *  legs/side, 30 returns for the skew). */
export interface RiseFallDailyRow {
  date: string;
  /** The window's daily row count (evidence). */
  n_rows: number | null;
  n_rise_legs: number | null;
  n_fall_legs: number | null;
  /** Median rise-leg speed / median |fall-leg speed| (bp/trading day)
   *  over the window's legs — the headline (>1 = sharp-rise/slow-fall,
   *  the A-share shape). */
  speed_ratio: number | null;
  /** Median fall days / median rise days (>1 = falls drag longer). */
  dur_ratio: number | null;
  /** Relief moves >=2% per fall leg (the multiple-rebound density). */
  relief_rate: number | null;
  /** Mean per-fall retracement: relief moves / |fall %| (0 = one-way). */
  retracement_frac: number | null;
  /** Share of reliefs originating in the parent fall's FIRST half. */
  relief_early_share: number | null;
  med_rise_speed_bp: number | null;
  med_fall_speed_bp: number | null;
  med_rise_days: number | null;
  med_fall_days: number | null;
  /** Mean up-day move / mean |down-day move| (close-to-close). */
  updown_ratio: number | null;
  /** Up days / directional days. */
  up_day_share: number | null;
  /** Share of return variance contributed by up days (0.5 = symmetric). */
  var_up_share: number | null;
  /** Fisher-Pearson g1 skew of the window's daily returns. */
  skew: number | null;
  /** Up-gap days / down-gap days (|open vs prev close| > 30bp). */
  gap_ratio: number | null;
  gap_up_bp: number | null;
  gap_dn_bp: number | null;
  /** Up-jump / down-jump days (|close-to-close| > 2%). */
  jump_ratio: number | null;
  /** Sum overnight returns / sum |daily returns| ([-1,1]; the T+1
   *  untradeable leg's share of the total move). */
  onr_net_share: number | null;
  /** Own-history percentile ranks (trailing 1260 rows, 0..1). */
  speed_ratio_pct_rank: number | null;
  dur_ratio_pct_rank: number | null;
  relief_rate_pct_rank: number | null;
  retracement_frac_pct_rank: number | null;
  gap_ratio_pct_rank: number | null;
  var_up_share_pct_rank: number | null;
  /** static.label_dim 'rf_speed_state' code + its label. */
  speed_state: number | null;
  speed_state_label: string | null;
  /** static.label_dim 'rf_relief_state' code + its label. */
  relief_state: number | null;
  relief_state_label: string | null;
}

/** Response for GET /api/analysis/rise-fall/daily */
export interface RiseFallDailyResponse {
  sec_type: RiseFallSecType;
  code: string;
  date_from: string;
  daily: RiseFallDailyRow[];
}

/** One confirmed zigzag leg of analysis_composites.rise_fall_legs. */
export interface RiseFallLegRow {
  start_date: string;
  /** The leg's pivot date (rise: highest close; fall: lowest). */
  end_date: string;
  /** The >=5% reversal's confirmation date; NULL = the provisional tail
   *  leg (its pivot can still move). */
  confirm_date: string | null;
  /** static.label_dim 'rf_leg_side' code + label (0 rise / 1 fall). */
  side: number;
  side_label: string;
  /** Leg total change %, signed. */
  chg_pct: number | null;
  days: number;
  /** bp per trading day, signed — the rise-vs-fall sharpness read. */
  speed_bp: number | null;
  relief_count: number;
  relief_total_pct: number | null;
  relief_max_pct: number | null;
  relief_med_days: number | null;
  relief_early_share: number | null;
  /** relief_total_pct / |chg_pct| (0 = one-way leg). */
  retracement_frac: number | null;
  /** Max adverse excursion within the leg (magnitude %). */
  mae_pct: number | null;
}

/** Response for GET /api/analysis/rise-fall/legs */
export interface RiseFallLegsResponse {
  sec_type: RiseFallSecType;
  code: string;
  date_from: string;
  legs: RiseFallLegRow[];
}

/** One relief move inside a leg of analysis_composites.rise_fall_reliefs
 *  (fall leg: rebound rally low->peak; rise leg: pullback high->trough). */
export interface RiseFallReliefRow {
  leg_start_date: string;
  /** Parent leg's rf_leg_side code + label. */
  side: number;
  side_label: string;
  /** The relief's origin (fall: local low; rise: local high). */
  start_date: string;
  /** The relief's extreme (fall: rebound peak; rise: pullback trough). */
  end_date: string;
  /** |Relief move| %. */
  size_pct: number;
  days: number;
  /** Origin in the parent leg's FIRST half. */
  first_half: boolean;
}

/** Response for GET /api/analysis/rise-fall/reliefs */
export interface RiseFallReliefsResponse {
  sec_type: RiseFallSecType;
  code: string;
  date_from: string;
  reliefs: RiseFallReliefRow[];
}

/** One close point of the legs chart's price line (ETF adjusted close,
 *  index/stock raw — the ma-spread source convention). */
export interface RiseFallClosePoint {
  date: string;
  close: number;
}

/** One cross-code snapshot row — the code's LATEST gauge row of the
 *  sec_type (GET /api/analysis/rise-fall/codes, server-paginated). */
export interface RiseFallCodeRow {
  code: string;
  sec_name: string | null;
  date: string;
  n_rows: number | null;
  n_rise_legs: number | null;
  n_fall_legs: number | null;
  speed_ratio: number | null;
  dur_ratio: number | null;
  relief_rate: number | null;
  retracement_frac: number | null;
  relief_early_share: number | null;
  updown_ratio: number | null;
  up_day_share: number | null;
  var_up_share: number | null;
  skew: number | null;
  gap_ratio: number | null;
  gap_up_bp: number | null;
  gap_dn_bp: number | null;
  jump_ratio: number | null;
  speed_ratio_pct_rank: number | null;
  gap_ratio_pct_rank: number | null;
  speed_state: number | null;
  speed_state_label: string | null;
  relief_state: number | null;
  relief_state_label: string | null;
}

/** Response for GET /api/analysis/rise-fall/codes */
export interface RiseFallCodesPage {
  sec_type: RiseFallSecType;
  page: number;
  page_size: number;
  total: number;
  codes: RiseFallCodeRow[];
}

// ----------------------------------------------------------------------------
//  Pair Pct-Change Ratios — the subject's daily pct change as a multiple
//  of the benchmark's (ratio = pct_change_code / pct_change_benchmark on
//  the pair's common trading dates), smoothed by trailing 5/20/60/252-
//  common-day rolling means and materialized ONLY on stride-grid dates
//  of the global index calendar (default stride 20 — the corr pattern).
//  Ratio > 1 = subject outmoves the benchmark, (0,1) = undermoves, < 0 =
//  opposite direction. The RATIO counterpart of the stats.cross_stats
//  point-offset primitive.
//
//  TWO grains (static.label_dim 'pair_grain'): 'index' = per-index pair
//  rows (subjects = ALL active indexes); 'industry' = industry_id rows,
//  the AVG over the industry's member-index rows per (benchmark, grid
//  date) — the cross_stats industry-grain pattern.
//
//  Source: analysis.pair_pct_change_ratios (built by
//  python -m analysis.pair_pct_change_ratios; subjects = ALL active
//  indexes + industry aggregates, benchmarks = ALL active indexes).
//  Drives the pair selector + ratio chart on the Composites → "Opposite
//  Industry Correlations" page.
// ----------------------------------------------------------------------------
/** Subject grain of a pair-ratio row (static.label_dim 'pair_grain'). */
export type PairPctRatioGrain = "index" | "industry";

/** One side of the pair selector universe (a subject code or a benchmark
 *  code with materialized rows). */
export interface PairPctRatioUniverseEntry {
  /** Index code, or industry_id when grain = 'industry'. */
  code: string;
  /** Display label (from stats.sec_classification; falls back to the
   *  code). */
  label: string;
  /** Subject grain ('index' for every benchmark-side entry — benchmarks
   *  are always indexes). */
  grain: PairPctRatioGrain;
  /** Distinct counterpart codes this side has pair rows with. */
  n_counterparts: number;
  /** First / last grid dates materialized. */
  first_date: string;
  last_date: string;
}

/** Response for GET /api/analysis/pair-pct-ratios/universe */
export interface PairPctRatioUniverseResponse {
  /** Selectable subjects — industry aggregates first, then per-index
   *  rows. */
  codes: PairPctRatioUniverseEntry[];
  benchmarks: PairPctRatioUniverseEntry[];
  /** Grid stride the universe listing is scoped to (default 20). */
  interval: number;
  /** Industry_ids the universe was limited to (industry entries + member
   *  indexes on both sides; empty = unfiltered full universe). */
  industry_ids: string[];
}

/** One stride-grid sample of the four ratio rolling means. */
export interface PairPctRatioRow {
  /** Stride-grid date (YYYY-MM-DD). */
  date: string;
  /** Minimum-variance hedge ratio h* = -Cov(A,B)/Var(A), RAW mode
   *  (A,B = industry aggregate pct changes; NULL when the window's
   *  pairwise-complete null share exceeds 10%, Var(A) is at the floor,
   *  or beyond the NUMERIC(10,6) bound). */
  hedge_raw_ma5d: number | null;
  hedge_raw_ma20d: number | null;
  hedge_raw_ma60d: number | null;
  hedge_raw_ma252d: number | null;
  /** Same ratio on market-offset series A' = A - M, B' = B - M (M =
   *  benchmark_market index pct — the market factor cancelled; the
   *  opposite-moves regime where the buy-to-hedge answer lives). */
  hedge_offset_ma5d: number | null;
  hedge_offset_ma20d: number | null;
  hedge_offset_ma60d: number | null;
  hedge_offset_ma252d: number | null;
}

/** Response for GET /api/analysis/pair-pct-ratios?code=&benchmark= */
export interface PairPctRatiosResponse {
  code: string;
  benchmark_code: string;
  interval: number;
  /** Subject grain of the returned series (industry = the AVG over the
   *  industry's member-index rows). */
  grain: PairPctRatioGrain;
  /** Grid-sampled rows, ordered by date ascending. */
  rows: PairPctRatioRow[];
  /** The offset-market benchmark index code (e.g. '000300'). */
  benchmark_market: string;
}

// ----------------------------------------------------------------------------
//  Industry-level Benchmark Attribution — reads pre-materialized rows from
//  analysis.industry_attributions (PK: date, industry_id, benchmark_code).
//  Each row carries industry_shared_weight (SUM of member indices' overlap
//  with the benchmark — can exceed 100) and benchmark_shared_weight (the
//  benchmark's weight on the UNION of industry member stocks — bounded
//  [0, 100]). benchmark_return is computed on-the-fly via a LATERAL join to
//  stats.index_basic_stats.
//
//  Drives the per-industry attribution bar charts (2nd plot onward) on the
//  Market Beta page in "Benchmark Attribution" mode. The 1st plot is
//  the benchmark price chart (clickable to pick a date); each subsequent plot
//  shows the attribution bars for ONE selected industry at the clicked date.
//
//  Source: analysis.industry_attributions (built by
//  analysis.market_beta.attributions — truncate-then-recompute).
// ----------------------------------------------------------------------------
/** One row per (industry_id, benchmark_code, date) — pre-materialized in
 *  analysis.industry_attributions. */
export interface IndustryBenchmarkAttributionRow {
  /** Benchmark index code (e.g. "000300"). */
  benchmark_code: string;
  /** Display name of the benchmark (looked up from stats.index_identity). */
  benchmark_name: string;
  /** As-of date (YYYY-MM-DD). */
  date: string;
  /** SUM of member indices' code_sec_shared_weight with the benchmark, from
   *  analysis.industry_attributions. Can exceed 100 (sum of multiple member
   *  portfolios — expected, NOT double-counting). NULL when no overlap data. */
  industry_shared_weight: number | null;
  /** Benchmark's weight on the UNION of industry member stocks, from
   *  analysis.industry_attributions. Bounded [0, 100] (percent). NULL when
   *  the benchmark has no composition data; 0 when no overlap. */
  benchmark_shared_weight: number | null;
  /** TRUE iff the benchmark index is broad-market (from stats.sec_index_tags). */
  is_broad_market: boolean | null;
  /** Benchmark's FRACTIONAL daily return = (close_t - close_{t-1}) /
   *  close_{t-1}. Computed on-the-fly via LATERAL join to
   *  stats.index_basic_stats (NOT stored as a DB column). NULL when no
   *  previous-day close. */
  benchmark_return: number | null;
}

/** Response for GET /api/analysis/industry-benchmark-attribution?industry_id=...
 *  &date=YYYY-MM-DD (date optional, defaults to latest available). */
export interface IndustryBenchmarkAttributionResponse {
  industry_id: string;
  industry_label: string;
  /** As-of date for the attribution (latest available when no `date` was
   *  requested). Empty string when no rows exist for the industry. */
  latest_date: string;
  /** One row per benchmark. Empty when the analysis hasn't been run or the
   *  industry has no member indices. */
  benchmarks: IndustryBenchmarkAttributionRow[];
}

// ----------------------------------------------------------------------------
//  Industry Attribution Benchmark list + price chart — drives the benchmark
//  dropdown and the 1st plot (benchmark price chart, clickable to pick a
//  date) in "Benchmark Attribution" mode on the Market Beta page.
// ----------------------------------------------------------------------------

/** One entry in the benchmark dropdown — a benchmark index code that appears
 *  in analysis.industry_attributions, enriched with display name and
 *  is_broad_market flag. Broad-market benchmarks are sorted first. */
export interface IndustryAttributionBenchmarkEntry {
  benchmark_code: string;
  benchmark_name: string;
  is_broad_market: boolean | null;
}

/** Response for GET /api/analysis/industry-attribution/benchmarks — the list
 *  of all benchmark codes that appear in analysis.industry_attributions. */
export interface IndustryAttributionBenchmarksResponse {
  benchmarks: IndustryAttributionBenchmarkEntry[];
}

/** One row in the benchmark price series — date, raw close, fractional
 *  daily return, and trading amount (yuan). The trading amount drives the
 *  optional bar overlay on the BenchmarkPriceChart, where each selected
 *  industry's `benchmark_shared_weight` proportion of the bar is highlighted
 *  in the industry's color (bar total = benchmark trading amount). */
export interface BenchmarkPriceRow {
  date: string;
  close: number | null;
  daily_return: number | null;
  /** Benchmark's daily trading turnover in yuan (stats.index_basic_stats.trading_amount).
   *  NULL when no trading_amount row exists for this date. */
  trading_amount: number | null;
}

/** Response for GET /api/analysis/industry-attribution/benchmark-price?code=... */
export interface BenchmarkPriceChartResponse {
  code: string;
  name: string;
  rows: BenchmarkPriceRow[];
}

// ----------------------------------------------------------------------------
//  Industry Attribution Non-This-Industry Price Series — drives the green/red
//  shade overlay on the BenchmarkPriceChart in "Benchmark Attribution" mode.
//  One row per date for a given (industry_id, benchmark_code) pair, containing
//  the non-this-industry price columns + shared weight. Only broad-market
//  benchmarks have non-NULL non_this_industry_* values. (The benchmark close /
//  rebased columns and the 5/20/120/252/504d rolling windows were trimmed
//  2026-12-12 — the benchmark line comes from the /benchmark-price endpoint
//  fetched once per benchmark and only the 60d window was ever read.)
// ----------------------------------------------------------------------------

/** One row in the non-this-industry price series. */
export interface IndustryAttributionPriceSeriesRow {
  date: string;
  /** Non-industry price rebased to 100, computed over the trailing
   *  60-trading-day window ending on `date`. The ONLY materialized window
   *  (drives the BenchmarkPriceChart shade overlay — both display modes use
   *  it; the former daily-snapshot column and the 5/20/120/252/504d windows
   *  had no reader and were trimmed 2026-12-12). NULL for non-broad-market
   *  benchmarks. */
  non_this_industry_rolling_60days_price: number | null;
  /** Benchmark's weight % (0-100) on the UNION of this industry's member
   *  stocks (latest stats.sec_composition snapshot). Sourced directly from
   *  analysis.industry_attributions.benchmark_shared_weight. Used by the
   *  BenchmarkPriceChart bar overlay: highlighted portion of each bar =
   *  trading_amount × (benchmark_shared_weight / 100); the bar TOTAL always
   *  equals the benchmark's trading_amount on that date. NULL when the
   *  benchmark has no composition data. */
  benchmark_shared_weight: number | null;
}

/** Response for GET /api/analysis/industry-attribution/non-this-industry-price
 *  ?industry_id=BANKS&benchmark_code=000300 */
export interface IndustryAttributionPriceSeriesResponse {
  industry_id: string;
  industry_label: string;
  benchmark_code: string;
  benchmark_name: string;
  /** TRUE iff the benchmark is broad-market (non_this_industry_* will be
   *  non-NULL). FALSE or NULL when the benchmark is not broad-market — the
   *  frontend shows a placeholder message. */
  is_broad_market: boolean | null;
  rows: IndustryAttributionPriceSeriesRow[];
}

// ----------------------------------------------------------------------------
//  Industry Hypes & Drains — pre-computed top-5 (HYPE) + bottom-5 (DRAIN)
//  industries ranked by attribution contribution to a COMPOSITE broad-market
//  benchmark. Drives the "Hypes & Drains" sub-toggle in "Market Trend" mode
//  on the Market Beta page.
//
//  GET /api/analysis/industry-hypes-and-drains
//    ?benchmark_code=000300&period_days=120&date=YYYY-MM-DD
// ----------------------------------------------------------------------------

/** One ranked industry in the hypes_and_drains response. */
export interface IndustryHypesAndDrainsRow {
  rank_side: "HYPE" | "DRAIN";
  rank: number;
  industry_id: string;
  industry_label: string;
  /** Signed attribution contribution = benchmark_return_Nd
   *  minus non_industry_return_Nd. Positive = HYPE, negative =
   *  DRAIN. NULL when no overlap. */
  metric_value: number | null;
  /** Benchmark N-day return (signed). */
  benchmark_return_nd: number | null;
  /** Non-this-industry N-day return (signed). */
  non_industry_return_nd: number | null;
  /** Industry's benchmark_shared_weight (latest snapshot, percent 0-100). */
  benchmark_shared_weight: number | null;
}

/** One date row in the benchmark price series. */
export interface HypesDrainsBenchmarkRow {
  date: string;
  /** Raw benchmark close. */
  close: number | null;
  /** Fractional daily return = (close_t - close_{t-1}) / close_{t-1}. */
  daily_return: number | null;
  /** Benchmark trading amount (yuan). */
  trading_amount: number | null;
}

/** One date row in an industry's daily series. `rolling` is the industry's
 *  SHARED PORTFOLIO trailing-N-day return factor (100-based), compounded by
 *  the API from the daily decomposition identity — the same math as the
 *  build's hype metric. The frontend plots it directly as the industry
 *  curve (rebased to 100 at the window start, like the benchmark's own
 *  N-day rebasing); hype = rolling/100 - 1 - benchmark_return_nd. */
export interface HypesDrainsIndustrySeriesRow {
  date: string;
  /** Shared-portfolio trailing-N-day 100-based factor (null before the
   *  window fills). */
  rolling: number | null;
  /** benchmark_shared_weight (percent 0-100) on this date. */
  benchmark_shared_weight: number | null;
}

/** One industry's full rolling price series (daily). The industry's
 *  seasonal ranking info is in SeasonalRankingRow[] — this interface
 *  only carries the daily price data. */
export interface HypesDrainsIndustrySeries {
  industry_id: string;
  industry_label: string;
  rows: HypesDrainsIndustrySeriesRow[];
}

/** One seasonal (monthly) ranking row: which industry is rank 1-5
 *  HYPE or DRAIN for a given month. */
export interface SeasonalRankingRow {
  /** Month key, e.g. "2026-08". */
  season_qkey: string;
  rank_side: "HYPE" | "DRAIN";
  /** Rank within the rank_side bucket (1-5). */
  rank: number;
  industry_id: string;
  industry_label: string;
  /** Peak attribution contribution within the month.
   *  HYPE = MAX of daily metric_value, DRAIN = MIN. */
  peak_metric_value: number | null;
}

/** One calendar month with its date boundaries. */
export interface SeasonInfo {
  /** Month key, e.g. "2026-08". */
  season_qkey: string;
  /** Inclusive start date (YYYY-MM-DD). */
  season_start: string;
  /** Inclusive end date (YYYY-MM-DD). */
  season_end: string;
}

/** Response for GET /api/analysis/industry-hypes-and-drains. */
export interface IndustryHypesAndDrainsResponse {
  benchmark_code: string;
  benchmark_name: string;
  period_days: number;
  /** Weighting method: 'equal' (raw attribution contribution) or 'amt'
   *  (contribution × shared_trading_amt — absolute yuan impact). */
  weighting: "equal" | "amt";
  /** Full benchmark price series (close + daily_return + trading_amount). */
  benchmark_series: HypesDrainsBenchmarkRow[];
  /** All seasonal (monthly) rankings — which industry is top/bottom 5
   *  per month. Drives the ACTIVE/FADING/HIDDEN state machine. */
  seasonal_rankings: SeasonalRankingRow[];
  /** All calendar months that have rankings, with date boundaries. */
  seasons: SeasonInfo[];
  /** Rolling price series for ALL industries that appear in ANY season's
   *  ranking. Each industry's daily curve is plotted; opacity is determined
   *  by the seasonal state machine. */
  industry_series: HypesDrainsIndustrySeries[];
}

// ----------------------------------------------------------------------------
//  Intraday Movements — per-5-min-tick % change vs previous trading day's
//  close for the benchmark + ALL industries (shaded areas) + member indices.
//  Populated by python -m live.sec_alloc_live_attribution into
//  live.sec_alloc_live_attribution (per-tick member + benchmark %) with
//  industry identity joined from stats.sec_classification and aggregates
//  computed at query time.
//
//  Top plot: benchmark_price_pct line + per-industry SHADED AREAS
//  (industry_price_pct with areaStyle). Clicking a 5-min tick selects it
//  for the middle + bottom plots.
//  Middle plot: bar chart of industry_price_pct at the clicked tick,
//  sorted by signed value. Green = positive, red = negative. Clicking an
//  industry bar selects it for the bottom plot.
//  Bottom plot: bar chart of code_price_pct for the clicked industry's
//  member indices at the clicked tick, sorted by signed value.
//
//  GET /api/live-data/intraday-movements
//    ?benchmark_code=000922&date=YYYY-MM-DD
//  (date optional → latest available)
// ----------------------------------------------------------------------------

/** One 5-min tick of benchmark_price_pct (top plot main line). */
export interface IntradayMovementsBenchmarkTick {
  /** "HH:MM:SS" — bar timestamp within the trading day. */
  time: string;
  /** Benchmark close / prev_day_close - 1 (decimal, e.g. 0.0035 = +0.35%). */
  benchmark_price_pct: number | null;
}

/** One (tick, industry) data point — drives the top plot SHADED AREAS and
 *  the middle plot bars at any clicked tick. */
export interface IntradayMovementsIndustryTick {
  time: string;
  industry_id: string;
  industry_label: string;
  /** TRUE for strategy themes, FALSE for industries. */
  is_strategy: boolean;
  /** Mean of member indices' code_price_pct across this industry at this tick. */
  industry_price_pct: number | null;
  /** industry_price_pct - benchmark_price_pct (signed diff). NULL when either
   *  side is NULL. Drives the top plot SHADE color (green > 0, red < 0)
   *  centered about the benchmark line — NOT a 0-baseline area. */
  industry_price_pct_vs_benchmark: number | null;
}

/** One (code, tick, industry) data point — drives the bottom plot bars at
 *  the clicked tick + clicked industry. */
export interface IntradayMovementsMemberTick {
  time: string;
  /** Member index code (e.g. "000016"). */
  code: string;
  /** Display name from stats.index_identity (falls back to code). */
  code_name: string;
  industry_id: string;
  /** Member index close / prev_day_close - 1. */
  code_price_pct: number | null;
}

/** Distinct industry — for the legend & color map. */
export interface IntradayMovementsIndustry {
  industry_id: string;
  industry_label: string;
  is_strategy: boolean;
}

/** Response for GET /api/live-data/intraday-movements. */
export interface IntradayMovementsResponse {
  benchmark_code: string;
  benchmark_name: string;
  /** As-of date (YYYY-MM-DD). Latest available when no `date` was requested. */
  date: string;
  /** "HH:MM:SS" — the latest 5-min tick (default selection for middle plot). */
  latest_time: string;
  /** Benchmark % change per 5-min tick — drives the top plot main line. */
  benchmark_series: IntradayMovementsBenchmarkTick[];
  /** All industries' % change per (tick, industry) — drives the top plot
   *  SHADED AREAS + middle plot bars at clicked tick. */
  industry_series: IntradayMovementsIndustryTick[];
  /** Member indices' % change per (code, tick, industry) — drives the
   *  bottom plot bars at clicked tick + clicked industry. */
  member_series: IntradayMovementsMemberTick[];
  /** Distinct industries — for the legend & color map. */
  industries: IntradayMovementsIndustry[];
}

// ----------------------------------------------------------------------------
//  Intraday Movements — Prev-Day OHLC (raw daily OHLC of the previous trading
//  day for the benchmark + every member index of the benchmark's universe).
//  Drives the single prev-day OHLC bar prepended BEFORE the 09:30 tick on
//  the Market Movements top plot (GET /api/live-data/intraday-movements/
//  prev-day-ohlc). The client converts to % vs the entry's own close
//  (close → 0.0) so the bar shares the "% change vs prev close" y-axis with
//  today's intraday curves; industry candles are aggregated client-side as
//  the MEAN of member %s (equal-weight, same semantics as industry_price_pct).
// ----------------------------------------------------------------------------
/** Raw OHLC of one code on the previous trading day. */
export interface PrevDayOhlcEntry {
  /** The previous trading day (YYYY-MM-DD). */
  date: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
}

/** One member index's prev-day OHLC (+ industry attribution). */
export interface PrevDayOhlcMember extends PrevDayOhlcEntry {
  /** Member index code. */
  code: string;
  /** Display name from stats.index_identity (falls back to code). */
  code_name: string;
  industry_id: string;
}

/** Response for GET /api/live-data/intraday-movements/prev-day-ohlc. */
export interface PrevDayOhlcResponse {
  benchmark_code: string;
  /** The live date (YYYY-MM-DD) this prev-day data serves. */
  date: string;
  /** Benchmark prev-day raw OHLC (drives the DEFAULT prev-day bar). */
  benchmark: PrevDayOhlcEntry | null;
  /** Every member index of the benchmark universe with its prev-day raw
   *  OHLC — aggregated client-side per industry when an industry is clicked. */
  members: PrevDayOhlcMember[];
}

// ----------------------------------------------------------------------------
//  Live Sec-Alloc Attribution (live schema) — per-industry aggregates at ONE
//  5-min tick, computed at query time from live.sec_alloc_live_attribution
//  with trading-amount weights (stats.index_basic_stats, prev day) and
//  composition-overlap shared weights (stats.cross_stats) joined at read
//  time. Drives the "By Trading Amt / Equal" toggle on the Intraday
//  Attribution panel of the Market Movements page
//  (GET /api/live-data/sec-alloc-live/attribution).
// ----------------------------------------------------------------------------
/** One industry's aggregates at one tick. */
export interface SecAllocLiveAttributionIndustry {
  industry_id: string;
  /** TRUE for strategy themes, FALSE for real industries. */
  is_strategy: boolean;
  /** Trading-amount-weighted aggregate (FRACTION): SUM(weight × pct) /
   *  SUM(weight) over members with non-NULL pct. NULL while only fallback
   *  rows exist (no prev-day trading-amount ref yet). */
  weighted_pct: number | null;
  /** Plain member average pct (FRACTION) — works with and without the ref. */
  equal_pct: number | null;
  /** Members covered at this tick. */
  member_count: number;
}

/** Response for GET /api/live-data/sec-alloc-live/attribution. */
export interface SecAllocLiveAttributionResponse {
  benchmark_code: string;
  /** As-of date (YYYY-MM-DD). */
  date: string;
  /** "HH:MM:SS" tick. */
  time: string;
  /** TRUE iff a weighted (ref-based) row set exists for this benchmark+date
   *  — drives the UI: the "By Trading Amt" button is DISABLED while FALSE
   *  (only fallback is_without_trading_amt = TRUE rows exist, e.g. prev-day
   *  basic_stats lagging or the heavy ref pass still running). */
  weighted_available: boolean;
  industries: SecAllocLiveAttributionIndustry[];
}

// ----------------------------------------------------------------------------
//  Industry ETF Contribution — drives the "ETF Contribution" view on the
//  Market Beta page. Mirrors "Benchmark Attribution" but replaces
//  benchmark-indices with ETFs as the unit of analysis.
//
//  1st plot: multi-ETF price line chart — each ETF's daily close rebased to
//  100 at its OWN first available date (cascading rebasing: a later-listed
//  ETF starts at the MEAN of already-active ETFs on its first date so it
//  blends in rather than jumping to 100). Clickable to pick the as-of date.
//
//  2nd+ plots: per-industry bar charts — each bar = one ETF showing its
//  trading amount (capital flow) and % share of the industry total.
//
//  Source: stats.etf_basic_stats (close), stats.etf_liquidity_margin
//  (trading_amount), stats.sec_classification (ETF→parent_index→industry_id
//  linkage). Industry aggregate from analysis.industry_etf_contribution.
// ----------------------------------------------------------------------------

/** One row in an ETF's daily close series (for the 1st plot). */
export interface IndustryEtfPriceRow {
  date: string;
  close: number | null;
  /** ETF daily trading turnover (yuan) from stats.etf_liquidity_margin.trading_amount.
   *  Drives the optional "Trading Amt" bar overlay on the price chart — each
   *  ETF's bar segment is its proportional share of the date's total ETF
   *  trading amount. NULL when no liquidity data. */
  trading_amount: number | null;
}

/** One ETF's price series entry — code, name, parent index, and close rows. */
export interface IndustryEtfPriceSeriesEntry {
  etf_code: string;
  etf_name: string;
  /** The member index code this ETF tracks (stats.sec_classification.parent_index_code). */
  parent_index_code: string;
  industry_id: string;
  industry_label: string;
  rows: IndustryEtfPriceRow[];
}

/** Response for GET /api/analysis/industry-etf-contribution/etf-price
 *  ?industry_ids=BANKS,AI — multi-ETF price series for the 1st plot. */
export interface IndustryEtfPriceSeriesResponse {
  industry_ids: string[];
  etfs: IndustryEtfPriceSeriesEntry[];
}

/** One ETF row in the per-industry contribution bar chart (2nd+ plots). */
export interface IndustryEtfContributionBarRow {
  etf_code: string;
  etf_name: string;
  parent_index_code: string;
  /** ETF daily trading turnover (yuan) from stats.etf_liquidity_margin.trading_amount. */
  trading_amount: number | null;
  /** ETF FRACTIONAL daily return = (close_t - close_{t-1}) / close_{t-1}.
   *  Computed on-the-fly. NULL when no previous-day close. */
  etf_return: number | null;
}

/** Response for GET /api/analysis/industry-etf-contribution/etf-bars
 *  ?industry_id=BANKS&date=YYYY-MM-DD (date optional → latest). */
export interface IndustryEtfContributionBarsResponse {
  industry_id: string;
  industry_label: string;
  /** As-of date (latest available when no `date` was requested). */
  date: string;
  /** Industry aggregate ETF trading amount (pool_size='all') from
   *  analysis.industry_etf_contribution. NULL when no aggregate row exists. */
  industry_etf_trading_amount: number | null;
  /** 5-day MA of the industry aggregate. NULL when no MA data. */
  industry_etf_trading_amount_ma5: number | null;
  /** 20-day MA of the industry aggregate. NULL when no MA data.
   *  Exposed by the UI "Trading Amt" MA selector alongside MA5. */
  industry_etf_trading_amount_ma20: number | null;
  etfs: IndustryEtfContributionBarRow[];
}

// ----------------------------------------------------------------------------
//  Industry Stock Attribution — per-industry daily pct-change bucket
//  distribution (the audit view on the Market Beta page: "how many stocks
//  in industry X rose >= 7.5% today"). Source:
//  analysis.industry_stock_change_dist (bucket = the
//  'stock_change_bucket' static.label_dim code, 12 codes drop tail ->
//  rise tail).
// ----------------------------------------------------------------------------

/** One bucket of the per-industry pct-change distribution. */
export interface IndustryStockAttributionBucket {
  /** The 'stock_change_bucket' label_dim code (0 '<-17.5%' .. 11 '>=17.5%'). */
  bucket: number;
  /** Decoded bucket label, e.g. '7.5~12.5%'. */
  bucket_label: string;
  /** Number of member stocks whose pct_change falls in this bucket. */
  stock_count: number;
  /** stock_count / total_stocks (fraction 0-1). Null when total_stocks is 0. */
  pct_of_industry: number | null;
}

/** Response for GET /api/analysis/industry-stock-attribution
 *  ?industry_id=BANKS&date=YYYY-MM-DD (date optional → latest). */
export interface IndustryStockAttributionResponse {
  industry_id: string;
  industry_label: string;
  /** As-of date (latest available when no `date` was requested). */
  date: string;
  /** Total mapped stocks with non-NULL pct_change on the date
   *  (= SUM of the buckets' stock_count). */
  total_stocks: number;
  /** All 12 buckets in code order (drop tail -> rise tail). Empty when the
   *  industry has no distribution data at all. */
  buckets: IndustryStockAttributionBucket[];
  /** The 90 most recent available dates (DESC) — feeds the view's date
   *  dropdown. */
  available_dates: string[];
}

// ----------------------------------------------------------------------------
//  Live Data — intraday 5-min bars (index + stock)
//  Source: stats.index_intraday_5min / stats.stock_intraday_5min
//  ETF is currently unsupported (no stats.etf_intraday_5min table) — the
//  frontend renders an empty placeholder for the ETF tab.
// ----------------------------------------------------------------------------
/** Security type for Live Data. ETF returns an empty payload. */
export type LiveDataSecType = "index" | "stock";

/** One 5-minute intraday OHLC bar. The `volume` column is only present on
 *  the stock table (NULL for indices — the SSE index endpoint does not
 *  publish per-bar volume). */
export interface LiveDataIntradayBar {
  time: string;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  volume: number | null;
  change: number | null;
  change_pct: number | null;
}

/** One code with its intraday bars for a single date. */
export interface LiveDataBundle {
  code: string;
  name: string;
  sector_id: string;
  sector_label: string;
  industry_id: string;
  industry_label: string;
  bars: LiveDataIntradayBar[];
}

/** Paginated response for the Live Data combined endpoint. */
export interface LiveDataCombinedResponse {
  type: LiveDataSecType;
  /** Trading day (YYYY-MM-DD) the bars belong to. Empty when no data exists. */
  date: string;
  sector_id: string;
  industry_id: string;
  codes: LiveDataBundle[];
  total_codes: number;
  total_pages: number;
  page: number;
  page_size: number;
}

/** Response for GET /api/live-data/dates?type=index — distinct trading days
 *  with at least one intraday bar, descending (most recent first). */
export interface LiveDataDatesResponse {
  type: LiveDataSecType;
  dates: string[];
}

// ----------------------------------------------------------------------------
// Live Options — intraday OI-weighted moneyness skewness
//  GET /api/live-options/* — spot bars from the underlying's 5-min table +
//  the computed series in live.options_intraday_skewness (written on
//  demand by python -m live.options_intraday_skewness; the per-bar OI is
//  the estimator prev-day daily OI + day-cumulative traded volume).
// ----------------------------------------------------------------------------

/** Target type of an option underlying: ETF venues (SZSE/SSE) vs index
 *  venue (CFFEX). Routes which 5-min spot table backs the chart. */
export type LiveOptionsTargetType = "ETF" | "INDEX";

/** Sentinel expiry_date of the MEAN series row (all active expiry groups
 *  blended) — real rows carry their group's actual expiry date. */
export const LIVE_OPTIONS_MEAN_EXPIRY = "9998-12-31";

/** One 5-min bar of the underlying's spot (close only — the chart's solid
 *  line; time is the 5-min bar END time 'HH:MM'). */
export interface LiveOptionsSpotBar {
  time: string;
  close: number;
}

/** One computed skewness point: a (time × expiry group) pair, or the MEAN
 *  row (expiry_date = LIVE_OPTIONS_MEAN_EXPIRY). Semantics mirror
 *  analysis.options_skewness_stats skew_type='oi_moneyness': skew_price =
 *  S(t) × E[M], E[M] = Σ(OI·K/S(t)) / Σ(OI) with OI per bar estimated as
 *  prev-day daily OI + day-cumulative traded volume. */
export interface LiveOptionsSkewPoint {
  time: string;
  expiry_date: string;
  /** Underlying 5-min close the point was computed at (yuan / index pts). */
  spot: number | null;
  skew_price: number | null;
  skew_pct: number | null;
  /** Group's total OI weight (contracts; drives the line-width encoding). */
  oi_total: number | null;
  otm_call_share: number | null;
  otm_put_share: number | null;
  skew_type: SkewType;
}

/** Response for GET /api/live-options/oi-skew-intraday. */
export interface LiveOptionsOiSkewResponse {
  underlying_code: string;
  /** Trading day the bars belong to (resolved to the latest when omitted). */
  date: string;
  /** Date of the prev-trading-day options snapshot the OI base came from
   *  (null when no snapshot exists before the date). */
  snapshot_date: string | null;
  bars: LiveOptionsSpotBar[];
  series: LiveOptionsSkewPoint[];
  /** True when this request spawned the on-demand compute (rows were
   *  missing or stale — the response may still predate the run finishing). */
  computing: boolean;
}

/** Response for GET /api/live-options/dates — distinct trading days with
 *  spot bars for the underlying, descending. */
export interface LiveOptionsDatesResponse {
  underlying_code: string;
  dates: string[];
}

/** Response for GET /api/live-options/run/status — process-id tag → running. */
export interface LiveOptionsRunStatusResponse {
  status: Record<string, boolean>;
}


// ----------------------------------------------------------------------------
//  Strategy — singleton backtest
//  GET /api/strategy/singleton/backtest?sec_type=index&code=000970
//  Reads PRE-COMPUTED backtest results from strategy.strategy_identity +
//  strategy.strategy_results (1:1 results) + strategy.trade_decision. Each
//  decision carries normalized_fill_price (base = 100 at the first BUY fill),
//  and summary.first_buy_fill_price is the chart's normalization anchor.
// ----------------------------------------------------------------------------
export interface StrategyDecision {
  decision_no: number;
  side: "BUY" | "SELL";
  exec_date: string;
  qty: number;
  /** The MODEL's own 0-100 confidence of this decision, set only when the
   *  engine's BUY confidence is a quantity rather than a confidence: the
   *  oracle's compounding account sizes a BUY as the whole current wealth,
   *  so its `qty` is the all-in quantity (above 100 as the account grows).
   *  null / absent on every other run — there a BUY's confidence IS its
   *  qty, and a SELL's is qty / total_qty_before. */
  confidence?: number | null;
  fill_price: number;
  /** fill_price rebased to 100 at the first BUY fill (= fill_price /
   *  summary.first_buy_fill_price * 100). First BUY = 100; later fills read
   *  as % change from entry (105 = +5%, 94 = -6%). */
  normalized_fill_price: number;
  /** Weighted-avg BUY normalized_fill_price across all historical BUYs still
   *  in the remaining position (the cost basis realized_pnl is computed
   *  against). For BUY: the post-BUY value (new weighted average including
   *  this BUY). For SELL: the pre-SELL value used to compute realized_pnl
   *  (= qty_sold × (sell_norm - this_value)); stays constant across partial
   *  SELLs and is the last cost basis before reset to 0 when shares reach 0. */
  normalized_mean_buy_price: number;
  position_before: number;
  position_after: number;
  cash_before: number;
  cash_after: number;
  /** Cumulative quantity (in qty/confidence units, NOT /100) before/after
   *  this decision. BUY adds qty (= confidence); SELL subtracts qty_sold
   *  (= (confidence/100) * total_qty_before). */
  total_qty_before: number;
  total_qty_after: number;
  realized_pnl: number;
  /** Slippage = |fill_price - close| / 100: how far the worst-case OHLC fill
   *  deviates from the day's close, normalized to per-100-shares scale.
   *  ≥ 0 for both BUY and SELL. */
  slippage: number | null;
  /** Fee = 0.2% of BUY notional (normalized money). BUY only; 0 for SELL.
   *  Deducted from cash_after on BUY. */
  fee: number | null;
  signal_value: number | null;
  signal_reason: string;
  /** FT stressed confidence when OHLC moved UP. NULL = no FT applied.
   *  0 = trade would be removed under UP stress (signal sign flipped).
   *  >0 = stressed signal magnitude (confidence was cut but trade fires). */
  ft_stressed_conf_up: number | null;
  /** FT stressed confidence when OHLC moved DOWN. NULL = no FT applied.
   *  0 = trade would be removed under DOWN stress. >0 = stressed magnitude. */
  ft_stressed_conf_down: number | null;
}

export interface StrategyOhlcRow {
  date: string;
  open: number | null;
  close: number | null;
  high: number | null;
  low: number | null;
  trading_amount: number | null;
  ma5: number | null;
  ma60: number | null;
}

/** One SIGNAL MARK the strategy plot overlays beside its executed
 *  decisions — derived read-side from the run's stored config + the
 *  analysis_signals rows (no run writes). The chart renders the
 *  three-state marker vocabulary on the confidence sign:
 *  confidence 0 (state "off") = the light buy/sell triangle — the
 *  signal FIRED but the run's TRAINED kernel turned its gate dim off
 *  (the family / individual custom rule at resolved weight 0; the
 *  blend already treats these as zero confidence);
 *  confidence < 0 (state "no_action") = the veto ✕ — the explicit
 *  NO BUY / NO SELL mark of the negative-confidence tier (the
 *  no-action rule sub types + the reject rows), in the declined
 *  action's own hue. */
export interface StrategySignalMark {
  date: string;
  /** The event's own side / the mark's DECLINED action. */
  action: "buy" | "sell";
  /** "off" — fired but turned off by the trained kernel (confidence 0);
   *  "no_action" — the negative-confidence mark. Derived from the
   *  confidence sign; carried explicitly for the render switch. */
  state: "off" | "no_action";
  /** The signal_type label (mov_rsi, macd, …; "custom" for a custom-rule
   *  fire). */
  family: string;
  /** The decoded signal_sub_type label — the fired / marking rule's name
   *  (rsi_quiet_sell, open_close_gap, …); null when the mark carries no
   *  rule identity (the admitted custom marks ride the day-side
   *  admission view, which returns flags only). */
  sub_label: string | null;
  /** 0 for "off"; the recorded negative bp confidence for "no_action". */
  confidence: number;
}

/** Daily portfolio state (one row per trading day from first BUY to end).
 *  unrealized_pnl = (total_qty/100) * (normalized_close - cost_basis_norm)
 *  — P&L if all remaining position were sold at the day's close.
 *  normalized_mean_buy_period = weighted-avg BUY period (calendar days since
 *  first BUY), weighted on remaining qty; mean holding time =
 *  (trade_date − first_buy_date).days − normalized_mean_buy_period.
 *  return_rate = ANNUALIZED return on capital = (total_pnl / capital_deployed
 *  / max(mean_holding_days, 1)) × 252. 0 when total_qty = 0 or
 *  mean_holding_days <= 0. */
export interface StrategyDailyRow {
  trade_date: string;
  unrealized_pnl: number;
  total_pnl: number;
  realized_pnl_cum: number;
  total_qty: number;
  position_value: number;
  normalized_mean_buy_period: number;
  /** ANNUALIZED return on capital = (total_pnl / ((total_qty/100) *
   *  normalized_mean_buy_price) / max(mean_holding_days, 1)) × 252. 0 when
   *  total_qty = 0 (no capital at risk) or mean_holding_days <= 0. */
  return_rate: number;
  /** Annualized Sharpe ratio (×√252, rf=0) of daily Δtotal_pnl over ALL
   *  history up to this trade_date. 0 when < 2 deltas or σ = 0. */
  sharpe_ratio: number;
  /** Annualized Sharpe ratio over a rolling 252-trading-day window (~1 year). */
  sharpe_ratio_252d: number;
  /** Annualized Sharpe ratio over a rolling 504-trading-day window (~2 years). */
  sharpe_ratio_504d: number;
}

export interface StrategyBacktestResponse {
  code: string;
  name: string;
  sec_type: StrategySecType;
  ohlc: StrategyOhlcRow[];
  decisions: StrategyDecision[];
  daily: StrategyDailyRow[];
  summary: {
    n_buys: number;
    n_sells: number;
    realized_pnl: number;
    final_cash: number;
    /** Annualized return % — equity rebased to an assumed start cash of 100,
     *  compounded over the run's trading-day span at 252 days/year. */
    annualized_return_pct: number;
    /** exec_date of the FIRST BUY decision — the normalization anchor date
     *  (null if no BUY). */
    first_buy_date: string | null;
    /** fill_price of the FIRST BUY decision — the normalization anchor. The
     *  chart rebases OHLC/MA series off this so the first BUY sits at y=100.
     *  null if no BUY. */
    first_buy_fill_price: number | null;
  };
  /** Fault tolerance percentage (0-20) applied to this run. 0 = baseline. */
  fault_tolerance: number;
  /** The displayed run's strategy_identity.seq_id (null = no run found).
   *  A non-latest value means the run-history selector picked this run. */
  seq_id: number | null;
  /** Display counter of the displayed run (null = no run found). */
  seq_no: number | null;
  /** The displayed run's stored config (params JSONB: trading keys + the
   *  comb block + params_version on portfolio runs). null = no run found. */
  params: Record<string, unknown> | null;
  /** The fired-but-turned-off signals (confidence 0) + the no-action marks
   *  (negative confidence) of the displayed run, derived read-side — see
   *  StrategySignalMark. Empty for debt (no kernel, no marks) and for runs
   *  whose families carry neither. */
  signal_marks: StrategySignalMark[];
}

// ----------------------------------------------------------------------------
//  Strategy — run history (GET /api/strategy/singleton/run-history)
//  Recent strategy_identity runs for one (sec_type, code, strategy_name),
//  newest first. Old runs are retained with is_active=FALSE, so each row
//  is a selectable past run with its stored params config.
// ----------------------------------------------------------------------------
/** One past run in the history list. */
export interface RunHistoryItem {
  seq_id: number;
  seq_no: number;
  strategy_name: string;
  sec_type: StrategySecType;
  code: string;
  start_date: string | null;
  end_date: string | null;
  /** The run's stored config (params JSONB): trading keys + the comb block
   *  + params_version on portfolio runs. */
  params: Record<string, unknown>;
  scenario: string | null;
  status: string | null;
  fault_tolerance: number;
  is_active: boolean;
  created_at: string | null;
}

export interface RunHistoryResponse {
  code: string;
  sec_type: StrategySecType;
  strategy_name: string;
  runs: RunHistoryItem[];
}

// ----------------------------------------------------------------------------
//  Strategy — internal risk metrics
//  GET /api/strategy/singleton/risks?sec_type=index&code=000970
//  Reads pre-computed risk metrics from strategy.strategy_risks +
//  strategy.strategy_risk_period (computed by python -m strategy._risks).
// ----------------------------------------------------------------------------
export type StrategyRiskGrade = "LITTLE" | "LOW" | "MODERATE" | "ELEVATED" | "HIGH";
export type StrategyPeriodType = "year" | "season" | "month";

export interface StrategyRiskSeq {
  seq_id: number;
  code: string;
  total_realized_pnl: number;
  total_abs_pnl: number;
  n_sells: number;
  n_buys: number;
  /** decision_no of the 1st/2nd/3rd-largest gain SELLs (FK → trade_decision). null if fewer trades. */
  pnl_gain_1st_decision_no: number | null;
  pnl_gain_2nd_decision_no: number | null;
  pnl_gain_3rd_decision_no: number | null;
  /** decision_no of the 1st/2nd/3rd-largest loss SELLs (FK → trade_decision). null if fewer trades. */
  pnl_loss_1st_decision_no: number | null;
  pnl_loss_2nd_decision_no: number | null;
  pnl_loss_3rd_decision_no: number | null;
  /** decision_no of the 1st/2nd/3rd-highest-confidence BUYs (by qty desc). FK → trade_decision. null if fewer BUYs. */
  confidence_buy_1st_decision_no: number | null;
  confidence_buy_2nd_decision_no: number | null;
  confidence_buy_3rd_decision_no: number | null;
  // Derived via LEFT JOIN to trade_decision (1st gain / 1st loss details)
  top_gain_pnl: number | null;
  top_gain_exec_date: string | null;
  top_gain_signal_reason: string | null;
  top_loss_pnl: number | null;
  top_loss_exec_date: string | null;
  top_loss_signal_reason: string | null;
  max_30d_abs_pnl: number | null;
  concentration_ratio: number | null;
  concentration_window_start: string | null;
  concentration_window_end: string | null;
  /** Trough date (SELL exec_date where cumulative realized P&L bottomed) of the
   *  WORST peak-to-trough drawdown in cumulative realized P&L. null if no
   *  drawdown episode. */
  drawdown_1st_date: string | null;
  drawdown_2nd_date: string | null;
  drawdown_3rd_date: string | null;
  /** Per-episode drawdown magnitude (trough_cum_pnl - peak_cum_pnl, signed <= 0).
   *  1st == max_drawdown magnitude used transiently for risk_score. null if
   *  no episode for that slot. */
  drawdown_1st_val: number | null;
  drawdown_2nd_val: number | null;
  drawdown_3rd_val: number | null;
  risk_score: number | null;
  risk_grade: StrategyRiskGrade | null;
  /** FT amplified strategy's approximate total PnL. NULL = no FT applied. */
  ft_amplified_total_pnl: number | null;
  /** Worst close-price peak-to-trough drawdown (fractional ratio <= 0) while position > 0. */
  deepest_drop_since_unzero_pos: number | null;
  deepest_drop_since_unzero_pos_peak_date: string | null;
  deepest_drop_since_unzero_pos_trough_date: string | null;
  /** Worst close-price drawdown (fractional ratio <= 0) from a BUY entry (seed = fill_price) to next decision. */
  deepest_drop_since_last_buy: number | null;
  deepest_drop_since_last_buy_peak_date: string | null;
  deepest_drop_since_last_buy_trough_date: string | null;
}

export interface StrategyRiskPeriod {
  seq_id: number;
  code: string;
  period_type: StrategyPeriodType;
  period_value: string;
  n_sells: number;
  n_buys: number;
  realized_pnl: number;
  /** FT amplified realized P&L for this period (sum of per-SELL amplified
   *  P&L). The amplified strategy picks the adverse OHLC direction per SELL
   *  (loss → sell more, gain → sell less). 0 when no FT was applied.
   *  UI plots a cumulative amplified P&L trend line vs the baseline curve. */
  ft_amplified_pnl: number;
  /** Mark-to-market change in unrealized_pnl during this period =
   *  unrealized_pnl(end of period) - unrealized_pnl(end of previous period).
   *  From strategy_daily. Realized + unrealized = total economic P&L for the period. */
  unrealized_pnl: number;
  /** Worst (min, most negative) daily unrealized_pnl within this period —
   *  the deepest intra-period MTM loss. UI draws a transparent red bar. */
  max_loss_unrealized_pnl: number;
  /** Peak (max, most positive) daily unrealized_pnl within this period —
   *  the highest intra-period MTM gain. UI draws a transparent green bar. */
  max_gain_unrealized_pnl: number;
  /** Unrealized_pnl at the LAST trading day of this period (absolute level,
   *  not a change). UI draws the period-end bar for this. */
  end_unrealized_pnl: number;
  abs_pnl: number;
  period_share: number | null;
  is_concentration_hotspot: boolean;
  is_counter_trend: boolean;
}

/** A single contribution factor to the risk_score. One row per
 *  (seq, code, component, sub_key). SUM(contribution) = risk_score. */
export interface StrategyRiskFactor {
  seq_id: number;
  code: string;
  /** realized / unrealized / streak / period_asymmetry / period_tail / fault_tolerance */
  component: "realized" | "unrealized" | "streak" | "period_asymmetry" | "period_tail" | "fault_tolerance";
  /** Human-readable label (e.g. "Realized Loss (30d window)"). */
  label: string;
  /** Window days (1/30/90/365), streak length, or period type (month/season/year). */
  sub_key: string;
  /** This factor's contribution to the total risk_score. */
  contribution: number;
  /** The raw input (loss amount, streak months, dominance ratio, z-score). */
  raw_value: number | null;
  /** The threshold at which this factor contributes 1.0 (or 6.0 for period signals). */
  threshold: number | null;
  /** raw_value / threshold (capped at 4.0) — the exponential driver. */
  ratio: number | null;
}

export interface StrategyRiskResponse {
  code: string;
  sec_type: StrategySecType;
  risk_seq: StrategyRiskSeq | null;
  periods: StrategyRiskPeriod[];
  /** Risk score contribution factors (empty when no risk_seq). */
  risk_factors: StrategyRiskFactor[];
}

// ----------------------------------------------------------------------------
//  Futures Baseline — CFFEX futures curves (v_futures_daily view)
//  One product at a time (IC/IF/IH/IM index or T/TF/TL/TS bond).
//  Frontend plots one curve per contract code; blue gradient for active
//  (farther maturity = lighter blue); grey for matured.
// ----------------------------------------------------------------------------
export type FuturesProductType = "index" | "bond";

/** One CFFEX product available for the Futures tab selector. */
export interface FuturesProduct {
  product_code: string;
  name: string;
  contract_type: FuturesProductType;
  underlying_code: string;
  underlying_name: string;
}

/** Meta info per contract (computed server-side, not a DB column). */
export interface FuturesContractMeta {
  code: string;
  contract_year_month: string;
  /** First trading date in product's calendar. */
  first_date: string;
  /** Last trading date in product's calendar. */
  last_date: string;
  /** TRUE if contract is still active on the product's latest date. */
  is_alive: boolean;
  /** TRUE if trading_amount > 0 on every trading day between first_date
   *  and last_date (continuity filter for "sufficient trading amt" rule). */
  is_continuous: boolean;
}

/** One daily row of a futures contract (from v_futures_daily). */
export interface FuturesRow {
  date: string;
  code: string;
  settlement_price: number | null;
  close: number | null;
  trading_amount: number | null;
  open_interest: number | null;
  days_to_expiry: number | null;
}

/** Response for GET /api/futures/combined?product=IF */
export interface FuturesCombinedResponse {
  product: string;
  product_name: string;
  contract_type: FuturesProductType;
  underlying_code: string;
  underlying_name: string;
  /** Unified product trading-date calendar (union of all contract dates). */
  dates: string[];
  contracts: FuturesContractMeta[];
  rows: FuturesRow[];
  /** Daily close price of the underlying (index) or null for bond futures.
   *  Array length matches dates[]; null where spot unavailable. */
  spot_price: (number | null)[] | null;
}

// ----------------------------------------------------------------------------
// News (text schema — text.news / text.news_keywords, loaded by builds.text)
// One raw article per (title, source, date); industry_id joins the canonical
// (sector_id, industry_id) classification model (UPPERCASE ids: BANKS, SEMI,
// BROAD_SSE, …) so news shares the same nav tree as the rest of the app.
// ----------------------------------------------------------------------------

/** One news article row (item-list shape — content truncated to a snippet). */
export interface NewsItem {
  news_id: number;
  title: string;
  source: string | null;
  date: string;
  url: string | null;
  author: string | null;
  industry_id: string | null;
  /** Parent sector of industry_id in the canonical taxonomy (denormalized;
   *  set iff industry_id is set) — lets an L1-only scope filter at sector
   *  granularity and sector-only items surface under their sector chip. */
  sector_id: string | null;
  /** Upvotes when the source provides them (zhihu); the list is ordered by
   *  this first. NULL for sources without votes — those sort after by date. */
  votes: number | null;
  /** Stored comments for this article (0 when none loaded yet). */
  comment_count: number;
  /** True when the mapped industry had a big market move on this date
   *  (builds.text big_market_mv: |day change| >= 3% AND RSI(3) pinned,
   *  5-td cooldown per industry). */
  is_big_fluctuation: boolean;
  /** LLM digestion sentiment in [-5, 5] (text.news_digestions; jev or the
   *  chat digestion pipeline). NULL while the article is not digested yet. */
  sentiment_level: number | null;
  /** Discourse category of the digested article (text.news_digestions.
   *  category, decoded server-side from the news_category label codes):
   *  discussion | analysis | opinion | statement | other. NULL while the
   *  article is not digested yet; "other" = the detector's read was not
   *  confident enough to classify. */
  category: string | null;
  /** The disingenuous tomorrow-question verdict (text.news_digestions.
   *  is_fake_news): the title asks about the next day's move while the
   *  same origin's earlier items already made explicit directional
   *  statements — opinions/sentiments never trigger it. NULL while the
   *  article is not digested yet. */
  is_fake_news: boolean | null;
  /** First ~200 chars of the article body (or null when not crawled). */
  snippet: string | null;
  /** Funding-inflow verdict (text.news_digestions.is_funding — the jev
   *  read behind the funding keyword gate): the article EXPLICITLY
   *  reports new capital about to flow (state-backed funds investing an
   *  industry, central increases, explicit market-entry arrangements).
   *  NULL while the article is not digested yet. */
  is_funding: boolean | null;
  /** Policy-importance rank (text.news_digestions.importance_rank —
   *  importance_score mapped through the calibrated thresholds 1.0 / 1.5,
   *  decoded server-side from the news_importance label codes:
   *  general | ministry | central — central = the 中央经济工作会议-class
   *  top-tier official meetings / statements). NULL while the article is
   *  not digested yet or carries no rank (below the official keyword
   *  gate / not yet read — NULL is "not ranked", never "unimportant"). */
  importance_rank: number | null;
  /** Decoded importance_rank label (null when importance_rank is null). */
  importance_label: string | null;
}

/** Full article row for the feed's click-to-expand card. */
export interface NewsItemDetail extends Omit<NewsItem, "snippet"> {
  /** Complete article body (untruncated). */
  content: string | null;
  author: string | null;
}

/** One comment in the threaded tree (replies nested under their root). */
export interface NewsComment {
  comment_id: number;
  parent_comment_id: number | null;
  author: string | null;
  content: string | null;
  date: string | null;
  votes: number | null;
  is_reply: boolean;
  replies: NewsComment[];
}

/** Response for GET /api/news/comments — roots carry nested replies. */
export interface NewsCommentsResponse {
  total: number;
  comments: NewsComment[];
}

/** Response for GET /api/news/items. */
export interface NewsItemsResponse {
  total: number;
  items: NewsItem[];
}

/** One date bucket — count of news matching the current industry/search. */
export interface NewsDayCount {
  date: string;
  count: number;
}

/** Response for GET /api/news/calendar. */
export interface NewsCalendarResponse {
  /** Days WITH at least one matching article (zero-count days omitted). */
  days: NewsDayCount[];
  /** Inclusive coverage of the calendar data, so the date bar can lay out
   *  its window even at the edges of the corpus. */
  min_date: string | null;
  max_date: string | null;
}

/** Response for GET /api/news/themes — same SectorNode tree as the security
 *  classification nav, but counts = number of news articles per industry and
 *  items[] always empty (news has no L3 security level). */
export type NewsThemesResponse = SectorNode[];

// ----------------------------------------------------------------------------
// News jev verdicts — the verdict reads every text.news_digestions row
// carries (llm_agents.news_digestions.jev_digest.VERDICT_READS), each the
// raw read p_<key> + its gated bool is_<key>: `stimulus` (the CATALYST
// test — content that could stimulate a market), `market` (market
// RELEVANCE — news, analysis and investor discussions about the market),
// `industry` (INDUSTRY relevance — a specific sector / 板块 or its
// companies is the subject) and `funding` (FUNDING inflow — explicit new
// capital about to flow: state-backed funds investing an industry,
// central increases, explicit market-entry arrangements; a KEYWORD-GATED
// read — static.keyword_maps category_type 'funding'). ONE closed list
// drives the whole surface: the News API's `is_<key>` filter params, the
// service's verdict clause, the api-client's param type and the News
// page's toggle chips. (The policy-importance rank is NOT a verdict —
// it is importance_rank/importance_label on NewsItem, filtered by the
// API's `important` param.)
// ----------------------------------------------------------------------------

export const NEWS_VERDICT_KEYS = ["stimulus", "market", "industry", "funding"] as const;
export type NewsVerdictKey = (typeof NEWS_VERDICT_KEYS)[number];

// ----------------------------------------------------------------------------
// News question search (POST /api/news/search) — live zhihu content search
// driven by the News page question bar; items are raw API payloads, not
// text.news rows (those appear only after the next builds.text run).
// ----------------------------------------------------------------------------

/** One raw zhihu search item (downloader artifact schema, snake keys). */
export interface NewsSearchItem {
  Title: string;
  ContentType: string;
  ContentID: string;
  ContentText: string | null;
  Url: string | null;
  CommentCount?: string;
  VoteUpCount?: string;
  AuthorName: string | null;
  AuthorAvatar?: string | null;
  AuthorBadgeText?: string | null;
  /** Unix-seconds publish/update timestamp (string) — the item's date. */
  EditTime: string | null;
  AuthorityLevel?: string;
  RankingScore?: string;
}

/** Response for POST /api/news/search. */
export interface NewsSearchResponse {
  /** True iff the run exited 0 AND its envelope reported success. */
  success: boolean;
  /** True when NO run was started because one for the same source is
   *  already in flight (process-id-tag dedupe). */
  already_running?: boolean;
  question: string;
  source: string;
  author: string | null;
  /** Items kept (after the optional author filter). */
  total: number;
  /** Items the API returned before any filtering (summed over the query
   *  variants). */
  total_returned: number;
  /** Items dropped as fake dates — EditTime after today (scheduled/wrong
   *  stamps would otherwise ride into the dated corpus). */
  dropped_future?: number;
  /** Query variants the pool spans (raw question + segmented keyword
   *  forms — the API caps one query at 10 items and cannot paginate). */
  queries?: string[];
  /** True when the API submitted the zhihu builds.text ingestion after the
   *  search (fire-and-forget; null when nothing was searched successfully). */
  build_submitted?: boolean | null;
  /** True when the submitted build deduped onto an already-running one —
   *  this search's artifact is picked up by the NEXT build (nightly or the
   *  next search), not the run then in flight. */
  build_already_running?: boolean | null;
  /** Artifact path the response was stored under (temps/zhihu_news/…). */
  out_file: string | null;
  items: NewsSearchItem[];
  /** Diagnostics tails (surfaced on failure). */
  stdout_tail?: string;
  stderr_tail?: string;
}

// ----------------------------------------------------------------------------
// AI (text schema — llm.llm_qa / llm.llm_qa_refs / text.news_digestions,
// written by llm_agents). The DataViz > AI tab renders the Q&A knowledge
// base with the same shape conventions as the News endpoints: the QA "date"
// is qa_date (the question's own data date) bucketed to Asia/Shanghai days,
// industry scope follows the
// canonical (sector_id, industry_id) classification model.
// ----------------------------------------------------------------------------

/** One Q&A row (item-list shape — answer truncated to a 240-char snippet).
 *  Inactive rows (is_active = false) are filtered out server-side and never
 *  appear in any response. */
export interface AiQaItem {
  qa_id: number;
  question: string;
  answer_snippet: string | null;
  industry_id: string | null;
  /** Parent sector of industry_id in the canonical taxonomy (denormalized;
   *  set iff industry_id is set) — lets an L1-only scope filter at sector
   *  granularity and sector-only items surface under their sector chip. */
  sector_id: string | null;
  category: string | null;
  llm_model: string | null;
  language: string | null;
  /** qa_date (the question's own data date) as a YYYY-MM-DD Asia/Shanghai
   *  day, mapped to the latest trading day on/before it (the calendar key). */
  date: string;
  /** updated_at as an Asia/Shanghai timestamp string. */
  updated_at: string;
  /** Articles in the Q&A's news-group provenance (0 when none). */
  n_sources: number;
  /** True when the mapped industry had a big market move on the row's
   *  Shanghai qa_date day (builds.text big_market_mv: |day change| >= 3%
   *  AND RSI(3) pinned, 5-td cooldown per industry). */
  is_big_fluctuation: boolean;
}

/** One reference resolution of a Q&A answer, joined to its article. */
export interface AiQaRefItem {
  /** Representative citation tag of the article (ref_1, …) — the
   *  smallest tag the answer cites among the refs resolving to it. */
  ref: string;
  /** 'exact' (came with the summary response) | 'relevant' (found
   *  after the summary by title search — corpus match or ddgs). */
  ref_type: string;
  /** Provenance behind ref_type: 'summary' | 'corpus' | 'ddgs' (null
   *  on rows stored before the column existed). */
  resolved_via: string | null;
  resolved_url: string | null;
  /** Whether the answer cites the article (any of its tags) — search
   *  results the summarizer did not cite load too, unused. */
  is_used: boolean;
  /** The reference's publish time per the search response (timestamptz str). */
  ref_time: string | null;
  news_id: number;
  title: string;
  source: string | null;
  /** The ref's ACTUAL publish date (llm.llm_qa_refs.ref_time's
   *  Asia/Shanghai day — populated by the Python writers: the search
   *  response's date, else the URL-embedded date). null = unknown —
   *  nothing renders (never a now()/qa-date fallback). Refs whose known
   *  date falls outside the QA's interest window [interest day − 20d,
   *  interest day] are not stored at all. */
  date: string | null;
  url: string | null;
  /** Article content preview for the ref expansion (first 4000 chars,
   *  server-truncated; null for placeholder / content-less rows). */
  content: string | null;
}

/** Full Q&A row for the feed card's click-to-expand fetch. */
export interface AiQaDetail extends Omit<AiQaItem, "answer_snippet"> {
  /** Complete answer (untruncated). */
  answer: string;
  /** Optional supporting passage stored with the Q&A. */
  context: string | null;
  /** Average text.news_digestions sentiment across the Q&A's refs that
   *  have one (null when no digested refs — the digestion agent hasn't
   *  covered them yet). */
  avg_ref_sentiment: number | null;
  /** Refs whose digestion flagged the funding-inflow verdict
   *  (text.news_digestions.is_funding — explicit new capital about to
   *  flow). */
  n_funding_refs: number;
  /** Highest policy-importance rank among the Q&A's refs
   *  (text.news_digestions.importance_rank: 1 ministry, 2 central; null
   *  when no ref carries a rank yet). */
  max_ref_importance: number | null;
  refs: AiQaRefItem[];
}

/** Response for GET /api/ai/items. */
export interface AiQaItemsResponse {
  total: number;
  items: AiQaItem[];
}

/** One date bucket — count of Q&A rows matching the current industry/search. */
export type AiDayCount = NewsDayCount;

/** Response for GET /api/ai/calendar (same shape as the news calendar). */
export type AiCalendarResponse = NewsCalendarResponse;

// ----------------------------------------------------------------------------
// AI ask history (llm.llm_qa_by_ask family + multi_media.src_images, written
// by llm_agents.llm_ask.storage — every data_viz "AI Ask" modal submit). The
// AiPage "QA by Ask" feed renders it with the same shape conventions as the
// knowledge-base endpoints above; the ask "date" is ask_date mapped to the
// latest trading day on/before it.
// ----------------------------------------------------------------------------

/** One persisted ask (item-list shape — answer truncated to a 240-char
 *  snippet; failed asks carry the error tail there instead). */
export interface AiAskHistoryItem {
  ask_id: number;
  question: string;
  answer_snippet: string | null;
  /** 'answered' | 'failed' — failed asks surface with their error tail. */
  status: string;
  online_search: boolean;
  /** The ask's primary instrument code (first scope instrument). */
  code: string | null;
  /** Product identity tag (spec product id, else the submitting page path). */
  product: string | null;
  llm_model: string | null;
  language: string | null;
  /** ask_date as a YYYY-MM-DD Asia/Shanghai day, mapped to the latest
   *  trading day on/before it (the calendar key). */
  date: string;
  /** updated_at as an Asia/Shanghai timestamp string. */
  updated_at: string;
  /** Screenshots linked through llm.llm_qa_ask_context_images. */
  n_images: number;
  /** Derived keyword rows (llm.llm_qa_keywords_by_ask). */
  n_keywords: number;
}

/** One keyword row of an ask (derived at persist time from the payload). */
export interface AiAskHistoryKeyword {
  keyword: string;
  /** 'code' | 'name' | 'product' | 'item' | 'series' — where the keyword
   *  came from (see llm.llm_qa_keywords_by_ask.kind). */
  kind: string;
}

/** One screenshot of an ask (metadata only — bytes come from
 *  GET /api/ai/ask-image?image_id=). */
export interface AiAskHistoryImage {
  image_id: number;
  /** Screenshot slot order within the ask. */
  position: number;
  mime_type: string;
  byte_size: number;
  width: number | null;
  height: number | null;
  /** Producer hint, e.g. 'ai-ask screenshot 2/4'. */
  label: string | null;
}

/** Full ask row for the feed card's click-to-expand fetch. */
export interface AiAskHistoryDetail extends Omit<AiAskHistoryItem, "answer_snippet"> {
  /** Complete answer (null when status = 'failed'). */
  answer: string | null;
  /** Failure detail when status = 'failed'. */
  error_tail: string | null;
  search_query: string | null;
  provider: string | null;
  // Context summary (from llm.llm_qa_ask_context; the full plotInfo JSONB
  // stays server-side — these are the display/searchable fields).
  chart_kind: string | null;
  chart_title: string | null;
  /** Route path the ask was submitted from. */
  page: string | null;
  industry_id: string | null;
  sector_id: string | null;
  window_start: string | null;
  window_end: string | null;
  keywords: AiAskHistoryKeyword[];
  images: AiAskHistoryImage[];
}

/** Response for GET /api/ai/ask-items. */
export interface AiAskHistoryItemsResponse {
  total: number;
  items: AiAskHistoryItem[];
}

// ----------------------------------------------------------------------------
// AI research Q&A (llm.llm_qa_by_research, written by
// llm_agents.llm_qa_by_research's SIX-request generation flow: five
// evaluation-dimension requests — intro / optimistic_forecast /
// pessimistic_forecast / risks / capitalization — then a 6th
// summary+label request). The AiPage "Research" feed renders it;
// answer is the 6th request's SUMMARY (the display content), the five
// dimensions are the expandable detail, and the row's news group is the
// refs mapping (no per-ref table — llm.llm_qa_refs FKs llm.llm_qa only).
// ----------------------------------------------------------------------------

/** One research Q&A row (item-list shape — the summary truncated to a
 *  240-char snippet). */
export interface AiQaResearchItem {
  qa_id: number;
  question: string;
  answer_snippet: string | null;
  industry_id: string | null;
  sector_id: string | null;
  category: string | null;
  /** Dominant investing logic, decoded from the static.label_dim
   *  research_logic code at the API boundary: growth | value | dividend |
   *  commodity | cyclical | defensive | quality | theme | other. */
  logic_label: string;
  llm_model: string | null;
  language: string | null;
  /** qa_date mapped to the latest trading day on/before it (the calendar
   *  key — same contract as AiQaItem.date). */
  date: string;
  updated_at: string;
  /** Articles in the row's merged news-group provenance (0 when none). */
  n_sources: number;
}

/** One source article of a research Q&A row (the news group expanded —
 *  the by-research refs mapping). */
export interface AiQaResearchSource {
  news_id: number;
  title: string;
  source: string | null;
  url: string | null;
  /** Article publish date (text.news.date's day). */
  date: string | null;
  /** Content preview (first 4000 chars, server-truncated). */
  content: string | null;
}

/** Per-dimension reference resolutions of a research Q&A row — each
 *  dimension's [来源：ref_N] citation tags resolved to their articles
 *  (the AiQaRefItem shape, from the row's dim_refs column joined to
 *  text.news). All research refs are exact / summary provenance: they
 *  are the search echoes of the dimension's own request. */
export interface AiQaResearchDimensionRefs {
  intro: AiQaRefItem[];
  optimistic_forecast: AiQaRefItem[];
  pessimistic_forecast: AiQaRefItem[];
  risks: AiQaRefItem[];
  capitalization: AiQaRefItem[];
}

/** Full research Q&A row for the card's click-to-expand fetch. */
export interface AiQaResearchDetail extends Omit<AiQaResearchItem, "answer_snippet"> {
  /** The 5th request's SUMMARY (complete, untruncated) — the card body. */
  answer: string;
  /** The per-dimension reference blocks (【维度】+ formatted hits), kept so
   *  each dimension answer's inline [来源：ref_N] citations stay aligned. */
  context: string | null;
  /** Dimension 1 — general investors' logic (null when its request failed). */
  intro: string | null;
  /** Dimension 2 — the optimistic-scenario 6-12m forecast. */
  optimistic_forecast: string | null;
  /** Dimension 3 — the pessimistic-scenario 6-12m forecast. */
  pessimistic_forecast: string | null;
  /** Dimension 4 — risks. */
  risks: string | null;
  /** Dimension 5 — current market-capital interests. */
  capitalization: string | null;
  /** Average text.news_digestions sentiment across the row's source
   *  articles that have one (null when none digested yet). */
  avg_ref_sentiment: number | null;
  /** Source articles whose digestion flagged the funding-inflow verdict
   *  (text.news_digestions.is_funding). */
  n_funding_refs: number;
  /** Highest policy-importance rank among the row's source articles
   *  (text.news_digestions.importance_rank: 1 ministry, 2 central; null
   *  when none carries a rank yet). */
  max_ref_importance: number | null;
  /** Per-dimension expandable refs (dim_refs joined to text.news); null
   *  on rows stored before dim_refs existed — texts render plain. */
  dimension_refs: AiQaResearchDimensionRefs | null;
  sources: AiQaResearchSource[];
}

/** Response for GET /api/ai/research-items. */
export interface AiQaResearchItemsResponse {
  total: number;
  items: AiQaResearchItem[];
}

// ---------------------------------------------------------------------------
//  Sec board map (stats.sec_board_map) — the code-trend header's board tag
// ---------------------------------------------------------------------------

/** One listing-board entry. Stocks carry exactly ONE entry (their own
 *  listing board, pct=100); ETFs/indices carry one entry per board
 *  present in their latest composition snapshot, pct = composition-weight
 *  share. board: "MAIN" | "STAR" | "GEM" | "BSE". */
export interface SecBoardTag {
  board: string;
  pct: number;
  n_stocks: number;
}

/** Response for GET /api/sec-board?sec_type=…&code=… */
export interface SecBoardMapResponse {
  code: string;
  sec_type: "etf" | "index" | "stock";
  /** Sorted pct DESC; empty when the security has no board data. */
  boards: SecBoardTag[];
  /** Composition snapshot the mix was computed from (null for stocks). */
  snapshot_date: string | null;
}

// ---------------------------------------------------------------------------
//  Forecast next day (strategy.forecast_next_day) — the Strategy → Forecast
//  page's σ-ladder scenario register
// ---------------------------------------------------------------------------

/** One gate family of a forecast decision's model config: its kernel
 *  weight, its share of the gate's weight total, and whether the
 *  forecast can evaluate the family on a synthetic day (a family whose
 *  trigger does not derive from the close never fires in a scenario). */
export interface ForecastFamilyWeight {
  name: string;
  weight: number;
  share: number;
  evaluable: boolean;
}

/** The model config a forecast decision was made under (the decision
 *  row's model_config JSONB — the code's RESOLVED run config at the
 *  time of the decision; the page shows it beside the action). */
export interface ForecastModelConfig {
  strategy_name: string;
  /** The resolved kernel as a run's params carry it (the `kernel` block
   *  the strategy page's kernels.ts parses: gate, history, amplify, the
   *  continuous dims, the normalization). */
  kernel: Record<string, unknown>;
  /** The engine's dust threshold a gate must reach to fire. */
  conf_threshold: number;
  /** Bars a SELL must wait past the last BUY. */
  min_holding_period: number;
  params_version: number | null;
  /** The algo_configs row the kernel resolved from (null = the neutral
   *  default kernel). */
  config_source: Record<string, unknown> | null;
  /** The gate's families with their weights / shares. */
  families: ForecastFamilyWeight[];
  /** The DECISION LOGIC version the forecast ran under (stamped in the
   *  row; absent on the first refactor's rows) — part of the decision
   *  identity the incremental skip compares. */
  logic?: number;
  /** THE INPUTS HORIZON (ISO date): the last bar whose family events +
   *  trend the analysis_signals step had recorded for the code when the
   *  decision was made — never past the row's anchor. Behind the anchor =
   *  the decision was made while the tier lagged a bar (a run between the
   *  bar's landing and the tier's nightly pass: the strategy's frame then
   *  carries no event for the anchor bar yet); the next pass after the
   *  tier catches up re-registers it. Absent on the first refactor's
   *  rows. */
  inputs_through?: string | null;
  /** THE TRIGGER READINGS of the decision's synthetic bar (the
   *  Model-config-trigger columns' data; absent on rows registered
   *  before logic v5): the history kernel's lag-day readings — per
   *  descriptor, per lag day (stringified t-k), the buy / sell reading
   *  the kernel read there (empty when the history is off). */
  history_readings?: Record<string, Record<string, { buy: number; sell: number }>> | null;
  /** The continuous dims' reference readings at the decision — the
   *  analysis valuation / risk curves' as-of own-history rank, under the
   *  dotted registry names (valuation.pe, risk.roof_floor_gap.…). */
  dim_readings?: Record<string, number> | null;
  /** The position level entering the synthetic bar — the simplified
   *  walk: since the last sell (a full exit, the book resets to zero)
   *  the buys accumulated on the 100 base (one full-confidence BUY =
   *  100). Not the kernel's reference walk — the trigger display's
   *  reading. */
  position_level?: number | null;
}

/** One strategy.forecast_next_day row (labels decoded SQL-side through
 *  static.label_dim). trigger_no 0 is the scenario DECISION row — what
 *  the singleton strategy would decide under the σ scenario (its
 *  kernel-blended action; null action = no action), with the model
 *  config it was made under; 1..n carry ONE CONSTITUENT FAMILY EVENT
 *  each (a picked-up signal that fed the gate that day, with its breach
 *  evidence and its gate share). The scenario constants are
 *  denormalized on every row. Rows of the retired rule-cell logic
 *  (before 2026-12-14) carry model_config null — the page flags them
 *  as legacy. */
export interface ForecastNextDayRow {
  /** The real bar date the forecast is anchored on. */
  anchor_date: string;
  code: string;
  /** The code is on the reader's watch list (strategy.watch_list — the
   *  shared Portfolio / Forecast curation). */
  watched: boolean;
  /** Display name from the sec_type's stats identity table (latest row
   *  per code); null when no identity row is available. */
  code_name: string | null;
  /** "down" | "up" — the scenario's side of the σ move. */
  direction: string;
  /** The σ multiplier k ∈ {1, 2, 3}. */
  sigma_mult: number;
  trigger_no: number;
  base_close: number;
  /** Population std of the trailing 20 daily returns, PERCENT. */
  sigma_20d_pct: number;
  forecast_close: number;
  forecast_change_pct: number;
  /** "buy" | "sell" — on the decision row the STRATEGY's consolidated
   *  action under the scenario (null = no action); on a constituent row
   *  the event's own action. */
  action: string | null;
  /** Decision row: the strategy's consolidated |signal_confidence| (the
   *  BUY size / SELL fraction the engine would trade); constituent row:
   *  the event's NORMALIZED replay magnitude (the own-history rank
   *  mapped onto the band). */
  confidence: number | null;
  /** Decision row: "inactive" | "gate" | "amplify" | "nullify" — the
   *  kernel blend's decision state at the synthetic bar. */
  kernel_state: string | null;
  /** Decision row: the gate kernel's raw score (the families'
   *  gate-weighted average signal — the ONLY action source). */
  gate_score: number | null;
  /** Decision row: the history kernel's raw day-potential score. */
  hist_score: number | null;
  /** Decision row: the factor the continuous kernels applied to a
   *  fired decision (null when none is live / the gate did not fire). */
  kernel_scale: number | null;
  /** Decision row: the strategy's own __MIX__ evidence of the synthetic
   *  bar (the same text the trade_decision rows carry). */
  signal_reason: string | null;
  /** Decision row: the model config the decision was made under (null on
   *  constituent rows and on legacy rows of the retired logic). */
  model_config: ForecastModelConfig | null;
  /** The constituent event's family (null on the decision row). */
  signal_type: string | null;
  signal_sub_type: string | null;
  signal_value: number | null;
  signal_threshold: number | null;
  signal_excess_pct: number | null;
  /** The projected breach confidence (the live tier's breach formula), bp. */
  confidence_bp: number | null;
  /** Constituent row: the family's gate share at the synthetic bar. */
  gate_weight: number | null;
  /** Constituent row: gate share × the event's signed magnitude — what
   *  it added to the gate score. */
  contribution: number | null;
  trend_state: string | null;
  regime_state: string | null;
  /** Decision row: the engine's book ENTERING the synthetic day holds a
   *  position (after the anchor bar's own pending decision). */
  position_open: boolean | null;
  /** Decision row: the engine's execution reading — a BUY always fills;
   *  a SELL only into a position held min_holding_period bars. */
  would_execute: boolean | null;
  /** The strategy the decision applies to (the nightly portfolio). */
  strategy_name: string;
  /** The forecast run's write time (the writer stamps it on every
   *  registration — the page's "run at" display). */
  updated_at: string;
}

/** Response for GET /api/strategy/forecast. */
export interface ForecastNextDayResponse {
  sec_type: string;
  /** The code filter (null = all codes served, latest anchor each). */
  code: string | null;
  /** The explicit anchor filter when given (null = latest per code). */
  anchor_date: string | null;
  rows: ForecastNextDayRow[];
}

// ============================================================================
//  Signal Rules Audit (composite analysis) — the per-family census
//  (analysis_signals.signal_type_audit) and the pairwise family overlap
//  (analysis_signals.signal_overlap_audit), built by
//  `python -m analysis.signal_rules_audit` over the standalone trading
//  tier of analysis_signals.history_signals. Periods are calendar years
//  (counts additive; "all" = the API-side SUM re-aggregation).
// ============================================================================

/** One meta row — a YEAR period present in the audit at the scope. */
export interface SignalAuditPeriodRow {
  /** Calendar year (e.g. 2024). */
  period: number;
  period_start: string;
  period_end: string;
  /** The period's DISTINCT (code, date) days with any family signal —
   *  the chance denominator of the overlap audit's expected_pct. */
  signal_universe: number;
  n_families: number;
  n_events: number;
  computed_at: string;
}

/** Response for GET /api/analysis/signals-audit/meta?sec_type= */
export interface SignalAuditMetaResponse {
  sec_type: string;
  /** Descending by period (the UI's period selector). */
  rows: SignalAuditPeriodRow[];
}

/** One per-family census row (one YEAR period, or the all-history sum
 *  with period = 0). */
export interface SignalTypeAuditRow {
  /** Calendar year; 0 = the all-history sum. */
  period: number;
  period_start: string;
  period_end: string;
  /** signal_type label code (static.label_dim 'signal_type'). */
  signal_type: number;
  /** Decoded family name (label_dim), null when unmapped. */
  signal_type_label: string | null;
  /** DISTINCT (code, date) days the family fired. */
  n_events: number;
  n_buy: number;
  n_sell: number;
  n_codes: number;
  n_days: number;
  signal_universe: number;
  first_date: string;
  last_date: string;
  /** Mean confidence (bp) of the family's BUY events in the period —
   *  the price the tier put on the side; null with no buy event. */
  conf_buy_bp: number | null;
  /** Mean confidence (bp) of the family's SELL events in the period. */
  conf_sell_bp: number | null;
}

/** Response for GET /api/analysis/signals-audit/summary?sec_type=&period= */
export interface SignalTypeAuditResponse {
  sec_type: string;
  /** The calendar year, or "all" for the all-history sum. */
  period: number | "all";
  /** Backend arg for the shared ExpandedTable header filters. */
  enable_filters: boolean;
  rows: SignalTypeAuditRow[];
}

/** One ordered-pair overlap row — A = base family (matrix ROW),
 *  B = other family (matrix COLUMN); overlap_pct is asymmetric by
 *  design: of A's trigger days, the fraction B also fired on. */
export interface SignalOverlapAuditRow {
  /** Calendar year; 0 = the all-history sum. */
  period: number;
  period_start: string;
  period_end: string;
  /** Base family A (static.label_dim 'signal_type' code). */
  signal_type: number;
  signal_type_label: string | null;
  /** Co-occurring family B (matrix column). */
  other_signal_type: number;
  other_signal_type_label: string | null;
  n_base: number;
  n_other: number;
  n_universe: number;
  n_overlap: number;
  /** Overlap days with at least one matching side (buy↔buy / sell↔sell). */
  n_same_action: number;
  /** Overlap days with at least one opposite side (buy↔sell — conflicts). */
  n_opposite_action: number;
  /** n_overlap / n_base, 0..1. */
  overlap_pct: number;
  /** n_other / n_universe — chance co-occurrence. */
  expected_pct: number;
  /** n_overlap / (n_base + n_other - n_overlap), 0..1. */
  jaccard: number;
  /** overlap_pct / expected_pct — > 1 = enrichment beyond chance. */
  lift: number;
}

/** Response for GET /api/analysis/signals-audit/overlap?sec_type=&period= */
export interface SignalOverlapAuditResponse {
  sec_type: string;
  /** The calendar year, or "all" for the all-history sum. */
  period: number | "all";
  /** Backend arg for the shared ExpandedTable header filters. */
  enable_filters: boolean;
  rows: SignalOverlapAuditRow[];
}

/** One standalone SUB TYPE's buy/sell split for a period — its EVENT
 *  rows per side (the period) beside the current rule CELLS per side
 *  (whole-history current state: the gate-passing trading cells and
 *  the REJECT-tier verdict rows). */
export interface SignalSideSplitRow {
  signal_type: number;
  signal_type_label: string | null;
  signal_sub_type: number;
  signal_sub_type_label: string | null;
  /** Buy / sell event rows of the sub type in the period. */
  n_buy: number;
  n_sell: number;
  /** Current gate-passing (trading) rule cells per side. */
  cells_buy: number;
  cells_sell: number;
  /** Current VETO cells per side — is_valid FALSE with a real
   *  action: the REJECT-tier verdicts and the no-action invalidation
   *  rules ("do NOT take this action here"). */
  reject_buy: number;
  reject_sell: number;
}

/** Response for GET /api/analysis/signals-audit/sides?sec_type=&period= */
export interface SignalSideSplitResponse {
  sec_type: string;
  period: number | "all";
  rows: SignalSideSplitRow[];
}

/** One rung of the stylized LONG/FLAT stance (long from a buy fire at
 *  that close until the next sell fire, per code). */
export interface SignalSideStance {
  /** Share of code-days held long. */
  exposure: number;
  /** Annualized (252) mean / std of the daily stance return. */
  sharpe: number | null;
  /** Sum of daily stance returns over the scope, percent. */
  tot_ret_pct: number;
  round_trips: number;
  avg_hold_days: number | null;
}

/** The stance comparison riding a ladder's EVEN row. */
export interface SignalSideStancePayload {
  /** The side with fewer shipped fires (the one the even bar loosens). */
  thin_side: "buy" | "sell";
  /** The bracketing LOOSER step the "even" stance actually fires at. */
  even_step_loose: number;
  shipped: SignalSideStance;
  even: SignalSideStance;
  buy_hold: SignalSideStance;
}

/** One rung of the buy/sell SIDE-BALANCE ladder — one side of a signal
 *  SERIES at one bar step. The families nest, so the band columns
 *  describe the step's own band and the *_at_bar columns the whole
 *  side with its bar at that step. Edges are the SIGN-ALIGNED forward
 *  blend in bp (a negative sell edge = the price kept rising). */
export interface SignalSideBalanceRow {
  signal_type: number;
  signal_type_label: string | null;
  /** The series anchor — the registered sub type of the series'
   *  deepest shipped step (rsi14_1pct anchors the rsi14 series). */
  series_sub_type: number;
  series_sub_type_label: string | null;
  /** 0 buy | 1 sell. */
  action: number;
  action_label: string | null;
  /** The tail PERCENT (quantile families) or the band k in SIGMA. */
  bar_step: number;
  /** TRUE on the family's production grid. */
  is_shipped: boolean;
  /** TRUE on the EVEN row (the interpolated step matching the other
   *  side's shipped fires; carries `stance`). */
  is_even: boolean;
  bar_def: Record<string, unknown>;
  /** The series' rule params + `loosen`: "up" = a larger step is
   *  looser (tails), "down" = a smaller step is looser (sigma). */
  params: Record<string, unknown>;
  // ---- the step's own band ----
  n_cells: number;
  n_cells_pass: number;
  n_episodes: number;
  n_fires: number;
  /** GATED in-sample edge, bp (the gate selects on it). */
  edge_bp: number | null;
  hit_rate: number | null;
  t_stat: number | null;
  n_ungated: number;
  /** EVERY cell — the band's raw quality, bp. */
  edge_ungated_bp: number | null;
  hit_ungated: number | null;
  n_wf: number;
  /** WALK-FORWARD edge, bp — selected on the first half at the
   *  production gate, evaluated on the last years. */
  edge_wf_bp: number | null;
  hit_wf: number | null;
  // ---- cumulative, every step at least as deep ----
  n_fires_at_bar: number;
  edge_at_bar_bp: number | null;
  edge_ungated_at_bar_bp: number | null;
  edge_wf_at_bar_bp: number | null;
  /** Walk-forward edge beyond the same-period drift (buy: −drift,
   *  sell: +drift) — positive = the signal beat holding through it. */
  excess_wf_at_bar_bp: number | null;
  stance: SignalSideStancePayload | null;
  as_of: string;
  computed_at: string;
}

/** Response for GET /api/analysis/signals-audit/balance?sec_type= */
export interface SignalSideBalanceResponse {
  sec_type: string;
  rows: SignalSideBalanceRow[];
}

/** One family's COMPOUNDING axis census (current state — the 2026-12-16
 *  audit widening): its co-fire twins beside the plain bearer cells,
 *  the twins' latest measured snapshots and the pair-rule aggregates. */
export interface SignalCompoundingAuditRow {
  signal_type: number;
  signal_type_label: string | null;
  /** The family's plain trading cells (the twin bearers). */
  n_plain_cells: number;
  /** Mean dir_ave_pct of the bearers' latest snapshots. */
  plain_dir_ave_pct: number | null;
  /** The family's co-fire twins (is_compounding TRUE). */
  n_twin_cells: number;
  /** Twins whose OWN verdict passed. */
  n_twin_valid: number;
  twin_dir_ave_pct: number | null;
  twin_hit_rate: number | null;
  /** Pair rules carried by the family's twins. */
  n_pairs: number;
  n_pairs_valid: number;
  /** Mean (with − without) dir_ave_pct over the VALID pairs. */
  pair_lift_pct: number | null;
  /** Share of VALID pairs where "with" beats "without". */
  pair_beat_share: number | null;
  /** Pairs riding the options co-fire window (window_rows > 0). */
  n_option_pairs: number;
  /** The twins' compounding evidence as-of. */
  as_of: string | null;
  computed_at: string;
}

/** Response for GET /api/analysis/signals-audit/compounding?sec_type= */
export interface SignalCompoundingAuditResponse {
  sec_type: string;
  rows: SignalCompoundingAuditRow[];
}

/** One ORDERED pair's compounding census (current state) — the pair
 *  rules "<signal-1> + <signal-2>" a bearer family's twins carry for
 *  one partner family, with their with/without populations. */
export interface SignalCompoundingPairRow {
  signal_type: number;
  signal_type_label: string | null;
  partner_signal_type: number;
  partner_signal_type_label: string | null;
  n_pairs: number;
  n_pairs_valid: number;
  mean_with_dir_ave_pct: number | null;
  mean_without_dir_ave_pct: number | null;
  mean_lift_pct: number | null;
  beat_share: number | null;
  n_option_pairs: number;
  computed_at: string;
}

/** Response for GET /api/analysis/signals-audit/compounding-pairs?sec_type= */
export interface SignalCompoundingPairsResponse {
  sec_type: string;
  rows: SignalCompoundingPairRow[];
}

/** One continuous rule's per-year audit row — a (target × horizon) leg
 *  of one valuation / risk rule (type × sub type). The census block is
 *  repeated across the rule's target/horizon rows by construction; the
 *  separation block is per leg (complete windows on both sides only). */
export interface SignalContinuousAuditRow {
  period: number;
  period_start: string;
  period_end: string;
  rule_type: number;
  rule_type_label: string | null;
  rule_sub_type: number;
  rule_sub_type_label: string | null;
  /** 0 curve | 1 underlying. */
  target: number;
  target_label: string | null;
  /** 0 1y | 1 2y | 2 3y | 3 5y. */
  horizon: number;
  horizon_label: string | null;
  // ---- census (repeated across target/horizon rows) ----
  n_curves: number;
  n_runs: number;
  /** Runs with the primary side in force (cheap | high). */
  n_pos: number;
  /** Runs with the opposite side in force (expensive | low). */
  n_neg: number;
  /** Runs with neither side in force. */
  n_side_null: number;
  // ---- separation (per leg) ----
  /** Codes with complete windows on BOTH sides. */
  n_sep_codes: number;
  /** Share of separable codes where the primary side's mean fwd_high
   *  beats the opposite side's (cheap wins the high | high wins). */
  sep_pos_share: number | null;
  /** Share where the opposite side's mean fwd_low sits below the
   *  primary side's (expensive wins the low | low wins). */
  sep_neg_share: number | null;
  mean_high_pos: number | null;
  mean_high_neg: number | null;
  mean_low_pos: number | null;
  mean_low_neg: number | null;
  computed_at: string;
}

/** Response for GET /api/analysis/signals-audit/continuous?sec_type=&kind=&period=
 *  — `kind` is "valuation" | "risks"; the period is the run-date year
 *  (the panel is period-scoped: "all" resolves to the newest year). */
export interface SignalContinuousAuditResponse {
  sec_type: string;
  kind: "valuation" | "risks";
  /** The resolved calendar year (the newest when the request said all). */
  period: number;
  rows: SignalContinuousAuditRow[];
}

