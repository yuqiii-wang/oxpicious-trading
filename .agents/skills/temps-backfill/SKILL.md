---
name: temps-backfill
description: Source data under temps/ and temp_data/ is NEVER deleted — stale, superseded, duplicated, or missing files are repaired by backfilling (re-running the owning downloader or build so it re-fetches and overwrites in place), never by rm, glob-delete, prune, move-out, or "cleanup". Use BEFORE any cleanup / prune / deletion under temps/ or temp_data/, when downloaded source files look stale or duplicated, when holes are found in the staged data, when writing a plan or caution that mentions freeing space or removing files, or whenever the user says "clean up temps", "delete the old chunks", "remove duplicates", "prune the downloads" — even in passing.
---

# temps preservation — never delete, backfill instead

## The rule

Never delete, move out, rename away, or truncate-to-empty any file under
`temps/` or `temp_data/` — including files that look superseded,
duplicated, legacy, or useless (old chunk names, empty markers, stale
year files). The repair for wrong / stale / missing data is always
**backfill**: re-run the owning downloader or build so it re-fetches and
overwrites in place.

The rule covers suggestions too: never propose deletion in a plan,
report, summary, or caution row. "These ~800 files could be deleted" is a
violation; "these ~800 extra files cost only read time — say the word and
I'll leave them forever" is the shape.

## Why

- `temps/` is the staged source-of-record between the downloads tier and
  the builds: usually the ONLY local copy of fetched history. External
  endpoints rotate, rate-limit, and change shape — deleted history may be
  unregenerable.
- The readers are built for a REDUNDANT tree, not a pruned one: builds
  dedupe by date (`groupby(date).agg(last)` over every file), the chunk
  plans take the UNION of dates each file holds
  (`scan_present_chunk_dates`), and the download caches are additive
  (slug-keyed in `repo_news`/`oma`, content-coverage keyed in
  `shibor`/`chinamoney`). Extra files cost read time and nothing else.
- Empty markers (`*_empty.md`, 0-byte chunks) carry confirmed-no-data
  semantics with timestamps — the readers' retry logic reads their
  mtimes. Deleting one re-triggers requests and can resurrect state the
  marker had already settled.
- Backfill is idempotent, audited (`monitor.service_audit`), and paced by
  the per-service anti-bot config. Deletion is irreversible and silent.

## What IS allowed

- **Overwrite in place — that IS backfill.** The stable chunk names
  (`shibor_his_20260101_20261231`, `frr_his_20260101_20261231`), the
  chinabond / us_treasury year files, and the combined CSVs
  (`instruments_combined.csv`, `lpr_combined.csv`, `oma_combined.csv`)
  are rewritten whole by their owning downloader on every refresh.
- Writing NEW files (the downloaders do), and `temp_scripts/` diagnostics
  that READ temps.

## The backfill matrix — run this instead of deleting

| Problem | Repair |
|---|---|
| Chunk missing dates / stale frontier (SHIBOR, repo fixings) | `python -m downloads.bond.shibor` / `python -m downloads.bond.chinamoney` — the content gate (`ChunkCoverage`) re-fetches exactly the chunks that owe a date; nothing owed, no request |
| Interior hole / same-day sibling bulletin missed (PBoC bulletins) | `python -m downloads.macro.pboc.repo_news --rescan` — walks the whole window; already-cached bulletins cost no request |
| `pboc_oma` notices missing | `python -m downloads.macro.pboc.oma` — cached notices are skipped before their detail request |
| Current-year yield curve behind | `python -m downloads.bond.chinabond` — year mode always re-downloads the current year into the same file |
| DB rows missing / a leaf table has a hole | `python -m builds.bond` — per-table incremental (debt) or the pipeline's own missing-date mode; `--date YYYY-MM-DD` for one date; `--force` for a full rebuild |
| A combined CSV looks wrong | re-run its downloader — it rebuilds the CSV in full from the per-announcement files |
| Derived analysis table stale | the owning `python -m analysis.*` run (`--force` to restate everything) |

(Debt/rates specifics: `debt-market` skill §9. Whatever the domain, the
shape is the same: find the Owning downloader/build and re-run it.)

## If a user asks for cleanup

State the rule and what redundancy actually costs (read time only — the
readers dedupe by content), then hand the user the exact command to run
themselves if they still want it. Do NOT execute `rm`/`mv` under
`temps/` yourself, and do not "archive by moving out" — moving a file out
of the scan paths is deletion with extra steps.

## Caution rows

A caution may REPORT redundancy with its cost ("~800 superseded chunk
files add ~2 s of read time per build") but must never propose deletion —
the resolution of such a row is "files stay", per this rule.
