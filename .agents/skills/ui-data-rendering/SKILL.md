---
name: ui-data-rendering
description: Data-rendering PRIOR THINKING for the data_viz UI — before implementing any viz surface, classify the payload's NATURE (a dated time series vs a cross-sectional snapshot vs a history-stat percentile/sigma vs a portion/composition vs an audit/coverage result vs discrete events vs an entity relationship vs a single KPI), let the nature pick the render (chart form, axis type, chart-vs-table), and apply the description rule — any text accompanying the viz is ONE short sentence summary and/or a concise data-centric table, never prose. Use WHENEVER deciding HOW a piece of data renders under data_viz/src — any "visualize X" / "add a chart/panel/gauge for Y" / "show Z on the page" request, any new panel layout or option builder whose render form is not already pinned by the request, even when the request NAMES a chart type (study the nature first; reshape when the named form fights the data, and say why in one line). Chart internals then route through `ui-charts`, component reuse through `ui-reuse`, the page's text budget through `new-feature-dev` — this skill is the decide-what-to-render step between the payload and those.
---

# ui-data-rendering — the data's nature picks the render; the description is one sentence and/or one table

A render is a claim about what the data IS. Put a coverage audit on a
line chart and the reader reads a trend into a checklist; put a share-
of-whole on adjacent lines and the parts stop summing to anything. So
every new viz surface starts with a CLASSIFICATION step before any
option builder or layout: what nature is this payload — and the nature,
not the request's named chart type, decides the form. "Add a chart for
X" is a hint; when the named form fights the nature, re-shape it and
say why in one line.

The stats themselves are `history-lookback`'s business (the 5-year cap,
the professional windows); this skill is only about RENDERING them.
Which shared component carries the render is `ui-reuse`'s ladder; what
happens inside a chart is `ui-charts`; how much text may sit on the
page is `new-feature-dev`. This skill decides WHAT the render is.

## Step 1 — classify the payload (the prior thinking)

Before writing a component, answer these in order and record the
verdict in the panel module's header docstring — one line, e.g.
`// nature: time series + history-stat`:

1. **Time-keyed?** Does every row carry a date/bar AND does the
   reader's question involve change over time? A date column alone is
   not a series — an audit grid dated per check is still a coverage
   matrix.
2. **One moment, many entities?** Every code's value today, every curve
   now — a cross-sectional snapshot, not a series.
3. **Comparative-to-own-history?** A percentile / sigma / z / rank —
   "how unusual is today vs its history" — a history-stat.
4. **Parts of one whole?** Shares summing to one total — a portion.
5. **Verdict / coverage / freshness?** Pass-fail, missing rows,
   stale-vs-due, checked counts — an audit.
6. **Discrete occurrences?** Signal fires at dates, policy notices —
   events.
7. **Between-entity relation?** Hedge pairs, KG edges — a relationship.
8. **One number?** — a KPI.

A real payload is often SEVERAL of these at once (a curve + today's
percentile + the freshness of its last row) — that is fine, each nature
gets its OWN render (see "Mixed payloads").

## Step 2 — the nature → render map

| Nature | The reader asks | The render | Repo canonical |
|---|---|---|---|
| time series | how did it move | line / area / candle over the date axis + dataZoom / time-slider; a COUNT per period is a bar, never a joined line | `CodeTrendChart`, `SignalCodeTrendChart`, the debt yield curve |
| cross-sectional snapshot | where does each stand now | ranked bar / scatter / table across entities — NO time axis; period columns via `period-grid` | options snapshot `StatTable` |
| history-stat | is today unusual | bounded 0–100 percentile bar / gauge, or a histogram with today marked; sigma → a symmetric ± axis with band guides | the crowdedness percentile curve (`signal-code-trend/`) |
| portion | what is it made of | pie / stacked bar / treemap — one series, parts sum to 100% | `CompositionPieChart` |
| audit | what passed / is fresh / is missing | status table / grid + ok/stale/error chips; coverage counts as big numbers; a duration chart only when timing itself is the question | the Signal Rules Audit page |
| events | what happened, when | markers / strips on the related curve (`signalMarker`, `DateEventStrip`) or a dated list; NEVER a line interpolated between fires | the pick strip + action markers on Short-Term Movs |
| relationship | related to what | pair-legs viz / graph | `portfolio-signal/` pair-legs |
| KPI | how much | big number + delta chip + tooltip; one number is not a chart | the gate/history kernel chips |

Axis rules the map implies:

- The x axis is TIME only for natures 1 and 6 — never under snapshot,
  portion, audit or KPI data.
- Bounded scales stay bounded: percentile 0–100, portion 0–100%, sigma
  symmetric about 0. Never let a bounded stat auto-scale like a price.
- Bars are for counts and portions; lines only for continuous values.
  A portion rendered as parallel lines loses the whole it sums to.
- An audit's render is its TABLE / grid first — verdict chips, codes,
  counts; a chart appears only when the audit's own trend is the
  question (then the chart is of durations or counts, never of
  verdicts).
- Events keep their sparseness — markers, strips, lists. Interpolating
  between fires invents values that never existed.

## Mixed payloads — one render per nature

When the payload carries several natures, stack SEPARATE renders in one
panel — never one chart carrying two natures (a curve with a percentile
second y-axis invites two misreadings at once). The Short-Term Movs
template is the shape: close-price curve, the rules above it, the
history / stats panels below, each render per its own nature
(`analysis-signal-ui`).

## The description rule — ONE sentence and/or ONE table

Whatever text the surface must carry about the viz has exactly two
sanctioned forms, alone or together:

1. **One short sentence summary** — lives in the `ChartCard` /
   `BaseChart` subtitle slot. Subject + state, restating DATA not
   METHOD:
   - good: `RSI-14 at 12th percentile (5y)`
   - bad: `This chart shows the relative strength index percentile
     calculated against the trailing five-year window using…`
   The method rides the `InfoMark` / tooltip instead (`new-feature-dev`'s
   three homes).
2. **A concise data-centric table** — `KeyValueTable` for spec-sheet
   facts (a rule's params, a run's config), `StatTable` /
   `ExpandedTable` for rows. Columns are data fields; cells are
   numbers / codes / chips / dates. The table IS the description — it
   needs no caption sentence repeating it.

Chart vs table for the SAME data is decided by the reader's question:
the chart when SHAPE answers it (trend, distribution, share), the table
when exact values or per-row verdicts do, both when the chart carries
the shape and the table carries the latest exact row. Everything longer
than the one sentence stays off the page — tooltips, `InfoMark`, code
comments (`new-feature-dev` is authoritative on the text budget).

## Never

- Never let a requested chart type override a contrary nature —
  classify first, then re-shape and say why in one line.
- Never put a time axis under snapshot, portion, audit or KPI data.
- Never join discrete events with a line, or render an audit as a
  continuous curve.
- Never chart a single number — chip or big number + delta.
- Never let a bounded stat (percentile / portion / sigma) auto-scale
  like a price.
- Never print a second sentence, a paragraph, or a method narration —
  one sentence and/or one table, then tooltips.

## Verification

The standard routes apply untouched — `ui-reuse` (the components),
`ui-charts` (inside the chart), `new-feature-dev` (the text budget),
`ui-test` (the browser pass). The classification check rides the same
pass: re-read the rendered surface against the payload — every render
matches its nature's row in the map, bounded scales stay bounded, and
the persistent text is the one sentence and/or the table.
