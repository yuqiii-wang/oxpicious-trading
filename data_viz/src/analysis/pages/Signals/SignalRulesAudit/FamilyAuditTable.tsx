/**
 * FamilyAuditTable — the Signal Rules Audit page's ONE table (it
 * replaced the separate family census and ordered-pair tables,
 * 2026-12-13): one row per signal family, carrying what the two tables
 * carried that is not derivable —
 *
 *   • the family's signal days, and its buy ⇄ sell FIRE split with the
 *     ratio and each side's mean confidence (the bias read);
 *   • the family's current rule cells per side — the gate-passing
 *     (trading) cells and the REJECT-tier verdicts;
 *   • the veto cells per side — the REJECT-tier verdicts and the
 *     no-action invalidation rules;
 *   • its structural CO-FIRING partners (the ordered pairs where it is
 *     the base family, ranked by lift) and its conflict share.
 *
 * Clicking a row expands the detail the old pair table and the per-sub-
 * type side split carried: the buy ⇄ sell by rule and the co-firing
 * pairs (A→B / B→A / lift / same / opposite).
 */
import { useMemo, useState } from "react";
import { Box, Stack, Tooltip, Typography } from "@mui/material";
import ExpandedTable, { type ExpandedTableColumn } from "@/shared/components/ExpandedTable";
import { DOWN_COLOR, UP_COLOR } from "@/theme/chart-palette";
import { fmtInt, fmtPct, sideRatioWord } from "./format";
import type { CoFire, FamilyAuditRow, SubSplit } from "./familyRows";

/** The buy ⇄ sell fire split as a proportional bar with both counts.
 *  (Shared with the page's compounding + continuous panels.) */
export function SideSplitBar({ buy, sell }: { buy: number; sell: number }) {
  const total = buy + sell;
  const buyPct = total > 0 ? (100 * buy) / total : 50;
  return (
    <Stack direction="row" spacing={0.6} alignItems="center" sx={{ whiteSpace: "nowrap" }}>
      <Box
        sx={{
          width: 60,
          height: 8,
          borderRadius: 1,
          overflow: "hidden",
          display: "flex",
          bgcolor: "action.hover",
        }}
      >
        <Box sx={{ width: `${buyPct}%`, bgcolor: UP_COLOR }} />
        <Box sx={{ flex: 1, bgcolor: DOWN_COLOR }} />
      </Box>
      <Typography component="span" sx={{ fontSize: "0.72rem", color: UP_COLOR }}>
        {fmtInt(buy)}
      </Typography>
      <Typography component="span" sx={{ fontSize: "0.72rem", opacity: 0.55 }}>
        ⇄
      </Typography>
      <Typography component="span" sx={{ fontSize: "0.72rem", color: DOWN_COLOR }}>
        {fmtInt(sell)}
      </Typography>
    </Stack>
  );
}

/** The buy/sell ratio word as a tinted tag (buy-tilted / sell-tilted / even).
 *  (Shared with the page's continuous panel.) */
export function RatioTag({ buy, sell }: { buy: number; sell: number }) {
  const word = sideRatioWord(buy, sell);
  const ratio = sell > 0 ? buy / sell : null;
  const tint =
    ratio == null
      ? "text.secondary"
      : ratio > 1.05
        ? UP_COLOR
        : ratio < 0.95
          ? DOWN_COLOR
          : "text.secondary";
  return (
    <Tooltip title={ratio == null ? "one side never fires" : `buy / sell = ${ratio.toFixed(2)}`}>
      <Box
        component="span"
        sx={{
          px: 0.6,
          py: 0.1,
          borderRadius: 0.75,
          bgcolor: "action.hover",
          fontSize: "0.7rem",
          fontWeight: 700,
          color: tint,
        }}
      >
        {word}
      </Box>
    </Tooltip>
  );
}

/** The top co-firing partners as small tags ("Volatility 3.2×"). */
function PartnerTags({ coFires }: { coFires: CoFire[] }) {
  if (coFires.length === 0) {
    return (
      <Typography component="span" color="text.disabled">
        —
      </Typography>
    );
  }
  return (
    <Stack direction="row" spacing={0.5} sx={{ flexWrap: "wrap", rowGap: 0.25 }}>
      {coFires.slice(0, 3).map((p) => (
        <Tooltip
          key={p.code}
          title={
            `Of this family's signal days, ${fmtPct(p.overlap)} also fired ${p.family}`
            + ` · lift ${p.lift.toFixed(2)}× (overlap ÷ chance)`
            + ` · reverse: of ${p.family}'s days, ${fmtPct(p.reverse)} fired this family`
          }
        >
          <Box
            component="span"
            sx={{
              px: 0.6,
              py: 0.1,
              borderRadius: 0.75,
              bgcolor: "action.hover",
              fontSize: "0.7rem",
              whiteSpace: "nowrap",
            }}
          >
            {p.family}{" "}
            <Box component="span" sx={{ fontWeight: 700 }}>
              {p.lift.toFixed(1)}×
            </Box>
          </Box>
        </Tooltip>
      ))}
      {coFires.length > 3 && (
        <Typography component="span" sx={{ fontSize: "0.7rem", opacity: 0.6 }}>
          +{coFires.length - 3}
        </Typography>
      )}
    </Stack>
  );
}

