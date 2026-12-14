/**
 * DecisionTable — expandable trade-decisions table for any strategy backtest.
 *
 * Renders as an MUI Accordion (collapsed by default) with a summary showing
 * the decision count. When expanded, shows a scrollable table of BUY/SELL
 * decisions with columns:
 *   #, Side, Date, Conf, Qty, Norm, Mean Buy, Position, Cash After, P&L, Slip, Fee, Reason
 *
 * "Conf" is the confidence score (0-100). For BUY it equals qty (qty is
 * stored as confidence on BUYs). For SELL it is derived as
 * (qty / total_qty_before) * 100 (the stored qty on a SELL is the actual
 * quantity sold, not the confidence). Displayed as an integer with a colored
 * bar so weak vs strong signals are visually distinguishable.
 *
 * "Qty" is the actual quantity traded. For BUY: equals confidence (0-100).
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
 * Reason column + mixed-mode tooltip
 * -----------------------------------
 * For BINARY runs (single algo), signal_reason is the algo's own reason text
 * (e.g. "MA5 crossed above MA60 by 2.1%").
 *
 * For MIXED runs (portfolio:bb*0.5+macd*0.5), signal_reason carries a JSON
 * prefix ``__MIX__<json>__<human-readable>``. The JSON encodes each algo's
 * weight (w), raw signal_confidence (c), and net contribution (n = w × c),
 * plus the blended total and whether netting occurred (algos disagreed on
 * direction). The cell shows the human-readable part; a structured tooltip
 * renders per-algo contribution bars so the user can audit how the composite
 * signal was netted.
 *
 * Works with any StrategyDecision[] that follows the shared type.
 */
import {
  Accordion, AccordionDetails, AccordionSummary,
  Box, Chip, Tooltip, Typography, useTheme,
} from "@mui/material";
import type { Theme } from "@mui/material";
import { Fragment, type ReactNode } from "react";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import type { StrategyDecision } from "@shared/types";
import { SignalActionChip } from "@/shared/components/signal-action";
import { fmtDate } from "@/shared/datetime";
import { fmtTodayEvidence, parseMixReason, type MixData } from "./mixReason";

/** Build a structured tooltip ReactNode for a mixed-mode decision. Shows
 *  each algo's weight, raw signal_confidence, and net contribution as
 *  colored bars. Buy/sell hues come from the theme palette — the same
 *  source the shared SignalActionChip uses. */
