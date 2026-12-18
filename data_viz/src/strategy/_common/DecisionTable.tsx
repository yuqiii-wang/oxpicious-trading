/**
 * DecisionTable — expandable trade-decisions table for any strategy backtest.
 *
 * Renders as an MUI Accordion (collapsed by default) with a summary showing
 * the decision count. When expanded, shows a scrollable table of BUY/SELL
 * decisions with columns:
 *   #, Side, Date, Conf, Qty, Norm, Mean Buy, Position, Cash After, P&L, Slip, Fee, Reason
 *
 * "Conf" is the confidence score (0-100). For BUY it equals qty (qty is
 * stored as confidence on BUYs) — unless the row carries the MODEL's own
 * confidence (the oracle's swing models since 2026-12-15: a BUY's engine
 * confidence is the ALL-IN quantity of a compounding account, not a score,
 * so the API hands the model's 0-100 beside it). For SELL it is derived as
 * (qty / total_qty_before) * 100 (the stored qty on a SELL is the actual
 * quantity sold, not the confidence). Displayed as an integer with a colored
 * bar so weak vs strong signals are distinguishable.
 *
 * "Qty" is the actual quantity traded. For BUY: equals confidence (0-100)
 * — the swing-account rows excepted (the whole account at the fill).
 * For SELL: quantity sold = (confidence/100) * total_qty_before (can exceed
 * 100 when total_qty_before > 100). Displayed as a decimal.
 *
 * "Norm" is normalized_fill_price = fill_price / first_buy_fill_price * 100,
 * so the first BUY reads as 100 and later fills read as % change from the
 * entry (105.0 = +5%, 94.1 = -5.9%). Colored green (>100, above entry) /
 * red (<100, below entry) / neutral (==100, the anchor).
 *
 * "Mean Buy" is normalized_mean_buy_price = the weighted-avg BUY normalized
 * fill price across all historical BUYs still in the remaining position
 * (the cost basis realized_pnl is computed against). For BUY rows it carries
 * the new weighted average INCLUDING this BUY; for SELL rows it carries the
 * pre-SELL value used to compute realized_pnl. Colored like Norm: green
 * (>100, avg buy above the first-buy anchor), red (<100, avg below anchor),
 * neutral (=100). On a SELL, Norm > Mean Buy ⇒ winning trade; Norm < Mean
 * Buy ⇒ losing trade (the P&L column shows the magnitude).
 *
 * Row click → chart spotlight
 * ---------------------------
 * When `onSelectDecision` is passed, rows are clickable: clicking a row
 * selects its decision (`decision_no`) — the singleton code trend's
 * marker for it draws with the inherited grow+glow emphasis (and the
 * chart pans to reveal it when off-screen, via focusDateRequest).
 * Clicking the selected row again deselects (toggle-off). The selected
 * row carries a subtle action.selected background (theme-aware, wins
 * over the last-day-sell purple tint).
 *
 * Visible-window mirror
 * ---------------------
 * The page may slice `decisions` to the chart's visible window (the
 * in-chart dataZoom, reported by the SingletonStrategyCodeTrendChart's
 * onVisibleRangeChange). When it does, it passes `windowInfo` — the
 * window's [start, end] dates and the run's TOTAL decision count — so
 * that when the slice hides rows, a muted caption names the active
 * window (e.g. "slider window 2024-11-20 → 2026-11-18 · 5 of 23") and
 * the count chips read as a window filter rather than a data loss.
 *
 * Reason column + tooltip (user-directed 2026-12-17)
 * ---------------------------------------------------
 * Every decision row's tooltip is THE SHARED SingletonSignalTooltip
 * (strategy/_common/SingletonSignalTooltip.tsx) — the day's OHLCV (O /
 * H / L / C + Amount, from the optional `ohlc` prop — the run's own
 * ohlc rows; debt runs pass none and show the trigger only), the exact
 * config trigger imported from the run's own kernel params (`params` →
 * exactKernelOf — the gate dims with their exact trained weights, the
 * config's threshold, the history cells, the continuous dims; a binary
 * decision renders its own reason rows), and the FT stress section when
 * the run carries fault tolerance — the detail behind the cell's FT
 * dot (graded by the same ftStressColors the section renders).
 *
 * Works with any StrategyDecision[] that follows the shared type.
 */
