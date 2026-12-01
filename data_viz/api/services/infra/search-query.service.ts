/**
 * Search-query segmentation service — the query side of the text schema's
 * GIN full-text search for the Node API.
 *
 * The text/llm schemas' `search_tsv` columns are StructBERT-segmented weighted
 * tsvectors (written by _common.tokenization.SearchIndexer), so a Chinese
 * query matches nothing unless it is segmented the SAME way — a raw Chinese
 * sentence is one giant 'simple'-config lexeme. The segmenter is a torch
 * model the Node process cannot run, so this service calls the resident
 * local-model host's HTTP endpoint (server_cluster/llm,
 * POST http://127.0.0.1:8767/v1/tokenization/segment — {texts} in,
 * {words} out; the 2026-11 refactor of the former local WSL CLI spawn)
 * and caches the result.
 *
 * Contract — segmentSearchTerms(search):
 *   • whitespace-split into terms, capped at the 16-term budget;
 *   • each CJK-bearing term → its to_tsquery('simple') PREDICATE — the
 *     segmented word lexemes PLUS the CJK word-join bigrams
 *     (cjkWordJoins below), arranged so the compound is satisfied by
 *     EITHER form: `('保险资金') | ('保险' & '资金')` — a compound the
 *     segmenter emitted WHOLE carries the join lexeme only, a split one
 *     the words only; null when segmentation failed;
 *   • non-CJK terms → null (the 'simple' config already handles latin text;
 *     callers keep their ILIKE clause for those);
 *   • whole-call failure (HTTP error, unparseable body, timeout) → null
 *     for every term — callers degrade to the pre-GIN substring search.
 *   Callers MUST build the clause with to_tsquery (NOT
 *   websearch_to_tsquery — the predicate is tsquery syntax).
 *
 * Results are cached (1 h TTL, 200 entries) so repeat searches — paging,
 * re-picking a date under an active search, the AI page's calendar+items
 * pair — cost no model call; the in-flight map dedupes the same query's
 * concurrent calls (first search ~seconds: model load if offloaded).
 */

/** CJK ideographs (extension A + unified + compatibility) — the same ranges
 *  the Python segmenter gates on (_common/tokenization/chinese_word_segmenter). */
const CJK_RE = /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/;

/** Must match the CLI's MAX_TERMS (_common/tokenization/__main__.py). */
const MAX_TERMS = 16;

/** WSL spawn wall-clock budget (torch import + model load + inference). */
const SEGMENT_TIMEOUT_MS = 90_000;

const CACHE_TTL_MS = 60 * 60 * 1000;
const CACHE_MAX_ENTRIES = 200;

interface CacheEntry {
  terms: Array<string | null>;
  cachedAt: number;
}

const cache = new Map<string, CacheEntry>();

/** In-flight segmentation promises, keyed like the cache — the pages fire
 *  calendar/authors/items (or calendar+items) CONCURRENTLY with the same
 *  search string, and those callers must share one spawn (the py-runner's
 *  process-id-tag dedupe alone would resolve the siblings immediately with
 *  empty stdout, silently degrading them to the substring-only path). */
const inFlight = new Map<string, Promise<Array<string | null> | null>>();

function cacheGet(key: string): Array<string | null> | null {
  const hit = cache.get(key);
  if (!hit) return null;
  if (Date.now() - hit.cachedAt > CACHE_TTL_MS) {
    cache.delete(key);
    return null;
  }
  return hit.terms;
}

function cachePut(key: string, terms: Array<string | null>): void {
  if (cache.size >= CACHE_MAX_ENTRIES) {
    const oldest = cache.keys().next().value;
    if (oldest !== undefined) cache.delete(oldest);
  }
  cache.set(key, { terms, cachedAt: Date.now() });
}

/** The one term splitter for the text-schema search clauses — services use
 *  it for BOTH the ILIKE terms and the segmentation so the two stay
 *  position-aligned. */
export function splitSearchTerms(search: string | null | undefined): string[] {
  return (search ?? "").trim().split(/\s+/).filter(Boolean).slice(0, MAX_TERMS);
}

/**
 * Segment a raw search string per whitespace term for the text-schema
 * full-text clauses. Position-aligned with splitSearchTerms — services
 * split with it, then zip.
 */
export async function segmentSearchTerms(
  search: string,
): Promise<Array<string | null> | null> {
  const trimmed = search.trim();
  if (!trimmed) return [];
  const terms = splitSearchTerms(trimmed);

  if (!terms.some((t) => CJK_RE.test(t))) {
    // Pure-ASCII search: nothing to segment, no WSL spawn.
    return terms.map(() => null);
  }
  const cached = cacheGet(trimmed);
  if (cached) return cached;
  const pending = inFlight.get(trimmed);
  if (pending) return pending;

  const promise = segmentViaHttp(trimmed, terms);
  inFlight.set(trimmed, promise);
  void promise.finally(() => inFlight.delete(trimmed));
  return promise;
}

/** One HTTP call to the local-model host + per-term join. Never rejects —
 *  every failure mode resolves null (callers degrade to the
 *  substring-only path). */
