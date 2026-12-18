/**
 * News service — reads the text schema populated by builds.text
 * (text.news / text.news_keywords).
 *
 * Three endpoints back the News page (dataviz):
 *   • listNewsThemes()  — L1 sector → L2 industry tree (SectorNode[]) where
 *     industry counts = number of news articles (not securities). Labels/
 *     slugs come from the canonical classification in stats.sec_classification
 *     (DISTINCT industry pairs — the unified (sector_id, industry_id) column
 *     model covers BOTH industry-primary and strategy-primary rows, and news
 *     industry_ids use the same UPPERCASE ids, incl. BROAD_* macro themes).
 *     items[] is always empty — news has no L3 security level.
 *   • listNewsCalendar() — per-day news counts for the date bar's dots,
 *     co-filtered by industry scope + keyword search so the bar reacts to
 *     the classification nav.
 *   • listNewsItems()   — one page of articles for the same filters (+ an
 *     optional single-day pick from the date bar).
 *
 * Filters:
 *   industry scope — industry_id when an L2 chip is active; else, for an L1
 *   sector, rows whose sector_id matches directly (the denormalized parent
 *   sector written by the tagging pipeline) OR — for rows stored before that
 *   column was backfilled — whose industry_id belongs to the sector; else
 *   unscoped. The tree's Unclassified bucket (NEWS_UNCLASSIFIED_ID as the
 *   sector_id or industry_id) scopes to the articles whose industry tag is
 *   missing or outside the industry catalog.
 *   keyword search — per term: the GIN-indexed search_tsv (title A +
 *   content C, StructBERT-segmented on both sides) via to_tsquery for CJK
 *   terms and plainto_tsquery for ASCII terms; raw title/content ILIKE only
 *   when a term has no letters/digits or query segmentation fails.
 *   ALL terms must hit (AND) unless searchAny ORs them.
 *   default exclusions — articles whose digestion flagged is_fake_news and
 *   rows whose ORIGIN (source, author-coalesced) is blocklisted in
 *   text.news_providers (the news_audit >1-fake auto-block) drop out of
 *   every list endpoint by default; includeFake / includeBlocked opt back
 *   in (the audit page's drill-down uses both).
 */
import { queryRows } from "../../lib/db.js";
import { querySqlView, renderSqlView, sqlFrag } from "../../lib/sql-views.js";
import type { QueryResultRow } from "pg";
import type {
  NewsComment,
  NewsCommentsResponse,
  NewsDayCount,
  NewsItem,
  NewsItemDetail,
  NewsVerdictKey,
  SectorNode,
} from "@shared/types";
import { cachedRows } from "../infra/classification-cache.js";
import { labelDecodeSql, LABEL_CODE } from "../infra/label-codes.js";
import { segmentSearchTerms, splitSearchTerms } from "../infra/search-query.service.js";

// ---------------------------------------------------------------------------
// Canonical industry catalog — DISTINCT (sector, industry) pairs
// ---------------------------------------------------------------------------

interface CatalogRow extends QueryResultRow {
  sector_id: string;
  sector_label: string;
  industry_id: string;
  industry_label: string;
  industry_slug: string;
  is_industry_not_strategy: boolean;
}

/** Full unified-model catalog (industry + strategy rows alike). Cached — the
 *  classification only changes on the nightly build. The SELECT lives in
 *  the sql view data_viz/api/services/news/catalog_rows. */
async function listCatalogRows(): Promise<CatalogRow[]> {
  return cachedRows("news:catalog", () =>
    querySqlView<CatalogRow>("data_viz/api/services/news/catalog_rows"),
  );
}

/** All industry_ids belonging to one sector (for L1-only scoping). */
async function getSectorIndustryIds(sectorId: string): Promise<string[]> {
  const rows = await listCatalogRows();
  return rows.filter((r) => r.sector_id === sectorId).map((r) => r.industry_id);
}

/** The news tree's synthetic Unclassified bucket (LEFT column) — the articles
 *  whose industry tag is missing or outside the INDUSTRY catalog. A RESERVED
 *  id, never a catalog one: the bucket used to reuse the catalog's own
 *  fallback id OTHER, which duplicated the L1 key against the real 其他
 *  sector and left the bucket's click unresolvable (2026-11-30). Both the
 *  L1 bucket chip and its single L2 chip carry it, and the scope filter
 *  (buildFilterSql) resolves it to exactly the set buildNewsTree counts. */