import {
  Accordion, AccordionDetails, AccordionSummary,
  Box, Chip, Tooltip, Typography, useTheme,
} from "@mui/material";
import { Fragment, useMemo } from "react";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import type { StrategyDecision, StrategyOhlcRow } from "@shared/types";
import { SignalActionChip } from "@/shared/components/signal-action";
import { fmtDate } from "@/shared/datetime";
import { exactKernelOf, ftStressColors, parseMixReason } from "./mixReason";
import { SingletonSignalTooltip } from "./SingletonSignalTooltip";

/** Time-slider mirror context (see the doc comment's "Time-slider
 *  mirror" section): the [start, end] dates of the chart's dataZoom
 *  window that `decisions` was sliced to, plus the run's TOTAL decision
 *  count before the slice. */
export interface DecisionWindowInfo {
  start: string;
  end: string;
  total: number;
}

interface DecisionTableProps {
  decisions: StrategyDecision[];
  /** Accordion expanded state. Defaults to false (collapsed). */
  defaultExpanded?: boolean;
  maxHeight?: number;
  /** Fault tolerance percentage (0-20) applied to this run. 0 = baseline.
   *  When >0, the Conf cell tooltip shows the baseline vs stressed
   *  confidence comparison. */
  faultTolerance?: number;
  /** When `decisions` is a slice of the run's full list (the chart's
   *  dataZoom window), the window's dates + the unfiltered total. Shown
   *  as a muted caption only while the slice actually hides rows. */
  windowInfo?: DecisionWindowInfo;
  /** decision_no of the currently-selected row (null = none). Drives the
   *  selected-row background; pairs with onSelectDecision. */
  selectedDecisionNo?: number | null;
  /** Row-click callback — the selected decision_no, or null when the
   *  selected row is clicked again (toggle-off). Omitted = rows are not
   *  clickable. */
  onSelectDecision?: (decisionNo: number | null) => void;
  /** The run's OHLC rows (StrategyBacktestResponse.ohlc) — feeds the
   *  decision tooltips' OHLCV block (date → bar). Omitted (debt runs —
   *  yield curves carry no OHLCV) = the tooltips show the trigger only. */
  ohlc?: StrategyOhlcRow[];
  /** The run's stored config params (StrategyBacktestResponse.params) —
   *  the tooltips' trigger block imports the EXACT kernel config from it
   *  (exactKernelOf: the gate dims' trained weights + the confidence
   *  threshold). Omitted = the neutral gate (every family ×1). */
  params?: Record<string, unknown> | null;
}

/** Light purple accent for the last-day sell (final liquidation at the
 *  projected price — signal_reason starts with "LAST DAY SELL"). */
const LAST_DAY_SELL_COLOR = "#9575cd";
const LAST_DAY_SELL_ROW_BG = "rgba(149, 117, 205, 0.12)";
const isLastDaySell = (d: StrategyDecision): boolean =>
  !!d.signal_reason?.startsWith("LAST DAY SELL");

