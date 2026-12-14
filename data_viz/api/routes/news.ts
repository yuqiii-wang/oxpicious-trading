/**
 * News API routes — read access to the text schema (populated by builds.text).
 *
 *   GET /api/news/themes
 *     Sector → industry tree (SectorNode[]) with news counts per industry.
 *     Industry level only — items[] is always empty (no L3 security level).
 *
 *   GET /api/news/providers?sector_id=&industry_id=&industry_ids=&search=&search_mode=&author=
 *     Every DISTINCT text.news.source with its article count, ordered by
 *     the curated static.news_prestige rank (provider-level rows) then
 *     count — the News page's Provider chip row. prestige rides along
 *     for the chip tooltip. Scoped by everything EXCEPT the source
 *     itself.
 *
 *   GET /api/news/calendar?sector_id=&industry_id=&industry_ids=&search=&start=&end=&is_stimulus=&is_market=&is_industry=&is_funding=&important=
 *     Per-day news counts for the date bar's dots; co-filtered by the
 *     classification scope + keyword search so the bar reacts to the nav.
 *     industry_ids (comma-joined, present-even-empty) is the explicit-set
 *     scope used by the composites page's multi-select / ranked-industries
 *     scopes — same semantics as the AI routes'.
 *
 *   GET /api/news/items?sector_id=&industry_id=&industry_ids=&search=&search_mode=&date=&limit=&offset=&is_stimulus=&is_market=&is_industry=&is_funding=&important=
 *     One page of articles for the same filters (+ optional single-day pick).
 *     search_mode=any ORs the whitespace terms (tokenized question search)
 *     instead of the default AND. The `is_<key>` params filter on the
 *     jev verdicts (text.news_digestions.is_<key>, one per
 *     NEWS_VERDICT_KEYS: is_stimulus = concrete market-stimulating content,
 *     is_market = about the market incl. investor discussions, is_industry
 *     = a specific industry / sector is the subject, is_funding = explicit
 *     new capital about to flow — keyword-gated reads); true keeps only the
 *     flagged articles, false/absent leaves that verdict unfiltered, and
 *     several ON at once AND together. `important=true` keeps only the
 *     articles carrying a policy-importance rank >= 1
 *     (text.news_digestions.importance_rank: ministry/central).
 *
 *   GET /api/news/tokenize?text_b64=
 *     Naive tokenization of a question into news-taxonomy keywords
 *     (builds.text.tokenize via WSL python) — feeds the question bar's
 *     LOCAL search.
 *
 *   GET /api/news/item?news_id= / GET /api/news/comments?news_id=
 *     Full article row (untruncated content + comment_count) and the
 *     threaded comment tree for one article — the shared NewsFeedPage's
 *     click-to-expand card lazily fetches these.
 *
 *   DEFAULT EXCLUSIONS — every list endpoint (themes, providers, authors,
 *   calendar, items) drops articles whose digestion flagged is_fake_news
 *   and rows whose ORIGIN (source, author-coalesced) is blocklisted in
 *   text.news_providers (the news_audit >1-fake auto-block). Pass
 *   include_fake=true / include_blocked=true to opt back in (the News
 *   Audit page's item drill-down does).
 *
 *   POST /api/news/search  body: { question, source, author }
 *     Interactive ONLINE question search (the News page's question bar):
 *     spawns the source's downloader in one-off question mode via the shared
 *     WSL py-runner, WAITS for it to exit, parses the marker-prefixed JSON
 *     envelope from stdout and returns the raw items. The downloader pools
 *     the question's segmented query variants (the API caps one query at 10
 *     items and cannot paginate), drops future-dated items and dedupes the
 *     pool by ContentID. A successful search then SUBMITS the zhihu-scoped
 *     builds.text ingestion fire-and-forget (stable process-id-tag — repeat
 *     searches dedupe onto one run) so the corpus refreshes without waiting
 *     for the nightly build; build_submitted carries the submit verdict.
 *     Only sources in NEWS_SEARCH_ENABLED_SOURCES are accepted (currently
 *     zhihu).
 */
