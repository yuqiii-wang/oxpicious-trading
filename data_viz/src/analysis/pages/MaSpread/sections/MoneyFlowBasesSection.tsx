/**
 * MoneyFlowBasesSection — the Money-Flow Bases section (the base
 * statistics the four money-flow signal families — VWAP / MFI / CMF /
 * A-D, the Short-Term Movs picks — are computed FROM): a two-pick-max
 * button row (TP · Turnover · Signed flow · MFM · MFV · A/D line) over
 * the "money_flow" extras group's BASE columns
 * (analysis.mov_ave_money_flow + the bars source — the group the
 * signals panel already fetches), and a companion chart drawing the
 * picked bases as curves. When a flow base and the MFM multiplier ride
 * together the chart splits: the main grid's y-axes extend down to just
 * above the chart's bottom 20% band, where the MFM keeps its own right
 * axis (no two right axes share a grid — user-directed 2026-12-08).
 *
 * Sits in the panel's footer slot beside the MA-Chain Alignment section.
 * No dataZoom slider of its own — `zoom` is the panel's ONE synced
 * window (types.ChartZoomRange); `onReady`/`onEvents` pass through so
 * the panel wires the hover crosshair sync (shared/charts/tooltipSync —
 * hover on any of the three charts raises the vertical axisPointer +
 * tooltip on all).
 *
 * A base whose column is NULL on every served row is DISABLED — the
 * source lacks its input (no turnover: Turnover / Signed flow / MFV /
 * A/D line; no published range: MFM; TP always computes — it falls to
 * the close) — and so is a third pick while two are on (the cap; the
 * tooltip names it). The chart appears once the group has landed and a
 * pick is on; the caption spells the formulas and the latest day's
 * input mode.
 */
import { useMemo } from "react";
import { Box, Chip, Tooltip, Typography } from "@mui/material";
import type { ECharts } from "echarts";
import {
  BaseChart,
  useChartThemeMode,
} from "@/shared/charts/base-chart";
import { fmtDate } from "@/shared/datetime";
import { fmtNum } from "@/lib/series";
import { OHLCV_INPUT_MODE_WORDS } from "@/shared/components/signal-code-trend";
import type { MovAveSpreadMoneyFlowGroup } from "@shared/types";
import { SectionLabel } from "../SectionLabel";
import {
  MONEY_FLOW_BASES,
  MONEY_FLOW_BASE_AXIS,
  MONEY_FLOW_BASE_LABELS,
  MONEY_FLOW_BASE_VALUE_KEYS,
  PERIOD_CHIP_SX,
  PERIOD_GRID_SX,
  type MoneyFlowBase,
} from "../constants";
import type { ChartZoomRange } from "../types";
import {
  buildMoneyFlowBasesOption,
  moneyFlowBasesSplit,
} from "../chartOption/moneyFlowBases";

/** The pick cap — at most TWO bases plot at once (user-directed
 *  2026-12-08 "only allow two btn onclick at the same time"). */
const MAX_PICKS = 2;

interface Props {
  /** The loaded "money_flow" group (undefined = not fetched yet). */
  moneyFlow: MovAveSpreadMoneyFlowGroup | undefined;
  picks: MoneyFlowBase[];
  onToggleBase: (base: MoneyFlowBase) => void;
  disabled: boolean;
  /** The group's fetch is still in flight (label suffix). */
  loading: boolean;
  /** The panel's shared dataZoom window (main plot's slider drives it). */
  zoom?: ChartZoomRange | null;
  /** Instance capture for the panel's cross-chart hover sync. */
  onReady?: (instance: ECharts) => void;
  /** Hover/leave sync events forwarded from the panel. */
  onEvents?: Record<string, (params: unknown) => void>;
}

