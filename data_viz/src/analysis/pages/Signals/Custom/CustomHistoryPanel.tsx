/**
 * CustomHistoryPanel — the HISTORY surface of the Signals Custom page
 * (BELOW the chart), aligned with the Short-Term Movs history design:
 * the breach-reading block — Signal value / Reference / Excess /
 * Confidence — carries the trading-signals contract's semantics at the
 * custom tier's own reading:
 *   Signal value = the trigger day's gap in σ units (the LARGER of the
 *                  open-to-close and close-to-close readings for the
 *                  three gap / EMA6 rules; σ shifted 1);
 *   Reference    = the quiet / narrow bar the gap rules fire UNDER
 *                  (0.6σ / 0.4σ), the big-gap bar the deacceleration
 *                  rule fires BEYOND (1.0σ);
 *   Excess       = value − reference — NEGATIVE on the gap rules' fires
 *                  (they fire under the bar), POSITIVE on the
 *                  deacceleration rule's — the shared ▲/▼ +
 *                  action-color treatment;
 *   Confidence   = the fire's MEASURED MFE20 (integer bp) — the mean
 *                  max favorable excursion within 20 traded rows of its
 *                  strength tier on this security type (2026-12-13
 *                  basis, user-directed: a trigger's confidence should
 *                  exceed 1.0%; the ladder rides the rules rows'
 *                  expansion, each tier carrying its signed blend edge
 *                  as the measured record). The action chip ramps its
 *                  intensity on it (100bp = full); always positive —
 *                  every tier measures ≥ 192bp.
 * The tier's own facts trail the block: the fire day's TREND (the
 * code's own classification in force on the trigger day — the rule
 * cell's bucket the event measured into; the 2026-12-11 cell
 * migration), the qualifying stretch's CUTOFF DATE (the rule's
 * anchor), length and side share. One row per event —
 * a same-day BUY + SELL pair is LEGAL (the two sides' qualifying
 * stretches are different windows and a day can carry both semantics;
 * action is a PK member, first measured 2026-12-10 on 000012 @
 * 2020-09-17), so rows key on sub type + date + action — the sub type
 * joined the key with the tier's SECOND rule (2026-12-11): a day can
 * now carry the same action under BOTH rules and a date+action key
 * alone would collide. A date-level selection
 * highlights the date's first row. A row click selects the date (the
 * chart's marker emphasis). Built on the shared ExpandedTable +
 * SignalActionChip (the page-level composition precedent —
 * Valuation/Risks/Debt all compose their own history tables on the
 * shared kit).
 *
 * THE NO ACTION READING (2026-12-13, the `noAction` prop — the panel
 * shows the No Action family's rows): the signal tier's no-action
 * contract, rendered through the shared chip's NEGATIVE-confidence
 * branch (never the inverse action). No Jump writes TWO rows per jump
 * day — NO BUY and NO SELL; the five one-sided rules (6605..6609) ONE
 * row on every day they resolve — the action each advises against. The
 * confidence column reads the fixed no-action marker, the three
 * stretch columns read the no-action semantics — the PREVIOUS extreme
 * (the previous jump day; No Panic Sell's: the previous day in the
 * panic state), the traded rows since it, and the marked-day density
 * of that spacing — and No Panic Sell's value / reference / excess
 * read in % (the close's distance below its EMA6 vs the 3% bar).
 */
import { useMemo } from "react";
import { Box, Paper, Typography, useTheme } from "@mui/material";
import ExpandedTable, {
  type ExpandedTableColumn,
} from "@/shared/components/ExpandedTable";
import { SignalActionChip } from "@/shared/components/signal-action";
import {
  TREND_COLOR,
  TrendChip,
} from "@/shared/components/signal-code-trend/cellContext";
import { tickDotItem } from "@/shared/components/signal-code-trend/tickDotItem";
import { fmtDate } from "@/shared/datetime";
import type { CustomSignal } from "@shared/types";
import { customSubTypeLabel } from "./customMeta";

export interface CustomHistoryPanelProps {
  /** The code's fired events (newest first, server-ordered). */
  signals: CustomSignal[];
  /** The currently selected event date (the chart marker emphasis). */
  selectedDate: string | null;
  onSelectedDateChange: (date: string | null) => void;
  /** TRUE while the pick is the No Action family: the stretch columns
   *  read the no-action semantics (previous extreme / rows since /
   *  density), the Action column reads NO BUY / NO SELL and the
   *  caption names the no-action rows. Default false = the gap / EMA6
   *  rules' reading. */
  noAction?: boolean;
}

/** The history row key — sub type + date + action (the tier's PK
 *  grain; the sub type joined with the second rule). */
const historyRowKey = (s: CustomSignal): string =>
  `${s.signal_sub_type}|${s.date}|${s.action}`;

/** No Panic Sell (6609) is the one custom rule whose value is a
 *  percentage — the close's distance below its EMA6 — every other
 *  rule's value is in σ units. */
