/**
 * valuationRuleDetails — the shared RULE DETAILS render of the Valuation
 * page (pure over a ValuationRule row — module scope so the rules panel
 * can pass it identity-stable into ExpandedTable's expandedContent). The
 * signal-code-trend kit's `ruleDetails` grammar, applied 2026-12-13
 * (user-directed: params-centric token rows over the study's dimensions,
 * lengthy texts removed): ONE prose sentence (the rule document's
 * meaning) over ONE KeyValueTable — one TOKEN row per study dimension
 * (curve · sides · params · target · underlying · evaluation · entry) —
 * with the latest date's run as the captioned second section: the side
 * in force, then per (target · horizon) the high / low the target curve
 * reaches after the date, the day each extreme first arrived (d = rows
 * after the date) and the window state. The expectation clauses, the
 * pooled study note and the document note the rows carried before are
 * gone — the run rows themselves are the measured record (nothing looks
 * back).
 */
import type { ReactNode } from "react";
import { Box } from "@mui/material";

import type { ValuationRule } from "@shared/types";
import KeyValueTable, {
  type KeyValueRow,
  MeaningLine,
} from "@/shared/components/key-value-table";
import { fmtDateTime } from "@/shared/datetime";
import {
  fmtMeasure,
  runMinRows,
  snapshotAsOf,
  snapshotHorizons,
  valuationTargetLabel,
} from "./valuationMeta";

/** The curve target's benchmark mode as a token — a named leg means the
 *  offset is ALREADY in the curve (a second offset would double-count
 *  it). */
const BENCH_TOKEN: Record<string, string> = {
  none: "bench none",
  treasury: "bench treasury (in curve)",
  policy: "bench policy (in curve)",
  earnings_yield: "bench earnings yield (in curve)",
};

/** A change unit as a token: Δ% of the level / Δbp of a spread or raw
 *  yield / Δpp of a percentage curve. */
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

/** The rule's details — the meaning, the construction tokens, and the
 *  latest date's run section. */
export function valuationRuleDetails(r: ValuationRule): ReactNode {
  const doc = r.document;
  const curve = doc?.curve ?? null;
  const reading = doc?.reading ?? null;
  const evaluation = doc?.evaluation ?? null;
  const hasParams = Object.keys(r.params).length > 0;
  const m = r.performance;
  const asOf = snapshotAsOf(m);

  // the horizons in the document's own order (the label-code order);
  // before the first run they come from the document alone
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

  // the sides row — each side at its own end of the own-history rank:
  // cheap sits in the cheap end's outer zone_frac, expensive in the
  // other end's
  let sides = "(see the rule document)";
  if (reading && evaluation && zone != null) {
    const cheapHigh = reading.cheap_end === "high";
    sides = `cheap @ ${cheapHigh ? "high" : "low"} ${
      cheapHigh ? `≥${100 - zone}` : `≤${zone}`
    }% · expensive @ ${cheapHigh ? "low" : "high"} ${
      cheapHigh ? `≤${zone}` : `≥${100 - zone}`
    }%`;
  }

  const construction: Array<KeyValueRow | null> = [
    curve
      ? {
          label: "curve",
          value: `${curve.label} · ${curve.source} (${curve.unit}) · ${curve.axis}`,
        }
      : null,
    { label: "sides", value: sides },
    { label: "params", value: hasParams ? JSON.stringify(r.params) : "none" },
    evaluation
      ? {
          label: "target",
          value: `curve · ${
            BENCH_TOKEN[evaluation.benchmark ?? "none"] ?? evaluation.benchmark
          } · ${changeToken(evaluation.change_unit)}`,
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

  // the latest date's run: the side in force, then per (target · horizon)
  // the extremes with the day each first arrived (d = rows after the date)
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
              // the target word prefixes the label — the same horizon
              // exists on BOTH targets (the labels are the React keys)
              label: `${valuationTargetLabel(target).toLowerCase()} · ${h}`,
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
