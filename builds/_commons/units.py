"""builds._commons.units — Currency-scale constants for build-time unit consolidation.

The house convention (2026-12-09, user-directed): every build converts
CURRENCY quantities to **yuan (元)** at write time, so every consumer
(analysis, sql views, the UI) reads one unit and converts for display.
Downloads keep the source's native unit; the conversion happens here, at
the build boundary.

Exempt from consolidation (never rescaled):
  - stats.pboc_official_reserve — 亿美元 / 亿SDR / 万盎司 (foreign-denominated
    PBoC publications; converting would bake an assumed FX rate into them)
  - stats.macro_basic_stats — commodities priced in their quote unit (USD/ozt,
    CNY/克 …), stored raw by documented policy
  - stats.us_macro.sofr_volume_bn — USD billions
  - rates / percentages / share counts (shares stay shares)
"""

# Yuan per 亿 (100 million yuan) — the debt money-market quantities
# (debt_omo / debt_mlf / debt_outright_repo publish 亿元) and the PBoC
# monthly statistics' 亿元 tables, plus feeder AUM (资产净值（亿元）).
YUAN_PER_YI = 1e8

# Yuan per 万 (10,000 yuan) — CFFEX futures publish 成交金额 in 万元.
YUAN_PER_WAN = 1e4

# Yuan per 万亿 (1 trillion yuan) — stats.pboc_afre_stock publishes 万亿元.
YUAN_PER_WANYI = 1e12