import { Router, type Request, type Response } from "express";
import { boolParam, HttpError, intParam, sendError, wrapAsync } from "../lib/http.js";
import {
  getNewsItem,
  listNewsAuthors,
  listNewsCalendar,
  listNewsComments,
  listNewsItems,
  listNewsProviders,
  listNewsStrategyThemes,
  listNewsThemes,
} from "../services/market/news.service.js";
import { segmentSearchTerms } from "../services/infra/search-query.service.js";
import { runPythonModule, submitPythonModule } from "../services/infra/py-runner.service.js";
import { LABEL_CODE } from "../services/infra/label-codes.js";
import { NEWS_VERDICT_KEYS, type NewsSearchItem, type NewsVerdictKey } from "../../shared/types.js";

/** Word cap for the /search-tokens fallback list — enough OR terms for
 *  recall, small enough for the UI's Local chip to stay readable. */
const SEARCH_TOKENS_MAX_WORDS = 12;

const router = Router();

function str(v: unknown): string | undefined {
  return typeof v === "string" && v.trim() !== "" ? v.trim() : undefined;
}

/** Like str(), but the EMPTY STRING survives (trimmed) — the author
 *  param's provider-level sentinel: text.news origins carry author = ''
 *  for "the source's own rows", so author= filters to exactly that
 *  origin grain (null/absent still = no author filter). */
function strKeepEmpty(v: unknown): string | undefined {
  return typeof v === "string" ? v.trim() : undefined;
}

/** industry_ids list — comma-joined. PRESENT (even empty) scopes to exactly
 *  that set (empty → no rows); ABSENT leaves the scope to the other params.
 *  Same semantics as the AI routes' industry_ids. */
function industryIds(v: unknown): string[] | null {
  if (v === undefined) return null;
  return String(v).split(",").map((s) => s.trim()).filter(Boolean);
}

/** Keyword-search term combinator: "any" (OR across terms — used by the
 *  question bar's tokenized local search) or the default "all" (AND). */
function searchMode(v: unknown): "any" | "all" {
  return str(v) === "any" ? "any" : "all";
}

/** Opt-outs from the API's DEFAULT exclusions (fake verdicts + blocked
 *  origins — see news.service defaultExclusionSql). Absent/false = the
 *  default filter stays on; the News page never sends these (the audit
 *  page's item drill-down sends both to see what it audits). */
function exclusions(req: Request): { includeFake: boolean; includeBlocked: boolean } {
  return {
    includeFake: boolParam(req, "include_fake") ?? false,
    includeBlocked: boolParam(req, "include_blocked") ?? false,
  };
}

/** Jev-verdict filter params — one optional boolean per REGISTERED verdict
 *  (`is_<key>` = text.news_digestions.is_<key>; NEWS_VERDICT_KEYS is the
 *  closed list, so an unknown `is_*` param is simply never read). Each
 *  true keeps only the articles that verdict flagged; false/absent leaves
 *  it unfiltered; several verdicts AND together (the service's clause). */
function verdictParams(req: Request): { verdicts: NewsVerdictKey[] } {
  return {
    verdicts: NEWS_VERDICT_KEYS.filter((key) => boolParam(req, `is_${key}`) ?? false),
  };
}

/** Registry-type filter params — provider_type / news_type LABELS
 *  ('prc_gov', 'social_media', …), validated against LABEL_CODE so the
 *  service's integer param is always a real code. Absent = no filter. */
function registryTypeParams(req: Request): { providerType: string | null; newsType: string | null } {
  const pick = (param: string, domain: "provider_type" | "news_type"): string | null => {
    const v = str(req.query[param]);
    if (!v) return null;
    if (!(v in LABEL_CODE[domain])) {
      throw HttpError.invalidParam(param, `unknown ${domain} label '${v}'`);
    }
    return v;
  };
  return {
    providerType: pick("provider_type", "provider_type"),
    newsType: pick("news_type", "news_type"),
  };
}

/** Sources that support the interactive question search — the News page
 *  disables every other source chip while the question bar has input.
 *  Mirrored UI-side (NewsPage QUESTION_SEARCH_ENABLED_SOURCES). */
const NEWS_SEARCH_ENABLED_SOURCES = new Set<string>(["zhihu"]);

/** Python-side marker (downloads/macro/zhihu/news SEARCH_RESULT_MARKER) —
 *  the logger stream shares stdout, so scan for the LAST marker line. */
const SEARCH_RESULT_MARKER = "@@NEWS_SEARCH_JSON@@";

