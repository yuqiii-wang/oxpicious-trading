/**
 * TrendRegimesRulesPanel — the RULES surface of the Trends & Regimes page (above the
 * chart), the Valuation / Risks rules panels' shape on the shared
 * ExpandedTable: ONE row per RULE of the picked trend-regime type — the
 * (trend_regime_type, trend_regime_sub_type) pair. The table's columns state the
 * CONSTANT rule — the sub type, the day STATES its underlying takes (each
 * chip's tooltip is the state's meaning), the rule's UNDERLYING (the
 * existing store the page displays, imported never recomputed), its params
 * (none) and the EVIDENCE; EXPANDING a row reveals the rule's SPEC (the
 * signal-code-trend kit's `ruleDetails` grammar: token rows over the
 * study's dimensions) and the latest day's context.
 *
 * THE EVIDENCE is read off the underlying's STORED day states — nothing
 * measured: the latest day's state with the rows it has held, then each
 * state's share of the days on record, and (2026-12-16) the current
 * state's run-duration audit — its live run's length percentile off the
 * trailing-5y completed runs, flagged at the top 20%. A trend-regime rule has
 * no forecast and no performance — it describes the day, it fires nothing
 * (a STATE is a day CONTEXT, never a trigger).
 *
 * Rendered on the SHARED ExpandedTable; the type pick is the HOST panel's
 * (one pick drives rules + chart + history).
 */
import { useCallback, useMemo } from "react";
import { Box, Paper, Tooltip, Typography } from "@mui/material";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import { fmtDate } from "@/shared/datetime";
import type { TrendRegimesRule } from "@shared/types";
import TrendRegimesStateChip from "./TrendRegimesStateChip";
import { trendRegimesRuleDetails } from "./trendRegimesRuleDetails";
import {
  auditWord,
  fmtShare,
  trendRegimesRuleKey,
  trendRegimesRuleName,
  trendRegimeTypeLabel,
} from "./trendRegimesMeta";

export interface TrendRegimesRulesPanelProps {
  /** The security's rules of the PICKED trend-regime type (server-ordered:
   *  trend-regime type, sub type) — already type-filtered by the host's pick.
   *  The latest day's evidence rides each row. */
  rules: TrendRegimesRule[];
  /** The currently expanded rule key ("type|sub"), one at a time; null =
   *  none. */
  expandedKey: string | null;
  onExpandedKeyChange: (key: string | null) => void;
}

