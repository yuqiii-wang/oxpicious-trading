/**
 * Signal Rules Audit page (Signals) — the standalone signal history's
 * per-family census, its pairwise family overlap, and its buy/sell
 * BIAS (analysis_signals.signal_type_audit + signal_overlap_audit +
 * signal_side_balance, built by `python -m analysis.signal_rules_audit`).
 *
 * Three surfaces:
 *   1. the family OVERLAP matrix — asymmetric by design: matrix row =
 *      base family A, column = other family B, "of A's signal days, the
 *      fraction B also fired on"; the lift (overlap vs chance
 *      expectation) separates genuine co-firing (crash-day capitulation
 *      families) from base-rate noise;
 *   2. the ONE family table (it replaced the separate census and
 *      ordered-pair tables 2026-12-13) — signal days, the buy ⇄ sell
 *      fire split with its ratio and each side's confidence, the rule
 *      cells per side, the co-firing partners; a click expands the
 *      per-rule side split and the pairs;
 *   3. the SIDE-BALANCE LADDER — per signal series, how many fires each
 *      side has with its bar at every rung of the widened grid, the
 *      walk-forward edge of those rungs, the EVEN bar that would match
 *      the two sides' counts, and what evening does to the stance.
 *
 * The header toolbar: the PERIOD selector ("All history" = the API-side
 * SUM re-aggregation of the stored year rows + one toggle per year), the
 * METRIC toggle (overlap % / lift / Jaccard — what the heatmap colors),
 * and the refresh button POSTs /signals-audit/run (incremental pipeline
 * run through the WSL py-runner) and refetches on success. Each fetch
 * rides `useChartData` with the period as a dep — a spinner runs while
 * in flight and stale rows stay visible (the DbAudit page pattern).
 */
