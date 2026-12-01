---
name: analysis-signal-ui
description: >
  The Analysis app's SIGNALS UI conventions (data_viz) — the
  /analysis/signals/* page bucket with Short-Term Tech (Recent
  Movements) as THE template: the shared nav-kit page shell, the
  per-scope content branch (equity scopes → SignalTrendPanel, the debt
  scope → the curve signal-rule panel), the signal-code-trend chart
  stack and the shared buy/sell marker layer. Use when building,
  changing, or debugging ANY signal page, signal panel, scope branch,
  or signal chart in the Analysis app — adding a new scope (etf /
  stock / debt) to a signal page, adding a new signal page, wiring a
  new signal family's surface, or touching SignalTrendPanel /
  DebtCurveSignalPanel / SignalCodeTrendChart / the nav wiring of
  these pages — even when the user just says "signal page",
  "short-term tech", "signals tab", or names a scope.
---

# Analysis Signals UI — Short-Term Tech is the template, reuse it, correct per scope

Verified against `data_viz/src/analysis/pages/` and
`data_viz/src/shared/components/signal-code-trend/` (2026-11-30).

## When this applies

ANY change in the Analysis app's Signals bucket (`/analysis/signals/*`):
a new page, a new SCOPE branch on an existing page (etf / index / stock /
debt), a new signal family's chart or panel, or any fix inside
`SignalTrendPanel` / `DebtCurveSignalPanel` / the `signal-code-trend`
kit. Chart work inside these pages ALSO routes through `ui-charts`
(the base-chart kit rules); verification is the dev conventions'
UI path (send the request from the page, check the Express stdout).

## 1. The page bucket (one template, five reusers)

| Route | Page dir | Shape |
|---|---|---|
| `/analysis/signals/recent-movements` | `RecentMovements/` | **THE TEMPLATE** — nav kit + per-scope content branch |
| `/analysis/signals/signal-amplification` | `SignalAmplification/` | same kit, `AmplificationPanel` instead of `SignalTrendPanel` |
| `/analysis/signals/hedge-pairs` | `HedgePairs/` | the portfolio-family variant (Industry \| Debt scopes, pair/multi selections) |
| `/analysis/signals/options` | `OptionsSignals/` | the options-walls variant |
| `/analysis/signals/oracle` | `Oracle/` | the `SecCodesPageShell` variant (index-only run scope) |
| `/analysis/signals/debt` | `DebtSignals/` | EMPTY placeholder — the debt signal families' future home (2026-11-29); reuse the template when families land |

## 2. The template's anatomy (copy this shape verbatim)

`RecentMovements/index.tsx` — the page is FOUR pieces plus the content
branch:

1. **`THEMES_SOURCES`** — the nav trees' endpoints per sec_type. The
   equity registries: `/api/{etf-margin,index,stock}/themes` +
   `/strategy-themes` (fetch from `@/lib/api-client`); the debt scope:
   `DEBT_NAV_SOURCE` (`@/shared/components/sec-nav`, the ChinaBond
   yield-curve tree — its source ignores the exchange arg). Industry /
   "all" / "text" stay OUT (`Partial<Record<SecNavSecType, …>>` — the
   type enforces the exclusion).
2. **`CACHE_PREFIXES`** — the refresh invalidation per sec_type, ONE
   entry per themes endpoint family (the debt scope invalidates the
   whole analysis prefix: `DEBT_ANALYTICS_API_PREFIX` from
   `../Debt/constants` — never re-declare the string).
3. **`useSecNav`** — `{ themesSources, dataLabel, onInvalidateCache }`;
   the closure reads `nav.secType` safely (it only fires on a later
   Refresh click) and bumps every prefix of the ACTIVE sec_type.
4. **`SecNavShell`** — `secTypes={["etf", "index", "stock", "debt"]}`,
   the subtitle states what each scope shows, `errorPrefix` +
   `refreshTooltip` filled. The sec-type toggle lives INSIDE the nav's
   Scope row (2026-11-30 consolidation) — nothing in the page header.

The **content branch** keys on `nav.searchCode` AND `nav.secType`:

```
nav.searchCode ? (
  nav.secType === "debt"
    ? <DebtCurveSignalPanel curve={nav.searchCode} />        // the curve rule
    : <SignalTrendPanel secType={nav.secType as CodeTrendSecType}
        code={nav.searchCode} name={nav.findItemName(…)} />
) : <empty-state prompt>
```

## 3. The equity content panel — `SignalTrendPanel` (the index scope IS
   the reference)

Top to bottom, ONE panel-level pick (`signalType` — the indicator
family) driving every surface:

1. `SignalPopulationToggles` — the SIGNAL pick + the filtered event
   count; options = the rules response UNION the history's families
   (a family is pickable wherever either surface has it), `mov_rsi`
   first, the rest alphabetical.
2. The RULES panel — `fetchSignalRules(secType, bareCode)` →
   `SignalRulesPanel` + `SignalRulesAskButton` (AI-Ask over the cells).
   A failed rules fetch degrades to the history-only surfaces (a
   warning, never a page error).
3. The CHART — `SignalCodeTrendChart` (the shared
   `signal-code-trend/` kit over `CodeTrendChart`), fed the PARENT's
   history response (`history={history}` — never let the chart fetch
   its own: `fetchJson`'s cache keeps chart-side and table-side on one
   request, and the same response feeds the history panel). The
   crowdedness and volatility families swap the chart for their
   TRIGGER-SOURCE charts (`SignalCrowdednessChart` /
   `SignalVolatilityChart`) — index-only today (their sources are
   index-grain).
4. `SignalHistoryPanel` — the events replayed from the rules; the
   chart's `onDateClick` expands that date's rows (dates without
   records are ignored).

Hidden families: the ma_cross EMA sub types (`ma{W}_e*`) are dropped
from every surface (2026-10-11 — threshold/history-only twins).

## 4. The debt content panel — `DebtCurveSignalPanel` (the worked
   "correct in another scope" example, 2026-11-30)

The debt scope's pick is a CURVE (the nav's yield-curve tree: L1 risk
class → L2 curve family → the rating curve) — curves have NO OHLC, so
the equity panel never mounts there. Instead the SHORT-TERM SIGNAL
RULE runs on the picked curve (2026-12-01 the rule's substrate rides
the roof/floor lines rows — the former stand-alone
`analysis.debt_short_term_movements` table and the Series history card
were removed, user-directed "remove Series history, delete py since
Roof/Floor Trendlines have covered"; the panel reads the ONE
`fetchDebtRoofFloor` per picked (curve, tenor), its tenor chips off
`GET /api/analysis/debt/roof-floor/registry`):
**BUY the bond while the yield sits OUT of its trailing-year LOW third
(`range_pos_252 ≥ 1/3`, `RULE_ZONE_THRESHOLD` — the upper two-thirds;
LOOSENED 2026-11-30 from 2/3, user-directed "the debt short term has
too few signal": the shipped 2/3 fired 0.9 buy events / yr per series,
under even the hedge_pairs 1/yr floor, while the zone leg carried the
rule's whole edge — at 1/3 it fires 2.0 / yr at fwd60 +1.55% hit 0.97,
positive every year) OR sits inside a (252, 1)
band-break HIGH streak (`in_high_streak` — derived at READ time from
the wholesale-rebuilt episodes in the series view, never stored, so it
cannot drift); SELL = the no-buy stance, never a short.** The Wilder
RSI(30)-of-the-yield top-2% state (`recent_high` — the Short-Term
Movements card's determination) rides as the ENTRY SHARPENER gauge —
NEVER the primary state (the 2026-12-01 perf study's negative: pooled
fwd60 +1.18/+1.22, negative worst year at 20d). **THE ANCHOR IS
PAIRS-ONLY (2026-12-01, user-directed "anchor only works for pairs,
not for short term tech single curves"): the
`hedge_pairs/_commons/anchor.py::anchor_window_mask` coordination —
the yield curve anchors its signal date D, the NEXT curve's trigger
is kept only inside [D, D + 5 rows] — lives in the hedge_pairs DEBT
mode alone. A single curve has no second leg to carry the trigger,
so the short-term tech curve rule considers NO anchor legs (the deep
study confirmed it empirically: on mature single-series rows the
anchor state fires 28 rows total across every curve family — below
every frequency floor).**
The studies backing it:
`temp_scripts/debt_curve_rules_study_2026-11-30.py` (the shipped rule)
+ `temp_scripts/debt_curve_rules_loosen_study_2026-11-30.py` (the
2026-11-30 loosening; the .out.txt holds the measured grid)
+ `temp_scripts/debt_rule_rooffloor_study_2026-12-01.py` (the
substrate recheck — the est-roof/floor legs landed as SELL/sharpen
markers, the triggers unchanged) + `temp_scripts/
debt_curve_rule_perf_study_2026-12-01.py` (the performance
continuation; pre-registered ship bar; every candidate FAILED the bar
or inspection — the momentum guards give back the 2024/25 worst
years, the OMO regime loses fwd60 with no 2026 coverage, the est-floor
veto is a no-op inside the state, and the roof-anchor break leg is
warmup noise (fires ~never past a series' first 90 rows — the numeric
bar pass was the 2020 cohort's easing collapse); THE SHIPPED RULE
STANDS UNCHANGED) + `temp_scripts/
debt_curve_rule_deep_study_2026-12-01.py` (the idle continuation,
mature rows: the anchor lead CLOSED, the OMO regime dead in 2026
under ANY operative-rate reconstruction, and ONE PROPOSAL awaiting
review — the mid-band momentum guard, fwd60 +1.492 / worst60 +0.944
vs the shipped +1.365 / +0.932). The tenor
is the NAV's Tenor next-level row (2026-12-01, user-directed "move
Tenor to classification nav debt scope as the next level filter" — the
page owns the pick via SecNavShell's `navRows` ChipRow and passes it to
the panel; the tenor options come off the roof-floor registry, which
builds EVERY published tenor per curve); the buy/sell markers draw
through the SHARED
`signalEventScatterSeries` layer (`shared/charts/signalMarker.ts`) —
never hand-roll a marker class.

The branch MIRRORS the equity template's surfaces (user-directed
"the signal rules UI … should be a table of list buy and sell,
similarly implement history for date action", 2026-11-30):

- **Signal rules table** — the rule's BUY / SELL / SHARPEN rows
  (trigger + params + the study's measured evidence + the LIVE
  on/off state off the latest row) — the equity `SignalRulesPanel`'s
  shape, adapted to the rule's legs.
- **Signal history table** — ONE row per event DATE with its ACTION
  (`SignalActionChip`), newest first, the state legs + RSI-vs-bar as
  context; a row click grows that date's chart marker
  (`buildCurveSignalOption`'s `selectedDate` → the marker layer's
  grow+glow), a chart marker click highlights the row — the equity
  panel's marker↔row contract.

## 5. The per-scope corrections checklist (reuse, then fix THESE)

When the template grows a scope or a page reuses it for another
sec_type, change exactly:

- [ ] `THEMES_SOURCES[scope]` — the scope's tree endpoints (debt:
      `DEBT_NAV_SOURCE`; a new baseline registry: mirror the
      `{sec}/themes` + `{sec}/strategy-themes` pair).
- [ ] `CACHE_PREFIXES[scope]` — the invalidation prefixes for Refresh.
- [ ] `secTypes` on the shell (+ `defaultSecType` through `useSecNav`
      when the page opens on the new scope).
- [ ] The content branch — the scope's panel component. Equity scopes
      share `SignalTrendPanel` (the `CodeTrendSecType` cast stays
      scoped to them); a non-OHLC scope gets its own panel and NEVER
      receives `sec_type=debt`/`industry` on the equity baseline
      endpoints.
- [ ] `dataLabel` — the code-search not-found message's noun.
- [ ] Family-swap charts (crowdedness / volatility): index-only — a
      new scope needs its own source before the swap applies there.

Do NOT change per scope: the nav kit, the marker layer, the history
table, the ask buttons, the spinner/empty/error placements (the
ui-charts kit owns them), or the run scope (the page lists what its
data carries — never a code list, per the conventions skill's
"Run scope").

## 6. The shared kit — reuse, never re-hand-roll

- `shared/components/signal-code-trend/` — `SignalCodeTrendChart`
  (trend + markers + the date-click contract), `SignalHistoryPanel`,
  `SignalPopulationControls`, `SignalCrowdednessChart`,
  `SignalVolatilityChart`.
- `shared/charts/signalMarker.ts` — THE buy/sell triangle spec +
  `signalEventScatterSeries` (the one action-marker scatter layer;
  the REJECT cross-triangles and the no-action diamond live there).
- `shared/components/signal-action/` — the action chips.
- `shared/components/portfolio-signal/` — the portfolio rule/history
  panels (Hedge Pairs' surfaces).
- `ui/OhlcChart/` — the code-trend engine (`CodeTrendChart`, the
  class with the protected-hook API; extend through hooks, never
  convert).

## 7. Carry-over conventions (from the other skills, restated where
   they bite here)

- Identity-stable memo inputs (module-level `NO_ROWS: X[] = []`
  defaults — a fresh `[]` per render dirties the memo and forces a
  full notMerge chart rebuild).
- A control that loads data shows its spinner — also during a refetch
  where stale rows stay on screen (`useChartData.loading` beside the
  control / in the panel header).
- AI-Ask specs read doc rows via `useDocs` (`ui.debt.*` precedent);
  series `name`s in the spec must equal the ECharts series names.
- Verification: exercise the page in the browser (Vite 5173 → Express
  3001) and check the Express stdout — never a direct endpoint probe
  as the test.