export default function TrendRegimesRulesPanel({
  rules,
  expandedKey,
  onExpandedKeyChange,
}: TrendRegimesRulesPanelProps) {
  const handleRowClick = useCallback(
    (r: TrendRegimesRule) => {
      const key = trendRegimesRuleKey(r);
      onExpandedKeyChange(expandedKey === key ? null : key);
    },
    [expandedKey, onExpandedKeyChange],
  );

  const columns = useMemo<ExpandedTableColumn<TrendRegimesRule>[]>(() => {
    const muted = { color: "text.secondary" } as const;
    const small = { ...muted, fontSize: "0.68rem" } as const;
    return [
      {
        key: "sub",
        label: "Sub type",
        render: (r) => (
          <Box component="span" sx={{ whiteSpace: "nowrap", fontWeight: 600 }}>
            {trendRegimesRuleName(r.trend_regime_type, r.trend_regime_sub_type)}
          </Box>
        ),
      },
      {
        key: "states",
        label: "States",
        render: (r) => {
          const doc = r.document;
          if (!doc) {
            return <Box component="span" sx={muted}>—</Box>;
          }
          return (
            <Box
              component="span"
              sx={{ display: "inline-flex", flexWrap: "wrap", gap: 0.5 }}
            >
              {doc.reading.states.map((s) => (
                <Tooltip key={s.label} title={s.meaning} enterDelay={300}>
                  <Box component="span" sx={{ display: "inline-flex" }}>
                    <TrendRegimesStateChip
                      labelDomain={doc.underlying.label_domain}
                      state={s.label}
                    />
                  </Box>
                </Tooltip>
              ))}
            </Box>
          );
        },
      },
      {
        key: "underlying",
        label: "Underlying",
        render: (r) => (
          <Box component="span" sx={{ whiteSpace: "nowrap" }}>
            {r.document?.underlying.label ?? "—"}
            {r.document && (
              <Box component="span" sx={{ ...muted, ml: 0.5, fontSize: "0.7rem" }}>
                · {r.document.underlying.table}.{r.document.underlying.column}
                {" "}[{r.document.underlying.label_domain}]
              </Box>
            )}
          </Box>
        ),
      },
      {
        key: "params",
        label: "Params",
        render: (r) =>
          Object.keys(r.params).length === 0 ? (
            <Box component="span" sx={muted}>none</Box>
          ) : (
            <Box component="span" sx={{ fontFamily: "monospace", fontSize: "0.7rem" }}>
              {JSON.stringify(r.params)}
            </Box>
          ),
      },
      {
        key: "evidence",
        label: "Evidence",
        render: (r) => {
          // the evidence off the underlying's stored day states — nothing
          // measured: the latest day's state + the rows it has held, its
          // length percentile off the state's trailing-5y runs, then each
          // state's share of the days
          if (r.latest == null) {
            return (
              <Box component="span" sx={muted}>
                no underlying rows on record
              </Box>
            );
          }
          const audit = r.duration_audit.find(
            (s) => s.state === r.latest?.state,
          );
          return (
            <Box
              component="span"
              sx={{ display: "inline-flex", flexDirection: "column", whiteSpace: "nowrap" }}
            >
              <Box
                component="span"
                sx={{ display: "inline-flex", alignItems: "center", gap: 0.75 }}
              >
                <TrendRegimesStateChip
                  labelDomain={r.document?.underlying.label_domain}
                  state={r.latest.state}
                />
                <Box component="span" sx={small}>
                  on {fmtDate(r.latest.date)} · held {r.latest.run_days}d
                </Box>
                {audit?.live_pct != null && (
                  <Tooltip
                    title="the current run's length percentile vs its state's completed runs over the trailing five years"
                    enterDelay={300}
                  >
                    <Box
                      component="span"
                      sx={{
                        fontWeight: 600,
                        color: audit.live_top20 ? "error.main" : "text.primary",
                      }}
                    >
                      P{Math.round(audit.live_pct * 100)}%
                      {audit.live_top20 ? " ↟top20%" : ""}
                    </Box>
                  </Tooltip>
                )}
              </Box>
              <Box
                component="span"
                sx={{ display: "inline-flex", alignItems: "baseline", gap: 0.75 }}
              >
                {r.states.map((s) => (
                  <Box
                    key={s.state}
                    component="span"
                    sx={{ display: "inline-flex", alignItems: "baseline", gap: 0.25 }}
                  >
                    <Box component="span" sx={small}>{s.state}</Box>
                    <Box component="span" sx={{ fontWeight: 600 }}>
                      {fmtShare(s.share)}
                    </Box>
                  </Box>
                ))}
                <Box component="span" sx={small}>share of days</Box>
              </Box>
              {audit != null && (
                <Box
                  component="span"
                  sx={{ display: "inline-flex", alignItems: "baseline", gap: 0.75 }}
                >
                  <Box component="span" sx={small}>{audit.state} runs</Box>
                  <Box component="span" sx={{ fontWeight: 600 }}>
                    {auditWord(audit)}
                  </Box>
                  <Box component="span" sx={small}>
                    n{audit.n_runs} · 5y audit
                  </Box>
                </Box>
              )}
            </Box>
          );
        },
      },
      {
        key: "entry",
        label: "Entry",
        render: (r) => (
          <Typography variant="caption" color="text.secondary">
            {r.rule_entry}
          </Typography>
        ),
      },
    ];
  }, []);

  const nRules = rules.length;
  const nSubs = useMemo(
    () => new Set(rules.map((r) => r.trend_regime_sub_type)).size,
    [rules],
  );
  const asOf = useMemo(
    () => rules.reduce<string | null>(
      (acc, r) =>
        acc == null || (r.latest != null && r.latest.date > acc)
          ? (r.latest?.date ?? acc)
          : acc,
      null,
    ),
    [rules],
  );
  const typeLabel = rules.length > 0 ? trendRegimeTypeLabel(rules[0].trend_regime_type) : "";

  return (
    <Paper variant="outlined" sx={{ p: 1.25 }}>
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{ display: "block", mb: 0.75, px: 0.5 }}
      >
        Trend-regime rules{typeLabel && ` · ${typeLabel}`} · {nSubs} sub type{nSubs === 1 ? "" : "s"} ·{" "}
        {nRules} rule{nRules === 1 ? "" : "s"} · latest day {asOf ?? "—"} — one per
        (type · sub); click a row for the rule&apos;s spec and its latest day
      </Typography>
      <ExpandedTable
        columns={columns}
        rows={rules}
        rowKey={trendRegimesRuleKey}
        maxHeight={260}
        onRowClick={handleRowClick}
        selectedRowKey={expandedKey}
        expandedRowKey={expandedKey}
        expandedContent={trendRegimesRuleDetails}
        emptyState={
          <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
            No rule is built for this scope yet — the
            analysis.analysis_signals.trend_regimes pipeline writes the rule rows on
            its next run.
          </Typography>
        }
      />
    </Paper>
  );
}
