/**
 * SmallCapCrowdShock — the 中小盘 rotation panel's CROWD x SHOCK study
 * card (2026-12-17, user-directed "study on large cap crowdedness and
 * broadmarket significant rise or fall how small cap index would
 * perform"; two-comparator contract since the same day's study
 * "should study small cap vs large cap, and small cap vs broadmarket
 * index"). Aggregates served by the same small-cap endpoint
 * (shock_crowd.sql over the pipeline-stored forward columns, pooled
 * read-time over the trailing 1260 rows — the house 5y cap); the
 * spread plot reads the pipeline-stored ROLLING spreads.
 *
 * EVERY time-series plot occupies ONE WHOLE ROW (2026-12-17,
 * user-directed "refactor 拥挤 × 冲击 crowd × shock to that, every time
 * series plot should occupy one whole row"):
 *   • spread — full row: the ROLLING spreads vs BOTH comparators
 *     (theme curve − comparator curve, both rebased to 100 at the
 *     start of the trailing 120-row window, in the chart's units) —
 *     the responsive, two-sided read of recent relative performance,
 *     crowd-event periods shaded. Joins the page's echarts.connect
 *     group and follows the main plot's time window (the parent wires
 *     group/onReady/onEvents).
 *   • shock matrix — its own row below: the composite's forward
 *     performance per (large-cap shock x crowd) cell — rows = the
 *     LARGE-CAP day SIGNIFICANT (|large_z| ≥ 2.0 vs its trailing
 *     1-year sigma) up / down / normal, columns = crowd ON / OFF; each
 *     cell shows the mean fwd-20-row excess vs BOTH comparators (vs
 *     沪深300 primary, vs 上证指数 muted beneath — the study's
 *     size-rotation read: the crowd story holds vs large cap, inverts
 *     vs the whole market). The measured 5y read: after a CROWDED
 *     significant fall the small-cap cushion holds vs large cap
 *     (+0.4% fwd20 excess); after an UNCROWDED significant rally both
 *     legs run (+0.8%); the crowd-ON baseline doubles the OFF one vs
 *     large cap (+0.5% vs +0.2%) while vs the broad market it inverts.
 *
 * The chips carry the current state as numbers: today's crowd state,
 * the comparators' shock z-scores, the rolling spreads and the rotation
 * roll.
 */
