/**
 * forecastRuleDetails — the SHARED RULE DETAILS render of the
 * forecast-rule pages (2026-12-14, user-directed "refactor and simplify
 * analysis signals risks to reference valuation rules"): the
 * signal-code-trend kit's `ruleDetails` grammar applied to a forecast
 * rule (the Signals Valuation + Risks expansions were verbatim twins
 * except the SIDES row's orientation). ONE prose sentence (the rule
 * document's meaning) over ONE KeyValueTable — one TOKEN row per study
 * dimension (curve · window · sides · params · target · underlying ·
 * evaluation · entry) — with the latest date's run as the captioned
 * second section: the side in force, then per (target · horizon) the
 * high / low the target curve reaches after the date, the day each
 * extreme first arrived (d = rows after the date) and the window state.
 * The expectation clauses and study notes are the run rows' business —
 * the measured record, nothing looks back.
 *
 * Pure over the row: families bind it through the family factory
 * (identity-stable for ExpandedTable's expandedContent slot).
 */
import type { ReactNode } from "react";
import { Box } from "@mui/material";

import KeyValueTable, {
  type KeyValueRow,
  MeaningLine,
} from "@/shared/components/key-value-table";
import { fmtDateTime } from "@/shared/datetime";
import type {
  ForecastEvaluation,
  ForecastReading,
  ForecastRule,
} from "./types";
import {
  fmtMeasure,
  forecastTargetLabel,
  runMinRows,
  snapshotAsOf,
  snapshotHorizons,
} from "./forecastMeta";

/** The curve target's benchmark mode as a token — a named leg means the
 *  offset is ALREADY in the curve (a second offset would double-count
 *  it). A no-benchmark curve (the PE level, the margin balance) reads
 *  `bench none`. */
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

/** The family configuration: the SIDES row's orientation (the only
 *  genuinely family-specific token row). */
export interface ForecastDetailsConfig {
  detailsSidesToken: (
    reading: ForecastReading | null,
    evaluation: ForecastEvaluation | null,
    zonePct: number | null,
  ) => string;
}

/** The rule's details — the meaning, the construction tokens, and the
 *  latest date's run section. */
export function forecastRuleDetails(
  r: ForecastRule,
  cfg: ForecastDetailsConfig,
): ReactNode {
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
    { label: "sides", value: cfg.detailsSidesToken(reading, evaluation, zone) },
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
              label: `${forecastTargetLabel(target).toLowerCase()} · ${h}`,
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