const isPctValue = (s: CustomSignal): boolean =>
  s.signal_sub_type === "no_panic_sell";

const valueWord = (s: CustomSignal, v: number): string =>
  isPctValue(s) ? `${v.toFixed(2)}%` : v.toFixed(4);

export default function CustomHistoryPanel({
  signals,
  selectedDate,
  onSelectedDateChange,
  noAction = false,
}: CustomHistoryPanelProps) {
  const theme = useTheme();

  // The row-highlight key for the date-level selection: rows key on
  // sub type + date + action (a same-day buy + sell pair is two rows —
  // and since the tier's second rule the same day + action can exist
  // under BOTH sub types, so the sub type is a key member), so the
  // selected date highlights its FIRST row (the server order is
  // date DESC, action ASC — deterministic).
  const selectedRowKey = useMemo(() => {
    const first = signals.find((s) => s.date === selectedDate);
    return first != null ? historyRowKey(first) : null;
  }, [signals, selectedDate]);

  const columns = useMemo<ExpandedTableColumn<CustomSignal>[]>(() => {
    const muted = { color: "text.secondary" } as const;
    const trendDot = tickDotItem(
      (v) => theme.palette[TREND_COLOR[v] ?? "secondary"].main,
    );
    return [
      {
        key: "date",
        label: "Date",
        render: (s) => fmtDate(s.date),
        filter: { type: "date", value: (s) => s.date },
      },
      {
        key: "rule",
        label: "Rule",
        render: (s) => (
          <Box component="span" sx={{ whiteSpace: "nowrap" }}>
            {customSubTypeLabel(s.signal_sub_type)}
          </Box>
        ),
      },
      {
        key: "action",
        label: "Action",
        info: noAction
          ? "The No Action family is the NO-ACTION tier: No Jump writes "
            + "BOTH a NO BUY and a NO SELL row on a jump day; the "
            + "one-sided rules write ONE row on every day they resolve — "
            + "the action each advises against (never the inverse "
            + "action) — the shared chip's negative-confidence reading."
          : undefined,
        render: (s) => (
          <SignalActionChip
            action={s.action}
            confidence={s.confidence}
          />
        ),
      },
      {
        key: "trend",
        label: "trend",
        align: "center",
        info: "The fire day's trend state — the code's own "
          + "classification in force on the trigger day; the rule "
          + "CELL's bucket the event measured into.",
        filter: {
          type: "ticks",
          value: (s) => s.trend,
          renderItem: trendDot,
        },
        render: (s) => <TrendChip trend={s.trend} />,
      },
      {
        key: "value",
        label: "Signal value",
        align: "right",
        info: noAction
          ? "The marked day's reading. A jump day (No Jump + the four "
            + "jump-day rules): the close-to-close gap |close − prev "
            + "close| in σ units — the CLOSE gauge alone, against its "
            + "own trailing 2-year (510-row) std, min 60, shifted 1 (a "
            + "move the board's daily limit cannot produce — an "
            + "ex-rights break in the unadjusted stock series — is no "
            + "reading: no row). No Panic Sell: the close's distance "
            + "BELOW its EMA6, in %."
          : "The trigger day's reading — the day's gap in σ units "
            + "(the LARGER of its two gauge readings, open-to-close "
            + "|close − open| and close-to-close |close − prev close|, "
            + "each against its own trailing 2-year (510-row) std, min 60, "
            + "shifted 1) for every custom rule.",
        render: (s) => valueWord(s, s.signal),
      },
      {
        key: "reference",
        label: "Reference",
        align: "right",
        info: noAction
          ? "The bar the fires sit BEYOND: the 4.5σ JUMP bar (set by the "
            + "2-year audit) on every jump-day rule; 3% below the EMA6 "
            + "for No Panic Sell (the bigger the day / the distance, the "
            + "higher the excess)."
          : "The bar the trigger reads against — 0.6σ / 0.4σ for the "
            + "gap rules (the day's larger gauge reading sits below it: "
            + "both gauges quiet); 1.0σ for ema6_slope_deacceleration "
            + "(the fires sit BEYOND it — the big-gap day).",
        render: (s) => (
          <Box component="span" sx={muted}>
            {valueWord(s, s.signal_reference)}
          </Box>
        ),
      },
      {
        key: "excess",
        label: "Excess",
        align: "right",
        info: noAction
          ? "value − reference — POSITIVE on every No Action fire (the "
            + "day moved beyond the bar / the close sits beyond the "
            + "EMA6 distance). The Action is the advice AGAINST "
            + "buying / selling here, never the excess sign."
          : "value − reference. The gap rules' fires sit UNDER the "
            + "bar (negative — the deeper, the quieter); "
            + "ema6_slope_deacceleration's fires sit BEYOND it (positive — "
            + "the bigger the day, the higher). The trade's direction is "
            + "the Action, never the excess sign.",
        render: (s) => (
          <Box component="span" sx={{ whiteSpace: "nowrap" }}>
            <Box
              component="span"
              sx={{
                color: s.action === "buy"
                  ? theme.palette.success.main
                  : theme.palette.error.main,
                fontWeight: 600,
              }}
            >
              {s.signal_excess >= 0 ? "▲ " : "▼ "}
              {valueWord(s, s.signal_excess)}
              {s.signal_excess_pct !== null &&
                s.signal_excess_pct !== undefined && (
                  <Box
                    component="span"
                    sx={{
                      color: theme.palette.text.secondary,
                      fontWeight: 400,
                      ml: 0.5,
                    }}
                  >
                    ({s.signal_excess_pct >= 0 ? "+" : ""}
                    {s.signal_excess_pct.toFixed(2)}%)
                  </Box>
                )}
            </Box>
          </Box>
        ),
      },
      {
        key: "confidence",
        label: "Confidence",
        align: "right",
        info: noAction
          ? "No Action fires carry no measured confidence: every row "
            + "records the fixed NO ACTION marker (a negative severity "
            + "hint, not an edge) — what acting on the marked days "
            + "measured rides the rules rows' expansion."
          : "The fire's MEASURED MFE20 (integer bp) — the mean max "
            + "favorable excursion within 20 traded rows of its strength "
            + "tier on this security type: the best move in the signal's "
            + "direction the trade offered (the deacceleration BUY: the "
            + "5-day EMA6 drop band × the turn's strength; its SELL: "
            + "established < partial turn < young full < steep-spike "
            + "full; the gap rules: the stretch length — the ladder rides "
            + "the rules rows' expansion). Every tier measures ≥ 192bp, "
            + "so every trigger reads above 1.0% (2026-12-13 basis); the "
            + "tier's signed blend edge rides the rules rows' expansion "
            + "as the measured record.",
        render: (s) => (
          <Box component="span" sx={muted}>
            {s.confidence < 0 ? "no action" : `${s.confidence_pct.toFixed(2)}%`}
          </Box>
        ),
      },
      {
        key: "cutoff",
        label: noAction ? "Previous extreme" : "Cutoff date",
        info: noAction
          ? "The code's PREVIOUS marked day of the same kind — the "
            + "previous JUMP day for No Jump and the four jump-day rules "
            + "(the day itself at a code's first jump), the previous day "
            + "in the panic state for No Panic Sell."
          : "The qualifying stretch's FIRST day — the most recent "
            + "≥5-traded-day window ending at the trigger day whose "
            + "down/up-semantics share clears the rule's majority bar "
            + "(0.60), maximally extended backward.",
        render: (s) => fmtDate(s.cutoff_date),
      },
      {
        key: "stretch",
        label: noAction ? "Rows since" : "Stretch (d)",
        align: "right",
        render: (s) => s.stretch_days,
      },
      {
        key: "share",
        label: noAction ? "Density" : "Share",
        align: "right",
        info: noAction
          ? "The marked-day share of the spacing window from the "
            + "previous extreme to this one — consecutive marked days are "
            + "its only marked days, so 2 / rows since (100% at a first)."
          : "The stretch's down (buy) / up (sell) directional-gap-day "
            + "share — window days with a directional move > 0.6σ on either "
            + "gauge.",
        render: (s) => (
          <Box component="span" sx={{ whiteSpace: "nowrap" }}>
            {(s.side_share * 100).toFixed(0)}%
            <Box
              component="span"
              sx={{ ...muted, ml: 0.5, fontSize: "0.68rem" }}
            >
              {noAction
                ? isPctValue(s) ? "state days" : "jump days"
                : s.action === "buy" ? "down" : "up"}
            </Box>
          </Box>
        ),
      },
    ];
  }, [theme, noAction]);

  return (
    <Paper variant="outlined" sx={{ p: 1.25 }}>
      <Typography
        variant="caption"
        color="text.secondary"
        sx={{ display: "block", mb: 0.75, px: 0.5 }}
      >
        History signals · {signals.length} row{signals.length === 1 ? "" : "s"}
        {noAction
          ? " — the No Action family: No Jump writes one NO BUY + one NO "
            + "SELL row per jump day, the one-sided rules one NO ACTION row "
            + "per day they resolve; click a row to grow its chart marker"
          : " — each rule's trigger day; click a row to grow its chart marker"}
      </Typography>
      <ExpandedTable
        columns={columns}
        rows={signals}
        rowKey={historyRowKey}
        maxHeight={300}
        enableFilters
        filterScopeDeps={[signals]}
        onRowClick={(s) =>
          onSelectedDateChange(selectedDate === s.date ? null : s.date)}
        selectedRowKey={selectedRowKey}
        emptyState={
          <Typography variant="body2" color="text.secondary" sx={{ px: 0.5, pb: 1 }}>
            No fired custom signals on record for this code.
          </Typography>
        }
      />
    </Paper>
  );
}
