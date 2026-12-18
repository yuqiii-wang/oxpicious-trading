/**
 * TrendRegimesHistoryPanel — the HISTORY surface of the Trends & Regimes page (BELOW
 * the chart): what the rules read over history — the STATE RUNS of the
 * picked type's rules, every contiguous same-state stretch of each rule's
 * underlying rows (newest first), on the shared ExpandedTable with the
 * per-column header filters. The trend-regimes tier has no forecast and no
 * performance: the stored day states ARE its history. Each run carries
 * its DURATION-AUDIT reading (2026-12-16) — its length percentile / z
 * vs its state's trailing-5y completed runs and the top-20% flag. Fed by
 * the PARENT panel's series response (the same rows the chart lanes
 * draw).
 */
import { useMemo } from "react";
import { Box, Paper, Tooltip, Typography } from "@mui/material";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import { tickDotItem } from "@/shared/components/signal-code-trend/tickDotItem";
import { fmtDate } from "@/shared/datetime";
import type { TrendRegimesSeries } from "@shared/types";
import TrendRegimesStateChip from "./TrendRegimesStateChip";
import { fmtPctile, stateDotColor } from "./trendRegimesMeta";

interface RunRow {
  key: string;
  /** The rule the run belongs to (the lane / series title). */
  rule: string;
  labelDomain: string;
  state: string | null;
  start_date: string;
  end_date: string;
  days: number;
  /** The duration-audit reading (null off the audit window). */
  pct: number | null;
  z: number | null;
  top20: boolean;
}

const NO_SERIES: TrendRegimesSeries[] = [];
/** The State filter's word for a run of the underlying's NULL state. */
const NO_VERDICT = "no verdict";

interface Props {
  /** The picked type's series (one per rule) — each carries its runs,
   *  newest first. */
  series?: TrendRegimesSeries[];
  loading?: boolean;
  error?: string | null;
}

export default function TrendRegimesHistoryPanel({
  series = NO_SERIES,
  loading,
  error,
}: Props) {
  const rows = useMemo<RunRow[]>(
    () =>
      series.flatMap((s) =>
        s.runs.map((run) => ({
          key: `${s.trend_regime_sub_type}|${run.start_date}`,
          rule: s.label,
          labelDomain: s.label_domain,
          state: run.state,
          start_date: run.start_date,
          end_date: run.end_date,
          days: run.days,
          pct: run.pct,
          z: run.z,
          top20: run.top20,
        })),
      ),
    [series],
  );

  // each state word's dot color for the State column's ticks menu — a
  // word belongs to one vocabulary (the rules' state sets are disjoint)
  const dotByState = useMemo(() => {
    const out = new Map<string, string | undefined>();
    for (const s of series) {
      for (const run of s.runs) {
        if (run.state !== null && !out.has(run.state)) {
          out.set(run.state, stateDotColor(s.label_domain, run.state));
        }
      }
    }
    return out;
  }, [series]);

  const columns = useMemo<ExpandedTableColumn<RunRow>[]>(() => {
    return [
      {
        key: "rule",
        label: "Rule",
        render: (r) => (
          <Box component="span" sx={{ whiteSpace: "nowrap", fontWeight: 600 }}>
            {r.rule}
          </Box>
        ),
        filter: { type: "ticks", value: (r) => r.rule },
      },
      {
        key: "state",
        label: "State",
        render: (r) => (
          <TrendRegimesStateChip
            labelDomain={r.labelDomain}
            state={r.state}
            nullWord="no verdict"
          />
        ),
        filter: {
          type: "ticks",
          value: (r) => r.state ?? NO_VERDICT,
          renderItem: tickDotItem((v) => dotByState.get(v)),
        },
      },
      {
        key: "start",
        label: "Start",
        render: (r) => fmtDate(r.start_date),
        filter: { type: "date", value: (r) => r.start_date },
      },
      {
        key: "end",
        label: "End",
        render: (r) => fmtDate(r.end_date),
        filter: { type: "date", value: (r) => r.end_date },
      },
      {
        key: "days",
        label: "Days",
        align: "right",
        render: (r) => (
          <Tooltip
            title={
              r.top20
                ? "top 20% of its state's runs (trailing-5y audit) — past the typical end"
                : undefined
            }
            enterDelay={300}
          >
            <Box
              component="span"
              sx={{
                fontVariantNumeric: "tabular-nums",
                fontWeight: r.top20 ? 700 : 400,
                color: r.top20 ? "error.main" : "text.primary",
              }}
            >
              {r.days}
              {r.top20 ? " ↟" : ""}
            </Box>
          </Tooltip>
        ),
        filter: { type: "range", value: (r) => r.days },
      },
      {
        key: "pct",
        label: "Pct",
        align: "right",
        render: (r) => (
          <Box
            component="span"
            sx={{
              fontVariantNumeric: "tabular-nums",
              color: r.pct == null ? "text.disabled" : "text.primary",
            }}
          >
            {fmtPctile(r.pct)}
          </Box>
        ),
        filter: { type: "range", value: (r) => (r.pct == null ? -1 : r.pct) },
      },
      {
        key: "z",
        label: "σ",
        align: "right",
        render: (r) => (
          <Box
            component="span"
            sx={{
              fontVariantNumeric: "tabular-nums",
              color: r.z == null ? "text.disabled" : "text.primary",
            }}
          >
            {r.z == null ? "—" : r.z.toFixed(1)}
          </Box>
        ),
        filter: { type: "range", value: (r) => (r.z == null ? 0 : r.z) },
      },
    ];
  }, [dotByState]);

  const nRuns = rows.length;
  return (
    <Paper variant="outlined" sx={{ p: 1.25 }}>
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{ display: "block", mb: 0.75, px: 0.5 }}
      >
        State runs{loading ? " — loading…" : ""} · {nRuns} run{nRuns === 1 ? "" : "s"} —
        every contiguous same-state stretch of the picked rules&apos; underlying
        rows, newest first, each with its length percentile off the
        trailing-5y audit (↟ = top 20% of its state&apos;s runs)
      </Typography>
      {error ? (
        <Typography variant="body2" color="error" sx={{ px: 0.5, pb: 1 }}>
          {error}
        </Typography>
      ) : (
        <ExpandedTable
          columns={columns}
          rows={rows}
          rowKey={(r) => r.key}
          maxHeight={360}
          enableFilters
          filterScopeDeps={[series]}
          emptyState={
            <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
              No state runs on record for this security.
            </Typography>
          }
        />
      )}
    </Paper>
  );
}
