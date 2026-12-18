/**
 * CompoundingAuditPanel — the Signal Rules Audit page's COMPOUNDING
 * section (2026-12-16 audit widening): the co-fire twins per family
 * (analysis_signals.signal_compounding_audit) beside their plain
 * bearer cells, and the twins' PAIR RULES per ordered bearer × partner
 * family (signal_compounding_pairs_audit — the "<signal-1> +
 * <signal-2>" evidence). CURRENT-STATE: no period — as of the last
 * audit run; the page's period selector does not narrow it.
 */
import { useMemo, useState } from "react";
import { Box, Typography } from "@mui/material";
import ExpandedTable, { type ExpandedTableColumn } from "@/shared/components/ExpandedTable";
import { useChartData } from "@/shared/charts/base-chart";
import {
  fetchSignalCompoundingAudit,
  fetchSignalCompoundingPairs,
} from "@/lib/api-client";
import { familyLabel, fmtInt, fmtPct } from "./format";
import type { SignalCompoundingPairRow } from "@shared/types";

const TITLE_SX = { fontSize: "0.68rem", color: "text.secondary", mb: 0.5 } as const;

const PAIR_COLUMNS: ExpandedTableColumn<SignalCompoundingPairRow>[] = [
  {
    key: "pair",
    label: "Pair",
    width: 190,
    info: 'The pair rule "<bearer> + <partner>" — the bearer family\'s cells measured on the day-sides this partner fired the same side.',
    render: (p) =>
      `${p.signal_type_label ?? `#${p.signal_type}`} + ${p.partner_signal_type_label ?? `#${p.partner_signal_type}`}`,
  },
  {
    key: "n_pairs",
    label: "Pairs",
    align: "right",
    width: 66,
    info: "Twin cells of the bearer family carrying a pair entry for this partner (one per cell).",
    render: (p) => fmtInt(p.n_pairs),
  },
  {
    key: "valid",
    label: "Valid",
    align: "right",
    width: 84,
    info: "Pairs whose pair-grain verdict passed (the cell's bar on the pair population + the pooled tier on buys).",
    render: (p) => `${fmtInt(p.n_pairs_valid)} / ${fmtInt(p.n_pairs)}`,
  },
  {
    key: "with",
    label: "With %",
    group: "Populations",
    align: "right",
    width: 84,
    info: 'Mean forward blend of the cell\'s triggers WITH this partner (the "with" population) over the valid pairs.',
    render: (p) => fmtPct(p.mean_with_dir_ave_pct),
  },
  {
    key: "without",
    label: "Without %",
    group: "Populations",
    align: "right",
    width: 84,
    info: 'Mean forward blend of the cell\'s triggers WITHOUT this partner (the "rest") — the comparison the lift reads against.',
    render: (p) => fmtPct(p.mean_without_dir_ave_pct),
  },
  {
    key: "lift",
    label: "Lift",
    group: "Populations",
    align: "right",
    width: 76,
    info: "Mean (with − without) over the valid pairs — positive: the partner compounds the cell.",
    render: (p) => fmtPct(p.mean_lift_pct),
  },
  {
    key: "beat",
    label: "Beat",
    align: "right",
    width: 70,
    info: "Share of valid pairs where the with-population beats the without-population.",
    render: (p) => fmtPct(p.beat_share),
  },
  {
    key: "opt",
    label: "Opt w.",
    align: "right",
    width: 70,
    info: "Pairs riding the options co-fire window (the partner's same-side signal within the prior N traded rows, not the same day).",
    render: (p) => fmtInt(p.n_option_pairs),
  },
];

