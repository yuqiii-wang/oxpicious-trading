---
name: ui-reuse
description: The data_viz React UI's REUSE-FIRST rule — import and inherit existing components as much as possible, and when a component almost fits, inherit/extend it and ADD NEW PROPS instead of writing a near-copy. Use BEFORE writing ANY new UI piece under data_viz/src — a component, panel, table, form, button, chip, dialog, page section — whenever about to create a new .tsx component file, copy markup from a sibling page, or "just write a small" subcomponent; whenever a request says "add a new X panel/button/table/chip" or "make Y like Z page has" — even if the request never names a shared component. Chart internals (option builders, tooltips, chart chrome) additionally route through `ui-charts`.
---

# ui-reuse — import & inherit first, extend with new props, fork never

The shared kit is the product of every page that came before. A new UI piece
that re-derives what a shared component already renders pays three times:
the copy diverges (a fix to the shared one skips it), the theme tokens go
stale (hand-rolled colors miss the next retune), and the reader relearns a
control they already know. So the default is REUSE, the near-miss path is
EXTEND-BY-NEW-PROPS, and a fresh component file is the LAST resort.

## The reuse ladder — walk it in order, stop at the first rung that fits

1. **Search before you write.** Before any new component file, scan the
   three shared homes (the inventory below) for what renders this already —
   by name AND by role ("something that shows one row per rule with an
   expansion" is `ExpandedTable` even if nothing is literally named that).
   The two `components/` dirs and `shared/charts/` between them cover most
   surfaces: cards, tables, filters, chips, nav shells, pick strips, run
   buttons, date pickers, feeds, dialogs.
2. **Exact fit → import and compose.** Use the shared component as-is;
   compose it into the page; pass data. Never copy its JSX into the page.
3. **Almost fits → inherit/extend it and ADD NEW PROPS.** This is the
   user-directed default for the near miss (see "Extending a shared
   component" below): the component gains an optional prop with a
   backward-compatible default; every existing call site stays untouched.
   A tweaked near-copy of a shared component is a BUG, not a variation —
   the variation belongs in a prop.
4. **Page-specific composition lives in the page dir.** Arranging shared
   pieces into a page's own panel (fetch wiring, layout, pick state) is
   page code — keep it under the page's directory, built from shared parts.
5. **Promote to shared only when a second page needs it** — then MIGRATE
   the piece into `data_viz/src/shared/components/` (or a subdir) and
   re-point the first page; don't leave the original behind as a copy.
6. **Genuinely new component only when nothing extends** — and then build
   it ON the kit: charts on `BaseChart` + `baseChartOption` (`ui-charts`
   owns that), tables on `ExpandedTable`, chips on the signal-action
   styles, MUI theme for everything else.

## Extending a shared component — the new-prop rules

- **Optional prop + safe default.** `interface Props extends BaseProps {
  showLegend?: boolean }` with the default preserving today's behavior.
  Existing call sites must not need a single edit — grep them first
  (`grep -rn "<ComponentName" data_viz/src`) and make the default = what
  they all currently get.
- **Extend the Props interface; never widen a param into a union of
  behaviors with a positional flag.** A new named prop reads at the call
  site; a `boolean` second argument does not.
- **Shared component behavior changes are checked against ALL call
  sites** — run the grep, count them, and keep every existing render
  byte-identical under the default. The shared kit is load-bearing for
  every page that imports it.
- **Class-based engines extend through their hooks** — `CodeTrendChart`
  (`src/ui/OhlcChart/`) exposes a documented protected-hook API
  (`fetchSource`, `renderChart`, `renderHeaderActions`, …): subclass /
  hook into it, never convert it to a function component and never fork
  it. Same discipline anywhere a shared file declares its extension
  surface.
- **Chart components inherit `BaseChartProps`** (`interface Props extends
  BaseChartProps`) and render `<BaseChart>` — chrome, placeholders, theme,
  zoom preservation ride in (`ui-charts` is authoritative for everything
  inside the chart).

```tsx
// A near-miss: the shared strip lacks one slot. EXTEND, don't fork.
interface Props extends SignalPopulationTogglesProps {
  countNoun?: string;          // NEW: what the counter counts
}
export default function SignalPopulationToggles({
  countNoun = "event",         // default = today's behavior
  ...base }: Props) { ... }
```

## Where components live — check BOTH dirs (and charts)

Import specifiers: same dir → `./sibling`; anything else → the tsconfig
alias — `@/` (`src/`), `@shared/` (`shared/`), `@api/` (`api/`), never a
receding `../` chain (details in `oxpicious-dev-conventions`).

### `data_viz/src/shared/components/` — the current shared dir

| Piece | What it renders |
|---|---|
| `ChartCard` | MUI card chrome for one chart (title/subtitle/action; header hidden when all absent) |
| `ExpandedTable` | THE data table: sticky header, per-column filters, layered headers, caller-owned expansion slot |
| `key-value-table` | `KeyValueTable` + `MeaningLine` — the spec-sheet table of every rule's expansion |
| `OhlcModeToggle` | the shared Absolute \| % Change toggle (default %) |
| `signal-code-trend/` | the signals kit: `SignalCodeTrendChart`, `SignalRulesPanel`, `SignalHistoryPanel`, `SignalPopulationControls` (the pick strip), crowdedness/volatility charts, ask button, `ruleParams`/`ruleDetails` |
| `signal-action/` | `SignalActionChip` + the action-chip style helpers |
| `portfolio-signal/` | portfolio rule/history panels, pair-legs viz (Hedge Pairs' surfaces) |
| `sec-nav/` | `SecNavShell` + `useSecNav` — the analysis page shell (header/back/search/refresh + nav) |
| `sec-classification/` | classification nav kit (`SecClassificationNav`, `NavToggleGroup`, `ChipRow`, news classification) |
| `date-selector/` | `DateSelector`, `DateOrMonthField` (text field accepting date or month) |
| `date-events/` | `DateEventStrip` — horizontal date-event marker strip |
| `description/` | `DescriptionView` + `InfoMark` — docs-style body and info popovers |
| `post-feed/` | `PostCard`, `PostFeed`, `PostChip` — feed chrome behind News/AI-Q&A |
| `news/` | `NewsFeedPage`, `NewsPostCard`, `CommentThread`, pseudo-image panels |
| `time-slider/` | `TimeSlider` — dual-thumb index-based window slider (`time-slider-dev` skill) |
| `section-label/` | `SectionLabel` — sectioned panel's title row with InfoMark |
| `kg-table-scope/` | nested tick-select over KG tables |
| `LogViewerDialog` | near-fullscreen one-run log tail with filter + auto-scroll |
| `CodeView` | monospace code block with copy + SQL highlighting |
| `ValueFilterSelect` | toolbar dropdown filtering rows by a closed vocabulary |
| `period-grid` | shared period-column CSS grid (period 5…1260 rows align) |

### `data_viz/src/components/` — the older shared dir (still canonical for these)

| Piece | What it renders |
|---|---|
| `AnalysisRunButton` | the per-security "Build / Update" run button (run-analysis whitelist) |
| `RefreshButton` | icon button bypassing the frontend LRU cache |
| `CodeSearchBar` | exact-code search bar with clear chip |
| `CodeTrendExpansionChart` | the closeable daily-trend expansion under a clicked row (stocks: `StockOhlcExpansionChart` config over it) |
| `CompositionPieChart` | 2-layer holdings-composition pie |
| `DateRangeControls` | date-range picker + preset chips (global store) |
| `Header*FilterMenu` trio | the table column-header filter types (date/tick/numeric) behind `ExpandedTable` |
| `LinkedEtfsFeedersTable` | index→ETF→feeder expansion table |
| `SecHoldersTable` / `SecIssuerPanel` | who-holds / who-issues panels |
| `SnapshotControls` | underlying selector + snapshot-date picker |
| `StatTable` | compact stat table (options snapshots) |
| `TopAppBar` | top app bar (title, nav tabs, theme toggle) |

### `data_viz/src/shared/charts/` — the chart kit (`ui-charts` authoritative)

`EChart` (engine), `base-chart/` (`BaseChart`, `baseChartOption`,
`commonTooltip`, `useChartThemeMode`, `useChartData`), and the
cross-chart helpers (`signalMarker`, `tooltipSync`, `regimeBands`,
`trendBands`, `CodeTrendTooltip`, …). Any chart work — new chart, option
builder, tooltip, colors — follows `ui-charts`; this skill only says
DON'T hand-roll what those layers own.

## Never

- **Never fork a near-copy** — a new file that is a shared component plus
  three changed lines. The three lines are a prop on the shared one.
- **Never copy shared JSX into a page** "to tweak it locally" — extend via
  props (rung 3), or wrap-and-compose (rung 4).
- **Never hand-roll** spinner/empty/error chart states, option preambles,
  theme reads, buy/sell chips, table chrome, or MUI palette hexes — the
  layers above own them (`ui-charts`, `signal-action`, `ExpandedTable`,
  `@/theme`).
- **Never accept a `themeMode` prop / hardcode light-dark** — resolve via
  `useChartThemeMode()` in components, `mode: ThemeMode` params in pure
  builders (`ui-charts`' theme rule).

## Worked example — a "new" panel that is actually a composition

Request: "add a per-security forecast history table under the debt
curve chart". Ladder: `ExpandedTable` renders the rows (rung 2 — exact
fit for the grid + filters); the forecast chip is `signal-action` style
(rung 2); the month-end pick is an MUI `Select` inside the panel header
(rung 4 — page composition); IF the debt rows need a column no other
page passes, that is a new prop on the existing panel shape or a page-local
column config — never a second table component. What is genuinely new:
only the page dir's panel that wires the fetch and lays the pieces out.

## Verification reminder

Any component you extend or compose is verified like any `data_viz`
change: exercise the page in the browser (Vite 5173 → Express 3001), check
the Express stdout, `npm run check` + `npx eslint <changed files>`
(`oxpicious-dev-conventions` Verification section; the `ui-test` skill
carries the tiers). An extension must show zero visual change at every
existing call site under its defaults — flip the new prop only where the
new page passes it.
