/**
 * useForecastRunPoll — owns the Run Forecast process state for the
 * Forecast page (the multi-tag sibling of the Singleton page's
 * useProcessStatusPoll).
 *
 * The run POST resolves at the SUBMIT (the async-submit contract), so
 * this hook is the single source of truth for "is the forecast
 * pipeline running": it polls the enriched process-status endpoint for
 * the scope's forecast tags (one per sec_type — the equity All scope
 * runs index / etf / stock as three concurrent strategist processes)
 * and reports the active→inactive exit edge to the page (the reload /
 * failure-tail trigger). Cadence mirrors the singleton hook: 60s idle,
 * 5s while any process runs.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchStrategyProcessStatus,
  type StrategyProcessStatus,
} from "@/lib/api-client";

const STATUS_POLL_IDLE_MS = 60_000;
const STATUS_POLL_ACTIVE_MS = 5_000;

interface Options {
  /** The scope's forecast process-id-tags (empty disables the poll). */
  tags: ReadonlyArray<string>;
  /** The tags' exit edge — each tag's process exit_code (null when
   *  unknowable — an adopted run or an evicted tag) — fired once when
   *  the last running tag of a seen-active batch leaves the status. */
  onSettled: (exitCodes: Record<string, number | null>) => void;
}

export interface ForecastRunPoll {
  /** True while ANY forecast process holds one of the tags (the Run
   *  button's spinner + the in-progress alert). */
  active: boolean;
  /** True while a status fetch is in flight. */
  refreshing: boolean;
  /** Poll once right away (manual refresh / just-submitted). */
  refresh: () => void;
}

export function useForecastRunPoll({ tags, onSettled }: Options): ForecastRunPoll {
  const [active, setActive] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshSeq, setRefreshSeq] = useState(0);

  // The tags' identity: a scope switch replaces the batch and drops the
  // previous latch + active flag.
  const key = tags.join("|");
  const wasActiveRef = useRef(false);
  const onSettledRef = useRef(onSettled);
  useEffect(() => { onSettledRef.current = onSettled; }, [onSettled]);

  useEffect(() => {
    wasActiveRef.current = false;
    setActive(false);
  }, [key]);

  const poll = useCallback(async () => {
    if (tags.length === 0) return;
    setRefreshing(true);
    try {
      const status = await fetchStrategyProcessStatus(tags);
      const exitCodes: Record<string, number | null> = {};
      let now = false;
      for (const tag of tags) {
        const entry: StrategyProcessStatus | undefined = status[tag];
        if (entry?.running === true) now = true;
        exitCodes[tag] = entry?.exit_code ?? null;
      }
      setActive(now);
      // The exit edge fires only when a poll previously SAW a tag
      // active (unknown tags answer running:false — a fresh mount never
      // fires a stale settle).
      if (now) {
        wasActiveRef.current = true;
      } else if (wasActiveRef.current) {
        wasActiveRef.current = false;
        onSettledRef.current(exitCodes);
      }
    } catch {
      /* status poll is best-effort */
    } finally {
      setRefreshing(false);
    }
  }, [tags]);

  useEffect(() => {
    void poll();
  }, [poll, refreshSeq]);

  useEffect(() => {
    if (tags.length === 0) return;
    const timer = setInterval(poll, active ? STATUS_POLL_ACTIVE_MS : STATUS_POLL_IDLE_MS);
    return () => clearInterval(timer);
  }, [poll, active, tags]);

  const refresh = useCallback(() => setRefreshSeq((s) => s + 1), []);

  return { active, refreshing, refresh };
}
