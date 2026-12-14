-- ============================================================================
--  static.docs seed — the Macro page's CN-region MONTHLY panels: the PBoC's
--  monthly statistical tables (stats.v_pboc_monthly, builds.pboc_stats) —
--  AFRE flow + stock, money aggregates + growth, credit, official reserve
--  assets, overseas RMB holdings.
--  This file is the 'ui.pboc.' prefix's full re-sync (DELETE + INSERT).
--  AI-Ask series NAMES are byte-identical to the plotted ECharts series
--  names (theme/chart-palette — the PBoC series constants).
-- ============================================================================

DELETE FROM static.docs WHERE doc_id LIKE 'ui.pboc.%';

INSERT INTO static.docs (doc_id, title, intro, series, notes, ordinal) VALUES
(
  'ui.pboc.afre-flow',
  NULL,
  '社会融资规模增量 — the Aggregate Financing to the Real Economy (AFRE), monthly flow: the total financing the real economy raised from the financial system in the month, in 亿元 (100M yuan). It is China''s headline monthly credit print (published around the 10th–15th for the prior month). The ten items are stacked: RMB loans (bank credit, normally the core of the flow), government bonds (Treasury and local-government bonds — since 2020 the swing factor: a government-bond-led month is a fiscal, not a credit, impulse), corporate bonds, equity financing by non-financial enterprises, the shadow items (entrusted loans, trust loans, undiscounted bankers'' acceptances — negative = shadow financing shrinking), asset-backed securities and loans written off. The total line is the PBoC''s official aggregate; the table heads its items 其中 ("of which"), a PARTIAL breakdown, so the stack tops out just under it. Read: January and quarter-start months spike (banks front-load lending — the 开门红 effect); RMB loans weak while government bonds are strong = fiscal-led financing (October 2026: government bonds 11,835 亿 against an RMB-loan flow of −5,846); persistent negatives in the shadow items = deleveraging. Month-end calendar, from 2020-01.',
  '[
    {"key": "afre_rmb_loans", "name": "RMB loans", "unit": "亿元", "description": "人民币贷款 — bank credit to the real economy in the month; normally the largest item of the flow"},
    {"key": "afre_fx_loans", "name": "Foreign-currency loans", "unit": "亿元", "description": "外币贷款（折合人民币）— foreign-currency loans converted to RMB; small, moves with the exchange-rate expectation"},
    {"key": "afre_entrusted_loans", "name": "Entrusted loans", "unit": "亿元", "description": "委托贷款 — loans routed through a bank on behalf of a third party (a shadow-banking item); negative = outstanding entrusted loans shrinking"},
    {"key": "afre_trust_loans", "name": "Trust loans", "unit": "亿元", "description": "信托贷款 — trust-company loans (a shadow-banking item); persistently negative since the 2018 crack-down"},
    {"key": "afre_undiscounted_ba", "name": "Undiscounted acceptances", "unit": "亿元", "description": "未贴现银行承兑汇票 — bankers'' acceptances not yet discounted at a bank; volatile"},
    {"key": "afre_corporate_bonds", "name": "Corporate bonds", "unit": "亿元", "description": "企业债券 — net corporate-bond financing (net financing of corporate bonds)"},
    {"key": "afre_government_bonds", "name": "Government bonds", "unit": "亿元", "description": "政府债券 — net Treasury + local-government bond financing; the fiscal swing factor of the aggregate"},
    {"key": "afre_equity_financing", "name": "Equity financing", "unit": "亿元", "description": "非金融企业境内股票融资 — domestic equity financing by non-financial enterprises"},
    {"key": "afre_abs", "name": "Asset-backed securities", "unit": "亿元", "description": "存款类金融机构资产支持证券 — ABS of depository institutions"},
    {"key": "afre_loans_written_off", "name": "Loans written off", "unit": "亿元", "description": "贷款核销 — loans written off, an item of the PBoC''s table"},
    {"key": "afre_flow", "name": "AFRE flow (total)", "unit": "亿元", "description": "社会融资规模增量 — the official monthly aggregate; above the stack by the financing the table does not itemize"}
  ]'::jsonb,
  '[
    {"key": "ofWhich", "text": "The items are 其中 (of which) — a partial breakdown: the gap between the stack top and the total line is financing the table does not itemize, not a data error."},
    {"key": "seasonality", "text": "January and quarter-start months spike as banks front-load lending; compare a month with the same month a year earlier rather than with its neighbour."}
  ]'::jsonb,
  0
),
(
  'ui.pboc.afre-stock',
  NULL,
  '社会融资规模存量 — the OUTSTANDING stock of social financing in 万亿元 (trillion yuan): the accumulated level behind the monthly flow. Its year-on-year growth (dashed, right axis, the PBoC''s published figure) is the credit-growth gauge policy watches — the PBoC''s own benchmark is growth broadly matching nominal GDP. The same ten items as the flow panel are stacked: RMB loans are about 60% of the stock throughout; the government-bond share widened from roughly 15% in 2020 to about 23% by 2026 (government borrowing outgrowing corporate borrowing — the post-2023 pattern) while corporate bonds and the shadow items lost share. The total line is the official aggregate (the items are 其中, of which). Month-end calendar, from 2020-01.',
  '[
    {"key": "afre_rmb_loans_stock", "name": "RMB loans", "unit": "万亿元", "description": "Outstanding RMB loans — about 60% of the stock"},
    {"key": "afre_fx_loans_stock", "name": "Foreign-currency loans", "unit": "万亿元", "description": "Outstanding foreign-currency loans (RMB equivalent)"},
    {"key": "afre_entrusted_loans_stock", "name": "Entrusted loans", "unit": "万亿元", "description": "Outstanding entrusted loans (shadow banking)"},
    {"key": "afre_trust_loans_stock", "name": "Trust loans", "unit": "万亿元", "description": "Outstanding trust loans (shadow banking)"},
    {"key": "afre_undiscounted_ba_stock", "name": "Undiscounted acceptances", "unit": "万亿元", "description": "Outstanding undiscounted bankers'' acceptances"},
    {"key": "afre_corporate_bonds_stock", "name": "Corporate bonds", "unit": "万亿元", "description": "Outstanding corporate bonds"},
    {"key": "afre_government_bonds_stock", "name": "Government bonds", "unit": "万亿元", "description": "Outstanding Treasury + local-government bonds — the share that widens when government borrowing leads"},
    {"key": "afre_equity_financing_stock", "name": "Equity financing", "unit": "万亿元", "description": "Outstanding domestic equity financing of non-financial enterprises"},
    {"key": "afre_abs_stock", "name": "Asset-backed securities", "unit": "万亿元", "description": "Outstanding ABS of depository institutions"},
    {"key": "afre_loans_written_off_stock", "name": "Loans written off", "unit": "万亿元", "description": "Cumulative loans written off"},
    {"key": "afre_stock", "name": "AFRE stock (total)", "unit": "万亿元", "description": "社会融资规模存量 — the official outstanding aggregate"},
    {"key": "afre_stock_growth_pct", "name": "AFRE stock YoY", "unit": "%", "description": "The published year-on-year growth of the stock — China''s broad-credit growth rate"}
  ]'::jsonb,
  '[
    {"key": "growthRead", "text": "The dashed line is the stock''s year-on-year growth on the right axis: a rising rate = credit impulse easing, a falling one = credit tightening even while the stock level keeps growing."},
    {"key": "ofWhich", "text": "The items are 其中 (of which) — their sum sits just under the official total."}
  ]'::jsonb,
  0
),
(
  'ui.pboc.money',
  NULL,
  'The money aggregates of the depository corporations survey (存款性公司概览) — month-end balances in 亿元: M2 (货币和准货币, broad money: cash plus deposits of every kind), M1 (货币, narrow money), 准货币 (quasi money = M2 − M1: time and savings deposits) on the left axis, and M0 (流通中货币, cash in circulation — two orders of magnitude smaller) on the right. The vertical markLine is the PBoC''s REDEFINITION of M1 from January 2025: personal demand deposits and non-bank payment institutions'' customer provisions (备付金) were added to M1, so the M1 level jumps about 68% and quasi money drops by the same amount with no economic meaning — the two sides of the line are different calibers (see the money-growth panel for the comparable growth rates). M0 is strongly seasonal — cash demand peaks every January ahead of Chinese New Year.',
  '[
    {"key": "m2", "name": "M2", "unit": "亿元", "description": "货币和准货币 — broad money: M1 + quasi money"},
    {"key": "m1", "name": "M1", "unit": "亿元", "description": "货币 — narrow money; redefined from 2025-01 (personal demand deposits + payment provisions added): the level is not comparable across the markLine"},
    {"key": "quasi_money", "name": "Quasi money", "unit": "亿元", "description": "准货币 — M2 minus M1 (time and savings deposits); drops mechanically at the 2025-01 M1 redefinition"},
    {"key": "m0", "name": "M0", "unit": "亿元", "description": "流通中货币 — cash in circulation (right axis); seasonal, peaking every January"}
  ]'::jsonb,
  '[
    {"key": "m1Redefinition", "text": "From 2025-01 the PBoC widened M1 to personal demand deposits and non-bank payment institutions'' provisions: the M1 level jumps ~68% at the markLine and quasi money falls by the same amount. Do not read the jump as economic."},
    {"key": "identity", "text": "M2 = M1 + quasi money on the left axis; M0 is a component of M1, drawn on its own axis because of its scale."}
  ]'::jsonb,
  0
),
(
  'ui.pboc.money-growth',
  NULL,
  'Year-on-year growth of M2 / M0 / M1 in %: the month''s level against the level twelve months earlier, computed in builds.pboc_stats. M1 is drawn in TWO CALIBERS around the PBoC''s January-2025 redefinition (personal demand deposits + non-bank payment provisions added): the dashed line is the OLD definition — it stops at the last month the PBoC published a comparable balance; the solid line is the REVISED caliber — the PBoC''s own comparable-caliber growth for those 2024 months (the survey''s appendix, both ends on the new definition), then the new-definition growth, which the build measures against those comparable 2024 bases so the break never reads as a surge. Through 2024 the two calibers told different stories: old-definition M1 growth ran negative (commonly read as corporate deposits migrating to time deposits and wealth management) while the comparable caliber stayed slightly positive. Growth is seasonally noisy in January (the M0 spike is cash demand ahead of Chinese New Year). Month-end calendar, from 2021-01 (the first month with a year-earlier base).',
  '[
    {"key": "m2_yoy_pct", "name": "M2 YoY", "unit": "%", "description": "M2 year on year — broad-money growth"},
    {"key": "m0_yoy_pct", "name": "M0 YoY", "unit": "%", "description": "M0 year on year — cash in circulation; a January spike is seasonal"},
    {"key": "m1_yoy_pct", "name": "M1 YoY (pre-revision caliber)", "unit": "%", "description": "M1 year on year on the OLD definition — through the last month with a comparable balance (dashed)"},
    {"key": "m1_comparable_yoy_pct", "name": "M1 YoY (revised caliber)", "unit": "%", "description": "M1 year on year on the revised definition — the PBoC''s comparable-caliber growth for 2024, then the new-definition growth against comparable bases (solid)"}
  ]'::jsonb,
  '[
    {"key": "twoCalibers", "text": "Dashed = M1 on the pre-2025 definition (ends at the break); solid = the revised caliber, which is the continuous series to follow across the break. Their 2024 gap is a definition gap, not a data revision."},
    {"key": "comparableBase", "text": "The build measures the 2025+ M1 growth against the comparable-caliber 2024 balances the PBoC published, so January 2025 reads +0.4% — the PBoC''s own print — not a jump."},
    {"key": "seasonality", "text": "January growth rates are distorted by the moving Chinese New Year; read the spring months for the trend."}
  ]'::jsonb,
  0
),
(
  'ui.pboc.credit',
  NULL,
  'The claims side of the depository corporations survey (存款性公司概览) — what banks and the other depository corporations HOLD, month-end, in 亿元: claims on government (对政府债权（净）), claims on non-financial sectors (对非金融部门债权 — loans and bonds of enterprises and households, the bulk of domestic credit) and claims on the other financial sectors (对其他金融部门债权 — lending to non-bank financial institutions). The three stack EXACTLY to 国内信贷 (domestic credit, the total line). 国外净资产 (net foreign assets, dashed, right axis) is the external side of the balance sheet — foreign assets less foreign liabilities — the other main asset behind money creation. Read: the government-claims band widening = banks allocating to government bonds as corporate loan demand slows; net foreign assets rising = money creation increasingly backed by the external balance sheet.',
  '[
    {"key": "claims_on_government", "name": "Claims on government", "unit": "亿元", "description": "对政府债权（净）— government bonds held and net credit to government"},
    {"key": "claims_on_nonfin_sectors", "name": "Claims on non-financial sectors", "unit": "亿元", "description": "对非金融部门债权 — loans and bonds of enterprises and households; the bulk of domestic credit"},
    {"key": "claims_on_other_fin_sectors", "name": "Claims on other financial sectors", "unit": "亿元", "description": "对其他金融部门债权 — claims on non-bank financial institutions"},
    {"key": "domestic_credit", "name": "Domestic credit", "unit": "亿元", "description": "国内信贷 — the exact sum of the three claims above"},
    {"key": "net_foreign_assets", "name": "Net foreign assets", "unit": "亿元", "description": "国外净资产 — foreign assets less foreign liabilities (right axis)"}
  ]'::jsonb,
  '[
    {"key": "identity", "text": "Domestic credit = claims on government + claims on non-financial sectors + claims on other financial sectors (the total line hugs the stack top)."},
    {"key": "moneyBacking", "text": "Domestic credit and net foreign assets are the two main assets behind M2 — bonds, paid-in capital and other items (net) make up the rest of the survey''s balance sheet."}
  ]'::jsonb,
  0
),
(
  'ui.pboc.reserve',
  NULL,
  '官方储备资产 — the PBoC''s official reserve assets, month-end, in 亿美元 (100M USD): the foreign-exchange reserve (外汇储备, the dominant line), gold at market value (黄金), the IMF reserve position, SDR holdings and other reserve assets, and their total (合计). The gold WEIGHT (万盎司, dashed, right axis) is the same holding in troy ounces: flat at 6,264 万盎司 through most of 2022, then rising almost every month — the PBoC''s post-2022 gold buying — so the gap between the market-value line and the weight line is the gold price. The foreign-exchange reserve moves with valuation (the dollar, global bond and equity prices) and with intervention; the total is the balance the PBoC also publishes in SDR. The small components (IMF position, SDRs, other) sit near zero beside the forex reserve: toggle 外汇储备 / 合计 off in the legend and the axis rescales to read them.',
  '[
    {"key": "reserve_fx", "name": "Foreign-exchange reserves", "unit": "亿美元", "description": "外汇储备 — the dominant component; moves with valuation and intervention"},
    {"key": "reserve_gold", "name": "Gold (market value)", "unit": "亿美元", "description": "黄金 — the gold holding at market value"},
    {"key": "reserve_gold_10k_oz", "name": "Gold weight (10k oz)", "unit": "万盎司", "description": "The gold holding in 10k troy ounces (right axis, dashed) — flat at 6,264 through most of 2022, rising since"},
    {"key": "reserve_imf_position", "name": "IMF reserve position", "unit": "亿美元", "description": "基金组织储备头寸 — the reserve position in the IMF"},
    {"key": "reserve_sdr_holdings", "name": "SDR holdings", "unit": "亿美元", "description": "特别提款权 — SDR holdings"},
    {"key": "reserve_other", "name": "Other reserve assets", "unit": "亿美元", "description": "其他储备资产 — can run slightly below zero"},
    {"key": "reserve_total", "name": "Total reserve assets", "unit": "亿美元", "description": "合计 — the sum of the components"}
  ]'::jsonb,
  '[
    {"key": "goldWeight", "text": "The dashed gold line is the WEIGHT in 万盎司 on the right axis; the solid gold line is its MARKET VALUE on the left. Their gap is the gold price."},
    {"key": "smallComponents", "text": "IMF reserve position, SDR holdings and other reserve assets are tiny beside the forex reserve: toggle 外汇储备 and 合计 off in the legend to read them."}
  ]'::jsonb,
  0
),
(
  'ui.pboc.overseas',
  NULL,
  '境外机构和个人持有境内人民币金融资产 — the onshore RMB financial assets held by overseas institutions and individuals, month-end, in 亿元: bonds, equities, loans and deposits, with their total on top. It is the foreign-participation gauge of the onshore market — equities are the northbound stock holding, bonds the fixed-income holding through the connect and CIBM channels. Equities and bonds are the two large holdings (roughly 3.2–3.8 万亿元 each by 2026, out of a 10.2 万亿元 total), deposits about 2 万亿元 and loans the smallest. The series publishes one month behind the other PBoC tables; the total is the exact sum of the four holdings (computed in the build). Month-end calendar, from 2020-01.',
  '[
    {"key": "overseas_equities", "name": "Equities", "unit": "亿元", "description": "股票 — onshore equities held by overseas institutions and individuals"},
    {"key": "overseas_bonds", "name": "Bonds", "unit": "亿元", "description": "债券 — onshore bonds held by overseas institutions and individuals"},
    {"key": "overseas_loans", "name": "Loans", "unit": "亿元", "description": "贷款 — onshore loans held by overseas institutions and individuals"},
    {"key": "overseas_deposits", "name": "Deposits", "unit": "亿元", "description": "存款 — onshore deposits held by overseas institutions and individuals"},
    {"key": "overseas_total", "name": "Overseas RMB assets (total)", "unit": "亿元", "description": "The sum of the four holdings"}
  ]'::jsonb,
  '[
    {"key": "lag", "text": "This table publishes one month later than the other PBoC monthly statistics, so its last bar trails the panels above by a month."}
  ]'::jsonb,
  0
);