export const NEWS_UNCLASSIFIED_ID = "UNCLASSIFIED";

/** The INDUSTRY catalog's ids (the is_industry_not_strategy=TRUE rows). */
async function listIndustryCatalogIds(): Promise<string[]> {
  const rows = await listCatalogRows();
  return rows.filter((r) => r.is_industry_not_strategy).map((r) => r.industry_id);
}

// ---------------------------------------------------------------------------
// Shared filter SQL fragments
// ---------------------------------------------------------------------------

interface NewsFilters {
  sectorId?: string | null;
  industryId?: string | null;
  /** Explicit industry-id SET (a multi-select / ranked-industries scope).
   *  PRESENT but empty means the pick resolved to no industries → NO rows;
   *  absent (null/undefined) leaves the scope to the other filters. Same
   *  semantics as the AI endpoints' industry_ids. */
  industryIds?: string[] | null;
  search?: string | null;
  /** true = terms are OR-ed ("any token hits") instead of the default AND.
   *  Used by the question bar's local search, whose terms come from the
   *  naive tokenizer (taxonomy keywords extracted from the question). */
  searchAny?: boolean;
  source?: string | null;
  author?: string | null;
  /** PROVIDER-family filter — the registry's provider_type label
   *  ('prc_gov' | 'social_media' | 'ai_digest' | 'web' | 'other'),
   *  route-validated against LABEL_CODE. Matches the origin through the
   *  provider-level registry row (author=''), which every source has. */
  providerType?: string | null;
  /** MEDIA-type filter — the registry's news_type label ('news_article' |
   *  'financial_report' | 'social_media' | 'ai_digest' | 'other'). */
  newsType?: string | null;
  /** true = only articles whose mapped industry had a big market move on the
   *  article's date (text.news.is_big_fluctuation — the builds.text
   *  big_market_mv pass: |day change| >= 3% AND RSI(3) pinned, 5-td
   *  cooldown per industry). */
  bigFluctuationOnly?: boolean;
  /** true = only articles carrying a policy-IMPORTANCE rank >= 1
   *  (text.news_digestions.importance_rank: ministry = 1, central = 2 —
   *  the top-tier official meetings / top-leadership statements and the
   *  ministries' policy moves; a correlated EXISTS like the verdicts, so
   *  undigested rows and NULL-ranked rows never match). */
  importanceOnly?: boolean;
  /** The jev verdicts that must be TRUE (text.news_digestions.is_<key> —
   *  a closed-key list, NEWS_VERDICT_KEYS: stimulus = the article carries
   *  content that could stimulate a market, market / industry = the
   *  market-relevance / industry-relevance reads). Empty/absent leaves
   *  every verdict unfiltered; several keys AND together. Undigested rows
   *  and rows not yet read (p_<key> NULL) never match (the correlated
   *  EXISTS). */
  verdicts?: readonly NewsVerdictKey[];
  /** Opt OUT of the API's default exclusions (both default false):
   *  includeFake keeps articles whose digestion flagged is_fake_news;
   *  includeBlocked keeps rows whose ORIGIN (source, COALESCE(author, ''))
   *  is blocklisted in text.news_providers (the news_audit >1-fake
   *  auto-block + manual curation). The News page never sends them — the
   *  audit page's item drill-down does (it must see what it audits). */
  includeFake?: boolean;
  includeBlocked?: boolean;
}

/**
 * The API's DEFAULT exclusions as extra WHERE clauses on the text.news row
 * aliased `${alias}`:
 *  • fake — the article's text.news_digestions row flagged is_fake_news
 *    (NOT EXISTS keeps undigested rows visible);
 *  • blocked — the row's ORIGIN (source, author COALESCED to the '' sentinel,
 *    the registry grain) is blocklisted in text.news_providers.
 * Applied by every list endpoint unless includeFake/includeBlocked opt out,
 * so the feed, chips, tree counts and date bar all agree on one visible
 * corpus.
 *
 * `alias` MUST be text.news's alias in the caller's FROM — every clause is
 * a CORRELATED subquery over its own table (d / np). On the bare table the
 * unqualified outer names (news_id / source / author) resolve to the
 * SUBQUERY's columns instead, each predicate compares a row to itself, and
 * the exclusions swallow the whole corpus (the news tree counts read 0 on
 * every chip until the 2026-11-30 fix).
 */
