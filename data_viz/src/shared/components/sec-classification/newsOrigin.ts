/**
 * News-origin vocabulary — the registry's two label_dim domains folded into
 * ONE cascade, shared by the NewsClassificationPanel (the classification
 * nav's third panel in the news scope) and the dataviz News page's scope
 * logic:
 *   L1 = the (provider_type × news_type) CELL — who runs the outlet × what
 *        it publishes (the axes only differ inside prc_gov: 官方发布
 *        announcements vs 央行数据 releases);
 *   L2 = the cell's providers, L3 = the provider's authors.
 * The known cells are curated; an unexpected combination falls back to its
 * provider-family label (the classify's defaults: no registry join → web /
 * news_article). Split out of NewsClassificationPanel.tsx (2026-11-30) so
 * the panel file stays component-only (react-refresh).
 */

export type OriginCell = { ptype: string; ntype: string };

/** Cell identity key (page effects compare cells by it). */
export const CELL_KEY = (c: OriginCell) => `${c.ptype}|${c.ntype}`;

/** The known cells in their curated display order; an unexpected
 *  combination trails by count with its provider-family label. */
export const CELL_ORDER: Array<{ cell: OriginCell; label: string }> = [
  { cell: { ptype: "prc_gov", ntype: "news_article" }, label: "官方发布" },
  { cell: { ptype: "prc_gov", ntype: "financial_report" }, label: "央行数据" },
  { cell: { ptype: "social_media", ntype: "social_media" }, label: "社交媒体" },
  { cell: { ptype: "web", ntype: "news_article" }, label: "网络来源" },
  { cell: { ptype: "ai_digest", ntype: "ai_digest" }, label: "AI日报" },
];

export const PROVIDER_TYPE_ZH: Record<string, string> = {
  prc_gov: "官方发布",
  social_media: "社交媒体",
  ai_digest: "AI日报",
  web: "网络来源",
  other: "其他",
};

/** Display label of a cell — the curated cell name when known, else the
 *  provider-family label (the page's scope label uses this). */
export function newsCellLabel(cell: OriginCell): string {
  const known = CELL_ORDER.find((t) => CELL_KEY(t.cell) === CELL_KEY(cell));
  return known ? known.label : (PROVIDER_TYPE_ZH[cell.ptype] ?? cell.ptype);
}

/** One chip row entry (provider or author) — prestige is the
 *  static.news_prestige payload (rank/tier/label) when curated, else null.
 *  Provider chips additionally carry the registry's provider_type label
 *  (the cascade's grouping level; null — the fetch fallback — means `web`). */
export interface NewsOriginChip {
  name: string;
  count: number;
  prestige: Record<string, unknown> | null;
  ptype?: string | null;
  ntype?: string | null;
}