import { useMemo } from "react";
import {
  Box,
  Chip,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from "@mui/material";
import { BaseChart, useChartThemeMode } from "@/shared/charts/base-chart";
import ChartCard from "@/shared/components/ChartCard";
import { InfoMark } from "@/shared/components/description/InfoMark";
import type { ZoomBroadcast } from "@/shared/charts/useZoomBroadcast";
import { fmtPct } from "@/lib/series";
import type {
  SmallCapRotationRow,
  SmallCapShockCell,
} from "@shared/types";
import { buildSmallCapSpreadOption } from "./smallCapRotationOption";

// Identity-stable memo inputs (a fresh [] per render dirties the memos).
const NO_ROWS: SmallCapRotationRow[] = [];
const NO_CELLS: SmallCapShockCell[] = [];

const cellOf = (
  cells: SmallCapShockCell[],
  sigRise: boolean,
  sigFall: boolean,
  crowd: boolean,
): SmallCapShockCell | undefined =>
  cells.find((c) => c.sig_rise === sigRise && c.sig_fall === sigFall && c.crowd === crowd);

/** One matrix cell: the fwd20 excess vs the LARGE-CAP index (the
 *  rotation answer's primary read) with the vs-broad-market read muted
 *  beneath — the two comparators of the 2026-12-17 study side by side;
 *  tooltip carries n, the fwd5 pair and the comparators' own forwards. */
function ShockCell({
  cell,
  largeLabel,
  marketLabel,
}: {
  cell: SmallCapShockCell | undefined;
  largeLabel: string;
  marketLabel: string;
}) {
  if (cell == null || cell.n === 0) {
    return <Typography component="span" color="text.secondary">—</Typography>;
  }
  const f20l = cell.fwd_excess_large_20_mean;
  const f20m = cell.fwd_excess_market_20_mean;
  const f5l = cell.fwd_excess_large_5_mean;
  const f5m = cell.fwd_excess_market_5_mean;
  const b20 = cell.fwd_large_20_mean;
  return (
    <Tooltip
      arrow
      title={
        `n=${cell.n} · fwd5 ${f5l != null ? fmtPct(f5l * 100, 2) : "—"} vs ${largeLabel}` +
        ` / ${f5m != null ? fmtPct(f5m * 100, 2) : "—"} vs ${marketLabel}` +
        ` · fwd20 ${largeLabel} ${b20 != null ? fmtPct(b20 * 100, 2) : "—"}`
      }
    >
      <Typography component="span" sx={{ display: "inline-flex", flexDirection: "column", lineHeight: 1.2 }}>
        <span>
          {f20l != null ? fmtPct(f20l * 100, 2) : "—"}
          <Typography component="span" color="text.secondary" sx={{ fontSize: "0.62rem" }}>
            {` ·${cell.n}`}
          </Typography>
        </span>
        <Typography component="span" color="text.secondary" sx={{ fontSize: "0.62rem" }}>
          {f20m != null ? `${fmtPct(f20m * 100, 2)} 市场` : "—"}
        </Typography>
      </Typography>
    </Tooltip>
  );
}

interface Props {
  shock: SmallCapShockCell[];
  /** The series rows — the spread plot's source + today's state. */
  rows: SmallCapRotationRow[];
  /** The two PINNED comparators' display labels — the stored study
   *  columns are vs these indices regardless of the picked broadmarket
   *  leg, so these labels never follow the leg pick. */
  largeLabel: string;
  marketLabel: string;
  /** The page's echarts.connect group + zoom broadcast wiring — the
   *  spread plot follows the main plot's time window. */
  group?: string;
  onChartReady?: ZoomBroadcast["chartOnReady"];
  broadcastEvents?: ZoomBroadcast["broadcastEvents"];
  dataZoomEvents?: Parameters<ZoomBroadcast["broadcastEvents"]>[1];
}

export default function SmallCapCrowdShock({
  shock,
  rows,
  largeLabel,
  marketLabel,
  group,
  onChartReady,
  broadcastEvents,
  dataZoomEvents,
}: Props) {
  const themeMode = useChartThemeMode();
  const cells = shock ?? NO_CELLS;
  const seriesRows = rows ?? NO_ROWS;

  const spreadOption = useMemo(
    () =>
      seriesRows.length > 0
        ? buildSmallCapSpreadOption(seriesRows, themeMode, {
            large: largeLabel,
            market: marketLabel,
          })
        : null,
    [seriesRows, themeMode, largeLabel, marketLabel],
  );
  const last = seriesRows.length > 0 ? seriesRows[seriesRows.length - 1] : null;

  return (
    <ChartCard
      title="拥挤 × 冲击 crowd × shock"
      titleAddon={
        <InfoMark
          title="拥挤 × 冲击 crowd × shock"
          description={
            "Spread (top, full row): the ROLLING spreads between the composite and BOTH comparators — theme curve minus comparator curve, both rebased to 100 at the start of the trailing 120-row window (~6 months), in the chart's units. A responsive, two-sided read of recent relative performance; crowd-event periods shaded; follows the main plot's time window.\nMatrix (below): the 中小盘 composite's forward performance per (large-cap shock x crowd) cell — a 沪深300 day is SIGNIFICANT when its return's z vs the trailing 250-row (1-year) sigma breaches ±2.0; the crowd state is the stored ≥ 80th-pct crowd event. Rows = significant rise / significant fall / normal days; columns = crowd ON / OFF; each cell = mean forward 20-row excess over the trailing 5y — the big number vs 沪深300 (where the crowd-conditioned story holds), the muted 市场 number vs 上证指数 (where it inverts — the 2026-12-17 study's size-rotation read). n rides the big number; tooltips carry the fwd5 pair and the large-cap absolute forward."
          }
        />
      }
    >
      <Box sx={{ display: "flex", alignItems: "center", gap: 0.75, mb: 0.5, flexWrap: "wrap" }}>
        {last?.is_crowd_event != null && (
          <Tooltip title="Today's large-cap crowd state (the 沪深300 pool's crowdedness MA5 at ≥ its 80th trailing-1260-row percentile = ON)">
            <Chip
              size="small"
              color={last.is_crowd_event ? "warning" : "default"}
              label={`crowd ${last.is_crowd_event ? "ON" : "off"}`}
              sx={{ fontSize: "0.72rem", height: 20 }}
            />
          </Tooltip>
        )}
        {last?.large_z != null && (
          <Tooltip title="Today's 沪深300 return z vs its trailing 250-row (1-year) sigma — |z| ≥ 2.0 = a significant rise/fall day (the matrix's shock gauge)">
            <Chip
              size="small"
              label={`z 大盘 ${last.large_z >= 0 ? "+" : ""}${last.large_z.toFixed(2)}`}
              sx={{ fontSize: "0.72rem", height: 20 }}
            />
          </Tooltip>
        )}
        {last?.market_z != null && (
          <Tooltip title="Today's 上证指数 return z vs its trailing 250-row (1-year) sigma — the broad-market shock gauge (stored for reference; the matrix conditions on 大盘 z)">
            <Chip
              size="small"
              label={`z 市场 ${last.market_z >= 0 ? "+" : ""}${last.market_z.toFixed(2)}`}
              sx={{ fontSize: "0.72rem", height: 20 }}
            />
          </Tooltip>
        )}
        {last?.spread_large != null && (
          <Tooltip title="Today's ROLLING spread vs 沪深300 (theme curve − comparator curve, rebased ×100 at the trailing 120-row window start) — recent relative performance, not an era drift">
            <Chip
              size="small"
              label={`spread 大盘 ${last.spread_large >= 0 ? "+" : ""}${last.spread_large.toFixed(1)}`}
              sx={{ fontSize: "0.72rem", height: 20 }}
            />
          </Tooltip>
        )}
        {last?.spread_market != null && (
          <Tooltip title="Today's ROLLING spread vs 上证指数 (the same construction) — the whole-market relative-performance read">
            <Chip
              size="small"
              label={`spread 市场 ${last.spread_market >= 0 ? "+" : ""}${last.spread_market.toFixed(1)}`}
              sx={{ fontSize: "0.72rem", height: 20 }}
            />
          </Tooltip>
        )}
        {last?.rot20_large != null && (
          <Tooltip title="Today's rot20 vs 沪深300 (trailing 20-row cumulated excess) — the rotation-strength roll">
            <Chip
              size="small"
              label={`rot20 大盘 ${last.rot20_large >= 0 ? "+" : ""}${fmtPct(last.rot20_large * 100, 2)}`}
              sx={{ fontSize: "0.72rem", height: 20 }}
            />
          </Tooltip>
        )}
      </Box>
      {/* The spread plot — ONE WHOLE ROW (follows the main window). */}
      <Box sx={{ width: "100%" }}>
        <BaseChart
          variant="bare"
          height={250}
          option={spreadOption}
          group={group}
          onReady={onChartReady?.(1)}
          onEvents={broadcastEvents?.(1, dataZoomEvents)}
        />
      </Box>
      {/* The shock matrix — its own full row below the plot. */}
      <Box sx={{ width: "100%", mt: 0.5 }}>
        <TableContainer component={Paper} elevation={0} sx={{ border: 1, borderColor: "divider", maxWidth: 560 }}>
          <Table size="small" sx={{ "& td, & th": { fontSize: "0.72rem", py: 0.35 } }}>
            <TableHead>
              <TableRow>
                <TableCell>大盘显著日 (|z|≥2)</TableCell>
                <TableCell align="right">crowd ON</TableCell>
                <TableCell align="right">crowd off</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {(
                [
                  ["显著上涨", true, false],
                  ["显著下跌", false, true],
                  ["其余 (normal)", false, false],
                ] as const
              ).map(([label, sigRise, sigFall]) => (
                <TableRow key={label}>
                  <TableCell>{label}</TableCell>
                  <TableCell align="right">
                    <ShockCell cell={cellOf(cells, sigRise, sigFall, true)} largeLabel={largeLabel} marketLabel={marketLabel} />
                  </TableCell>
                  <TableCell align="right">
                    <ShockCell cell={cellOf(cells, sigRise, sigFall, false)} largeLabel={largeLabel} marketLabel={marketLabel} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
        <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.68rem", mt: 0.25, display: "block" }}>
          cell = fwd20 中小盘超额均值 (5y pooled) — 大字 vs {largeLabel} · 小字 vs {marketLabel} · ·n = 天数
        </Typography>
      </Box>
    </ChartCard>
  );
}