function defaultExclusionSql(
  alias: string,
  filters: NewsFilters,
): string[] {
  const a = `${alias}.`;
  const clauses: string[] = [];
  if (!filters.includeFake) {
    clauses.push(
      `NOT EXISTS (SELECT 1 FROM text.news_digestions d` +
      ` WHERE d.news_id = ${a}news_id AND d.is_fake_news)`,
    );
  }
  if (!filters.includeBlocked) {
    clauses.push(
      `NOT EXISTS (SELECT 1 FROM text.news_providers np` +
      ` WHERE np.source = ${a}source AND np.author = COALESCE(${a}author, '')` +
      ` AND np.is_blocked)`,
    );
  }
  return clauses;
}

async function buildFilterSql(
  filters: NewsFilters,
  params: unknown[],
): Promise<string> {
  const clauses: string[] = [];
  // The tree's Unclassified bucket (its L1 chip or its L2 chip — both carry
  // the reserved id): the articles whose industry tag is missing or outside
  // the INDUSTRY catalog — the same set buildNewsTree counts into it.
  const unclassifiedScope =
    filters.industryId === NEWS_UNCLASSIFIED_ID || filters.sectorId === NEWS_UNCLASSIFIED_ID;
  if (unclassifiedScope) {
    params.push(await listIndustryCatalogIds());
    clauses.push(`(n.industry_id IS NULL OR n.industry_id <> ALL($${params.length}::text[]))`);
  } else if (filters.industryId) {
    params.push(filters.industryId);
    clauses.push(`n.industry_id = $${params.length}`);
  } else if (filters.industryIds != null) {
    if (filters.industryIds.length === 0) return "1=0"; // pick has no industries — no rows, not all rows
    params.push(filters.industryIds);
    clauses.push(`n.industry_id = ANY($${params.length}::text[])`);
  } else if (filters.sectorId) {
    // Sector scope: rows tagged at sector granularity match directly; rows
    // stored before sector_id was backfilled (sector_id IS NULL) still
    // surface through their industry's membership in the sector.
    const ids = await getSectorIndustryIds(filters.sectorId);
    params.push(filters.sectorId);
    const sectorP = `$${params.length}`;
    if (ids.length === 0) {
      clauses.push(`n.sector_id = ${sectorP}`);
    } else {
      params.push(ids);
      clauses.push(
        `(n.sector_id = ${sectorP} OR (n.sector_id IS NULL AND n.industry_id = ANY($${params.length}::text[])))`,
      );
    }
  }
  if (filters.source) {
    params.push(filters.source);
    clauses.push(`n.source = $${params.length}`);
  }
  // != null (NOT truthiness): the EMPTY STRING is the provider-level
  // author sentinel — the News Audit expansion filters to it explicitly;
  // null = param absent = no filter. The sentinel also matches NULL:
  // text.news stores author NULL for sources without a distinct author
  // (the registry sync COALESCEs to '' at the origin grain, the news rows
  // themselves keep NULL).
  if (filters.author != null) {
    params.push(filters.author);
    clauses.push(
      filters.author === ""
        ? `(n.author = $${params.length} OR n.author IS NULL)`
        : `n.author = $${params.length}`,
    );
  }
  if (filters.bigFluctuationOnly) {
    clauses.push(`n.is_big_fluctuation`);
  }
  if (filters.importanceOnly) {
    // The policy-importance rank (importance_rank >= 1: ministry / central
    // — the news_importance domain's 0 general stays out) — a correlated
    // EXISTS (the verdict idiom): tree counts / calendar / authors /
    // providers select FROM text.news alone, so only a self-contained
    // subquery binds everywhere. Undigested rows and NULL-ranked rows
    // (below the keyword gate / not yet read) never match.
    clauses.push(
      `EXISTS (SELECT 1 FROM text.news_digestions dir` +
      ` WHERE dir.news_id = n.news_id AND dir.importance_rank >= 1)`,
    );
  }
  if (filters.verdicts?.length) {
    // The digestion table's jev verdicts — a correlated EXISTS (the
    // default-exclusion idiom), NOT a `d.` column reference: several
    // callers of buildFilterSql (tree counts / calendar / authors /
    // providers) select FROM text.news alone and never JOIN
    // news_digestions, so only a self-contained subquery binds everywhere.
    // A key is always a member of NEWS_VERDICT_KEYS (the route builds the
    // list from it), so the column names below are never request text.
    const verdictSql = filters.verdicts.map((key) => `dfr.is_${key}`).join(" AND ");
    clauses.push(
      `EXISTS (SELECT 1 FROM text.news_digestions dfr` +
      ` WHERE dfr.news_id = n.news_id AND ${verdictSql})`,
    );
  }
  // Type filters — through the provider-level registry row (author=''),
  // which the registry sync guarantees for every source. The labels were
  // route-validated against LABEL_CODE; the integer codes ride as params.
  const registryTypeClauses = (
    column: "provider_type" | "news_type",
    label: string,
    alias: string,
  ): string => {
    const code = LABEL_CODE[column === "provider_type" ? "provider_type" : "news_type"][label];
    params.push(code);
    return (
      `EXISTS (SELECT 1 FROM text.news_providers rt` +
      ` WHERE rt.source = ${alias}source AND rt.author = ''` +
      ` AND rt.${column} = $${params.length})`
    );
  };
  if (filters.providerType) {
    clauses.push(registryTypeClauses("provider_type", filters.providerType, "n."));
  }
  if (filters.newsType) {
    clauses.push(registryTypeClauses("news_type", filters.newsType, "n."));
  }
  // Default exclusions (fake verdicts + blocked origins) — see
  // defaultExclusionSql; includeFake / includeBlocked opt out.
  clauses.push(...defaultExclusionSql("n", filters));
  // Keyword search: per term, the GIN-indexed search_tsv (StructBERT-segmented
  // title weight A + content weight C). Pure-ASCII/alnum terms (which
  // segmentSearchTerms skips because PG's 'simple' config indexes them
  // natively) use plainto_tsquery('simple', term) on the same GIN index. Raw
  // title/content ILIKE is used ONLY as the fallback when CJK segmentation
  // fails or a term carries no letters/digits: an OR ILIKE arm beside
  // search_tsv defeats ix_news_search_tsv_gin and forces a full sequential
  // scan (~150–800ms vs ~5–25ms via GIN). AND across terms, or — with
  // searchAny — OR across terms.
  const CJK_RE = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;
  const terms = splitSearchTerms(filters.search);
  if (terms.length > 0) {
    const segmented = await segmentSearchTerms(terms.join(" "));
    const termClauses = terms.map((term, i) => {
      const tokens = segmented?.[i];
      if (tokens) {
        params.push(tokens);
        const q = `$${params.length}`;
        // tokens = the per-term to_tsquery predicate (search-query.service —
        // the join-aware compound clause)
        return `n.search_tsv @@ to_tsquery('simple', ${q})`;
      }
      if (!CJK_RE.test(term) && /[A-Za-z0-9]/.test(term)) {
        params.push(term);
        const q = `$${params.length}`;
        return `n.search_tsv @@ plainto_tsquery('simple', ${q})`;
      }
      params.push(`%${term}%`);
      const p = `$${params.length}`;
      return `(n.title ILIKE ${p} OR n.content ILIKE ${p})`;
    });
    clauses.push(
      filters.searchAny && termClauses.length > 1
        ? `(${termClauses.join(" OR ")})`
        : termClauses.join(" AND "),
    );
  }
  // Bare conditions — callers add the WHERE keyword themselves.
  return clauses.join(" AND ");
}

