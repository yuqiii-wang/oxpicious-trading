/**
 * API client for the News page (text schema endpoints under /api/news).
 */
import { fetchJson } from "./_cache";
import type {
  NewsCalendarResponse,
  NewsCommentsResponse,
  NewsItemDetail,
  NewsItemsResponse,
  NewsSearchResponse,
  NewsThemesResponse,
  NewsVerdictKey,
} from "@shared/types";

/** The news tree's Unclassified bucket id (LEFT column) — mirrors the API's
 *  NEWS_UNCLASSIFIED_ID (api/services/market/news.service.ts): the articles
 *  whose industry tag is missing or outside the industry catalog. A pick on
 *  the bucket's L1 chip sends it as `sector_id`, on its L2 chip as
 *  `industry_id`; the API resolves both to that article set. */
export const NEWS_UNCLASSIFIED_ID = "UNCLASSIFIED";

/** The jev-verdict filter params — one optional `is_<key>` boolean per
 *  REGISTERED verdict (NEWS_VERDICT_KEYS → text.news_digestions.is_<key>:
 *  stimulus = concrete market-stimulating content, market = about the
 *  market incl. investor discussions, industry = a specific sector is the
 *  subject). Pass true (keep only the flagged articles) or null — false
 *  would serialize as a no-op "false" param; several ON at once AND. */
export type NewsVerdictParams = { [K in NewsVerdictKey as `is_${K}`]?: boolean | null };

/** Params shared by the calendar + items endpoints. Industry scope, most
 *  specific first: pass `industry_id` for a single resolved industry (L2
 *  chip / picked security), `industry_ids` for an EXPLICIT set (multi-select
 *  / ranked-industries scope = union of the picks' industries) —
 *  present-but-empty means the pick has no industries and matches NOTHING
 *  (vs. omitting the key entirely = unscoped), else `sector_id` for the
 *  whole L1 (works for BOTH columns — strategy sectors resolve through the
 *  same catalog); the Unclassified bucket's reserved id rides either key
 *  (see NEWS_UNCLASSIFIED_ID). `source` and `author` narrow everything to one origin;
 *  `author: ""` is the PROVIDER-LEVEL sentinel (text.news stores author=''
 *  for the source's own rows) — it serializes as `author=` and the API
 *  filters to exactly that grain; null/omitted = no author filter.
 *  `search_mode: "any"` ORs the whitespace terms in `search` (used by the
 *  question bar's tokenized local search); default is AND. */
export type NewsScopeParams = {
  sector_id?: string | null;
  industry_id?: string | null;
  industry_ids?: string[] | null;
  search?: string | null;
  search_mode?: "any" | "all" | null;
  source?: string | null;
  author?: string | null;
  /** Registry-type filters — label_dim labels validated server-side:
   *  `provider_type` = the origin's PROVIDER family ('prc_gov' |
   *  'social_media' | 'ai_digest' | 'web' | 'other'), `news_type` = the
   *  outlet's MEDIA type ('news_article' | 'financial_report' |
   *  'social_media' | 'ai_digest' | 'other'). Omitted = no filter. */
  provider_type?: string | null;
  news_type?: string | null;
  /** true = keep only articles whose mapped industry had a big market move
   *  on the article's date (text.news.is_big_fluctuation). Pass true or null —
   *  false would serialize as a no-op "false" param. */
  is_big_fluctuation?: boolean | null;
  /** true = keep only articles carrying a policy-IMPORTANCE rank >= 1
   *  (text.news_digestions.importance_rank: ministry = 1, central = 2 —
   *  the 中央经济工作会议-class top-tier official news; NULL-ranked /
   *  undigested rows never match). Pass true or null. */
  important?: boolean | null;
  /** Opt OUTS from the API's default exclusions (fake-verdict articles and
   *  blocklisted origins drop out by default — the News page relies on that
   *  and never sends these). The audit drill-down passes both true so the
   *  expansion sees exactly what it audits. */
  include_fake?: boolean | null;
  include_blocked?: boolean | null;
} & NewsVerdictParams;

function qs<T extends object>(params: T): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (Array.isArray(v)) {
      sp.set(k, v.join(",")); // [] → "k=" — an explicit empty set, kept
    } else if (v != null) {
      // "" serializes too ("author=" = the provider-level sentinel) — the
      // route/service treat it as a real exact-match filter, not absence.
      sp.set(k, String(v));
    }
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

/** LEFT column — sector → industry tree with news counts. */
export function fetchNewsThemes(
  source?: string | null,
  author?: string | null,
  providerType?: string | null,
  newsType?: string | null,
): Promise<NewsThemesResponse> {
  return fetchJson<NewsThemesResponse>(`/api/news/themes${qs({ source, author, provider_type: providerType, news_type: newsType })}`);
}

/** RIGHT column — parallel strategy → theme tree with news counts. */
export function fetchNewsStrategyThemes(
  source?: string | null,
  author?: string | null,
  providerType?: string | null,
  newsType?: string | null,
): Promise<NewsThemesResponse> {
  return fetchJson<NewsThemesResponse>(`/api/news/strategy-themes${qs({ source, author, provider_type: providerType, news_type: newsType })}`);
}

/** Top authors for the filter chips (scoped by everything except author,
 *  plus the menu's registry-type codes), ordered by the curated
 *  static.news_prestige rank then count; prestige rides along for the
 *  chip tooltip. author_search narrows the AUTHOR NAME itself (the
 *  regular `search` param matches article text, not authors). */
export function fetchNewsAuthors(
  params: Omit<NewsScopeParams, "author"> & { author_search?: string | null },
): Promise<Array<{ author: string; count: number; prestige: Record<string, unknown> | null }>> {
  return fetchJson<Array<{ author: string; count: number; prestige: Record<string, unknown> | null }>>(
    `/api/news/authors${qs(params)}`,
  );
}