import { useMemo, useState } from "react";
import {
  Alert,
  Box,
  CircularProgress,
  IconButton,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from "@mui/material";
import { Refresh } from "@mui/icons-material";
import { useChartData } from "@/shared/charts/base-chart";
import { useDocs } from "@/shared/docs";
import {
  fetchSignalAuditMeta,
  fetchSignalOverlap,
  fetchSignalSideSplits,
  fetchSignalTypeSummary,
  invalidateCacheForPrefix,
  runSignalRulesAuditRefresh,
} from "@/lib/api-client";
import { AUDIT_API_PREFIX } from "./auditMeta";
import CompoundingAuditPanel from "./CompoundingAuditPanel";
import ContinuousAuditPanel from "./ContinuousAuditPanel";
import FamilyAuditTable from "./FamilyAuditTable";
import OverlapHeatmap from "./OverlapHeatmap";
import SideBalancePanel from "./SideBalancePanel";
import { buildFamilyRows } from "./familyRows";
import { familyLabel } from "./format";
import type { HeatmapMetric } from "./overlapHeatmapOption";
import type { SignalAuditPeriod } from "@/lib/api-client";

const METRICS: HeatmapMetric[] = ["overlap", "lift", "jaccard"];

const METRIC_LABELS: Record<HeatmapMetric, string> = {
  overlap: "Overlap %",
  lift: "Lift",
  jaccard: "Jaccard",
};

export default function SignalRulesAuditPage() {
  const docs = useDocs();
  const [period, setPeriod] = useState<SignalAuditPeriod>("all");
  const [metric, setMetric] = useState<HeatmapMetric>("overlap");
  const [runBusy, setRunBusy] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);
  /** Bumped on a refresh click — the self-fetching panels refetch. */
  const [refreshKey, setRefreshKey] = useState(0);

  // The period selector's options + the trailing (partial) year mark.
  const {
    data: meta,
    loading: metaLoading,
    refresh: refreshMeta,
  } = useChartData(() => fetchSignalAuditMeta(), []);

  const latestYear = meta?.rows[0]?.period ?? null;

  const {
    data: summary,
    loading: summaryLoading,
    error: summaryError,
    refresh: refreshSummary,
  } = useChartData(() => fetchSignalTypeSummary(period), [period]);

  const {
    data: overlap,
    loading: overlapLoading,
    error: overlapError,
    refresh: refreshOverlap,
  } = useChartData(() => fetchSignalOverlap(period), [period]);

  const {
    data: sides,
    loading: sidesLoading,
    error: sidesError,
    refresh: refreshSides,
  } = useChartData(() => fetchSignalSideSplits(period), [period]);

  const loading = metaLoading || summaryLoading || overlapLoading || sidesLoading;

  // Heatmap axes: families ordered by signal-day count desc (the census
  // order), display labels via the repo's family registry.
  const { familyCodes, familyLabels } = useMemo(() => {
    const rows = summary?.rows ?? [];
    return {
      familyCodes: rows.map((r) => r.signal_type),
      familyLabels: rows.map((r) =>
        familyLabel(r.signal_type_label, r.signal_type),
      ),
    };
  }, [summary]);

  // The ONE family table's rows — the census, the ordered pairs and the
  // per-sub-type side split composed per family.
  const familyRows = useMemo(
    () =>
      buildFamilyRows(
        summary?.rows ?? [],
        overlap?.rows ?? [],
        sides?.rows ?? [],
      ),
    [summary, overlap, sides],
  );

  const onRefreshRun = async () => {
    if (runBusy) return;
    setRunBusy(true);
    setRunError(null);
    const r = await runSignalRulesAuditRefresh();
    setRunBusy(false);
    if (r.success || r.already_running) {
      // the refetch must reach the server — drop the cached answers
      invalidateCacheForPrefix(AUDIT_API_PREFIX);
      setRefreshKey((k) => k + 1);
      refreshMeta();
      refreshSummary();
      refreshOverlap();
      refreshSides();
    } else {
      setRunError(r.stderr_tail || "signal_rules_audit run failed");
    }
  };

  const periodChoices: SignalAuditPeriod[] = [
    "all",
    ...(meta?.rows.map((r) => r.period) ?? []),
  ];

  return (
    <Box sx={{ display: "flex", flexDirection: "column", gap: 1, p: 1 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
        <Typography variant="h6">Signal Rules Audit (信号规则审计)</Typography>
        {(loading || runBusy) && (
          <CircularProgress size={16} aria-label="loading" />
        )}
        <Box sx={{ flex: 1 }} />
        <ToggleButtonGroup
          size="small"
          exclusive
          value={period}
          onChange={(_, v) => {
            if (v != null) setPeriod(v as SignalAuditPeriod);
          }}
        >
          {periodChoices.map((p) => (
            <ToggleButton key={String(p)} value={p} sx={{ px: 1.5, py: 0.2, fontSize: 12 }}>
              {p === "all"
                ? "All history"
                : `${p}${p === latestYear ? " (partial)" : ""}`}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
        <ToggleButtonGroup
          size="small"
          exclusive
          value={metric}
          onChange={(_, v) => {
            if (v != null) setMetric(v as HeatmapMetric);
          }}
        >
          {METRICS.map((m) => (
            <ToggleButton key={m} value={m} sx={{ px: 1.5, py: 0.2, fontSize: 12 }}>
              {METRIC_LABELS[m]}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
        <Tooltip title="Run python -m analysis.signal_rules_audit (incremental) and refetch">
          <span>
            <IconButton
              size="small"
              onClick={onRefreshRun}
              disabled={runBusy}
              aria-label="run signal rules audit"
            >
              <Refresh fontSize="small" />
            </IconButton>
          </span>
        </Tooltip>
      </Box>

      {docs.text("ui.signals.signal-rules-audit.page")}

      {runError && <Alert severity="error">{runError}</Alert>}

      <OverlapHeatmap
        familyCodes={familyCodes}
        familyLabels={familyLabels}
        cells={overlap?.rows ?? []}
        metric={metric}
        variant="bare"
        loading={overlapLoading}
        error={
          overlapError
            ? `Failed to load the overlap matrix: ${overlapError}`
            : null
        }
        headerAction={
          <Typography variant="caption" sx={{ opacity: 0.7 }}>
            {period === "all"
              ? "all stored years — counts summed, ratios re-derived"
              : overlap?.rows[0] != null
                ? `${overlap.rows[0].period_start} → ${overlap.rows[0].period_end}`
                : ""}
          </Typography>
        }
      />

      {(summaryError || sidesError) && (
        <Alert severity="error">
          Failed to load the family census: {summaryError ?? sidesError}
        </Alert>
      )}
      <FamilyAuditTable
        rows={familyRows}
        enableFilters={summary?.enable_filters === true}
        filterScopeDeps={[period]}
      />

      <ContinuousAuditPanel period={period} refreshKey={refreshKey} />

      <CompoundingAuditPanel refreshKey={refreshKey} />

      <SideBalancePanel />

      <Typography variant="caption" sx={{ opacity: 0.6 }}>
        Population: history_signals standalone trading tier UNION the
        custom tier's positive fires (buy/sell, confidence ≥ 0, no
        portfolio-sourced rows), events collapsed to distinct (code,
        date) per family. Overlap asymmetry: row = base family, column =
        observed-in family. The rule-cell columns and the side-balance
        ladder read the current rule state (whole history); the
        side-balance run is whole-universe, so it is not narrowed by the
        period. Compounding census: current state (twins + pair rules).
        Continuous rules: period-scoped — "all" resolves to the newest
        run-date year.
      </Typography>
    </Box>
  );
}