// ---------------------------------------------------------------------------
// Themes — sector → industry tree with news counts
// ---------------------------------------------------------------------------

/** Cached article count per industry_id, optionally scoped to one source /
 *  author / registry type (refreshed more often than the catalog:
 *  builds.text runs daily). The default exclusions ride along (the template
 *  reads text.news aliased n — the same alias as the list endpoints, so the
 *  correlated exclusion subqueries bind the outer row) and the flags join
 *  the cache key. */
async function getNewsCountByIndustry(
  source?: string | null,
  author?: string | null,
  exclusions?: Pick<NewsFilters, "includeFake" | "includeBlocked">,
  providerType?: string | null,
  newsType?: string | null,
): Promise<Map<string, number>> {
  const key = `news:counts-by-industry:${source ?? "all"}:${author ?? "all"}:` +
    `${providerType ?? "all"}:${newsType ?? "all"}:` +
    `${exclusions?.includeFake ? 1 : 0}:${exclusions?.includeBlocked ? 1 : 0}`;
  const rows = await cachedRows<{ industry_id: string; n: string } & QueryResultRow>(
    key,
    () => {
      const params: unknown[] = [];
      const clauses: string[] = [
        ...defaultExclusionSql("n", { includeFake: exclusions?.includeFake, includeBlocked: exclusions?.includeBlocked }),
      ];
      if (source) {
        params.push(source);
        clauses.push(`n.source = $${params.length}`);
      }
      if (author) {
        params.push(author);
        clauses.push(`n.author = $${params.length}`);
      }
      // Type filters through the provider-level registry row (the template's
      // text.news alias is n).
      for (const column of ["provider_type", "news_type"] as const) {
        const label = column === "provider_type" ? providerType : newsType;
        if (!label) continue;
        params.push(LABEL_CODE[column][label]);
        clauses.push(
          `EXISTS (SELECT 1 FROM text.news_providers rt` +
          ` WHERE rt.source = n.source AND rt.author = ''` +
          ` AND rt.${column} = $${params.length})`,
        );
      }
      // The SELECT lives in the sql view
      // data_viz/api/services/news/count_by_industry (where_clause rides a
      // fragment; its params stay caller-assembled).
      return queryRows(
        renderSqlView("data_viz/api/services/news/count_by_industry", {
          where_clause: sqlFrag(
            clauses.length ? `WHERE ${clauses.join(" AND ")}` : "",
          ),
        }).sql,
        params,
      );
    },
  );
  return new Map(rows.map((r) => [r.industry_id, Number(r.n)]));
}

