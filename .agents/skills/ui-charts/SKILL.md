---
name: ui-charts
description: Conventions for building and editing chart components in the data_viz React UI — every chart inherits the shared base-chart kit (BaseChart for props/chrome/states, baseChartOption for the style preamble, useChartThemeMode for theme). Use whenever writing, editing, or reviewing ANY chart component, ECharts option builder, chart tooltip, or chart styling under data_viz/src — candles, lines, pies, heatmaps, event strips — even if the request only says "add a chart", "fix chart colors", or "make this plot dark-mode aware".
---

# data_viz chart conventions

Every chart renders through one four-layer stack. Never hand-roll what a
layer below already owns.

## Where shared UI components live

Check these BEFORE writing any new UI piece — reuse or extend, never
duplicate:

- `data_viz/src/shared/charts/` — the chart kit: `EChart.tsx` engine
  wrapper, `base-chart/` (BaseChart, baseChartOption, useChartThemeMode,
  useChartData — see the stack below), and cross-chart helpers
  (`signalMarker`, `tooltipSync`, `regimeBands`, `streakBands`,
  `trendBands`, `CodeTrendTooltip`, `crowdednessCurveOption`).
- `data_viz/src/shared/components/` — shared non-chart UI: `ChartCard`,
  news cards, signal-action chips, date-event strips, AI-ask, .... New
  shared pieces go here (or a subdir) when more than one page needs them
  (`oxpicious-dev-conventions`: migrate, don't copy).
- `data_viz/src/components/` — older shared components (charts, filters,
  tables, buttons). Still the canonical home for some; check BOTH dirs
  before writing anything new.
- `data_viz/src/theme/` — the unified COLOR SCHEME source of truth:
  `colors.css` (every token, single place to retune), `chart-palette.ts`
  (runtime resolvers: `axisColors`, `legendColors`,
  `commonLegend`/`commonTooltip`/`commonGrid`/`commonDataZoom`, series
  palettes, tooltip-card tokens), `group-colors.ts`, `mui-theme.ts`.

## The stack

1. `EChart` — `data_viz/src/shared/charts/EChart.tsx`. The engine wrapper:
   init/dispose, ResizeObserver auto-resize, dataZoom-viewport preservation
   across `notMerge` rebuilds, `group` connect, `onReady/onEvents/
   onCanvasClick`. Never call `echarts.init` directly and never edit this
   file casually — its zoom-preservation logic is load-bearing.
2. `ChartCard` — `data_viz/src/shared/components/ChartCard.tsx`. MUI card chrome
   (title/subtitle/action, all optional — header hidden when all absent).
3. **base-chart kit** — `data_viz/src/shared/charts/base-chart/`. The layer
   every chart component inherits:
   - `<BaseChart>` — card chrome (`variant="card"`, default) or bare body
     (`variant="bare"`, for charts embedded in an outer card/layout) +
     the unified async placeholders (loading spinner / error Alert /
     emptyText caption; precedence error → spinner/empty when no option →
     EChart with a small corner spinner while `loading` refreshes) + the
     EChart passthroughs (`height`, `minHeight`, `group`, `onReady`,
     `onEvents`, `onCanvasClick`). In-card controls go in `children` —
     rendered in EVERY state.
   - `baseChartOption(mode, overrides)` — the shared option preamble:
     `{ backgroundColor: "transparent", animation: false,
     legend: commonLegend(mode), tooltip: commonTooltip(mode),
     grid: commonGrid(), ...overrides }`. A fragment key set to `null` is
     omitted (`legend: null` for single-series charts, `grid: null` for
     pies); `grid` also accepts an array for multi-grid stacked panels;
     every other EChartsOption key spreads last. Partial `legend`/`tooltip`
     overrides MERGE over the themed fragments (`textStyle` one level deep),
     so `legend: { data: [...] }` inherits the unified legend colors instead
     of falling back to ECharts' `#333` defaults — invisible on the dark
     background (the Volatility page's legends were the reported case).
   - `commonTooltip(mode, extra)` — themed axis-trigger cross-snap tooltip
     (tooltip-card colors from `theme/chart-palette`). Override
     `trigger`/`axisPointer`/`formatter` through `extra` instead of
     re-declaring color blocks; use `{ trigger: "item", axisPointer:
     undefined }` for pies/walls/scatter-item tooltips.
   - `emptyChartOption(mode, text)` — centered "[No data]"-style option,
     for charts that render an option in every state.
   - `useChartThemeMode()` — the ONLY way a chart component resolves
     light/dark. Reactive from the zustand store.
   - `useChartData(fetcher, deps)` — `{ data, loading, error, refresh }`
     fetch lifecycle with stale-response cancellation. The fetcher's
     identity is NOT a dependency (inline arrows are fine).
4. Chart components + their pure `*Option.ts` builders
   (`chartOption/` subdir or sibling `*Option.ts`), colocated with their
   feature/page.

## Rules

### Imports

Alias-absolute or same-directory relative only — never recede `../`
chains (`../../`, `../../../`). Same dir → `./myTrendOption`; anything
else → the tsconfig alias: `@/` (`src/`), `@shared/` (`shared/`),
`@api/` (`api/`), extension-less. Both runtimes resolve the aliases
already (Vite via `vite-tsconfig-paths`, the Express API via tsx), so
cross-tree imports never need to climb — a chain breaks on the first
file move and hides where the code lives. New/edited import lines follow
the rule; don't sweep-migrate old files (authoritative: the imports
bullet in `oxpicious-dev-conventions` "React UI (`data_viz/`)").

### Theme — single source of truth

- Never accept a `themeMode` prop, never pass one at call sites, and never
  read `useStore.getState().themeMode` in a builder — that read is
  non-reactive, so the chart keeps stale colors after a theme toggle until
  some other dependency changes. This was a real bug class (smile option,
  shared-skew, convergence, Market Interest Wall) — the fix was threading
  the hook value through.
- Component: `const themeMode = useChartThemeMode();`
- Pure builder: take `mode: ThemeMode`
  (`import type { ThemeMode } from "@/store/filters"`). Never a literal
  `"light" | "dark"` union.

### New chart component

- `interface Props extends BaseChartProps { ...data props }` and render
  `<BaseChart>`. Pass `option={null}` while there is nothing to plot — the
  base renders the placeholders. Compose error strings in the component
  (e.g. `` `Failed to load X: ${error}` ``) and pass via `error`.
- Simple fetch → `useChartData`. KEEP a custom effect when it has an
  open-guard (`if (!open || !code) return`), side-effect callbacks
  (`onLoadingChange`), parallel multi-fetch (`Promise.all`), post-fetch
  state resets, or poll/silent-refresh semantics.
- Rich tooltips render React elements into ECharts formatters via
  `renderReactElement` + `tooltipComponents` from
  `data_viz/src/lib/react-tooltip-renderer.ts`, styled with
  `TOOLTIP_CARD_STYLE` tokens — not ad-hoc HTML strings.

### Data access — no inline SQL in TS

ALL DB SQL lives in SQL files, never inline in service/route/component
code. Charts fetch through `data_viz/api` services, and those services:

- render reads from `database/sql_views/` SELECT templates via
  `renderSqlView` / `querySqlView` (`data_viz/api/lib/sql-views.ts`);
  a new or changed query means a new `.sql` template (its directory
  mirrors the service file's path), not a longer inline string;
- run parameterized writes through `sql-writes.service.ts` from
  `database/sql_writes/` action files
  (`<app>/<layer>/<table>/<action>.sql`);
- never map or decode values with `CASE` / `CASE WHEN` in a SELECT —
  decoding comes from the label index: pass
  `sqlFrag(labelDecodeSql(domain, col))` (from
  `data_viz/api/services/label-codes.ts`) as the template's
  decode-slot fragment arg. A missing label is fixed in SQL — add the
  row to its domain's INSERT file under
  `database/sql/static/label_dim/` (plus the Python/TS mirrors per
  `db-smallint-type-codes`), never a CASE map in the query.

Layout and slot conventions: `database/sql_views/README.md`. The
component side keeps only arg names and row mapping — same SQL-first
rule as the Python pipelines (`oxpicious-dev-conventions`).

### Option builders

- Pure `.ts` files returning COMPLETE options. `EChart` applies
  `notMerge: true` — a partial option leaves stale series on the canvas
  (toggles that remove series would never remove them).
- Start from `baseChartOption(mode, {...})`; keep chart-specific
  grid/legend/tooltip overrides explicit; no legend → `legend: null`.
- Legend overrides carry LAYOUT keys only (`data`, `top`/`left`/`right`,
  `type`, `orient`, `itemWidth`/`itemHeight`/`itemGap`, `icon`, and
  `fontSize` via `textStyle: { fontSize }`) — never re-declare
  `textStyle.color`, `inactiveColor`, `pageIconColor` or `pageTextStyle`:
  the unified legend scheme (`legendColors(mode)` → the
  `--chart-legend-*` tokens in colors.css; dark-mode legend text is
  deliberately brighter than the axis text) rides in through the
  `baseChartOption` merge.
- Keep option-memo inputs identity-stable: module-level
  `const NO_EPISODES: X[] = []` defaults for optional array props. A fresh
  `[]` per render dirties the memo and forces a full notMerge rebuild —
  measured ~1 s on the 1700-candle OHLC chart.
- A segment that must FLOAT between two non-zero levels (a waterfall step
  from the open gap to the day) is not a stacked bar: ECharts stacks
  positive and negative values from zero separately, so a
  `[transparent below | value | transparent above]` stack lands the
  visible part on the wrong side of zero (2026-12-06, the Macro size-band
  chart). Draw it as a `type: "custom"` rect between the `api.coord` of
  its two levels — the options-trend bands' idiom
  (`dataviz/features/options/options-trend/bandsOption.ts`,
  `analysis/pages/Macro/chartOption/bandsOption.ts`).
- Colors come from `@/theme/chart-palette` (CSS-var tokens,
  `axisColors`/`legendColors`, MUTED_PALETTE, GROUP_MAJOR_COLORS, expiry
  gradients) — never hard-code hex.

### Don't restructure these

- Cross-chart sync: `echarts.connect` groups (pass `group` through
  BaseChart), `useDataZoomSync`, manual showTip/hideTip — keep whichever
  mechanism the page already uses.
- `CodeTrendChart` (`src/ui/OhlcChart/CodeTrendChart.tsx`) is a
  class with a
  documented protected-hook inheritance API (`fetchSource`,
  `renderChart`, `renderHeaderActions`, ...). Extend it through those
  hooks; do not convert it to a function component or force BaseChart into
  it — it inherits base styles through OhlcChart. Both it and
  OhlcChart live in `src/ui/OhlcChart/` (import through
  its index.ts).
- Financial semantics (indicator math, streak/signal/margin scoring) is
  sacred — chart plumbing changes only.

## Example

```tsx
// src/analysis/pages/MyFeature/MyTrendChart.tsx
import { useMemo } from "react";
import {
  BaseChart,
  useChartThemeMode,
  useChartData,
} from "@/shared/charts/base-chart";
import type { BaseChartProps } from "@/shared/charts/base-chart";
import { buildMyTrendOption } from "./myTrendOption";

interface Props extends BaseChartProps {
  code: string;
}

export default function MyTrendChart({ code, ...base }: Props) {
  const themeMode = useChartThemeMode();
  const { data, loading, error } = useChartData(
    () => fetchMyRows(code),
    [code],
  );
  const option = useMemo(
    () => (data && data.length > 0 ? buildMyTrendOption(data, themeMode) : null),
    [data, themeMode],
  );
  return (
    <BaseChart
      title="My Trend"
      subtitle={`${data?.length ?? 0} bars`}
      loading={loading}
      error={error ? `Failed to load my rows: ${error}` : null}
      option={option}
      emptyText="No rows for this code"
      height={320}
      {...base}
    />
  );
}
```

```ts
// src/analysis/pages/MyFeature/myTrendOption.ts
import type { EChartsOption } from "echarts";
import type { ThemeMode } from "@/store/filters";
import { baseChartOption, commonTooltip } from "@/shared/charts/base-chart";
import { axisColors, commonDataZoom, commonGrid } from "@/theme/chart-palette";

export function buildMyTrendOption(
  rows: MyRow[],
  mode: ThemeMode,
): EChartsOption {
  const c = axisColors(mode);
  return baseChartOption(mode, {
    grid: commonGrid({ bottom: 50 }),
    dataZoom: commonDataZoom(),
    tooltip: commonTooltip(mode, { /* per-chart formatter */ }),
    xAxis: {
      type: "category",
      data: rows.map((r) => r.date),
      axisLine: { lineStyle: { color: c.axisLineColor } },
      axisLabel: { color: c.textColor, fontSize: 9 },
    },
    yAxis: { type: "value", axisLabel: { color: c.textColor, fontSize: 9 } },
    series: [{ type: "line", name: "Close", data: rows.map((r) => r.close) }],
  });
}
```

## Run scope — all indices for development, the 10 named indices for TEST only (MANDATORY)

Short form of the "Run scope" section in `oxpicious-dev-conventions`
(that skill is authoritative; user-directed 2026-11-29). Development /
nightly = ALL indices (and industries; etf and stocks only when
explicitly said): every pipeline builds the sec_type's full universe by
default. The 10 named indices (000001, 931743, 931160, 931071, 000015,
930708, 931994, 931594, 000683, 000991) are the TEST scope only —
`--codes test`, test runs only, never a nightly / orchestrated scope.
The scope is ALWAYS a passed argument (`_common.code_scope.CodeScope`:
no `--codes` = all, `--codes test`, or explicit codes) — never hardcoded
to UI, py or sql (no code list in a pipeline / config / SQL view /
check / tier file / page).

## Verify

- `cd data_viz && npm run check` and `npx eslint <changed files>` — zero
  NEW errors versus the pre-existing baseline set.
- Visual check at the Vite dev server (http://localhost:5173): render the
  page AND toggle light/dark. A chart that keeps old colors after the
  toggle means a non-reactive theme read crept in — fix it before done.