export function MoneyFlowBasesSection({
  moneyFlow,
  picks,
  onToggleBase,
  disabled,
  loading,
  zoom,
  onReady,
  onEvents,
}: Props) {
  const themeMode = useChartThemeMode();
  const rows = moneyFlow?.rows;

  // Per-base availability off the served rows — a base with no value on
  // any row cannot draw (the source lacks its input). Empty while the
  // group is in flight (the chips stay enabled — the pick loads the
  // group through the panel's fetch-through handler).
  const available = useMemo(() => {
    const out = {} as Record<MoneyFlowBase, boolean>;
    for (const b of MONEY_FLOW_BASES) {
      const key = MONEY_FLOW_BASE_VALUE_KEYS[b];
      out[b] = rows?.some((r) => r[key] != null) ?? true;
    }
    return out;
  }, [rows]);

  const option = useMemo(
    () =>
      rows && rows.length > 0 && picks.length > 0
        ? buildMoneyFlowBasesOption(rows, picks, themeMode, zoom)
        : null,
    [rows, picks, themeMode, zoom],
  );
  // the split layout (flow base + MFM together → the MFM's bottom 20%
  // band) needs a taller canvas so the main grid stays readable
  const split = moneyFlowBasesSplit(picks);

  const last = rows?.at(-1);
  return (
    <>
      <Box sx={{ ...PERIOD_GRID_SX, mt: 1 }}>
        <SectionLabel
          id="moneyFlowBases"
          active={picks.length > 0}
          suffix={loading ? " — loading…" : ""}
        />
        {MONEY_FLOW_BASES.map((base, col) => {
          // disabled when the group is mid-fetch, the base's inputs are
          // absent from the served rows, or TWO picks are already on
          // (the cap; turning an active pick OFF always works)
          const capped = picks.length >= MAX_PICKS && !picks.includes(base);
          const unavailable = rows != null && !available[base];
          const chip = (
            <Chip
              label={MONEY_FLOW_BASE_LABELS[base]}
              size="small"
              clickable
              disabled={disabled || unavailable || capped}
              color={picks.includes(base) ? "primary" : "default"}
              variant={picks.includes(base) ? "filled" : "outlined"}
              onClick={() => onToggleBase(base)}
              sx={{ gridColumn: col + 3, ...PERIOD_CHIP_SX }}
            />
          );
          // The disabled reason rides a tooltip (the flex-wrapper keeps
          // the grid cell — a disabled MUI chip swallows hover events).
          const reason = unavailable
            ? `No ${MONEY_FLOW_BASE_LABELS[base]} for this source — ${
                MONEY_FLOW_BASE_AXIS[base] === "flow"
                  ? "no turnover published"
                  : "no published high/low"
              }`
            : capped
              ? `At most ${MAX_PICKS} bases plot together — turn one off first`
              : null;
          return reason != null && rows != null ? (
            <Tooltip key={base} title={reason} enterDelay={300}>
              <Box component="span" sx={{ gridColumn: col + 3, display: "flex" }}>
                {chip}
              </Box>
            </Tooltip>
          ) : (
            chip
          );
        })}
      </Box>
      {rows != null && rows.length > 0 && picks.length > 0 && (
        <>
          <BaseChart
            variant="bare"
            title="Money-Flow Bases"
            subtitle={`the money-flow signals' base statistics · ${fmtDate(last?.date)}`}
            loading={loading}
            option={option}
            emptyText="No money-flow rows for this code"
            height={split ? 300 : 230}
            onReady={onReady}
            onEvents={onEvents}
          />
          <Typography
            variant="caption"
            color="text.secondary"
            sx={{ display: "block", mt: 0.5, fontSize: "0.65rem" }}
          >
            up to two bases at once · when a flow base and the MFM
            multiplier ride together the MFM drops to the bottom band ·
            TP = (H+L+C)/3 where the range publishes, else close · Signed
            flow = ±turnover by the TP direction · MFM = (2C−H−L)/(H−L)
            ∈ [−1,+1] · MFV = MFM×turnover (the stored ad_mfv) · A/D line
            = Σ MFV — VWAP/MFI read TP + turnover; CMF/A-D read MFM +
            turnover. Latest {fmtDate(last?.date)}: input{" "}
            {last != null ? OHLCV_INPUT_MODE_WORDS[last.input_mode] : "—"}
            {last?.tp != null ? ` · TP ${fmtNum(last.tp)}` : ""}
            {last?.turnover != null ? ` · turnover ${fmtNum(last.turnover / 1e8, 1)} 亿` : ""}
            {last?.signed_flow != null ? ` · signed ${fmtNum(last.signed_flow / 1e8, 1)} 亿` : ""}
            {last?.mfm != null ? ` · MFM ${fmtNum(last.mfm, 2)}` : ""}
          </Typography>
        </>
      )}
    </>
  );
}
