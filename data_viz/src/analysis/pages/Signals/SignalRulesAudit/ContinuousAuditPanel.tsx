/**
 * ContinuousAuditPanel — the Signal Rules Audit page's CONTINUOUS
 * section (2026-12-16 audit widening): the continuous VALUATION and
 * RISK rules' per-year audit (analysis_signals.valuation_audit /
 * risk_audit) — each rule's month-end forecast runs split by the side
 * in force (cheap/expensive · high/low) and re-measured for side
 * separation: over the codes with complete windows on BOTH sides, the
 * share where the primary side's forward high beats the opposite
 * side's (and the forward-low mirror), per target and horizon.
 *
 * Period-scoped: the separation shares cannot re-aggregate across
 * years — a period of "all" resolves to the newest run-date year of
 * the picked kind (the response's period).
 */
import { useMemo, useState } from "react";
import { Box, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import ExpandedTable, { type ExpandedTableColumn } from "@/shared/components/ExpandedTable";
import { useChartData } from "@/shared/charts/base-chart";
import { fetchSignalContinuousAudit } from "@/lib/api-client";
import { fmtInt, fmtPct } from "./format";
import { SideSplitBar } from "./FamilyAuditTable";
import type { SignalAuditPeriod } from "@/lib/api-client";
import type { SignalContinuousAuditRow } from "@shared/types";

type Kind = "valuation" | "risks";

const KIND_LABELS: Record<Kind, string> = {
  valuation: "Valuation",
  risks: "Risks",
};

const HORIZONS = [0, 1, 2, 3] as const;
const HORIZON_WORDS: Record<number, string> = { 0: "1y", 1: "2y", 2: "3y", 3: "5y" };

/** One rule (type · sub) grouped over its (target × horizon) legs. */
interface RuleRow {
  key: string;
  ruleType: number;
  ruleTypeLabel: string | null;
  ruleSubType: number;
  ruleSubTypeLabel: string | null;
  /** The legs keyed target × horizon. */
  legs: SignalContinuousAuditRow[];
  nCurves: number;
  nRuns: number;
  nPos: number;
  nNeg: number;
}

const SIDE_WORDS: Record<Kind, { pos: string; neg: string }> = {
  valuation: { pos: "cheap", neg: "expensive" },
  risks: { pos: "high", neg: "low" },
};

const TITLE_SX = { fontSize: "0.68rem", color: "text.secondary", mb: 0.5 } as const;

const LEG_COLUMNS: ExpandedTableColumn<SignalContinuousAuditRow>[] = [
  {
    key: "target",
    label: "Target",
    width: 90,
    render: (r) => r.target_label ?? `#${r.target}`,
  },
  {
    key: "horizon",
    label: "Horizon",
    width: 70,
    render: (r) => r.horizon_label ?? `#${r.horizon}`,
  },
  {
    key: "runs",
    label: "Runs",
    align: "right",
    width: 66,
    info: "Month-end forecast runs of the rule in the period.",
    render: (r) => fmtInt(r.n_runs),
  },
  {
    key: "sep_codes",
    label: "Sep codes",
    align: "right",
    width: 84,
    info: "Codes with COMPLETE windows on both sides at this leg — the separation's population (the newest year reads 0: the windows are live).",
    render: (r) => fmtInt(r.n_sep_codes),
  },
  {
    key: "sep_pos",
    label: "Sep ↑",
    align: "right",
    width: 76,
    info: "Share of separable codes where the primary side's mean forward high beats the opposite side's (cheap wins the high / the high end ran further up).",
    render: (r) => fmtPct(r.sep_pos_share),
  },
  {
    key: "sep_neg",
    label: "Sep ↓",
    align: "right",
    width: 76,
    info: "Share of separable codes where the opposite side's mean forward low sits below the primary side's (expensive wins the low / the low end ran further down).",
    render: (r) => fmtPct(r.sep_neg_share),
  },
  {
    key: "mean_high",
    label: "Fwd high P/N",
    align: "right",
    width: 110,
    info: "Pooled mean forward high of the primary / opposite side's complete windows (the curve's change unit).",
    render: (r) => `${fmtPct(r.mean_high_pos)} / ${fmtPct(r.mean_high_neg)}`,
  },
  {
    key: "mean_low",
    label: "Fwd low P/N",
    align: "right",
    width: 110,
    info: "Pooled mean forward low of the primary / opposite side's complete windows.",
    render: (r) => `${fmtPct(r.mean_low_pos)} / ${fmtPct(r.mean_low_neg)}`,
  },
];

export default function ContinuousAuditPanel({
  period,
  refreshKey = 0,
}: {
  /** The page's period pick ("all" resolves to the newest run-date year). */
  period: SignalAuditPeriod;
  /** Bumped by the page's refresh click — forces a refetch. */
  refreshKey?: number;
}) {
  const [kind, setKind] = useState<Kind>("valuation");
  const [expandedKey, setExpandedKey] = useState<string | null>(null);

  const { data, loading, error } = useChartData(
    () => fetchSignalContinuousAudit(kind, period),
    [kind, period, refreshKey],
  );

  const ruleRows = useMemo<RuleRow[]>(() => {
    const map = new Map<string, RuleRow>();
    for (const leg of data?.rows ?? []) {
      const key = `${leg.rule_type}|${leg.rule_sub_type}`;
      const row = map.get(key) ?? {
        key,
        ruleType: leg.rule_type,
        ruleTypeLabel: leg.rule_type_label,
        ruleSubType: leg.rule_sub_type,
        ruleSubTypeLabel: leg.rule_sub_type_label,
        legs: [],
        nCurves: 0,
        nRuns: 0,
        nPos: 0,
        nNeg: 0,
      };
      row.legs.push(leg);
      row.nCurves = Math.max(row.nCurves, leg.n_curves);
      row.nRuns = Math.max(row.nRuns, leg.n_runs);
      row.nPos = Math.max(row.nPos, leg.n_pos);
      row.nNeg = Math.max(row.nNeg, leg.n_neg);
      map.set(key, row);
    }
    return [...map.values()].sort(
      (a, b) => a.ruleType - b.ruleType || a.ruleSubType - b.ruleSubType,
    );
  }, [data]);

  const words = SIDE_WORDS[kind];

  /** The curve-target leg's separation share per horizon. */
  const curveShare = (r: RuleRow, horizon: number): number | null =>
    r.legs.find((l) => l.target === 0 && l.horizon === horizon)
      ?.sep_pos_share ?? null;

  const columns: ExpandedTableColumn<RuleRow>[] = [
    {
      key: "rule",
      label: "Rule",
      width: 210,
      render: (r) =>
        `${r.ruleTypeLabel ?? `#${r.ruleType}`}${
          r.ruleSubTypeLabel != null ? ` · ${r.ruleSubTypeLabel}` : ""
        }`,
      filter: {
        type: "ticks",
        value: (r) => r.ruleTypeLabel ?? `#${r.ruleType}`,
      },
    },
    {
      key: "curves",
      label: "Curves",
      align: "right",
      width: 70,
      info: "Codes with any month-end run of the rule in the period.",
      render: (r) => fmtInt(r.nCurves),
      filter: { type: "range", value: (r) => r.nCurves },
    },
    {
      key: "split",
      label: `${words.pos} ⇄ ${words.neg}`,
      align: "right",
      width: 190,
      info: "The rule's month-end runs by the side in force (the census block — the outer 10% of the own-history rank / the positional extreme). Click the row for every target × horizon leg.",
      render: (r) => <SideSplitBar buy={r.nPos} sell={r.nNeg} />,
    },
    ...HORIZONS.map((h) => ({
      key: `h${h}`,
      label: HORIZON_WORDS[h],
      group: "Curve target · cheap/high wins the high",
      align: "right" as const,
      width: 64,
      info: `Share of separable codes where the primary side's mean forward high beats the opposite side's over the next ${HORIZON_WORDS[h]} (curve target).`,
      render: (r: RuleRow) => fmtPct(curveShare(r, h)),
    })),
  ];

  return (
    <Box>
      <Box sx={{ display: "flex", alignItems: "baseline", gap: 1, flexWrap: "wrap" }}>
        <ToggleButtonGroup
          size="small"
          exclusive
          value={kind}
          onChange={(_, v) => {
            if (v != null) setKind(v as Kind);
          }}
        >
          {(Object.keys(KIND_LABELS) as Kind[]).map((k) => (
            <ToggleButton key={k} value={k} sx={{ px: 1.5, py: 0.2, fontSize: 12 }}>
              {KIND_LABELS[k]}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>
        <Typography variant="subtitle2">Continuous rules (连续规则审计)</Typography>
        <Typography variant="caption" sx={{ opacity: 0.6 }}>
          {data?.period != null && data.period > 0
            ? `runs made in ${data.period} (month-end forecasts; ${words.pos} ⇄ ${words.neg})`
            : "no continuous audit rows yet"}
          {loading ? " · loading…" : ""}
        </Typography>
      </Box>
      {error && (
        <Typography variant="caption" color="error">
          Failed to load the continuous audit: {error}
        </Typography>
      )}
      <ExpandedTable<RuleRow>
        columns={columns}
        rows={ruleRows}
        rowKey={(r) => r.key}
        maxHeight={360}
        onRowClick={(r) =>
          setExpandedKey((k) => (k === r.key ? null : r.key))
        }
        selectedRowKey={expandedKey}
        expandedRowKey={expandedKey}
        expandedContent={(r) => (
          <Box sx={{ minWidth: 720, p: 1 }}>
            <Typography sx={TITLE_SX}>
              Every target × horizon leg —{" "}
              {r.ruleTypeLabel ?? `#${r.ruleType}`} ·{" "}
              {r.ruleSubTypeLabel ?? `#${r.ruleSubType}`}
            </Typography>
            <ExpandedTable<SignalContinuousAuditRow>
              columns={LEG_COLUMNS}
              rows={[...r.legs].sort(
                (a, b) => a.target - b.target || a.horizon - b.horizon,
              )}
              rowKey={(l) => `${l.target}|${l.horizon}`}
              maxHeight={300}
              zebra={false}
            />
          </Box>
        )}
        emptyState={
          <Typography variant="caption" color="text.disabled">
            No continuous audit rows — run the audit
          </Typography>
        }
      />
    </Box>
  );
}
