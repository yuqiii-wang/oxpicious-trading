import { fetchJson, invalidateCacheForPrefix } from "./_cache";
import type { IssuerResponse } from "@shared/types";

/** Invalidate every cached /api/sec-issuers entry for one security code. */
export function invalidateSecIssuerCache(code: string): void {
  const qs = new URLSearchParams({ code }).toString();
  invalidateCacheForPrefix(`/api/sec-issuers?${qs}`);
}

/** Fetch the security's ISSUER (ETF fund manager / stock listed company;
 *  null for indices and securities with no curated issuer row). */
export function fetchSecIssuer(code: string): Promise<IssuerResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  const qs = params.toString();
  return fetchJson<IssuerResponse>(`/api/sec-issuers${qs ? `?${qs}` : ""}`);
}