/**
 * Build one nav tree (SectorNode[]) from the catalog rows whose
 * is_industry_not_strategy flag matches *industryPrimary*, with chip counts =
 * news counts (scoped to *source* when given). LEFT column (sector →
 * industry) uses industry-primary rows; the RIGHT column (strategy → theme)
 * reuses the SAME builder with industryPrimary=false.
 *
 * Every catalog industry of the column stays visible even with zero matching
 * articles — a source/author filter empties a chip to (0) instead of
 * hiding it. Items tagged outside the catalog surface in the Unclassified
 * bucket (industry column only).
 */
async function buildNewsTree(
  industryPrimary: boolean,
  source?: string | null,
  author?: string | null,
  exclusions?: Pick<NewsFilters, "includeFake" | "includeBlocked">,
  providerType?: string | null,
  newsType?: string | null,
): Promise<SectorNode[]> {
  const [rows, counts] = await Promise.all([
    listCatalogRows(),
    getNewsCountByIndustry(source, author, exclusions, providerType, newsType),
  ]);
  const catalogByIndustry = new Map(
    rows.filter((r) => r.is_industry_not_strategy === industryPrimary)
        .map((r) => [r.industry_id, r]),
  );

  const sectorMap = new Map<string, {
    sector_label: string;
    industries: Map<string, { label: string; slug: string; count: number }>;
  }>();
  let unclassified = 0;

  // All catalog industries of this column, zero-count included — catalog
  // order is preserved inside each sector (final sort below is count-desc).
  for (const cat of catalogByIndustry.values()) {
    const count = counts.get(cat.industry_id) ?? 0;
    if (!sectorMap.has(cat.sector_id)) {
      sectorMap.set(cat.sector_id, {
        sector_label: cat.sector_label,
        industries: new Map(),
      });
    }
    const sector = sectorMap.get(cat.sector_id)!;
    const ind = sector.industries.get(cat.industry_id) ?? {
      label: cat.industry_label,
      slug: cat.industry_slug,
      count: 0,
    };
    ind.count += count;
    sector.industries.set(cat.industry_id, ind);
  }

  // Articles tagged with an industry_id outside this column's catalog (or
  // outside the catalog entirely) — keep the count visible under an
  // Unclassified bucket so nothing silently disappears from the nav.
  for (const [industryId, count] of counts) {
    if (count <= 0) continue;
    if (!catalogByIndustry.has(industryId)) {
      unclassified += count;
    }
  }

  const sectors: SectorNode[] = Array.from(sectorMap.entries()).map(
    ([sector_id, sector]) => ({
      sector_id,
      sector_label: sector.sector_label,
      count: Array.from(sector.industries.values()).reduce(
        (sum, i) => sum + i.count,
        0,
      ),
      industries: Array.from(sector.industries.entries())
        .map(([industry_id, i]) => ({
          industry_id,
          industry_label: i.label,
          industry_slug: i.slug,
          count: i.count,
          items: [], // news has no L3 security level
        }))
        .sort((a, b) => b.count - a.count),
    }),
  );
  sectors.sort((a, b) => b.count - a.count);

  // The Unclassified bucket is only meaningful in the LEFT (industry) column:
  // an industry-tagged article has no strategy classification, and counting
  // it as "unclassified strategy" would swamp the strategy tree. It carries
  // the RESERVED id (never the catalog's fallback OTHER — see
  // NEWS_UNCLASSIFIED_ID) so the nav can resolve the pick by id.
  if (unclassified > 0 && industryPrimary) {
    sectors.push({
      sector_id: NEWS_UNCLASSIFIED_ID,
      sector_label: "未分类",
      count: unclassified,
      industries: [
        {
          industry_id: NEWS_UNCLASSIFIED_ID,
          industry_label: "未分类",
          industry_slug: "unclassified",
          count: unclassified,
          items: [],
        },
      ],
    });
  }
  return sectors;
}