export default function DecisionTable({
  decisions,
  defaultExpanded = false,
  maxHeight = 400,
  faultTolerance = 0,
  windowInfo,
  selectedDecisionNo = null,
  onSelectDecision,
  ohlc,
  params = null,
}: DecisionTableProps) {
  // Before the early return — hooks must run unconditionally.
  const theme = useTheme();
  const ohlcByDate = useMemo(
    () => (ohlc && ohlc.length > 0 ? new Map(ohlc.map((r) => [r.date, r])) : null),
    [ohlc],
  );
  const kernel = useMemo(() => exactKernelOf(params), [params]);
  if (decisions.length === 0) return null;

  const nBuys = decisions.filter((d) => d.side === "BUY").length;
  const nSells = decisions.filter((d) => d.side === "SELL").length;

  return (
    <Accordion
      defaultExpanded={defaultExpanded}
      sx={{
        bgcolor: "background.paper",
        border: 1,
        borderColor: "divider",
        borderRadius: "1.5px !important",
        "&:before": { display: "none" },
      }}
    >
      <AccordionSummary expandIcon={<ExpandMoreIcon />}>
        <Box sx={{ display: "flex", alignItems: "center", gap: 1.5, mr: 2, flexWrap: "wrap" }}>
          <Typography variant="subtitle2" sx={{ fontWeight: 600 }}>
            Trade Decisions
          </Typography>
          <Chip label={`${decisions.length}`} size="small" sx={{ fontSize: "0.7rem" }} />
          <Chip label={`${nBuys} BUY`} size="small" color="success" variant="outlined" sx={{ fontSize: "0.7rem" }} />
          <Chip label={`${nSells} SELL`} size="small" color="error" variant="outlined" sx={{ fontSize: "0.7rem" }} />
          {windowInfo && windowInfo.total > decisions.length && (
            <Typography variant="caption" sx={{ color: "text.secondary" }}>
              slider window {windowInfo.start} → {windowInfo.end} · {decisions.length} of {windowInfo.total}
            </Typography>
          )}
        </Box>
      </AccordionSummary>
      <AccordionDetails sx={{ p: 1 }}>
        <Box
          sx={{
            maxHeight,
            overflow: "auto",
          }}
        >
          <Box
            component="table"
            sx={{
              width: "100%",
              borderCollapse: "collapse",
              fontSize: "0.75rem",
              "& th, & td": {
                borderBottom: 1,
                borderColor: "divider",
                px: 1,
                py: 0.5,
                textAlign: "left",
              },
              "& th": {
                fontWeight: 600,
                color: "text.secondary",
                position: "sticky",
                top: 0,
                bgcolor: "background.paper",
                zIndex: 1,
              },
              // Clickable rows (when onSelectDecision is wired): pointer +
              // hover tint so the chart-link affordance reads.
              "& tbody tr": {
                cursor: onSelectDecision ? "pointer" : "default",
              },
              "& tbody tr:hover": {
                bgcolor: "action.hover",
              },
            }}
          >
            <thead>
              <tr>
                <th>#</th>
                <th>Side</th>
                <th>Date</th>
                <th>Conf</th>
                <th>Qty</th>
                <th>Norm</th>
                <th>Mean Buy</th>
                <th>Position</th>
                <th>Cash After</th>
                <th>P&L</th>
                <th>
                  <Box component="span" sx={{ display: "inline-flex", alignItems: "center", gap: 0.25 }}>
                    Slip
                    <Tooltip
                      title="Slippage = |fill_price − close| / 100  (worst-case OHLC fill deviation from close, per-100-shares scale)"
                      arrow
                      placement="top"
                    >
                      <InfoOutlinedIcon sx={{ fontSize: "0.85rem", color: "text.disabled", cursor: "help" }} />
                    </Tooltip>
                  </Box>
                </th>
                <th>
                  <Box component="span" sx={{ display: "inline-flex", alignItems: "center", gap: 0.25 }}>
                    Fee
                    <Tooltip
                      title="Fee = 0.2% × BUY notional (normalized money); BUY only, 0 for SELL. Deducted from cash_after."
                      arrow
                      placement="top"
                    >
                      <InfoOutlinedIcon sx={{ fontSize: "0.85rem", color: "text.disabled", cursor: "help" }} />
                    </Tooltip>
                  </Box>
                </th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {decisions.map((d) => {
                const normDelta = d.normalized_fill_price - 100;
                const normColor = normDelta > 0.01
                  ? "#2e7d32"
                  : normDelta < -0.01
                    ? "#c62828"
                    : "#9e9e9e";
                // Confidence (0-100): for BUY it equals qty (stored as
                // confidence) unless the row carries the MODEL's own (an
                // oracle swing model's BUY stores the all-in quantity as
                // qty); for SELL it is reverse-derived from the actual qty
                // sold and the pre-SELL total_qty.
                const modelConfidence = d.side === "BUY" ? d.confidence : null;
                const confidence = d.side === "BUY"
                  ? modelConfidence ?? d.qty
                  : d.total_qty_before > 0
                    ? (d.qty / d.total_qty_before) * 100
                    : 0;
                // Mean Buy = weighted-avg BUY normalized price (cost basis).
                // Same color scheme as Norm: green >100, red <100, gray =100.
                // On SELL rows, comparing Norm vs Mean Buy tells you if the
                // trade is winning (Norm > Mean Buy) or losing.
                const meanBuyDelta = d.normalized_mean_buy_price - 100;
                const meanBuyColor = meanBuyDelta > 0.01
                  ? "#2e7d32"
                  : meanBuyDelta < -0.01
                    ? "#c62828"
                    : "#9e9e9e";
                const meanBuyTooltip = d.side === "SELL"
                  ? `Cost basis used for realized_pnl: ${d.normalized_mean_buy_price.toFixed(2)} (${meanBuyDelta >= 0 ? "+" : ""}${meanBuyDelta.toFixed(2)} from entry). Sell Norm ${d.normalized_fill_price.toFixed(2)} ${d.normalized_fill_price >= d.normalized_mean_buy_price ? "≥" : "<"} Mean Buy ⇒ ${d.normalized_fill_price >= d.normalized_mean_buy_price ? "winning" : "losing"} trade`
                  : `Post-BUY weighted-avg cost basis: ${d.normalized_mean_buy_price.toFixed(2)} (${meanBuyDelta >= 0 ? "+" : ""}${meanBuyDelta.toFixed(2)} from entry)`;
                return (
                  <Fragment key={d.decision_no}>
                    <tr
                      onClick={onSelectDecision
                        ? () => onSelectDecision(
                            selectedDecisionNo === d.decision_no ? null : d.decision_no,
                          )
                        : undefined}
                      style={{
                        // The selected row's tint wins over the last-day-sell
                        // purple — selection feedback must not be ambiguous.
                        backgroundColor: selectedDecisionNo === d.decision_no
                          ? theme.palette.action.selected
                          : isLastDaySell(d)
                            ? LAST_DAY_SELL_ROW_BG
                            : undefined,
                      }}
                    >
                      <td>{d.decision_no}</td>
                      <td>
                        <SignalActionChip
                          action={d.side}
                          confidence={confidence}
                          color={isLastDaySell(d) ? LAST_DAY_SELL_COLOR : undefined}
                        />
                      </td>
                      <td>{fmtDate(d.exec_date)}</td>
                      <td>
                        <span
                          title={d.side === "BUY"
                            ? modelConfidence !== null
                              ? `Model confidence: ${modelConfidence} / 100 — an oracle swing model's BUY is ALL-IN of the whole account, so its quantity is not its confidence`
                              : `Confidence: ${d.qty.toFixed(2)} / 100`
                            : `Confidence: ${confidence.toFixed(2)} / 100 (derived from qty / total_qty_before)`}
                          style={{
                            display: "inline-block",
                            minWidth: 36,
                            textAlign: "right",
                            fontWeight: 600,
                            color: confidence >= 66
                              ? "#2e7d32"
                              : confidence >= 33
                                ? "#ed6c02"
                                : "#9e9e9e",
                          }}
                        >
                          {Math.round(confidence)}
                        </span>
                      </td>
                      <td>
                        <span
                          title={d.side === "BUY"
                            ? modelConfidence !== null
                              ? `Quantity bought: ${d.qty.toFixed(2)} (the swing account's whole wealth at the worst-case fill — the model's confidence is ${modelConfidence}, not this quantity)`
                              : `Quantity traded (= confidence): ${d.qty.toFixed(2)}`
                            : `Quantity sold: ${d.qty.toFixed(2)} (= (conf/100) * total_qty_before=${d.total_qty_before.toFixed(2)})`}
                          style={{
                            display: "inline-block",
                            minWidth: 48,
                            textAlign: "right",
                            color: "text.secondary",
                          }}
                        >
                          {d.qty.toFixed(2)}
                        </span>
                      </td>
                      <td>
                        <span
                          title={`Normalized to 100 at first BUY: ${d.normalized_fill_price.toFixed(2)} (${normDelta >= 0 ? "+" : ""}${normDelta.toFixed(2)} from entry)`}
                          style={{
                            display: "inline-block",
                            minWidth: 48,
                            textAlign: "right",
                            fontWeight: 600,
                            color: normColor,
                          }}
                        >
                          {d.normalized_fill_price.toFixed(1)}
                        </span>
                      </td>
                      <td>
                        <span
                          title={meanBuyTooltip}
                          style={{
                            display: "inline-block",
                            minWidth: 48,
                            textAlign: "right",
                            fontWeight: 600,
                            color: meanBuyColor,
                          }}
                        >
                          {d.normalized_mean_buy_price.toFixed(1)}
                        </span>
                      </td>
                      <td>{d.position_after.toFixed(4)}</td>
                      <td>{d.cash_after.toLocaleString(undefined, { minimumFractionDigits: 4, maximumFractionDigits: 4 })}</td>
                      <td style={{ color: d.realized_pnl >= 0 ? "#4caf50" : "#f44336", fontWeight: 600 }}>
                        {d.realized_pnl !== 0
                          ? `${d.realized_pnl >= 0 ? "+" : ""}${d.realized_pnl.toFixed(2)}`
                          : "—"}
                      </td>
                      <td>
                        <span
                          title={`Slippage = |fill - close| / 100: ${d.slippage ?? 0}`}
                          style={{
                            display: "inline-block",
                            minWidth: 40,
                            textAlign: "right",
                            color: "#9e9e9e",
                          }}
                        >
                          {d.slippage != null ? d.slippage.toFixed(2) : "—"}
                        </span>
                      </td>
                      <td>
                        <span
                          title={`Fee (0.2% BUY notional, normalized money): ${d.fee ?? 0}`}
                          style={{
                            display: "inline-block",
                            minWidth: 40,
                            textAlign: "right",
                            color: d.side === "BUY" ? "#ed6c02" : "#9e9e9e",
                          }}
                        >
                          {d.fee != null && d.fee !== 0
                            ? d.fee.toFixed(2)
                            : "—"}
                        </span>
                      </td>
                      <td
                        style={{
                          maxWidth: 300,
                          overflow: "hidden",
                          textOverflow: "ellipsis",
                          whiteSpace: "nowrap",
                        }}
                      >
                        {(() => {
                          const { mix, human } = parseMixReason(d.signal_reason);
                          // FT comparison: when both ft_stressed_conf_up/down
                          // are not null and fault_tolerance > 0, build a
                          // bidirectional comparison block (OHLC ↑ + OHLC ↓).
                          const hasFt = faultTolerance > 0 && (
                            d.ft_stressed_conf_up != null || d.ft_stressed_conf_down != null
                          );
                          const ftUp = d.ft_stressed_conf_up ?? 0;
                          const ftDown = d.ft_stressed_conf_down ?? 0;
                          // The shared singleton-signal tooltip's FT stress
                          // (its section renders the per-direction grades;
                          // the dot reuses the same grading).
                          const ftStress = hasFt
                            ? {
                                tolerance: faultTolerance,
                                up: ftUp,
                                down: ftDown,
                                baselineConfidence: confidence,
                              }
                            : null;
                          // FT dot indicator next to the reason text — the
                          // stress grading's worst direction.
                          const ftDot = ftStress ? (
                            <Box
                              component="span"
                              sx={{
                                display: "inline-block",
                                width: 6,
                                height: 6,
                                borderRadius: "50%",
                                mr: 0.5,
                                bgcolor: ftStressColors(ftStress).dotColor,
                                verticalAlign: "middle",
                              }}
                            />
                          ) : null;

                          // Every decision row's tooltip (user-directed
                          // 2026-12-17): THE SHARED singleton-signal
                          // tooltip — the day's OHLCV + the exact model
                          // config trigger + the FT stress when the run
                          // carries it. The cell keeps the human reason
                          // text; a netted MIXED row keeps its dashed
                          // underline affordance.
                          const tooltipTitle = (
                            <SingletonSignalTooltip
                              decision={d}
                              kernel={kernel}
                              ohlcRow={ohlcByDate?.get(d.exec_date) ?? null}
                              ft={ftStress}
                            />
                          );
                          return (
                            <Tooltip
                              title={tooltipTitle}
                              arrow
                              placement="left"
                              enterTouchDelay={0}
                            >
                              <span style={{ cursor: "help", borderBottom: mix?.netted ? "1px dashed #ed6c02" : "1px dotted rgba(0,0,0,0.3)" }}>
                                {ftDot}
                                {human}
                              </span>
                            </Tooltip>
                          );
                        })()}
                      </td>
                    </tr>
                  </Fragment>
                );
              })}
            </tbody>
          </Box>
        </Box>
      </AccordionDetails>
    </Accordion>
  );
}
