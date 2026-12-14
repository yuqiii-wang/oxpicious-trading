"""analysis.margins.industry_stocks — composition-based industry STOCK margin.

The industry's stock-side RONGZI margin aggregated over its ASSIGNED-INDEX
COMPOSITIONS (the stats.industry_basic_stats membership pattern: the
DISTINCT (industry_id, stock_code) union of member indices' composition
snapshots) — a SEPARATE table + entry point beside
analysis.margin_industry_stats, whose stock side maps each stock to its
single PRIMARY industry instead. A stock in several member indices counts
once per industry here; a stock spanning several industries contributes to
each. Serves the Margin Trends 'industry' attribution Stock category.
"""
