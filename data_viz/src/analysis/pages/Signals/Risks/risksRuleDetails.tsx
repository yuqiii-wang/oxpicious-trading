/**
 * risksRuleDetails — the shared RULE DETAILS render of the Risks page
 * (pure over a RiskRule row — module scope so RisksRulesPanel passes it
 * identity-stable into ExpandedTable's expandedContent). Mirrors
 * Signals/Valuation/valuationRuleDetails.tsx: the signal-code-trend
 * kit's `ruleDetails` grammar — ONE prose sentence over TOKEN rows, one
 * per study dimension (curve · window · sides · params · target ·
 * underlying · evaluation · entry) — with the latest date's run as the
 * captioned second section (the side in force, then per target ·
 * horizon the extremes + window state). The lengthy expectation /
 * study-note texts are gone — the run rows are the measured record.
 */
import type { ReactNode } from "react";
import { Box } from "@mui/material";

import type { RiskRule } from "@shared/types";
import KeyValueTable, {
  type KeyValueRow,
  MeaningLine,
} from "@/shared/components/key-value-table";
import { fmtDateTime } from "@/shared/datetime";
import {
  fmtMeasure,
  riskSideWord,
  riskTargetLabel,
  runMinRows,
  snapshotAsOf,
  snapshotHorizons,
} from "./risksMeta";

/** A change unit as a token: Δ% of the level / Δbp / Δpp. */
const changeToken = (u: string): string =>
  u === "bp" ? "Δbp" : u === "pp" ? "Δpp" : "Δ%";

/** A forward window's state token: `complete` / `live a/b` / `empty a/b`
 *  (a/b = rows after the date vs the window's full row count; empty is
 *  under the one-month minimum). */
function windowToken(
  high: number | null,
  rows: number,
  horizonRows: number,
  minRows: number,
): string {
  if (high == null) {
    return rows < minRows ? `empty ${rows}/${minRows}` : "empty";
  }
  return rows < horizonRows ? `live ${rows}/${horizonRows}` : "complete";
}

export function risksRuleDetails(r: RiskRule): ReactNode {
  const doc = r.document;
  const curve = doc?.curve ?? null;
  const reading = doc?.reading ?? null;
  const evaluation = doc?.evaluation ?? null;
  const hasParams = Object.keys(r.params).length > 0;
  const m = r.performance;
  const asOf = snapshotAsOf(m);

  const horizons = evaluation && evaluation.horizons_rows
    ? Object.keys(evaluation.horizons_rows)
    : snapshotHorizons(m);
  const minRows = evaluation && Number.isFinite(evaluation.min_rows)
    ? evaluation.min_rows
    : m.length > 0
      ? runMinRows(m[0])
      : 21;
  const zone = evaluation && Number.isFinite(evaluation.zone_frac)
    ? Math.round(evaluation.zone_frac * 100)
    : null;

  // the sides row — the generic positional pair at the rank's outer
  // zones, each carrying the rule's OWN reading word (roof-pressed /
  // floor-tested; the leveraged/deleveraged pair when no side_words)
  let sides = "(see the rule document)";
  if (reading && evaluation && zone != null) {
    sides = `high @ ≥${100 - zone}% ${riskSideWord("high", reading)} · low @ ≤${zone}% ${riskSideWord("low", reading)}`;
  }

  const construction: Array<KeyValueRow | null> = [
    curve
      ? {
          label: "curve",
          value: `${curve.label} · ${curve.source} (${curve.unit}) · ${curve.axis}`,
        }
      : null,
    doc?.window_days != null
      ? { label: "window", value: `${doc.window_days}d range` }
      : null,
    { label: "sides", value: sides },
    { label: "params", value: hasParams ? JSON.stringify(r.params) : "none" },
    evaluation
      ? {
          label: "target",
          value: `curve · bench none · ${changeToken(evaluation.change_unit)}`,
        }
      : null,
    evaluation?.underlying
      ? {
          label: "underlying",
          value: `${
            evaluation.underlying.change_unit === "bp"
              ? "raw yield"
              : "movement curve"
          } · bench none · ${changeToken(evaluation.underlying.change_unit)}`,
        }
      : null,
    evaluation
      ? {
          label: "evaluation",
          value: `${evaluation.kind} · ${evaluation.stride} · ${horizons
            .map((h) => `${h} ${evaluation.horizons_rows[h]}`)
            .join(" · ")} · min ${minRows} rows`,
        }
      : null,
    {
      label: "entry",
      value: `${r.rule_entry} · emitted ${fmtDateTime(r.updated_at)}`,
    },
  ];

  const latest = m.filter((x) => x.date === asOf);
  const side = latest[0]?.side ?? null;
  const performance: Array<KeyValueRow | null> = m.length === 0
    ? [
        {
          label: "verdict",
          value: "not evaluated — no completed month on the curve",
        },
      ]
    : [
        { label: "side", value: side ? side.toUpperCase() : "—" },
        ...["curve", "underlying"].flatMap((target): KeyValueRow[] => {
          const tRows = latest.filter((x) => x.target === target);
          if (tRows.length === 0) return [];
          const tUnit = tRows[0].unit;
          const extremeToken = (v: number | null, day: number | null): string =>
            v == null ? "—" : `${fmtMeasure(tUnit, v)} d${day ?? "—"}`;
          return horizons.flatMap((h): KeyValueRow[] => {
            const s = tRows.find((x) => x.horizon === h);
            if (!s) return [];
            return [{
              label: `${riskTargetLabel(target).toLowerCase()} · ${h}`,
              value: `high ${extremeToken(s.fwd_high, s.fwd_high_rows)} · low ${extremeToken(s.fwd_low, s.fwd_low_rows)} · ${windowToken(s.fwd_high, s.fwd_rows, s.horizon_rows, minRows)}`,
            }];
          });
        }),
      ];

  return (
    <Box sx={{ p: 1, px: 1.5 }}>
      {doc?.meaning
        ? <MeaningLine>{doc.meaning}</MeaningLine>
        : <MeaningLine>(the pipeline has not built this rule yet)</MeaningLine>}
      <KeyValueTable rows={construction} />
      <KeyValueTable
        rows={performance}
        caption={`forecast — latest run (through ${asOf ?? "—"}) · d = rows after the date`}
      />
    </Box>
  );
}
