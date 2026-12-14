/**
 * Analysis Signals Custom API client — the Signals "Custom" page's
 * readers (2026-12-10), modelled on analysis-signals-valuation.ts.
 *
 * Backed by analysis_signals.{custom_rules, custom_signals} — the CUSTOM
 * rules tier (fired as defined; first rule open_close_gap). The rules
 * response carries the freshness pair (last_date = the newest rules
 * rewrite date; source_last_date = the code's newest bar) for the
 * page's ad-hoc run button — the EVENTS are sparse by design and never
 * a freshness signal.
 */
import { fetchJson } from "./_cache";
import type {
  CustomHistoryResponse,
  CustomRulesResponse,
  CustomSecType,
} from "@shared/types";

const SIGNALS_CUSTOM_API = "/api/analysis/signals/custom";

/** One security's rule rows (both actions) + the freshness pair. */
export function fetchCustomRules(
  secType: CustomSecType,
  code: string,
): Promise<CustomRulesResponse> {
  const params = new URLSearchParams({ sec_type: secType, code });
  return fetchJson<CustomRulesResponse>(
    `${SIGNALS_CUSTOM_API}/rules?${params.toString()}`,
  );
}

/** One security's fired events (newest first), each with the qualifying
 *  stretch's cutoff date. */
export function fetchCustomHistory(
  secType: CustomSecType,
  code: string,
): Promise<CustomHistoryResponse> {
  const params = new URLSearchParams({ sec_type: secType, code });
  return fetchJson<CustomHistoryResponse>(
    `${SIGNALS_CUSTOM_API}/history?${params.toString()}`,
  );
}