router.get("/themes", wrapAsync(async (req: Request, res: Response) => {
  const types = registryTypeParams(req);
  res.json(await listNewsThemes(
    str(req.query.source) ?? null,
    str(req.query.author) ?? null,
    exclusions(req),
    types.providerType,
    types.newsType,
  ));
}));

router.get("/strategy-themes", wrapAsync(async (req: Request, res: Response) => {
  const types = registryTypeParams(req);
  res.json(await listNewsStrategyThemes(
    str(req.query.source) ?? null,
    str(req.query.author) ?? null,
    exclusions(req),
    types.providerType,
    types.newsType,
  ));
}));

router.get("/authors", wrapAsync(async (req: Request, res: Response) => {
  res.json(
    await listNewsAuthors({
      sectorId: str(req.query.sector_id) ?? null,
      industryId: str(req.query.industry_id) ?? null,
      search: str(req.query.search) ?? null,
      searchAny: searchMode(req.query.search_mode) === "any",
      source: str(req.query.source) ?? null,
      ...registryTypeParams(req),
      ...exclusions(req),
    }, str(req.query.author_search) ?? null),
  );
}));

// GET /api/news/providers — every DISTINCT text.news.source with its
// article count, ordered by the curated static.news_prestige rank then
// count (the News page's Provider chips; scoped by everything EXCEPT the
// source itself). prestige rides along for the chip tooltip.
router.get("/providers", wrapAsync(async (req: Request, res: Response) => {
  res.json(
    await listNewsProviders({
      sectorId: str(req.query.sector_id) ?? null,
      industryId: str(req.query.industry_id) ?? null,
      industryIds: industryIds(req.query.industry_ids),
      search: str(req.query.search) ?? null,
      searchAny: searchMode(req.query.search_mode) === "any",
      author: strKeepEmpty(req.query.author) ?? null,
      ...registryTypeParams(req),
      ...exclusions(req),
    }),
  );
}));

router.get("/calendar", wrapAsync(async (req: Request, res: Response) => {
  res.json(
    await listNewsCalendar({
      sectorId: str(req.query.sector_id) ?? null,
      industryId: str(req.query.industry_id) ?? null,
      industryIds: industryIds(req.query.industry_ids),
      search: str(req.query.search) ?? null,
      searchAny: searchMode(req.query.search_mode) === "any",
      source: str(req.query.source) ?? null,
      author: str(req.query.author) ?? null,
      bigFluctuationOnly: boolParam(req, "is_big_fluctuation") ?? false,
      importanceOnly: boolParam(req, "important") ?? false,
      ...verdictParams(req),
      start: str(req.query.start) ?? null,
      end: str(req.query.end) ?? null,
      ...registryTypeParams(req),
      ...exclusions(req),
    }),
  );
}));

router.get("/items", wrapAsync(async (req: Request, res: Response) => {
  res.json(
    await listNewsItems({
      sectorId: str(req.query.sector_id) ?? null,
      industryId: str(req.query.industry_id) ?? null,
      industryIds: industryIds(req.query.industry_ids),
      search: str(req.query.search) ?? null,
      searchAny: searchMode(req.query.search_mode) === "any",
      source: str(req.query.source) ?? null,
      // strKeepEmpty: author='' (the provider-level sentinel) is a REAL
      // filter, not a missing param (the News Audit origin expansion).
      author: strKeepEmpty(req.query.author) ?? null,
      bigFluctuationOnly: boolParam(req, "is_big_fluctuation") ?? false,
      importanceOnly: boolParam(req, "important") ?? false,
      ...verdictParams(req),
      ...registryTypeParams(req),
      date: str(req.query.date) ?? null,
      dateFrom: str(req.query.date_from) ?? null,
      dateTo: str(req.query.date_to) ?? null,
      limit: intParam(req, "limit") ?? null,
      offset: intParam(req, "offset") ?? null,
      ...exclusions(req),
    }),
  );
}));

// GET /api/news/item?news_id= — full article row (untruncated content +
// comment count) for the feed's click-to-expand card.
router.get("/item", wrapAsync(async (req: Request, res: Response) => {
  const newsId = Number(req.query.news_id);
  if (!Number.isFinite(newsId) || newsId <= 0) throw HttpError.missingParam("news_id");
  res.json(await getNewsItem(newsId));
}));