const sumSub = (r: FamilyAuditRow, pick: (s: SubSplit) => number): number =>
  r.subSplits.reduce((acc, s) => acc + pick(s), 0);

const COLUMNS: ExpandedTableColumn<FamilyAuditRow>[] = [
  {
    key: "family",
    label: "Family",
    width: 120,
    render: (r) => r.family,
    filter: { type: "ticks", value: (r) => r.family },
  },
  {
    key: "n_events",
    label: "Signal days",
    align: "right",
    width: 96,
    info: "DISTINCT (code, date) days the family fired in the period.",
    render: (r) => fmtInt(r.n_events),
    filter: { type: "range", value: (r) => r.n_events },
  },
  {
    key: "split",
    label: "Buy ⇄ Sell",
    group: "Fires",
    width: 210,
    info: "The family's signal days by action — buy days against sell days (the standalone trading tier: confidence ≥ 0, no portfolio-sourced rows). Click the row for the split by rule.",
    render: (r) => <SideSplitBar buy={r.n_buy} sell={r.n_sell} />,
  },
  {
    key: "ratio",
    label: "Ratio",
    group: "Fires",
    align: "right",
    width: 84,
    info: "Buy days ÷ sell days. A buy-only family has no sell side by design; the ladder below shows which bar would even the two sides.",
    render: (r) => <RatioTag buy={r.n_buy} sell={r.n_sell} />,
    filter: {
      type: "range",
      value: (r) => (r.n_sell > 0 ? r.n_buy / r.n_sell : null),
    },
  },
  {
    key: "conf",
    label: "Conf. B/S",
    group: "Fires",
    align: "right",
    width: 96,
    info: "Mean confidence (bp) the tier put on each side's events — the price it expected each side to move.",
    render: (r) => `${fmtInt(r.conf_buy_bp)} / ${fmtInt(r.conf_sell_bp)}`,
  },
  {
    key: "cells",
    label: "Pass B/S",
    group: "Rule cells",
    align: "right",
    width: 84,
    info: "Current gate-passing (trading) rule cells per side — the cells whose evidence cleared the gate (buy ≥ 0.25%, sell ≥ 0%).",
    render: (r) =>
      `${fmtInt(sumSub(r, (s) => s.cells_buy))} / ${fmtInt(sumSub(r, (s) => s.cells_sell))}`,
  },
  {
    key: "reject",
    label: "Veto B/S",
    group: "Rule cells",
    align: "right",
    width: 84,
    info: "Current cells advising AGAINST an action, per side — the REJECT-tier verdicts and the no-action invalidation rules (is_valid FALSE with a real action: 'do NOT take this action here').",
    render: (r) =>
      `${fmtInt(sumSub(r, (s) => s.reject_buy))} / ${fmtInt(sumSub(r, (s) => s.reject_sell))}`,
  },
  {
    key: "cofires",
    label: "Partners",
    group: "Co-firing",
    width: 250,
    info: "The families that structurally co-fire with this one (this family = base A), ranked by lift — overlap ÷ chance. Click the row for every pair.",
    render: (r) => <PartnerTags coFires={r.coFires} />,
  },
  {
    key: "conflict",
    label: "Conflict",
    group: "Co-firing",
    align: "right",
    width: 84,
    info: "Of the days this family shared with any other family, the share where the two fired opposite sides (buy ↔ sell).",
    render: (r) => {
      const total = r.n_same + r.n_opposite;
      return total > 0 ? fmtPct(r.n_opposite / total) : "—";
    },
  },
];

