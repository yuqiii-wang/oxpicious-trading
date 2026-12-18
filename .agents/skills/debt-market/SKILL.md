---
name: debt-market
description: China debt / money-market domain map for the oxpicious-trading repo — the stats.debt_* tables + v_debt_daily (PBoC OMO reverse repo, outright repo 买断式逆回购, MLF, repo lifecycle, SHIBOR, ChinaBond/CGB yield curve, LPR) plus stats.pboc_oma policy notices, the builds/bond pipeline that fills them, GET /api/debt, the data_viz Debt page panels (the MARKET side) and the Macro page's CN region /dataviz/macro (the PBoC POLICY side — the OMO / outright repo / MLF / LPR panels + the notices strip, split from the Debt page 2026-12-04 and merged with the US / Global macro tabs into the one nav-driven Macro page the same day; its series are the CN branch of stats.macro_classification, typed `macro` through stats.v_cn_macro_series) — plus, in that CN region since 2026-12-05, the PBoC MONTHLY STATISTICS (社会融资规模 AFRE flow + stock, 存款性公司概览 money & credit M0/M1/M2, 官方储备资产, 境外人民币资产: the stats.pboc_* month-end tables + stats.v_pboc_monthly, the builds/pboc_stats pipeline fed by downloads.macro.pboc.stats, GET /api/pboc/stats and the seven monthly panels), and the derived analysis.debt_* tier (analysis.debt_analytics → the Analysis app's Debt tab at /analysis/debt: equity-bond premium 股债性价比, curve PCA, carry & roll-down, NCD vs policy rates), and the classification nav's debt mode over the bond SECURITIES (sector DEBT 债券 — bond indices + bond ETFs, section 8). Use whenever working on anything debt/bond/liquidity related — 债券, 国债, 逆回购, 买断式逆回购, MLF, SHIBOR, LPR, 央行公开市场操作, 公开市场业务公告, yield curve, the Debt Market page, the Macro page's CN region, /api/debt, a new debt_*/pboc_oma metric, or the debt analytics (DR007 carry, 骑乘, PCA factors, 股债性价比, NCD−MLF) — even if the user just says "debt", "bond", "债", "rates", "cn macro", or names one instrument — or anything of the PBoC monthly statistics (社会融资 / 社融 / AFRE, M0 / M1 / M2, 货币信贷, 存款性公司概览, 官方储备 / 外汇储备 / 黄金储备, 境外人民币资产, pboc_stats, /api/pboc).
---

# Debt market (PBoC liquidity + rates) conventions

Verified against `database/sql/stats/debt_*.sql` DDL, `builds/bond/`, and the
`data_viz` debt stack (2026-11-28). "Debt" in this repo = the money-market /
rates domain — PBoC liquidity operations, benchmark rates (SHIBOR / LPR /
OMO), the China treasury bond (中债国债, CGB) yield curve, and the ChinaBond
CREDIT-bond yield curves (中债信用债收益率曲线 — 中短期票据/城投债/二级
资本债/同业存单 × 3 grades in `stats.debt_credit_curve`) — NOT
corporate/convertible bond SECURITIES (those live in
`database/sec_statics/sec_classification/` as DEBT_* security classes, a
different thing).

## 1. The tiers and their (deliberately inconsistent) names

The same domain carries three names — don't "fix" them, they are the
established vocabulary:

- **Pipeline** `builds/bond` (`python -m builds.bond`) — named "bond"
- **DB tables** `stats.debt_*` + `stats.pboc_oma` — named "debt"
- **UI — TWO pages since 2026-12-04** (user-directed "the cn macro sits in
  parallel with global macro and us macro in data viz as a new tag with
  classified cn macro" + "study what is more for debt vs for cn macro, the
  split some into cn macro", then "merge the three cn us global macro as
  one macro in data viz UI, then classification nav show scope macro by
  which to dynamically show the content"), split by the policy-vs-market
  line: the **Debt Market** page `/dataviz/debt` = the MARKET side (SHIBOR,
  repo fixings FR/FDR, ChinaBond yield curves, CDS); the PBoC POLICY side =
  the **CN region** (L1 `CN` 中国宏观) of the one **Macro** page
  `/dataviz/macro` — the former Global Macro / US Macro / CN Macro tabs
  merged the same day: the classification nav (scope `macro`: region →
  asset class → series) picks the panels of the US / Global / CN regions
  (`data_viz/src/dataviz/features/macro/regions.ts`; `/dataviz/usmacro`
  and `/dataviz/cnmacro` redirect there). The CN region has TWO SIDES, each
  mounted only when the selection resolves to one of its panels
  (`features/cnmacro/CnMacroRegion.tsx`; user-directed 2026-12-05 "put PBoC
  Open Market Announcements in a proper place for it is always present
  regardless of what industry clicked"): the **policy side** = the
  公开市场业务公告 notices strip ABOVE the OMO 7d/1d + repo lifecycle,
  Outright Repo / MLF and LPR panels (the strip annotates those charts — a
  社会融资 / 货币信贷 / 官方储备 pick shows neither the strip nor the daily
  payload's fetch), and — since 2026-12-05 — the **monthly statistics**
  side (seven panels, `features/cnmacro/monthly/`; the head-tag section
  below).
  Debt and the CN region's policy panels read the same `GET /api/debt` (+
  `/api/debt/oma`) — those panels have NO endpoint of their own and are
  covered by the same `data_viz.debt` daily check; the monthly section has
  its own endpoint (`GET /api/pboc/stats`) and its own non-daily check
  (`builds/pboc_stats` → `pboc_stats_fresh`, max age 65 days). The
  PBoC-side series are ALSO the CN branch of the macro classification:
  `stats.macro_classification` L1 `CN` 中国宏观 → 政策利率 / 流动性投放 /
  社会融资 / 货币信贷 / 官方储备 / 境外人民币资产 (48 series, typed `macro`
  = `sec_type` 5), defined once in `stats.v_cn_macro_series` (see the
  head-tag section below).
- **API** `/api/debt` (shared by both pages)
- **Derived tier** `analysis/debt_analytics` → `analysis.debt_*` → the
  Analysis app's "Debt" tab at `/analysis/debt` + `/api/analysis/debt/*`
  (section 7 — the same "debt" name, one level up)

Chain: download scripts produce source CSVs (`instruments_combined.csv`,
`lpr_combined.csv`, `oma_combined.csv`, `temps/shibor/shibor_his_*.csv`,
`temps/chinabond/chinabond_bzqx_*.csv`, `temps/chinamoney/frr_his_*.csv`) →
`builds/bond` parses + upserts the 10 tables → `stats.v_debt_daily`
reconstructs one row per trading day (JOIN on
date, `database/sql/stats/99_reconstruct_views.sql`) → `GET /api/debt` →
`DebtPage.tsx` panels.

Monthly chain (the CN region's monthly statistics, 2026-12-05):
`downloads.macro.pboc.stats` (the PBoC 调查统计司 five monthly tables, one
living year file each under `temps/pboc_stats/`) → `builds/pboc_stats`
(`stats.pboc_monthly_identity` + five `stats.pboc_*` satellites) →
`stats.v_pboc_monthly` (77 columns, one row per month-end) →
`GET /api/pboc/stats` → the CN region's `features/cnmacro/monthly/` panels.

### Table inventory

| Table | Content | Notes |
|---|---|---|
| `stats.debt_identity` | PK core, one row per trading day | every other debt_* table FKs to it |
| `stats.debt_omo` | daily 7d reverse-repo ops + overnight variety | `omo_all_rates/tenors/quantities` text cols for multi-tender days |
| `stats.debt_outright_repo` | 买断式逆回购 bond-buying tenders | `*_marker` 0/1 + quantity + tenor_days + serial |
| `stats.debt_mlf` | MLF tenders | same marker shape + `mlf_rate` (the tender's 中标利率, since 2026-11-28). Tenders on record END 2024-08-26: the PBoC stopped announcing MLF inside the OMO transaction bulletins this repo scrapes. 2025-02-25 is the last single-rate operation — MLF is a multiple-price (美式) tender since 2025-03, so NO single MLF rate exists after |
| `stats.debt_repo` | reverse-repo lifecycle stock | start/end/net_injection/cumulative, computed in the pipeline |
| `stats.debt_repo_fixing` | ChinaMoney repo fixing rates 回购定盘利率 FR/FDR × O/N·1W·2W (added 2026-11-28) | wide like shibor; source `downloads.bond.chinamoney` (FrrHis POST JSON → CSV, NO xlsx leg — the Excel twin 403s without the dqs session dance); `frr.py` builder mirrors `shibor.py` |
| `stats.debt_shibor` | SHIBOR fixings, 8 tenors O/N…1Y | view+API narrow to 6 (skip 2w, 9m) |
| `stats.debt_treasury` | CGB yield curve, cb_0d…cb_50y (17 tenors) | view+API narrow to 1y/5y/10y/30y |
| `stats.debt_credit_curve` | ChinaBond CREDIT curves, LONG format `(date, credit_curve, tenor)` × yield_pct + spread_pct | 12 curves (mtn/lgbv/t2/ncd × 3 grades), codes via `credit_curve`/`bond_tenor` label_dim domains; NOT in v_debt_daily (own long grain) |
| `stats.debt_cds` | ChinaMoney CDS indexes (CFETS-SHCH CDS指数), LONG format `(date, cds_index, tenor)` × index_bp (added 2026-12-04) | 5 indexes (high_grade / private_ent / yrd / sci_tech / carbon_neutral) × 8 tenors 3M..5Y quoted in bp; codes via `cds_index`/`bond_tenor` label_dim domains; NOT in v_debt_daily (own long grain); source `downloads.bond.cds` (daily snapshot + paged CDSIndexHis month chunks, ONE calendar month per request / ~50 rows per page, history starts 2025-12-03) + `downloads.bond.cds.archive` (downloads_once full-depth walk); `cds.py` builder is a LEAF_SPECS leaf with its own 3-column PK |
| `stats.debt_lpr` | monthly LPR 1Y + 5Y+ | one row per announcement date, sparse by design |
| `stats.pboc_oma` | PBoC policy notices 公开市场业务公告 | PK `(date, title)`, **no FK to debt_identity** (announcements can fall on non-trading days) |

### Domain head-tag vocabulary — `cn macro` vs `debt` (KG banners, user-directed 2026-12-04)

The family's KG payloads (the `-- tags:` banner line each DDL file carries,
per `kg-db-semantics`) hold exactly ONE domain head tag — the former single
`debt, 债券` head was split by each item's semantics:

- **`cn macro, 中国宏观`** — what the PBoC DOES: its operations and
  administered rates, never a market-traded price. `stats.debt_omo`,
  `stats.debt_outright_repo`, `stats.debt_mlf`, `stats.debt_repo` (the
  injected-liquidity stock), `stats.debt_lpr`, `stats.pboc_oma`, and its
  published monthly STATISTICS: `stats.pboc_monthly_identity`,
  `stats.pboc_afre_flow`, `stats.pboc_afre_stock`,
  `stats.pboc_depository_corp_survey`, `stats.pboc_official_reserve`,
  `stats.pboc_overseas_rmb_assets` + the view `stats.v_pboc_monthly`.
- **`debt, 债券`** — the debt & rates MARKET: market-determined fixings,
  curves, credit and everything derived from them. `stats.debt_shibor`,
  `stats.debt_repo_fixing` (FR/FDR are market quotes even though FDR007
  anchors on the policy rate), `stats.debt_treasury`,
  `stats.debt_credit_curve`, `stats.debt_cds`, `stats.debt_calendar`,
  `stats.debt_identity`, `static.debt_classification`, every
  `analysis.debt_*` table and `analysis.oracle_signals` (the debt-curve
  oracle — it carries the head too, though "oracle" leads its own tags).
  The hand-seeded `stats.v_debt_daily` view entity stays here: it IS the
  debt-market record.

The line is the same policy-vs-market split section 2 draws (OMO/LPR =
policy side; SHIBOR/CGB yields = market side). A NEW table's banner picks
its head by that test — administered / operated by the PBoC → `cn macro`;
traded / fixed by the market → `debt`. Instrument-level tags (逆回购, MLF,
流动性, 央行 …) always stay on both sides, so cross-domain queries still
hit. Verify after retagging: `python -m llm_agents.kg.static_rules` (or
let the read-time freshness gate pick banner edits up), then probe
`llm.kg_entities` — the standing check is
`temp_scripts/kg_debt_tags_split_check_2026-12-04.py`.

**The split is a UI + classification split too (2026-12-04).** The
`cn macro` side is the CN region (L1 中国宏观) of the DataViz **Macro**
page (`/dataviz/macro` — the PBoC panels, mounted by the classification
nav's selection; see section 1) AND the CN branch of the macro
classification, typed `macro` end to end:

- `database/sec_statics/macro_classification.json` L1 `CN` 中国宏观 → L2
  `CN_POLICY_RATE` 政策利率 (`omo_rate`, `omo_rate_1d`, `mlf_rate`,
  `lpr_1y`, `lpr_5y`) + `CN_LIQUIDITY` 流动性投放 (`omo_quantity`,
  `omo_quantity_1d`, `repo_net_injection`, `repo_cumulative`,
  `outright_repo_quantity`, `mlf_quantity`) — the PBoC policy side, with
  `macro_source` codes 4–8 naming the backing table (`debt_omo`,
  `debt_repo`, `debt_outright_repo`, `debt_mlf`, `debt_lpr`) — and, since
  2026-12-05, the four MONTHLY-statistics classes: `CN_SOCIAL_FINANCING`
  社会融资 (the 11 AFRE flow items + `afre_stock` /
  `afre_stock_growth_pct`), `CN_MONEY_CREDIT` 货币信贷 (`m2`, `m1`, `m0`,
  their `*_yoy_pct`, `quasi_money`, `domestic_credit`, the three
  `claims_on_*`, `net_foreign_assets`), `CN_OFFICIAL_RESERVE` 官方储备
  (`reserve_fx`, `reserve_gold`, `reserve_gold_10k_oz`,
  `reserve_imf_position`, `reserve_sdr_holdings`, `reserve_other`,
  `reserve_total`) and `CN_FOREIGN_HOLDING` 境外人民币资产 (the four
  `overseas_*` holdings + `overseas_total`) — `macro_source` codes 9–13
  (`pboc_afre_flow`, `pboc_afre_stock`, `pboc_official_reserve`,
  `pboc_depository_corp_survey`, `pboc_overseas_rmb_assets`). 48 CN
  series in all; a monthly code IS its `stats.v_pboc_monthly` column.
- `stats.v_cn_macro_series` (`database/sql/stats/cn_macro_series.sql`) is
  the SINGLE home of the CN series' physical definition — one
  `(code, date, close, open, high, low, is_ohl_estimated)` branch per
  series (close = the level, a rate or an amount; NULL OHLC; a row only
  where the column is not NULL). Every macro consumer reads that view —
  never re-enumerate the PBoC columns: `stats.v_macro_series_identity`
  (the macro run scope's identity), the mov_ave_spread source fetch +
  `config/price_sources.py`, the MA-Spread chart source
  (`api/services/analysis/mov-ave-spreads/sec-sources.ts`), and the
  classification coverage (`builds/classification/sector_industry/macro/
  coverage.sql` groups the identity view by code). ADDING a CN series = one
  item in the JSON + one branch in the view (+ a `macro_source` label if it
  comes from a new table), then two runs THROUGH THE SERVICE API (Monitor ▸
  Run / `POST /api/monitor/stream/run` — never hand `python -m`,
  `service-run-trigger`): `builds.classification` (the nav serves
  `stats.macro_classification`, which only this build refreshes) and
  `analysis.mov_ave_spread` with args `--sec-type macro --backfill` (the
  additive history convergence; a plain nightly run only computes the
  newest dates and logs the rest as backlog).
- Sparse series carry observation dates only (LPR monthly; `mlf_rate` /
  `mlf_quantity` end 2024-08-26 in this repo → inactive by coverage →
  hidden from the macro nav, which serves `is_active = TRUE` only).
- `stats.pboc_oma` (notices) is NOT a series: it is the Macro page's
  CN-region notices strip.

### The PBoC monthly statistics (2026-12-05) — 社会融资 / 货币信贷 / 官方储备 / 境外人民币资产

The PBoC 调查统计司 publishes five monthly tables; each is one
`stats.pboc_*` satellite keyed by `date` (calendar month-end, FK →
`stats.pboc_monthly_identity`), joined by `stats.v_pboc_monthly` into one
row per month-end from 2020-01:

| Table | Content | Units |
|---|---|---|
| `stats.pboc_afre_flow` | 社会融资规模增量 — the total + its 10 published items (`afre_rmb_loans` … `afre_loans_written_off`) | 元 (2026-12-09 consolidation; published 亿元, ×1e8 at build) |
| `stats.pboc_afre_stock` | 社会融资规模存量 — the total, its published YoY, and `<item>_stock` / `<item>_growth_pct` per item | 元 (published 万亿元, ×1e12) / % |
| `stats.pboc_depository_corp_survey` | 存款性公司概览 — money (`m2`, `m1`, `m0`, `quasi_money`), deposits, credit (`domestic_credit`, the three `claims_on_*`), `net_foreign_assets` … | 元 (published 亿元, ×1e8) |
| `stats.pboc_official_reserve` | 官方储备资产 — forex / gold / IMF position / SDR / other, each with its `*_sdr` twin, + `reserve_gold_10k_oz` | 亿美元, 亿SDR, 万盎司 — foreign-denominated, NEVER rescaled (the unit-consolidation exemption) |
| `stats.pboc_overseas_rmb_assets` | 境外机构和个人持有境内人民币金融资产 — bonds / equities / loans / deposits | 元 (published 亿元, ×1e8) |

- **Derived columns live in the build, never the UI**: `m0_yoy_pct` /
  `m1_yoy_pct` / `m2_yoy_pct` and `overseas_total` (the exact four-way sum).
- **M1 caliber break (2025-01)**: the PBoC redefined M1 (personal demand
  deposits + non-bank payment provisions joined it) — the level jumps
  670,959 → 1,124,457. The 2025 survey file carries a comparable-caliber
  appendix for 2024 (`m1_comparable_balance`, `m1_comparable_yoy_pct`).
  The build measures every 2025+ `m1_yoy_pct` against the comparable 2024
  base, so 2025-01 reads +0.4% (the PBoC's own print), never +62%. The
  deposit rows changed shape at 2025 (单位活期/定期存款 → 活期/定期存款;
  个人存款 ends 2024) — hence the substituted series set (37, not 38).
- **Living files**: every year file is republished under a new URL at each
  monthly release (a republication may switch `.xls` ↔ `.xlsx`, and July's
  AFRE total was revised 14,017 → 14,068). The downloader refreshes the
  living years each run (`REFRESH_LOOKBACK_YEARS`, re-fetch in place when
  the meta sidecar's `source_url` is stale); the build re-upserts the
  newest `REFRESH_MONTHS = 3` month-ends on every run and the missing ones
  (`--force` truncates the satellites, then the identity). Never delete
  anything under `temps/pboc_stats/` — `paths.discover_source_files` picks
  the newest-download original of a target and its converted CSVs.
- **Parser quirks** (`builds/pboc_stats/csv_converter.py`): `afre_flow` is
  months-in-ROWS, the rest months-in-COLUMNS; October prints as `2026.1`;
  numbers carry NBSPs or an Excel text-prefix apostrophe (`'-3.00`); the
  gold weight rides an unlabeled `7419万盎司` row; a numeric cell can be
  `YYYY.M`-shaped (a gold value of `3695.82`), so a month header is
  recognized by the month SEQUENCE it reads as, never by the token pattern.
- **Orchestration**: `downloads.macro.pboc.stats` (downloads_monthly step
  1) → `builds.pboc_stats` (builds_monthly step 2), monthly pass on the
  1st; the non-daily check `pboc_stats_fresh` (65-day max age — the PBoC
  publishes ~the 13th, a month after the reference month).
- **Analysis coverage**: the 37 classified monthly codes are `macro`-typed
  series of `analysis.mov_ave_spread` (its macro scope reads
  `stats.v_macro_series_identity`). That pipeline keeps only the ACTIVE
  universe — codes with an observation inside the scope's recent
  trading-day window: 22 by default, 70 for `macro`
  (`RECENT_TRADING_DAYS_BY_SEC_TYPE`, `analysis/mov_ave_spread/config/
  pipeline.py`, 2026-12-05). A month-end series' newest row is 25
  trading days old mid-month, 45 on a month's last trading day under the
  1st-of-the-month pass, and the overseas table's (one month earlier)
  67 — inside the default window every monthly code dropped out for part
  of each month: skipped by incremental runs, purged-but-not-recomputed
  by a force. A new code's history is converged by the SCOPED force
  (`--sec-type macro --force` through the service API — never the
  full-universe one), and verified per code, not per run.
- **API / UI**: `GET /api/pboc/stats` (`data_viz/api/services/market/
  pboc.service.ts`; views under `database/sql_views/data_viz/api/services/
  pboc/`) serves all 76 numeric columns — selected, transformed and typed
  from the ONE `PBOC_MONTHLY_FIELDS` list (`data_viz/shared/types.ts`). The
  CN region mounts `features/cnmacro/monthly/` only when a monthly panel
  is selected (`PbocMonthlySection`, its own fetch, own chart group
  `cnmacro-monthly`); the seven panels — `afre-flow`, `afre-stock`,
  `money`, `money-growth`, `credit`, `reserve`, `overseas` — declare their
  classified codes in `features/cnmacro/panels.ts`
  (`CN_MACRO_MONTHLY_PANELS`) from the palette's PBoC series constants.
- **Series focus** (user-directed 2026-12-05 "should react to
  classification nav clicked btn to only show that item plot"): the nav's
  series (L3) pick reaches the region as `focusCode` (`MacroRegionProps`;
  the resolver `features/macro/regions.ts` carries the canonical code on
  its series branch) and every monthly panel plotting that code NARROWS to
  it (`focusSeries` in `features/cnmacro/monthly/shared.ts`): the ONE
  series on ONE visible axis named in its own unit — whatever axis it
  usually rides (M0, the gold weight in 万盎司) — in its own color, the
  legend dropped (`legendOverride`), the subtitle `focusNote` ("Focused on
  … — pick the class to see the whole panel"). A panel that does not plot
  the code is not mounted (the registry's `codes` decide). Two calibers of
  one measure stay together — the `m1_yoy_pct` pick keeps the pre-revision
  line and the revision markLine. The AFRE items are classified as their
  FLOW codes only (`afre_*`; the `*_stock` item columns are view-only), so
  an item pick narrows the flow panel alone and the stock panel narrows
  only to its total / growth. `strictNullChecks` is OFF
  (`data_viz/tsconfig.json`): a `focused.color` read on an UNfocused render
  is a blank-page runtime TypeError, not a tsc error — guard every focused
  read (`isColored(focused)` is null-safe by contract).
  Chart rules learned here: a stacked-composition axis must start at ZERO
  (`leftAxis(…, { fromZero: true })` — a scaled axis hides the stack's
  bottom segment, e.g. an entire equities band), the AFRE items are 其中
  (of which — the total line sits above the stack), and the M1 revision is
  marked on both the level and the growth panel, data-driven from
  `m1_comparable_balance`. AI-Ask docs: `ui.pboc.<panel>` in
  `database/sql/static/docs/static/32_ui_pboc_monthly.sql`.

## 2. Financial semantics (units, cadence, markers)

- **Units (2026-12-09 unit consolidation)**: every quantity column — the
  debt money-market quantities (`omo_quantity*`, `mlf_quantity`,
  `outright_repo_quantity`, `repo_*`) AND the PBoC monthly-statistics CNY
  amounts — stores **yuan (元)**; the builds scale the sources' 亿元 /
  万亿元 at parse (`builds._commons.units`). The UI converts for display:
  charts annotate `fmtNum(v / 1e8) + "亿"` and `fmtPct(v)` — keep that
  pairing for any new series. Reserve assets stay 亿美元 / 亿SDR / 万盎司.
- **`omo_rate` is the 7-day reverse-repo POLICY rate** (the auction price, now
  a fixed rate) — not a market-determined fixing. SHIBOR/CGB yields are the
  market side; OMO/LPR are the policy side. Keep the two groups visually
  distinct (policy = colored axis name, market = muted axis name).
- **Overnight reverse repo (隔夜逆回购)**: `omo_rate_1d` / `omo_quantity_1d`.
  Quantity-only bulletins; rate is fixed = 7d OMO rate + 25bp (per 公开市场
  业务公告[2026]第2号; first operation 2026-06-29 at 1.65%). Parsed from the
  bulletin rider "同时，开展了N亿元隔夜逆回购操作". ⚠ Since 2026-11-02 the
  PBoC's 公开市场业务公告[2026]第13号 (2026-10-30) publishes the daily
  overnight operation at a FIXED 1.25% ("每个工作日开展隔夜逆回购操作招标，
  采用固定利率、数量招标。目前操作利率为1.25%") and moved the 7-day
  operation to multiple-price — so `omo_rate_1d` (7d + 25bp = 1.50) no longer
  matches the published rate, and there is no single 7d rate after that date.
  Open `builds.bond` caution (2026-11-28) — unresolved, verify before relying
  on either column past 2026-10-30.
- **Repo fixings (`debt_repo_fixing`, added 2026-11-28)**: the CFETS 11:30
  回购定盘利率 — FR = whole interbank market (R-side; FR007 is the IRS
  floating-leg benchmark), FDR = 银银间 depositary-institutions-only (the
  DR-side fixing). FDR007 is the PBoC operational-target gauge anchored on
  the 7d OMO rate; the FR007−FDR007 gap prices non-bank funding friction.
  NOT the DR/R weighted averages (chinamoney mkdatapm) — the fixings are a
  different series; don't relabel FDR007 as "DR007 weighted".
- **Markers** (`outright_repo_marker`, `mlf_marker`) are SMALLINT 0/1 — the
  date marks "PBoC announced a tender today"; quantity/tenor live beside it.
  API coerces them to `0 | 1` literals.
- **`repo_end_quantity` is signed** (withdrawals negative); the UI takes
  `Math.abs()` for the withdrawal bars. Don't flip the sign in SQL.
- **LPR cadence**: published monthly on the 20th (next business day on
  holidays) since 2019-08-20. Rows are sparse monthly dates in a daily frame —
  the flat line between announcements is drawn with `connectNulls`, it is not
  missing data.
- **OMA vs daily bulletins**: `pboc_oma` holds the INFREQUENT policy notices
  (tool introductions, primary dealer lists); the daily transaction bulletins
  are already parsed into debt_omo / debt_outright_repo / debt_mlf. Never
  merge the two sources.
- **Credit curves (`stats.debt_credit_curve`, added 2026-11-28)**: the credit
  side of the treasury curve — what retail 理财 money mostly holds. LONG
  format, PK `(date, credit_curve, tenor)` — all three SMALLINT label codes
  (`credit_curve` / `bond_tenor` domains; tenor code order IS ascending
  maturity, so ORDER BY tenor is the term structure). `spread_pct` = the
  same-tenor treasury yield the same day (computed in
  `builds/bond/credit_curve.py`, never by the API); NULL where the treasury
  curve publishes no matching standard tenor — never interpolated. Each
  curve publishes a SUBSET of the 32-tenor union (NCDs ≤1y with 21d/half-month
  steps; 中短票 add 7d/14d; 城投 reach 30y; T2 ≤15y) — a missing
  (curve, tenor) row means "not published", not a gap. Older year files
  carry LEGACY tenor tokens (`0.5y` for 6m, `0.333333y` for 4m, `0y` for
  0d…) — absorbed by `TENOR_ALIASES` in the loader, never extend
  `bond_tenor` for source-format noise. The T2/城投/中短票 curves are
  到期 (yield-to-maturity) type — the public site has no 行权 (to-call)
  variant.
- **CDS indexes (`stats.debt_cds`, added 2026-12-04)**: the interbank
  credit default swap index family chinamoney.com.cn/chinese/cdsindx
  publishes (CFETS-SHCH CDS指数). LONG format, PK
  `(date, cds_index, tenor)` — SMALLINT label codes (`cds_index` /
  `bond_tenor` domains; ORDER BY tenor is the term structure as
  everywhere). `index_bp` = the day's quote in basis points (the source's
  价格(BP), field cdIndxVl) — a RISING quote = widening perceived credit
  risk of the index basket (it tracks the cost of insuring the basket
  against default). Five indexes: high_grade (CFETS-SHCH-GTHT高等级, the
  strongest issuers), private_ent (民企, the stress gauge), yrd /
  sci_tech / carbon_neutral (the three thematic CBR indexes); 民企 −
  高等级 is the internal credit stratification read. Each index publishes
  a SUBSET of the eight tenors (高等级 has no 9M; 民企/长三角 no 4Y) — a
  missing (index, tenor) row is "not published", not a gap. The family
  launched 2025-12-03 — `CDS_ANCHOR_START` in the downloader anchors both
  services there because the CDSIndexHis endpoint serves nothing older.
  Downloads caps: ONE calendar month per history request (只提供一个月
  历史数据查询及下载 past the span) and ~50 rows per page (pageSize 100
  403s) — hence per-index MONTH chunk files (`cds_his_<slug>_*.json+csv`,
  trailing chunk keyed to its month end) under temps/chinamoney/cds/.
  The daily cycle is snapshot-first (the static CDSIndex.json day-quote —
  one request, all five indexes — merged into its month chunk) then the
  ChunkCoverage-gated history walk; the archive (downloads_once
  `downloads.bond.cds.archive`) re-walks every month chunk by overwrite.
- **Credit incremental is OWN-KEY (pipeline step 2c)**: the credit table
  diffs against its own `(date, credit_curve, tenor)` key set. Its INSERT
  is deferred to step 5, after the identity rows —
  `fk_debt_credit_curve_date` needs the session's identity row first, and a
  new session's curves reach step 2c before anything has written it
  (inserting there crashed the build on every run that carried a new
  session; section 9).
- **OMA `type` slugs** (closed set, DDL COMMENT is the source of truth):
  `overnight_reverse_repo | outright_repo | central_bank_bill | mlf |
  primary_dealer | interest_rate | tool_introduction | other`. The UI
  `OMA_TYPE_META` map colors the known ones and falls back to `other` styling —
  add both sides when adding a slug.

## 3. The repo lifecycle rule (shared pipeline ⇄ UI algorithm)

`computeOutrightRepoLifecycle` (`data_viz/src/lib/lifecycle.ts`) is a port of
`compute_outright_repo_lifecycle()` in `builds/bond/repo_lifecycle.py` — keep
the two behaviorally identical:

1. Each tender emits a **start leg** `+quantity` at the op date and an
   **end leg** `−quantity` at `date + round(tenor_days)` (calendar days).
2. Legs group by date; `cumulative` is a running sum of the daily net.
3. The cumulative is only correct over the **FULL history** — `rows` passed in
   must not be date-filtered first. The page therefore fetches everything and
   windows locally; never recompute the cumulative over a filtered range.
4. A maturity leg that lands on a holiday or weekend is NOT stored (no
   identity row — 126 such legs over 2020–2026), so the stored
   `repo_cumulative` steps at those dates by the dropped quantity. Where
   such a leg belongs (calendar date vs rolled to the next session) is an
   open `builds.bond` caution (2026-11-28) — a semantics call that changes
   BOTH sides together, never the pipeline alone.

Two different cumulatives coexist by design: `debt_repo.repo_cumulative`
(7d reverse-repo stock, computed in the pipeline and stored) vs the
outright-repo/MLF cumulative (computed in the UI from markers, not stored).
Don't conflate or "store" the second one — it derives from tenor legs.

## 4. Sync points — adding a debt metric touches all of these

A new debt column/tenor/panel is a cross-tier change. In order:

1. **DDL** `database/sql/stats/debt_<sub>.sql` (+ the kg entity banner, per
   `kg-db-semantics`; a new type/state column → `db-smallint-type-codes`).
2. **View** `stats.v_debt_daily` in `99_reconstruct_views.sql` — DROP then
   CREATE (leaf view; CREATE OR REPLACE can't insert columns mid-list).
3. **API** `data_viz/api/services/market/debt.service.ts`: add to
   `SELECT_COLUMNS`, `DbDebtRow`, and `transformRow` together — the comment
   there says "kept in sync with transformRow", preserve that.
4. **Types** `DebtDailyRow` in `data_viz/shared/types.ts`.
5. **Pipeline** `builds/bond/<source>.py` parse + upsert (SQL-first writes per
   `oxpicious-dev-conventions`; the pipeline is incremental PER LEAF TABLE —
   each leaf diffs its own frame dates against its own table, section 9 — so
   a new COLUMN still needs `--force` once to backfill existing rows).
6. **UI**: series const in `data_viz/src/theme/chart-palette.ts`
   (`SHIBOR_SERIES` / `CHINABOND_SERIES` / `LPR_SERIES` pattern: col + label +
   MUTED_PALETTE color), then a panel on the page that OWNS the side (the
   2026-12-04 split, section 1): a MARKET-side metric in
   `data_viz/src/dataviz/features/debt/DebtPage.tsx`, a PBoC-side one in
   `data_viz/src/dataviz/features/cnmacro/` (both built on the debt
   feature's `buildBaseOption`; the PBoC-side panels ride
   `CNMACRO_CHART_GROUP`) — and declare the series on its panel in
   `features/cnmacro/panels.ts`, or the Macro page's classification nav
   cannot resolve the series to its panel. A PBoC-side series is ALSO a
   CN macro classification item (the head-tag section above).
7. **AI-Ask docs** (optional): a `ui.debt.<id>` row in
   `database/sql/static/docs/static/30_ui_derivatives_market.sql` (DELETE +
   INSERT seed per that file's convention), referenced via `useDocs()`.

**View-key gotcha**: the service lives at
`services/market/debt.service.ts` but its sql views are keyed
`data_viz/api/services/debt/daily` and `…/date_range` (+ `…/pboc_oma`) — no
`market` segment. The date-range filter is pushed down via fragment args
(`select_columns` / `where_clause` sqlFrag) per the `sql_views` convention.

## 5. Debt-page UI conventions (beyond the shared chart kit)

The page inherits `ui-charts` (`BaseChart`, `baseChartOption`,
`useChartThemeMode`); these are the family-specific rules:

- **One fetch per page**: `fetchDebtDaily(undefined, undefined)` → full
  history, `{dates, rows, minDate, maxDate}` — the Debt page's four market
  panels and the Macro page's CN region each ride ONE such page-/region-
  level fetch. A nav-driven REGION mounts each side's fetch only when one
  of its panels is selected (the CN region: `CnPolicyPanels` — the strip,
  the three PBoC policy panels and their `fetchDebtDaily` — vs
  `PbocMonthlySection` with its own `fetchPbocStats()`): a component the
  selection does not need must stay UNMOUNTED, because `useChartData` has
  no skip — never leave a side mounted "always" (the OMA strip used to sit
  above every class pick, 2026-12-05). The OMA strip fetches `/api/debt/oma`
  separately (small table, always full) and belongs to the policy side.
- **Crosshair sync**: every panel passes its page's connect group —
  `group="debt"` (Debt) / `group="cnmacro"` (the Macro page's CN region;
  its US and Global regions ride `usmacro` / `macro`), each registered
  once in `src/main.tsx` — so ECharts links the axisPointer across the
  page's / region's panels (the React mirror of matplotlib `sharex=True`).
  A MONTH-END calendar rides its own group: the CN region's monthly panels
  pass `cnmacro-monthly`.
- **Date x ticks**: `dateTickFilter` (`shared/charts/dateTicks.ts`) with the
  zoom-aware granularity from `useDateTickGranularity` (month / quarter /
  year — it widens the ticks as the slider zooms in), wired through
  `buildBaseOption`'s `tickGranularity`. Don't replace it with ECharts auto
  interval. (The old fixed `quarterTickFilter` no longer exists.)
- **PBoC ops as tooltip info, not markLines**: `buildMarkerMap`
  (`data_viz/src/lib/debtMarkers.ts`, shared by BOTH pages) builds a
  date → info-strings map (outright repo, MLF, overnight ops incl. the 亿
  quantities) shown inside the tooltip — on the Debt page it is CONTEXT on
  the market panels; `buildMarkerMarkLines` still exists for dense vertical
  lines but the tooltip treatment is the default. Colors:
  MLF = `MUTED_PALETTE[1]` (orange), outright = `MUTED_PALETTE[3]` (red) —
  same convention as the Python side; keep both sides aligned.
- **Sparse policy rates render as step lines** (LPR, overnight OMO — the
  Macro page's CN region): `step: "end"` (the new rate is effective from the next day),
  `connectNulls: true`, `showSymbol: false` plus a `symbolSize` function that
  returns 6 only when the value is non-null — markers appear exactly on
  announcement/operation days.
- **Axis freeze across the OMO 1d/7d toggle** (Macro page, CN region): compute
  min/max from the UNION of both rate series with a 5% pad and pin them
  explicitly — otherwise the sparse flat 1.65 overnight line rescales the
  axis on every switch.
- **Refresh**: `invalidateCacheForUrl("/api/debt")` + `refresh()` at page
  level on the Debt page (the one cache key covers the page's `/api/debt`
  panels — it is shared with the Macro page's CN region, so a refresh on
  either re-reads for both); on the Macro page the nav's Refresh does it
  (`invalidatePanelCaches` in `MacroPage.tsx`, then `refreshKey` re-runs the
  region's fetch); the OMA
  strip has its own plot-level refresh button and cache key; the monthly
  section's `/api/pboc` cache rides the same `invalidatePanelCaches`.
- **AI-Ask specs** use `useDocs()` with doc ids `ui.debt.oml`
  (outright/MLF panel), `ui.debt.omo-7d`, `ui.debt.omo-1d` (the toggle swaps
  doc ids), `ui.debt.lpr` — these four belong to the Macro page's CN-region
  panels (the ids were kept on the 2026-12-04 move) — plus the Debt page's
  `ui.debt.shibor`, `ui.debt.frr` (repo fixings panel), `ui.debt.cgb`, the
  `ui.debt.credit-*` family, `ui.debt.cds`, and the Analysis tab's (section
  7), all in the same seed file. The monthly panels use their own prefix,
  `ui.pboc.<panel>` (`afre-flow` / `afre-stock` / `money` / `money-growth` /
  `credit` / `reserve` / `overseas`), seeded by
  `database/sql/static/docs/static/32_ui_pboc_monthly.sql` and read through
  `usePanelDocs` (`features/cnmacro/monthly/shared.ts`).

## 6. Guardrails

- Chart work routes through `ui-charts`; verification of anything here is
  `ui-test` (send the request from the Debt page, assert `/api/debt` payloads
  and logs) — never a direct Python probe of the service.
- DB writes route through `db-sql-write`; the pipeline's `--force` /
  incremental semantics and the WSL conda run command are in
  `oxpicious-dev-conventions`; the chain's per-table missing-date rules are
  in section 9.
- The pipeline imports pandas, so `builds/bond/__main__.py` defers the import
  until after cudf.pandas activation (DataBuild ABC lifecycle) — keep that
  ordering when touching the entry point; dataframe code follows `cudf-dtypes`
  (host unwrap once at the final boundary, as `pipeline.py::_host` does).
- This is a data-surface domain: no signal/alpha semantics live here (the
  rate series feed eyeballs and AI-Ask, not the signal families), so don't
  invent derived indicators on the UI side — compute in the pipeline first
  (the derived analytics that DO exist are the Analysis tab's — section 7).

## 7. Derived analytics — the Analysis app's "Debt" tab (`analysis.debt_analytics`)

A fourth tier over the same domain (added 2026-11-28): it READS the
`stats.debt_*` family (+ `analysis.pe`, `stats.us_treasury`), WRITES
`analysis.debt_*` tables, and serves the Analysis nav tab `/analysis/debt`
— a LANDING PAGE of cards; each card navigates to its dedicated page
(`/analysis/debt/<slug>`) — through `GET /api/analysis/debt/*` (TTL-only
cache). Names: pipeline `analysis/debt_analytics`
(`python -m analysis.debt_analytics`, a `DataAnalysis` subclass), tables
`analysis.debt_*` (DDL `database/sql/analysis/debt_*.sql`), pages
`data_viz/src/analysis/pages/Debt/` (`index.tsx` = the card landing; one
page file per slug, `DebtPageHeader` back/refresh + `useChartSync` for
the multi-chart pages), API `routes/analysis/debt.ts` +
`services/analysis/debt/` (views under
`database/sql_views/data_viz/api/services/analysis/debt/`).

| Table | Grain | What it is |
|---|---|---|
| `analysis.debt_equity_premium` | `(code, date)` — the 10 study indices nightly + any index built on demand | 股债性价比: `100/PE − cb_10y` + rolling 756-row mean / std / z + expanding percentile (≥ 250 obs). Follows `analysis.pe`'s index stage (weekly PE cadence — trails the debt frontier by days, by design) |
| `analysis.debt_stock_bond_seesaw` | `(code, date)` — the 10 study indices nightly + any index built on demand | 股债跷跷板 (added 2026-11-29): the index's daily return against the CGB yield CHANGE at 1Y / 5Y / 10Y / 30Y — rolling corr / beta over 20 / 60 / 120 rows (≥ half a window of pairs), the expanding corr (≥ 120 pairs) and the calendar-year YTD corr (≥ 20 pairs). POSITIVE = the see-saw (stocks up → yields up). Source `stats.index_basic_stats.close`; `corr_10y_60` is the headline |
| `analysis.debt_curve_pca` | `date` | level / slope / curvature PCA of the treasury curve's DAILY CHANGES over the nine tenors 1Y–30Y. Point-in-time (expanding-window fit, no look-ahead); scores cumulative since 2020-01-02, restated on named metrics (level → average yield, slope → 30Y−1Y, curvature → 2Y−½(1Y+30Y)); the variance shares kept are `var_share_slope` (the one per-factor share with measured content — the beyond-calm regime ordering, the 2026-12-06 study's lead) + `var_share_top3` (~93%, the decomposition-quality metric). SIMPLIFIED 2026-12-06 (user-directed "only keep evidenced data"): the near-constant `var_share_level` (~76) / `var_share_curvature` (~5) columns and the whole `analysis.debt_curve_pca_loadings` table (the day's per-tenor unit-norm loadings, a UI-panel-only companion never used by any study) were DROPPED — table dropped by one-time migration SQL, DDL file deleted, the loadings stay internal to the step (the projections need them). The 2026-12-06 study verdict (temp_scripts/treasury_curve_pca_signal_study*_2026-12-06.*): the card stays VIEW-ONLY — no signal family ships; the quadrant spread 牛陡>熊平 is real-yet-fragile at fwd20 and subsumed by the shipped level rule; the curvature/butterfly pocket's increment is unresolved (placebo + post-2024 concentration); the equity regime read and variance-share timing died under honest (block-bootstrap) CIs |
| `analysis.debt_carry` | `date` | `carry_T = y_T − FDR007`; `rolldown_T = (y_T − y_{T−1Y}) × D_mod(T)` (par-bond modified duration, the one-year-shorter yield read LINEARLY between published tenors — a chord approximation of ChinaBond's Hermite curve); `excess_return_T` = carry + roll-down (1Y = carry only). FDR007 is the fixing, NOT the all-day DR007 weighted average |
| `analysis.debt_ncd_policy_spread` | `date` | the 1Y NCD curves (AAA / AA+ / AA) against the MLF and 7D OMO policy-rate STEPS — the latest observation carried at most 62 calendar days, then NULL — plus the six spreads |
| `analysis.debt_cn_us_spread` | `date` | 中美利差: the matched CGB / US Treasury yields (2Y / 5Y / 10Y / 30Y) + the CGB−UST spreads. The US leg rides `stats.us_treasury`'s US banking-day calendar → rows exist only on common dates (~1607 of 1722); spread_10y is the headline (negative since 2022) |
| `analysis.debt_roof_floor_lines` | `(curve, tenor, date, period)` | the roof/floor ANCHOR LINES + the SHORT-TERM SIGNAL RULE substrate (the Short-Term Movements card's + the Short-Term Movs curve signal panel's data): the per-period anchor/slope columns and the PERIOD-INVARIANT rule columns — `range_pos_252` / the bp extreme distances, the recent-high determination LATTICE per Wilder yield-RSI window × rank tail {2,5} (the bars, the recently-high/low states and their 0→1 entry edges — the vocabulary the hedge_pairs debt rules READ from here), and since 2026-12-16 the MA TREND block: the yield's SMA at the DEBT-SIZED windows 20/60/120 (`yma_{w}` + `yma_state_{w}` + `yma_cross_up/dn_{w}`) and the alignment chain y>ma20>ma60>ma120's 0..3 leg score (`ma_align_score`, NULL until warm — 0 IS a meaningful score) with the full-stack edges (`ma_stack_ent/exit`, `ma_bear_stack_*`). **THE 2026-12-16 DEBT-WINDOW STUDY** (`temp_scripts/debt_stm_stats_study_2026-12-16.py`, user-directed "study ma spread stats audit such as rsi and trend etc … re-adjust the time such as for debt ma20 can be more useful than ma5 for debt is less volatile, study a few stats which can be also used in debt, self run to estimate what periods or percentile to adjust, then do implementation in debt Short-Term Movements"): the RSI windows gained the LONG 60 + 90 (the recent-high entries on credit ≥1Y measure +13.3/+15.6 bp above the ~5.3 bp carry baseline — hit 73–75%, t 17.7/20.3 — vs the shipped 30's +9.3 and the equity grid 6–20's +7.6–8.4, at the same ~4–7 events/series/yr; tail 5% the debt-optimal cut, hit 72.8–77.3% vs 65–69% at 1%); the plain yield-vs-SMA trend STATE never beat buy&hold on the CGB legs (0/9 series at every window — the state columns are context only); the ALIGNMENT CHAINS comparison — the equity chain y>ma5>ma20>ma60 vs the debt chain y>ma20>ma60>ma120 — reads the debt chain better on every stat (full-stack BREAK on credit ≥1Y +24.1 bp blend hit 86.3% t 27.7 7/7 positive years at ~2.0 flips/series/yr vs the equity chain's +12.8; occupancy 8–9.5% vs 12%): the stack break (the yield spike ending) is the measured bond-buy timing stat, shipped as the Movements card's MA Trend overlay's filled-▲ markers (the UI's fourth overlay group; tail-5% the RSI row's auto-arm default). Companion `analysis.debt_rsi_ranks` (the per-window ordinal history ranks — now incl. 60/90, trailing-1260-row window, wholesale rebuild per run). Study response metric = the bond total-return forward blend {3:.15, 5:.50, 10:.15, 20:.10} read T+1 over the registry (composites dropped); cgb-10y stack parity exact (23 forms / 23 breaks vs the study's own recomputation). NOTE: the pandas 3.0.3 CPU-path groupby-rolling numeric-key misalignment (caution 2026-12-16) makes plain-pandas (non-cudf) runs of the step silently wrong — production activates cudf.pandas and is unaffected |
| `analysis.debt_policy_bound` | `(curve, tenor, date)` | the POLICY-BOUND signal 政策利率边界 (added 2026-12-06): each ChinaBond yield series' spread to the policy LABEL rate P (the 7D OMO step through 2026-10-30, then the daily overnight reverse repo's fixed 1.25% from 2026-11-02 — 公告[2026]第13号 re-anchored the main policy rate; the single-rate MLF record ended 2025-02-25 and bounds nothing), its trailing-504-session band lines (P + q05/q95 of the PRIOR spreads — the NCD/bond yields' lower/upper bound vs policy), the spread's percentile rank, and the Touch-type stance machine on the rank (BUY entering the top zone ≥ 85%, SELL entering the floor zone ≤ 15% — the debt axiom; stance/event are 'action' codes 0 buy \| 1 sell). The Short-Term Movs debt panel's Policy Bound type renders THESE rows (user-directed "update py logic and sql, ui should do little computation" — the client-side evaluator shipped earlier the same day was retired). Study: `temp_scripts/debt_policy_bounds_stage{1,2,2b}_2026-12-06.py` — NCD mean-reverts both ways around the band (+0.46%/yr stance spread, placebo +0.04; never below policy since 2024, 2026 min +0.3bp), Credit ≥1Y pays the BUY side (+3.14%/yr, OOS +3.35, placebo +0.35) with sells negative, CGB reads context (+1.15% ≈ placebo — the 2022-23 high-spread regime put the 2024-02 floor event at +62bp); marker audit BUY 84–100th / SELL 9.5–19.5 local pct. Served `GET /api/analysis/debt/policy-bound`; rows reproduce the study's reference events exactly (`temp_scripts/verify_policy_bound_db_2026-12-06.py`) |

Rules that are easy to get wrong:

- **Every row is point-in-time**, so each run rebuilds the frames over the
  FULL history and writes only the rows whose key is missing (incremental);
  `--force` truncates (the loadings table first — FK child) + COPY-rebuilds.
  Two restatements keep an incremental run equal to a `--force` rebuild
  (`writer.py::DebtTableWriter`): a missing key BEHIND the table's newest
  row is an interior backfill — every row from it on is rewritten (the
  cumulative PCA score, the rolling / expanding channel) — and
  `debt_ncd_policy_spread` rewrites its 62-day lookback horizon on every
  run (a backfilled `debt_omo` rate changes stored rows without adding a
  key). Whole run ≈ 5 s. Layout per `cudf-dtypes`: the equity-premium join and
  rolling channel are whole-frame; the expanding percentile grid, the PCA
  eigendecomposition and the policy-rate step lookups are the three
  sanctioned host cores — 0 `[cudf fallback]` lines is the bar.
- **The MLF leg ends 2025-04-28 BY DESIGN.** `stats.debt_mlf.mlf_rate` stops
  at 2024-08-26; the config's verified `MLF_TENDER_SCHEDULE`
  (`analysis/debt_analytics/config.py`: the six single-rate tenders
  2024-09-25 … 2025-02-25, all 2.00%, per the PBoC's 中期借贷便利开展情况
  pages) extends it to the last single-rate operation. MLF is a multiple-price
  (美式) tender since 2025-03 — no single MLF rate exists after. Don't
  forward-fill a stale rate or add a schedule entry past 2025-02-25.
- **Run scope — nightly vs on demand** (user-directed 2026-11-29: the
  10 indices are for test only, development includes ALL indices, and
  the scope is a passed argument — never hardcoded to UI, py or sql):
  the DEFAULT run (orchestrated nightly) builds the TWO per-index tables
  — the premium and the see-saw — for EVERY index code: the sec_type's
  universe resolved at run time through `_common.code_scope.CodeScope`
  (no `--codes` = all; an index with no positive PE simply yields no
  premium row). `--codes test` = the named TEST scope (the 10 study
  indices — test runs only). Any ONE index is also built on demand:
  `python -m analysis.debt_analytics --sec-type index --code <code>`
  runs both per-index steps for that ONE code alone (each off its OWN
  source, so an index with bars but no PE still lands its see-saw; every
  row of the code upserted; the market-level tables + the identity
  registry stay with the nightly run), exclusive with `--force` and
  `--codes`. HISTORY: until 2026-11-28 the nightly scope was the 10
  study indices; earlier on 2026-11-29 (user-directed "only study about
  broad market index such as 沪深300") the premium widened to the 10 PLUS
  the broad-market flagships with a PE source (`stats.sec_index_tags`
  'benchmark_broadmarket': 000001 / 000016 / 000300 / 000688; 399001
  深证成指 has no PE anywhere in the repo) — superseded the same day by
  the full-universe rule (the table holds every index; a consumer asks
  for its slice: the hedge_pairs DEBT mode reads the FLAGSHIPS'
  premiums — section 10; the former ERP-amplifier read (the removed
  signal-amplification tier's 沪深300 state) is gone 2026-12-09). The Equity-Bond Premium and the Stock-Bond See-Saw pages
  fire the on-demand run through the shared `AnalysisRunButton`
  (`POST /api/analysis/run-analysis`, module `debt_analytics`) whenever
  the selected index has NO rows or its series ends before
  `source_last_date` (the premium's = the latest date its `analysis.pe`
  row coincides with a published 10Y yield, served by
  `GET /api/analysis/debt/equity-premium`; the see-saw's = the latest
  close that does, served by `GET /api/analysis/debt/stock-bond-seesaw`).
  The premium page picks the index over the INDEX valuation themes tree
  (`useSecNav` + `SecNavShell`), the see-saw page over the full INDEX
  themes tree (it needs a close, not a PE) — both navs SCOPED to the
  broad-market flagships ("Nav scopes" below); the daily check's
  `latest_date` spans the whole table (every index is the nightly run's
  own — no stored code list, see the conventions skill's "Run scope").
- **See-saw inputs are exact, and three definitions differ from the
  2026-11-29 study script on purpose** (`temp_scripts/
  debt_yield_index_corr_2026-11-29.py`): the return is derived from
  `close` — `stats.index_basic_stats.change_pct` is rounded to 2 decimals
  for most of the history, so never pair it; the rolling stat emits the
  early PARTIAL windows once half a window has pairs (so its max, +0.81,
  is a 30-pair window of Feb 2020 — the full-window max is +0.67); and a
  calendar year counts its FIRST trading day (its return is realized in
  that year — the study's slice dropped it, which is why its 2025 print
  was +0.257 against the table's +0.291). Lead/lag is not stored: the
  same-day pair is the correlation peak.
- **Registration** (all done): orchestration `analysis_daily.json` step 9 (since 2026-11-29, BEFORE analysis_signals — was the last step, 17)
  (needs builds_daily's `builds.bond` + step 3's `analysis.pe`; runs before the signals tier because the hedge_pairs DEBT mode's event context reads `analysis.debt_equity_premium`), the
  service_config / orchestration_pre_checks / daily_data_checks JSONs under
  `database/sql/monitoring/static/`, `\ir` lines in
  `database/sql/analysis/00_init.sql`, KG edges in
  `llm/static/knowledge_graphs/db_semantics/20_debt_analytics.sql`.
- **Page wiring** (per dedicated page): ONE shared category axis (the
  page's own rows' dates) so the forwarded hover index lands on the same
  date everywhere. The dataZoom slider lives on the page's FIRST chart
  only; siblings `stripZoomSlider` + the manual zoom broadcast
  (`useChartSync(count)` — single-chart pages don't mount it); the
  crosshair goes through `syncTipTo` — NOT `echarts.connect` (these
  panels carry null rows: the premium's warm-up, the MLF leg's end, the
  CN-US US-holiday gaps, the see-saw's warm-up). Palette consts:
  `CURVE_PCA_FACTOR_COLORS`, `CARRY_TENOR_SERIES`, `CNUS_SPREAD_SERIES`,
  `SEESAW_TENOR_SERIES`.
- **RSI "periods" unit mode** (2026-12-02, user-directed; the
  Movements card's units row `dates | periods` — the MaSpread RSI
  Trends section carries the same row and the same counter): THE
  INCREMENTAL PERIOD COUNTER. The picked pct is a target in PERIOD
  units against the series' business-day count N ("a period counts as
  one unit"): 10% asks for ceil(5% × N) rise + ceil(5% × N) drop
  periods. The counter starts at the chip's own DAY threshold (the
  date mode's cutoff) and widens it 5% at a time ("pick up another
  5%") until BOTH sides reach the target, capped at 100% (`reached:
  false` there). A PERIOD is a maximal run of consecutive same-side
  qualifying days, at most 5 days (a longer run splits); the windows
  run in FILL order — the active RSI window's periods take their
  dates, the other windows fill only the other dates. HISTORY: the
  first cut kept the date cutoff and only re-grouped its days, so the
  two modes shaded the same dates (user: "period and date have the
  same result") — on real ranks the tail days are LESS clustered than
  that model assumes (000001 RSI(14): the 10% day threshold forms 71
  periods = 4.2% of 1680 days), so a target stated as "a pct of all
  periods" never widens; the day-count base is what makes a trend in a
  tail shade ~3× the date mode (RSI(14) 10% → day threshold 35%, 584
  days vs 168; cgb 10y RSI(30) lead 2% → 7%, 208 days vs ~35).
  Serving is READ-TIME (pct + fill order are free UI params — never
  persist periods): `debt/rsi_periods.sql` +
  `mov-ave-spreads/extras/rsi_periods.sql` (the ladder × windows
  classified in one pass, each date assigned to its first qualifying
  window, the first step where both sides reach the target picked),
  `GET /api/analysis/debt/rsi-periods?code=&tenor=&pct=&windows=`.
  The canonical py statement is `analysis.trends.periods.RsiRankPeriods`
  (the strict-run sibling of the episodes anatomy), A/B-validated
  against both views on period sets AND the verdict's exact
  day-threshold doubles (`temp_scripts/rsi_periods_ab_2026-12-02.py`;
  both tiers compute `pct + 0.05 * k` and `ceil((t / 2) * n)` in the
  same IEEE order — SQL spells `0.05::float8 * k`, never numeric).
- **Nav scopes** (2026-11-29, user-directed "for all debt-equity related
  analysis plots … only broadmarket indexes are included, disable other
  index; implement for other cards as well" and "for debt, if it is just
  for debt itself analysis not equity included, should all add
  classification nav on debt mode"): every dedicated page renders
  `SecNavShell` over the nav kit's CODE SCOPE (`useSecNav`'s
  `isCodeAllowed` + `codeRefusedMessage`; `Debt/navScope.ts`). An
  out-of-scope L3 chip renders DISABLED with the reason as its tooltip
  (the Similar-Indices jump too); a typed / jumped out-of-scope code is
  refused as a WARNING that keeps the current pick (`nav.refusal` — never
  a load `error`); the default pick skips refused items (a scope that
  excludes the kind's default falls to the tree's first allowed item, and
  a scope that loads after the tree still gets its default).
  Debt-EQUITY pages (Equity-Bond Premium, Stock-Bond See-Saw): the scope
  is the `benchmark_broadmarket` tag — 000001 / 000016 / 000300 / 000688 /
  399001 — served by `GET /api/analysis/debt/themes/
  broad-market-flagships` (never a mirrored list). A CONSUMER's slice
  only: it narrows what can be picked, never what the table holds (the
  "Run scope" rule). Debt-ONLY pages carry the debt-mode nav (section 8)
  scoped to what the analysis READS — Yield Streaks: every curve its
  registry holds (the pick IS the curve; the tenor stays the card's chip
  row); NCD vs Policy Rates: the three 1Y NCD curves (the pick is the
  rating IN FOCUS — thickened, the other two dimmed; the default lands on
  ncd_aaa through the gate's fallback); Treasury-Curve PCA, Carry and
  CN–US: the treasury curve alone (the pick names it — nothing to
  switch). The page header `DebtPageHeader` is retired with this: the
  shell's Refresh re-fetches the trees AND the panels (the panel fetchers
  key on `nav.refreshKey`).
- **AI-Ask docs**: `ui.debt.equity-premium`, `ui.debt.stock-bond-seesaw`,
  `ui.debt.curve-pca`,
  `ui.debt.carry`, `ui.debt.ncd-policy-spread`, `ui.debt.cn-us-spread`
  (same seed file as section 5; doc series `name`s must equal the ECharts
  series names exactly).
- **Adding a derived metric** (and a 6th card): DDL (analysis schema + KG
  banner) → fetch view under `database/sql_views/analysis/debt_analytics/fetch/`
  (name only the SOURCE tables in its header — the KG view rule turns every
  `schema.table` mention into a `reads_from` edge) → a step class in
  `steps/` → the pydantic row model in `data_definitions` → `__main__`
  outputs + force order → API view + `services/analysis/debt` + route →
  page file + a card in `constants.ts` `DEBT_ANALYSES` + App.tsx route +
  doc row (+ KG edge in `20_debt_analytics.sql` for a new source pair).

## 8. Bond SECURITIES in the classification nav — the debt mode (added 2026-11-28)

> **Superseded 2026-11-29 — read this first.** The nav kit's `"debt"`
> mode now serves the ChinaBond YIELD-CURVE classification tree, not bond
> securities: `GET /api/analysis/debt/themes` →
> `database/sql_views/data_viz/api/services/analysis/debt/themes/
> curve_tree.sql` over `static.debt_classification` (L1 risk class
> 利率债 / 信用债 → L2 curve family 国债 / 中短期票据 / 城投债 / 二级资本债 /
> 同业存单 → the curve as the L3 item, code = the curve key `cgb` /
> `mtn_aaa` …; no strategy column, the exchange row hidden; nav default
> `DEFAULTS_BY_KIND.Debt` = RATES / cgb / `cgb`). A page opts in with
> `defaultSecType: "debt"` + `themesSources.debt = DEBT_NAV_SOURCE` —
> debt-mode ONLY, no sec_type toggle: the Yield Curves page and the five
> debt-only pages (section 7's "Nav scopes"). Bond SECURITIES are
> ordinary index / etf items again (sector 债券 is never gated;
> `DEBT_SECTOR_ID`, `nav.itemSecType` and `sector_universe.sql` are gone;
> the PE / Dividends pages offer no debt toggle). The bullets below
> record the RETIRED 2026-11-28 design (bond securities behind a gated
> 债券 chip) — kept for the coverage facts only.

The intro's OTHER "debt": the bond SECURITIES, classified in
`stats.sec_classification` under sector `DEBT` / 债券 — industries
`DEBT_TREASURY` 国债, `DEBT_LOCAL` 地方债, `DEBT_POLICY` 政金债,
`DEBT_CONVERTIBLE` 转债, `DEBT_CORP` 信用债, `DEBT_GENERAL` 债券 (rules:
`database/sec_statics/classification_rules/industry.json`). The
`stats.debt_*` rate/curve series of sections 1–7 are NOT securities and have
no nav items.

- **A MODE, not a sec_type.** A bond is an `index` or an `etf` row that
  happens to carry `sector_id = 'DEBT'`. `"debt"` on the nav kit's toggle
  (`SecNavSecType`, `data_viz/src/shared/components/sec-nav/`) is a scope
  over BOTH — there is no `debt` sec_type in `static.label_dim`, and no
  data endpoint accepts one.
- **The gate.** `SecClassificationNav` renders the 债券 chip DISABLED
  outside debt mode (`debtMode` prop; `DEBT_SECTOR_ID` / `isDebtSector` in
  `sec-classification/constants.ts`) — for EVERY nav instance, including
  pages that offer no debt mode. The Similar-Indices jump refuses a code in
  the gated sector, and the kit's search (`useSecNav`) answers a typed bond
  code with "switch to Debt mode". Direct `SecClassificationNav` consumers
  that run their own search (the dataviz / live viewer pages,
  `useStrategyNav`) only get the disabled chip — a typed bond code still
  resolves there.
- **The tree.** `GET /api/analysis/debt/themes` →
  `database/sql_views/data_viz/api/services/analysis/debt/themes/sector_universe.sql`
  (the active, non-dummy rows of ONE sector; each item tagged with the
  `sec_type` its data is read through) → `buildSectorThemesFromRows` → the
  page-side `DEBT_NAV_SOURCE` (`sec-nav/debtSource.ts`). No exchange filter
  (the interbank H-coded bond indices ride in) and no strategy column
  (every DEBT row is industry-primary). The nav hides its exchange row in
  this mode.
- **Reading a picked code.** `nav.itemSecType(code)` — bond index →
  `index`, bond ETF → `etf`. A page that offers the debt toggle must route
  its panel through it; passing `nav.secType` straight on would send
  `sec_type=debt` to the API.
- **Enabling it on a page.** `"debt"` in `secTypes` + `debt:
  DEBT_NAV_SOURCE` in the themes sources (+ `nav.itemSecType` for the
  panel). On a `SecCodesPageShell` page that is all — the shell fetches the
  codes list once per underlying sec_type (index + etf, unfiltered by
  exchange) and hands every row its own `secType`. Offered on: Recent
  Movements, PE, Dividends, MA-Spread.
- **Coverage (2026-11-28).** 25 active bond indices + 70 active bond
  ETFs/LOFs = 95 items. MA-spread rows: all 25 indices + 55 ETFs.
  Dividend / PE rows: 36 ETFs and NO bond index — so PE and Dividends open
  in debt mode on the default pick's "no data" state (default = 国债指数
  000012); pick 信用债 / 债券 or `All` for the 36. Exchange-listed bond ETF
  daily bars start 2026-07-31 (LOFs reach back to 2020); several large ones
  (511010 国债ETF, 511090 30年国债 …) have none.
- **Outside the tree.** The 场内货币 ETFs (511880 银华日利, 511990 华宝添益
  …, ~18 codes) classify `OTHER` / 未分类 — no 债 in their names — and are
  NOT debt-mode items.

## 9. Daily incremental missing-date rules (2026-11-28 study)

The chain's incremental unit is ONE TABLE's own dates, tier by tier —
never a shared date set. The study that set this
(`temp_scripts/debt_missing_dates_probe_2026-11-28.py`): identity, the
treasury curve and the repo fixings held 2026-11-27 while
`stats.debt_shibor` stopped at 11-26 and `stats.debt_omo` lacked six
November sessions — and no layer of the chain would ever have filled them.

| Tier | Rule | Where |
|---|---|---|
| `downloads.bond.shibor`, `downloads.bond.chinamoney` | CONTENT-gated: a chunk is fetched only when it owes a date — a weekday session of `stats.debt_identity` no chunk holds, or the newest session the source may have published (`expected_publish_session`; SHIBOR 11:00 / fixings 11:30 → `EOD_EXPECT_HOUR = 12`, so a morning run makes no request). The current year keeps ONE chunk file (`…_YYYY0101_YYYY1231`), overwritten. `lpr_his` is the site's MONTHLY table and is gated on its own cadence | `ChunkCoverage`, `stabilize_open_chunk` (`downloads/_common/plans.py`) |
| `downloads.bond.chinabond` | year mode; the current year is always re-downloaded into the same file | unchanged |
| `downloads.macro.pboc.repo_news` | the cache is keyed on the announcement SLUG, never the date (the PBoC issues two bulletins on one day). An `_empty.md` marker counts as cached only when written at/after the day's publication hour (`PUBLISH_HOUR = 10`) AND older than `EMPTY_MARKER_RETRY_DAYS`; a failed, blocked or too-early walk (the 07:15 pass) writes no marker. `--rescan` re-walks the whole window — a cached bulletin costs no request | `scan_announcement_cache` |
| `downloads.macro.pboc.oma` | `downloads_daily` step 19 (it had no tier step 2026-07 → 2026-11-28 and `stats.pboc_oma` froze at 2026-07-24). Full list walk; a cached notice is skipped before its detail request | slug-keyed pre-fetch skip |
| `builds.bond` | each leaf diffs its OWN frame dates against its OWN table. Insert order: identity first (FK parent), then the credit curves, then the leaves. Path-dependent leaves (`debt_repo`'s cumulative, `debt_omo`'s running 7d rate) RESTATE FORWARD from the earliest interior backfill | `builds/bond/incremental.py::LeafScope`, `pipeline.py::LEAF_SPECS` |
| `analysis.debt_analytics` | missing keys + forward restatement on an interior backfill; `debt_ncd_policy_spread` also rewrites its 62-day horizon every run | `writer.py::DebtTableWriter` |
| arrangement pre-checks | the four debt steps key on their OWN data tables (`debt_shibor`; `debt_repo_fixing`; `debt_treasury` + `debt_credit_curve`; the build on all four) — keyed on identity, any single source made every step read `data_present` and skip | `orchestration_pre_checks/*.json` |
| daily check `data_viz.debt` | per-leaf rows: each daily leaf vs the family's WEEKDAY sessions of the last 10 days, the newest session excluded (publish timing) | `daily_check/data_viz/debt.sql` |

`stats.debt_identity` is the family's CALENDAR — any source advances it,
and it also carries the 调休 make-up weekends the interbank market works
and the year-end valuation days only ChinaBond publishes. Use it to know
which sessions exist; never to decide that a leaf is loaded.

## 10. The equity side of the premium — the hedge_pairs DEBT mode (2026-11-29; the DEBT rules rebuilt on the yield LEVEL + the SEE-SAW 2026-11-30; the second consumer below, the ERP amplifier, was REMOVED 2026-12-09 with the signal-amplification feature)

User-directed ("in Hedge Pairs signals, set up a new mode debt, in
which yield curve and index curve and broadmarket curve three curves
are present, then study Equity-Bond Premium, and implement rules"; the
equity side "only study about broad market index such as 沪深300"; "in
debt auto disable other codes"; the premium's role "study if it could
get used as signal amplification"). Two consumers of
`analysis.debt_equity_premium`, both fed by step 9:

- **hedge_pairs DEBT mode** (`analysis/analysis_signals/fetch/inputs/
  _hedge_pairs_debt.py`, `engines/signal_families/hedge_pairs/debt/` —
  `mode.py` the chunk build, `wash.py` + `yield_high.py` the two rules,
  `members.py` the witnesses) — a SECOND pair universe inside the same
  hedge_pairs run (not a family of its own: one engine, one family
  registry entry; the whole-family `run_family` rewrites
  `portfolio_signal_rules` per (sec_type, portfolio_type) — the
  `--debt-only` run scopes that rewrite to the debt pair codes).
  **REBUILDING THE DEBT RULES after a debt change (2026-11-30,
  user-directed "add the debt only force mode")**:
  `python -m analysis.analysis_signals --sec-type index --families
  hedge_pairs --debt-only --force` — ~3 min against the whole family's
  ~35: the debt chunk + the registered cells (measured over the WHOLE
  component population, so the pooled verdicts equal the nightly's),
  every wipe / freshness test / portfolio rewrite inside the 56 debt
  pair codes, the industry pairs' rows left in place (the shared
  沪深300 cells' re-registered ids are re-pointed in their trio rules);
  without `--force` it is the scoped incremental. Do NOT rebuild a
  debt change with a bare `--families hedge_pairs --force` (it walks
  the 12 industry chunks for nothing). Mechanics + verification:
  `signals-live-vs-history` "THE DEBT-ONLY RUN". Pair
  `'<flagship index>~<curve>_<tenor>'`: leg A a broad-market flagship's
  close, leg B one of the YIELD LEGS (config `HP_DEBT_YIELD_LEGS` — the
  treasury curve at 1Y / 5Y / 10Y / 30Y, or a CREDIT curve at its tenor:
  中短期票据 AAA / 城投债 AAA / 二级资本债 AA+ at 1Y / 3Y / 5Y, 同业存单
  AAA 1Y — 14 legs x the flagships). The equity universe is
  DATA-DRIVEN off `stats.sec_index_tags.industry_id =
  'benchmark_broadmarket'` x `analysis.pe` (`fetch/inputs/_hedge_pairs/
  debt_universe.sql`) — 399001 rejoins automatically once a PE source
  lands; the credit legs read `debt_credit_curve.sql` (label codes
  decoded host-side). The yield LEVEL is the curve (each pair carries
  its OWN leg's level — `yld` on the event / the grid); its return math
  rides a constant-duration total-return image (`r = y/252 − D_mod·Δy`,
  par-bond D_mod at the LEG'S tenor — the published treasury indices are
  a LOSSY image of the curve: H11077 regresses on Δy with β 4.8, R²
  0.60). NO market curve in any debt rule (the two-leg rule, 2026-11-29
  user-directed "refactor the rule that there should be two legs"; the
  broad market stays in the INDUSTRY trio's rule).
  **THE YIELD LEVEL GOVERNS THE PAIR (2026-11-30, user-directed "study
  Hedge Pairs debt, 2026-10-16 should have no signal, and study
  Stock-Bond See-Saw (股债跷跷板) for more info, and study Yield Streaks
  (band-break) (if approach to all year low, should consider sell),
  totally refactor that for bond yield curve, on low yield consider
  sell, high yield consider buy, totally refactor portfolio rules
  disregarding the current set up").** The principle: a LOW yield (the
  bond at its all-year HIGH) is a SELL stance, never a hedge to buy; a
  HIGH yield (the bond at its all-year LOW) is a BUY. TWO rules share
  ONE portfolio rule row per pair (portfolio sub type `debt_wash`, name
  "debt level" — the spread precedent: entry + exit on one row):
  - `hp_debt_wash` (5838 — BUY the index; the BOND leg's ACTION follows
    the yield's position in its range — THE LEVEL RE-THINK below; response
    = the INDEX leg's forward blend) = the index in its own RSI
    capitulation tail (window
    10/14 x tail 1…5% — the family's bars CAPPED at
    `HP_DEBT_INDEX_TAIL_MAX = 5`) AND the yield leg RALLYING (its yield
    at or below z σ under its trailing 20-row mean — `attach_yield_trend`,
    `HP_DEBT_YIELD_TREND_WINDOW = 20`; the rungs `HP_DEBT_RALLY_LADDER =
    (2.0, 1.5, 1.0, None)`, deepest first, NONE the loosest AT-LEAST rung
    = no rally condition — the frequency floor keeps the stronger rung
    wherever it still fires ≥ 1/yr) AND the LEVEL VETO (the yield MORE
    than x bp above its trailing `HP_DEBT_LEVEL_WINDOW = 252`-row LOW, x
    the ladder `HP_DEBT_LEVEL_LOW_BPS = (10, 5)` WIDEST first — "approach-
    ing the all-year low" = `attach_yield_level`'s `dlo`; never below
    5bp: a 1bp rung let three autumn-2026 events back in) AND the
    SEE-SAW ON (the rolling `HP_DEBT_SEESAW_WINDOW = 120`-row corr of the
    index's daily return with the yield leg's change >
    `HP_DEBT_SEESAW_MIN_CORR = 0` — `attach_pair_seesaw` on the PAIR
    frame, the Stock-Bond See-Saw card's gauge; cuDF lacks
    rolling().corr → the shared `_common.df_utils.
    corr_from_running_sums`). Candidate order veto → rally rung →
    window → tail; `bar_def` carries `yield_z` (None on the none rung),
    `yield_trend_window`, `level_low_bp`, `level_window`,
    `seesaw_window`, `seesaw_min_corr` beside the index tail / window.
  - `hp_debt_yield_high` (5840 — BUY the BOND, "high yield → buy";
    response = the BOND leg's own forward blend) = the yield turns back
    BELOW its trailing-year band high after ≥
    `HP_DEBT_HIGH_STREAK_MIN_RUN = 5` rows above it — the bond at its
    all-year LOW price turning up. The band is POINT-IN-TIME (the
    `HP_DEBT_LEVEL_BAND_PCT = 5` / 95 percentiles of the trailing 252
    rows SHIFTED one row — the Yield Streaks card's period-252 band
    without its within-month look-ahead: the card anchors each month at
    its LAST observation, a look-ahead unusable for a signal); the state
    is the card's HIGH yield streak, the trigger its END (`hi_turn`).
    THE TURN, NOT THE BREAK (unselected, the bond's blend20): the break
    day −0.08% (hit 57% — the yield keeps rising first, yield-curve
    momentum), the turn +0.204% (t 6.45, hit 88%, 2022 + 2023 at 100%)
    against the bond's +0.10% unconditional; min-run-stable (3 / 5 / 10
    rows +0.197 / +0.204 / +0.176%). By nature rare — a HIGH streak
    needs a selloff to the year's highs (2022–2023 + early 2026 here) —
    so no pair meets the ≥ 1/yr floor and every cell ships as the floor
    policy's best-candidate fallback. The index rides as the pair's
    OTHER leg (bought with the pair; `index_washed` on its witness
    records whether it joins from its own tail — the both-cheap corner:
    bond +0.35% hit 100%, index +0.44% hit 88%, n=33).
  **THE 2026-10-16 ANATOMY** (`temp_scripts/hp_debt_20261016_probe_
  2026-11-30.py`): the rally-only rule fired ONE pair that day,
  000016~cgb_10y — the index RSI(10) 28.34 vs its bottom-5% bar 28.56 (a
  hairline breach on a +0.1% pause day) while the 10Y yield sat at 1.648
  = its 2026 YTD LOW, every ChinaBond curve x tenor in a LOW yield
  streak: it bought the index WITH THE BOND AS THE HEDGE at the bond's
  all-year HIGH price; the index fell 4% over the next 20 rows. The
  autumn-2026 cluster was 57 events on the 56 pairs, the bench's four
  all AT the year low (`dlo` 0.0) and all losers (−1.4 / −0.4 / −2.3 /
  −6.7%).
  **THE STUDY** (`temp_scripts/hp_debt_level_seesaw_study_2026-11-30.py`
  + the engine-policy replays `hp_debt_rules_replay{,2,3,4}_2026-11-30.
  py`; the 4 flagships x 14 legs, point-in-time bands):
  - the bond's OWN forward return by the yield's level state (60d):
    at / near the year low +0.58…0.60% (hit 81–83%, NEGATIVE in 2025) vs
    mid +1.06% (hit 94%) vs the year-high side +1.21…1.49% (hit
    93–100%) — the weakest and the strongest of all states, 14/14 legs
    (the principle measured).
  - the rally-qualified wash splits on the two regime conditions
    independently (UNSELECTED, the index leg's blend20): the whole +0.86%
    (n=712); the events the LEVEL VETO removes +0.29% (n=414, hit 44%);
    the events the SEE-SAW removes −0.23% (n=252); the kept population
    +2.25% (hit 68%, n=218). The veto rescues 2026 (the plain wash +1.61
    vs −0.05), the see-saw 2022 (its OFF events −0.79) — 2026 is the only
    year whose YTD see-saw is negative on all four flagships
    (`analysis.debt_stock_bond_seesaw`; around 2026-10-16 `corr_10y_60`
    −0.01, `ytd_corr_10y` −0.04).
  - under the engine's own selection (gate → per-year floor → pooled
    year-majority; `hp_debt_rules_replay4_2026-11-30.py`): the ladder
    10 → 5bp + rally rungs 2/1.5/1/none + see-saw c120>0 → 56 cells,
    n=253, +2.16%, hit 72%, 21/56 floor-meeters, 0 autumn-2026 events
    (the production run reproduces the event count per year exactly:
    26 / 55 / 67 / 38 / 62 / 5). The rally-qualified picks +3.15% (hit
    74%), the no-rally ones +1.00% (hit 63%).
  **"LOW YIELD → SELL" IS A NO-BUY STANCE, NOT A SHORT** — every absolute
  sell at the year-low yield LOSES in this sample (the bond still drifts
  up at its year low, the 2021–2026 bull market): a SELL-the-bond cell
  measures negative on 56/56 pairs (the run's own check logs "measured 0
  cells"), a SELL-the-index at its RSI blow-off there −1.04% unselected
  (its +1.37% "selected" was the per-pair winner pick — the gate's
  in-sample selection, the same for the "rotation at year-low" rule:
  +0.43% unselected). So the low-yield state ships as the pair's LEVEL
  VETO (no hedge-buy there), and the run logs the digests (the
  rally-qualified wash kept by both conditions vs what each removes;
  what a bond seller gives up).
  **THE SELL SIDE — NO SELL RULE SHIPS (2026-11-30, user-directed "in
  2020-mar-05, should there be equity index sell and bond sell, why is
  this not included, study more about portfolio rules"; temp_scripts/
  hp_debt_20200305_anatomy + hp_debt_sell_rules_study +
  hp_debt_sell_oos_study + hp_debt_sell_placebo_study, all
  *_2026-11-30.py):** the 2020-03-05 anatomy — the equity top was real
  (−9.5…−11.2% over the next 20 rows) but its readings were not extreme
  (RSI(10) 63 on a +2% day; 03-09 was the MA20 cross-down), and EVERY
  source of the pair starts 2020-01-02 — 39 rows of history, no adaptive
  bar (252), no trailing-year level (252), no premium z (756) exists
  there; the bond's top came a MONTH later (2020-04-08, 10Y 2.48%): a
  bond sell on 03-05 loses at every horizon (the seller −1.06% at 20d,
  −1.68% at 40d). THE BOND SELL never pays in any form — at the year
  low, at the mirror turn (back above the year-low band after ≥ 5 rows
  below: −0.19% / −1.33% / −3.04% to the seller at 20 / 60 / 120d),
  with the yield turning up, see-saw off, policy active or on hold; the
  year-low STATE lasts 27% of the sample (392 of 1471 days) but only
  7.9% of it sits within 20 rows of a real top (5 real 10Y tops in 5¾
  years: 2021-08-05, 2022-08-18, 2022-10-31, 2025-02-06, 2025-06-17).
  THE EQUITY BLOW-OFF SELL (RSI above its own top-tail bar) is negative
  unselected (−1.25% blend20, hit 49%; hotter is worse — RSI>80 −2.97%,
  hit 30%: sharp rises continue) and its IN-SAMPLE-selected form
  REVERSES out of sample: the family's gate picks 56/56 cells at +0.94%
  on 2021–23, the SAME picks read −2.50% / −5.16% (20d / 60d) on
  2024–26 with 0/56 holding. A PLACEBO — the same selection on a
  TIME-SHIFTED see-saw — still finds 24–30 cells at +0.9…+1.3% (hit
  70–80%): about half of any selected sell's in-sample mean is the
  selection itself. THE SEE-SAW SPLITS THE SELL (the avoidance finding):
  blow-off sells with the see-saw ON (c20 > 0) read −2.63% OOS on
  2024–26 (2/56 picks hold); with it OFF +0.64% / +0.41% at 20d (t 0.8 /
  1.9) and +5.6% / +1.7% at 60d — thin (38–54 OOS leg-events), below its
  +1.5…2.0% in-sample figure, NOT a trading rule at the 20d blend. The
  see-saw is an AVOIDANCE filter, never a mean-adder: don't buy the wash
  while it's OFF (the buy rule), don't sell the index's top while it's
  ON. THE CONTROL ON THE SHIPPED BUY (the same tests): the wash's
  selected mean is no better with the real see-saw (+3.78%) than with a
  time-shifted one (+4.33%) or none (+3.54%) — its value is the year
  count (4/5 vs 3/5) and the avoidance; and its edge is
  2024–26-CONCENTRATED — picks from 2021–23 read +4.42% OOS on 2024–26,
  picks from 2024–26 read −0.27% on 2021–23 (the by-year table agrees:
  2021–23 ≈ +0.2%, 2024–25 ≈ +4.9%). OPEN LEADS (measured once, NOT
  tested for robustness): a no-action mark on the standalone index
  top-tail sells while the see-saw is ON; backfilling pre-2020 yields so
  the trailing-year level can see 2020. (A bond BUY at the year-low
  mirror turn measured +0.19% / +1.33% / +3.04% at 20 / 60 / 120d, n=64
  bench episodes — RETRACTED the same day: it buys the bond at a low
  yield, against the user's axiom.)
  **THE LEVEL RE-THINK (2026-11-30, user-directed "when local bond yield
  is low, should consider sell not buy, totally re-thinking the logic").**
  The axiom is the rule's STRUCTURE: the BOND leg's stance follows the
  yield's LEVEL, the INDEX leg follows its own wash. "Low" = the yield's
  POSITION in its trailing-year range (`attach_yield_level`'s `pos`, 0 =
  the low, 1 = the high — it adapts to the level regime; an absolute
  threshold would have called all of 2025–26 "low" while the bond still
  rose): at or below `HP_DEBT_BOND_SELL_POS = 1/3` the bond is SOLD —
  never bought as the wash's hedge (the event is BUY index / SELL bond);
  above it, bought as the hedge (BUY index / BUY bond). The bond witness's
  `action` + `bond_stance` / `yield_range_pos` carry it on every event;
  the index trigger (veto + see-saw ON) is unchanged. THE LEVEL MATRIX
  (`temp_scripts/hp_debt_level_matrix_study_2026-11-30.py` +
  `hp_debt_rethink_study_2026-11-30.py` — the 10Y x the 4 flagships;
  bond figures = what a HOLDER makes): the first cut's wash bought the
  bond with the yield in the BOTTOM THIRD of its range on 66% of its
  events (median 25%), and there the bond leg is worth least — by zone,
  low / mid / high: the INDEX leg +2.78% / +1.00% / +0.80% (hit 76 / 65 /
  68%), the BOND leg +0.05% / +0.16% / +0.21% (hit 60 / 91 / 100%);
  across ALL days the bond's forward return ranks with the level at every
  horizon (60d +1.04% / 79% at the low end, +1.33% / 95% mid, +1.59% /
  98% at the high end; risk-adjusted 0.74 vs 1.77; 120d +2.15 / +2.34 /
  +3.22%). THE AXIOM HOLDS AS A RANKING, NOT AS A SHORT: the bond still
  rises in the low zone in 5 of 6 years (2025 the exception: −0.06% /
  −0.08% / −0.19%), a seller wins 11–40% of the time at every horizon to
  120d, in every direction (low & falling / flat / rising), every
  year-low-FLOOR regime (falling / flat) and every CN–US 10Y spread
  regime (the one negative cell, spread −100…−50bp, is a single 2022
  stretch, n=92) — "confirmed tops" (the yield X = 5 / 10 / 15bp off its
  year low after touching it) are followed by bond rallies too (the
  seller's win rate at 60d 21 / 11 / 17%) — so the sell is the pair's
  STANCE, never a stand-alone short rule (the family's gate would not
  pass one). SELLING THE BOND TO BUY STOCKS loses outright at low yields
  in 4 of 6 years (60d stock-minus-bond −5.7 / −3.7 / −6.3 / −11.9% in
  2021 / 22 / 23 / 26; +2.8 / +8.2% in 2024 / 25) — the rotation's edge
  at the wash is the index LEG. TWO MORE CELLS OF THE MATRIX: the index's
  best state is a HIGH yield that is FALLING (+0.74% / 65% blend20 — the
  high-yield turn's state; at the turn events themselves +0.85% / 63%,
  but late-2022-driven and −0.78% / 22% in 2023 — too thin for an
  unconditional index co-buy; it stays a conditional join), and the
  index's worst states are a low / mid yield with the see-saw OFF (60d
  −5.0% / 33%, −5.9% / 15%) — a REGIME, not a trigger: episode-first the
  state reads −0.17% / +0.21% (20d / 60d for the seller), inside the
  time-shifted placebo range. The wash's own year split stands (the
  low-zone wash: the index +5.4% / +5.1% in 2024 / 25, +0.3% / −0.2% in
  2022 / 23).
  **THE LOGIC ANCHOR + THE RECENT-HIGH DETERMINATION (2026-11-30
  (later), user-directed "add a logic anchor that set one curve as
  anchor, then another curve as next that should be anchor signal date
  or in any next 5d to trigger, for now just implement for debt" +
  "if debt yield is recently high should buy, otherwise sell" + "not
  necessarily rsi, study more …" + "performance evaluation that should
  do forecast once both signals are trigger"; the study
  `temp_scripts/hp_debt_recent_state_study_2026-11-30.py` + the readout
  `hp_debt_anchor_readout_2026-11-30.py`).** The YIELD curve ANCHORS:
  its signal date D opens [D, D + `HP_DEBT_ANCHOR_WINDOW` = 5 trading
  rows] and the INDEX leg is the NEXT curve — its capitulation trigger
  is kept only inside the window (`_commons/anchor.py::
  anchor_window_mask`, the ma_cross cummax vocabulary WITHOUT the
  shift — diff 0 = the same day, so the shipped same-day AND is the
  window's diff-0 case). THE EVENT — and the measured forecast (the
  forward blend behind the performance snapshots) — STAMPS ON THE
  INDEX TRIGGER DAY T, the first day BOTH signals have triggered
  (user-directed; the study measured the window-added events at
  +0.802% / hit 64% from T vs −1.270% / hit 23% from the anchor day D
  — measuring from D would front-run the forecast by the 1..5-row
  drift). The wash's yield-side conditions became ANCHOR SIGNAL
  CLASSES, strongest first: the rally rungs 2/1.5/1σ (windowed) + the
  RECENT-HIGH RSI ENTRY + none (the loosest at-least rung); the
  determination of "recently high" was STUDIED ACROSS FAMILIES
  (trailing-range position, z-vs-mean, Wilder RSI on the yield, ROC /
  MA crosses / MACD, short point-in-time bands — RSI one candidate,
  not an assumption): the winner = WILDER RSI ON THE YIELD LEVEL at
  DEBT-SPECIFIC windows 30 primary / 25 secondary (NOT the equity grid
  10/14; the equity-default 14 measured weaker, 12–13/14 legs), the
  state = the RSI in the top `HP_DEBT_RSI_TAILS` = 2/5% of its own
  shifted 252-row history (fetch `attach_yield_rsi`, columns
  `yrsi_w{w}` / `ybar_*` / `yhi*` states / `yhie*` entries — high RSI
  on a yield = the yield stretched high = the bond at its all-year LOW
  price, the BUY polarity; the price-image RSI is the trap, it
  saturates and flips the sign). The state evidence: rsi30 top-2%
  +0.104% t +6.18 14/14 legs; as the pair anchor class (index
  capitulation within ≤5 rows of the entry, veto + see-saw under):
  n=66, index +1.18% / hit 71%, bond +0.246% / hit 100% — the
  BOTH-CHEAP CORNER. The frequency floor re-picked the winners: rally2w
  20 cells / rally1w 13 / none 20 / rally1.5w 1 / rsi25t5 2 (56 cells /
  255 events, was 253 same-day-only). THE BOND STANCE switched from the
  range-position zone to the determination (user-directed): BUY the
  bond iff the yield-level RSI(30) reads its top-2% state within the
  anchor window at the event (`members.py::_recent_high` — the index
  trigger can lag the yield's signal, so the state counts across the
  window), SELL otherwise; the shipped split: 13 buy (every one
  `recent_high: true`) / 242 sell of the 255 wash events, the
  `yield_range_pos` kept as witness context (`HP_DEBT_BOND_SELL_POS`
  retired from the stance, the config comment records the prior
  evidence). The asymmetry checks mirror the window (the selloff rungs
  windowed). Rebuild: `--debt-only --force` (~3 min; the resident
  `server_cluster.llm` holds ~22 GiB VRAM — pass
  `ANALYZE_MIN_GPU_GB=8`, the pre-check's sanctioned env override, for
  the small debt frames); the snapshot harness proves the INDUSTRY
  side untouched (only the debt_* sections differ).
  **Witnesses** — `hp_debt_wash`: `hp_rsi_witness_leg_a` (the index, at
  the start of its deepest-alive breach run, the event's full
  confidence, carrying the event-day premium as CONTEXT — the premium
  keeps its 10Y risk-free leg whatever leg the pair rides) +
  `hp_debt_witness_yield` (5839 — the BOND leg: `yield_z` vs the event's
  rally rung `yield_z_bar` with `rally_margin_z` ≥ 0 on a rally rung /
  `rally_required` False on the none rung, PLUS `yield_dlo_bp`, the
  pair's `seesaw_corr`, and since the recent-high determination its
  `action` = `bond_stance` — buy iff the yield's `recent_high` state
  (the RSI(30) top-2% of its own history) within the `recent_window` = 5
  rows at the event, sell otherwise — with `rsi_window` / `rsi_tail` /
  `yield_rsi` / `yield_rsi_bar` (the gauge + its own bar) and
  `yield_range_pos` as context).
  `hp_debt_yield_high`: `hp_debt_witness_level`
  (5841 — the bought leg: its yield vs the band high, `high_streak_run`,
  `recent_high` context)
  + `hp_rsi_witness_leg_a` (the pair's other leg, `index_washed`). The
  API's member-context passthrough + the history panel's caption render
  them. **The market's registered cells map to the trio_wash rules
  ONLY** (`SOURCED_MARKET_SUBS`); 沪深300 is both the market code and a
  debt flagship, so its cells carry a DUAL-role marker
  (`standalone/register.py` → `run.py` resolves `leg` / `leg_subs`
  beside the market targeting) — without it the audit's ids-reachability
  check fails on the `000300~<leg>` rules. The measured asymmetry checks
  (logged, never shipped): the SELLOFF wash (under the same veto +
  see-saw), the index blow-off x rich premium, the low-yield SELL both
  ways. Page: Hedge Pairs → Debt toggle
  (`data_viz/src/analysis/pages/HedgePairs/`, `debtMode.ts` — the
  `HP_DEBT_YIELD_LEGS` UI mirror) — NO classification nav in debt mode
  (user-directed "remove classification nav on UI if on debt",
  2026-11-29): the equity leg is picked from the page's own flagship
  chip row; the chart draws the pair's TWO curves only (user-directed
  "only keep two curve, one Benchmark one debt, remove others",
  2026-11-29 — the index benchmark curve + the yield leg, no benchmark
  overlay and NO Benchmark dropdown in debt mode — the rule's two legs
  are the chart's two curves); the chart's **Debt
  dropdown** picks the yield leg (grouped by curve family; re-points
  the pair id, the right-axis level through
  `GET /api/analysis/debt/yield-curve?code=&tenor=` — it serves the
  credit curves too — and the rules / history / markers; the history
  tooltip names the leg through the panel's `codeLabel`).
  **HISTORY (2026-11-29, the first build — why the rally gauge is a
  20-row z and what the legs are):** the yield leg's gauge is the YIELD
  LEVEL's z against its trailing 20-row mean (`yz = (y − MA20)/σ20`,
  ddof 0, carry-free, σ units — one scale on every leg), NOT the price
  image's Wilder RSI(10): RSI is scale-free, folds carry in and
  saturates (above 70 on 66–80% of the 1Y / NCD / T2-1Y legs' days, its
  "top-5%" bar at RSI 96–99, calling a rally on 15–22% of days whose
  yields were HIGHER than 20 rows earlier). Why 20 rows (the literature,
  reproduced): Sihvonen 2024 *Rev. Fin.* "Yield Curve Momentum" —
  past-MONTH returns predict, strongest at short maturities; Stein &
  Sunderam 2018 *JF* — past short-rate changes predict bond excess
  returns through policy gradualism; 华泰 利率趋势择时; 国债期货量化系列.
  In the data every ≤ 20-row gauge is consistent (13–14/14 legs both
  sides) and every ≥ 60-row one mean-reverts — the short-term bond
  trend lives inside one month. The 2026-11-29 study
  (`temp_scripts/hp_debt_leg_trend_study_2026-11-29.py`): the
  single-leg index wash +0.14% (no edge); the wash while the yield leg
  rallies ≥ 2σ +1.52% (n=36, hit 61%), monotone down to −1.34% while it
  sells off — a flight-to-quality wash under easing expectations. THE
  POLICY REGIME (a finding, NOT a trigger): the gauge works while the
  7D OMO rate is moving (the wash +2.2%, t 3.7) and has no edge on hold
  (n=4–14) — the 2026 negative year was that phase; robust across
  60/120/250-row "active" windows with the PERSISTENT policy steps (the
  raw `stats.debt_omo.omo_rate` carries transient holiday 14D
  operations — filter steps that revert within 40 rows). THE INDEX-TAIL
  CAP: with the family's full 1…20% ladder the floor was paid by
  loosening the INDEX tail to 15–20% (never measured) and the pooled
  tier rejected the side (3/6 years); inside the cap it was paid on the
  yield bar (+1.05%, t 8.4, n=565, 5/6 years). **Which debt type as the
  leg — the curves study** (`temp_scripts/hp_debt_curves_study_
  2026-11-29.py`, all 40 ChinaBond curve x tenor candidates,
  user-directed "besides treasury, there are other types of debt,
  study them"): the GRADES inside a credit family are indistinguishable
  (every column within ±0.03 of its siblings); the TENOR / TYPE is what
  differs — the 1Y / NCD legs are LIQUIDITY gauges (same-day
  corr(index return, Δy) ≈ 0.0…0.10, image vol 0.4%), the 5Y+ legs the
  duration see-saw (+0.15…+0.22; the credit curves track the 5Y
  treasury) — so one flagship grade per family ships.
- (REMOVED 2026-12-09 with the signal-amplification feature: the ERP
  AMPLIFIER — the premium as a MARKET-level valuation state merged per
  DATE onto every code, `signal_amplification/erp_anatomy.py` parent
  `erp` = 3 / `signal_amplifier_erp`, source `AMP_ERP_SOURCE_CODE`
  沪深300. As a stand-alone trigger it had no edge at the 20-day
  horizon; the amplifier measurement lives in `temp_scripts/
  erp_signal_vs_amplifier_study_2026-11-29.py` — do not re-introduce
  without a new study.)
- **Component-frame invariant** (`fetch_hedge_pair_components`): ONE
  row per (code, date) — the flagship closes include 000300, which is
  also the market series; carried twice it multiplied every industry
  pair row ×4 and corrupted the market's RSI (the 2026-11-29 first
  force run). The market code is dropped from the appended legs and a
  duplicated key logs loudly.
- **Order**: step 9 `analysis.debt_analytics` BEFORE step 10
  `analysis_signals` — both consumers read the premium table.
