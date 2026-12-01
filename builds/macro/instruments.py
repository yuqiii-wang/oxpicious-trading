"""builds.macro.instruments — the macro daily family's instrument registry.

One pydantic carrier per macro instrument: which CSV the downloader
writes (csv_stem — MUST match downloads/macro/gold_silver/_endpoints.py),
its identity fields (name / macro_type + asset_class label codes /
unit / source) and the SMALLINT codes it writes into
stats.macro_identity.

Units are stored RAW as the source publishes them — no conversion
(data-surface domain): Au99.99 in CNY/克, Ag99.99 in CNY/kg, the
COMEX/NYMEX main-continuous series in USD/ozt / USD/MMBtu / USD/bbl,
the crypto series in USD (Binance USDT pair as the USD proxy).
"""
from __future__ import annotations

from pydantic import BaseModel

from _common.labels import MACRO_ASSET_CLASS_CODE, MACRO_TYPE_CODE


class MacroInstrument(BaseModel):
    """One macro daily instrument (identity fields + its source CSV)."""

    code: str
    name: str
    type: str          # MACRO_TYPE_CODE label ('gold' | 'silver' | 'nat_gas' | 'crude_oil' | 'btc' | 'eth')
    asset_class: str   # MACRO_ASSET_CLASS_CODE label ('precious_metal' | 'energy' | 'crypto')
    unit: str
    source: str
    csv_stem: str

    @property
    def macro_type(self) -> int:
        """The static.label_dim 'macro_type' SMALLINT code."""
        return MACRO_TYPE_CODE[self.type]

    @property
    def class_code(self) -> int:
        """The static.label_dim 'asset_class' SMALLINT code."""
        return MACRO_ASSET_CLASS_CODE[self.asset_class]


INSTRUMENTS: tuple[MacroInstrument, ...] = (
    MacroInstrument(
        code="Au99.99", name="上海金99.99", type="gold",
        asset_class="precious_metal",
        unit="CNY/克", source="sge", csv_stem="sge_au99.99",
    ),
    MacroInstrument(
        code="Ag99.99", name="上海银99.99", type="silver",
        asset_class="precious_metal",
        unit="CNY/kg", source="sge", csv_stem="sge_ag99.99",
    ),
    MacroInstrument(
        code="GC", name="COMEX黄金主力连续", type="gold",
        asset_class="precious_metal",
        unit="USD/ozt", source="sina", csv_stem="comex_gc",
    ),
    MacroInstrument(
        code="SI", name="COMEX白银主力连续", type="silver",
        asset_class="precious_metal",
        unit="USD/ozt", source="sina", csv_stem="comex_si",
    ),
    MacroInstrument(
        code="NG", name="NYMEX天然气主力连续", type="nat_gas",
        asset_class="energy",
        unit="USD/MMBtu", source="sina", csv_stem="comex_ng",
    ),
    MacroInstrument(
        code="CL", name="NYMEX原油WTI主力连续", type="crude_oil",
        asset_class="energy",
        unit="USD/bbl", source="sina", csv_stem="comex_cl",
    ),
    MacroInstrument(
        code="BTC", name="比特币", type="btc",
        asset_class="crypto",
        unit="USD", source="binance", csv_stem="binance_btc",
    ),
    MacroInstrument(
        code="ETH", name="以太坊", type="eth",
        asset_class="crypto",
        unit="USD", source="binance", csv_stem="binance_eth",
    ),
)

INSTRUMENT_BY_CODE: dict[str, MacroInstrument] = {
    inst.code: inst for inst in INSTRUMENTS
}