export default function CompoundingAuditPanel({
  refreshKey = 0,
}: {
  /** Bumped by the page's refresh click — forces a refetch. */
  refreshKey?: number;
}) {
  const [expandedKey, setExpandedKey] = useState<string | null>(null);

  const { data: compounding, loading, error } = useChartData(
    () => fetchSignalCompoundingAudit(),
    [refreshKey],
  );

  const { data: pairsResp } = useChartData(
    () => fetchSignalCompoundingPairs(),
    [refreshKey],
  );

  const pairsByFamily = useMemo(() => {
    const map = new Map<number, SignalCompoundingPairRow[]>();
    for (const p of pairsResp?.rows ?? []) {
      const list = map.get(p.signal_type) ?? [];
      list.push(p);
      map.set(p.signal_type, list);
    }
    return map;
  }, [pairsResp]);

  const rows = useMemo(
    () =>
      [...(compounding?.rows ?? [])].sort(
        (a, b) => b.n_twin_cells - a.n_twin_cells,
      ),
    [compounding],
  );

  const asOf = rows.find((r) => r.as_of != null)?.as_of ?? null;

  const columns: ExpandedTableColumn<(typeof rows)[number]>[] = [
    {
      key: "family",
      label: "Family",
      width: 110,
      render: (r) => familyLabel(r.signal_type_label, r.signal_type),
      filter: { type: "ticks", value: (r) => familyLabel(r.signal_type_label, r.signal_type) },
    },
    {
      key: "twins",
      label: "Twins",
      align: "right",
      width: 90,
      info: "Co-fire twins (signal_rules is_compounding TRUE) — the same rule measured on the day-sides ≥ 2 detection families fired the same side; valid = the twin's own verdict.",
      render: (r) =>
        `${fmtInt(r.n_twin_valid)} / ${fmtInt(r.n_twin_cells)}`,
      filter: { type: "range", value: (r) => r.n_twin_cells },
    },
    {
      key: "twin_edge",
      label: "Co-fire",
      group: "Edge",
      align: "right",
      width: 110,
      info: "Mean dir_ave / hit of the twins' latest measured snapshots — the co-fire population's edge.",
      render: (r) =>
        `${fmtPct(r.twin_dir_ave_pct)} · ${fmtPct(r.twin_hit_rate)}`,
    },
    {
      key: "plain_edge",
      label: "Plain",
      group: "Edge",
      align: "right",
      width: 110,
      info: "Mean dir_ave of the plain bearer cells' latest snapshots — what the same cells measure without the co-fire restriction.",
      render: (r) => fmtPct(r.plain_dir_ave_pct),
    },
    {
      key: "plain_cells",
      label: "Plain cells",
      align: "right",
      width: 86,
      info: "The family's plain trading cells (the twin bearers).",
      render: (r) => fmtInt(r.n_plain_cells),
    },
    {
      key: "pairs",
      label: "Pairs",
      group: "Pair rules",
      align: "right",
      width: 90,
      info: 'Pair rules "<signal-1> + <signal-2>" carried by the family\'s twins; valid = the pair-grain verdict. Click the row for every pair.',
      render: (r) => `${fmtInt(r.n_pairs_valid)} / ${fmtInt(r.n_pairs)}`,
      filter: { type: "range", value: (r) => r.n_pairs },
    },
    {
      key: "lift",
      label: "Lift",
      group: "Pair rules",
      align: "right",
      width: 76,
      info: "Mean (with − without) dir_ave over the family's VALID pairs — how much the partner families' same-side co-fire lifts the cells.",
      render: (r) => fmtPct(r.pair_lift_pct),
    },
    {
      key: "beat",
      label: "Beat",
      group: "Pair rules",
      align: "right",
      width: 70,
      info: "Share of the family's valid pairs where the with-population beats the without-population.",
      render: (r) => fmtPct(r.pair_beat_share),
    },
    {
      key: "opt",
      label: "Opt w.",
      group: "Pair rules",
      align: "right",
      width: 70,
      info: "Pairs riding the options co-fire window (an options family on either side).",
      render: (r) => fmtInt(r.n_option_pairs),
    },
  ];

  const keyOf = (r: { signal_type: number }): string => String(r.signal_type);

  return (
    <Box>
      <Box sx={{ display: "flex", alignItems: "baseline", gap: 1 }}>
        <Typography variant="subtitle2">Compounding (复合信号)</Typography>
        <Typography variant="caption" sx={{ opacity: 0.6 }}>
          {asOf != null
            ? `twins' evidence as of ${asOf}`
            : "current state"}
          {compounding?.rows[0]?.computed_at != null
            ? ` · computed ${compounding.rows[0].computed_at.slice(0, 16).replace("T", " ")}`
            : ""}
        </Typography>
        {loading && (
          <Typography variant="caption" sx={{ opacity: 0.6 }}>
            loading…
          </Typography>
        )}
      </Box>
      {error && (
        <Typography variant="caption" color="error">
          Failed to load the compounding census: {error}
        </Typography>
      )}
      <ExpandedTable<(typeof rows)[number]>
        columns={columns}
        rows={rows}
        rowKey={keyOf}
        maxHeight={420}
        onRowClick={(r) =>
          setExpandedKey((k) => (k === keyOf(r) ? null : keyOf(r)))
        }
        selectedRowKey={expandedKey}
        expandedRowKey={expandedKey}
        expandedContent={(r) => {
          const pairs = pairsByFamily.get(r.signal_type) ?? [];
          return (
            <Box sx={{ minWidth: 640, p: 1 }}>
              <Typography sx={TITLE_SX}>
                Pair rules — {familyLabel(r.signal_type_label, r.signal_type)} as the
                bearer, ranked by lift
              </Typography>
              <ExpandedTable<SignalCompoundingPairRow>
                columns={PAIR_COLUMNS}
                rows={pairs}
                rowKey={(p) => `${p.signal_type}|${p.partner_signal_type}`}
                maxHeight={300}
                zebra={false}
                emptyState={
                  <Typography variant="caption" color="text.disabled">
                    no pair rule reached the sample floor
                  </Typography>
                }
              />
            </Box>
          );
        }}
        emptyState={
          <Typography variant="caption" color="text.disabled">
            No compounding census rows — run the audit (the compounding
            pass populates the twins)
          </Typography>
        }
      />
    </Box>
  );
}