/** LEFT column — sector → industry tree (is_industry_not_strategy=TRUE).
 *  Both tree columns count over the API's default corpus (fake verdicts +
 *  blocked origins excluded; includeFake / includeBlocked opt out) scoped
 *  to the origin filters (source / author / registry provider + news
 *  types). */
export function listNewsThemes(
  source?: string | null,
  author?: string | null,
  exclusions?: Pick<NewsFilters, "includeFake" | "includeBlocked">,
  providerType?: string | null,
  newsType?: string | null,
): Promise<SectorNode[]> {
  return buildNewsTree(true, source, author, exclusions, providerType, newsType);
}

/** RIGHT column — parallel strategy → theme tree (is_industry_not_strategy=FALSE). */
export function listNewsStrategyThemes(
  source?: string | null,
  author?: string | null,
  exclusions?: Pick<NewsFilters, "includeFake" | "includeBlocked">,
  providerType?: string | null,
  newsType?: string | null,
): Promise<SectorNode[]> {
  return buildNewsTree(false, source, author, exclusions, providerType, newsType);
}

/**
 * Top authors for the author filter chips — scoped by everything EXCEPT the
 * author itself (selecting an author narrows the other chips, not this list).
 * Ordered by the curated static.news_prestige rank (the author's exact
 * (provider, author) row when one exists, else the provider-level row),
 * then by count; prestige rides along for the chip tooltip.
 */
export async function listNewsAuthors(
  filters: Omit<NewsFilters, "author">,
  authorSearch?: string | null,
): Promise<Array<{ author: string; count: number; prestige: Record<string, unknown> | null }>> {
  const params: unknown[] = [];
  let conditions = await buildFilterSql(filters, params);
  if (conditions === "1=0") return [];
  // Author-NAME search (the L3 chip box — the corpus `search` filter
  // matches article text, which is useless for reaching a 2,600+-author
  // tail). Same %term% ILIKE idiom as the search clauses above; the
  // chips' own author param is deliberately untouched (scoped by
  // everything EXCEPT the author itself).
  if (authorSearch) {
    params.push(`%${authorSearch}%`);
    conditions = conditions
      ? `${conditions} AND n.author ILIKE $${params.length}`
      : `n.author ILIKE $${params.length}`;
  }
  // The SELECT lives in the sql view data_viz/api/services/news/authors
  // (where_clause rides a fragment; its params stay caller-assembled).
  const whereClause = conditions
    ? `${conditions} AND n.author IS NOT NULL`
    : "n.author IS NOT NULL";
  const rows = await queryRows<
    { author: string; n: string; prestige: Record<string, unknown> | null } & QueryResultRow
  >(
    renderSqlView("data_viz/api/services/news/authors", {
      where_clause: sqlFrag(whereClause),
    }).sql,
    params,
  );
  return rows.map((r) => ({
    author: r.author,
    count: Number(r.n),
    prestige: r.prestige ?? null,
  }));
}

