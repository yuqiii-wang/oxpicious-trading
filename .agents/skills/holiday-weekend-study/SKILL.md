---
name: holiday-weekend-study
description: The HOLIDAY / WEEKEND STUDY (analysis.holiday_study, weekly tier analysis_weekly, Commons page /analysis/commons/holiday) — how the A-share market trades around its closures. Use for ANY work on the three tables (analysis.holiday_events / holiday_days / holiday_study_days), the closure taxonomy (weekend / short holiday / long holiday incl. the leave-bridging rule), the pipeline's calendar + run scope, the weekly tier's cadence, the /api/analysis/holiday/* endpoints, or the Holiday page — and for any "what happens before / after a holiday or weekend" question.
---

# holiday-weekend-study — closures, positions, cross-sections

User-directed 2026-12-13: "facing coming holiday and weekend, some people
are scared of holiday risks and individual investors will cash out by
selling some positions to spend … separate to categorize weekend, short
holiday, and long holiday, where for long holiday, if two short holidays
have interval less than 5d, should consider it as a long holiday for people
can take leaves to make it a long holiday".

## The taxonomy (`holiday_kind` label domain, three mirrors)

| class | rule | constant (`analysis/holiday_study/config.py`) |
|---|---|---|
| `weekend` | Sat–Sun, no trading session closed — NOT an event on the session axis; it rides the WEEKDAY | — |
| `short_holiday` | 1–4 closed sessions | — |
| `long_holiday` | ≥5 closed sessions (春节 / 国庆), OR two holiday closures with FEWER THAN 5 SESSIONS strictly between them, joined into ONE bridged event | `LONG_MIN_CLOSED_SESSIONS = 5`, `BRIDGE_MAX_GAP_SESSIONS = 5` |

- The bridge counts closed SESSIONS between the closures, never calendar
  days. Live case: 2026 中秋 (09-25) → 国庆 (10-01), 3 sessions between →
  ONE event 2026-09-25..10-07, `blocks = 2`, `span_days = 13`, the
  in-between sessions carry `in_long_span = TRUE` and are left out of every
  profile window.
- 劳动节 (3 closed sessions) stays SHORT on the evidence (its run-up does
  not thin); to make it long, lower `LONG_MIN_CLOSED_SESSIONS` to 3.
- A different, unrelated definition lives in `analysis.mov_ave_rsi_holiday`
  (the ma-spread pipeline's per-asset gap context: "long" = ≥3 consecutive
  non-trading days incl. ≥1 holiday). Do not merge the two.

## Three tables (DDL banners under `database/sql/analysis/`)

- `holiday_events` — every closure incl. weekends: class, festival
  (`holiday_name`), calendar days, closed sessions, eve (`prev_session`) and
  first session back (`next_session`).
- `holiday_days` — one row per calendar session. `to_*` / `from_*` point at
  the NEXT / PREVIOUS **public holiday** — weekends are NOT closures on that
  axis, so `to_offset` counts sessions straight through a weekend to the
  holiday's eve (1 = the eve); the weekend position is the `weekday`
  (4 = Fri = T-1, 0 = Mon = T+1).
- `holiday_study_days` — per (sec_type, run `scope`, session): n_codes,
  up/down ratio, median / mean / trimmed-mean return, turnover and
  `amt_vs_ma20` (gap to the PRIOR-20-session mean, needs 10 observations).

## Pipeline (`python -m analysis.holiday_study`)

- Calendar = the published table `database/sql/static/holiday_calendar/
  cn.json` via `_common._holidays_and_weekdays`, re-derived whole each run
  and AUDITED against the sessions the stock bars recorded (a closure the
  calendar lacks → a caution row; sessions past the calendar's end are
  skipped with a caution — extend the JSON each January).
- RUN SCOPE is a passed argument (`CodeScope`): `--sec-type index` = all
  indices, `--sec-type stock` REQUIRES `--codes` (`important` per the
  only-important-stocks rule); etf is one tier-arg away, not built weekly.
- Incremental by missing sessions + a rewrite of the newest
  (`REFRESH_SESSIONS = 10`); `--force` purges the run's slices.
- Triggered through the owning area server (Orchestration page), never by
  hand — `service-run-trigger`. Weekly cadence: the `analysis_weekly` tier
  (`scripts/orchestration/analysis_weekly.json`, service_config
  `analysis/holiday_study.json`, `freq: weekly`, due 7 days after the last
  normal exit) runs in the nightly chain's NON-DAILY pass behind
  `analysis_daily` (see `scripts/orchestration/README.md`).

## What the data says (2020-01 → 2026-12; full cross-sections exist only
from 2020)

Evidence study `temp_scripts/holiday_evidence_study_2026-12-13.py` (its
`.out.txt`) + the populated profiles. ALWAYS quote medians / win rates / n —
single events are outlier-driven (the 2020 春节 COVID crash, the 2024-09-30
rally): the long holiday's first session back has median +0.43% but MEAN
+0.02% on the index cross-section.

- TURNOVER THINS INTO A LONG HOLIDAY, well before the eve: T-6..T-8 trade
  −9…−15% vs the prior-20-session mean (whole stock market −10…−12%, 14/14
  events), and flood back +5…+11% on T+1..T+4. Before a short holiday the
  thinning is milder (−3…−10%).
- STOCKS WEAKEN INTO THE WEEKEND: Friday (T-1) median −0.12% for the index
  cross-section, −0.22% for the important stocks, up only ~42% of the time
  (n=167); Monday (T+1) +0.16% / +0.21%, up ~60% / ~57%.
- THE FIVE SESSIONS BEFORE A SHORT HOLIDAY ARE WEAK FOR STOCKS: their
  summed cross-sectional median is −1.1% (median −1.0%), up in only 33% of
  the 30 events (t = −2.1).
- NO SCARED-SELLING ON THE EVE ITSELF: the eve's median is flat (long
  −0.07% index / +0.23% stocks, short −0.00% / −0.48%) — the de-risking
  shows in VOLUME, days ahead, not in a last-day price drop.
- THE FIRST SESSION BACK ONLY LEANS UP, never a reliable edge: it rose in
  57–71% of long holidays and 43–70% of short ones across the index /
  stock legs, but |t| ≤ 1.1 everywhere and the index MEAN is ≈0 (the 2020
  春节 COVID crash, the 2024-09-30 rally) — quote medians / win rates / n.

## UI + API

Analysis app, Commons card "Holiday" → `/analysis/commons/holiday`
(`data_viz/src/analysis/pages/Holiday/`): position strip (StepStrip),
closure-profile chart, events table (row click frames the timeline),
timeline. Data: `GET /api/analysis/holiday/{scopes,overview,profile,events,
sessions}` (sql views under
`database/sql_views/data_viz/api/services/analysis/holiday/study/`).

## Caveats to keep stating

- The important-stocks slice carries only ~113 codes per session before
  2026 (355 since) — every profile bucket shows its `codes_median`.
- `stats.stock_basic_stats` has a hole on 2021-04-06 (1,392 bar rows, none
  with `pct_change`): the stock slice skips that session; the page snaps
  closure-band edges to the nearest session a slice holds.
- Holiday windows exist only once the data has REACHED them (an event
  ahead by more than 5 sessions has `n_pre = NULL` — not a defect).
