/**
 * Refresh (recompute) for the Rise/Fall Asymmetry page — the
 * useOffsetCorrRefresh shape: the Refresh button POSTs
 * /api/analysis/rise-fall/run (`python -m analysis.analysis_composites
 * --rf-only --sec-type <st> --codes <focus>`), a 3s run-tag poll keeps
 * the spinner in step (and restores it on mount if a run started
 * elsewhere), and tryAutoRun triggers the recompute ONCE per focus key
 * when the security has no gauge rows yet.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchAnalysisRunStatus,
  runRiseFallRefresh,
  RISE_FALL_RUN_TAG,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { RiseFallSecType } from "@shared/types";

export function useRiseFallRefresh(
  secType: RiseFallSecType,
  codes: string[],
): {
  refreshing: boolean;
  refreshError: string | null;
  /** Bumped after a run finishes — the page's data effect re-fetches. */
  refreshTick: number;
  handleRefresh: () => Promise<void>;
  /** Auto-trigger the recompute once per key (a fresh security with no
   *  materialized rows). */
  tryAutoRun: (key: string) => void;
} {
  const [refreshing, setRefreshing] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const autoRunKeyRef = useRef<string | null>(null);
  const secTypeRef = useRef(secType);
  const codesRef = useRef(codes);
  secTypeRef.current = secType;
  codesRef.current = codes;
  const wasRunningRef = useRef(false);

  // Poll the run tag while refreshing — also on mount once, so a run
  // started elsewhere restores the spinner.
  useEffect(() => {
    let cancelled = false;
    const poll = async () => {
      try {
        const st = await fetchAnalysisRunStatus([RISE_FALL_RUN_TAG]);
        if (cancelled) return;
        const running = Boolean(st[RISE_FALL_RUN_TAG]);
        if (wasRunningRef.current && !running) {
          invalidateCacheForPrefix("/api/analysis/rise-fall/");
          setRefreshTick((n) => n + 1);
        }
        wasRunningRef.current = running;
        setRefreshing(running);
      } catch {
        /* status is best-effort */
      }
    };
    void poll();
    if (!refreshing) return;
    const t = setInterval(() => { void poll(); }, 3000);
    return () => { cancelled = true; clearInterval(t); };
  }, [refreshing]);

  const handleRefresh = useCallback(async () => {
    setRefreshError(null);
    setRefreshing(true);
    wasRunningRef.current = true;
    const result = await runRiseFallRefresh(
      secTypeRef.current,
      codesRef.current,
    );
    if (result.already_running) return;
    setRefreshing(false);
    wasRunningRef.current = false;
    if (!result.success) {
      setRefreshError(
        `Rise/fall recompute failed${result.stderr_tail ? `: ${result.stderr_tail.slice(-300)}` : ""}`,
      );
      return;
    }
    invalidateCacheForPrefix("/api/analysis/rise-fall/");
    setRefreshTick((n) => n + 1);
  }, []);

  const tryAutoRun = useCallback(
    (key: string) => {
      if (autoRunKeyRef.current !== key) {
        autoRunKeyRef.current = key;
        void handleRefresh();
      }
    },
    [handleRefresh],
  );

  return { refreshing, refreshError, refreshTick, handleRefresh, tryAutoRun };
}