/**
 * News providers (text.news.source values) for the provider filter chips —
 * every DISTINCT source with its article count, ordered by the curated
 * static.news_prestige rank (provider-level rows) first, then by count —
 * the LLM-query reference downloads (search-engine media names) rank
 * after the curated pipeline/portal providers. Scoped by everything
 * EXCEPT the source itself (selecting a provider narrows the other
 * chips, not this list); prestige rides along for the chip tooltip.
 */
export async function listNewsProviders(
  filters: Omit<NewsFilters, "source">,
): Promise<Array<{
  provider: string;
  count: number;
  prestige: Record<string, unknown> | null;
  provider_type: number;
  provider_type_label: string | null;
  news_type: number;
  news_type_label: string | null;
}>> {
  const params: unknown[] = [];
  const conditions = await buildFilterSql(filters, params);
  if (conditions === "1=0") return [];
  // The SELECT lives in the sql view data_viz/api/services/news/providers
  // (where_clause rides a fragment; its params stay caller-assembled; the
  // type decodes ride labelDecodeSql fragments).
  const rows = await queryRows<
    {
      provider: string; n: string; prestige: Record<string, unknown> | null;
      provider_type: number; provider_type_label: string | null;
      news_type: number; news_type_label: string | null;
    } & QueryResultRow
  >(
    renderSqlView("data_viz/api/services/news/providers", {
      where_clause: sqlFrag(conditions ? `WHERE ${conditions}` : ""),
      provider_type_decode: sqlFrag(labelDecodeSql("provider_type", "np.provider_type")),
      news_type_decode: sqlFrag(labelDecodeSql("news_type", "np.news_type")),
    }).sql,
    params,
  );
  return rows.map((r) => ({
    provider: r.provider,
    count: Number(r.n),
    prestige: r.prestige ?? null,
    provider_type: Number(r.provider_type),
    provider_type_label: r.provider_type_label ?? null,
    news_type: Number(r.news_type),
    news_type_label: r.news_type_label ?? null,
  }));
}

// ---------------------------------------------------------------------------
// Calendar — per-day counts for the date-bar dots
// ---------------------------------------------------------------------------

export async function listNewsCalendar(
  filters: NewsFilters & { start?: string | null; end?: string | null },
): Promise<{ days: NewsDayCount[]; min_date: string | null; max_date: string | null }> {
  const params: unknown[] = [];
  const conditions = await buildFilterSql(filters, params);
  if (conditions === "1=0") {
    return { days: [], min_date: null, max_date: null };
  }
  const extra: string[] = [];
  if (conditions) extra.push(conditions);
  if (filters.start) {
    params.push(filters.start, filters.end);
    extra.push(`n.date BETWEEN $${params.length - 1} AND $${params.length}`);
  }
  // The SELECT lives in the sql view data_viz/api/services/news/calendar
  // (where_clause rides a fragment; its params stay caller-assembled).
  const rows = await queryRows<{ date: string; count: string } & QueryResultRow>(
    renderSqlView("data_viz/api/services/news/calendar", {
      where_clause: sqlFrag(extra.length ? `WHERE ${extra.join(" AND ")}` : ""),
    }).sql,
    params,
  );
  const days = rows.map((r) => ({ date: r.date, count: Number(r.count) }));
  // The SELECT lives in the sql view
  // data_viz/api/services/news/date_bounds.
  const bounds = await querySqlView<{ min_date: string | null; max_date: string | null } & QueryResultRow>(
    "data_viz/api/services/news/date_bounds",
  );
  return {
    days,
    min_date: bounds[0]?.min_date ?? null,
    max_date: bounds[0]?.max_date ?? null,
  };
}

// ---------------------------------------------------------------------------
// Items — one page of articles
// ---------------------------------------------------------------------------

export async function listNewsItems(
  filters: NewsFilters & {
    date?: string | null;
    /** Inclusive date RANGE (date_from ≤ date ≤ date_to) — used instead of
     *  the single `date` pick when the caller wants a window around the
     *  picked day. */
    dateFrom?: string | null;
    dateTo?: string | null;
    limit?: number | null;
    offset?: number | null;
  },
): Promise<{ total: number; items: NewsItem[] }> {
  const params: unknown[] = [];
  const conditions = await buildFilterSql(filters, params);
  if (conditions === "1=0") return { total: 0, items: [] };

  if (filters.date) {
    params.push(filters.date);
    const dateClause = `WHERE ${conditions ? `${conditions} AND ` : ""}n.date = $${params.length}`;
    return finishItems(dateClause, params, filters);
  }
  if (filters.dateFrom && filters.dateTo) {
    params.push(filters.dateFrom, filters.dateTo);
    const rangeClause = `WHERE ${conditions ? `${conditions} AND ` : ""}n.date BETWEEN $${params.length - 1} AND $${params.length}`;
    return finishItems(rangeClause, params, filters);
  }
  return finishItems(conditions ? `WHERE ${conditions}` : "", params, filters);
}

