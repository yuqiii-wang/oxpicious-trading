/**
 * SideBalancePanel — the Signal Rules Audit page's buy/sell BIAS read:
 * the side-balance ladder of ONE signal series (the pick strip above
 * the chart) with the pipeline's verdict lines below it. The recompute
 * button POSTs /signals-audit/run {balance: true} — a SUBMITTED run
 * (`python -m analysis.signal_rules_audit --balance`, minutes: the
 * census pass + the widened-grid sweep of every nested-carve family) —
 * and the panel polls the process-id-tag registry until it exits, so a
 * page refresh while the sweep runs puts the button straight back into
 * its spinning state (the AnalysisRunButton pattern). Every number is
 * the pipeline's; the UI groups and reads it aloud.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Alert,
  Box,
  CircularProgress,
  IconButton,
  Stack,
  Tooltip,
  Typography,
} from "@mui/material";
import { Refresh } from "@mui/icons-material";
import {
  fetchAnalysisRunStatus,
  fetchSignalSideBalance,
  invalidateCacheForPrefix,
  SIGNAL_SIDE_BALANCE_RUN_TAG,
  startSignalSideBalanceRun,
} from "@/lib/api-client";
import { SignalPopulationToggles } from "@/shared/components/signal-code-trend";
import { useChartData } from "@/shared/charts/base-chart";
import { AUDIT_API_PREFIX } from "./auditMeta";
import SideBalanceChart from "./SideBalanceChart";
import {
  groupSeries,
  ladderVerdict,
  mostBiasedIndex,
  type SeriesLadder,
} from "./sideBalance";

/** Poll interval (ms) while the submitted sweep is in flight. */
const REMOTE_POLL_MS = 3000;

