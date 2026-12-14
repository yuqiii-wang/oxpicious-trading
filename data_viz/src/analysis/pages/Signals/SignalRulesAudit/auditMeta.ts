/**
 * The Signal Rules Audit page's API prefix — the responses the page
 * reads are cached by URL in the api-client (a 10-minute safety TTL), so
 * a run's refetch drops the prefix first (the Risks / Valuation pages'
 * pattern).
 */
export const AUDIT_API_PREFIX = "/api/analysis/signals-audit/";