async function finishItems(
  whereClause: string,
  params: unknown[],
  filters: { limit?: number | null; offset?: number | null },
): Promise<{ total: number; items: NewsItem[] }> {
  const limit = Math.min(Math.max(filters.limit ?? 10, 1), 200);
  const offset = Math.max(filters.offset ?? 0, 0);

  // The SELECTs live in the sql views
  // data_viz/api/services/news/items_count and news/items (where_clause
  // rides a fragment; its params stay caller-assembled; LIMIT/OFFSET ride
  // caller-built clamped-literal fragments).
  const totalRows = await queryRows<{ n: string } & QueryResultRow>(
    renderSqlView("data_viz/api/services/news/items_count", {
      where_clause: sqlFrag(whereClause),
    }).sql,
    params,
  );
  const items = await queryRows<NewsItem & QueryResultRow>(
    renderSqlView("data_viz/api/services/news/items", {
      where_clause: sqlFrag(whereClause),
      limit: sqlFrag(`${limit}`),
      offset: sqlFrag(`${offset}`),
      // label_dim decode of d.category (news_category: discussion /
      // analysis / opinion / statement / other) — rows stay string-typed.
      category_decode: sqlFrag(labelDecodeSql("news_category", "d.category")),
      // label_dim decode of d.importance_rank (news_importance: general /
      // ministry / central) — the card's importance chip label; NULL rank
      // decodes to NULL.
      importance_decode: sqlFrag(labelDecodeSql("news_importance", "d.importance_rank")),
    }).sql,
    params,
  );
  return { total: Number(totalRows[0]?.n ?? 0), items };
}

// ---------------------------------------------------------------------------
// Item detail (full content) + threaded comments — the social-style feed
// expands a post on click and lazily fetches these.
// ---------------------------------------------------------------------------

export async function getNewsItem(newsId: number): Promise<NewsItemDetail | null> {
  // The SELECT lives in the sql view data_viz/api/services/news/news_item.
  const rows = await querySqlView<NewsItemDetail & QueryResultRow>(
    "data_viz/api/services/news/news_item",
    {
      news_id: newsId,
      // label_dim decode of d.category (news_category) — string-typed row.
      category_decode: sqlFrag(labelDecodeSql("news_category", "d.category")),
    },
  );
  return rows[0] ?? null;
}

export async function listNewsComments(newsId: number): Promise<NewsCommentsResponse> {
  // The SELECT lives in the sql view
  // data_viz/api/services/news/news_comments.
  const rows = await querySqlView<NewsComment & QueryResultRow>(
    "data_viz/api/services/news/news_comments",
    { news_id: newsId },
  );
  // node-pg serves BIGINT (int8) as strings — normalize the id columns to
  // numbers so the NewsComment contract holds and the votes/`comment_id`
  // sort below stays numeric.
  const comments: NewsComment[] = rows.map((r) => ({
    ...r,
    comment_id: Number(r.comment_id),
    parent_comment_id: r.parent_comment_id == null ? null : Number(r.parent_comment_id),
  }));
  // Rebuild the thread: replies nest under their root (conversation order);
  // roots surface by votes so the best comments lead.
  const byId = new Map<number, NewsComment>();
  const roots: NewsComment[] = [];
  for (const r of comments) {
    byId.set(r.comment_id, { ...r, replies: [] });
  }
  for (const c of byId.values()) {
    if (c.parent_comment_id != null) {
      byId.get(c.parent_comment_id)?.replies.push(c);
    } else {
      roots.push(c);
    }
  }
  const byVotes = (a: NewsComment, b: NewsComment) =>
    (b.votes ?? -1) - (a.votes ?? -1) || a.comment_id - b.comment_id;
  roots.sort(byVotes);
  for (const c of byId.values()) c.replies.sort(byVotes);
  return { total: rows.length, comments: roots };
}