export default function SideBalancePanel() {
  const { data, loading, error, refresh } = useChartData(
    () => fetchSignalSideBalance(),
    [],
  );
  const series = useMemo(() => groupSeries(data?.rows), [data]);
  const [pickKey, setPickKey] = useState<number | null>(null);

  // The picked series, or the most imbalanced one until the user picks.
  const ladder = useMemo<SeriesLadder | null>(() => {
    if (series.length === 0) return null;
    const i = pickKey != null ? series.findIndex((s) => s.key === pickKey) : -1;
    return series[i >= 0 ? i : mostBiasedIndex(series)];
  }, [series, pickKey]);
  const verdict = useMemo(
    () => (ladder != null ? ladderVerdict(ladder) : null),
    [ladder],
  );

  const pickLabels = useMemo(
    () => Object.fromEntries(series.map((s) => [String(s.key), s.label])),
    [series],
  );

  // ---- The recompute run: submit, then poll the tag until it exits. ----
  const [busy, setBusy] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  // Bumping `watch` restarts the poll loop; `followRef` marks a loop
  // that was started by a click (it refetches when the run exits).
  const [watch, setWatch] = useState(0);
  const followRef = useRef(false);
  // The computed_at seen when the click started — a followed run that
  // leaves it unchanged wrote nothing (a failed sweep).
  const beforeRef = useRef<string | null | undefined>(undefined);
  const latestComputedRef = useRef<string | undefined>(undefined);
  latestComputedRef.current = data?.rows[0]?.computed_at;

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const followed = followRef.current;
    followRef.current = false;
    let seenRunning = followed;
    // consecutive "not running" readings — a DROPPED status request also
    // reads as not running, so a followed run is given a confirming read
    let quiet = 0;
    const poll = async () => {
      const status = await fetchAnalysisRunStatus([SIGNAL_SIDE_BALANCE_RUN_TAG]);
      if (cancelled) return;
      if (status[SIGNAL_SIDE_BALANCE_RUN_TAG]) {
        seenRunning = true;
        quiet = 0;
        setBusy(true);
        timer = setTimeout(poll, REMOTE_POLL_MS);
        return;
      }
      quiet += 1;
      if (seenRunning && quiet < 2) {
        timer = setTimeout(poll, REMOTE_POLL_MS);
        return;
      }
      setBusy(false);
      if (seenRunning) {
        // the client caches responses by URL — drop the pre-run answers
        // before the refetch (the Risks / Valuation pages' pattern)
        invalidateCacheForPrefix(AUDIT_API_PREFIX);
        refresh();
      }
    };
    poll();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [watch, refresh]);

  // A followed run's outcome, once its refetch lands: computed_at
  // unchanged (or still no rows) = the sweep exited without writing.
  useEffect(() => {
    if (beforeRef.current === undefined) return;
    const before = beforeRef.current;
    beforeRef.current = undefined;
    if ((data?.rows[0]?.computed_at ?? null) === before) {
      setRunError(
        "The side-balance recompute finished without new rows — check the analyzer's log (monitor.service_audit).",
      );
    }
  }, [data]);

  const onRecompute = async () => {
    if (busy) return;
    setRunError(null);
    beforeRef.current = latestComputedRef.current ?? null;
    const r = await startSignalSideBalanceRun();
    if (r.accepted || r.already_running) {
      followRef.current = true;
      setWatch((w) => w + 1);
    } else {
      beforeRef.current = undefined;
      setRunError(r.error ?? "the side-balance run failed to start");
    }
  };

  const caption = ladder != null
    ? `as of ${ladder.as_of} · computed ${ladder.computed_at}`
    : null;

  return (
    <Stack spacing={0.5}>
      <Stack
        direction="row"
        alignItems="center"
        spacing={1}
        sx={{ flexWrap: "wrap", rowGap: 0.5 }}
      >
        <SignalPopulationToggles
          count={series.length}
          countNoun="ladder"
          signalType={ladder != null ? String(ladder.key) : null}
          signalTypeOptions={series.map((s) => String(s.key))}
          signalTypeLabels={pickLabels}
          onSignalTypeChange={(t) => setPickKey(Number(t))}
        />
        <Box sx={{ flex: 1 }} />
        {caption != null && (
          <Typography variant="caption" sx={{ opacity: 0.6 }}>
            {caption}
          </Typography>
        )}
        <Tooltip
          title={
            busy
              ? "Recomputing the side-balance ladder…"
              : "Recompute the side-balance ladder (≈10 min):"
                + `${"\n"}python -m analysis.signal_rules_audit --balance`
          }
        >
          <span>
            <IconButton
              size="small"
              onClick={onRecompute}
              disabled={busy}
              aria-label="recompute the side-balance ladder"
            >
              {busy ? (
                <CircularProgress size={16} aria-label="recomputing" />
              ) : (
                <Refresh fontSize="small" />
              )}
            </IconButton>
          </span>
        </Tooltip>
      </Stack>

      {runError != null && <Alert severity="warning">{runError}</Alert>}

      <SideBalanceChart
        ladder={ladder}
        loading={loading}
        error={error != null ? `Failed to load the side-balance ladder: ${error}` : null}
        footer={
          verdict != null ? (
            <Stack spacing={0.25} sx={{ px: 1, pb: 0.5 }}>
              <Typography variant="caption" sx={{ display: "block", fontSize: "0.7rem" }}>
                {verdict.shipped}
              </Typography>
              <Typography variant="caption" sx={{ display: "block", fontSize: "0.7rem" }}>
                {verdict.even}
              </Typography>
              <Typography variant="caption" sx={{ display: "block", fontSize: "0.7rem" }}>
                {verdict.edge}
              </Typography>
              {verdict.balance != null && (
                <Typography
                  variant="caption"
                  sx={{
                    display: "block",
                    fontSize: "0.7rem",
                    fontWeight: 700,
                    color: "primary.main",
                  }}
                >
                  {verdict.balance}
                </Typography>
              )}
              {verdict.stance != null && (
                <Typography variant="caption" sx={{ display: "block", fontSize: "0.7rem" }}>
                  {verdict.stance}
                </Typography>
              )}
            </Stack>
          ) : null
        }
      />
    </Stack>
  );
}
