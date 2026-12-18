---
name: history-lookback
description: The house HISTORY-LOOKBACK cap for any statistic counted over past data — percentile / quantile / rank-vs-own-history, historical sigma, rolling or pooled correlations, distributions and counts of percentage changes. Use BEFORE writing or reviewing ANY computation that compares a value with its own history (rolling or expanding), any "how unusual is today" gauge, any audit-of-stats window, or any yearly/anchored pool design — and whenever the question "how far back should this look?" comes up. Default cap 5 years trailing; a professional named standard wins where one exists; longer-than-5y needs an explicit named exception.
---

# History-lookback cap (5y default; professional windows win)

User-directed 2026-12-15 ("by default should look back 5 year as max";
re-affirmed after the daily-rolling vs yearly-pool study the same day).
Every statistic COUNTED OVER HISTORY — percentile / quantile /
rank-vs-own-history, historical sigma, expanding or pooled
correlation/beta/PCA fits, historical hit rates / exceedance counts,
distributions of percentage changes — looks back AT MOST 5 YEARS by
default.

## The cap and its units

- One home: `_common/lookback.py` (`MAX_LOOKBACK` — pydantic
  `LookbackCap`: `rows` = 1260 (5 x 252, the TRADING_DAYS_PER_YEAR
  convention), `days` = 1826 (5 x 365.25), `since(as_of)`,
  `clamp_rows()`, `clamp_days()`). TS mirror:
  `data_viz/api/lib/lookback.ts`.
- **Trailing, anchored at each row's own date** — never a
  today-anchored truncation of a stored series (stored rows must stay
  reproducible under incremental rebuilds; a today-anchored pool makes
  every stored row depend on the run date).
- Exactly 1260 rows IS compliant — sites already at or under the cap
  stay as they are. The cap never narrows what a table holds, only how
  far back a statistic reaches.
- Read-time pooling (a SQL view or UI stat that counts/averages over
  rows) bounds its pooled rows to the trailing 5y of the row set's own
  latest date.

## Professional named standards WIN where they exist

The 5y cap is the DEFAULT for our own constructions (adaptive
percentile bars, rarity ranks, audit windows). Where a professional
standard names a window for an indicator or statistic, USE THE
PROFESSIONAL WINDOW — it is always far shorter than the cap, and
inventing a longer pool for it is wrong:

**Per-INDUSTRY periods** (user-directed 2026-12-16: "diff industries
have diff periods … in json in security statics add for every industry
a professional guided period"): the studied industry → period map is
`database/sec_statics/stats_lookback_periods.json` (industry_id →
`{years, basis}`; `years: null` = no professional window, the 5y
default applies; consumer always clamps to `MAX_LOOKBACK`), read via
`database/sec_statics/stats_lookback_store.years_for()`. Examples:
BROAD = 5y (the 五年规划 horizon), 水务/POWER_GRID = 1y (the annual
production/utility-usage cycle), LIVESTOCK = 4y (猪周期). When wiring a
per-security stats-audit window, look the industry's period up here
first and fall back to the default.

| Statistic | Professional standard | House site |
|---|---|---|
| RSI period | 14 (Wilder 1978) | `RSI_WINDOWS` (3..60 superset, 14 the classic entry) |
| Range high/low anchor | 52-week high/low (George & Hwang 2004, J. Finance) | yield "the year" `HP_DEBT_LEVEL_WINDOW = 252` |
| Momentum | prior 12m skipping the recent month (Jegadeesh & Titman 12-1; Fama-French 12-2) | `FIXED_WINDOWS = (5, 20)` + vol-adaptive axes (own construction) |
| Beta (CAPM) | 5y of MONTHLY obs = 60 (CFA curriculum; Bloomberg default 2y weekly) | market_beta rolling 60/120/252 |
| Sharpe (published) | 36 months (Morningstar) | `strategy/_trading` Sharpe tiers 252/504 — track-record metric, exempt from the cap (see below) |
| Realized vol | 20-day convention; VIX = 30-day | hv/ewma 20, z/pct_rank 252 |

The scan's conclusion (2026-12-15): every named professional window is
≤ 5y and mostly ≤ 1y — the guidance never forces anything LONGER than
the cap. For "how much history backs a percentile/rank-of-today"
there is no universal standard (charting platforms commonly default
5y/10y display ranges) — that space is governed by the 5y default.

## Named exceptions (allowed beyond the cap)

These are not lookback statistics; a 5y window would only shift a
level or truncate a record. Keep them whole, with the reason stated at
the site:

- Since-inception track records: Sharpe / return_rate / max drawdown
  from the first trade, the oracle account replay
  (`strategy/_trading`, `_risks`, `_oracle/train`).
- Cumulative bookkeeping that reproduces an identity: A/D money-flow
  line, repo cumulative injection, corp-action split factors.
- Drawdown from peak (the peak is since-inception by definition; the
  WINDOWED variants — drawdown from the trailing-window high — are
  the capped forms where wanted).
- In-sample/out-of-sample positional splits in trainers, and
  measurement pools that pool a study's whole population to fit
  thresholds (the ohlcv-boost ladder fits).

Anything else longer than 5y is a bug: cite this skill, cite
`_common/lookback.py`, and cap it (the 2026-12-15 sweep did exactly
that — see the commit for the full site list, incl. the former
2520-row "trailing 10y" bar convention and the expanding corr / PCA
fits).

## Design notes (measured, 2026-12-15)

- **Daily rolling is cheap — do not reach for anchored pools to save
  compute.** Measured on the 852k-row index frame: a rolling quantile
  pass costs ~0.3 s (window 1260 or 2520 — length is irrelevant on
  the numba kernel), rolling rank ~0.3 s, rolling std ~0.17 s. A
  family's bars are seconds of a multi-minute run; the runtimes are
  dominated by whole-history FORCE replay and DB COPY throughput, not
  the statistics. A yearly-anchored pool (compute once per year over
  the trailing 5 completed years, hold for the year) measured NO
  faster (0.54-0.61 s per axis) and shifts event counts −20..+34% per
  year plus a first-year warm-up gap — rejected.
- Where a pool IS recomputed per request (live tier per check,
  forecast per code), a stored anchored table would help — but those
  are already seconds; only revisit if they stop being so.
- The ONE added-cost site: `_common/df_utils/trailing_rank.py`
  (trailing dense ordinal rank, O(n²) per code, ~3 min on the 7.3M-row
  stock universe per wholesale rebuild). Accepted — wholesale rank
  rebuilds are the table's convention; optimize via a sorted-window
  kernel only if it stops being acceptable.

## Implementation rules

- New history-counted statistic → window from
  `MAX_LOOKBACK.rows` / `MAX_LOOKBACK.days` / `since()` — never a
  literal 1260 / 1826 / 2520.
- Rolling helpers: `grouped_rolling_quantile` / `grouped_rolling_rank_pct`
  / `grouped_rolling_agg` (`_common/df_utils/rolling.py`) — window is
  an explicit argument. Expanding is BANNED for history statistics
  (the 2026-12-15 sweep converted every expanding corr / beta / PCA /
  rank to trailing windows or a named exception).
- Bar definitions that cross tiers (rule_params `bar_def.window_days`
  read by the live tier and the forecast) ride the config constant;
  the forecast fetch caps derive from it.
- A semantic window change to stored data needs a FORCE rebuild of the
  owning pipeline through the area server's jobs API
  (`service-run-trigger`), a FORECAST_LOGIC_VERSION bump when the
  forecast's decisions move, and prose/DDL/KG mirrors updated (the
  rule seeds quote the windows).
- Records the bar's identity honestly: a renamed column beats a
  repurposed name (the `exp_corr_*` → `corr_*_1260` precedent); a
  frozen-pool design would need a new `bar_def.kind` dispatched in the
  live tier and forecast.
