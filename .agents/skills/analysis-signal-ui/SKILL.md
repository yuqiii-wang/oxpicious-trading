---
name: analysis-signal-ui
description: >
  The Analysis app's SIGNALS UI conventions (data_viz) — the
  /analysis/signals/* page bucket. EVERY signals page MODELS SHORT-TERM
  MOVS (Recent Movements), THE template: the shared nav-kit page shell,
  and a content panel that always stacks the same way — the pick strip,
  the RULES ABOVE the chart, the CHART, the HISTORY below it. Use when
  building, changing, or debugging ANY signal page, signal panel, scope
  branch, or signal chart in the Analysis app — adding a new scope (etf
  / stock / debt) to a signal page, adding a new signal page, wiring a
  new signal family's surface, touching SignalTrendPanel /
  DebtCurveSignalPanel / SignalCodeTrendChart / the nav wiring of these
  pages, or anything on the Valuation page (valuation rules, the
  per-rule valuation curves, its performance history, its ad-hoc run
  button) — even when the user just says "signal page", "short-term
  movs", "signals tab", "valuation page", or names a scope.
---

# Analysis Signals UI — every page models Short-Term Movs

Verified against `data_viz/src/analysis/pages/` and
`data_viz/src/shared/components/signal-code-trend/` (2026-12-06).

## When this applies

ANY change in the Analysis app's Signals bucket (`/analysis/signals/*`):
a new page, a new SCOPE branch on an existing page (etf / index / stock /
debt), a new signal family's chart or panel, or any fix inside
`SignalTrendPanel` / `DebtCurveSignalPanel` / the `Valuation/` panels /
the `signal-code-trend` kit. Chart work inside these pages ALSO routes
through `ui-charts` (the base-chart kit rules); verification is the dev
conventions' UI path (send the request from the page, check the Express
stdout).

## 0. THE RULE — every signals page models Short-Term Movs

User-directed 2026-12-06 ("all should model the short term tech", after
the Valuation page had shipped as a card of JSON documents with a
parameter form and was rebuilt the same day). A signals page's content
panel always stacks the SAME four surfaces, in this order:

```
┌ 1. the PICK strip ─── SignalPopulationToggles: the pick + a count ─┐
│ 2. the RULES ──────── ABOVE the chart — one row per rule           │
│ 3. the CHART ──────── what the rules read (markers / curves)       │
│ 4. the HISTORY ────── BELOW the chart — what the rules produced    │
└────────────────────────────────────────────────────────────────────┘
```

- **One panel-level pick drives every surface** (the signal family on
  the signal pages; the valuation TYPE on Valuation). Its options are
  the rules response UNION the chart data's families — a pick exists
  wherever either surface has it.
- **Rules ABOVE, history BELOW.** The reader meets the rule before the
  picture it explains, and reads the outcome after it. Never invert the
  order, never demote the rules to a side card, a JSON dump or a
  parameter form.
- **The rules surface is the shared `ExpandedTable` grammar**: one row
  per rule, the CONSTANT rule in the columns, the knowledge and the
  measured performance in the row's EXPANSION (`ruleDetails`, or the
  page's twin of it).
- **The chart is fed by the PARENT's response** — never let the chart
  fetch its own — and the history panel reads the same pick.
- A page differs from the template ONLY in what its pick selects and
  what its chart draws:

| Page | The pick | Rules (above) | Chart | Below the chart |
|---|---|---|---|---|
| Short-Term Movs | signal family | `SignalRulesPanel` — rule cells | `SignalCodeTrendChart` (OHLC + buy/sell markers) | `SignalHistoryPanel` — events |
| Hedge Pairs | portfolio sub type | portfolio rule rows | pair curves + events | portfolio history |
| Options (the Short-Term Movs OPTIONS scope, 2026-12-15) | options family — options_vix / options_wall, the scope's ONLY two picks (always listed; the Compounding toggle since 2026-12-16 — the options co-fire window below; no money-flow fetch) | `SignalRulesPanel` — the options rule cells | the Analysis Options page's OWN chart for the signal type with the buy/sell/no-action markers ON THE UNDERLYING's CLOSE CURVE: `SignalOptionsVixChart` (the Vol Index chart — vol 30d / 90d + close) / `SignalOptionsWallChart` (the call / put walls vs spot plot) | `SignalHistoryPanel` — options events |
| Oracle | — | oracle rule | pivot actions | oracle history |
| Valuation | valuation TYPE | `ValuationRulesPanel` — valuation sub types | `ValuationCurvesChart` — one curve per rule | `ValuationPerformancePanel` — performance history (§ 5) |
| Trends & Regimes (renamed from "Metadata" 2026-12-16) | trend-regime TYPE | `TrendRegimesRulesPanel` — trend-regime sub types | `TrendRegimesChart` — one day-state lane per rule | `TrendRegimesHistoryPanel` — same-state runs (§ 5b) |

## 1. The page bucket (one template, its reusers)

| Route | Page dir | Shape |
|---|---|---|
| `/analysis/signals/recent-movements` | `RecentMovements/` | **THE TEMPLATE** — nav kit + per-scope content branch |
| `/analysis/signals/hedge-pairs` | `HedgePairs/` | the portfolio-family variant (Industry \| Debt scopes, pair/multi selections) |
| `/analysis/signals/options` | — | the options-walls page was REMOVED 2026-12-09 (user-directed). The options families re-instated 2026-12-15 (the options → underlying study) are the **OPTIONS SCOPE of the template page**: `RecentMovements/index.tsx` lists `"options"` in `secTypes` (the shared `createOptionsThemesSource` — the venue's underlyings as one chip row; CFFEX = index options, SSE / SZSE = ETF options), maps the venue to the underlying's kind (CFFEX → index, else etf) and renders `<SignalTrendPanel familyScope="options">` — the two families alone, each with its Options-page chart (`SignalOptionsVixChart` / `SignalOptionsWallChart`, built on `buildVolIndexOption` / `buildWallGexMainOption` extended with the optional signal-events prop — markers on the close curve) |
| `/analysis/signals/oracle` | `Oracle/` | the `SecCodesPageShell` variant (index-only run scope) |
| `/analysis/signals/valuation` | `Valuation/` | rules → per-rule valuation curves → performance history, modelled on the template (§ 5). 2026-12-14: `Valuation/` is `index.tsx` + `valuationFamily.tsx` (cheap/expensive side words off `cheap_end`, the absOnly right-axis chart config, the aiAsk spec, canonical fetchers mapping the `valuation_*` keys) + a three-line `ValuationPanel.tsx` — the SAME `shared/components/forecast-rule/` kit the Risks page renders through (see the Risks row) |
|  `/analysis/signals/custom` | `Signals/Custom/` | the CUSTOM rules tier (2026-12-10; equity scopes only — the rule reads open/close, no debt nav). **RENDERED THROUGH THE SHARED `SignalRulesPanel`** (2026-12-14, user-directed "for custom signals to get refactored to reference short term movs rules"): the panel is GENERIC over a minimal rule-cell row with OPTIONAL family-override props whose defaults are the Short-Term Movs rendering (byte-stable for RecentMovements / Hedge Pairs) — `ruleKey` / `asOfOf` / `columnsOverride` (per-column `info` + `render` merges into the shared column set) / `expandedContent` / caption tokens (`captionTitle` / `captionCountNoun` / `captionValidNote` / `captionTail`) / `emptyState` / `highlightSelected`; the page passes its pieces from `customRuleCells.tsx` (`useCustomColumnOverrides` — the three-branch Valid/Evidence/Bar — and `customExpandedContent` — the KeyValueTable expansion), `customRuleKey`, and the caption's Custom words; the 566-line parallel column set is gone. **TEXT DIET** (same day, user-directed "texts are too much, make them concise be param centric"): the custom words (`customBarWord` / `customStretchWord` / the valid / acting / confidence words) and the column tooltips are param-centric tokens (`gap < 0.6σ (larger of oc/cc · σ 510r·min 60·shift 1) · both quiet · fires under`) — every param kept, prose dropped; the expansion's machinery row is one token line.

**RULE-DOCUMENT DESCRIPTIONS ARE ONE SENTENCE** (standing, 2026-12-14,
the same direction; tightened the same day, user-directed "description
is just too long … summarize it as one sentence as concise"): a rule
document's `meaning` — and the custom tier's `condition` — is ONE
concise sentence, target ≲ 140 chars: WHAT the curve measures (with
the CN term) `:` the reading — the HIGH/LOW or cheap/expensive mapping
(`HIGH = crowded leverage fragile under forced unwinds, LOW =
cleared-out positioning`). CONSTRUCTION DETAIL NEVER SHIPS — no source
import notes ("imported verbatim, weekly cadence"), no curve
recursion/qualifier words ("official", "rongzi only", "as its EMA6" —
the curve label and the token rows carry them), no machinery tails
("; one signal per stretch", "; the trigger adjustments ride the …
param row"), no user-direction citations or dates: they live in the
code, the DDL banners and the study records, and the expansion's param
token rows carry the full definition. Same for new rules: write the
one sentence first, let the param rows say the rest. The descriptions
ride the stored rule documents — a wording change needs one
rules-rewriting run per family (any incremental run; the rules step
rewrites the general rows every run) to reach the DB. (The 2026-12-14
diet shortened the shipped texts: both margin meanings, the slope
meanings, the three trend-regime meanings (then the "metadata" tier),
valuation's pe_ratio, and the
three custom condition tails — the rules-rewriting runs went through
the service API.) CELL MIGRATION 2026-12-11 (user-directed "migrate to Sub signal Action Valid trend regime Bar Evidence Entry aligned to short term movs", then the same day **"in simple, no trend, just all"**): `CustomRulesPanel` renders the STM column set — one row per (sub signal · action) of `analysis_signals.custom_rules` with BOTH context axes stamped the CONSTANT pooled 'all' (trend + regime = 4; the sparse-population convention — the retired options families' shape; the fires' own trend rides `analysis.trend_days`-backfilled `custom_signals.trend` as the history panel's context chip only). PK widened with `trend` + `regime_state` + `is_valid`; is_valid is the signal tier's side bar restated INFORMATIONALLY (never a gate — the tier still fires as defined; an n=0 rule reads "no fires yet"). The expansion is the page-specific KeyValueTable (row/gate rows included); the ticks filters use the shared `tickDotItem` + `TrendChip`/`RegimeWord` kit. The old Rule/Stretch columns are gone — the stretch semantics ride the expansion's stretch row. RULES (four, 2026-12-12): open_close_gap (6600), ema6_slope_gap (6601), ema6_slope_turn (6602) and **ema6_slope_drop (6603, SELL-ONLY)** — the big-gap exit: after a ≥5-day consistent RISING-EMA6-slope stretch ending the day before, the day whose gap reading (the shared larger-of-two-gauges σ) exceeds 1.0σ fires a SELL (blow-off / sharp reversal, direction-neutral, every qualifying day fires — no episode dedup); the recorded signal is the gap vs reference 1.0 so the history panel's excess is POSITIVE on every fire (the two gap rules fire under theirs); the rules step writes each rule's declared `sides` — the drop rule's buy row never ships. PICK COLLAPSE 2026-12-12 (user-directed "there are three ema6 slope, collapse them into one btn EMA6 Slope, then put the three rules under diff sub types in EMA6 Slope"): the pick strip's buttons are the rule FAMILIES — `customFamilyOptions` / `customFamilyOf` / `customFamilyLabel` in `customMeta.ts` group the three `ema6_slope_*` sub types under the ONE "EMA6 Slope" button (prefix-keyed, so a future ema6 rule joins automatically; open_close_gap stands alone) and the family pick filters the rules + history rows client-side; a UI grouping ONLY — the DB/API rows keep their own sub types 6600–6603, the rules panel's Sub signal column and the history Rule column keep the per-sub-type words (the three rules read as EMA6 Slope's diff sub types), and the rules Paper header carries the picked family ("Custom rules · EMA6 Slope — fired as defined"). CONFIDENCE TIERS + TRIGGER ADJUSTMENTS (2026-12-13, user-directed "design confidence adjustment in regard to the rules ... the strength of curvature changes can boost/decrease signal confidence, also, if prev slope is steep, on turning/deacceleration can also boost signal confidence ... should populate quite some num of signals not less than 20% of the current rules"): every fire's `confidence` is the MEASURED edge (integer bp = the tier's mean SIGN-ALIGNED forward blend on the row's sec_type — the signal tier's confidence-base convention; the beyond-drift EXCESS was the study's selection tool only) of its STRENGTH TIER (`config.CONF_BP` per rule side × tier × sec_type; the ladder — name / condition / measured bp / recorded confidence — rides the rule row's `rule_params.confidence` and the expansion's `confidence` + `tier N` rows via `customConfidenceWord` / `customTierWord`): the deacceleration BUY = the 5-day EMA6 drop band (mild 2..4 / deep 4..6 / crash 6+ %) × the turn (PARTIAL / FULL = the day's slope change against the stretch below / at least the stretch's own mean slope over its last ≤ 6 days — the FRACTIONAL TURN; monotone along BOTH axes: crash·full +220bp pooled at a 67% hit rate), its SELL = the ORDERED 4-class ladder established rollover < partial turn < young climb full turn < steep-spike full turn (the steep prior slope — stretch mean slope ≥ 2σ of its own trailing σ — rolling over fast: +77bp pooled, the top sell class), the two gap rules = the stretch length (5 | 6-10 | 11-15 | 16+; their SELL ladders FALL with length — the fade measures out, the longer rising stretch CONTINUES). THE SIGNAL TIER'S TWO CLAMPS APPLY (`engine.tier_confidence`): [0, 10000bp]; NEGATIVE (NO BUY / NO SELL) only below REJECT_DIR_AVE_MAX −200bp (user-directed 2026-11-18 "only reject on high confidence, there should be very few no action than action" — a raw signed-edge confidence would have marked ~80% of the index deacc BUYs and 100% of the gap-rule SELLs NO-action), the silent band records 0 = unproven; NO measured tier reaches the bar, so the page shows 0.00%..2.20% only. The Action chip ramps on the bp DIRECTLY (100bp = full intensity — the signal tier's records-table convention, never bp/100): a 0-confidence fire renders at the faintest intensity, never as NO-action. TRIGGER ADJUSTMENTS (the deacceleration rule only — both far above the 20% floor; the 2026-12-13 force rebuild 670,128 → 481,618 events = index 149,395 / stock 110,799 / etf 221,424): the BUY fires only after a real recent decline (5-day EMA6 move ≤ −2%; keeps 39.5 / 37.4 / 49.9% of the pre-change buy fires on index / etf / stock), the SELL skips the rollover of an extended rally (10-day EMA6 move ≥ 4%) unless the climb is a vertical spike (keeps 78.6 / 78.4 / 65.0%); the gap rules keep their triggers (100%). A DEFINITION change needs ONE `--force` per nightly scope (the split write only adds/updates past max(date)); a `--code` recompute is exact by construction (it wipes its own code's rows first). OPEN DECISION for the user (the Financial semantics gate — measured, not implemented): ema6_slope_gap's SELL fade is negative in EVERY slice; the data supports the continuation reading. Study + verification: `temp_scripts/simple_conf_study_{10,11}_*.py` (the engine's GPU strength features brute-force verified, 0 mismatches; per-year tables), `check_custom_conf_compute_2026-12-13.py`, `custom_conf_db_verify_2026-12-13.py`. **THE NO-ACTION RULE no_jump (sub type 6604, 2026-12-13, user-directed "add a new family 'no jump', that is no action of sell nor buy if close to close has a large gap; study stats by 2 year audit what std should be to set up as threshold, proof by recent future extremes are coming near") — the tier's FOURTH rule and its own pick family:** a JUMP day = the day's close-to-close gap (the CLOSE gauge alone, behind the EX-RIGHTS GUARD) beyond **4.5σ** of its own trailing 510-row (2-year) std; it records TWO rows — NO BUY + NO SELL — at the FIXED NEGATIVE confidence −150bp (`config.NO_JUMP_CONF_BP`: the shared `SignalActionChip`'s negative-confidence branch and the chart marker layer's ✕-crossed triangle on `confidence < 0` — no chart code; `asTradeSignals` passes the sign through); cutoff_date = the code's PREVIOUS jump day (itself at the first jump), stretch_days the traded rows since it, side_share = 2 / span. THE BAR was set by the 2-YEAR AUDIT before any code was written (2024-12-11..2026-12-11 over the three nightly scopes; the measured record rides EVERY rule row's `rule_params.audit` = `config.NO_JUMP_AUDIT`, rendered by `customNoJumpAuditRows`): the pre-registered selection rule — the SMALLEST bar whose jump days stay ≤ 3% of the measurable days in every scope AND whose NEXT jump day comes within 5 traded rows ≥ 2× as often as on the other days in every scope; 4.5σ on the 2Y σ (4.0σ flags 3.50% of the stock days) — pooled 16,179 jump days (1.97%), next within 5 rows **37.0% vs a 7.5% base**; index 1.56% ×5.08, etf 1.95% ×4.55, stock 2.61% ×5.20; the lift clears ×3.5 in all 21 scope-years. THE EX-RIGHTS GUARD (`NoJumpRule.close_gauge` + `move_cap`, `config.NO_JUMP_MOVE_CAP`): the stock series the tier reads is UNADJUSTED (`stats.stock_adjustment` is empty, the exchange's prev_close rides ~1/3 of the rows), so a bonus-share ex-date read as a jump (002594's 2025-07-29 10-for-30: 50.7σ on a +0.37% day) and poisoned the stock's own σ for two years — a close-to-close move the board's daily limit cannot produce (main 11%, 创业板/科创板 21.5%, 北交所 31.5%; ETF 21.5% — its pair is already adjusted; an index is uncapped) is NO reading: 172 fakes out, 371 real jump days their σ had suppressed back in (stock 10,481 → 10,680); the three gap / EMA6 rules keep the shared prep's unguarded gauge. THE RULE ROW reads differently (`isNoJumpParams` in `CustomRulesPanel` / `customMeta.ts`): the Action chip carries the rule's `confidence_bp`, **Valid = the rule's OWN premise** (the near-extreme lift at the proof horizon over ≥ `NO_JUMP_MIN_FIRES` jump days — ✓ with a muted "premise"; the gap / EMA6 rules keep the side-bar reading through the base `CustomRule.row_params`), Evidence = n jump days · next 5d rate · ×lift, and the expansion carries `acting on it` (what the DECLINED action measured on the code's jump days by jump direction — `customNoJumpActingWord`) + the audit rows instead of a confidence ladder. The history panel takes `noJump` (`CustomPanel` passes `pick === "no_jump"`): Previous extreme / Rows since / Density columns, Confidence "no action". KNOW WHAT THE AUDIT ALSO SAYS (the rule stays direction-neutral as defined): the next extreme's direction is a coin flip (44–54% the same way), and a BUY on a DOWN jump measured POSITIVE in every scope (index +151bp at a 66% hit rate, etf +81bp / 61%, stock +96bp / 52%) — the signal tier's standing "sharp falls revert"; a BUY on an UP jump measured negative on index / etf. Population (2026-12-13, UI-triggered): index 17,426 / etf 32,522 / stock 21,360 rows = 71,308 (35,654 jump days) + 6,530 rule rows; the premise passes on 860 / 988 index rows, 654 / 710 stock rows but only 1,272 / 4,832 ETF rows (most ETFs carry fewer than 10 jump days). Study + verification: `temp_scripts/no_jump_study_2026-12-13.py` (+ `.out.txt` / `.json`; the pre-guard read in the `*_unguarded.*` outputs), `no_jump_cache_2026-12-13.py` (the shipped gauge replayed over the three scopes), `check_no_jump_scopes_2026-12-13.py` (import check + read-only full-scope pre-flight: shape, the guard, every rule row's JSON), `apply_no_jump_2026-12-13.py` / `apply_kg_ns2_labels_2026-12-13.py` (the label row + COMMENTs, the regenerated KG labels seed), `wait_service_run.py`; screenshots `no_jump_ui_000001_chart_{dark,light}.png`. **THE ONE-SIDED NO-ACTION RULES (sub types 6605..6609, 2026-12-13 — user-directed "about no jump in custom analysis signals, study and add history 5d or more day ema5 and ohlc and close to close gap as prior knowledge to make no action decision, such as already observed large rise/falls in earlier days, also study to improve the no action rules to increase more actions; also study only what usually no action rules should be, then implement as sub signal rules in custom signals", then "let do ema6 or ma5"; the study, the decision table and the negatives are skill `signals-no-action`'s "CUSTOM tier's no-action rules" section) — they SUPERSEDE three statements above:** No Jump is no longer its own pick family (the six `no_*` sub types ride the ONE **No Action** button — `NO_ACTION_FAMILY` in `customMeta.ts`, `customFamilyOf` keys the `no_` prefix like the EMA6 Slope collapse — and read as its sub types: No Jump / No Capitulation Sell / No Breakout Sell / No Climax Buy / No Lone Jump Buy / No Panic Sell in `CUSTOM_SUB_TYPE_LABELS`); the history panel's prop is `noAction` (renamed from `noJump`; `CustomPanel` passes `pick === NO_ACTION_FAMILY`); the population below is the rebuilt one. Each one-sided rule resolves the jump day by its PRIOR KNOWLEDGE into ONE row — the action it advises against (`params.declined`); No Jump keeps the direction-neutral remainder; No Panic Sell (etf) marks NON-jump days ≥ 3% below the EMA6. THE ROWS (`isNoActionParams` = the whole family, `isOneSidedNoActionParams` = 6605..6609, in `customMeta.ts` / `CustomRulesPanel`): the rules row's Action chip is the one declined side (NO BUY or NO SELL, the fixed −150bp), **Valid = ✓ "reading"** — the no-action tier's per-code measured-harm reading (the declined action's blend < 0 over ≥ 10 marked days; "—" ALSO when the code has fewer, which is most rows of a market-wide state — etf no_breakout_sell 0 / 2,416 — the expansion's valid row says so and points at the study rows), Evidence = `n=<n> NO <SIDE>` · the declined action's sign-aligned blend (colored by the reading — a loss green) · hit; the expansion carries in place of a confidence ladder "acting on it" (`customNoActionActingWord`), the line's bars (`customNoActionFactorRows` over the engine's `factors`; the stock No Breakout Sell records none — any up jump) and the STUDY record (`customNoActionStudyRows`: the window + the pre-registered resolution rule, this line's cells in every scope it ships, the cells left under No Jump, the negatives). `customBarWord` / `customStretchWord` gained the one-sided branches (the same JUMP bar "resolved ONE-SIDED by what the earlier days already showed … No Jump takes the remainder"; No Panic Sell: "no jump bar — a NON-jump day …", its spacing = the previous day in the panic state). THE HISTORY PANEL: Previous extreme / Rows since / Density as before, the density suffix "state days" on No Panic Sell rows, and that rule's value / reference / excess in % (3.95% vs 3.00%) — every other row's in σ; the caption names the family's row shapes; the panel caption reads "side-bar / no-action reading". Types: `CustomRuleParams` gained `declined` / `factors` / `study` + the gate's `declined` / `bar_pct` / `dir_ave_pct` / `hit_rate`; `CustomNoActionStudy(Cell)`. The strategy kernel's `custom_fires.sql` and the daily check need no change (the kernel already filters `confidence >= 0`; the check's "both actions" arm still holds through the gap rules' rows). tsc + eslint clean. POPULATION (2026-12-13, service-API `--force` per nightly scope — the three gap / EMA6 rules' rows bit-identical before → after): index 10,872 rows (no_climax_buy 1,552 / no_breakout_sell 3,119 / no_capitulation_sell 1,883 / no_jump 4,318; was 17,426), etf 18,287 (no_lone_jump_buy 5,986 / no_capitulation_sell 5,546 / no_breakout_sell 2,703 / no_jump 4,052; was 32,522) + no_panic_sell 31,220, stock 13,910 (no_breakout_sell 6,985 / no_capitulation_sell 465 / no_jump 6,460; was 21,360); rule rows 5,434 / 28,992 / 3,550 (one row per one-sided rule); the per-code reading passes on index 14 / 58 / 16 of 494 (no_jump 850 / 988), etf 144 / 122 / 0 / 582 of 2,416 (no_jump 1,054 / 4,832), stock 161 / 0 of 355 (no_jump 652 / 710). VERIFIED FROM THE PAGE: the payload check `temp_scripts/ui_no_action_payload_check_2026-12-13.js` run in the page's own context — index 000001 / 000300, etf 510050 / 159915 / 588000, stock 600519 bare AND `600519.SS` (identical), an unknown code (clean empty envelopes): rule-row sides per sub type, the fixed −150bp, `gate.passed === is_valid`, the 12-cell study on every one-sided row, No Jump's gate + near ladder, and the PARTITION (no date carries both a one-sided row and a No Jump row) — PASS on every security; the No Action pick, a one-sided row's expansion and the history rows driven in the browser on index 000001, etf 159673 and stock 600000.SS, dark + light (screenshots `no_action_ui_{index_000001_rules_dark,index_000001_history_table_dark,etf_159673_rules_light}.png`). TOOLING NOTE: in the backgrounded in-app browser pane Playwright pointer clicks time out on visible, unique targets — dispatch the click on the snapshot-proven element (`locator.evaluate((el) => el.click())`), and ship a saved check as a real function object (a string pageFunction is evaluated as an EXPRESSION and returns `{}`) |
| `/analysis/signals/trend-regimes` | `Signals/TrendRegimes/` | the TRENDS & REGIMES page (2026-12-14; user-directed "in analysis signal add a new card metadata, which is to describe the day signal meta ... both have existing data in DB, import them as the underlying to display, no duplicate computation, but need to write rules (reference valuation rules)"; renamed from "Metadata" 2026-12-16). The day signal META described as rules: trend-regime TYPE pick (Trend Regimes / MA-Chain Alignment) → rules above → ONE DAY-STATE LANE PER RULE → the same-state runs below. The underlying stores are IMPORTED (never recomputed): `analysis.trend_days.trend`, `stats.market_regimes.regime` (+ vol_z / amt_z evidence), `analysis.mov_ave_spreads_detail.alignment_state` (+ score); the only thing the pipeline writes is the rule documents (§ 5b) |
| `/analysis/signals/debt` | `DebtSignals/` | EMPTY placeholder — the debt signal families' future home (2026-11-29); reuse the template when families land |
| `/analysis/signals/risks` | `Signals/Risks/` | the RISKS page (2026-12-08; the Valuation twin — risk TYPE pick → rules above → one risk curve per rule → month-end forward-extremes performance history below). **THE TYPE IS PER SCOPE** (the pipeline rules registry `_TYPES_BY_SEC_TYPE` — the page lists what its data carries): **MARGIN = INDUSTRY + EXCHANGE ONLY** (2026-12-12, user-directed "for analysis signals risk margin, only industry and exchange are included, remove other scopes" — margin rides NO other scope): industry carries risk_type `margin` on its per-member-NORMALIZED STOCK EMA6 curve (analysis.margin_industry_stats' stock *_norm side alone — user-directed "use ema6 margin rather than pure margin, do replacement" then "for industry, let use stock margin, not etf": the Margin Trends ema6 construction over the STABLE rows, stock member-change + null-curve dates excluded, the ETF side out; the industry rule's curve label reads "Stock margin balance (EMA6)") AND — user-directed "update for industry as well" — the same roof_floor_gap family the equity scopes carry (the run's industry code list is the union of the normalized margin universe and the ma-spread roof/floor one; the industry nav tree unions both carriers); the EXCHANGE scope (codes 'SS'/'SZ' — the exchange-only nav tree, MARGIN_EXCHANGE_OPTIONS on the shell, the picked venue riding nav.exchange, `sec_type=exchange` through every reader incl. `source_frontier`'s rz_balance arm and the `chk_risk_sec_type` widened to admit 6) carries MARGIN ONLY on the venues' OFFICIAL market-wide rz_balance totals off `analysis.exchange_margin_summary` (no contributing-membership — the EMA6 walk excludes null-curve dates only; the forecast evaluation passes `underlying=None` — a venue has no price curve, curve target only), back the same day as the narrowing that had dropped it; the EQUITY scopes etf / index / stock carry ONE type with its rule sub types off the ONE ma-spread source (`analysis.mov_ave_spreads_roof_and_floor_lines`; each rule its OWN period): risk_type `roof_floor_gap` (user-directed 2026-12-12 "add for all etf/index/stock the Roof/Floor Gaps as a new risk rule"), **THE CURVE GRAIN IS THE RULE GRAIN** (2026-12-12, user-directed "revert and remove the implementation, but under the Roof/Floor Gaps implement another sub type for slope, keep the current range position" — the first cut shipped the slope rule as a separate risk_type `roof_floor_gap_risk` signed ±100/0 verdict with a `side_kind: "state_sign"` side derivation; it was REVERTED the same day and `risk_sub_type` became a PK member of `analysis_signals.risk`, each sub type its own curve + own rank): sub_types `range_position_60d` / `range_position_120d` / `range_position_252d` / `range_position_504d` (codes 6..9, ascending by window; 2026-12-13, user-directed "for Roof/Floor Gaps · range position, also split to 60d, 120d, 252d and 504d to map Roof/Floor Gaps · slope" — the single-window `range_position` = code 1 retired with the split, its rows purged and rebuilt at the new codes) — the close's position inside its trailing roof/floor close range of THAT window in percent 0..100 (the two gap lines folded; curve unit `percent`, forecast change_unit `pp`) — and sub_types `slope_60d` / `slope_120d` / `slope_252d` / `slope_504d` (codes 2..5, ascending by window, mapping the position family 1:1) — the SIGNED SLOPE gauges, ONE RULE PER DAY RANGE (2026-12-12, user-directed "the since extreme should have multiple days, e.g., 60d, 120d, 252d, 2y, etc, should build as in diff sub type rules per day range"; the single-window `slope` shipped hours earlier renumbered to `slope_252d` = code 4): the pace off the ACTIVE extreme of THAT window's roof/floor range in percent per session (in the upper half of the range the climb off the floor, positive; in the lower half the negated fall off the roof; 0 = sitting at the extreme; continuous, so the generic rank-zone sides carry every rule: HIGH decile = the steepest climbs, LOW decile the steepest falls; curve unit `percent`, change_unit `pp`). Shorter windows read the fast swing off the recent swing extreme, longer windows the leg off the year-scale anchor. The windows ride `config.POSITION_RULES` / `config.SLOPE_RULES` — one `RoofFloorGapStep` / `RoofFloorSlopeStep` subclass per range (the `RANGE_POSITION_STEPS` / `SLOPE_STEPS` factories), each rule's source fetched at its OWN period per rule (the rule document carries `window_days`; the API's `source_frontier` read passes it as `source_window`); TO ADD A RANGE: a label row (three mirrors) + one config entry. A same-day verdict experiment (risk_type `roof_floor_gap_risk`, ±100/0 step gauge, pct_rank NULL by design, sign-derived sides) was REVERTED — its rows, label rows and the shared-step state_sign support are gone; `RisksRulesStep` purges uncarried subs within a kept type (`purge_uncarried_subs` write action). **THE SLOPE CURVES DRAW ON A LOWER-BAND RIGHT AXIS** (2026-12-12, user-directed "move the slope y-axis to lower 20% to right y-axis that does not largely overlap main margin position curve"): the slope rules' curve spec declares `axis: "right"` and `risksCurvesOption` pins every right-axis curve's data band into the lower `SLOPE_BAND_FRAC` (20%) of the plot on a second y-axis — the percentage read compresses the same 0..1 rank into the band (max = 1/frac, labels shown inside the band only), the absolute read derives min/max from the band's own values (5% pads, domain inflated 1/frac, labels inside the band only); the main range-position curves (4) keep the FULL height on the left axis, and the side-zone edges are left-axis geometry (a right-axis series never carries the markLine). **THE SIDES ARE ONLY NAMED HIGH / LOW** (user-directed 2026-12-11 "in analysis signals risks, the side is only named high/low"): the side vocabulary is the generic positional pair — `RiskSideChip` HIGH (error hue) / LOW (success hue), label domain `risk_side` 0 high / 1 low, chart zone labels `high ≥ 90%` / `low ≤ 10%` (positional edges, no anchor), expectation rows keyed high/low — and each rule's READING (which end carries the risk) stays in the document's `reading`: `leveraged_end` anchors it (margin: the HIGH end is the leveraged side) and an optional `side_words` map gives the rule its OWN chip words (the gap rules: roof-pressed / floor-tested; steep climb off the low / steep fall off the high) — `risksMeta.riskSideWord` prefers them, `riskReadingWord` keeps the leveraged/deleveraged default. The API's curves service fetches ONE history + frontier per RULE (`curves/history.sql` takes `risk_sub_type`; `source_frontier.sql` takes `risk_sub_type` + `source_window` = the rule document's `window_days`); the rules list's `curve_last_date` matches the rule's own curve. The equity themes trees gate on the BUILT gap curves (`analysis_signals.risk` risk_type 1, `themes/meta_rows.sql` — the page lists the codes its data carries; both sub types ride the same codes, so the type-1 gate admits both); the daily check `daily_check/analysis/analysis_signals/risks.sql` mirrors the RULE grain (a frontier arm per sub type; candidates = important codes + the whole industry AND exchange universes). **THE SHARED FORECAST-RULE KIT** (2026-12-14, user-directed "refactor and simplify analysis signals risks to reference valuation rules"): the page's nine near-copy files are GONE — `Risks/` is now `index.tsx` + `risksFamily.tsx` (the family config: type/sub labels, HIGH/LOW side words, banded right-axis chart config, aiAsk spec, canonical fetchers mapping the `risk_*` payload keys) + a three-line `RisksPanel.tsx` mounting `risksFamily.Panel`; the rules/performance/curves/details/meta surfaces are `shared/components/forecast-rule/` (§ 7), the SAME implementation the Valuation page renders through — both pages differ only in their family config. On the Python side `RisksEvaluation` subclasses valuation's `ForecastEvaluationBase` (the shared scope→frame→step→write loop; the family hooks: the sub-type-grain rule iterator, exchange→underlying None, the RisksForwardExtremesStep stamp, the leveraged_end provenance key) and the risks rule documents import valuation's spec models (`CurveSpec`/`UnderlyingSpec`/`EvaluationSpec`, their Literals the superset of both vocabularies — `yuan`/`percent` curve units, the `pp` change unit); the stored rule documents are byte-identical (A/B-verified), no migration; the twin `ValuationEvaluation`/`RisksEvaluation` orchestration and the `RiskCurveSpec`/`RiskUnderlyingSpec`/`RiskEvaluationSpec` models were deleted. **THE TREND TYPE** (2026-12-16, user-directed "study and implement the trending in continuous kernel for the top 20% percentile, that getting strong monotone as approaching to max"): the equity scopes' SECOND type — risk_type `trend`, sub_type `leg_monotone` ("Trend · leg monotone"; `RISK_TYPE_LABELS` / `RISK_SUB_TYPE_LABELS` gained the entries — the picker renders data-driven, no other UI change) — the current rise/fall leg's Kaufman-efficiency monotonicity (0..1, from the leg's 3rd day; rows only on leg days; curve unit `ratio`, axis right, change_unit `pp`, side_words trend-extended / young-choppy) off `analysis.trend_days` ⋈ the sec_type's closes (`steps/trend_monotone.py`; the missing-keys probe, the API's `source_frontier` trend arm — `curves.ts` passes the per-scope close table as a `close_table` fragment — and the daily check all mirror the leg-day admission). It is the continuous kernel's trending dim's curve (`risk.trend.leg_monotone`, weight 0 — the measured record rides the singleton skill's Part 41: era-stable underlying continuation, era-flipped event-lens scaler); `window_days` NULL like the margin rule (the frontier passes 0). **THE INDUSTRY MARGIN VIEW'S SECOND CHART** (2026-12-17, user-directed \"add mean value of two exchanges' margin curve in every industry 2nd plot\", then the SAME DAY \"revert to plot as two exchange curve, no mean curve; then migrate to set up a 2nd plot chart not in the same plot as the industry margin\" — the first cut appended the mean curve to the industry chart itself and was reworked within the day): the main margin chart is the industry's own curve ALONE again, and BELOW it the panel renders a SECOND CHART of the two exchanges' own margin balance curves (\"Exchange margin curves (SSE / SZSE)\") — the exchange scope's balance rule at codes 'SS'/'SZ', served on industry+margin only as the response's `exchange_curves` field (two per-venue fetches through the SAME `curves/history` view — the venue curves live there already, no new substrate). The shared kit carries it generically: `ForecastCurvesData.reference?` + a family-config hook `referenceChart(secType, type) -> title | null` + `CurvesChart`'s new `title`/`countsWord` overrides (the second chart's own card title, its \"N curves\" subtitle token, its own read toggle + year pager, the same zones). The MEAN curve (`exchange_mean`, 'MEAN') stays as SUBSTRATE ONLY — never plotted (its consumer is the singleton kernel's market-wide risk dim; the singleton skill's Part 42 holds the record); the former `curves/exchange_mean.sql` view was deleted |
| `/analysis/signals/signal-rules-audit` | `Signals/SignalRulesAudit/` | the cross-family AUDIT page (2026-12-13, moved from the Composites bucket — user-directed "migrate Signal Rules Audit (信号规则审计) to analysis signals"; the old `/analysis/composites/signal-rules-audit` deep link redirects here). The bucket's ONE page that does NOT model Short-Term Movs (no nav shell, no per-security pick/rules/chart/history stack): an aggregate audit over the standalone families' history (`analysis_signals.signal_type_audit` + `signal_overlap_audit` + the side-balance ladder `signal_side_balance`, built by `python -m analysis.signal_rules_audit` — `--balance` adds the ladder) — the PERIOD selector ("All history" = the API-side SUM re-aggregation of the stored year rows + one toggle per year, the newest marked partial) and the METRIC toggle (Overlap % / Lift / Jaccard — what the heatmap colors) drive the co-firing HEATMAP (ASYMMETRIC by design: row = base family A, column = other B — "of A's signal days, the fraction B also fired on"; diagonal blank; lift saturates at 5×), ONE family table (`FamilyAuditTable.tsx`, 2026-12-13 — it replaced the separate census + ordered-pair tables, user-directed "do simplification to only keep important cols, remove redundant cols, and consolidate the tables into one": per family its signal days, the buy ⇄ sell fire split as a proportional bar with the ratio tag and each side's mean confidence, the rule cells per side — gate-passing and veto (REJECT-tier + no-action) — and its top co-firing partners by lift with the conflict share; a row click expands the per-rule side split and every co-firing pair; `familyRows.buildFamilyRows` composes the `summary`, `overlap` and `sides` responses, and a partner must have shared days with a family that still fires — a retired family's stale pair rows never render) and the SIDE-BALANCE LADDER panel below it (`SideBalancePanel` — the buy/sell BIAS read: the `SignalPopulationToggles` pick strip, one toggle per signal SERIES with the most imbalanced picked by default (`sideBalance.groupSeries` / `mostBiasedIndex`); `SideBalanceChart` over `sideBalanceOption` — a CATEGORY rung axis tight → loose, bars = each side's fires with its bar at the rung (solid = the shipped grid, faded = loosened beyond it, bold axis label = the EVEN bar), lines = each side's walk-forward edge on the right axis, a dashed level per side's shipped total; the chart's footer is the pipeline's verdict lines (`sideBalance.ladderVerdict` — shipped totals, raw episodes and gate pass rates, the even bar or why it is unreachable, the walk-forward edges, the uneven-vs-even answer, the stance comparison). Data: `GET /api/analysis/signals-audit/balance` = `analysis_signals.signal_side_balance`; the panel's OWN recompute button POSTs `/signals-audit/run {balance: true}` — a SUBMITTED run (`SIGNAL_SIDE_BALANCE_RUN_TAG`, `python -m analysis.signal_rules_audit --balance`, ≈10 min on the full index universe) polled through `fetchAnalysisRunStatus` (a mount-time poll restores the spinner after a page refresh; a followed run that leaves `computed_at` unchanged raises a warning; EVERY POST-RUN REFETCH INVALIDATES `AUDIT_API_PREFIX` (`auditMeta.ts`) FIRST — the api-client caches responses by URL for 10 minutes, so a plain refresh re-reads the pre-run answer; the header's audit refresh does the same; two consecutive not-running reads end the follow — a dropped status request also reads as not running); the ladder is whole-universe and current-state, so the period selector does not narrow it); the header's refresh button POSTs `/api/analysis/signals-audit/run` (the py-runner, fixed `SIGNAL_RULES_AUDIT_RUN_TAG`, one run at a time globally) and refetches every section. Population: history_signals standalone trading tier, events collapsed to distinct (code, date) per family. The API half did NOT move with the page: routes `api/routes/analysis/signal-rules-audit.ts` (`/api/analysis/signals-audit/*`), service `api/services/analysis/signal-rules-audit.ts`, sql views `database/sql_views/data_viz/api/services/analysis/signal-rules-audit/`, client `api-client/analysis-signals-audit.ts` — a within-app page-bucket move touches none of them; the docs row re-keyed `ui.composites.signal-rules-audit.page` → `ui.signals.signal-rules-audit.page` (seed re-applied 2026-12-13) |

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

THE MONEY-FLOW PICKS (2026-12-07 — user-directed "on UI, signal type
btns are disabled if certain ohlcv is missing"): the four money-flow
families (vwap / mfi / cmf / ad — the signals over the ma-spread
pipeline's `analysis.mov_ave_money_flow`) are ALWAYS listed on the
equity panel, unlike every other family (which appears wherever rules /
history carry it). The panel fetches the ma-spread `money_flow` extras
group ONCE per security (`fetchMovAveSpreadMoneyFlow` →
`GET /api/analysis/mov-ave-spread/extras?metrics=money_flow`: the
VWAP / MFI / CMF / A-D series + the per-family AVAILABILITY verdict —
`ready` mirrors the signals pipeline's universe rule, the `reason` token
is derived server-side off the `input_mode` histogram). A family the
security's inputs cannot compute rides the strip's `signalTypeDisabled`
prop — DISABLED, the reason as its tooltip, grouped by needed inputs in
a caption under the strip — and the pick never lands on it:

| the security's source | VWAP / MFI | CMF / A-D |
|---|---|---|
| OHLCV (published high/low + turnover) | enabled | enabled |
| close + volume (no published range — e.g. index 931688) | enabled | disabled "Needs high/low" |
| OHLC, no turnover (e.g. ETF 501006, stock 140008) | disabled "Needs volume" | disabled "Needs volume" |
| close only (e.g. index 931790) | disabled "Needs volume" | disabled "Needs volume" |
| too short a history for the window | disabled "Needs more history" | … |
| no money-flow rows (the step has not built it) | disabled "No rows yet — run MA-Spread" | … |

Their pick swaps the chart to `SignalMoneyFlowChart` (close + the
family's OWN trigger axes — vwap: VWAP(20) / month VWAP / the ±2σ band
on one price axis; mfi: MFI(14)/(10) on 0..100; cmf: CMF(20) with the 0
and ±0.10 buffers; ad: the A/D oscillator + the A/D line in 亿 — markers
on the close; the tooltip carries the day's input mode). While the
verdict loads the four read "checking…" (disabled); on a failed fetch
none is held off. THE LANDING WAITS for every option source to settle —
the four are listed at once, so landing on the transient list opened the
panel on "A/D" (alphabetically first) instead of RSI (caught in the
browser 2026-12-08). Count words use `toLocaleString`, never
`fmtNum(n, 0)` (it strips trailing zeros: "1680" → "168"). The payload
check is `temp_scripts/ui_money_flow_payload_check_2026-12-08.js` (nine
scenarios incl. an unknown code → every family `no_data`).

THE CHART-ONLY CASE (2026-12-08): a security OUTSIDE the nightly
signals scope (all indices + the important stocks +, since the
2026-12-08 ETF widening, analysis_daily step 23's FULL ETF universe —
what remains is a stock outside the importance ranks, e.g. 600203, or
an ETF before its first rules run landed) has rules in NO family, so
the four money-flow picks are its ONLY options
(`onlyMoneyFlowSignalTypes`): the pick lands on VWAP
(`firstEnabledSignalType` — every other family first, then the four in
THEIR order: never the alphabetically-first A/D) and a caption under
the strip says why the rules below are empty — the charts carry the
indicator curves alone (the ma-spread table covers the FULL etf /
stock / index universes; the signals tables only the scope). A carried
pick HOLDS across a code switch while it stays an option there (the
landing rule runs only for an invalid or disabled pick).

THE MA-SPREAD MARKET-REGIMES WAIT AUDIT (2026-12-16, user-directed
"implement Market Regimes in ma-spread 100%/20%/80%" — the trend
wait-for-reversal study's protocol, regime edition; the study is
`temp_scripts/regime_change_wait_train_test_study_2026-12-16.py`,
its universe numbers: calm young 10 / mature 21, hot 1/7, panic 2/5,
quiet 1/5 rows; regime maturity runs OPPOSITE to trend maturity —
surviving past the mean run predicts PERSISTENCE, not exhaustion):
`GET /api/analysis/market-regimes/wait-audit` (`getMarketRegimeWaitAudit`
in `mov-ave-spreads/regimes.ts`, read-time fold off the spans table, no
storage): the trailing-5y spans split temporally — the first 80% TRAIN,
the last 20% TEST, the live span (newest end) out of every fit — the
change-wait cells (regime x maturity = elapsed vs the regime's train
mean span; train median/mean/quartiles + the test realization), the
per-day transition matrix, the target waits (alarm = next hot/panic
from calm/quiet; calm = de-escalation from hot/panic) and the live
span's own cell reading. THE 100% IS THE CODE'S OWN IN-WINDOW SPAN
RANGE split 80/20 within itself — a fixed-window floor put a
short-history code's every span into test (caught on etf 510050: 0
train spans). The MA-Spread Market Regimes section
(`MarketRegimesSection.tsx` + `useRegimeSpans` fetching the audit in
the same ensure as the spans) renders it as three token lines under the
chips: the live read (regime · held · change wait median [p25–p75]),
the train young | mature cells with the test medians, and the live
regime's per-day exits + its alarm/calm target median; the method in
the InfoMark popover. Verified: payload check (000001 98/35 spans ·
live calm 4d wait 13; 510050 and 588000 short histories carry their own
cells; an unknown code audit null), dark + light screenshots
`temp_scripts/regime_wait_audit_ui_000001_{dark,light}.png`.

THE MA-SPREAD SECOND-ROW RULE (2026-12-16, user-directed "the 2nd row
only shows up on clicked 1st row any btn; if data is not available,
should show disabled btns; onclicked other btn should auto untick the
btn — fix in both Market Regimes and Trend"): BOTH shade sections'
span-filter rows (`TrendSection` + the NEW regime row in
`MarketRegimesSection`) are gated on a first-row pick, DISABLED until
the code's spans have landed (loaded AND non-empty — a fetched-but-
empty record is "not available"), and single-select (a scalar filter
state auto-unticks the others). The regimes' filter
(`filterRegimeSpans` in `shadeBuilders.ts`, wired through
`buildRegimeShades(..., spanFilter)` + the panel's `regimeSpanFilter`)
computes the length rank CLIENT-SIDE (cume_dist over span_days within
the code's own same-regime spans, ties riding together — the spans
table carries no rank_pct like the trend API does): verified on 000001
Calm 69 spans → top 15 / regular 54 / all 69.

THE MA-SPREAD BASES SECTION (2026-12-08, user-directed "study what base
stats to use for above signals, the base data should show as curves in
new btn groups in ma-spread"): the MA-Spread page's footer carries a
second companion chart — `MaSpread/sections/MoneyFlowBasesSection.tsx`
(`MaSpreadGroupId` "moneyFlowBases", docs row
`ui.ma-spread.group.moneyFlowBases`) — drawing the BASE statistics the
four families read: TP, Turnover, Signed flow, MFM, MFV, A/D line
(multi-pick chips; the "money_flow" extras group loads fetch-through on
the first pick and the panel re-ensures it while picks are on). The
BASE COLUMNS are computed in the extras VIEW (`extras/money_flow.sql`,
the s/f CTEs — COALESCE/NULLIF/SIGN/LAG, never CASE; the house
conventions "0 high/low is a placeholder, not a range" and
"turnover <= 0 = no turnover" applied so the bases gate exactly like
the stored indicators; industry/macro serve NULL turnover). The flow
axes read 亿 with the page's Amt-axis convention — data stays in yuan,
the formatter divides by 1e8. The three charts (main plot, alignment,
bases) share the one zoomRange + the 3-way hover sync. A base whose
column is NULL on every row renders disabled (reason tooltip) — the
same input-mode gating as the signal picks.

### THE COMPOUNDING FILTER on Short-Term Movs (2026-12-15)

User-directed, after the co-fire study landed as the
`signal_rules.is_compounding` axis (skill `signals-live-vs-history`'s
"COMPOUNDING axis" section carries the data side): "on UI let add a
filter in short term move is compounding, then show the rule name as
<signal-1> + <signal-2>, e.g., RSI + MA Cross". All of it is the
shared kit, extended by props (ui-reuse) — `SignalTrendPanel` only
wires state:

- **The toggle**: `SignalPopulationToggles`' optional `compounding`
  prop (`{ value, onChange }`) renders a standalone exclusive
  `ToggleButtonGroup` "Compounding" on its OWN ROW ABOVE the family
  pick row (2026-12-15, user-directed "move the compounding filter btn
  to above family signal btn row"; it led the strip beside the family
  buttons for one pass) — a tooltip states `is_compounding`; omitted →
  no toggle and the strip stays the ONE family row, every other surface
  byte-identical. The family pick stays SIGNAL-1.
- **The view**: `SignalRulesPanel`'s `pairRules` prop swaps the rows to
  the PAIR RULES — `compoundingPairRows` (ruleParams.ts) lists each
  co-fire twin's `rule_params.compounding.pairs` as its own view-row:
  the twin's row with the PAIR's evidence swapped in (`measure`, the
  action chip's confidence base, `is_valid` = the pair's own verdict)
  and the pair marked on the block (`compounding.pair`; never on a
  server row). A twin with no pair (no single partner clears the sample
  floor) lists nothing.
- **The rule NAME** — the Sub signal column reads
  `compoundingPairName` = the two FAMILY labels, "RSI + MA Cross"
  (bold; `partnerLabel` maps the partner's signal_type code label —
  the equity `SIGNAL_TYPE_LABELS`, `custom` → "Custom"), the cell's own
  sub word the muted suffix; a "+ Signal" column (pair mode only)
  carries a ticks filter to narrow a cell's pairs to one partner.
- **The expansion** (`ruleDetails`): the pair's compounding table —
  with <signal-2> (n · dir_ave · gate) / without <signal-2> (the
  cell's triggers the family did NOT fire on — the comparison the
  claim reads against) / plain / co-fire (any family) / pooled. The
  default (toggle off) view is unchanged except the plain cell's
  expansion gains a `pairs` token row. A failed pair reads
  "compounding gate FAILED — <signal-2> does not compound here".
- **Keys**: `ruleCellKey` suffixes a pair view-row with the partner
  (`…|cofire|<family>`) so a cell, its twin and each pair never
  collide; the compounding toggle clears the expansion like a family
  switch. The chart and the history below keep the FAMILY's events (a
  pair's triggers are a subset of them — the payload carries stats,
  not the pair's trigger dates).

The caption in pair mode: "Compounding rules · N sub signals · M pair
rules · K valid (the pair's own gate + the pooled tier on buys) ·
measured through …". Payload check:
`temp_scripts/ui_compounding_payload_check_2026-12-15.js`.

Verified in the browser 2026-12-15 (index 000001): the strip's
Compounding toggle swaps the panel to "Compounding rules · 9 sub
signals · 40 pair rules · 36 valid" (stock 600519 bare = `600519.SS`,
103 pair rules; etf 510050 has no twin — its 24 valid cells never
reach the co-fire floor), the rows read "RSI + MFI · rsi6_1pct" …, the
"+ Signal" ticks filter narrows to a partner (unchecking MA Cross
removed both `RSI + MA Cross` rows), an expanded pair shows its table
(with / without / plain / co-fire / pooled) and a failed pair reads
"compounding gate FAILED — MA Cross does not compound here"; the
default view is byte-stable except the plain expansion's `pairs` token
row; the Custom and Hedge Pairs strips carry no toggle; dark + light
(`temp_scripts/compounding_ui_000001_{strip_rules,rules,ma_cross}_dark.png`,
`compounding_ui_000001_{ma_cross,pair_expansion}_light.png`). The
theme toggle is an in-memory store value (default dark) — a light
screenshot pass must toggle it back.

**THE OPTIONS SCOPE'S COMPOUNDING VIEW (2026-12-16, user-directed
"show the compounding in classification scope options")** — the toggle
now renders in the Options scope too, and its pairs ride the OPTIONS
CO-FIRE WINDOW (`signals-live-vs-history`, "The COMPOUNDING axis"): a
pair whose bearer or partner is an options family counts signal-2's
same-side signal within the prior N traded rows of the code, not the
same day.

- **The rows**: `SignalTrendPanel` passes the picked family's cells PLUS
  every other family's twin whose pairs name the pick (`optionsPairRows`)
  and narrows the panel with `SignalRulesPanel`'s `pairFamily` prop
  (`compoundingPairRows(rules, pairFamily)` keeps a pair when the bearer
  OR the partner is that family) — so the view lists BOTH ways: "Options
  VIX + Bollinger" (an options cell's pairs) and "RSI + Options VIX" /
  "MA Cross + Options Wall" (regular cells paired with the pick; the
  wall is a partner only, so it appears just this way). The wall pick
  therefore lists regular cells + the wall.
- **The window token**: a pair view-row across the window wears
  `pairWindowWord` — "· w≤10r" in the Sub signal column (`info.main`,
  the number read off the pair's `window_rows`), hover: "options co-fire
  window — <signal-2> fired the same side within the prior N traded rows
  of the code (not necessarily the same day)". A same-day pair wears
  nothing — in the regular scopes only the options pairs carry it. The
  pair expansion's `rule` row names the grain ("this cell + Bollinger ·
  same side within the prior 10 rows (options co-fire window)"); an
  options twin's own `rule` row gains "within the prior N rows".
- **The caption** (`captionTail`): "— every pair across an options
  family, same side within the prior N rows (options co-fire window);
  click a row for the pair's evidence", N = the widest window among the
  view's twins' pair rules (read off the payload — a twin row carries
  its pairs in `compounding.pairs`, NOT `compounding.pair`, which only a
  client-built view-row has).
- **The default view** (toggle off) is unchanged: the rules request
  carries no compounding parameter (the payload holds plain rows + twins;
  every filter is client-side).

Verified in the browser 2026-12-16 on current modules: index 000300 —
the VIX pick lists 115 pair rules (85 valid) all with the token, the
wall pick 80 (52); ETF 159919 — 15 (9) and 10 (6); the regular Index
scope for 000300 marks only its 16 options pairs; an expanded pair
reads "Options VIX (ATR break · vol response) + Bollinger — with n=5 ▲
2.55%, without n=14 ▲ 0.17%"; payload check
`temp_scripts/options_compound_study/payload_check.js` (index 000300 /
etf 159919 / index 000001 PASS); dark + light
(`temp_scripts/options_compound_study/ui_options_scope_compounding_
000300_{dark,pair_expanded_dark,light}.png`). DEV-STACK TRAP met on this
pass: the dev server served an EMPTY transform of one rewritten file
(blank page) and a STALE transform of another (the window token
missing) — after an in-place rewrite of a `data_viz/src` file, TOUCH it
and confirm the served module (`fetch('/src/…', {cache:'no-store'})`)
holds the new code before judging the page (skill `npm-dev-restart`).

### The equity panel's per-code readers — a stock is keyed WITH its suffix

The nav hands out BARE codes (`nav.searchCode`: a typed code, or a tree
item's) and the chart strips a typed suffix before asking
(`fetchTrendSpans(secType, stripCodeSuffix(code))`; the rules fetch
passes the bare pick) — while `analysis_signals.signal_rules` /
`history_signals` and `analysis.trend_days` key STOCKS with their
exchange suffix (`600519.SS`). The trading-signals service's three
per-code readers (`fetchSignalRules`, `fetchTradingSignalHistory`,
`fetchTrendSpans`) therefore match the code's
STORED FORMS through `signalCodeForms` (`codeVariants` for a stock —
the bare pick + its suffix variants; the bare code for an etf; verbatim
otherwise; `code = ANY($n::text[])`), never a bare equality
(2026-12-08: they compared the bare code and the WHOLE Stock scope read
nothing — an empty rules panel for EVERY stock, an empty history for a
searched one, no trend bands; surfaced by the
browser pass right after the first stock money-flow run, the same
failure the Valuation page hit on 12-06). The one per-code reader left
on the bare equality is `fetchPortfolioSignalHistory` — its key is a
composite pair id (`A~B`), which needs a per-leg treatment of its own.
Verify a reader with BOTH forms from the page context
(`sec_type=stock&code=600519` and `code=600519.SS` must return the
same counts).

## 4. The debt content panel — `DebtCurveSignalPanel` (Roof/Floor Trendlines rules + signal-type toggle bar, 2026-12-02)

The debt scope's pick is a CURVE (the nav's yield-curve tree: L1 risk
class → L2 curve family → the rating curve) — curves have NO OHLC, so
the equity panel never mounts there. Instead `DebtCurveSignalPanel` runs
Roof/Floor Trendlines signal rules purely off the Short-Term Movements
(`短期高低位`) estimates substrate (`fetchDebtRoofFloor(curve, tenor)` →
`analysis.debt_roof_floor_lines` + `analysis.debt_roof_floor_estimates`;
tenor chips come from `GET /api/analysis/debt/roof-floor/registry` via
the nav's Tenor row).

**THE DEBT AXIOM (2026-12-02, user-directed twice — "on debt yield should
on low to sell, on high to buy", then "UI marker on debt still wrong,
yield curve high to buy, low to sell"): THE MARKER SITS AT THE EXTREME —
the BUY marker at the yield HIGH (the band's roof), the SELL marker at the
yield LOW (the band's floor). A HIGH yield = the bond cheap = the BUY
side; a LOW yield = the bond rich = the SELL side.** Two builds got this
wrong and are the cautionary record: (1) a momentum polarity (SELL on a
roof breakout, BUY on a midline cross-down) — inverted; (2) an "extreme
turn" that fired BUY on the midline cross-DOWN and SELL on the cross-UP
with a 20-session zone-visit window — degenerated into the same
inversion (marker audit: SELL at the 67th percentile of the local range,
BUY at the 52nd). **Any debt rule must pass the marker audit before it
ships** (`temp_scripts/debt_rf_extreme_markers_2026-12-02.py`: each
event-day yield's percentile within its ±10-session window — BUY must
sit high, SELL low) AND a UI ≡ reference event-date diff against the
page's history table.

The toggle bar (`Signal type` ToggleButtonGroup) switches three types
that all obey the axiom, differing only in which band and when at the
extreme the event fires (stance: held from a BUY until the next SELL):

- **Roof/Floor Rejection (压力支撑反转)** [default]: BUY on the
  roof-rejection day (the yield was at/above the prior 60d OLS-channel
  roof and closes back below); SELL on the floor-bounce day (at/below the
  prior floor, closes back above). T+1: CGB +0.66%/yr (3/7y), Credit
  −2.36%/yr (2/7y); audit BUY 76th / SELL 43rd pct.
- **Roof/Floor Touch (压力支撑触线)**: BUY the first session the yield
  enters the roof zone (pos ≥ 85%), SELL the first session it enters the
  floor zone (pos ≤ 15%). T+1: CGB +1.74%/yr (4/7y), Credit −5.86%/yr.
- **Trendline Rejection (趋势线反转)**: the same turn events on the 120d
  Roof/Floor TRENDLINES (the anchor-line method). T+1: CGB +0.22%/yr
  (6/7y), Credit −0.23%/yr (4/7y), win 89.1% — the most balanced.

HONEST MEASUREMENT (strict T+1 lag, all 221 series, min_idx 120):
the axiom's round-trips measure roughly flat on CGB and NEGATIVE on
Credit (−0.2 to −5.9%/yr spread) through the 2020–26 yield downtrend —
"sell at the yield low" exits before the secular rally continues, and
the flat stance forgoes it. The momentum polarity measured far better
(+7.18%/yr) but is the inversion the user rejects; it must NOT be
reintroduced under an axiom label. The evidence column carries the
measured numbers per type — never dress a negative as positive. The
slope gauge is the one clean conviction split: inside BUY, a falling 60d
channel midline reads CGB +5.80%/yr vs +3.97% rising (Credit +5.93% vs
+2.63%).

Studies: `temp_scripts/debt_rf_flipped_types_2026-12-02.py` (the
midline-cross type — the wrong-marker record),
`debt_rf_extreme_markers_2026-12-02.py` (the corrected types + the
marker audit) and `debt_rf_extreme_markers_ctx_2026-12-02.py` (the
sub-regimes). The earlier clean-slate passes
(`debt_rf_rules_landscape_2026-12-01.py` …
`debt_rf_g18_med120_verify_2026-12-02.py`) document the momentum-polarity
findings and remain the reference for what the data rewards. The panel
carries the axiom caption beside the toggle; the anchor mechanism remains
pairs-only (`hedge_pairs` debt mode). The tenor is the NAV's Tenor
next-level row; markers draw through the SHARED `signalEventScatterSeries`
layer alongside the ACTIVE type's band (roof / mid / floor) and the
`Median(120d)` mid reference.

THE HEDGE-PAIRS DEBT RULES RUN BOTH DIRECTIONS (2026-12-02,
user-directed "try both direction that for now only anchor debt curve
sell only, also add buy as well, also do opposite for index curve"):
`hedge_pairs` debt mode ships the wash's MIRROR as `hp_debt_blowoff`
(portfolio sub `debt_blowoff`, its OWN roster row so the page's Sub-type
focus can isolate it) — SELL the index at its RSI blow-off TOP tail
within the anchor window of a yield-SPIKE class (a selloff rung or the
recently-low entry), the yield not pressing its year high, the bond
BOUGHT by the same recent-high determination (the axiom's cheap-bond
side). UI vocabulary: `debt·blowoff` word (hedgePairs.ts), "debt
blow-off" sub label + the `debt_yield_spike_blowoff` kind branch +
Exit class (portfolio-signal/common.ts).

**Policy Bound 政策利率边界 (4th type, 2026-12-06, user-directed "for
NCD vs Policy Rates, since MLF is getting retired, study online and
existing data … how to set upper/lower bound of the yields of bond and
ncd, finally study analysis debt signals in short tech, and set up new
rules")** — the band is the yield's SPREAD TO THE POLICY RATE: P = the
7d OMO policy-rate step through 2026-10-30, then the OVERNIGHT reverse
repo 1.25% (the 2026-11-02 re-anchor, 公告[2026]第13号; MLF retired as a
policy anchor 2025-03 — multiple-price tenders). Band = P + q05/q95 of
the PRIOR 504 sessions' spreads; rank = the spread's trailing-504
percentile; BUY the first session rank ≥ 85%, SELL the first session
rank ≤ 15% (the same 0.85/0.15 zones as the roof/floor types, applied
to the spread). **THE COMPUTATION LIVES IN THE PIPELINE (2026-12-06,
user-directed "update py logic and sql, ui should do little
computation")**: `analysis.debt_analytics`'s `PolicyBoundStep` writes
`analysis.debt_policy_bound` (grain curve × tenor × date — yield, P,
spread_bp, the two band lines, spread_rank, the zone-run
peak/trough ranks, and the stance/event as `static.label_dim`
'action' codes 0 buy | 1 sell), served by
`GET /api/analysis/debt/policy-bound?code=&tenor=` (view
`sql_views/.../debt/policy_bound.sql` decodes stance/event through
`labelDecodeSql('action', …)`); the panel
(`fetchDebtPolicyBound`) joins the served rows onto the yield axis by
date and renders — the client band/rank/stance evaluator that shipped
earlier the same day was DELETED (`curveRuleEvaluationFromPolicyBound`
in `curveSignalOption.ts` is the only policy logic left client-side,
pure mapping). Measured (`temp_scripts/
debt_policy_bounds_stage{1,2,2b}_2026-12-06.py`, strict T+1, circular
time-shift placebo, min_idx 504): NCD mean-reverts BOTH ways around the
band (stance spread +0.46%/yr, placebo +0.04; 60d dy −26…−32bp at the
top zone, +8…+28bp at the floor), Credit ≥1Y pays the BUY side (+3.14%/yr,
OOS +3.35, placebo +0.35) and its sells measure negative; CGB is CONTEXT
only (+1.15% ≈ placebo +1.15 — the 2022-23 high-spread regime put the
2024-02 floor event at +62bp). Marker audit PASSES: BUY at the 84–100th
local pct, SELL at 9.5–19.5. The pipeline's rows reproduce the study's
reference exactly (verified post-fill: cgb 10y BUY 2023-02-20 @ 2.9170
rank 0.853 → SELL 2024-01-30 @ 2.4557; ncd_aaa 1y BUY 2022-12-13 @
2.7550 rank 0.868 → SELL 2024-08-02 @ 1.845 — `temp_scripts/
verify_policy_bound_db_2026-12-06.py`). The chart note carries
the live logic state (`P 1.25% · spread +13.0bp · rank 33%`).

The branch MIRRORS the equity template's surfaces (the § 0 stack — pick
strip, rules above, chart, history below):

- **Signal rules table** — per active type: BUY / SELL / SHARPEN rows
  (trigger + params + measured evidence + live ON/off state off the
  latest row).
- **Signal history table** — ONE row per event DATE with its ACTION
  (`SignalActionChip`), newest first, showing yield, the active band's
  position at the event, the extreme reached (BUY: the roof run's peak;
  SELL: the floor run's trough), the slope and the trigger context; a row
  click grows that date's chart marker (`selectedDate` → grow+glow), a
  chart marker click highlights the row. A live status strip shows the
  stance, band position, at-roof / at-floor run depth, slope direction
  and the consensus-extreme chips.

## 5. Valuation — rules → curves → performance history (2026-12-06)

`/analysis/signals/valuation` (`pages/Valuation/`), rebuilt onto the
template the day it first shipped (user-directed "totally refactor
analysis signal valuation that rules sit above chart, and performance
history below chart, and totally remove the existing UI design but
reference rules design short term tech"). The earlier designs are GONE
and must not come back: the monotone **gradient** (the strips, the
cross-sectional grid, the red rank ramp `valuationRankColor` + its
tokens), the JSON **rule cards**, and **"Parameters — input per security
(saved values override the general default)"**. No trigger, no marker
layer, no per-security write path.

Three user directions the same day fix what the page shows (2026-12-06):
"in valuation rule, valuation does not trigger buy/sell, replace action
with side to cheap/expensive, then in plot use abs/pct (use the shared
component), default to pct, for evaluation, let do 1y, 2y, 3y, 5y forecast
the highs and lows (study how to design the valuation performance)" and
"there are two modes: with or without benchmark, pe is without benchmark,
but debt some of which are compared against treasury, so need do the
offset, in short, just evaluate the curve highs/lows even if it is based
on benchmark offset, rather than src underlying movement curves; for
performance history, by default show the latest date run, do evaluation
with a stride of month end, show as a list of 1,2,3,5y highs and lows" —
then 2026-12-07: "add another dim for underlying curve not pe no benchmark
the curve 1,2,3,5 year highs and lows" (the TARGET dim), "the run history
per date should have forecast to future 1,2,3,5y", and — correcting the
first cut — "still wrong, for the latest nov 30, should be just a few row,
why got 1,2,3,5y, ok to set empty if less than one month, and remove legacy
lookback implementation, the history run is for on a history date to do
forecast" (THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE below).

### Every rule has a valuation curve

- A valuation RULE is a (valuation TYPE, valuation SUB TYPE) pair —
  `analysis.valuation_rules`, PK (code, sec_type, valuation_type,
  valuation_sub_type). The TYPE is the page's pick (PE; PE ratio —
  2026-12-07, user-directed "in valuation add for non debt a new metric
  pe ratio which is to import from analysis pe": the equity scopes'
  second metric, `analysis.pe_ratio` — the raw PE over the SSE
  Composite 000001's raw PE — IMPORTED verbatim, never re-derived,
  weekly-cadenced by the benchmark leg, cheap end LOW like PE; in the
  Debt scope Spread vs treasury / Spread vs policy; 2026-12-07 the
  EQUITY-BOND PREMIUM pair, user-directed "study Equity-Bond Premium
  (股债性价比) … to debt and reversely non-debt as new metrics after pe
  ratio (non debt) and spread vs policy (debt)": type 4
  `equity_bond_premium` on the equity scopes — earnings yield 100/PE
  minus the 10Y CGB yield cb_10y in bp, the debt_analytics
  equity-premium step's risk-free leg, its source the pe ⋈ treasury
  INNER JOIN so the treasury leg gates the curve, cheap end HIGH
  (equities cheap vs bonds) — and type 5 `bond_equity_premium` on the
  debt scope — the REVERSE premium 债股性价比, the series' raw yield
  minus the SSE Composite's earnings yield in bp, cheap end HIGH (the
  bond cheap vs equities); both rules ship under `level`, and the
  forecast step measures each TARGET in its own change unit (the
  equity premium is the first bp-curve / pct-underlying pair —
  `UnderlyingSpec.change_unit` is read per target, equal on every
  pre-premium rule so the older outputs are unchanged)) — the analog of the
  signal family; the SUB TYPES under it are its rules — the analog of
  the signal sub types. Label domains `valuation_type` (0 pe / 1
  spread_treasury / 2 spread_policy / 3 pe_ratio / 4
  equity_bond_premium / 5 bond_equity_premium) and
  `valuation_sub_type` (0 level), three mirrors per
  `db-smallint-type-codes`. A NEW TYPE is the whole extension path:
  the label row + mirrors, one `ValuationRule` in `rules.py` +
  `_TYPES_BY_SEC_TYPE`, a substrate step (the pe_ratio one SUBCLASSES
  `PeValuationStep` overriding only its source column + type stamp; the
  equity premium subclasses it overriding `build()` — the source is the
  FETCH's joined frame — and the type stamp; the debt reverse premium
  rides `DebtSpreadValuationStep` as a third output frame + ctor
  benchmark-PE input), the type's own source arms in the incremental
  missing-keys view +
  the daily check's equity arm + the API's per-type source frontier
  (`analysis.pe_ratio` is a different frontier than `analysis.pe`; the
  premium's is the JOIN's — the ad-hoc run button's freshness pair is
  PER TYPE), and one label in
  `valuationMeta.ts` — every other surface (pick strip, rules panel,
  curves, performance) is data-driven.
- **FOR EVERY RULE THERE IS A VALUATION CURVE**: the rule document's
  `curve` names the series the chart draws for it — the
  `analysis.valuation` column it reads (`source`: `value` = the level,
  `pct_rank` = the own-history trailing percentile), its `unit`
  (ratio / bp / percentile), its `axis` (left / right) and its `label`
  (the legend and tooltip series name).
- **SEVERAL RULES UNDER A TYPE → SEVERAL CURVES**: the chart draws one
  line per rule of the picked type on the shared date axis. Level curves
  ride the left axis in their unit; a rule may place its curve on the
  right axis (a percentile) so rules of different scales read together.
  A type with one rule draws one curve — never pad it with a reference
  the rule does not declare.
- A new rule is a pydantic `ValuationRule` in
  `analysis/valuation/rules.py` (its `CurveSpec` included) + its label
  row in `valuation_sub_type` (three mirrors). If its curve is a NEW
  transform the PIPELINE materializes it first (a column of
  `analysis.valuation` the rule can name) — the page computes nothing.

### The panel's surfaces (the § 0 stack)

1. `SignalPopulationToggles` — the VALUATION TYPE pick + the rule count
   (`countNoun="rule"`: this page reads no trigger, so the strip's
   counter is not events). **The landing view is the first type whose
   curve the security carries** (each rule row's `curve_last_date` from
   the rules API) — a structurally empty type never opens the page (the
   treasury curve lands on "Spread vs policy", not the treasury spread
   it cannot have). The pick in force is DERIVED, never synced
   (`ValuationPanel`): the user's own pick of the current security always
   holds, even a type with no curve there; a pick carried to another
   security holds while that type has a curve there (it follows the user
   across codes / tenors); otherwise the landing type.
2. `ValuationRulesPanel` (ABOVE the chart) — one row per rule: Sub type
   (`PE · level`), **Side** (the reading's two sides as
   `ValuationSideChip`s — CHEAP / EXPENSIVE, never an action chip and
   never a direction: valuation does not trigger buy/sell; which end is
   cheap is the document's `reading.cheap_end`, stated never inverted:
   PE's low end, the debt spreads' HIGH end — a wide spread is the bond
   cheap), Curve, Params, **Evidence**, Entry. Evidence = the LATEST
   DATE'S RUN (below): the side in force on that month end (a
   `ValuationSideChip`, or "neither side in force"), then the forward
   high / low of the CURVE target at 1y · 2y · 3y · 5y — the extremes the
   curve reaches over the next horizon rows after that date, in the
   curve's change unit (`% chg` for a ratio curve, `bp` for a spread —
   `valuationMeta.measureUnitWord`); "—" per horizon while the run is
   EMPTY (the newest month end, under one month of rows — "forecast empty
   — under one month of rows since the date") (the Evidence cell renders
   the CURVE target's rows only — the underlying dim lives in the details
   + the history panel's own target pick). The row's expansion is
   `valuationRuleDetails` (the `ruleDetails` shape): the meaning → the
   construction rows (curve / sides / params / target / **underlying** /
   evaluation / high-low / cheap / expensive / no trigger / measured) →
   entry → the latest date's run: the run date with its side in force,
   then per TARGET × horizon the high / low and the window state (the
   `curve · 1y` … rows — the target word prefixes the label, and the
   labels are the React keys: never reuse a bare horizon label across
   both targets). The panel caption reads "not evaluated yet" until a
   run exists (never "measured through —").
3. `ValuationCurvesChart` — the curves, fed by the PARENT's response;
   its card carries the freshness line + the AD-HOC RUN button. **The
   read mode rides the SHARED `OhlcModeToggle` (Absolute | % Change) and
   defaults to %** (user-directed "use the shared component, default to
   pct"): the % read plots each curve's own-history trailing percentile
   on one 0..100% axis with the rule's two SIDE ZONES drawn as dashed
   edges (`cheap ≤ 10%` / `expensive ≥ 90%` for PE, the sign flipped at
   a cheap HIGH end) — the sides the rules panel states are the zones the
   plot shows; the absolute read plots the curve's own level (PE; a
   spread in bp). The tooltip always carries both (the picked read
   first). The default is DERIVED, never forced — and PER YEAR PAGE since
   2026-12-07: a page whose year holds no percentile yet (the rank's
   warm-up head — the WHOLE first year of a 2020-start curve is blank on
   the % read: equity rank needs 252 trailing rows, index 000001's first
   percentile lands 2021-01-13; THE "MISSING 2020" REPORT) opens on the
   absolute read instead of an empty plot; the user's own pick then
   holds.
   **THE YEAR PAGINATION** (user-directed 2026-12-07 "add pagination
   that one page show one year's all months"): ◀ "Earlier year" / a
   Select (aria-label "Curve year", every year the curve carries, the
   newest suffixed "· latest", an "All years" option) / ▶ "Later year"
   beside the read toggle — ONE PAGE SHOWS ONE YEAR, all its months, by
   narrowing the dataZoom window to the year's first .. last point (the
   slider keeps the whole history with the page's slice lifted out;
   dragging stays free and the option rebuild snaps back to the page).
   The default page is the NEWEST year (pagination is the landing view);
   a pick the current curve doesn't carry (another security / type)
   falls back to it — the derived-pick pattern. The index of the
   RESOLVED year (not the raw pick — the derived default pick is null)
   drives the ◀ ▶ disables: computing the index from the pick left both
   arrows dead on the landing view (caught in the browser).
   The card's Ask-AI button carries an `aiAsk` spec built by the parent (the
   picked security as the instrument, each curve's rule + which end is
   cheap as its series description, the picked type as the modal state) —
   never leave it at the bare auto-derivation.
4. `ValuationPerformancePanel` (BELOW the chart) — the PERFORMANCE
   HISTORY as **a LIST OF 1y / 2y / 3y / 5y HIGHS AND LOWS** per sub
   type, on MUI `Table`: Horizon (the label + its rows) | High | Low |
   Window (`complete` / `132 / 252 rows · live` — the live rows take the
   hover background / `empty · 4 / 21 rows`), under a "Forecast from
   <date>" heading that carries the side in force on that date (a
   `ValuationSideChip` + "in force on this date", or "neither side in
   force on this date"). **It opens on the LATEST DATE'S RUN** (the
   user-directed default; `rule.performance` carries exactly that run)
   **of the CURVE target**; a CURVE / UNDERLYING target pick (two small
   buttons, curve pressed by default) switches the measured curve —
   2026-12-07, the underlying rows are the same list for the security's
   movement curve. The header's month-end pick — a MUI `Select`
   (aria-label "Month end", every month end the curve holds a run on, the
   newest suffixed "· latest", a date with a side in force suffixed
   "· cheap" / "· expensive") between ◀ "Older month end" / ▶ "Newer
   month end" (▶ disabled on the latest) — shows any earlier month end's
   run; the caption states the stride, how many runs are on record, the
   unit ("the curve's change vs its level at the run's date"; the
   underlying's "… (no benchmark)") and the `written <created_at>` time.
   AN EMPTY RUN (every horizon "—") carries one note: under the minimum
   — "Empty — only 4 of the 21 rows (one month) that must follow this date
   have arrived; the forecast starts once a month has passed" — so THE
   NEWEST RUN READS EMPTY for its first month by design (user-directed
   "ok to set empty if less than one month"). "Not evaluated yet — no
   completed month for this security + type…" is the panel's empty state.

### No parameter input, no trigger — sides, not actions

The page carries NO parameter editor and reads no trigger. **THE RULES
SHIP WITH NO PARAM** (user-directed "for typical PE valuation, just set
none param as a start"): every general row's `params` is `{}`, the
evaluation adapts none and NO writer ever writes a per-code params row
(an earlier "self-adaptive params" note was retired 2026-12-06 — the
evaluation spec is FIXED in the rule document's `evaluation` section;
parametrizing it would be a new design, decided with the user first).

### The run history — a forecast made on a history date, on TWO TARGET curves

`analysis.valuation_performance` (pipeline `analysis.valuation`,
`steps/forward_extremes.py`; the rule document's `evaluation` section,
pydantic `EvaluationSpec` + `UnderlyingSpec` in
`analysis/valuation/rules.py`):

- **THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE**
  (user-directed 2026-12-07 "the run history per date should have
  forecast to future 1,2,3,5y", then — correcting the first cut —
  "still wrong, for the latest nov 30, should be just a few row, why got
  1,2,3,5y, ok to set empty if less than one month, and remove legacy
  lookback implementation, the history run is for on a history date to
  do forecast"): a RUN stands on a date D of the rule's own curve and
  states, per TARGET and horizon, the HIGH and the LOW the target curve
  reaches over the NEXT horizon rows after D, as a change vs the level
  AT D. The page shows ONE run at a time (the latest date's by default)
  as a list of 1y / 2y / 3y / 5y highs and lows. **The zone-entry
  lookback statistics the step measured first — LOOKING BACK at each
  side's matured entries (n_entries / entry months / mean / median /
  P25 / P75) — were REMOVED 2026-12-07**: no column looks back, and a
  design that reintroduces them contradicts the direction.
- **THE ONE-MONTH MINIMUM** (user-directed "ok to set empty if less than
  one month" — the newest month end, Nov 30, had 4 rows after it and
  still read 1y / 2y / 3y / 5y): a forecast is stated only once
  `min_rows` = 21 rows (the 1y horizon's 252 / 12) follow the date; below
  it the run is EMPTY — `fwd_high` / `fwd_low` NULL, `fwd_rows` the rows
  so far. So EVERY curve's newest run reads empty until a month has
  passed — the definition, not a finding.
- **THE TARGET DIM** (2026-12-07, user-directed "add another dim for
  underlying curve not pe no benchmark the curve 1,2,3,5 year highs and
  lows"): every horizon is measured on TWO curves, rows keyed by
  `target` (static.label_dim `valuation_target`: 0 curve / 1
  underlying):
  - **target 0 curve** — THE RULE'S OWN CURVE, in its two modes,
    evaluated alike (user-directed: "just evaluate the curve highs/lows
    even if it is based on benchmark offset, rather than src underlying
    movement curves"): PE is the NO-benchmark mode (`benchmark: null`,
    `change_unit: pct`: the PE level itself, an extreme = the % change
    of the level vs the date); a debt spread curve ALREADY CARRIES its
    benchmark offset (`benchmark: "treasury"` for spread_treasury,
    `"policy"` for spread_policy, `change_unit: bp`: an extreme = a bp
    change). The offset is not re-applied — a second one would
    double-count it.
  - **target 1 underlying** — the security's UNDERLYING movement curve,
    NO benchmark: never the PE itself, and on debt the spread's offset
    is never re-applied. The raw close (index), the industry composite
    `mean_close` (pool_size 3 'all' — ONE row per (industry, date,
    pool), the filter is MANDATORY or the join fans the grid out),
    the chain of the source-published daily changes (etf / stock —
    `exp(cumsum(ln1p(pct/100)))` built in the fetch layer, split- and
    dividend-robust) as a % change; the series' RAW yield from the debt
    registry's yield-observation frame, x100 to bp, on debt. The run
    dates and the side in force are ALWAYS the rule's own curve's — the
    underlying rides the curve's row grid (a left hash join on (code,
    date): a window counts GRID rows, and its extremes read NULL where
    the underlying has no usable value in it or at the date).
- **The high / the low** = the max / the min of the TARGET's level over
  the H GRID rows AFTER the date (1y / 2y / 3y / 5y = 252 / 504 / 756 /
  1260 rows), as a change vs the level AT the date (a % change of the
  level for a ratio curve or a price chain, a bp change for a spread /
  a raw yield). Valuation does not trigger buy / sell — a run states the
  two extremes the target curve reaches ahead of its date, never a
  direction.
- **The side in force** = the side whose zone the date's own-history
  trailing rank (`analysis.valuation.pct_rank`) sits in: the outer
  `zone_frac` = 10% of the rank at the rule's cheap end (cheap) / the
  other end (expensive); NULL between the zones and inside the rank's
  warm-up head (the page: "neither side in force").
- **Realized / live / empty**: with all H rows after the date the
  forecast is REALIZED (`fwd_rows = horizon_rows`, the page's window
  reads `complete`); with fewer it is the extremes SO FAR (`fwd_rows` =
  the rows so far, `132 / 252 rows · live` — identical on every horizon
  not yet elapsed, since those windows are the same rows so far; the 5y
  leg completes only for dates up to ~2021-12); below 21 rows, empty.
- **A MONTH-END STRIDE** (user-directed "do evaluation with a stride of
  month end"): a run's date is each month's LAST ROW of the curve,
  counted only once a later row exists (the still-open newest month is
  not a month end yet). EVERY month end is a run. One row per (code,
  sec_type, valuation_type, valuation_sub_type, target, horizon, date =
  the month end — the table's PK): `side` (the side in force on the
  date — a COLUMN, not a key: one forecast per date × target ×
  horizon), `horizon_rows`, `fwd_high`, `fwd_low`, `fwd_rows` (grid
  rows of the window that exist) and `rule_params` (the spec — kind,
  target, benchmark, change_unit, stride, horizons_rows, zone_frac,
  `min_rows`, cheap_end; the curve target rides the rule's benchmark
  mode, the underlying is benchmark-free). Label domains
  `valuation_horizon` (0 1y / 1 2y / 2 3y / 3 5y), `valuation_side` (0
  cheap / 1 expensive) and `valuation_target` (0 curve / 1 underlying),
  three mirrors per `db-smallint-type-codes`.
- **A curve's run set is a pure function of its curve**: every run
  re-measures EVERY month end and upserts in place (past runs are never
  purged; the live windows extend as rows arrive), and drops the stored
  rows of a date that is no longer a month end of its curve (a
  backfilled month-end hole moves the month end) — on BOTH targets,
  which share the date grid. `--force` purges the scope's run rows
  first. The stage also runs for a scope whose substrate had nothing to
  add.
- The evaluation is a HOST core in real numpy (ONE `host_array` in, the
  REAL DataFrame constructor out; GPU whole-frame passes before it —
  the underlying's left join onto the grid, the grouped shift that
  finds the month ends, per (horizon, target) one grouped rolling max +
  min with `min_periods=1` shifted back by H): COMPLETE windows take
  the gathered rolling extremes; LIVE windows take a per-(code, target)
  TAIL (the last HORIZON_MAX grid values) through a suffix max / min
  scan — exact order statistics, bit-stable across runs, so a window's
  extremes do not change on the row that turns it from live to
  complete. LAYOUT WARNING from the 2026-12-07 run: the debt underlying
  fetch and the step's grid join must keep BOTH merge sides the same
  class (proxied) — a REAL frame on either side is the `right must be a
  Series or DataFrame` TypeError fallback.
- **The daily check is SET-BASED (2026-12-07)**: its `month_ends` come
  from hash aggregates (each in-scope curve's last row per month,
  restricted to the months before its newest), and its stray-date test
  POOLS the scope's run dates with the month ends under a flag and folds
  them in ONE hash aggregate (`HAVING bool_or(from_runs = 0) AND NOT
  bool_or(from_runs = 1)`) — NEVER an anti-join: the planner estimates
  `month_ends` at ~10 rows (74,682 real) and ran the `LEFT JOIN` as a
  merge anti join on `sec_type` alone — 946M join-filter evaluations,
  ~500 s for the whole view; the pooled fold runs it in ~7 s. It reports
  a curve with a completed month end but no run (a `LEFT JOIN` — an
  inner join made that arm unreachable) / an older newest run, and a run
  date that is not a completed month end; the newest run's EMPTY
  forecast is never a finding. PROVE A CHECK VIEW AS THE WHOLE VIEW ON
  THE CALLER'S OWN CONNECTION: the standalone arm got a hash plan and
  read 9 s while the view it sits in took minutes.
- **What the study showed (2026-12-06, on the curve target, 10%
  zones)**: the share of securities where the cheap side's forward high
  beat the expensive side's (and the expensive side's forward low sat
  below the cheap side's) climbs with the horizon — index 64% → 79% →
  93% → 95% (the low side 56 / 80 / 100 / 100%), ETF 80% → 100%, stock
  80% → 98%, industry 63% → 95%; the debt spread curves read ~90–100% /
  100%. It separates the sides slowly: pooled on the index PE the
  median forward high of the two sides is level at 1y (+17.1% cheap vs
  +16.7% expensive) and only parts from 2y on (+31.1% vs +14.5%; 5y
  +52.9% vs +6.7%), so the evidence is a LONG-HORIZON reading — the
  rule document's `measured` row carries the numbers and the page
  states them, it never sells 1y as a separation. The UNDERLYING dim
  carries no separation study yet (its rows are the measured record).
- **THE MONTHLY PREMIUM RULES REVIEW** (2026-12-08, user-directed "two
  tasks, nightly is for new one daily value incremental by constant
  static rules, while monthly is for review rules and history
  performance"): the `analysis_monthly` tier's step
  `analysis.valuation_monthly` — the Equity-Bond Premium (type 4) and
  Bond-Equity Premium (type 5) curves' rules review + history
  performance pass, AFTER the nightly (analysis_daily 22 stays the
  new-day incremental writer for every type, untouched). The gate
  fingerprints each tracked type's rule document + substrate constants
  (the premium benchmark legs, the rank windows, `config.RULES_VERSION`
  — a formula edit the documents don't carry must bump it) and diffs
  the baseline the last successful monthly pass stored
  (`analysis.valuation_rule_state`, written only by the gate — the
  nightly rewrites every mirror of a definition, so no mirror can date
  a change): adjusted or no baseline → the child
  `analysis.analysis_signals.valuation --types equity_bond_premium,bond_equity_premium
  --codes important --force` reruns the FULL history performance (that
  type's scope purged + rebuilt); unchanged → plain incremental.
  `--force` bypasses the gate. The `--types` filter exists on
  `analysis.analysis_signals.valuation` for exactly this: a skipped type is not
  fetched, computed, purged, written or re-measured.

### Only the important codes are computed; the rest run on demand

User-directed 2026-12-06: "write in dev skill that only important stocks
are used for computation, and only compute important codes for valuation
as well, but provide in UI a btn that if data is not found or missing
the latest date data, ok to ad-hoc run" (the standing rule is the
conventions skill's "Run scope").

- The nightly step (`analysis_daily` 22) passes `--codes important` —
  the curated `importance_rank <= 1` index / etf / stock codes;
  industry and the debt curves carry no importance ranks, so the scope
  word reads as their whole (small) universe. The daily check mirrors
  that scope. A code outside it is NOT computed nightly.
- **The AD-HOC RUN button**: the shared `AnalysisRunButton`
  (`data_viz/components/`) in the chart card. The curves API serves the
  freshness pair — `last_date` (the security's newest valuation row) and
  `source_last_date` (the SOURCE's newest date, PER TYPE on equity since
  pe_ratio: `analysis.pe` for pe, `analysis.pe_ratio` for pe_ratio, the
  curve's dated spread for a debt series) — and the page
  shows the button when the data is NOT FOUND (no curve → "Build") or
  MISSING ITS LATEST DATE (`last_date < source_last_date` → "Update"),
  on the last successful fetch. It runs the single-security recompute
  `python -m analysis.analysis_signals.valuation --sec-type <st> --code <code>` through
  the analyzer area server (`POST /api/analysis/run-analysis`, module
  `analysis_signals.valuation` whitelisted there — `service-run-trigger` row 10) and
  refetches on completion. A security whose SOURCE has nothing
  (`source_last_date` null — e.g. the treasury curve under "Spread vs
  treasury": no spread to itself) shows no button: no run would help.

### The code's stored forms — a stock is keyed WITH its suffix

The nav hands out BARE codes (`nav.searchCode`: a typed code, or a tree
item's code). The tables key STOCKS with their exchange suffix
(`301638.SZ` — as `analysis.pe`) and ETFs / indices / industries bare.
Every valuation reader therefore addresses the code through its STORED
FORMS — `normalizeValuationSecKey` returns `codes` (`codeVariants(code)`
for a stock: the bare pick + its suffix variants; `stripExchangeSuffix`
for an etf; verbatim otherwise) and every view matches
`code = ANY({{codes}}::text[])`, never a bare equality (2026-12-06: the
first cut compared the bare code and the WHOLE Stock scope read nothing —
no curve, "no source data", no run button; caught only by the browser
pass on a searched stock). The pipeline's `--code` likewise reads as the
STORED key: `ValuationAnalysis._stored_code` infers a bare stock code's
suffix from the leading digit (`builds._commons.code_filter.normalize_code`,
000001 → 000001.SZ); every other key is verbatim (the debt key is the
`'<curve>_<tenor>' series`). The page still passes its bare pick to
`AnalysisRunButton`.

### Data + API (migrated to `analysis_signals` schema + paths 2026-12-08)

- **Substrate** `analysis_signals.valuation` (pipeline `analysis.analysis_signals.valuation`):
  one row per (sec_type, code, date, valuation_type) — `value` (the raw
  level: PE off `analysis.pe`; the PE ratio vs the SSE Composite off
  `analysis.pe_ratio` — imported verbatim, weekly-cadenced by the
  benchmark leg (2026-12-07); credit minus same-tenor treasury in bp,
  `stats.debt_credit_curve.spread_pct` verbatim, no cgb rows; yield
  minus the OMO policy step in bp, the `PolicyBoundStep` P construction
  IMPORTED, never re-derived) + `pct_rank` (the level's own-history
  trailing percentile — equity 756 / min 252, debt 504 / min 404 —
  NULL inside the warm-up head; on the weekly-cadenced pe_ratio series
  252 rows ≈ 5 years, so young codes read NULL longer). A row exists
  wherever the LEVEL is defined: a young security's level curve is
  complete from its first published level (before 2026-12-06 the rank
  gated the row and ~2,700 stock codes had none). `pct_rank` feeds the
  chart's % read and the evaluation's side zones. Incremental is PER
  KEY, exact (a NOT-EXISTS read off the type's own source —
  `analysis.pe` for pe, `analysis.pe_ratio` for pe_ratio; the debt
  frames diffed in memory); no orchestration pre-check by design
  (mixed-cadence sources), the daily check strict per code at zero
  slack over the important scope (per code PER TYPE since pe_ratio —
  each type vs its own source's frontier).
  NOTE the source's own grain: `analysis.pe` is repaired by its build at
  DATE grain (a date that already holds some rows is never revisited),
  so a partial date upstream (2026-11-25 / 26 / 30 on 2026-12-07 —
  caution row 19708) reaches the curves as a partial date and keeps the
  newest stock / ETF month end one row short until it is repaired.
- **The run history** `analysis_signals.valuation_performance` (the same
  pipeline, step after the substrate): the DATED FORECAST RUNS, PK
  (code, sec_type, valuation_type, valuation_sub_type, target, horizon,
  date) — the side in force is a column, not a key; read through
  `analysis/analysis_signals/valuation/evaluation/levels` (+ `stored_dates` for the
  stale-date drop), served through the API views `performance/latest`
  (the newest date's run per curve + target) and
  `performance/history` (every month end's run).
- **Rules & monthly state**: `analysis_signals.valuation_rules` and
  `analysis_signals.valuation_rule_state` (monthly review gate
  `analysis.analysis_signals.valuation_monthly`).
- **API** (read-only; routes `api/routes/analysis/signals-valuation.ts`,
  services `api/services/analysis/signals/valuation/`, views under
  `sql_views/data_viz/api/services/analysis/signals/valuation/`, UI page
  under `pages/Signals/Valuation/`, client `api-client/analysis-signals-valuation.ts`):
  `GET /api/analysis/signals/valuation/rules?sec_type&code` (every rule of the
  security, all types — the type picker's options + the rules panel; each
  row carries `curve_last_date`, the security's newest valuation row of
  the rule's type — null = no curve yet — and `performance`, the LATEST
  date's run),
  `…/curves?sec_type&code&valuation_type` (one curve per rule of the
  type + the freshness pair), `…/performance?…&valuation_type` (the
  whole month-end history of BOTH targets — each row names its
  `target`). `created_at` is read as
  a UTC naive text and shown as "YYYY-MM-DD HH:mm" Asia/Shanghai
  (`toLocalDateTime` in `services/analysis/signals/valuation/rules.ts`). The
  scope-wide `/api/analysis/valuation/codes|themes|strategy-themes` endpoints stay
  the PE / Dividends pages' shared universe nav
  (`pages/shared/valuationNav.ts`) — this page's equity nav trees.
- **The debt scope**: the pick is a CURVE and the TENOR rides the nav's
  Tenor row (the § 2 pattern); the series is `'<curve>_<tenor>'`.
- **Not wired yet**: the rules header's AI-Ask button — it needs a
  valuation insight page (`INSIGHT_PAGES` + an
  `analysis_insight_metrics` template) before `SignalRulesAskButton`'s
  pattern can be reused; do not fake one with another page's spec.
- **Verified 2026-12-06**: the service-API run
  (`analysis.valuation --codes important`, Orchestration step Run →
  monitor audit row, normal exit) wrote the 6 general rule rows
  (`params {}`, each naming its curve) and the in-scope warm-up heads —
  0 missing keys for every important code (272 etf / 62 index / 355
  stock), the daily check at 0 rows, and an important stock's PE curve
  spanning its first to its last `analysis.pe` date
  (`temp_scripts/verify_valuation_types_2026-12-06.py`). The debt rows
  reproduce `analysis.debt_policy_bound` and
  `stats.debt_credit_curve.spread_pct × 100` exactly
  (`temp_scripts/verify_valuation_debt_2026-12-06.py`).
- **Verified 2026-12-06 / 07, the month-end stride — the LOOKBACK
  design, superseded the same day**: the zone-entry statistics it
  verified (164,213 snapshot rows, four byte-identical runs, a planted
  stray date flagged by the daily check and dropped by the next run,
  the month-end pick + ◀ / ▶ + the rule-row expansion driven in the
  browser with 0 console errors) were REMOVED when the run history
  became a forecast made on a history date (below); the scripts that
  proved it stay under `temp_scripts/` as the record.
- **Verified 2026-12-07, the UNDERLYING dim** (first measured on the
  lookback design): an independent numpy recomputation matches every
  month end of five curves on BOTH targets (the stock chain and the
  debt raw yields rebuilt from the source tables); the KG carries the
  `for_target` edge. The first underlying run's industry rows were
  CORRUPTED by a missing pool_size filter in the industry view (the
  join fanned the curve grid ~3.3×) — purged and rebuilt; the view now
  filters `pool_size = 3` ('all').
- **Verified 2026-12-07, the DATED FORECAST RUNS**: the migration
  emptied the table (950,332 lookback rows → 0; 11 columns dropped,
  `side` nullable, the new PK); a UI-triggered `analysis.valuation
  --codes important` run (Orchestration step Run → spawned 10:33:34,
  normal exit) wrote 597,456 run rows in 73 s (index 32,240 / etf
  26,024 / stock 195,208 / industry 66,832 / spread_treasury 112,880 /
  spread_policy 164,272), `[cudf fallback]` mix unchanged; window mix
  empty 9,560 (every one under 21 rows) / live 253,678 / complete
  334,218; a second UI-triggered run (incremental, every row via upsert)
  rewrote the same 597,456 rows byte-identically (per-sec_type md5 + full
  row dumps); an independent numpy recomputation matches every run of
  five curves on both targets (664 rows each — index 000001's Nov 30 run
  is EMPTY at 4 / 252 rows, Oct 30 live, 2021-Dec-31 complete through 3y
  with 5y live); the daily check 0 rows — its stray-date arm became a
  pooled fold (the first rewrite, an anti-join, was planned as a merge
  anti join on sec_type alone: 504 s for the view on an idle replica,
  946M join-filter evaluations; now ~6.5 s on the primary AND the
  replica, a planted stray row reported exactly once on both) and its
  no-run arm is a LEFT JOIN again (an inner join had made `e.code IS
  NULL` unreachable — a curve whose runs are hidden is reported again
  on both connections,
  `temp_scripts/prove_final_stray_arm_2026-12-07.py` +
  `prove_no_run_arm_valuation_check_2026-12-07.py`). In the page: the
  payload check
  (`temp_scripts/ui_valuation_payload_check_forecast_2026-12-07.js`)
  holds on index / etf / stock / industry / both debt types and a
  missing code (no lookback key survives, `min_rows` 21, the newest
  run EMPTY everywhere, one row per date × horizon); the latest /
  Oct-30 / Apr-30 / 2021-Dec-31 runs, the Curve / Underlying pick and
  the rule-row details were driven in the browser with 0 console errors;
  `tsc` clean.
- **Verified 2026-12-07, the EQUITY-BOND PREMIUM pair** (user-directed
  "study Equity-Bond Premium (股债性价比) … to debt and reversely
  non-debt as new metrics after pe ratio (non debt) and spread vs policy
  (debt), to new valuation rules, ensure that added to daily service in
  signal and evaluate via history run for performance"): the label rows
  4 + 5 applied to the live DB and all three mirrors agree
  (`temp_scripts/apply_erp_labels_2026-12-07.py` → check_label_dim OK);
  a UI-triggered history run (`python -m analysis.valuation --codes
  important` through /api/monitor/stream/run, force only bypassing the
  freq auto-skip — VRAM-gate exit 11 twice before the run landed;
  `monitor.service_audit` 15:30→15:37 UTC normal exit) first-filled
  type 4 (752k substrate rows: index 80,423 / etf / stock 487,463 /
  industry 168,295) and type 5 (416,159 rows) and wrote 1,402,664 run
  rows + 15 general rule rows in 461 s; the per-target change unit is
  live (`curve:bp` + `underlying:pct` on the equity metric, bp/bp on
  debt — the API's measureUnit is target-aware); the MIRROR IDENTITY
  holds: cgb_10y's bond-equity premium is the exact negative of 000001's
  equity-bond premium (−526.34824 vs +526.34824 bp = 100/14.66 − 1.5578,
  2026-12-03); the daily check runs 0 findings with both new arms
  (the type-4 arm is SCOPE-DRIVEN — the naive pe ⋈ treasury join planned
  as a full hash and cost ~45 s; the ~900-code scope list first keeps
  the arm at ~2 s; the type-5 arm fires on an EMPTY target via the IS
  NULL form), `temp_scripts/study_erp_performance_2026-12-07.py` is the
  measurement the rule documents carry: cheap (HIGH-premium) entries
  see a deeper forward LOW than expensive entries in ~97% / ~98% / ~99% /
  ~95% of 381 securities at 1y/2y/3y/5y and the expensive side's forward
  high wins ~69% / ~79% / ~91% / 100%; on the reverse premium the
  expensive side's forward high exceeded the cheap side's in 100% of
  239 series at 1y and 2y (the cheap side's forward low deeper in ~78% /
  ~90%; no 3y two-sided matured entries yet — the 404-row rank warm-up).
  In the page: the pick strip shows the new type after PE ratio (index
  scope), the rule row reads CHEAP high end / EXPENSIVE low end with the
  bp curve, the chart's % read at the 43% rank with the freshness line
  "last row 2026-12-03 · source 2026-12-03 · up to date", the newest
  month-end run EMPTY at 3 / 21 rows (the premium curve ends at the
  treasury leg's 12-03 frontier — one row behind the PE curve's 12-04).
- **Verified in the browser 2026-12-06** (Vite 5173 → Express 3001):
  every scope lands on its curve — index (上证指数 PE 2020-01 →
  2026-12-04, 1,665 points, no gap: the apparent gap in a viewport
  capture is the chart continuing below the fold), etf, stock, industry
  ("last row … · source … · up to date"); the debt scope's tenor row +
  both spread types (`cgb_long` lands on "Spread vs policy" +42.1 bp;
  its "Spread vs treasury" reads "no source data on record — nothing to
  compute" with NO run button; the pick carried from cgb to `mtn_aaa`
  stays on the treasury spread, +41.0 bp); the rule expansion; light +
  dark; the Ask-AI modal's context (opened, no question sent). **The
  ad-hoc run end to end**: stock 301638 (outside the important scope, no
  row) → "no valuation rows yet · source through 2026-12-04" + Build →
  `python -m analysis.valuation --sec-type stock --code 301638` (the
  pipeline logged `--code 301638 is the stored stock key 301638.SZ`,
  250 rows upserted in 0.7 s) → the page refetched to "PE 95.81
  (2026-12-04) · up to date"; `monitor.service_audit` row 12:44:13 →
  12:44:15Z normal exit; `logs/<date>/analysis.valuation.log` +
  `server_cluster.analyzer.log` clean (`temp_scripts/
  verify_valuation_adhoc_run_2026-12-06.py`). The Express dev server's
  stdout is the `npm run dev` terminal (no log file) — a page-level
  error surfaces as the panel's Alert.

## 5b. Trends & Regimes — the day signal meta, IMPORTED (2026-12-14;
renamed from "Metadata" 2026-12-16)

`/analysis/signals/trend-regimes` (`Signals/TrendRegimes/`), user-directed "in
analysis signal add a new card metadata, which is to describe the day
signal meta ... both have existing data in DB, import them as the
underlying to display, no duplicate computation, but need to write rules
(reference valuation rules)". The § 0 stack over the day CONTEXT the
signal rule cells split on: trend-regime TYPE pick (Trend Regimes = the
price trend + the market regime; MA-Chain Alignment = the five-leg
moving-average chain) → the RULES above → ONE DAY-STATE LANE PER RULE →
the same-state runs below.

- **Imported, never recomputed.** There is NO substrate table and the
  tier computes nothing: the API reads the owning pipelines' stores
  through sql views — `analysis.trend_days.trend` (the trend state
  alone), `stats.market_regimes.regime` (evidence vol_z / amt_z),
  `analysis.mov_ave_spreads_detail.alignment_state` (evidence the 0..5
  score; NULL = the store's no-verdict row, drawn transparent). The
  pipeline writes only the rule DOCUMENTS.
- **A trend-regime rule = (trend_regime_type, trend_regime_sub_type)**, label
  domains `trend_regime_type` (0 trend_regimes, 1 ma_chain_alignment) and
  `trend_regime_sub_type` (0 trend, 1 regime, 2 alignment) in the three
  mirrors; table `analysis_signals.trend_regimes_rules` (PK code, sec_type,
  trend_regime_type, trend_regime_sub_type; GENERAL rows `code = '*'`, the
  valuation-rule shape — meaning / underlying / reading / evaluation /
  note; params always `{}`); pipeline `analysis.analysis_signals.trend_regimes`
  (`analysis.analysis_signals.trend_regimes/` — `rules.py` holds the three
  pydantic documents, GPU-less via `bootstrap_runtime(require_gpu=False)`,
  a full idempotent rewrite each run so `--force` changes nothing;
  `analysis_daily` step 30 after `builds_daily`). Eleven general rows:
  index / etf / stock × 3 + industry × 2 (`analysis.trend_days` holds no
  industry rows). Population went through the Monitor page's ▸ Run (the
  service-run-trigger path): `monitor.service_audit` 10:23:35 → 10:23:40
  normal exit.
- **API**: `GET /api/analysis/signals/trend-regimes/rules?sec_type&code` and
  `/series?sec_type&code&trend_regime_type` — services
  `api/services/analysis/signals/trend-regimes/` (`_key.ts` reuses
  `valuationCodeForms` — a stock is keyed WITH its suffix in all three
  stores; `days.ts` = one reader per sub type + the pure folds
  `stateRuns` (newest first) / `stateShares` / `latestState`; `rules.ts`,
  `series.ts`), views `sql_views/data_viz/api/services/analysis/signals/
  trend-regimes/`, client `api-client/analysis-signals-trend-regimes.ts`,
  route `routes/analysis/trend-regimes.ts`.
- **UI**: `index.tsx` (the nav kit over the MA-Spread universe endpoints —
  the alignment rule's own store; the PAGE owns the type pick, so it
  follows the user across codes while the picked type keeps a series),
  `TrendRegimesPanel`, `TrendRegimesRulesPanel` + `trendRegimesRuleDetails` (the
  `ExpandedTable` grammar: Sub type / States / Underlying / Params /
  Evidence / Entry), `TrendRegimesChart` + `trendRegimesChartOption` (one
  ECharts instance per lane: the evidence lines over a heatmap STATE
  STRIP, one cell per day; the first lane carries the only slider, the
  footer lanes ride `useChartSync`), `TrendRegimesHistoryPanel` (the state
  runs), `trendRegimesMeta`, `TrendRegimesStateChip` (the shared `TrendChip`
  through its new optional `accent` / `shadeAlpha` props), and the
  shared `YearPager` + `useYearPage` (extracted from the page's own
  copy — the Valuation / Risks charts still carry theirs).
- **Traps met in the browser pass (all fixed the same day)**: (1) a
  heatmap series THROWS `Heatmap must use with visualMap` in dev and, with
  no error boundary, unmounts the whole app — give the strip a hidden,
  unmapped `visualMap` (a cell's own `itemStyle.color` wins over the
  mapping) and a numeric value dim (a NaN value dim skips the cell);
  (2) `BaseChart` floors a chart at 200px — pass `minHeight` beside
  `height` for a shorter lane (a strip-only lane is 120px); (3) a pick
  that must survive a code change cannot live in a panel keyed by the
  code — lift it to the page; (4) stacked analysis lanes sync through
  `@/analysis/pages/shared/useChartSync` (dataZoom broadcast + hover
  crosshair) — `useZoomBroadcast` alone leaves the sibling lanes without
  a crosshair; (5) several edits to ONE module inside a single watcher
  debounce can leave Vite serving a STALE transform (the calls without
  the helper — every page blank): check the served module / touch the
  file before blaming the code; (6) the shared `EChart`'s `onEvents`
  cleanup now skips a disposed instance (it warned on every unmount).
- **Known store facts** (read, not fixed): a stock's / industry's
  alignment state exists only since 2026-11-09 (≈24 rows; the earlier
  rows are the NULL state), `trend_days` covers 355 stocks (the
  important scope) while `market_regimes` covers 5,664, and the stock
  classification tree lists some stocks twice inside one industry (the
  shared nav's L3 collector now de-duplicates; the tree itself still
  carries the rows).
- **THE DURATION AUDIT** (2026-12-16, user-directed "do stats audit …
  study mean and std and 2 std how long a rise or fall trend would end
  … update (you design the UI viz) in metadata chart"): each state's
  run-length statistics, folded at READ TIME by the API off the same
  imported day rows (the tier stays import-only — no storage; study
  `temp_scripts/metadata_duration_audit_study_2026-12-16.py`). The
  reference population = the COMPLETED same-state runs inside the
  trailing five years of the series' newest row (the 5y cap;
  MAX_LOOKBACK_DAYS); the live run (the one holding the newest row)
  and the window's truncated first run stay out of it; NULL states are
  no state; std is ddof 1; the top-20% cutoff is the empirical q80 and
  the flag needs ≥ 5 reference runs. Per state: n / mean / σ / median /
  p80 + the live run's length, percentile (share of completed runs
  strictly shorter) and top-20% flag; every run carries its own pct /
  z / flag (a history run's reference leaves itself out). Payload:
  `TrendRegimesSeries.duration_audit` + `audit_window_days`, annotated
  `runs[]`, and the same audit on every `TrendRegimesRule` row; the rule
  documents gained the `run_duration_audit` / `run_top20` measures
  (a rules rewrite through the Monitor ▸ Run landed them). UI: the
  chart card's **duration-audit footer lane** — one row per state on a
  days axis (`buildTrendRegimesDurationOption` / `durationLaneHeight`), the
  past runs as dots over the ±1σ / ±2σ bands and mean line, the top-20%
  cutoff as a thin tick, the CURRENT run a labelled diamond
  (red-bordered in the longest fifth); its own days axis — joins NO
  useChartSync. Rules Evidence carries the current state's audit line +
  P-pct / ↟top20%; the history panel gained Pct / σ columns with the
  ↟ top-20% mark; the expansion gained the `duration audit` row + one
  `audit · <state>` row per state. TRAPS: markLine/markArea PAIR data
  with fractional category-index coordinates sits in `getOption()` but
  NEVER reaches the canvas (measured — setOption reproduces) → draw the
  bands/lines as ONE `custom` series of rects (the Macro bands idiom),
  and `params.data` is undefined in the data-differ's add pass — read
  the item by `params.dataIndex` off the closure's array. Verified:
  payload check `temp_scripts/ui_metadata_duration_payload_check_2026-12-16.js`
  (index 000001 / etf 510050 / stock 600519 bare+suffix identical / an
  unknown code clean; live-run stat ↔ runs[0], z identity, window
  floor, flag gating — PASS); dark + light screenshots
  `metadata_duration_ui_000001_{dark,regime_dark,regime_light,
  alignment_dark}.png`.
- **Verified**: the page-context payload check
  `temp_scripts/metadata_payload_check_2026-12-14.js` (index 000001, etf
  510050, stock 600519 bare AND `600519.SS` — identical, industry BANKS,
  an unknown index and industry — clean empty series; the four bad-param
  400s), dark + light screenshots `temp_scripts/metadata_*_2026-12-14.png`
  (hover crosshair across lanes, a slider drag moving both lanes, an
  expanded rule row).

## 6. The per-scope corrections checklist (reuse, then fix THESE)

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
      The money-flow swap applies on EVERY equity scope (the ma-spread
      step covers etf / index / stock).
- [ ] **A stock scope's CODE** — the nav's pick is BARE (`301638`); a
      table that keys stocks WITH their exchange suffix (`301638.SZ`)
      is read through the code's stored forms (`codeVariants` +
      `code = ANY(...)` in the API service; the pipeline normalizes a
      bare `--code`) — a bare `code = {{code}}` equality reads NOTHING
      for the whole scope while every index / debt view still works
      (the Valuation page's 2026-12-06 bug, § 5 "The code's stored
      forms"). A browser check of a SEARCHED stock is the only test
      that catches it.

Do NOT change per scope: the nav kit, the marker layer, the history
table, the ask buttons, the spinner/empty/error placements (the
ui-charts kit owns them), or the run scope (the page lists what its
data carries — never a code list, per the conventions skill's
"Run scope").

## 7. The shared kit — reuse, never re-hand-roll

- `shared/components/signal-code-trend/` — `SignalCodeTrendChart`
  (trend + markers + the date-click contract), `SignalHistoryPanel`,
  `SignalPopulationControls` (`SignalPopulationToggles`: the pick strip
  of every page; `countNoun` names what the counter counts — "event" by
  default, "rule" on Valuation; `signalTypeDisabled` disables an option
  with its reason as the tooltip — a flex-wrapper Tooltip per disabled
  button, the group's −1px seam and position classes unchanged),
  `SignalCrowdednessChart`, `SignalVolatilityChart`,
  `SignalMoneyFlowChart` (the four money-flow families' chart — one
  builder, a per-family spec: `shared/charts/moneyFlowSignalCurveOption`;
  the vocabulary + the enabled-pick helpers in the pure
  `signal-code-trend/moneyFlow.ts`).
- `shared/components/forecast-rule/` — THE FORECAST-RULE KIT (2026-12-14): `createForecastRuleFamily(config)` binds a family's vocabulary + canonical fetchers into the FOUR surfaces (`RulesPanel` / `CurvesChart` / `PerformancePanel` / `Panel` + `details`) both forecast pages render; `forecastMeta` (the shared formatters + snapshot reducers), `forecastRuleDetails` (the token-row expansion builder, parametrized by the family's sides token), `forecastCurvesOption` (`rightAxis: "absOnly" | "banded"`, the family's `zoneEdges`), `ForecastSideChip`, and the canonical row shapes (`types.ts`) the family fetchers map their payloads into — one implementation, two family configs (`Signals/Risks/risksFamily.tsx`, `Signals/Valuation/valuationFamily.tsx`).
- `shared/components/ExpandedTable.tsx` — the rules / history table
  grammar of every page (per-column header filters, the caller-owned
  expansion slot).
- `shared/components/key-value-table.tsx` — `KeyValueTable` +
  `MeaningLine`: the one-prose-sentence-over-a-spec-sheet shape of every
  rule's expansion.
- `components/AnalysisRunButton.tsx` — the per-security "Build / Update"
  run button of a page whose nightly scope is the important codes
  (Valuation; the conventions skill's "Run scope").
- `shared/charts/signalMarker.ts` — THE buy/sell triangle spec +
  `signalEventScatterSeries` (the one action-marker scatter layer;
  the REJECT cross-triangles and the no-action diamond live there).
- `shared/components/signal-action/` — the action chips.
- `shared/components/portfolio-signal/` — the portfolio rule/history
  panels (Hedge Pairs' surfaces).
- `ui/OhlcChart/` — the code-trend engine (`CodeTrendChart`, the
  class with the protected-hook API; extend through hooks, never
  convert).

## 8. Carry-over conventions (from the other skills, restated where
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