const SUB_COLUMNS: ExpandedTableColumn<SubSplit>[] = [
  { key: "sub", label: "Sub type", width: 110, render: (s) => s.label },
  { key: "n_buy", label: "Buy days", align: "right", width: 80, render: (s) => fmtInt(s.n_buy) },
  { key: "n_sell", label: "Sell days", align: "right", width: 80, render: (s) => fmtInt(s.n_sell) },
  {
    key: "ratio",
    label: "Ratio",
    align: "right",
    width: 76,
    render: (s) => sideRatioWord(s.n_buy, s.n_sell),
  },
  {
    key: "cells",
    label: "Pass B/S",
    align: "right",
    width: 80,
    render: (s) => `${fmtInt(s.cells_buy)} / ${fmtInt(s.cells_sell)}`,
  },
  {
    key: "reject",
    label: "Veto B/S",
    align: "right",
    width: 80,
    render: (s) => `${fmtInt(s.reject_buy)} / ${fmtInt(s.reject_sell)}`,
  },
];

const PAIR_COLUMNS: ExpandedTableColumn<CoFire>[] = [
  { key: "family", label: "Partner", width: 110, render: (p) => p.family },
  {
    key: "ab",
    label: "A→B",
    align: "right",
    width: 70,
    info: "Of this family's signal days, the share the partner also fired on.",
    render: (p) => fmtPct(p.overlap),
  },
  {
    key: "ba",
    label: "B→A",
    align: "right",
    width: 70,
    info: "Of the partner's signal days, the share this family also fired on.",
    render: (p) => fmtPct(p.reverse),
  },
  {
    key: "lift",
    label: "Lift",
    align: "right",
    width: 64,
    info: "Overlap ÷ chance co-occurrence — above 1: the two genuinely co-fire.",
    render: (p) => `${p.lift.toFixed(1)}×`,
  },
  {
    key: "same",
    label: "Same",
    align: "right",
    width: 70,
    render: (p) => fmtInt(p.same),
  },
  {
    key: "opposite",
    label: "Opposite",
    align: "right",
    width: 70,
    render: (p) => fmtInt(p.opposite),
  },
];

const BLOCK_TITLE_SX = {
  fontSize: "0.68rem",
  color: "text.secondary",
  mb: 0.5,
} as const;

function Expansion({ row }: { row: FamilyAuditRow }) {
  return (
    <Box
      sx={{
        display: "flex",
        gap: 2,
        flexWrap: "wrap",
        alignItems: "flex-start",
        p: 1,
      }}
    >
      <Box sx={{ minWidth: 520, flex: "1 1 520px" }}>
        <Typography sx={BLOCK_TITLE_SX}>Buy ⇄ Sell by rule — signal days and current rule cells</Typography>
        <ExpandedTable<SubSplit>
          columns={SUB_COLUMNS}
          rows={row.subSplits}
          rowKey={(s) => `${s.code}`}
          maxHeight={260}
          zebra={false}
        />
      </Box>
      <Box sx={{ minWidth: 480, flex: "1 1 480px" }}>
        <Typography sx={BLOCK_TITLE_SX}>Co-firing pairs — this family = A, ranked by lift</Typography>
        <ExpandedTable<CoFire>
          columns={PAIR_COLUMNS}
          rows={row.coFires}
          rowKey={(p) => `${p.code}`}
          maxHeight={260}
          zebra={false}
          emptyState={
            <Typography variant="caption" color="text.disabled">
              no co-firing pair recorded
            </Typography>
          }
        />
      </Box>
    </Box>
  );
}

const keyOf = (r: FamilyAuditRow): string => String(r.signal_type);

export default function FamilyAuditTable({
  rows,
  enableFilters,
  filterScopeDeps = [],
}: {
  rows: FamilyAuditRow[];
  enableFilters: boolean;
  /** The page's period toggle — a change resets the per-column header
   *  filters so a narrowed row set never dead-ends against stale ticks. */
  filterScopeDeps?: unknown[];
}) {
  const [expandedKey, setExpandedKey] = useState<string | null>(null);

  const sorted = useMemo(
    () => [...rows].sort((a, b) => b.n_events - a.n_events),
    [rows],
  );

  return (
    <ExpandedTable<FamilyAuditRow>
      columns={COLUMNS}
      rows={sorted}
      rowKey={keyOf}
      enableFilters={enableFilters}
      filterScopeDeps={filterScopeDeps}
      maxHeight={560}
      onRowClick={(r) =>
        setExpandedKey((k) => (k === keyOf(r) ? null : keyOf(r)))
      }
      selectedRowKey={expandedKey}
      expandedRowKey={expandedKey}
      expandedContent={(r) => <Expansion row={r} />}
      emptyState={
        <Typography variant="caption" color="text.disabled">
          No family census rows for this period yet — run the audit
        </Typography>
      }
    />
  );
}