async function segmentViaHttp(
  trimmed: string,
  terms: string[],
): Promise<Array<string | null> | null> {
  // Per-term texts (the whitespace split IS the segmentation unit — the
  // HTTP contract segments each text independently, order preserved).
  const cjkTerms = terms.filter((t) => CJK_RE.test(t));
  let wordLists: unknown;
  try {
    wordLists = await Promise.race([
      segmentRequest(cjkTerms),
      new Promise<"timeout">((resolve) =>
        setTimeout(() => resolve("timeout"), SEGMENT_TIMEOUT_MS),
      ),
    ]);
  } catch (err) {
    console.error(
      `[search-query] segmentation failed for "${trimmed.slice(0, 80)}":`,
      err instanceof Error ? err.message : err,
    );
    return null;
  }
  if (wordLists === "timeout") {
    console.error(
      `[search-query] segmentation timed out after ${SEGMENT_TIMEOUT_MS}ms `
        + `for "${trimmed.slice(0, 80)}"`,
    );
    return null;
  }
  if (
    !Array.isArray(wordLists) ||
    wordLists.length !== cjkTerms.length ||
    wordLists.some(
      (w) => !Array.isArray(w) || w.some((s) => typeof s !== "string"),
    )
  ) {
    console.error(
      `[search-query] segmentation failed for "${trimmed.slice(0, 80)}":`,
      "unparseable response body",
    );
    return null;
  }
  // Zip back onto the full term list: CJK terms → their to_tsquery
  // predicate (words + the CJK word-join bigrams, compound satisfied by
  // EITHER form), non-CJK terms → null (the ILIKE clause's business).
  // A term whose every token is a skip word → null (the ILIKE fallback).
  const byTerm = new Map<string, string>();
  cjkTerms.forEach((term, i) => {
    const words = (wordLists as string[][])[i];
    const predicate = tsqueryPredicate(words, cjkWordJoins(words));
    if (predicate) byTerm.set(term, predicate);
  });
  const out = terms.map((t) => byTerm.get(t) ?? null);
  cachePut(trimmed, out);
  return out;
}

/** Pure word token: CJK/latin/digit ONLY — a token carrying punctuation
 *  is unwordy and cuts the join between its neighbours. */
const WORD_TOKEN_RE =
  /^[0-9A-Za-z\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+$/;

/** CJK word-join bigrams — MUST mirror SearchIndexer._cjk_word_joins
 *  (_common/tokenization/search_indexing.py): every ADJACENT pair of
 *  pure word tokens that EACH carry a CJK character becomes one extra
 *  lexeme, the compound the segmenter split (保险 + 资金 -> 保险资金).
 *  An unwordy (punctuation) token between two words cuts its two
 *  joins; latin/digit words never take part (``ma spread`` must not
 *  become ``maspread``). */
function cjkWordJoins(words: string[]): string[] {
  const joins: string[] = [];
  for (let i = 1; i < words.length; i++) {
    const left = words[i - 1];
    const right = words[i];
    if (!WORD_TOKEN_RE.test(left) || !WORD_TOKEN_RE.test(right)) continue;
    if (!CJK_RE.test(left) || !CJK_RE.test(right)) continue;
    joins.push(left + right);
  }
  return joins;
}

/** The per-term to_tsquery('simple') predicate: the JOIN lexemes all
 *  present OR the word lexemes all present (MUST mirror
 *  SearchIndexer.tsquery_predicate — a compound the segmenter emitted
 *  WHOLE carries the join lexeme only, a split one the words only).
 *  Tokens are quoted literal lexemes; non-wordy tokens (punctuation)
 *  never enter. Empty string when nothing survives (all skip words). */
function tsqueryPredicate(words: string[], joins: string[]): string {
  const quote = (t: string) => `'${t.replace(/'/g, "''")}'`;
  const clause = (toks: string[]) =>
    toks.filter((t) => WORD_TOKEN_RE.test(t)).map(quote).join(" & ");
  const joinClause = clause(joins);
  const partClause = clause(words);
  if (joinClause && partClause) return `(${joinClause}) | (${partClause})`;
  if (joinClause) return `(${joinClause})`;
  if (partClause) return `(${partClause})`;
  return "";
}

const SEGMENTER_BASE_URL = "http://127.0.0.1:8767";

/** The known-dummy credential — the segment route verifies the Bearer
 *  like every local-model-host serving route (the host checks the
 *  header's presence, not the secret). */
const SEGMENTER_BEARER = "lmh-dummy";

/** One POST /v1/tokenization/segment — {texts} in, {words} out
 *  (server_cluster/llm, the word-segmenter-zh backend). */
async function segmentRequest(texts: string[]): Promise<unknown> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), SEGMENT_TIMEOUT_MS);
  try {
    const res = await fetch(
      `${SEGMENTER_BASE_URL}/v1/tokenization/segment`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${SEGMENTER_BEARER}`,
        },
        body: JSON.stringify({ texts }),
        signal: controller.signal,
      },
    );
    if (!res.ok) {
      throw new Error(`segmenter HTTP ${res.status}`);
    }
    const body = (await res.json()) as { words?: unknown };
    return body?.words ?? null;
  } finally {
    clearTimeout(timer);
  }
}
