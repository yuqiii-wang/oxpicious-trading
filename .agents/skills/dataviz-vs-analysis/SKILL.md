---
name: dataviz-vs-analysis
description: Which data_viz frontend a piece of data or UI belongs to — the DataViz app (src/dataviz, /dataviz/* routes, market data from stats.*) vs the Analysis app (src/analysis, /analysis/* routes, computed data from analysis.*) — and the full stack that splits with them (API routes area, service dir, api-client module, sql_views path). Use BEFORE adding any page, panel, endpoint, service function or sql view under data_viz/ — whenever deciding "where does this surface live", creating an endpoint for analysis-built tables, mirroring a panel from one app to the other, or touching routes/options vs routes/analysis, services/market vs services/analysis, api-client/options vs api-client/analysis-*.
---

# dataviz-vs-analysis — two frontends, one schema split

`data_viz/` serves TWO single-page apps from one Express API. They share the
shared kit (`src/shared/`, `src/components/`, `src/lib/`, `src/theme/`, the
`store`), but each app owns a page tree, an API area, an api-client area and
a sql_views area — and the DATA SCHEMA decides which app a surface belongs
to (user-directed 2026-12-09: "if data is built in analysis, do not need to
show in data viz … in py and sql should be analysis not stats").

## The split at a glance

| | **DataViz app** | **Analysis app** |
|---|---|---|
| URL prefix | `/dataviz/*` | `/analysis/*` |
| Pages | `src/dataviz/pages/` (+ `src/dataviz/features/<topic>/` panels) | `src/analysis/pages/<Page>/` (page dirs own their panels) |
| Data it shows | **built market data — `stats.*`** (raw bars, OI, quotes, margins, …) | **computed analysis — `analysis.*`** (signals, vol index, walls/GEX, valuation, debt analytics, …) |
| API routes | `api/routes/<topic>.ts` (e.g. `options.ts` → `/api/szse-options/*`) | `api/routes/analysis/*.ts` → `/api/analysis/*` (composed by `index.ts`) |
| API services | `api/services/market/`, `api/services/sec/`, … | `api/services/analysis/` (barrel `index.ts`) |
| api-client | `src/lib/api-client/options.ts` and friends | `src/lib/api-client/analysis-<topic>.ts` |
| sql views | `database/sql_views/data_viz/api/services/<area>/…` (mirrors the service file's path) | `database/sql_views/data_viz/api/services/analysis/…` |
| Built by | `builds.*` / `downloads.*` pipelines → `stats.*` | `analysis.*` pipelines → `analysis.*` |

## The rule

**A surface lives in the app whose schema its data is built into.** A panel
over `analysis.*` tables goes to the Analysis app (its route, service,
client and sql view under the `analysis` areas); a panel over `stats.*`
tables goes to the DataViz app. When a table is built by an `analysis.*`
pipeline, its UI does NOT need to appear in the DataViz app — do not mirror
it there.

- Python + SQL follow the same line automatically: an analysis pipeline
  (`analysis/<module>/`) writes `analysis.*` tables; its fetch sql views
  live under `database/sql_views/analysis/<module>/…`.
- Mixed panels read BOTH schemas (e.g. the options pages read
  `stats.options_terms` chains through `/api/szse-options/*` AND
  `analysis.options_*` through `/api/analysis/options/*`) — split the
  endpoints by schema, never route `analysis.*` reads through a market
  (stats-side) endpoint.

## Precedent — the options statistical guide (2026-12-09)

The VIX-guide / walls-GEX tables (`analysis.options_vol_index_stats`,
`analysis.options_strike_oi_gex`, `analysis.options_wall_gex_stats`) were
first exposed on the DataViz Options page under `/api/szse-options/*`, then
MOVED per this rule:

- Endpoints → `api/routes/analysis/options.ts`
  (`/api/analysis/options/vol-index-stats`, `/wall-gex-stats`,
  `/strike-profile`), service `api/services/analysis/options.service.ts`
  (exported via the `services/analysis/index.ts` barrel), sql views
  `database/sql_views/data_viz/api/services/analysis/options/*.sql`.
- Client → `src/lib/api-client/analysis-options.ts`.
- Panels → `src/analysis/pages/OptionsAnalysis/wall-gex/` (page-owned
  composition per `ui-reuse` rung 4; promoted to `src/shared/` only when a
  second page needs them).
- The DataViz Options page reverted to its pre-guide state; the shared
  `VolIndexPanel` (dataviz feature, reused by the Analysis page) gained a
  `showGuide` prop — default false = the DataViz behavior, the Analysis
  page passes it. **Prop-gating is the pattern for a shared component that
  shows analysis-built extras: default keeps every existing call site
  byte-identical, the Analysis call site opts in.**

## Shared kit — the one exception to the split

Both apps render from the same shared layers: `src/shared/` (sec-nav shell,
BaseChart, tables, chips), `src/components/`, `src/lib/` (api-client,
options-stats, iv), `src/theme/`. An Analysis page MAY import a DataViz
feature panel (the Analysis Options page reuses the dataviz
VolIndexPanel / MarketInterestWallPanel / SharedSkewPanel /
OptionsTrendPanel) — the component stays where it is; app-specific
behavior is a prop, never a fork (`ui-reuse`). What may NOT cross: an
endpoint/client/sql view for `analysis.*` data living under the market
(stats-side) areas, or vice versa.

## Checklists

Adding a panel for an existing analysis table → Analysis app: sql view
under `…/services/analysis/<topic>/`, service fn in
`api/services/analysis/` (+ barrel export), route in
`api/routes/analysis/<topic>.ts` (+ `index.ts` import/use + header doc),
fetcher in `src/lib/api-client/analysis-<topic>.ts` (+ `index.ts`
re-export), panel under `src/analysis/pages/<Page>/`, verify per `ui-test`
from the `/analysis/*` page.

Moving a surface between apps (this rule applied late) → move ALL six
layers together (sql view, service, route, client, component dir, page
wiring), re-run `python -m llm_agents.kg.static_rules` (the corpus sync
prunes the old sql-view entities and derives the new paths' `reads_from`
edges), and grep for stale imports of the old paths.

Deciding where a NEW table's UI goes → look at the DDL's schema
(`database/sql/analysis/` vs `database/sql/stats/`) and the owning
pipeline's prefix (`analysis.*` vs `builds.*`/`downloads.*`), not at which
page first asked for it.

## Verification

Same dev stack for both apps (`npm run dev`: Vite 5173 + Express 3001;
`npm-dev-restart` when stale). Verify from the app the surface now belongs
to — open the `/analysis/*` (or `/dataviz/*`) page, assert the payloads it
fetches, and confirm the OTHER app no longer renders the moved surface
(`npm run check` + `npx eslint <changed files>` per `ui-reuse`).