/** One provider chip row entry — the registry type codes/labels ride
 *  along for the provider menu's grouping levels. */
export interface NewsProviderRow {
  provider: string;
  count: number;
  prestige: Record<string, unknown> | null;
  provider_type: number;
  provider_type_label: string | null;
  news_type: number;
  news_type_label: string | null;
}

/** News providers for the provider chips (scoped by everything except
 *  source) — every DISTINCT text.news.source with its count, ordered by
 *  the curated static.news_prestige rank then count; prestige + the
 *  registry provider/news types ride along for the provider menu. */
export function fetchNewsProviders(
  params: Omit<NewsScopeParams, "source">,
): Promise<NewsProviderRow[]> {
  return fetchJson<NewsProviderRow[]>(`/api/news/providers${qs(params)}`);
}

/** Per-day news counts (co-filtered by industry scope + keyword + source). */
export function fetchNewsCalendar(
  params: NewsScopeParams & { start?: string | null; end?: string | null },
): Promise<NewsCalendarResponse> {
  return fetchJson<NewsCalendarResponse>(`/api/news/calendar${qs(params)}`);
}

/** One page of articles for the scope. `date` = single-day pick from the
 *  date bar; `date_from`/`date_to` = inclusive range window (used together,
 *  instead of `date`) around a picked day. */
export function fetchNewsItems(
  params: NewsScopeParams & {
    date?: string | null;
    date_from?: string | null;
    date_to?: string | null;
    limit?: number;
    offset?: number;
  },
): Promise<NewsItemsResponse> {
  return fetchJson<NewsItemsResponse>(`/api/news/items${qs(params)}`);
}

/** Full article row (untruncated content) — the feed's expand-card fetch.
 *  Null when the news_id is unknown. Cached like the other GET lookups. */
export function fetchNewsItem(newsId: number): Promise<NewsItemDetail | null> {
  return fetchJson<NewsItemDetail | null>(
    `/api/news/item?news_id=${encodeURIComponent(String(newsId))}`,
  );
}

/** Threaded comments of one article (roots by votes, replies nested). */
export function fetchNewsComments(newsId: number): Promise<NewsCommentsResponse> {
  return fetchJson<NewsCommentsResponse>(
    `/api/news/comments?news_id=${encodeURIComponent(String(newsId))}`,
  );
}

/** Response of GET /api/news/search-tokens. */
export interface NewsSearchTokensResponse {
  tokens: string[];
}

/** StructBERT-segment the question into individual search WORDS (WSL python
 *  _common.tokenization) — the question bar's full-text FALLBACK when the
 *  taxonomy tokenizer matched nothing: the words drive the same items
 *  search as separate OR-ed terms (a raw sentence as one term would AND all
 *  its words in the GIN search_tsv and match nothing). Plain fetch — every
 *  call may be a fresh segmentation (cached server-side per search string).
 *  Never throws; failures surface as `{ tokens: [], error }`. */
export async function fetchNewsSearchTokens(
  question: string,
): Promise<NewsSearchTokensResponse & { error?: string }> {
  const textB64 = btoa(
    String.fromCharCode(...new TextEncoder().encode(question)),
  );
  try {
    const res = await fetch(
      `/api/news/search-tokens?text_b64=${encodeURIComponent(textB64)}`,
    );
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { error?: string } | null;
      return { tokens: [], error: body?.error ?? `HTTP ${res.status}` };
    }
    return (await res.json()) as NewsSearchTokensResponse;
  } catch (e) {
    return { tokens: [], error: String(e) };
  }
}

/** Request of POST /api/news/search — live question search (zhihu only). */
export interface NewsSearchRequest {
  question: string;
  source: string;
  author?: string | null;
}

/** Trigger the interactive question search. Resolves when the Python run
 *  finishes (or is deduped — `already_running`). Never throws; failures
 *  surface as `{ success: false, stderr_tail }`. Plain fetch (bypasses the
 *  response cache) since every call is a fresh live lookup. */
export async function runNewsSearch(
  req: NewsSearchRequest,
): Promise<NewsSearchResponse> {
  const fallback = {
    question: req.question,
    source: req.source,
    author: req.author ?? null,
  };
  try {
    const res = await fetch("/api/news/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: req.question, source: req.source, author: req.author ?? null }),
    });
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { stderr_tail?: string } | null;
      return {
        success: false,
        ...fallback,
        total: 0,
        total_returned: 0,
        out_file: null,
        items: [],
        stderr_tail: body?.stderr_tail ?? `HTTP ${res.status}`,
      };
    }
    return (await res.json()) as NewsSearchResponse;
  } catch (e) {
    return {
      success: false,
      ...fallback,
      total: 0,
      total_returned: 0,
      out_file: null,
      items: [],
      stderr_tail: String(e),
    };
  }
}

/** Response of GET /api/news/tokenize. */
export interface NewsTokenizeResponse {
  tokens: string[];
}

/** Naive-tokenize a question into news-taxonomy keywords (WSL python
 *  builds.text.tokenize). Plain fetch — always a fresh computation. Never
 *  throws; failures surface as `{ tokens: [], error }`. */
export async function fetchNewsTokenize(
  question: string,
): Promise<NewsTokenizeResponse & { error?: string }> {
  const textB64 = btoa(
    String.fromCharCode(...new TextEncoder().encode(question)),
  );
  try {
    const res = await fetch(`/api/news/tokenize?text_b64=${encodeURIComponent(textB64)}`);
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { error?: string } | null;
      return { tokens: [], error: body?.error ?? `HTTP ${res.status}` };
    }
    return (await res.json()) as NewsTokenizeResponse;
  } catch (e) {
    return { tokens: [], error: String(e) };
  }
}