function renderMixTooltip(mix: MixData, theme: Theme): ReactNode {
  const buyColor = theme.palette.success.main;
  const sellColor = theme.palette.error.main;
  const maxAbs = Math.max(100, ...mix.algos.map((a) => Math.abs(a.c)));
  return (
    <Box sx={{ p: 1, minWidth: 280, maxWidth: 360 }}>
      <Typography variant="caption" sx={{ fontWeight: 700, display: "block", mb: 1 }}>
        {mix.side} Composite Signal {mix.netted ? "(netted — algos disagreed)" : ""}
      </Typography>
      {mix.algos.map((a) => {
        // Bar width = |contribution| / maxAbs * 100%.
        const barWidth = Math.min(100, (Math.abs(a.n) / maxAbs) * 100);
        const isBuy = a.c > 0;
        const isSell = a.c < 0;
        const barColor = isBuy ? buyColor : isSell ? sellColor : "#9e9e9e";
        return (
          <Box key={a.algo} sx={{ mb: 0.75 }}>
            <Box sx={{ display: "flex", justifyContent: "space-between", fontSize: "0.7rem", mb: 0.25 }}>
              <span style={{ fontWeight: 600 }}>{a.a}</span>
              <span style={{ color: "#9e9e9e" }}>
                w={Math.round(a.w * 100)}%
              </span>
            </Box>
            <Box sx={{ display: "flex", alignItems: "center", gap: 0.5, fontSize: "0.68rem" }}>
              <span style={{ width: 32, color: isBuy ? buyColor : isSell ? sellColor : "#9e9e9e", fontWeight: 600 }}>
                {isBuy ? "BUY" : isSell ? "SELL" : "—"}
              </span>
              <Box sx={{ flex: 1, height: 8, bgcolor: "rgba(0,0,0,0.08)", borderRadius: 0.5, position: "relative" }}>
                <Box
                  sx={{
                    position: "absolute",
                    left: 0,
                    top: 0,
                    height: "100%",
                    width: `${barWidth}%`,
                    bgcolor: barColor,
                    borderRadius: 0.5,
                    opacity: 0.7,
                  }}
                />
              </Box>
              <span style={{ width: 48, textAlign: "right", fontVariantNumeric: "tabular-nums" }}>
                {a.c >= 0 ? "+" : ""}{a.c.toFixed(1)}
              </span>
              <span style={{ width: 48, textAlign: "right", fontWeight: 600, fontVariantNumeric: "tabular-nums" }}>
                {a.n >= 0 ? "+" : ""}{a.n.toFixed(1)}
              </span>
            </Box>
          </Box>
        );
      })}
      <Box sx={{ mt: 1, pt: 0.5, borderTop: 1, borderColor: "divider", display: "flex", justifyContent: "space-between", fontSize: "0.7rem" }}>
        <span style={{ fontWeight: 700 }}>Blended Σ</span>
        <span style={{ fontWeight: 700, color: mix.blended >= 0 ? buyColor : sellColor }}>
          {mix.blended >= 0 ? "+" : ""}{mix.blended.toFixed(1)}
        </span>
      </Box>
      {mix.kernel && (
        <Box sx={{ mt: 0.5, pt: 0.5, borderTop: 1, borderColor: "divider", display: "flex", justifyContent: "space-between", fontSize: "0.7rem" }}>
          <span style={{ fontWeight: 700 }}>
            kernel {mix.kernel.state}
          </span>
          <span style={{ fontFamily: "monospace", color: "text.secondary" }}>
            gate {mix.kernel.gate >= 0 ? "+" : ""}{mix.kernel.gate.toFixed(1)}
            {" · hist "}{mix.kernel.hist >= 0 ? "+" : ""}{mix.kernel.hist.toFixed(1)}
            {" · amp "}{mix.kernel.amplify.toFixed(1)}
          </span>
        </Box>
      )}
      {mix.kernel?.today && (
        <Box sx={{ mt: 0.5, display: "flex", justifyContent: "space-between", gap: 1.5, fontSize: "0.7rem" }}>
          <span style={{ fontWeight: 700, whiteSpace: "nowrap" }}>today kernels</span>
          <span style={{ fontFamily: "monospace", color: "text.secondary", textAlign: "right" }}>
            {fmtTodayEvidence(mix.kernel.today)}
          </span>
        </Box>
      )}
      <Typography variant="caption" sx={{ display: "block", mt: 0.5, color: "text.secondary", fontSize: "0.62rem" }}>
        c = raw signal_confidence (−100..+100); n = gate share × c (net contribution)
        {mix.kernel ? "; the gate alone fires the action (a gate under the dust threshold fires nothing) — an agreeing history amplifies it, a disagreeing gate nullifies it" : ""}
        {mix.kernel?.today
          ? "; the today kernels scale a fired decision (× the applied scale, kept within [threshold, 100] on its side) — valuation, risk, position; they never fire a trade and never cancel one"
          : ""}
      </Typography>
    </Box>
  );
}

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
}: DecisionTableProps) {
  // Before the early return — hooks must run unconditionally.
  const theme = useTheme();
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
                // confidence); for SELL it is reverse-derived from the
                // actual qty sold and the pre-SELL total_qty.
                const confidence = d.side === "BUY"
                  ? d.qty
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
                            ? `Confidence: ${d.qty.toFixed(2)} / 100`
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
                            ? `Quantity traded (= confidence): ${d.qty.toFixed(2)}`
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
                          // % change relative to baseline confidence (guarded
                          // against div-by-zero). Negative = confidence cut.
                          const baseDenom = confidence > 0 ? confidence : 1;
                          const pctUp = (ftUp - confidence) / baseDenom * 100;
                          const pctDown = (ftDown - confidence) / baseDenom * 100;
                          // Worst-case (most negative) % change across both
                          // directions — drives the dot color.
                          const worstPct = Math.min(pctUp, pctDown);
                          const upGone = ftUp === 0;
                          const downGone = ftDown === 0;
                          const anyGone = upGone || downGone;
                          // Per-direction color: dark red (signal disappeared),
                          // red (>60% cut), amber (>30% cut), else inherit.
                          const dirColor = (gone: boolean, pct: number): string | undefined => {
                            if (gone) return "#8b0000";
                            if (pct <= -60) return "#f44336";
                            if (pct <= -30) return "#ed6c02";
                            return undefined;
                          };
                          const upColor = dirColor(upGone, pctUp);
                          const downColor = dirColor(downGone, pctDown);
                          // Dot color: dark red (any signal disappeared) >
                          // red (>60% cut) > amber (>30% cut) > gray.
                          const dotColor = anyGone
                            ? "#8b0000"
                            : worstPct <= -60
                              ? "#f44336"
                              : worstPct <= -30
                                ? "#ed6c02"
                                : "#9e9e9e";
                          const ftBlock = hasFt ? (
                            <Box sx={{ mt: mix ? 1 : 0.5, pt: mix ? 1 : 0.5, borderTop: mix ? "1px dashed rgba(0,0,0,0.2)" : "none" }}>
                              <Typography variant="caption" sx={{ fontWeight: 700, color: "#7b1fa2", display: "block" }}>
                                ── FT{Math.round(faultTolerance)}% Stress (bidirectional) ──
                              </Typography>
                              <Typography variant="caption" sx={{ display: "block", color: upColor, fontWeight: upGone ? 600 : undefined }}>
                                OHLC ↑: {ftUp > 0 ? `${ftUp.toFixed(1)}%` : "REMOVED"}
                                {" "}({pctUp >= 0 ? "+" : ""}{pctUp.toFixed(0)}%)
                              </Typography>
                              <Typography variant="caption" sx={{ display: "block", color: downColor, fontWeight: downGone ? 600 : undefined }}>
                                OHLC ↓: {ftDown > 0 ? `${ftDown.toFixed(1)}%` : "REMOVED"}
                                {" "}({pctDown >= 0 ? "+" : ""}{pctDown.toFixed(0)}%)
                              </Typography>
                              {anyGone && (
                                <Typography variant="caption" sx={{ display: "block", color: "#8b0000", fontWeight: 600 }}>
                                  ⚠ Trade would be REMOVED under {upGone ? "UP" : "DOWN"} stress
                                </Typography>
                              )}
                            </Box>
                          ) : null;
                          // FT dot indicator next to the reason text.
                          const ftDot = hasFt ? (
                            <Box
                              component="span"
                              sx={{
                                display: "inline-block",
                                width: 6,
                                height: 6,
                                borderRadius: "50%",
                                mr: 0.5,
                                bgcolor: dotColor,
                                verticalAlign: "middle",
                              }}
                            />
                          ) : null;

                          if (mix) {
                            // Mixed mode: combine mix tooltip + FT block.
                            const combinedTitle = (
                              <Box>
                                {renderMixTooltip(mix, theme)}
                                {ftBlock}
                              </Box>
                            );
                            return (
                              <Tooltip
                                title={combinedTitle}
                                arrow
                                placement="left"
                                enterTouchDelay={0}
                              >
                                <span style={{ cursor: "help", borderBottom: mix.netted ? "1px dashed #ed6c02" : "1px dotted rgba(0,0,0,0.3)" }}>
                                  {ftDot}
                                  {human}
                                </span>
                              </Tooltip>
                            );
                          }
                          // Binary mode: wrap reason in a tooltip when FT is
                          // active; otherwise show plain text (no tooltip).
                          // ``human`` === the raw reason for prefix-less
                          // (binary) rows; __ADHOC__ rows show their parsed
                          // human tail instead of the JSON payload.
                          if (hasFt) {
                            return (
                              <Tooltip
                                title={(
                                  <Box>
                                    <Typography variant="caption" sx={{ display: "block", whiteSpace: "pre-wrap" }}>
                                      {human}
                                    </Typography>
                                    {ftBlock}
                                  </Box>
                                )}
                                arrow
                                placement="left"
                                enterTouchDelay={0}
                              >
                                <span style={{ cursor: "help", borderBottom: "1px dotted rgba(0,0,0,0.3)" }}>
                                  {ftDot}
                                  {human}
                                </span>
                              </Tooltip>
                            );
                          }
                          return human;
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