// GET /api/news/comments?news_id= — threaded comments of one article
// (roots by votes, replies nested under their root).
router.get("/comments", wrapAsync(async (req: Request, res: Response) => {
  const newsId = Number(req.query.news_id);
  if (!Number.isFinite(newsId) || newsId <= 0) throw HttpError.missingParam("news_id");
  res.json(await listNewsComments(newsId));
}));

// ---------------------------------------------------------------------------
//  Naive tokenization for the question bar's LOCAL search.
//
//  Spawns `python -m builds.text.tokenize --text-b64 <q>` via the shared WSL
//  py-runner: splits the raw question into curated news-taxonomy keywords
//  (builds.text.keywords) that then drive the SAME /api/news/items keyword
//  search the old header bar drove (with search_mode=any — OR across tokens).
//  Deduped by a fixed process-id-tag (tokenization is pure CPU, ~seconds).
// ---------------------------------------------------------------------------
const TOKENIZE_RESULT_MARKER = "@@NEWS_TOKENIZE_JSON@@";

/**
 * Standard base64 → URL-safe alphabet for PYTHON ARGV. The cluster's arg
 * charset (server_cluster/_common/catalog.SEGMENT_RE) allows `+` but NOT
 * `/`, so a standard-alphabet payload carrying a `/` (~every 64 chars)
 * gets the submit rejected as UPSTREAM_FAILED. Translating to the
 * URL-safe alphabet (`+`→`-`, `/`→`_`, padding `=` stays) fits the
 * charset; the Python decoders read BOTH alphabets via
 * `base64.b64decode(v, altchars=b"-_")`.
 */
function clusterSafeB64(b64: string): string {
  return b64.replace(/\+/g, "-").replace(/\//g, "_");
}

router.get("/tokenize", wrapAsync(async (req: Request, res: Response) => {
  const textB64 = str(req.query.text_b64);
  if (!textB64) throw HttpError.missingParam("text_b64");
  const result = await runPythonModule(
    "builds.text.tokenize",
    ["--text-b64", clusterSafeB64(textB64)],
    { processIdTag: "news-tokenize" },
  );
  let tokens: string[] | null = null;
  const idx = result.stdout.lastIndexOf(TOKENIZE_RESULT_MARKER);
  if (idx >= 0) {
    try {
      const payload = JSON.parse(result.stdout.slice(idx + TOKENIZE_RESULT_MARKER.length));
      tokens = Array.isArray(payload?.tokens) ? payload.tokens : null;
    } catch {
      tokens = null;
    }
  }
  if (tokens === null) {
    sendError(res, 500, "tokenize failed", "UPSTREAM_FAILED", {
      stderr_tail: result.stderr.slice(-1000) || result.stdout.slice(-1000),
    });
    return;
  }
  res.json({ tokens });
}));

// ---------------------------------------------------------------------------
//  Segmented search tokens for the question bar's full-text FALLBACK.
//
//  When the taxonomy tokenizer matches nothing, the page searches the
//  question's StructBERT-segmented WORDS instead (search_mode=any ORs
//  them): a whole raw sentence as ONE term would AND all its words in the
//  GIN search_tsv and match nothing. Spawns the shared query segmenter
//  (python -m _common.tokenization via search-query.service — cached per
//  search string) and flattens the per-term token strings into an ordered
//  word list.
// ---------------------------------------------------------------------------
router.get("/search-tokens", wrapAsync(async (req: Request, res: Response) => {
  const textB64 = str(req.query.text_b64);
  if (!textB64) throw HttpError.missingParam("text_b64");
  const raw = Buffer.from(textB64, "base64").toString("utf8");
  const segmented = await segmentSearchTerms(raw);
  if (segmented === null) {
    sendError(res, 500, "segmentation failed", "UPSTREAM_FAILED");
    return;
  }
  const words: string[] = [];
  for (const tokens of segmented) {
    // tokens are to_tsquery PREDICATES now (quoted lexemes over & | —
    // search-query.service): the OR chip wants the LEXEMES themselves
    for (const m of (tokens ?? "").matchAll(/'([^']+?)'/g)) {
      // Single-character words are segmentation noise in an OR search
      // (六代机 -> 六/代/机 floods the results with 机) — keep >= 2 chars.
      if (m[1].length >= 2 && !words.includes(m[1])) words.push(m[1]);
    }
  }
  res.json({ tokens: words.slice(0, SEARCH_TOKENS_MAX_WORDS) });
}));

