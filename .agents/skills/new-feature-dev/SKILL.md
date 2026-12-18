---
name: new-feature-dev
description: New feature development UX for oxpicious-trading — the CONCISE, DATA-CENTRIC UI rule for ANY new feature's UI + py backend (a new page, panel, tab, dialog, form, column, endpoint, service fn; any pagination / page-size request — 20 items per page by default, ONE YEAR per page for date-series lists landing on the newest year, backend list queries paged in the query (ORDER BY + LIMIT / date range), never fetch-all-then-slice): the page renders DATA — numbers, chips, tables, charts, codes, dates — never prose; explainer / hint / prompt text lives in code comments and hover affordances (MUI Tooltip, InfoMark popover), never printed on the page. Use WHENEVER developing any new feature that adds or changes a UI surface or its backend — even when the request never mentions UI style; whenever tempted to add a subtitle sentence, helperText, an info Alert, a "how this works" block, an empty-state essay, or a description/hint/note field in an API payload whose only reader is the user's eye; whenever asked to "add a hint" or "explain this on the page"; whenever a new surface's design drifts text-heavy. The singleton model-config refactor (weight-matrix/Optuna/Kelly/Omega panels → ONE kernels chip row, all semantics in tooltips) is the canonical example and the bar.
---

# new-feature-dev — the UI is data; the words live in comments and tooltips

A data product's reader scans data. Every persistent sentence on a page is
noise that competes with it: it duplicates what a tooltip can say on
demand, it goes stale when the data model moves (the comments and the
registries get updated; page copy does not), and it grows — one helpful
subtitle invites a second, and the surface becomes a document. So the
standing bar for new features: **the page shows data, the code carries the
words.** When in doubt, the words move OUT of the JSX and DOWN into a
comment or a hover.

## The text budget on a new surface

Persistent (always-rendered) text is, in total:

- **Labels** — short nouns naming the thing: "Kernels", "Gate", "Industry",
  "t-1". A label is not a sentence and carries no verb.
- **Values** — the data itself: numbers, codes, dates, chip labels
  (`gate 1.25`, `history 12`), monospace captions for technical ids.
