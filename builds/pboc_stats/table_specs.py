"""builds.pboc_stats.table_specs — the parse + write specification of the
five PBoC monthly statistics tables.

Each source table (``temps/pboc_stats/pboc_stats_{slug}_{year}.csv``) is a
bilingual, irregular grid that the PBoC publishes in ONE of two layouts:

  ``months_in_rows``   (afre_flow) — one row per month (the month token
                       ``2026.01`` in column 0), one column per item; the
                       Chinese item names sit on a header row under 月份.
  ``months_in_cols``   (every other table) — one row per item, one column
                       group per month under a month-token header row;
                       a month carries 1 value column (the survey, the
                       overseas table) or 2 (AFRE stock: 存量 + 增速; the
                       reserve table: 亿美元 + 亿SDR).

A ``ColumnSpec`` is one source ITEM — a row of the months-in-cols layout,
or a column of the months-in-rows layout — and the DB column(s) it feeds
(one per value column of a month). Items are matched by their CHINESE
label: the label cells are normalized (NBSP / whitespace stripped,
fullwidth parentheses folded) and the longest spec key that PREFIXES the
normalized label wins — ``货币和准货币`` before ``货币``,
``单位活期存款`` before ``活期存款`` — so an English label, a row
number (``1.``) or a spelling drift in the English half never misroutes
an item. The source prints October as ``2026.1``; the month tokens are
read in order and a token that does not advance is the next month.

Appendix blocks (a SECOND month-token header row further down a file —
the 2025 survey table's comparable-caliber M1 for the 2024 month-ends)
are parsed with the table's ``appendix`` specs ONLY, so an appendix row
labelled like a main item (``流通中货币`` in the 2022–24 files' note
block) can never overwrite a main-table value.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

from builds._commons.units import YUAN_PER_WANYI, YUAN_PER_YI


class ColumnSpec(BaseModel):
    """One source item → the DB column(s) it feeds."""
    #: The normalized Chinese label the item's label must start with
    #: ("" = an unlabeled row, matched by ``value_suffix`` instead).
    key: str
    #: One DB column per value column of a month, in the source's order.
    cols: tuple[str, ...]
    #: Multiplier applied to the parsed number (the appendix prints a
    #: growth rate as a decimal; the column stores %).
    scale: float = 1.0
    #: An unlabeled row whose value cells carry ``<number><suffix>`` (the
    #: reserve table's gold-weight row: ``7419万盎司``) — the number is
    #: parsed after stripping the suffix.
    value_suffix: Optional[str] = None


class TableSpec(BaseModel):
    """One PBoC statistics table: its source slug, target table, layout
    and item specs."""
    slug: str
    #: The Chinese table title (log lines only).
    title: str
    table: str
    layout: Literal["months_in_rows", "months_in_cols"]
    cols: tuple[ColumnSpec, ...]
    appendix: tuple[ColumnSpec, ...] = ()
    #: The 2026-12-09 unit consolidation: the DB columns that store
    #: **yuan** — the frame scales them from the source's unit at load
    #: (亿元 → ×YUAN_PER_YI, 万亿元 → ×YUAN_PER_WANYI) so every build
    #: writes currency quantities in 元. Growth-% columns and the
    #: foreign-denominated reserve table (亿美元 / 亿SDR / 万盎司 —
    #: never rescaled) stay out of the map.
    yuan_scale_by_col: dict[str, float] = {}

    @property
    def source_cols(self) -> tuple[str, ...]:
        """The DB columns the source itself fills (declared order)."""
        return tuple(c for spec in self.cols for c in spec.cols) + tuple(
            c for spec in self.appendix for c in spec.cols)


AFRE_FLOW: TableSpec = TableSpec(
    slug="afre_flow", title="社会融资规模增量统计表", table="stats.pboc_afre_flow",
    layout="months_in_rows",
    cols=(
        ColumnSpec(key="社会融资规模增量", cols=("afre_flow",)),
        ColumnSpec(key="人民币贷款", cols=("afre_rmb_loans",)),
        ColumnSpec(key="外币贷款(折合人民币)", cols=("afre_fx_loans",)),
        ColumnSpec(key="委托贷款", cols=("afre_entrusted_loans",)),
        ColumnSpec(key="信托贷款", cols=("afre_trust_loans",)),
        ColumnSpec(key="未贴现银行承兑汇票", cols=("afre_undiscounted_ba",)),
        ColumnSpec(key="企业债券", cols=("afre_corporate_bonds",)),
        ColumnSpec(key="政府债券", cols=("afre_government_bonds",)),
        ColumnSpec(key="非金融企业境内股票融资", cols=("afre_equity_financing",)),
        ColumnSpec(key="存款类金融机构资产支持证券", cols=("afre_abs",)),
        ColumnSpec(key="贷款核销", cols=("afre_loans_written_off",)),
    ),
    # source unit: 亿元 (the file's 单位：亿元人民币 row)
    yuan_scale_by_col={
        "afre_flow": YUAN_PER_YI, "afre_rmb_loans": YUAN_PER_YI,
        "afre_fx_loans": YUAN_PER_YI, "afre_entrusted_loans": YUAN_PER_YI,
        "afre_trust_loans": YUAN_PER_YI, "afre_undiscounted_ba": YUAN_PER_YI,
        "afre_corporate_bonds": YUAN_PER_YI, "afre_government_bonds": YUAN_PER_YI,
        "afre_equity_financing": YUAN_PER_YI, "afre_abs": YUAN_PER_YI,
        "afre_loans_written_off": YUAN_PER_YI,
    },
)

AFRE_STOCK: TableSpec = TableSpec(
    slug="afre_stock", title="社会融资规模存量统计表", table="stats.pboc_afre_stock",
    layout="months_in_cols",
    cols=(
        ColumnSpec(key="社会融资规模存量", cols=("afre_stock", "afre_stock_growth_pct")),
        ColumnSpec(key="人民币贷款", cols=("afre_rmb_loans_stock", "afre_rmb_loans_growth_pct")),
        ColumnSpec(key="外币贷款(折合人民币)", cols=("afre_fx_loans_stock", "afre_fx_loans_growth_pct")),
        ColumnSpec(key="委托贷款", cols=("afre_entrusted_loans_stock", "afre_entrusted_loans_growth_pct")),
        ColumnSpec(key="信托贷款", cols=("afre_trust_loans_stock", "afre_trust_loans_growth_pct")),
        ColumnSpec(key="未贴现银行承兑汇票", cols=("afre_undiscounted_ba_stock", "afre_undiscounted_ba_growth_pct")),
        ColumnSpec(key="企业债券", cols=("afre_corporate_bonds_stock", "afre_corporate_bonds_growth_pct")),
        ColumnSpec(key="政府债券", cols=("afre_government_bonds_stock", "afre_government_bonds_growth_pct")),
        ColumnSpec(key="非金融企业境内股票", cols=("afre_equity_financing_stock", "afre_equity_financing_growth_pct")),
        ColumnSpec(key="存款类金融机构资产支持证券", cols=("afre_abs_stock", "afre_abs_growth_pct")),
        ColumnSpec(key="贷款核销", cols=("afre_loans_written_off_stock", "afre_loans_written_off_growth_pct")),
    ),
    # source unit: 万亿元 — the only table in the family a trillion scale
    yuan_scale_by_col={
        "afre_stock": YUAN_PER_WANYI, "afre_rmb_loans_stock": YUAN_PER_WANYI,
        "afre_fx_loans_stock": YUAN_PER_WANYI, "afre_entrusted_loans_stock": YUAN_PER_WANYI,
        "afre_trust_loans_stock": YUAN_PER_WANYI, "afre_undiscounted_ba_stock": YUAN_PER_WANYI,
        "afre_corporate_bonds_stock": YUAN_PER_WANYI, "afre_government_bonds_stock": YUAN_PER_WANYI,
        "afre_equity_financing_stock": YUAN_PER_WANYI, "afre_abs_stock": YUAN_PER_WANYI,
        "afre_loans_written_off_stock": YUAN_PER_WANYI,
    },
)

OFFICIAL_RESERVE: TableSpec = TableSpec(
    slug="official_reserve", title="官方储备资产", table="stats.pboc_official_reserve",
    layout="months_in_cols",
    # NO yuan_scale_by_col — the table is foreign-denominated (亿美元 /
    # 亿SDR / 万盎司) and stays exactly as the PBoC publishes it.
    cols=(
        ColumnSpec(key="外汇储备", cols=("reserve_fx", "reserve_fx_sdr")),
        ColumnSpec(key="基金组织储备头寸", cols=("reserve_imf_position", "reserve_imf_position_sdr")),
        ColumnSpec(key="特别提款权", cols=("reserve_sdr_holdings", "reserve_sdr_holdings_sdr")),
        ColumnSpec(key="黄金", cols=("reserve_gold", "reserve_gold_sdr")),
        # the gold WEIGHT row: unlabeled, every cell "<weight>万盎司"
        ColumnSpec(key="", cols=("reserve_gold_10k_oz",), value_suffix="万盎司"),
        ColumnSpec(key="其他储备资产", cols=("reserve_other", "reserve_other_sdr")),
        ColumnSpec(key="合计", cols=("reserve_total", "reserve_total_sdr")),
    ),
)

DEPOSITORY_CORP_SURVEY: TableSpec = TableSpec(
    slug="depository_corp_survey", title="存款性公司概览", table="stats.pboc_depository_corp_survey",
    layout="months_in_cols",
    cols=(
        ColumnSpec(key="国外净资产", cols=("net_foreign_assets",)),
        ColumnSpec(key="国内信贷", cols=("domestic_credit",)),
        ColumnSpec(key="对政府债权(净)", cols=("claims_on_government",)),
        ColumnSpec(key="对非金融部门债权", cols=("claims_on_nonfin_sectors",)),
        ColumnSpec(key="对其他金融部门债权", cols=("claims_on_other_fin_sectors",)),
        ColumnSpec(key="货币和准货币", cols=("m2",)),
        ColumnSpec(key="货币", cols=("m1",)),
        ColumnSpec(key="流通中货币", cols=("m0",)),
        ColumnSpec(key="单位活期存款", cols=("corporate_demand_deposits",)),
        ColumnSpec(key="活期存款", cols=("demand_deposits",)),
        ColumnSpec(key="非银行支付机构客户备付金", cols=("payment_provisions",)),
        ColumnSpec(key="准货币", cols=("quasi_money",)),
        ColumnSpec(key="单位定期存款", cols=("corporate_time_deposits",)),
        ColumnSpec(key="定期存款", cols=("time_deposits",)),
        ColumnSpec(key="个人存款", cols=("personal_deposits",)),
        ColumnSpec(key="其他存款", cols=("other_deposits",)),
        ColumnSpec(key="不纳入广义货币的存款", cols=("deposits_excluded_m2",)),
        ColumnSpec(key="债券", cols=("bonds",)),
        ColumnSpec(key="实收资本", cols=("paid_in_capital",)),
        ColumnSpec(key="其他(净)", cols=("other_items_net",)),
    ),
    # source unit: 亿元 (the file's embedded 单位 row) — the balance
    # columns only; the derived YoY % columns are ratios (scale-invariant)
    yuan_scale_by_col={
        "net_foreign_assets": YUAN_PER_YI, "domestic_credit": YUAN_PER_YI,
        "claims_on_government": YUAN_PER_YI, "claims_on_nonfin_sectors": YUAN_PER_YI,
        "claims_on_other_fin_sectors": YUAN_PER_YI, "m2": YUAN_PER_YI,
        "m1": YUAN_PER_YI, "m0": YUAN_PER_YI,
        "corporate_demand_deposits": YUAN_PER_YI, "demand_deposits": YUAN_PER_YI,
        "payment_provisions": YUAN_PER_YI, "quasi_money": YUAN_PER_YI,
        "corporate_time_deposits": YUAN_PER_YI, "time_deposits": YUAN_PER_YI,
        "personal_deposits": YUAN_PER_YI, "other_deposits": YUAN_PER_YI,
        "deposits_excluded_m2": YUAN_PER_YI, "bonds": YUAN_PER_YI,
        "paid_in_capital": YUAN_PER_YI, "other_items_net": YUAN_PER_YI,
        "m1_comparable_balance": YUAN_PER_YI,
    },
    # the 2025 file's appendix: the retrospectively revised M1 for the 2024
    # month-ends — its balance (亿元) and the PBoC's own YoY (a decimal → %)
    appendix=(
        ColumnSpec(key="余额(亿元)", cols=("m1_comparable_balance",)),
        ColumnSpec(key="同比增速", cols=("m1_comparable_yoy_pct",), scale=100.0),
    ),
)

OVERSEAS_RMB_ASSETS: TableSpec = TableSpec(
    slug="overseas_rmb_assets", title="境外机构和个人持有境内人民币金融资产情况",
    table="stats.pboc_overseas_rmb_assets",
    layout="months_in_cols",
    cols=(
        ColumnSpec(key="股票", cols=("overseas_equities",)),
        ColumnSpec(key="债券", cols=("overseas_bonds",)),
        ColumnSpec(key="贷款", cols=("overseas_loans",)),
        ColumnSpec(key="存款", cols=("overseas_deposits",)),
    ),
    # source unit: 亿元 — overseas_total derives AFTER the scale (sum of
    # the scaled components), so it needs no entry of its own
    yuan_scale_by_col={
        "overseas_equities": YUAN_PER_YI, "overseas_bonds": YUAN_PER_YI,
        "overseas_loans": YUAN_PER_YI, "overseas_deposits": YUAN_PER_YI,
    },
)

#: The family, in build + display order (AFRE → money & credit → reserves
#: → overseas holdings).
TABLE_SPECS: tuple[TableSpec, ...] = (
    AFRE_FLOW, AFRE_STOCK, DEPOSITORY_CORP_SURVEY, OFFICIAL_RESERVE, OVERSEAS_RMB_ASSETS,
)
TABLE_SPEC_BY_SLUG: dict[str, TableSpec] = {spec.slug: spec for spec in TABLE_SPECS}

IDENTITY_TABLE = "stats.pboc_monthly_identity"

#: Derived in the converter (never in the API): the money growth and the
#: overseas four-way total.
DERIVED_COLS: dict[str, tuple[str, ...]] = {
    "depository_corp_survey": ("m0_yoy_pct", "m1_yoy_pct", "m2_yoy_pct"),
    "overseas_rmb_assets": ("overseas_total",),
}


def frame_cols(spec: TableSpec) -> list[str]:
    """The column order the build emits for one table: date, the source
    columns, then the derived ones."""
    return ["date", *spec.source_cols, *DERIVED_COLS.get(spec.slug, ())]
