/**
 * ValuationRulesPanel — the RULES surface of the Valuation page, the
 * signal-code-trend kit's SignalRulesPanel shape (2026-12-06): ONE row
 * per RULE of the picked valuation type — the (valuation_type,
 * valuation_sub_type) pair. The table's columns state the CONSTANT rule —
 * the sub type, the two SIDES its reading carries (cheap / expensive —
 * stated, never inverted: for the debt spreads the HIGH end is cheap),
 * the rule's VALUATION CURVE, its params and the measured evidence;
 * EXPANDING a row reveals the rule's SPEC (2026-12-13 text diet — the
 * Short-Term Movs `ruleDetails` grammar: params-centric token rows, one
 * per study dimension, lengthy prose removed) and the latest date's run
 * of its performance (the shared valuationRuleDetails renderer).
 *
 * A SIDE IS A READING, NEVER A TRIGGER (user-directed 2026-12-06
 * "valuation does not trigger buy/sell, replace action with side to
 * cheap/expensive"): the column reads Side and wears the page's own
 * ValuationSideChip — the shared buy/sell SignalActionChip is never
 * rendered here.
 *
 * THE EVIDENCE is the LATEST DATE'S RUN of the forecast (user-directed
 * "for evaluation, let do 1y, 2y, 3y, 5y forecast the highs and lows" /
 * "just evaluate the curve highs/lows even if it is based on benchmark
 * offset, rather than src underlying movement curves"; 2026-12-07 "the
 * history run is for on a history date to do forecast"): the side in force
 * on the latest month end, then per horizon the HIGH / LOW the rule's own
 * curve reaches over the NEXT horizon rows after that date (the unit
 * stated once — a % change of a PE level, a bp change of a spread). The
 * newest run reads EMPTY until one month of rows follows it (user-directed
 * "ok to set empty if less than one month"); the Evidence cell renders the
 * CURVE target's rows only — the underlying dim lives in the details + the
 * history panel's own target pick. Nothing looks back: the zone-entry
 * statistics were removed 2026-12-07 ("remove legacy lookback
 * implementation").
 *
 * The page carries NO parameter input: the rules ship with none as a
 * start — the Params column reads "none".
 *
 * Rendered on the SHARED ExpandedTable: the expanded-table grammar, the
 * caller-owned expansion slot (an outside expansion scrolls its row into
 * view). The type pick is the HOST panel's (one pick drives rules +
 * chart + history).
 */
import { useCallback, useMemo } from "react";
import { Box, Paper, Typography } from "@mui/material";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import { fmtDate } from "@/shared/datetime";
import type { ValuationRule } from "@shared/types";
import ValuationSideChip, { type ValuationSide } from "./ValuationSideChip";
import { valuationRuleDetails } from "./valuationRuleDetails";
import {
  fmtMeasurePlain,
  measureUnitWord,
  snapshotAsOf,
  snapshotHorizons,
  valuationRuleKey,
  valuationRuleName,
  valuationTypeLabel,
  VALUATION_SIDES,
} from "./valuationMeta";

export interface ValuationRulesPanelProps {
  /** The security's rules of the PICKED valuation type (server-ordered:
   *  valuation type, sub type) — already type-filtered by the host's
   *  pick. The latest date's run rides each row. */
  rules: ValuationRule[];
  /** The currently expanded rule key ("type|sub"), one at a time; null =
   *  none. */
  expandedKey: string | null;
  onExpandedKeyChange: (key: string | null) => void;
}

