/**
 * RisksRulesPanel — the RULES surface of the Risks page (above the
 * chart), mirroring Signals/Valuation/ValuationRulesPanel.tsx on the
 * shared ExpandedTable. The expansion is the SHORT-TERM MOVS token
 * grammar (2026-12-13 text diet): params-centric rows over the study's
 * dimensions, lengthy prose removed (risksRuleDetails).
 */
import { useCallback, useMemo } from "react";
import { Box, Paper, Typography } from "@mui/material";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import { fmtDate } from "@/shared/datetime";
import type { RiskRule } from "@shared/types";
import RiskSideChip from "./RiskSideChip";
import { risksRuleDetails } from "./risksRuleDetails";
import {
  fmtMeasurePlain,
  measureUnitWord,
  RISK_SIDES,
  riskRuleKey,
  riskRuleName,
  riskSideWord,
  riskTypeLabel,
  snapshotAsOf,
  snapshotHorizons,
} from "./risksMeta";

export interface RisksRulesPanelProps {
  rules: RiskRule[];
  expandedKey: string | null;
  onExpandedKeyChange: (key: string | null) => void;
}

export default function RisksRulesPanel({
  rules,
  expandedKey,
  onExpandedKeyChange,
}: RisksRulesPanelProps) {
  const handleRowClick = useCallback(
    (r: RiskRule) => {
      const key = riskRuleKey(r);
      onExpandedKeyChange(expandedKey === key ? null : key);
    },
    [expandedKey, onExpandedKeyChange],
  );

  const columns = useMemo<ExpandedTableColumn<RiskRule>[]>(() => {
    const muted = { color: "text.secondary" } as const;
    const small = { ...muted, fontSize: "0.68rem" } as const;
    return [
      {
        key: "sub",
        label: "Sub type",
        render: (r) => (
          <Box component="span" sx={{ whiteSpace: "nowrap", fontWeight: 600 }}>
            {riskRuleName(r.risk_type, r.risk_sub_type)}
          </Box>
        ),
      },
      {
        key: "side",
        label: "Side",
        render: (r) => {
          // the sides are the generic positional pair high / low
          // (user-directed 2026-12-11 "the side is only named high/low");
          // the word beside each chip is the rule's READING — which end
          // of the rank the document anchors (the margin balance: the
          // HIGH end is the leveraged side; the roof/floor gap rule:
          // roof-pressed / floor-tested via its own side_words)
          return (
            <Box
              component="span"
              sx={{ display: "inline-flex", flexDirection: "column", gap: 0.25 }}
            >
              {RISK_SIDES.map((side) => (
                <Box
                  key={side}
                  component="span"
                  sx={{ display: "inline-flex", alignItems: "center", gap: 0.5 }}
                >
                  <RiskSideChip side={side} />
                  <Box component="span" sx={small}>
                    {riskSideWord(side, r.document?.reading)}
                  </Box>
                </Box>
              ))}
            </Box>
          );
        },
      },
      {
        key: "curve",
        label: "Curve",
        render: (r) => (
          <Box component="span" sx={{ whiteSpace: "nowrap" }}>
            {r.document?.curve.label ?? "—"}
            {r.document && (
              <Box component="span" sx={{ ...muted, ml: 0.5, fontSize: "0.7rem" }}>
                · {r.document.curve.source} ({r.document.curve.unit})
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
          const m = r.performance.filter((p) => p.target === "curve");
          if (m.length === 0) {
            return (
              <Box component="span" sx={muted}>
                not evaluated
              </Box>
            );
          }
          const asOf = snapshotAsOf(m);
          const day = m.filter((p) => p.date === asOf);
          const horizons = snapshotHorizons(day);
          const unitWord = measureUnitWord(day[0].unit);
          const side = day[0].side;
          const empty = day.every((p) => p.fwd_high == null);
          const live = day.some(
            (p) => p.fwd_high != null && p.fwd_rows < p.horizon_rows,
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
                {side
                  ? <RiskSideChip side={side} />
                  : <Box component="span" sx={small}>neither side in force</Box>}
                {asOf && (
                  <Box component="span" sx={small}>on {fmtDate(asOf)}</Box>
                )}
              </Box>
              <Box
                component="span"
                sx={{ display: "inline-flex", alignItems: "baseline", gap: 0.75 }}
              >
                {horizons.map((h) => {
                  const s = day.find((x) => x.horizon === h);
                  return (
                    <Box
                      key={h}
                      component="span"
                      sx={{ display: "inline-flex", alignItems: "baseline", gap: 0.25 }}
                    >
                      <Box component="span" sx={small}>{h}</Box>
                      <Box component="span" sx={{ fontWeight: 600 }}>
                        {s && s.fwd_high != null && s.fwd_low != null
                          ? `${fmtMeasurePlain(s.fwd_high)}/${fmtMeasurePlain(s.fwd_low)}`
                          : "—"}
                      </Box>
                    </Box>
                  );
                })}
                <Box component="span" sx={small}>
                  {empty
                    ? "empty · under 1 month of rows"
                    : `${unitWord} · hi/lo from date${live ? " · live" : ""}`}
                </Box>
              </Box>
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
    () => new Set(rules.map((r) => r.risk_sub_type)).size,
    [rules],
  );
  const asOf = useMemo(
    () => rules.reduce<string | null>(
      (acc, r) => {
        const d = snapshotAsOf(r.performance);
        return acc == null || (d != null && d > acc) ? (d ?? acc) : acc;
      },
      null,
    ),
    [rules],
  );
  const typeLabel = rules.length > 0 ? riskTypeLabel(rules[0].risk_type) : "";

  return (
    <Paper variant="outlined" sx={{ p: 1.25 }}>
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{ display: "block", mb: 0.75, px: 0.5 }}
      >
        Risk rules{typeLabel && ` · ${typeLabel}`} · {nSubs} sub type{nSubs === 1 ? "" : "s"} ·{" "}
        {nRules} rule{nRules === 1 ? "" : "s"} · latest run {asOf ?? "—"} — one per
        (type · sub); click a row for the rule&apos;s spec and its latest run
      </Typography>
      <ExpandedTable
        columns={columns}
        rows={rules}
        rowKey={riskRuleKey}
        maxHeight={260}
        onRowClick={handleRowClick}
        selectedRowKey={expandedKey}
        expandedRowKey={expandedKey}
        expandedContent={risksRuleDetails}
        emptyState={
          <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
            No rule is built for this security yet — the
            analysis.analysis_signals.risks pipeline writes the rule rows on its
            next run.
          </Typography>
        }
      />
    </Paper>
  );
}