- **One-line states** — an empty / loading / error line ("(empty)", the
  shared `BaseChart` placeholders). Never a paragraph explaining why, and
  never instructions ("click X to …" rides the control's own tooltip).

Anything longer than that does not belong on the page:

- No subtitle sentence under a title restating what the chart shows.
- No info `Alert` / banner narrating the feature.
- No "how this works" / onboarding / glossary block.
- No `helperText` under a field — the field's meaning rides a
  `Tooltip`/`InfoMark` instead (the AI chat surfaces' forms are the one
  legacy exception, not the default to copy).
- No legend of one: a filled chip needs no accompanying "filled means
  live" caption — the tooltip says it.

## Where hint text goes — the three homes, in order

1. **Code comments.** The full semantics live in the py docstrings and
   the tsx module headers / JSDoc — that is where the next developer
   (and the agent) reads them. `KernelChips.tsx`'s module docstring
   carries the whole filled/outlined convention; the page carries none
   of it.
2. **Hover affordances on the data itself.** A hint the user may need is
   a `Tooltip` on the chip / cell / marker that carries it, or an
   `InfoMark` (`@/shared/components/description/InfoMark`) next to a
   section title — the shared "what does this control mean" popover.
   Sizing: a tooltip is a few sentences; newlines split into paragraphs
   inside `InfoMark`. Never a screenful.
3. **Derived from data, client-side.** Hint text is BUILT from the
   payload by a registry / formatter in the frontend
   (`strategy/singleton/kernels.ts` builds each kernel chip's tooltip
   from the stored params' numbers; `_common/mixReason.ts` renders the
   `__MIX__` JSON one row per family). Never ship prose from the backend
   for the page to print.

## py backend — payloads are data

- An endpoint returns what the UI renders: numbers, smallint type codes,
  dates, code arrays, structured evidence. Not sentences. Do not add a
  `description` / `hint` / `note` / `label_explanation` field whose only
  consumer is being read on screen.
- The semantics of a payload live in the service fn's and the pipeline
  classes' docstrings (`oxpicious-dev-conventions`: class-first OOP),
  not in a payload field.
- Structured evidence beats a sentence: `signal_reason`'s
  `__MIX__<json>__<human-readable>` is the shape to imitate — the JSON
  is the data any tooltip renders row by row; the human-readable suffix
  is a fallback for old rows, not the surface.

## Encode, don't narrate — the house density conventions

- **State is visual, not verbal.** Filled vs outlined = live vs inert
   (`KernelChips`, the debt Tenor row); buy/sell color comes from the
   shared `signal-action` styles; a missing value is `—` or an outlined
   dash chip, never "no data available for this security in this range".
- **Compress complexity into structure.** N params → one chip each; a
  big config → a compact tree of rows (`TrainConfigsDialog`'s kernel
  sections); a decomposition → a table row per contributor
  (`DecisionTable`), not a sentence about it.
- **The payload's shape carries the semantics.** When a feature's model
  gets simpler, the UI gets SIMPLER TOO — fewer chips, fewer rows —
  never a compensating paragraph explaining what used to be there.

## Pagination — 20 per page by default

Any list / table a new surface renders, and the endpoint feeding it,
paginates at **20 items per page** by default (user-directed
2026-12-15): the backend endpoint takes `page` / `page_size` with
`page_size` defaulting to 20, and the frontend table's pager starts at
20 rows per page. Offer a small page-size picker around the default
(e.g. 10 / 20 / 50) only when the list is genuinely scanned row by row;
a paged picker strip like the shared `SecCodesPageShell`'s is the shape
to imitate. An explicit user request for another size overrides this
default; nothing ships unpaged on the strength of "the data is small
today".

**A DATE-SERIES list pages ONE YEAR per page** (user-directed
2026-12-16): when the rows are a dated series (a daily / per-bar
history — signals, performance rows, audit windows), the page unit is
the CALENDAR YEAR and the landing page is the NEWEST year — the
Short-Term Movs rules panel's year pagination is the precedent. The
query then bounds by the year's date range (`WHERE date >= :start AND
date < :end`), not an OFFSET, and the pager steps one year back per
click. 20-per-page stays the rule for row scans that are not series
(codes, holdings, news items).

The pagination lives IN THE QUERY, not in the service fn (user-directed
2026-12-15 "backend data should get refactor by order and limit to 20
on every query"): every backend list query ends in a deterministic
`ORDER BY` (the table's PK, or date / created_at DESC — never an
unordered LIMIT, which is nondeterministic row soup across pages) plus
the page bound — `LIMIT 20 OFFSET (page-1)*20` on a row-scan list, or
the year's date range on a date-series page (see above), or the keyset
form on big tables — so each page costs one bounded read.
Fetching the whole set and slicing `rows[a:b]` in py is the bug this
replaces; when a backend change touches a list endpoint that still
ships whole-table fetches, refactor it to the paged query as part of
the change.

## Worked example — the singleton model config, complexity → concise

The before: the weight-matrix/Optuna/Kelly/Omega era — a model config of
many trained numbers and settings panels, UI chrome to match
(`PkConfirmModal`, `RunSplitButton` — both deleted). User-directed
2026-12-12: "totally remove the existing model config setup, remove
kelly/omega/optuna and all." The after: the strategy has ONE trained
param — the convolution kernels — and the page shows it as ONE chip row
(`data_viz/src/strategy/singleton/KernelChips.tsx` over `kernels.ts`):
gate / history / amplify + the three continuous families, one chip each,
filled = live, outlined = inert, values on the labels — and the ENTIRE
semantics (what the gate sums, what a lag day's descriptors read, what a
continuous dim may never do) in the chips' tooltips and the modules'
docstrings. Nothing on the page explains; everything on the page is a
number or a name. That is the bar every new feature is measured against.

## Never

- Never print an explainer paragraph, subtitle sentence, or helper block
  on a new surface — move it to a comment, a tooltip, or an `InfoMark`.
- Never add a payload prose field for the UI to render.
- Never replace a compact data encoding (a chip, a column, a badge) with
  a text description of it.
- Never answer "add a hint" by writing visible page copy — the hint goes
  on hover or in the code.
- Never copy the AI chat surfaces' `helperText` forms as the pattern for
  a new feature's fields.

## Verification

The standard routes apply untouched — `ui-reuse` for the components, 
`ui-charts` for anything inside a chart, `oxpicious-dev-conventions` +
`ui-test` for how it is verified. The conciseness check rides the same
browser pass: read the new surface top to bottom and count the persistent
prose — it is labels, values, and at most one-line states; every sentence
you find either moves into a comment/tooltip or comes off the page. An
extension of a shared component shows zero visual change at its existing
call sites; a new surface shows zero paragraph.