export default function ValuationRulesPanel({
  rules,
  expandedKey,
  onExpandedKeyChange,
}: ValuationRulesPanelProps) {
  const handleRowClick = useCallback(
    (r: ValuationRule) => {
      const key = valuationRuleKey(r);
      onExpandedKeyChange(expandedKey === key ? null : key);
    },
    [expandedKey, onExpandedKeyChange],
  );

  const columns = useMemo<ExpandedTableColumn<ValuationRule>[]>(() => {
    const muted = { color: "text.secondary" } as const;
    const small = { ...muted, fontSize: "0.68rem" } as const;
    return [
      {
        key: "sub",
        label: "Sub type",
        render: (r) => (
          <Box component="span" sx={{ whiteSpace: "nowrap", fontWeight: 600 }}>
            {valuationRuleName(r.valuation_type, r.valuation_sub_type)}
          </Box>
        ),
      },
      {
        key: "side",
        label: "Side",
        render: (r) => {
          // which end of the curve each side reads — the document's own
          // cheap_end (PE: low; the debt spreads: HIGH)
          const cheapHigh = r.document?.reading.cheap_end === "high";
          const endOf = (side: ValuationSide): string => {
            const atHigh = cheapHigh ? side === "cheap" : side === "expensive";
            return `${atHigh ? "high" : "low"} end`;
          };
          return (
            <Box component="span" sx={{ display: "inline-flex", flexDirection: "column", gap: 0.25 }}>
              {VALUATION_SIDES.map((side) => (
                <Box
                  key={side}
                  component="span"
                  sx={{ display: "inline-flex", alignItems: "center", gap: 0.5 }}
                >
                  <ValuationSideChip side={side} />
                  <Box component="span" sx={small}>{endOf(side)}</Box>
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
            <Box component="span" sx={muted}>
              none
            </Box>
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
          // the CURVE target's rows (the underlying dim rides the details
          // + the history panel's own target pick)
          const m = r.performance.filter((p) => p.target === "curve");
          if (m.length === 0) {
            return (
              <Box component="span" sx={muted}>
                not evaluated
              </Box>
            );
          }
          // the latest date's run — every horizon of the newest month end
          const asOf = snapshotAsOf(m);
          const day = m.filter((p) => p.date === asOf);
          const horizons = snapshotHorizons(day);
          const unitWord = measureUnitWord(day[0].unit);
          const side = day[0].side;
          const empty = day.every((p) => p.fwd_high == null);
          const live = day.some((p) => p.fwd_high != null && p.fwd_rows < p.horizon_rows);
          return (
            <Box
              component="span"
              sx={{ display: "inline-flex", flexDirection: "column", whiteSpace: "nowrap" }}
            >
              <Box component="span" sx={{ display: "inline-flex", alignItems: "center", gap: 0.75 }}>
                {side
                  ? <ValuationSideChip side={side} />
                  : <Box component="span" sx={small}>neither side in force</Box>}
                {asOf && (
                  <Box component="span" sx={small}>on {fmtDate(asOf)}</Box>
                )}
              </Box>
              <Box component="span" sx={{ display: "inline-flex", alignItems: "baseline", gap: 0.75 }}>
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
                        {s && s.fwd_high != null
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
    () => new Set(rules.map((r) => r.valuation_sub_type)).size,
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
  const typeLabel = rules.length > 0 ? valuationTypeLabel(rules[0].valuation_type) : "";

  return (
    <Paper variant="outlined" sx={{ p: 1.25 }}>
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{ display: "block", mb: 0.75, px: 0.5 }}
      >
        Valuation rules{typeLabel && ` · ${typeLabel}`} · {nSubs} sub type{nSubs === 1 ? "" : "s"} ·{" "}
        {nRules} rule{nRules === 1 ? "" : "s"} · latest run {asOf ?? "—"} — one per
        (type · sub); click a row for the rule&apos;s spec and its latest run
      </Typography>
      <ExpandedTable
        columns={columns}
        rows={rules}
        rowKey={valuationRuleKey}
        maxHeight={260}
        onRowClick={handleRowClick}
        selectedRowKey={expandedKey}
        expandedRowKey={expandedKey}
        expandedContent={valuationRuleDetails}
        emptyState={
          <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
            No rule is built for this security yet — the analysis.valuation
            pipeline writes the rule rows on its next run.
          </Typography>
        }
      />
    </Paper>
  );
}