// ---------------------------------------------------------------------------
//  Interactive question search (News page question bar).
//
//  Spawns `python -m downloads.macro.zhihu.news --question-b64 <q>
//  [--author-b64 <a>] --count 10` via the shared WSL py-runner and waits.
//  Question/author travel base64-encoded because runPythonModule joins argv
//  with spaces inside a bash -lc command line — raw free text (spaces,
//  quotes, $) would be mangled by shell parsing. Deduped by process-id-tag
//  `news-search:<source>`: a second submit while one is in flight resolves
//  immediately with `already_running: true`.
// ---------------------------------------------------------------------------
router.post("/search", wrapAsync(async (req: Request, res: Response) => {
  const question = typeof req.body?.question === "string" ? req.body.question.trim() : "";
  const source = typeof req.body?.source === "string" ? req.body.source.trim() : "";
  const author = typeof req.body?.author === "string" ? req.body.author.trim() : "";

  if (!question) throw HttpError.missingParam("question");
  if (!NEWS_SEARCH_ENABLED_SOURCES.has(source)) {
    throw new HttpError(
      400,
      "INVALID_PARAM",
      `Source '${source || "(none)"}' is not enabled for question search (enabled: ${[...NEWS_SEARCH_ENABLED_SOURCES].join(", ")})`,
    );
  }

  const tag = `news-search:${source}`;
  const args = [
    "--question-b64", clusterSafeB64(Buffer.from(question, "utf8").toString("base64")),
    "--count", "10",
  ];
  if (author) {
    args.push("--author-b64", clusterSafeB64(Buffer.from(author, "utf8").toString("base64")));
  }
  console.log(
    `[news/search] python -m downloads.macro.zhihu.news --question "${question}" source=${source} author=${author || "-"}`,
  );

  const result = await runPythonModule("downloads.macro.zhihu.news", args, {
    processIdTag: tag,
  });

  // Parse the result envelope: last marker-prefixed line of stdout.
  let payload: {
    success?: boolean;
    total_returned?: number;
    returned?: number;
    dropped_future?: number;
    queries?: string[];
    out_file?: string;
    items?: NewsSearchItem[];
  } | null = null;
  const idx = result.stdout.lastIndexOf(SEARCH_RESULT_MARKER);
  if (idx >= 0) {
    try {
      payload = JSON.parse(result.stdout.slice(idx + SEARCH_RESULT_MARKER.length));
    } catch {
      payload = null;
    }
  }

  // Fire-and-forget ingestion: the artifact only joins text.news via
  // builds.text, so a successful search submits the zhihu-scoped build
  // right away instead of waiting for the nightly run. The STABLE tag
  // dedupes repeat searches (and a build already in flight) onto one run;
  // a submit refusal never fails the search response (the artifact still
  // ingests on the next scheduled build either way).
  let buildSubmitted: boolean | null = null;
  let buildAlreadyRunning: boolean | null = null;
  if (result.success && payload?.success === true && (payload.items?.length ?? 0) > 0) {
    const submit = await submitPythonModule(
      "builds.text", ["--sources", "zhihu"],
      { processIdTag: "builds-text-news-search" },
    );
    buildSubmitted = submit.accepted;
    buildAlreadyRunning = submit.already_running;
    if (!submit.accepted) {
      console.warn(`[news/search] builds.text submit refused: ${submit.error}`);
    }
  }

  res.json({
    success: result.success && payload?.success === true,
    already_running: result.already_running === true,
    question,
    source,
    author: author || null,
    total: payload?.returned ?? 0,
    total_returned: payload?.total_returned ?? 0,
    dropped_future: payload?.dropped_future ?? 0,
    queries: payload?.queries ?? [],
    build_submitted: buildSubmitted,
    build_already_running: buildAlreadyRunning,
    out_file: payload?.out_file ?? null,
    items: payload?.items ?? [],
    stdout_tail: result.stdout.slice(-2000),
    stderr_tail: result.stderr.slice(-2000),
  });
}));

export default router;
