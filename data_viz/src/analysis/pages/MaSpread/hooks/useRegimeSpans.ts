/**
 * useRegimeSpans — the Market Regimes row's span source
 * (stats.market_regimes): the code's contiguous same-regime spans, fetched
 * ONCE on the first regime pick (imperative ensureSpans — an effect that
 * both sets and depends on its own loading flag would kill its in-flight
 * fetch on the very re-render it triggers, leaving the row stuck disabled
 * with the shades never drawn), together with the spans' WAIT AUDIT
 * (2026-12-16, user-directed "implement Market Regimes in ma-spread
 * 100%/20%/80%" — the change-wait tables fitted 80/20, fetched in the
 * same ensure so the row's readout lands with the shading). A slow
 * response for a previous code never lands after a switch (guard ref);
 * a failure yields {} / null.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { fetchMarketRegimeSpans, fetchMarketRegimeWaitAudit } from "@/lib/api-client";
import type {
  MaSpreadSecType,
  MarketRegimeSpans,
  MarketRegimeWaitAudit,
} from "@shared/types";

export function useRegimeSpans(code: string, secType: MaSpreadSecType) {
  const [regimeSpans, setRegimeSpans] = useState<Partial<MarketRegimeSpans> | null>(null);
  const [waitAudit, setWaitAudit] = useState<MarketRegimeWaitAudit | null>(null);
  const [regimesLoading, setRegimesLoading] = useState(false);
  // Tracks the panel's current (secType, code) so a slow regime-span
  // response for a previous code never lands after a switch.
  const regimeCodeKeyRef = useRef(`${secType}:${code}`);
  useEffect(() => {
    regimeCodeKeyRef.current = `${secType}:${code}`;
  }, [code, secType]);
  // New code → the cached spans (and the in-flight flag) reset with the
  // panel's other per-code state.
  useEffect(() => {
    setRegimeSpans(null);
    setWaitAudit(null);
    setRegimesLoading(false);
  }, [code, secType]);

  // Fetch the spans + the wait audit ONCE per code — no-op while loaded
  // or in flight.
  const ensureSpans = useCallback(() => {
    if (regimeSpans != null || regimesLoading) return;
    setRegimesLoading(true);
    const reqKey = `${secType}:${code}`;
    fetchMarketRegimeSpans(code, secType)
      .then((d) => {
        if (regimeCodeKeyRef.current === reqKey) setRegimeSpans(d.spans ?? {});
      })
      .catch(() => {
        if (regimeCodeKeyRef.current === reqKey) setRegimeSpans({});
      })
      .finally(() => {
        if (regimeCodeKeyRef.current === reqKey) setRegimesLoading(false);
      });
    fetchMarketRegimeWaitAudit(code, secType)
      .then((d) => {
        if (regimeCodeKeyRef.current === reqKey) setWaitAudit(d.audit ?? null);
      })
      .catch(() => {
        if (regimeCodeKeyRef.current === reqKey) setWaitAudit(null);
      });
  }, [code, secType, regimeSpans, regimesLoading]);

  return { regimeSpans, regimesLoading, ensureSpans, waitAudit };
}
